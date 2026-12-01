"""Run the workflow test suites unchanged against SqliteStore, then test the store itself."""

import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import test_hardening
import test_workflow
from x_advisor import (
    Advisor,
    ConversationKey,
    DeliveryOutcome,
    DraftState,
    InboundEvent,
    PolicyViolation,
    Provenance,
    SendReceipt,
)
from x_advisor.migrations import LATEST_VERSION, MigrationError, SchemaTooNewError
from x_advisor.sqlite_store import SqliteStore


class SqliteBackedMixin:
    """Replace the in-memory advisor used by a test module with a SQLite-backed one."""

    module: object

    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)  # type: ignore[attr-defined]
        self.stores: list[SqliteStore] = []
        counter = iter(range(1000))

        def factory(**kwargs: object) -> Advisor:
            store = SqliteStore(Path(directory.name) / f"db-{next(counter)}.sqlite3")
            self.stores.append(store)
            return Advisor(store, **kwargs)  # type: ignore[arg-type]

        patcher = mock.patch.object(self.module, "InMemoryAdvisor", factory)
        patcher.start()
        self.addCleanup(patcher.stop)  # type: ignore[attr-defined]
        self.addCleanup(lambda: [store.close() for store in self.stores])  # type: ignore[attr-defined]
        super().setUp()  # type: ignore[misc]


class SqliteWorkflowContract(SqliteBackedMixin, test_workflow.WorkflowTests):
    module = test_workflow


class SqliteHardeningContract(SqliteBackedMixin, test_hardening.HardeningTests):
    module = test_hardening


class SqliteStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "advisor.sqlite3"
        self.key = ConversationKey("tenant-a", "mock", "account-a", "chat-a", "customer-a")

    def open(self) -> SqliteStore:
        store = SqliteStore(self.path)
        self.addCleanup(store.close)
        return store

    def test_new_database_pauses_dispatch_and_survives_reopen(self) -> None:
        first = Advisor(self.open())
        self.assertTrue(first._store.kill_switch())
        first.set_kill_switch(False)
        second = Advisor(self.open())
        self.assertFalse(second._store.kill_switch())
        second.set_kill_switch(True)
        self.assertTrue(Advisor(self.open())._store.kill_switch())

    def test_state_survives_reopen_with_events_in_order_and_full_draft_fidelity(self) -> None:
        advisor = Advisor(self.open(), id_factory=lambda: "draft-1")
        advisor.set_kill_switch(False)
        advisor.receive(InboundEvent(self.key, "e1", "Xin chào"))
        advisor.receive(InboundEvent(self.key, "e2", "Giá bao nhiêu?"))
        provenance = Provenance("tenant-a", "dep-1", "model-x", "p1", "kb-2")
        draft = advisor.create_draft(
            self.key,
            "Nội dung có dấu — ✓",
            expected_conversation_version=2,
            provenance=provenance,
        )
        approved = advisor.approve(
            draft.draft_id,
            "operator-a",
            expected_revision=1,
            expected_recipient=self.key,
        )

        reopened = Advisor(self.open())
        conversation = reopened.get_conversation(self.key)
        self.assertEqual(2, conversation.version)
        self.assertEqual(["e1", "e2"], [event.event_id for event in conversation.events])
        self.assertEqual(approved, reopened.get_draft("draft-1"))
        self.assertFalse(reopened.receive(InboundEvent(self.key, "e1", "Xin chào")))

        class Sender:
            def send(self, message):
                return SendReceipt("m-1")

        sent = reopened.send("draft-1", Sender(), expected_recipient=self.key)
        self.assertEqual(DraftState.SENT, sent.state)
        self.assertEqual(sent, Advisor(self.open()).get_draft("draft-1"))

    def test_resolution_round_trips(self) -> None:
        advisor = Advisor(self.open())
        advisor.set_kill_switch(False)
        advisor.receive(InboundEvent(self.key, "e1", "hi"))
        draft = advisor.create_draft(self.key, "x", expected_conversation_version=1)
        advisor.approve(draft.draft_id, "op", expected_revision=1, expected_recipient=self.key)

        class Broken:
            def send(self, message):
                raise RuntimeError("timeout")

        advisor.send(draft.draft_id, Broken(), expected_recipient=self.key)
        resolved = Advisor(self.open()).resolve_delivery(
            draft.draft_id,
            outcome=DeliveryOutcome.NOT_SENT,
            operator_id="op",
            evidence="đã đối soát",
        )
        self.assertEqual(resolved, Advisor(self.open()).get_draft(draft.draft_id))
        self.assertEqual("đã đối soát", resolved.resolution.evidence)

    def test_failed_operation_rolls_back_every_write_in_the_block(self) -> None:
        store = self.open()
        advisor = Advisor(store)
        advisor.receive(InboundEvent(self.key, "e1", "hi"))
        with self.assertRaises(PolicyViolation), store.transaction():
            advisor.takeover(self.key)
            raise PolicyViolation("boom")
        conversation = advisor.get_conversation(self.key)
        self.assertFalse(conversation.human_owned)
        self.assertEqual(1, conversation.version)

    def test_rejected_create_draft_leaves_no_draft_behind(self) -> None:
        advisor = Advisor(self.open(), id_factory=lambda: "draft-1")
        advisor.receive(InboundEvent(self.key, "e1", "hi"))
        with self.assertRaises(PolicyViolation):
            advisor.create_draft(
                self.key,
                "x",
                expected_conversation_version=1,
                provenance=Provenance("other-tenant", "dep", "model"),
            )
        self.assertIsNone(advisor._store.get_draft("draft-1"))

    def test_nested_transactions_join_the_outer_one(self) -> None:
        store = self.open()
        advisor = Advisor(store)
        with self.assertRaises(RuntimeError), store.transaction():
            advisor.receive(InboundEvent(self.key, "e1", "hi"))
            with store.transaction():
                advisor.receive(InboundEvent(self.key, "e2", "again"))
            raise RuntimeError("abort outer")
        self.assertIsNone(store.get_conversation(self.key))
        self.assertIsNone(store.get_event(("tenant-a", "mock", "account-a", "chat-a", "e1")))
        # The store is usable afterwards and no transaction is left open.
        self.assertTrue(advisor.receive(InboundEvent(self.key, "e1", "hi")))

    def test_event_id_reuse_with_other_customer_conflicts_after_reopen(self) -> None:
        Advisor(self.open()).receive(InboundEvent(self.key, "e1", "hi"))
        other = ConversationKey("tenant-a", "mock", "account-a", "chat-a", "customer-b")
        from x_advisor import EventConflictError

        with self.assertRaises(EventConflictError):
            Advisor(self.open()).receive(InboundEvent(other, "e1", "hi"))

    def test_tenants_are_isolated_in_storage(self) -> None:
        advisor = Advisor(self.open())
        other = ConversationKey("tenant-b", "mock", "account-a", "chat-a", "customer-a")
        advisor.receive(InboundEvent(self.key, "e1", "hi"))
        advisor.receive(InboundEvent(other, "e1", "hi"))
        advisor.takeover(self.key)
        self.assertTrue(advisor.get_conversation(self.key).human_owned)
        self.assertFalse(advisor.get_conversation(other).human_owned)
        self.assertEqual(1, advisor.get_conversation(other).version)

    def test_database_settings_for_durability(self) -> None:
        store = self.open()
        self.assertEqual("wal", store._conn.execute("PRAGMA journal_mode").fetchone()[0])
        self.assertEqual(2, store._conn.execute("PRAGMA synchronous").fetchone()[0])
        self.assertEqual(1, store._conn.execute("PRAGMA foreign_keys").fetchone()[0])
        self.assertEqual(LATEST_VERSION, store._conn.execute("PRAGMA user_version").fetchone()[0])

    def test_database_from_newer_software_is_refused_and_connection_closed(self) -> None:
        self.open().close()
        raw = sqlite3.connect(self.path, isolation_level=None)
        raw.execute(f"PRAGMA user_version = {LATEST_VERSION + 1}")
        raw.close()
        with self.assertRaises(SchemaTooNewError):
            SqliteStore(self.path)

    def test_old_sqlite_is_refused(self) -> None:
        with mock.patch.object(sqlite3, "sqlite_version_info", (3, 36, 0)), self.assertRaises(MigrationError):
            SqliteStore(self.path)


if __name__ == "__main__":
    unittest.main()
