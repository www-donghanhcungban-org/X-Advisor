"""Outbox and sender worker: no duplicate sends, no blind retry, restore keeps sending off.

ROADMAP P0 11 and P0 12. The same contract runs against both stores.
"""

import tempfile
import threading
import unittest
from pathlib import Path

from x_advisor import (
    Advisor,
    ConversationKey,
    DeliveryOutcome,
    DeliveryRejectedError,
    DeliveryUncertainError,
    DraftState,
    InboundEvent,
    InMemoryStore,
    PolicyViolation,
    SendReceipt,
    SqliteStore,
)
from x_advisor.domain import Draft, OutboundMessage, Sender
from x_advisor.outbox import DispatchResult, OutboxEntry, OutboxState

LEASE = 1_000
KEY = ConversationKey("tenant-a", "mock", "account-a", "chat-a", "customer-a")


class Crash(BaseException):
    """Stands for a process dying: not an Exception, so nothing in the sender path may swallow it."""


class RecordingSender:
    def __init__(self, error: BaseException | None = None) -> None:
        self.messages: list[OutboundMessage] = []
        self.error = error

    def send(self, message: OutboundMessage) -> SendReceipt:
        self.messages.append(message)
        if self.error is not None:
            raise self.error
        return SendReceipt(f"provider-{len(self.messages)}")


def need(entry: OutboxEntry | None) -> OutboxEntry:
    if entry is None:
        raise AssertionError("expected an outbox entry")
    return entry


class OutboxContract:
    """Behavior every store and the worker must show. Subclasses supply ``make_store``."""

    def make_store(self) -> InMemoryStore | SqliteStore:
        raise NotImplementedError

    def setUp(self) -> None:
        self.store = self.make_store()
        self.advisor = Advisor(self.store)
        self.advisor.set_kill_switch(False)
        self.advisor.ingest(InboundEvent(KEY, "m1", "Cho tôi hỏi giờ mở cửa?"))
        self.sender = RecordingSender()

    def draft(self, content: str = "Mở cửa 08:00–17:00.") -> str:
        version = self.advisor.get_conversation(KEY).version
        return self.advisor.create_draft(KEY, content, expected_conversation_version=version).draft_id

    def approve(self, draft_id: str) -> OutboxEntry:
        revision = self.advisor.get_draft(draft_id).revision
        _, entry = self.advisor.approve_and_enqueue(
            draft_id, "operator-a", expected_revision=revision, expected_recipient=KEY
        )
        return entry

    def dispatch(self, owner: str = "w1", now: int = 0, sender: Sender | None = None) -> DispatchResult:
        return self.advisor.dispatch_next(sender or self.sender, owner=owner, now_ms=now, lease_ms=LEASE)

    def shadow(self, name: str, replacement: object) -> None:
        """Replace a store method on this instance for one test; the original returns afterwards."""
        setattr(self.store, name, replacement)
        self.addCleanup(lambda: self.store.__dict__.pop(name, None))

    def first_read_returns(self, snapshot: Draft) -> None:
        """Make the worker's first read of a draft return an older view, as if a change landed after it."""
        original = self.store.get_draft
        calls = {"count": 0}

        def get_draft(draft_id: str) -> Draft | None:
            calls["count"] += 1
            return snapshot if calls["count"] == 1 else original(draft_id)

        self.shadow("get_draft", get_draft)

    # --- store level -------------------------------------------------------------------------

    def test_an_entry_is_unique_per_draft_revision_and_needs_a_real_draft(self) -> None:
        draft_id = self.draft()
        entry = self.approve(draft_id)
        self.assertIs(OutboxState.QUEUED, entry.state)
        self.assertIsNone(self.store.enqueue_outbox(draft_id, 1))
        self.assertEqual(1, len(self.store.list_outbox(OutboxState.QUEUED)))
        with self.assertRaises(ValueError):
            self.store.enqueue_outbox("no-such-draft", 1)

    def test_leases_are_fifo_fenced_and_expire(self) -> None:
        first = self.approve(self.draft("Một"))
        leased = need(self.store.lease_outbox("w1", 0, LEASE, 5))
        self.assertEqual((first.outbox_id, "w1", 1), (leased.outbox_id, leased.lease_owner, leased.attempts))
        self.assertIsNone(self.store.lease_outbox("w2", LEASE - 1, LEASE, 5))
        taken = need(self.store.lease_outbox("w2", LEASE, LEASE, 5))
        self.assertEqual(2, taken.attempts)
        self.assertFalse(self.store.finish_outbox(leased, OutboxState.SENT, "late"))
        self.assertTrue(self.store.finish_outbox(taken, OutboxState.SENT, "ok"))
        self.assertIsNone(self.store.lease_outbox("w3", 10 * LEASE, LEASE, 5))

    def test_an_entry_leased_too_often_is_held_not_retried_forever(self) -> None:
        entry = self.approve(self.draft())
        now = 0
        for _ in range(2):
            self.assertIsNotNone(self.store.lease_outbox("w1", now, LEASE, 2))
            now += LEASE
        self.assertIsNone(self.store.lease_outbox("w1", now, LEASE, 2))
        held = need(self.store.get_outbox(entry.outbox_id))
        self.assertEqual((OutboxState.HELD, "max_attempts_exceeded"), (held.state, held.note))

    def test_only_final_states_can_finish_an_entry(self) -> None:
        self.approve(self.draft())
        leased = need(self.store.lease_outbox("w1", 0, LEASE, 5))
        for state in (OutboxState.QUEUED, OutboxState.LEASED):
            with self.subTest(state=state), self.assertRaises(ValueError):
                self.store.finish_outbox(leased, state, "x")

    # --- worker level ------------------------------------------------------------------------

    def test_an_approved_draft_is_sent_exactly_once_with_its_exact_content(self) -> None:
        draft_id = self.draft()
        entry = self.approve(draft_id)
        result = self.dispatch()
        self.assertEqual("sent", result.outcome)
        self.assertEqual(["Mở cửa 08:00–17:00."], [m.content for m in self.sender.messages])
        self.assertEqual(f"{draft_id}:1", self.sender.messages[0].operation_id)
        self.assertEqual(KEY, self.sender.messages[0].recipient)
        self.assertIs(OutboxState.SENT, need(self.store.get_outbox(entry.outbox_id)).state)
        self.assertEqual("idle", self.dispatch(now=1).outcome)
        self.assertEqual(1, len(self.sender.messages))

    def test_nothing_is_leased_or_sent_while_the_kill_switch_is_on(self) -> None:
        self.approve(self.draft())
        self.store.set_kill_switch(True)  # pause without the cancelling side effect of the Advisor method
        self.assertEqual("paused", self.dispatch().outcome)
        self.assertEqual([], self.sender.messages)
        self.assertEqual(1, len(self.store.list_outbox(OutboxState.QUEUED)))
        self.store.set_kill_switch(False)
        self.assertEqual("sent", self.dispatch(now=1).outcome)

    def test_a_worker_that_died_before_sending_is_replaced_without_a_duplicate(self) -> None:
        self.approve(self.draft())
        self.assertIsNotNone(self.store.lease_outbox("dead-worker", 0, LEASE, 5))  # leased, then died
        self.assertEqual("idle", self.dispatch("w2", now=LEASE - 1).outcome)
        self.assertEqual("sent", self.dispatch("w2", now=LEASE).outcome)
        self.assertEqual(1, len(self.sender.messages))

    def test_a_crash_after_the_sending_mark_never_resends_and_holds_the_conversation(self) -> None:
        draft_id = self.draft()
        entry = self.approve(draft_id)
        with self.assertRaises(Crash):
            self.dispatch("w1", sender=RecordingSender(Crash()))
        self.assertIs(DraftState.SENDING, self.advisor.get_draft(draft_id).state)
        later = self.dispatch("w2", now=LEASE)
        self.assertEqual("held", later.outcome)
        self.assertEqual([], self.sender.messages)  # the replacement worker never called a sender
        held = need(self.store.get_outbox(entry.outbox_id))
        self.assertEqual((OutboxState.HELD, "unresolved_delivery"), (held.state, held.note))
        self.assertTrue(self.store.has_unresolved_delivery(KEY))

    def test_a_crash_after_the_send_but_before_the_entry_is_finished_does_not_resend(self) -> None:
        draft_id = self.draft()
        entry = self.approve(draft_id)
        original = self.store.finish_outbox

        def die(*args: object, **kwargs: object) -> bool:
            raise Crash

        self.store.finish_outbox = die  # type: ignore[method-assign,assignment]
        try:
            with self.assertRaises(Crash):
                self.dispatch("w1")
        finally:
            self.store.finish_outbox = original  # type: ignore[method-assign]
        self.assertIs(DraftState.SENT, self.advisor.get_draft(draft_id).state)
        later = self.dispatch("w2", now=LEASE)
        self.assertEqual("sent", later.outcome)
        self.assertEqual(1, len(self.sender.messages))
        self.assertEqual("already_sent", need(self.store.get_outbox(entry.outbox_id)).note)

    def test_an_unknown_outcome_is_held_and_never_retried(self) -> None:
        draft_id = self.draft()
        entry = self.approve(draft_id)
        sender = RecordingSender(DeliveryUncertainError("response lost"))
        self.assertEqual("held", self.dispatch(sender=sender).outcome)
        self.assertEqual(DraftState.DELIVERY_UNKNOWN, self.advisor.get_draft(draft_id).state)
        self.assertEqual("delivery_uncertain", need(self.store.get_outbox(entry.outbox_id)).note)
        self.assertEqual("idle", self.dispatch(now=10 * LEASE, sender=sender).outcome)
        self.assertEqual(1, len(sender.messages))

    def test_a_rejected_send_fails_the_entry_without_retrying(self) -> None:
        entry = self.approve(self.draft())
        sender = RecordingSender(DeliveryRejectedError("blocked by user"))
        self.assertEqual("failed", self.dispatch(sender=sender).outcome)
        self.assertEqual("sender_rejected", need(self.store.get_outbox(entry.outbox_id)).note)
        self.assertEqual("idle", self.dispatch(now=10 * LEASE, sender=sender).outcome)

    def test_an_entry_for_an_older_revision_never_sends_the_newer_text(self) -> None:
        draft_id = self.draft("Bản đầu")
        old = self.approve(draft_id)
        self.advisor.revise_draft(draft_id, "Bản sửa", expected_revision=1, expected_recipient=KEY)
        new = self.approve(draft_id)
        self.assertNotEqual(old.outbox_id, new.outbox_id)
        first = self.dispatch()
        self.assertEqual("cancelled", first.outcome)
        self.assertEqual("superseded", need(self.store.get_outbox(old.outbox_id)).note)
        self.assertEqual([], self.sender.messages)
        self.assertEqual("sent", self.dispatch(now=1).outcome)
        self.assertEqual(["Bản sửa"], [m.content for m in self.sender.messages])

    def test_a_new_customer_message_or_a_takeover_cancels_the_entry_before_it_sends(self) -> None:
        draft_id = self.draft()
        entry = self.approve(draft_id)
        self.advisor.ingest(InboundEvent(KEY, "m2", "Tôi muốn hỏi thêm"))
        self.assertEqual("cancelled", self.dispatch().outcome)
        self.assertIn("not_approved", need(self.store.get_outbox(entry.outbox_id)).note)
        self.assertEqual([], self.sender.messages)
        draft2 = self.draft("Trả lời mới")
        entry2 = self.approve(draft2)
        self.advisor.takeover(KEY)
        self.assertEqual("cancelled", self.dispatch(now=1).outcome)
        self.assertEqual([], self.sender.messages)
        self.assertIn(need(self.store.get_outbox(entry2.outbox_id)).state, {OutboxState.CANCELLED})

    def test_approval_and_the_outbox_entry_are_written_in_one_transaction(self) -> None:
        draft_id = self.draft()
        original = self.store.enqueue_outbox

        def broken(*args: object, **kwargs: object) -> object:
            raise RuntimeError("disk full")

        self.store.enqueue_outbox = broken  # type: ignore[method-assign,assignment]
        try:
            with self.assertRaises(RuntimeError):
                self.advisor.approve_and_enqueue(
                    draft_id, "operator-a", expected_revision=1, expected_recipient=KEY
                )
        finally:
            self.store.enqueue_outbox = original  # type: ignore[method-assign]
        if isinstance(self.store, SqliteStore):  # the in-memory store has no rollback by design
            self.assertIs(DraftState.DRAFT, self.advisor.get_draft(draft_id).state)

    # --- races between the read and the send -------------------------------------------------

    def test_send_refuses_a_revision_other_than_the_one_expected(self) -> None:
        draft_id = self.draft("Bản đầu")
        self.approve(draft_id)
        self.advisor.revise_draft(draft_id, "Bản sửa", expected_revision=1, expected_recipient=KEY)
        self.approve(draft_id)
        with self.assertRaisesRegex(PolicyViolation, "stale_draft_revision"):
            self.advisor.send(draft_id, self.sender, expected_recipient=KEY, expected_revision=1)
        self.assertEqual([], self.sender.messages)

    def test_an_entry_read_as_current_but_already_superseded_never_sends_the_newer_text(self) -> None:
        draft_id = self.draft("Bản đầu")
        old = self.approve(draft_id)
        stale_view = self.advisor.get_draft(draft_id)
        self.advisor.revise_draft(draft_id, "Bản sửa", expected_revision=1, expected_recipient=KEY)
        self.approve(draft_id)
        self.first_read_returns(stale_view)
        result = self.dispatch()
        self.assertEqual("cancelled", result.outcome)
        self.assertEqual("superseded", need(self.store.get_outbox(old.outbox_id)).note)
        self.assertEqual([], self.sender.messages)

    def test_the_entry_records_what_is_true_when_the_draft_was_sent_after_the_read(self) -> None:
        draft_id = self.draft()
        entry = self.approve(draft_id)
        stale_view = self.advisor.get_draft(draft_id)
        self.advisor.send(draft_id, self.sender, expected_recipient=KEY)  # sent outside the outbox
        self.first_read_returns(stale_view)
        second = RecordingSender()
        self.assertEqual("sent", self.dispatch(sender=second).outcome)
        self.assertEqual("already_sent", need(self.store.get_outbox(entry.outbox_id)).note)
        self.assertEqual([], second.messages)
        self.assertEqual(1, len(self.sender.messages))

    def test_pausing_between_the_check_and_the_send_sends_nothing_and_keeps_the_lease(self) -> None:
        entry = self.approve(self.draft())
        calls = {"count": 0}

        def flips_on_after_the_first_check() -> bool:
            calls["count"] += 1
            return calls["count"] > 1

        self.shadow("kill_switch", flips_on_after_the_first_check)
        result = self.dispatch()
        self.assertEqual("paused", result.outcome)
        self.assertEqual([], self.sender.messages)
        self.assertIs(OutboxState.LEASED, need(self.store.get_outbox(entry.outbox_id)).state)

    def test_an_operator_resolving_the_draft_during_the_send_holds_the_entry(self) -> None:
        draft_id = self.draft()
        entry = self.approve(draft_id)
        advisor = self.advisor

        class ResolvingSender:
            def send(self, message: OutboundMessage) -> SendReceipt:
                advisor.resolve_delivery(
                    draft_id,
                    outcome=DeliveryOutcome.NOT_SENT,
                    operator_id="operator-a",
                    evidence="nhân viên kiểm kênh thấy chưa gửi",
                    expected_recipient=KEY,
                )
                return SendReceipt("late-receipt")

        result = self.dispatch(sender=ResolvingSender())
        self.assertEqual("held", result.outcome)
        self.assertEqual("delivery_resolved_during_send", need(self.store.get_outbox(entry.outbox_id)).note)
        self.assertTrue(self.store.has_unresolved_delivery(KEY))
        # The result shows the draft as it is now, not the snapshot taken before the send (AUD-CODE-045).
        self.assertEqual(self.store.get_draft(draft_id), result.draft)

    # --- held entries ------------------------------------------------------------------------

    def hold_with_unknown_delivery(self) -> tuple[str, OutboxEntry]:
        draft_id = self.draft()
        entry = self.approve(draft_id)
        self.dispatch(sender=RecordingSender(DeliveryUncertainError("lost")))
        return draft_id, entry

    def test_a_held_entry_is_closed_with_the_truth_once_the_operator_resolves_the_draft(self) -> None:
        draft_id, entry = self.hold_with_unknown_delivery()
        self.assertEqual((), self.advisor.reconcile_outbox())  # still unknown: left alone
        self.advisor.resolve_delivery(
            draft_id,
            outcome=DeliveryOutcome.SENT,
            operator_id="operator-a",
            evidence="kênh xác nhận đã gửi",
            expected_recipient=KEY,
            provider_message_id="P-1",
        )
        closed = self.advisor.reconcile_outbox()
        self.assertEqual([entry.outbox_id], [item.outbox_id for item in closed])
        stored = need(self.store.get_outbox(entry.outbox_id))
        self.assertIs(OutboxState.SENT, stored.state)
        self.assertTrue((stored.note or "").startswith("reconciled_"))
        self.assertEqual((), self.advisor.reconcile_outbox())

    def test_a_held_entry_for_a_draft_confirmed_not_sent_becomes_failed(self) -> None:
        draft_id, entry = self.hold_with_unknown_delivery()
        self.advisor.resolve_delivery(
            draft_id,
            outcome=DeliveryOutcome.NOT_SENT,
            operator_id="operator-a",
            evidence="kênh xác nhận chưa gửi",
            expected_recipient=KEY,
        )
        self.advisor.reconcile_outbox()
        stored = need(self.store.get_outbox(entry.outbox_id))
        self.assertEqual((OutboxState.FAILED, "confirmed_not_sent"), (stored.state, stored.note))

    def test_an_entry_held_for_leasing_too_often_can_be_requeued_but_never_one_held_for_a_send(self) -> None:
        draft_id = self.draft()
        entry = self.approve(draft_id)
        now = 0
        for _ in range(3):  # two leases that expire, then the third finds the limit and holds it
            self.store.lease_outbox("w", now, LEASE, 2)
            now += LEASE
        self.assertEqual("max_attempts_exceeded", need(self.store.get_outbox(entry.outbox_id)).note)
        requeued = self.advisor.requeue_held_outbox(entry.outbox_id, "operator-a", expected_recipient=KEY)
        self.assertEqual((OutboxState.QUEUED, 0), (requeued.state, requeued.attempts))
        self.assertEqual("sent", self.dispatch(now=now).outcome)
        with self.assertRaisesRegex(PolicyViolation, "not_requeueable"):
            # The entry is no longer held.
            self.advisor.requeue_held_outbox(entry.outbox_id, "operator-a", expected_recipient=KEY)

        _, unknown = self.hold_with_unknown_delivery()
        with self.assertRaisesRegex(PolicyViolation, "not_requeueable"):
            self.advisor.requeue_held_outbox(unknown.outbox_id, "operator-a", expected_recipient=KEY)
        with self.assertRaisesRegex(PolicyViolation, "not_requeueable"):
            self.advisor.requeue_held_outbox(9999, "operator-a", expected_recipient=KEY)

    def test_releasing_a_held_entry_only_accepts_closing_or_requeueing(self) -> None:
        _, entry = self.hold_with_unknown_delivery()
        for state in (OutboxState.LEASED, OutboxState.HELD):
            with self.subTest(state=state), self.assertRaises(ValueError):
                self.store.release_held_outbox(entry.outbox_id, state, "x")
        self.assertTrue(self.store.release_held_outbox(entry.outbox_id, OutboxState.CANCELLED, "operator"))
        self.assertFalse(self.store.release_held_outbox(entry.outbox_id, OutboxState.CANCELLED, "again"))

    # --- restore -----------------------------------------------------------------------------

    def test_after_a_restore_sending_stays_off_until_deliveries_are_reconciled(self) -> None:
        draft_id = self.draft()
        entry = self.approve(draft_id)
        self.advisor.hold_after_restore()
        self.assertTrue(self.store.kill_switch())
        self.assertTrue(self.store.reconcile_pending())
        with self.assertRaisesRegex(PolicyViolation, "reconciliation_pending"):
            self.advisor.set_kill_switch(False)
        self.advisor.confirm_reconciled("operator-a", "đã đối chiếu lịch sử gửi với kênh")
        self.assertFalse(self.store.reconcile_pending())
        self.advisor.set_kill_switch(False)
        self.assertEqual("cancelled", self.dispatch().outcome)  # the old approval is not flushed
        self.assertEqual([], self.sender.messages)
        self.assertIs(OutboxState.CANCELLED, need(self.store.get_outbox(entry.outbox_id)).state)

    def test_reconciliation_cannot_be_confirmed_while_a_delivery_is_unresolved(self) -> None:
        draft_id = self.draft()
        self.approve(draft_id)
        self.dispatch(sender=RecordingSender(DeliveryUncertainError("lost")))
        self.advisor.hold_after_restore()
        with self.assertRaisesRegex(PolicyViolation, "unresolved_deliveries_remain"):
            self.advisor.confirm_reconciled("operator-a", "chưa xong")
        self.advisor.resolve_delivery(
            draft_id,
            outcome=DeliveryOutcome.NOT_SENT,
            operator_id="operator-a",
            evidence="kênh xác nhận chưa gửi",
            expected_recipient=KEY,
        )
        self.advisor.confirm_reconciled("operator-a", "đã đối chiếu")
        self.assertFalse(self.store.reconcile_pending())
        for bad in ("", "  "):
            with self.subTest(evidence=bad), self.assertRaises(ValueError):
                self.advisor.confirm_reconciled("operator-a", bad)


class InMemoryOutboxTests(OutboxContract, unittest.TestCase):
    def make_store(self) -> InMemoryStore:
        return InMemoryStore()


class SqliteOutboxTests(OutboxContract, unittest.TestCase):
    def make_store(self) -> SqliteStore:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        store = SqliteStore(Path(directory.name) / "outbox.sqlite3")
        self.addCleanup(store.close)
        return store


class SqliteRestartTests(unittest.TestCase):
    def test_a_restart_after_a_crash_keeps_the_hold_and_does_not_resend(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "restart.sqlite3"
            first = SqliteStore(path)
            advisor = Advisor(first)
            advisor.set_kill_switch(False)
            advisor.ingest(InboundEvent(KEY, "m1", "Xin chào"))
            draft_id = advisor.create_draft(
                KEY, "Chào bạn", expected_conversation_version=advisor.get_conversation(KEY).version
            ).draft_id
            advisor.approve_and_enqueue(draft_id, "operator-a", expected_revision=1, expected_recipient=KEY)
            with self.assertRaises(Crash):
                advisor.dispatch_next(RecordingSender(Crash()), owner="w1", now_ms=0, lease_ms=LEASE)
            first.close()

            second = SqliteStore(path)
            self.addCleanup(second.close)
            reopened = Advisor(second)
            sender = RecordingSender()
            result = reopened.dispatch_next(sender, owner="w2", now_ms=LEASE, lease_ms=LEASE)
            self.assertEqual("held", result.outcome)
            self.assertEqual([], sender.messages)
            self.assertIs(DraftState.SENDING, reopened.get_draft(draft_id).state)

    def test_concurrent_workers_on_separate_connections_lease_every_entry_exactly_once(self) -> None:
        entries, workers = 24, 4
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "race.sqlite3"
            seed = SqliteStore(path)
            advisor = Advisor(seed)
            advisor.ingest(InboundEvent(KEY, "m1", "Xin chào"))
            version = advisor.get_conversation(KEY).version
            for number in range(entries):
                draft_id = advisor.create_draft(
                    KEY, f"Trả lời {number}", expected_conversation_version=version
                ).draft_id
                advisor.approve_and_enqueue(
                    draft_id, "operator-a", expected_revision=1, expected_recipient=KEY
                )
            seed.close()

            start = threading.Barrier(workers)
            leased: list[list[int]] = [[] for _ in range(workers)]
            errors: list[BaseException] = []

            def work(index: int) -> None:
                try:
                    store = SqliteStore(path)  # a store stays on the thread that created it
                    try:
                        start.wait(timeout=10)
                        while (entry := store.lease_outbox(f"worker-{index}", 0, LEASE, 5)) is not None:
                            leased[index].append(entry.outbox_id)
                    finally:
                        store.close()
                # BLE001: có chủ ý; lỗi của luồng phụ được gom lại và báo ở luồng chính bên dưới.
                except BaseException as exc:  # noqa: BLE001
                    errors.append(exc)

            threads = [threading.Thread(target=work, args=(index,)) for index in range(workers)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=30)
            self.assertEqual([], errors)
            every = [outbox_id for chunk in leased for outbox_id in chunk]
            self.assertEqual(entries, len(every))
            self.assertEqual(entries, len(set(every)))


if __name__ == "__main__":
    unittest.main()
