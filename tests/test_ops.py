"""Operations: trace without secrets, budgets, auth alerts, backup and a restore that starts held.

ROADMAP P0 12, offline fixture level.
"""

import json
import os
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from x_advisor import (
    Advisor,
    ConversationKey,
    DraftState,
    InboundEvent,
    OutboundMessage,
    OutboxState,
    Provenance,
    SendReceipt,
    SqliteStore,
    UnknownDraftError,
)
from x_advisor.domain import content_digest
from x_advisor.migrations import LATEST_VERSION
from x_advisor.ops import (
    AuthFailureMonitor,
    BudgetExceededError,
    BudgetTracker,
    OpsLog,
    RestoreError,
    backup_database,
    credential_status,
    restore_database,
    trace_draft,
)

DAY = 86_400_000
KEY = ConversationKey("tenant-a", "mock", "account-a", "chat-1", "user-1")
PROVENANCE = Provenance(
    "tenant-a", "deployment-1", "model-x", "p1", "sha256:abc", source_refs=("faq:hours@1", "product:sku-1@2")
)


class OpsLogTests(unittest.TestCase):
    def test_events_keep_their_fields_in_order_and_the_log_is_bounded(self) -> None:
        log = OpsLog(capacity=3)
        for number in range(5):
            log.record("tick", at_ms=number, number=number, ok=True, label="x")
        self.assertEqual([2, 3, 4], [event.fields["number"] for event in log.events("tick")])
        self.assertEqual((), log.events("other"))

    def test_a_field_that_looks_like_a_secret_is_refused_so_it_can_never_be_logged(self) -> None:
        log = OpsLog()
        for name in (
            "token",
            "api_key",
            "Authorization",
            "client_secret",
            "password",
            "apiKey",
            "access_token",
            "session_cookie",
            "cookie",
            "private_key",
            "access_key",
            "pwd",
            "bearer",
            "signature",
            "key",
        ):
            with self.subTest(field=name), self.assertRaises(ValueError):
                log.record("x", at_ms=0, **{name: "value"})
        self.assertEqual((), log.events())

    def test_only_plain_values_of_modest_size_are_accepted(self) -> None:
        log = OpsLog()
        for bad in (
            {"value": [1]},
            {"value": {"a": 1}},
            {"value": None},
            {"value": "x" * 501},
            {"value": 1.5},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                log.record("x", at_ms=0, **bad)
        for bad_kind in ("", " x", 5):
            with self.subTest(kind=bad_kind), self.assertRaises(ValueError):
                log.record(bad_kind, at_ms=0)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            log.record("x", at_ms=-1)
        with self.assertRaises(ValueError):
            OpsLog(capacity=0)


class SentSender:
    def send(self, message: OutboundMessage) -> SendReceipt:
        return SendReceipt("provider-42")


class TraceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = SqliteStore(Path(self.directory.name) / "trace.sqlite3")
        self.addCleanup(self.store.close)
        self.advisor = Advisor(self.store, id_factory=lambda: "draft-1")
        self.advisor.set_kill_switch(False)

    def sent_draft(self, text: str = "Mở cửa 08:00–17:00.") -> str:
        self.advisor.ingest(InboundEvent(KEY, "m1", "Giờ mở cửa? Mật khẩu của tôi là hunter2"))
        draft = self.advisor.create_draft(
            KEY,
            text,
            expected_conversation_version=self.advisor.get_conversation(KEY).version,
            provenance=PROVENANCE,
        )
        self.advisor.approve_and_enqueue(
            draft.draft_id, "operator-a", expected_revision=1, expected_recipient=KEY
        )
        self.advisor.dispatch_next(SentSender(), owner="w1", now_ms=0)
        return draft.draft_id

    def test_a_send_can_be_traced_to_its_sources_model_approval_and_result(self) -> None:
        draft_id = self.sent_draft()
        trace = trace_draft(self.advisor, draft_id).as_dict()
        self.assertEqual(("sent", 1), (trace["state"], trace["revision"]))
        self.assertEqual("provider-42", trace["provider_message_id"])
        self.assertEqual(
            ("deployment-1", "model-x", "p1", "sha256:abc"),
            tuple(
                trace["provenance"][k]
                for k in ("deployment_id", "model_id", "prompt_version", "knowledge_revision")
            ),
        )
        self.assertEqual(["faq:hours@1", "product:sku-1@2"], trace["provenance"]["source_refs"])
        self.assertEqual(
            ("operator-a", 1), (trace["approval"]["approver_id"], trace["approval"]["draft_revision"])
        )
        self.assertEqual("sent", trace["outbox"][0]["state"])
        self.assertEqual(content_digest("Mở cửa 08:00–17:00."), trace["content_sha256"])
        self.assertEqual("tenant-a", trace["recipient"]["tenant_id"])

    def test_the_trace_carries_no_message_text_and_nothing_the_customer_typed(self) -> None:
        text = "Giá đặc biệt 123.456đ cho anh Nguyễn Văn A"
        draft_id = self.sent_draft(text)
        encoded = json.dumps(trace_draft(self.advisor, draft_id).as_dict(), ensure_ascii=False)
        for private in (text, "123.456", "Nguyễn", "hunter2", "Mật khẩu"):
            self.assertNotIn(private, encoded)
        self.assertEqual(len(text), json.loads(encoded)["content_length"])

    def test_a_draft_that_never_existed_cannot_be_traced(self) -> None:
        with self.assertRaises(UnknownDraftError):
            trace_draft(self.advisor, "no-such-draft")


class BudgetTests(unittest.TestCase):
    def test_a_tenant_spends_within_its_daily_limit_and_is_refused_beyond_it(self) -> None:
        budget = BudgetTracker({"tenant-a": 100})
        budget.charge("tenant-a", 60, now_ms=0)
        self.assertEqual(40, budget.remaining("tenant-a", now_ms=1))
        with self.assertRaises(BudgetExceededError):
            budget.charge("tenant-a", 41, now_ms=2)
        self.assertEqual(40, budget.remaining("tenant-a", now_ms=3))  # a refused charge costs nothing
        budget.charge("tenant-a", 40, now_ms=4)
        self.assertEqual(0, budget.remaining("tenant-a", now_ms=5))

    def test_the_limit_resets_each_utc_day_and_tenants_are_independent(self) -> None:
        budget = BudgetTracker({"tenant-a": 10, "tenant-b": 10})
        budget.charge("tenant-a", 10, now_ms=DAY - 1)
        self.assertEqual(10, budget.remaining("tenant-b", now_ms=DAY - 1))
        self.assertEqual(10, budget.remaining("tenant-a", now_ms=DAY))
        budget.charge("tenant-a", 10, now_ms=DAY)

    def test_a_tenant_without_a_budget_is_refused_and_a_zero_budget_allows_free_calls_only(self) -> None:
        budget = BudgetTracker({"tenant-a": 0})
        with self.assertRaises(BudgetExceededError):
            budget.charge("tenant-z", 0, now_ms=0)
        with self.assertRaises(BudgetExceededError):
            budget.remaining("tenant-z", now_ms=0)
        budget.charge("tenant-a", 0, now_ms=0)
        with self.assertRaises(BudgetExceededError):
            budget.charge("tenant-a", 1, now_ms=0)

    def test_a_warning_is_logged_once_per_day_at_eighty_percent_and_an_overrun_is_logged(self) -> None:
        log = OpsLog()
        budget = BudgetTracker({"tenant-a": 100}, log=log)
        budget.charge("tenant-a", 79, now_ms=0)
        self.assertEqual((), log.events("budget.warning"))
        budget.charge("tenant-a", 1, now_ms=1)
        budget.charge("tenant-a", 5, now_ms=2)
        self.assertEqual(1, len(log.events("budget.warning")))
        with self.assertRaises(BudgetExceededError):
            budget.charge("tenant-a", 100, now_ms=3)
        self.assertEqual(1, len(log.events("budget.exceeded")))
        budget.charge("tenant-a", 90, now_ms=DAY)
        self.assertEqual(2, len(log.events("budget.warning")))

    def test_bad_arguments_are_rejected(self) -> None:
        for limits in ({"": 1}, {"tenant-a": -1}, {"tenant-a": True}, {"tenant-a": 1.5}):
            with self.subTest(limits=limits), self.assertRaises(ValueError):
                BudgetTracker(limits)  # type: ignore[arg-type]
        budget = BudgetTracker({"tenant-a": 5})
        for cost in (-1, True, 1.5):
            with self.subTest(cost=cost), self.assertRaises(ValueError):
                budget.charge("tenant-a", cost, now_ms=0)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            budget.charge("tenant-a", 1, now_ms=-1)


class AuthMonitorTests(unittest.TestCase):
    def test_repeated_failures_from_one_source_raise_one_alert_per_burst(self) -> None:
        log = OpsLog()
        monitor = AuthFailureMonitor(threshold=3, window_ms=1_000, log=log)
        self.assertEqual([False, False, True, False], [monitor.failure("account-a", n) for n in range(4)])
        self.assertEqual(1, len(log.events("auth.failures_high")))
        self.assertEqual("account-a", log.events("auth.failures_high")[0].fields["source"])

    def test_old_failures_age_out_and_a_success_clears_the_count(self) -> None:
        monitor = AuthFailureMonitor(threshold=3, window_ms=1_000)
        monitor.failure("s", 0)
        monitor.failure("s", 500)
        self.assertFalse(monitor.failure("s", 1_600))  # the first two are now older than the window
        monitor.success("s")
        monitor.failure("s", 1_700)
        self.assertFalse(monitor.failure("s", 1_701))

    def test_sources_are_counted_separately_and_arguments_are_checked(self) -> None:
        monitor = AuthFailureMonitor(threshold=2, window_ms=1_000)
        monitor.failure("a", 0)
        self.assertFalse(monitor.failure("b", 1))
        self.assertTrue(monitor.failure("a", 2))
        for bad in ({"threshold": 0}, {"window_ms": 0}, {"threshold": True}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                AuthFailureMonitor(**{"threshold": 3, "window_ms": 1_000, **bad})  # type: ignore[arg-type]


class CredentialWatchTests(unittest.TestCase):
    def test_a_credential_is_ok_expiring_or_expired_with_exact_boundaries(self) -> None:
        expires, warn = 10_000, 1_000
        self.assertEqual("ok", credential_status(expires, 8_999, warn))
        self.assertEqual("expiring", credential_status(expires, 9_000, warn))
        self.assertEqual("expiring", credential_status(expires, 9_999, warn))
        self.assertEqual("expired", credential_status(expires, 10_000, warn))
        with self.assertRaises(ValueError):
            credential_status(expires, -1, warn)
        with self.assertRaises(ValueError):
            credential_status(True, 0, warn)  # type: ignore[arg-type]


def raw_value(path: Path, name: str) -> str | None:
    connection = sqlite3.connect(path)
    try:
        row = connection.execute("SELECT value FROM settings WHERE name = ?", (name,)).fetchone()
    finally:
        connection.close()
    return None if row is None else row[0]


class BackupRestoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.directory, ignore_errors=True))
        self.live = self.directory / "live.sqlite3"
        self.store = SqliteStore(self.live)
        self.advisor = Advisor(self.store, id_factory=lambda: "draft-1")
        self.advisor.set_kill_switch(False)
        self.advisor.ingest(InboundEvent(KEY, "m1", "Giờ mở cửa?"))
        self.advisor.create_draft(
            KEY,
            "Mở cửa 08:00–17:00.",
            expected_conversation_version=self.advisor.get_conversation(KEY).version,
            provenance=PROVENANCE,
        )
        self.advisor.approve_and_enqueue("draft-1", "operator-a", expected_revision=1, expected_recipient=KEY)

    def leftovers(self) -> list[str]:
        return sorted(p.name for p in self.directory.iterdir() if p.name.endswith((".partial", ".restoring")))

    def test_a_backup_taken_from_a_live_database_is_complete_and_consistent(self) -> None:
        backup = self.directory / "backup.sqlite3"
        backup_database(self.live, backup)  # the store above is still open and in WAL mode
        connection = sqlite3.connect(backup)
        self.addCleanup(connection.close)
        self.assertEqual([("ok",)], connection.execute("PRAGMA integrity_check").fetchall())
        self.assertEqual(1, connection.execute("SELECT COUNT(*) FROM drafts").fetchone()[0])
        self.assertEqual(1, connection.execute("SELECT COUNT(*) FROM outbox").fetchone()[0])
        self.assertEqual([], self.leftovers())
        with self.assertRaises(RestoreError):
            backup_database(self.live, backup)  # never overwrites an existing backup
        with self.assertRaises(RestoreError):
            backup_database(self.directory / "missing.sqlite3", self.directory / "other.sqlite3")

    def test_a_restored_database_is_already_held_when_it_first_appears(self) -> None:
        backup, target = self.directory / "backup.sqlite3", self.directory / "restored.sqlite3"
        backup_database(self.live, backup)
        seen: dict[str, str | None] = {}
        real_replace = os.replace

        def spy(source: str | os.PathLike[str], destination: str | os.PathLike[str]) -> None:
            seen["target_existed"] = str(Path(destination).exists())
            seen["kill_switch"] = raw_value(Path(source), "kill_switch")
            seen["reconcile_pending"] = raw_value(Path(source), "reconcile_pending")
            real_replace(source, destination)

        with mock.patch("x_advisor.ops.os.replace", spy):
            restore_database(backup, target)
        self.assertEqual({"target_existed": "False", "kill_switch": "1", "reconcile_pending": "1"}, seen)
        self.assertEqual([], self.leftovers())

    def test_a_failed_swap_leaves_the_live_database_and_its_log_untouched(self) -> None:
        backup = self.directory / "backup.sqlite3"
        backup_database(self.live, backup)
        wal = Path(f"{self.live}-wal")
        self.assertTrue(wal.exists())  # the open store has commits that are only in the log
        size = wal.stat().st_size
        real_replace = os.replace

        def failing(source: str | os.PathLike[str], destination: str | os.PathLike[str]) -> None:
            if Path(destination) == self.live:
                raise OSError("disk full")
            real_replace(source, destination)

        with mock.patch("x_advisor.ops.os.replace", failing), self.assertRaises(RestoreError):
            restore_database(backup, self.live, replace=True)
        self.assertTrue(wal.exists())
        self.assertEqual(size, wal.stat().st_size)
        self.assertEqual([], self.leftovers())
        self.assertEqual([], [p.name for p in self.directory.iterdir() if p.name.endswith(".replaced")])

    def test_after_a_restore_nothing_is_sent_until_the_history_is_reconciled(self) -> None:
        backup, target = self.directory / "backup.sqlite3", self.directory / "restored.sqlite3"
        backup_database(self.live, backup)
        restore_database(backup, target)
        restored = SqliteStore(target)
        self.addCleanup(restored.close)
        advisor = Advisor(restored)
        sender_calls: list[OutboundMessage] = []

        class Recording:
            def send(self, message: OutboundMessage) -> SendReceipt:
                sender_calls.append(message)
                return SendReceipt("p")

        self.assertEqual("paused", advisor.dispatch_next(Recording(), owner="w", now_ms=0).outcome)
        self.assertEqual("Giờ mở cửa?", advisor.get_conversation(KEY).events[0].text)  # history is kept
        self.assertIs(
            DraftState.CANCELLED, advisor.get_draft("draft-1").state
        )  # old approvals are not flushed
        with self.assertRaisesRegex(Exception, "reconciliation_pending"):
            advisor.set_kill_switch(False)
        advisor.confirm_reconciled("operator-a", "đã đối chiếu lịch sử gửi với kênh")
        advisor.set_kill_switch(False)
        result = advisor.dispatch_next(Recording(), owner="w", now_ms=0)
        self.assertEqual(("cancelled", []), (result.outcome, sender_calls))
        self.assertIs(OutboxState.CANCELLED, restored.list_outbox(OutboxState.CANCELLED)[0].state)

    def test_a_bad_backup_is_refused_and_leaves_the_target_untouched_and_no_debris(self) -> None:
        target = self.directory / "restored.sqlite3"
        garbage = self.directory / "garbage.sqlite3"
        garbage.write_bytes(b"this is not a database" * 100)
        foreign = self.directory / "foreign.sqlite3"
        other = sqlite3.connect(foreign)
        other.execute("CREATE TABLE unrelated (x INTEGER)")
        other.commit()
        other.close()
        newer = self.directory / "newer.sqlite3"
        backup_database(self.live, newer)
        raw = sqlite3.connect(newer)
        raw.execute(f"PRAGMA user_version = {LATEST_VERSION + 1}")
        raw.close()
        for name, path in (("garbage", garbage), ("foreign", foreign), ("newer", newer)):
            with self.subTest(case=name), self.assertRaises(RestoreError):
                restore_database(path, target)
            self.assertFalse(target.exists())
            self.assertEqual([], self.leftovers())
        with self.assertRaises(RestoreError):
            restore_database(self.directory / "missing.sqlite3", target)

    def test_an_existing_target_is_replaced_only_when_asked_and_its_stale_wal_goes_too(self) -> None:
        backup, target = self.directory / "backup.sqlite3", self.directory / "target.sqlite3"
        backup_database(self.live, backup)
        existing = SqliteStore(target)
        Advisor(existing).ingest(InboundEvent(KEY, "other", "Tin chỉ có ở tệp cũ"))
        existing.close()
        with self.assertRaises(RestoreError):
            restore_database(backup, target)
        (self.directory / "target.sqlite3-wal").write_bytes(b"stale")  # a leftover must not be replayed
        restore_database(backup, target, replace=True)
        restored = SqliteStore(target)
        self.addCleanup(restored.close)
        texts = [event.text for event in Advisor(restored).get_conversation(KEY).events]
        self.assertEqual(["Giờ mở cửa?"], texts)
        self.assertTrue(restored.kill_switch())


if __name__ == "__main__":
    unittest.main()
