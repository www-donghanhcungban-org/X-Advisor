"""Hàng rào cho các phát hiện của lượt rà delta 2026-12-05 (PLAN-harden-2026-12-05, T-301 trở đi)."""

import json
import os
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest import mock

from x_advisor import (
    Advisor,
    ConversationKey,
    DeliveryOutcome,
    DeliveryRejectedError,
    DraftState,
    InboundEvent,
    InMemoryStore,
    OpsLog,
    PolicyViolation,
    Provenance,
    SendReceipt,
    SqliteStore,
    backup_database,
    restore_database,
    trace_draft,
)
from x_advisor.jobs import MAX_ATTEMPTS_EXCEEDED, JobState
from x_advisor.review_console import Operator, ReviewConsole, make_console_server

KEY = ConversationKey("tenant-a", "mock", "account-a", "chat-1", "user-1")
POSIX = sys.platform != "win32"


class RestoreInterruptTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.directory = Path(self._tmp.name)
        self.live = self.directory / "live.sqlite3"
        self.store = SqliteStore(self.live)
        self.addCleanup(self.store.close)
        Advisor(self.store).receive(InboundEvent(KEY, "m1", "Giờ mở cửa?"))
        self.backup = self.directory / "backup.sqlite3"
        backup_database(self.live, self.backup)

    def test_an_interrupt_during_the_swap_puts_the_parked_log_back(self) -> None:
        wal = Path(f"{self.live}-wal")
        self.assertTrue(wal.exists())  # the open store holds a commit that is only in the log
        real_replace = os.replace

        def interrupted(source: str | os.PathLike[str], destination: str | os.PathLike[str]) -> None:
            if Path(destination) == self.live:  # the final swap, after the log was parked
                raise KeyboardInterrupt
            real_replace(source, destination)

        with mock.patch("x_advisor.ops.os.replace", interrupted), self.assertRaises(KeyboardInterrupt):
            restore_database(self.backup, self.live, replace=True)
        self.assertTrue(wal.exists(), "the write-ahead log must be back in place")
        self.assertEqual([], sorted(p.name for p in self.directory.glob("*.replaced")))
        self.assertEqual([], sorted(p.name for p in self.directory.glob("*.restoring*")))
        self.assertEqual("Giờ mở cửa?", Advisor(self.store).get_conversation(KEY).events[0].text)

    def test_an_interrupt_right_after_the_swap_does_not_bring_the_old_log_back(self) -> None:
        wal = Path(f"{self.live}-wal")
        self.assertTrue(wal.exists())
        real_replace = os.replace

        def interrupted_after(source: str | os.PathLike[str], destination: str | os.PathLike[str]) -> None:
            real_replace(source, destination)
            if Path(destination) == self.live:  # the swap is done, the signal arrives a moment later
                raise KeyboardInterrupt

        with mock.patch("x_advisor.ops.os.replace", interrupted_after), self.assertRaises(KeyboardInterrupt):
            restore_database(self.backup, self.live, replace=True)
        self.assertFalse(wal.exists(), "the old log must not sit next to the restored database")


@unittest.skipUnless(POSIX, "file modes are POSIX-only")
class FileModeTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.directory = Path(self._tmp.name)
        self.live = self.directory / "live.sqlite3"
        store = SqliteStore(self.live)
        Advisor(store).receive(InboundEvent(KEY, "m1", "Chào shop"))
        store.close()

    def mode(self, path: Path) -> int:
        return stat.S_IMODE(path.stat().st_mode)

    def test_a_backup_is_private_to_its_owner(self) -> None:
        previous = os.umask(0o022)
        self.addCleanup(os.umask, previous)
        backup = self.directory / "backup.sqlite3"
        backup_database(self.live, backup)
        self.assertEqual(0o600, self.mode(backup))

    def test_a_restore_keeps_the_mode_the_operator_gave_the_database(self) -> None:
        previous = os.umask(0o022)
        self.addCleanup(os.umask, previous)
        backup = self.directory / "backup.sqlite3"
        backup_database(self.live, backup)
        os.chmod(self.live, 0o600)
        restore_database(backup, self.live, replace=True)
        self.assertEqual(0o600, self.mode(self.live))

    def test_a_restore_to_a_new_path_is_private_too(self) -> None:
        previous = os.umask(0o022)
        self.addCleanup(os.umask, previous)
        backup = self.directory / "backup.sqlite3"
        backup_database(self.live, backup)
        target = self.directory / "fresh.sqlite3"
        restore_database(backup, target)
        self.assertEqual(0o600, self.mode(target))


class AuditTrailTests(unittest.TestCase):
    def test_a_flood_of_failed_sign_ins_cannot_push_approvals_out_of_the_log(self) -> None:
        log = OpsLog(capacity=10, volatile_capacity=5)
        log.record("console.approve", at_ms=1, operator_id="op-1", draft_id="d1")
        for index in range(1000):
            log.record("console.auth_failed", at_ms=2 + index, reason="bad_token")
        self.assertEqual(["console.approve"], [e.kind for e in log.events("console.approve") for _ in [0]])
        self.assertEqual(5, len(log.events("console.auth_failed")))
        kinds = [e.kind for e in log.events()]
        self.assertEqual("console.approve", kinds[0])  # order of arrival is kept across both rings

    def test_events_come_back_in_the_order_they_were_recorded(self) -> None:
        log = OpsLog(volatile_capacity=3)
        for at_ms, kind in enumerate(("console.approve", "console.auth_failed", "console.revise")):
            log.record(kind, at_ms=at_ms)
        self.assertEqual(
            ["console.approve", "console.auth_failed", "console.revise"], [e.kind for e in log.events()]
        )

    def test_names_that_look_like_credentials_are_refused(self) -> None:
        log = OpsLog()
        for name in (
            "auth",
            "auth_header",
            "pass",
            "passcode",
            "pw",
            "creds",
            "hmac",
            "sig",
            "dsn",
            "webhook_url",
        ):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "secret"):
                log.record("x", at_ms=0, **{name: "v"})
        for name in ("author_id", "passed", "keys_count", "idempotency_key", "session_id", "outcome"):
            with self.subTest(name=name):
                log.record("x", at_ms=0, **{name: "v"})


class ConsoleDraftIdTests(unittest.TestCase):
    def test_a_draft_whose_id_is_not_url_safe_can_still_be_approved(self) -> None:
        advisor = Advisor(InMemoryStore(), id_factory=lambda: "bản nháp 1")
        advisor.set_kill_switch(False)
        advisor.ingest(InboundEvent(KEY, "m1", "Giờ mở cửa?"))
        provenance = Provenance("tenant-a", "d", "m", "p1", "sha256:abc", source_refs=())
        advisor.create_draft(
            KEY,
            "Mở cửa 08:00.",
            expected_conversation_version=advisor.get_conversation(KEY).version,
            provenance=provenance,
        )
        console = ReviewConsole(advisor, operators={"op-key": Operator("op-1", frozenset({"tenant-a"}))})
        server = make_console_server(console)
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.handle_request)
        thread.start()
        self.addCleanup(thread.join, 5)
        body = json.dumps(
            {
                "revision": 1,
                "content": "Mở cửa 08:00.",
                "recipient": {
                    "tenant_id": "tenant-a",
                    "channel": "mock",
                    "channel_account_id": "account-a",
                    "conversation_id": "chat-1",
                    "customer_id": "user-1",
                },
            }
        ).encode()
        path = "/api/drafts/" + urllib.parse.quote("bản nháp 1", safe="") + "/approve"
        request = urllib.request.Request(
            f"http://127.0.0.1:{server.server_address[1]}{path}",
            data=body,
            method="POST",
            headers={"Authorization": "Bearer op-key", "Content-Type": "application/json"},
        )
        try:
            # S310: yêu cầu trỏ vào máy chủ loopback của chính test.
            with urllib.request.urlopen(request, timeout=5) as response:  # noqa: S310
                status = response.status
        except urllib.error.HTTPError as error:
            status = error.code
        self.assertEqual(200, status)
        self.assertEqual("approved", advisor.get_draft("bản nháp 1").state.value)


class DemoEncodingTests(unittest.TestCase):
    def test_the_demo_prints_on_an_ascii_only_terminal_instead_of_crashing(self) -> None:
        root = Path(__file__).resolve().parent.parent
        env = {**os.environ, "PYTHONPATH": str(root / "src"), "PYTHONIOENCODING": "cp1252"}
        result = subprocess.run(
            [sys.executable, "-m", "x_advisor", "demo"], env=env, capture_output=True, text=True, timeout=60
        )
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("offline", result.stdout)


class CustomerTextIntakeTests(unittest.TestCase):
    def test_a_harmless_control_character_does_not_make_the_message_vanish(self) -> None:
        advisor = Advisor(InMemoryStore())
        for index, char in enumerate(("\x0b", "\x0c", "\x85")):
            with self.subTest(char=repr(char)):
                event = InboundEvent(KEY, f"m{index}", f"Giờ mở cửa{char}hôm nay?")
                self.assertTrue(advisor.receive(event))
                self.assertNotIn(char, advisor.get_conversation(KEY).events[-1].text)

    def test_nul_and_surrogates_are_still_refused(self) -> None:
        advisor = Advisor(InMemoryStore())
        with self.assertRaises(ValueError):
            advisor.receive(InboundEvent(KEY, "m1", "chào\x00shop"))
        with self.assertRaises(ValueError):
            InboundEvent(KEY, "m2", "chào\ud800shop")


class RequeueTenantTests(unittest.TestCase):
    def test_an_operator_of_another_tenant_cannot_requeue_a_held_entry(self) -> None:
        from x_advisor import OutboxState, PolicyViolation

        store = InMemoryStore()
        advisor = Advisor(store, id_factory=lambda: "d1")
        advisor.set_kill_switch(False)
        advisor.ingest(InboundEvent(KEY, "m1", "Giờ mở cửa?"))
        provenance = Provenance("tenant-a", "d", "m", "p1", "sha256:abc", source_refs=())
        advisor.create_draft(
            KEY,
            "Mở cửa 08:00.",
            expected_conversation_version=advisor.get_conversation(KEY).version,
            provenance=provenance,
        )
        draft = advisor.get_draft("d1")
        entry = advisor.approve_and_enqueue("d1", "op-a", expected_revision=1, expected_recipient=KEY)[1]
        for now in (0, 100, 200):
            store.lease_outbox("w", now, 50, 2)
        held = store.get_outbox(entry.outbox_id)
        self.assertEqual((OutboxState.HELD, "max_attempts_exceeded"), (held.state, held.note))
        other = ConversationKey("tenant-b", "mock", "account-b", "chat-9", "user-9")
        with self.assertRaisesRegex(PolicyViolation, "recipient_mismatch"):
            advisor.requeue_held_outbox(entry.outbox_id, "op-b", expected_recipient=other)
        self.assertEqual(OutboxState.HELD, store.get_outbox(entry.outbox_id).state)
        self.assertEqual(
            OutboxState.QUEUED,
            advisor.requeue_held_outbox(entry.outbox_id, "op-a", expected_recipient=draft.key).state,
        )


class LateReceiptTests(unittest.TestCase):
    """AUD-CODE-008, 009, 011: an operator's reconciliation versus a result that arrives late."""

    def setUp(self) -> None:
        self.advisor = Advisor(InMemoryStore(), id_factory=lambda: "d1")
        self.advisor.set_kill_switch(False)
        self.advisor.ingest(InboundEvent(KEY, "m1", "Giờ mở cửa?"))
        draft = self.advisor.create_draft(
            KEY, "Mở cửa 08:00.", expected_conversation_version=self.advisor.get_conversation(KEY).version
        )
        self.draft = self.advisor.approve(
            draft.draft_id, "operator-a", expected_revision=draft.revision, expected_recipient=KEY
        )

    def not_sent(self) -> None:
        self.advisor.resolve_delivery(
            self.draft.draft_id,
            outcome=DeliveryOutcome.NOT_SENT,
            operator_id="operator-a",
            evidence="kênh chưa thấy tin",
            expected_recipient=KEY,
        )

    def send_while_operator_resolves(self, outcome: Exception | SendReceipt) -> None:
        advisor = self.advisor
        late = self

        class Sender:
            def send(self, message: object) -> SendReceipt:
                late.not_sent()
                if isinstance(outcome, Exception):
                    raise outcome
                return outcome

        with self.assertRaisesRegex(PolicyViolation, "delivery_resolved_during_send"):
            advisor.send(self.draft.draft_id, Sender(), expected_recipient=KEY)  # type: ignore[arg-type]

    def test_an_ambiguous_late_result_after_not_sent_keeps_the_conversation_held(self) -> None:
        self.send_while_operator_resolves(RuntimeError("socket closed"))
        final = self.advisor.get_draft(self.draft.draft_id)
        self.assertIs(DraftState.DELIVERY_UNKNOWN, final.state)
        self.assertEqual("late_unknown_after_resolution", final.failure_reason)
        self.assertTrue(self.advisor._store.has_unresolved_delivery(KEY))

    def test_a_late_rejection_after_not_sent_agrees_with_the_operator(self) -> None:
        self.send_while_operator_resolves(DeliveryRejectedError("no"))
        final = self.advisor.get_draft(self.draft.draft_id)
        self.assertIs(DraftState.FAILED, final.state)
        self.assertFalse(self.advisor._store.has_unresolved_delivery(KEY))

    def test_not_sent_cannot_be_recorded_over_a_provider_receipt(self) -> None:
        self.send_while_operator_resolves(SendReceipt("REAL-1"))
        with self.assertRaisesRegex(PolicyViolation, "provider_receipt_exists"):
            self.not_sent()
        final = self.advisor.get_draft(self.draft.draft_id)
        self.assertIs(DraftState.DELIVERY_UNKNOWN, final.state)
        self.assertTrue(self.advisor._store.has_unresolved_delivery(KEY))

    def test_the_trace_lists_the_earlier_resolutions(self) -> None:
        self.send_while_operator_resolves(SendReceipt("REAL-1"))
        self.advisor.resolve_delivery(
            self.draft.draft_id,
            outcome=DeliveryOutcome.SENT,
            operator_id="operator-b",
            evidence="id khớp kênh",
            expected_recipient=KEY,
        )
        trace = trace_draft(self.advisor, self.draft.draft_id)
        self.assertEqual({"outcome": "sent", "operator_id": "operator-b"}, trace.resolution)
        self.assertEqual([{"outcome": "not_sent", "operator_id": "operator-a"}], trace.earlier_resolutions)

    def test_resolving_again_keeps_the_earlier_resolution(self) -> None:
        self.send_while_operator_resolves(SendReceipt("REAL-1"))
        self.advisor.resolve_delivery(
            self.draft.draft_id,
            outcome=DeliveryOutcome.SENT,
            operator_id="operator-b",
            evidence="id khớp kênh",
            expected_recipient=KEY,
        )
        final = self.advisor.get_draft(self.draft.draft_id)
        self.assertEqual(
            ("operator-b", DeliveryOutcome.SENT), (final.resolution.operator_id, final.resolution.outcome)
        )  # type: ignore[union-attr]
        self.assertEqual(
            [("operator-a", DeliveryOutcome.NOT_SENT)],
            [(r.operator_id, r.outcome) for r in final.earlier_resolutions],
        )

    def test_a_typed_provider_id_cannot_replace_the_real_one_from_the_late_receipt(self) -> None:
        self.send_while_operator_resolves(SendReceipt("REAL-1"))
        with self.assertRaisesRegex(PolicyViolation, "provider_message_id_mismatch"):
            self.advisor.resolve_delivery(
                self.draft.draft_id,
                outcome=DeliveryOutcome.SENT,
                operator_id="operator-b",
                evidence="gõ tay",
                provider_message_id="TYPED-2",
                expected_recipient=KEY,
            )
        self.advisor.resolve_delivery(  # no id typed: the receipt's own id is kept
            self.draft.draft_id,
            outcome=DeliveryOutcome.SENT,
            operator_id="operator-b",
            evidence="id khớp kênh",
            expected_recipient=KEY,
        )
        self.assertEqual("REAL-1", self.advisor.get_draft(self.draft.draft_id).provider_message_id)

    def test_the_resolution_history_survives_sqlite(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        store = SqliteStore(Path(directory.name) / "late.sqlite3")
        self.addCleanup(store.close)
        advisor = Advisor(store, id_factory=lambda: "d1")
        advisor.set_kill_switch(False)
        advisor.ingest(InboundEvent(KEY, "m1", "Giờ mở cửa?"))
        draft = advisor.create_draft(
            KEY, "Mở cửa 08:00.", expected_conversation_version=advisor.get_conversation(KEY).version
        )
        advisor.approve(draft.draft_id, "operator-a", expected_revision=1, expected_recipient=KEY)

        class Sender:
            def send(self, message: object) -> SendReceipt:
                advisor.resolve_delivery(
                    "d1",
                    outcome=DeliveryOutcome.NOT_SENT,
                    operator_id="operator-a",
                    evidence="chưa thấy",
                    expected_recipient=KEY,
                )
                return SendReceipt("REAL-1")

        with self.assertRaises(PolicyViolation):
            advisor.send("d1", Sender(), expected_recipient=KEY)  # type: ignore[arg-type]
        advisor.resolve_delivery(
            "d1",
            outcome=DeliveryOutcome.SENT,
            operator_id="operator-b",
            evidence="khớp",
            expected_recipient=KEY,
        )
        final = advisor.get_draft("d1")
        self.assertEqual(["operator-a"], [r.operator_id for r in final.earlier_resolutions])
        self.assertEqual("operator-b", final.resolution.operator_id)  # type: ignore[union-attr]


class StoreParityTests(unittest.TestCase):
    """The two stores must answer alike for the same bad input (AUD-CODE-041, 043)."""

    def stores(self) -> list[tuple[str, InMemoryStore | SqliteStore]]:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        sqlite = SqliteStore(Path(directory.name) / "parity.sqlite3")
        self.addCleanup(sqlite.close)
        return [("memory", InMemoryStore()), ("sqlite", sqlite)]

    def seeded(self, store: InMemoryStore | SqliteStore) -> Advisor:
        advisor = Advisor(store, id_factory=lambda: "d1")
        advisor.set_kill_switch(False)
        advisor.ingest(InboundEvent(KEY, "m1", "Giờ mở cửa?"))
        provenance = Provenance("tenant-a", "d", "m", "p1", "sha256:abc", source_refs=())
        advisor.create_draft(
            KEY,
            "Mở cửa 08:00.",
            expected_conversation_version=advisor.get_conversation(KEY).version,
            provenance=provenance,
        )
        return advisor

    def test_settling_a_dead_job_works_once_and_only_for_a_dead_job_in_both(self) -> None:
        for name, store in self.stores():
            with self.subTest(store=name):
                advisor = self.seeded(store)
                job = advisor.next_job("w", 0, 10, 1)
                self.assertIsNotNone(job)
                self.assertFalse(store.settle_dead_job(job))  # type: ignore[arg-type]  # still leased, not dead
                self.assertIsNone(advisor.next_job("w", 100, 10, 1))  # attempts used up: now dead
                (dead,) = store.list_jobs(JobState.DEAD)
                self.assertTrue(store.settle_dead_job(dead))
                self.assertFalse(store.settle_dead_job(dead))
                self.assertEqual((), store.list_jobs(JobState.DEAD))
                settled = store.get_job(dead.job_id)
                self.assertIsNotNone(settled)
                self.assertEqual(
                    (JobState.DONE, MAX_ATTEMPTS_EXCEEDED),
                    (settled.state, settled.last_error),  # type: ignore[union-attr]
                )

    def test_a_job_for_another_customers_conversation_is_refused_by_both(self) -> None:
        other = ConversationKey("tenant-a", "mock", "account-a", "chat-1", "user-2")
        for name, store in self.stores():
            with self.subTest(store=name):
                self.seeded(store)
                with self.assertRaisesRegex(ValueError, "unknown conversation"):
                    store.add_job(other, "m1")  # same event id, wrong customer

    def test_out_of_range_arguments_are_refused_the_same_way_by_both(self) -> None:
        for name, store in self.stores():
            with self.subTest(store=name):
                self.seeded(store)
                for now_ms, lease_ms in ((2**70, 10), (2**63 - 5, 10), (0, 2**70)):
                    with self.assertRaises(ValueError):
                        store.lease_next_job("w", now_ms, lease_ms, 3)
                    with self.assertRaises(ValueError):
                        store.lease_outbox("w", now_ms, lease_ms, 3)
                for revision in (0, -1, 2**70):
                    with self.assertRaises(ValueError):
                        store.enqueue_outbox("d1", revision)


class JobOrderTests(unittest.TestCase):
    def test_jobs_run_in_the_order_the_events_arrived_even_after_a_bare_receive(self) -> None:
        for name, store in StoreParityTests.stores(self):  # type: ignore[arg-type]
            with self.subTest(store=name):
                advisor = Advisor(store)
                advisor.receive(InboundEvent(KEY, "e1", "Câu một"))  # stored, but no job yet
                advisor.ingest(InboundEvent(KEY, "e2", "Câu hai"))
                advisor.ingest(InboundEvent(KEY, "e1", "Câu một"))  # exact replay
                order = []
                for _ in range(3):
                    job = advisor.next_job("w", 0)
                    if job is not None:
                        order.append(job.event_id)
                        advisor.finish_job(job)
                self.assertEqual(["e1", "e2"], order)


class VacuumOrderTests(unittest.TestCase):
    def test_pending_drafts_keep_their_order_after_deletes_and_vacuum(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = SqliteStore(Path(directory) / "vac.sqlite3")
            self.addCleanup(store.close)
            ids = iter(f"d{n:03d}" for n in range(100))
            advisor = Advisor(store, id_factory=lambda: next(ids))
            advisor.set_kill_switch(False)
            for n in range(30):
                key = ConversationKey("tenant-a", "mock", "account-a", f"chat-{n}", "user-1")
                advisor.ingest(InboundEvent(key, "m1", "Chào"))
                advisor.create_draft(
                    key, "Xin chào", expected_conversation_version=advisor.get_conversation(key).version
                )
            store._conn.execute("DELETE FROM drafts WHERE rowid % 3 = 0")
            before = [d.draft_id for d in store.pending_drafts(None)]
            store._conn.execute("VACUUM")
            self.assertEqual(before, [d.draft_id for d in store.pending_drafts(None)])
            self.assertEqual(sorted(before), before)


if __name__ == "__main__":
    unittest.main()
