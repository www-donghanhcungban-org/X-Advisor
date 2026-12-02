"""Run the workflow test suites unchanged against SqliteStore, then test the store itself."""

import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import test_hardening
import test_workflow
import x_advisor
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
from x_advisor.sqlite_store import SqliteStore, _enable_wal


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

    def test_cited_sources_survive_reopen_and_a_record_without_them_reads_as_none(self) -> None:
        first = Advisor(self.open(), id_factory=lambda: "draft-1")
        first.receive(InboundEvent(self.key, "e1", "Giờ mở cửa?"))
        provenance = Provenance(
            "tenant-a", "dep-1", "model-x", "p1", "kb-2", source_refs=("faq:hours@1", "product:sku-1@2")
        )
        first.create_draft(self.key, "Mở cửa 08:00.", expected_conversation_version=1, provenance=provenance)
        stored = Advisor(self.open()).get_draft("draft-1").provenance
        self.assertEqual(("faq:hours@1", "product:sku-1@2"), stored.source_refs if stored else None)

        # A row written before source_refs existed has no such key in its JSON.
        raw = sqlite3.connect(self.path)
        self.addCleanup(raw.close)
        legacy = '{"tenant_id": "tenant-a", "deployment_id": "dep-1", "model_id": "model-x", '
        legacy += '"prompt_version": "p1", "knowledge_revision": "kb-2"}'
        raw.execute("UPDATE drafts SET provenance_json = ? WHERE draft_id = 'draft-1'", (legacy,))
        raw.commit()
        old = Advisor(self.open()).get_draft("draft-1").provenance
        self.assertIsNotNone(old)
        self.assertEqual((), old.source_refs if old else None)

        # A corrupt value is refused, not turned into a tuple of characters.
        raw.execute(
            "UPDATE drafts SET provenance_json = ? WHERE draft_id = 'draft-1'",
            (legacy[:-1] + ', "source_refs": "faq:1"}',),
        )
        raw.commit()
        with self.assertRaises(ValueError):
            Advisor(self.open()).get_draft("draft-1")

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
            expected_recipient=self.key,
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
        opened: list[sqlite3.Connection] = []
        real_connect = sqlite3.connect

        def recording_connect(*args, **kwargs):
            opened.append(real_connect(*args, **kwargs))
            return opened[-1]

        with mock.patch.object(sqlite3, "connect", recording_connect), self.assertRaises(SchemaTooNewError):
            SqliteStore(self.path)
        self.assertEqual(1, len(opened))
        with self.assertRaises(sqlite3.ProgrammingError):  # "Cannot operate on a closed database"
            opened[0].execute("SELECT 1")

    def test_foreign_database_is_refused_and_left_untouched(self) -> None:
        raw = sqlite3.connect(self.path, isolation_level=None)
        raw.execute("CREATE TABLE invoices (id INTEGER PRIMARY KEY, total INTEGER)")
        mode_before = raw.execute("PRAGMA journal_mode").fetchone()[0]
        raw.close()
        with self.assertRaisesRegex(MigrationError, "other tables"):
            SqliteStore(self.path)
        check = sqlite3.connect(self.path, isolation_level=None)
        self.addCleanup(check.close)
        names = {row[0] for row in check.execute("SELECT name FROM sqlite_master")}
        self.assertEqual({"invoices"}, names)
        self.assertEqual(0, check.execute("PRAGMA user_version").fetchone()[0])
        self.assertEqual(mode_before, check.execute("PRAGMA journal_mode").fetchone()[0])

    def test_records_written_before_the_stricter_text_rules_stay_readable(self) -> None:
        # Review of PR 14: rows the previous version accepted (NUL in a message, a zero-width
        # conversation ID) must not break takeover or the kill switch after an upgrade.
        key = ConversationKey("tenant-a", "mock", "account-a", "chat-a", "customer-a")
        store = self.open()
        advisor = Advisor(store)
        advisor.receive(InboundEvent(key, "e1", "xin chào"))
        advisor.set_kill_switch(False)
        store.close()
        raw = sqlite3.connect(self.path, isolation_level=None)
        raw.execute("PRAGMA foreign_keys = OFF")
        raw.execute("UPDATE events SET text = ?", ("xin ch\x00ao",))
        raw.execute("UPDATE conversations SET conversation_id = ?", ("​",))
        raw.execute("UPDATE events SET conversation_id = ?", ("​",))
        raw.close()
        legacy = ConversationKey("tenant-a", "mock", "account-a", "​", "customer-a")
        reopened_store = self.open()
        reopened = Advisor(reopened_store)
        reopened.takeover(legacy)
        self.assertTrue(reopened.get_conversation(legacy).human_owned)
        self.assertFalse(reopened_store.kill_switch())
        reopened.set_kill_switch(True)
        self.assertTrue(reopened_store.kill_switch())

    def test_foreign_database_with_a_schema_version_is_refused_before_any_change(self) -> None:
        # AUD-DATA-001: a stranger's file claiming version 1 (or a newer one) must not get WAL.
        for version, error in ((1, MigrationError), (LATEST_VERSION + 6, SchemaTooNewError)):
            with self.subTest(version=version):
                path = f"{self.path}.v{version}"
                raw = sqlite3.connect(path, isolation_level=None)
                raw.execute("CREATE TABLE invoices (id INTEGER PRIMARY KEY, total INTEGER)")
                raw.execute(f"PRAGMA user_version = {version}")
                self.assertEqual("delete", raw.execute("PRAGMA journal_mode").fetchone()[0])
                raw.close()
                with self.assertRaises(error):
                    SqliteStore(path)
                check = sqlite3.connect(path, isolation_level=None)
                self.addCleanup(check.close)
                self.assertEqual("delete", check.execute("PRAGMA journal_mode").fetchone()[0])
                self.assertEqual(version, check.execute("PRAGMA user_version").fetchone()[0])
                names = {row[0] for row in check.execute("SELECT name FROM sqlite_master")}
                self.assertEqual({"invoices"}, names)

    def test_lookalike_and_negative_version_databases_are_refused_untouched(self) -> None:
        # Review of PR 14: a lone schema_migrations table, or user_version -1, is not our database.
        cases = {
            "lookalike": ("CREATE TABLE schema_migrations (version INTEGER)", 1),
            "negative": ("CREATE TABLE invoices (id INTEGER)", -1),
        }
        for name, (statement, version) in cases.items():
            with self.subTest(case=name):
                path = f"{self.path}.{name}"
                raw = sqlite3.connect(path, isolation_level=None)
                raw.execute(statement)
                raw.execute(f"PRAGMA user_version = {version}")
                raw.close()
                with self.assertRaises(MigrationError):
                    SqliteStore(path)
                check = sqlite3.connect(path, isolation_level=None)
                self.addCleanup(check.close)
                self.assertEqual("delete", check.execute("PRAGMA journal_mode").fetchone()[0])
                self.assertEqual(version, check.execute("PRAGMA user_version").fetchone()[0])
                tables = {r[0] for r in check.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
                self.assertNotIn("conversations", tables)

    def test_empty_and_fully_downgraded_databases_are_accepted(self) -> None:
        sqlite3.connect(self.path).close()  # empty file
        store = self.open()
        store.close()
        from x_advisor.migrations import migrate

        raw = sqlite3.connect(self.path, isolation_level=None)
        migrate(raw, target=0, allow_data_loss=True)
        raw.close()  # only the schema_migrations log table remains at version 0
        self.assertEqual(LATEST_VERSION, self.open()._conn.execute("PRAGMA user_version").fetchone()[0])

    def test_wal_switch_retries_busy_errors_until_the_timeout(self) -> None:
        class Busy:
            def __init__(self, failures: int, message: str = "database is locked") -> None:
                self.failures, self.message, self.calls = failures, message, 0

            def execute(self, statement: str) -> None:
                self.calls += 1
                if self.calls <= self.failures:
                    raise sqlite3.OperationalError(self.message)

        recovering = Busy(failures=3)
        _enable_wal(recovering, 5.0)  # type: ignore[arg-type]
        self.assertEqual(4, recovering.calls)

        stuck = Busy(failures=10**9)
        with self.assertRaisesRegex(sqlite3.OperationalError, "locked"):
            _enable_wal(stuck, 0.1)  # type: ignore[arg-type]
        self.assertGreater(stuck.calls, 1)

        broken = Busy(failures=1, message="disk I/O error")
        with self.assertRaisesRegex(sqlite3.OperationalError, "disk I/O"):
            _enable_wal(broken, 5.0)  # type: ignore[arg-type]
        self.assertEqual(1, broken.calls)

    def test_many_processes_can_open_a_brand_new_database_at_once(self) -> None:
        """Smoke test with real processes; it is probabilistic, the retry logic is tested above."""
        script = (
            "import sys, time, pathlib\n"
            "from x_advisor.sqlite_store import SqliteStore\n"
            "db, go = sys.argv[1], pathlib.Path(sys.argv[2])\n"
            "deadline = time.monotonic() + 20\n"
            "while not go.exists() and time.monotonic() < deadline:\n"
            "    time.sleep(0.001)\n"
            "SqliteStore(db).close()\n"
        )
        env = {**os.environ, "PYTHONPATH": str(Path(x_advisor.__file__).resolve().parent.parent)}
        failures: list[str] = []
        for round_number in range(3):
            db = self.path.with_name(f"fresh-{round_number}.sqlite3")
            go = self.path.with_name(f"go-{round_number}")
            procs = [
                subprocess.Popen(
                    [sys.executable, "-c", script, str(db), str(go)],
                    env=env,
                    stderr=subprocess.PIPE,
                    text=True,
                )
                for _ in range(10)
            ]
            go.touch()
            for proc in procs:
                _, stderr = proc.communicate(timeout=60)
                if proc.returncode != 0:
                    failures.append(stderr.strip().splitlines()[-1] if stderr.strip() else "exit")
        self.assertEqual([], failures)

    def test_old_sqlite_is_refused(self) -> None:
        with mock.patch.object(sqlite3, "sqlite_version_info", (3, 36, 0)), self.assertRaises(MigrationError):
            SqliteStore(self.path)


if __name__ == "__main__":
    unittest.main()
