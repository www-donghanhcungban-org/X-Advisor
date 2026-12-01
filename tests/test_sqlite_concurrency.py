"""Cross-connection and crash behavior of the SQLite-backed workflow.

Each thread opens its own ``SqliteStore`` on the same file, which is how separate
processes would share the database.
"""

import tempfile
import threading
import unittest
from pathlib import Path

from x_advisor import (
    Advisor,
    ConversationKey,
    DeliveryOutcome,
    DraftState,
    InboundEvent,
    PolicyViolation,
    SendReceipt,
)
from x_advisor.sqlite_store import SqliteStore

THREADS = 6


class Crash(BaseException):
    """Simulates the process dying inside the sender (not an ``Exception``)."""


class CountingSender:
    def __init__(self) -> None:
        self.messages: list[object] = []
        self._lock = threading.Lock()

    def send(self, message: object) -> SendReceipt:
        with self._lock:
            self.messages.append(message)
            return SendReceipt(f"m-{len(self.messages)}")


class ConcurrencyTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "advisor.sqlite3"
        self.key = ConversationKey("tenant-a", "mock", "account-a", "chat-a", "customer-a")
        self.stores: list[SqliteStore] = []
        self.addCleanup(lambda: [store.close() for store in self.stores])

    def advisor(self) -> Advisor:
        """Open a fresh connection; tests close it from the thread that owns it."""
        store = SqliteStore(self.path)
        self.stores.append(store)
        return Advisor(store, id_factory=lambda: "draft-1")

    def seed_approved_draft(self) -> None:
        base = self.advisor()
        base.set_kill_switch(False)
        base.receive(InboundEvent(self.key, "e1", "Xin chào"))
        draft = base.create_draft(self.key, "Trả lời", expected_conversation_version=1)
        base.approve(draft.draft_id, "operator-a", expected_revision=1, expected_recipient=self.key)

    def run_threads(self, work, count: int = THREADS) -> list[object]:
        """Run ``work(index, advisor)`` in threads started together; return results/exceptions."""
        barrier = threading.Barrier(count)
        results: list[object] = [None] * count

        def target(index: int) -> None:
            store = SqliteStore(self.path)
            try:
                barrier.wait(timeout=10)
                results[index] = work(index, Advisor(store))
            except Exception as exc:
                results[index] = exc
            finally:
                store.close()

        threads = [threading.Thread(target=target, args=(i,)) for i in range(count)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
            self.assertFalse(thread.is_alive(), "worker thread hung")
        return results

    def test_racing_sends_of_one_approved_draft_call_the_sender_exactly_once(self) -> None:
        self.seed_approved_draft()
        sender = CountingSender()

        results = self.run_threads(
            lambda i, advisor: advisor.send("draft-1", sender, expected_recipient=self.key),
        )

        winners = [r for r in results if not isinstance(r, Exception)]
        losers = [r for r in results if isinstance(r, Exception)]
        self.assertEqual(1, len(winners), results)
        self.assertEqual(1, len(sender.messages))
        self.assertEqual(THREADS - 1, len(losers))
        for error in losers:
            self.assertIsInstance(error, PolicyViolation)
        self.assertEqual(DraftState.SENT, self.advisor().get_draft("draft-1").state)

    def test_sender_runs_outside_any_transaction_so_the_database_stays_usable(self) -> None:
        self.seed_approved_draft()
        inside = threading.Event()
        release = threading.Event()
        observed: dict[str, object] = {}

        class SlowSender:
            def send(self, message: object) -> SendReceipt:
                inside.set()
                if not release.wait(timeout=10):
                    raise TimeoutError("test did not release the sender")
                return SendReceipt("m-1")

        outcome: list[object] = []

        def first_send() -> None:
            store = SqliteStore(self.path)
            try:
                outcome.append(Advisor(store).send("draft-1", SlowSender(), expected_recipient=self.key))
            except Exception as exc:
                outcome.append(exc)
            finally:
                store.close()

        thread = threading.Thread(target=first_send)
        thread.start()
        try:
            self.assertTrue(inside.wait(timeout=10))
            other = self.advisor()
            # The slow sender holds no lock: reads and writes from another connection work now.
            observed["state"] = other.get_draft("draft-1").state
            observed["received"] = other.receive(InboundEvent(self.key, "e2", "Tin mới trong lúc gửi"))
            with self.assertRaises(PolicyViolation):
                other.send("draft-1", CountingSender(), expected_recipient=self.key)
        finally:
            release.set()
            thread.join(timeout=15)

        self.assertEqual(DraftState.SENDING, observed["state"])
        self.assertTrue(observed["received"])
        self.assertEqual(DraftState.SENT, outcome[0].state)  # type: ignore[union-attr]
        # A message that arrived while sending does not recall it; it only blocks the next one.
        final = self.advisor()
        self.assertEqual(DraftState.SENT, final.get_draft("draft-1").state)
        # One bump when the send started, one for the message that arrived meanwhile.
        self.assertEqual(3, final.get_conversation(self.key).version)

    def test_crash_after_sending_mark_holds_the_conversation_after_reopen(self) -> None:
        self.seed_approved_draft()

        class DyingSender:
            def send(self, message: object) -> SendReceipt:
                raise Crash

        with self.assertRaises(Crash):
            self.advisor().send("draft-1", DyingSender(), expected_recipient=self.key)

        reopened = self.advisor()
        self.assertEqual(DraftState.SENDING, reopened.get_draft("draft-1").state)
        reopened.receive(InboundEvent(self.key, "e2", "Alô?"))
        replacement = Advisor(reopened._store, id_factory=lambda: "draft-2")
        draft = replacement.create_draft(
            self.key,
            "Trả lời mới",
            expected_conversation_version=reopened.get_conversation(self.key).version,
        )
        with self.assertRaisesRegex(PolicyViolation, "unresolved_delivery"):
            replacement.approve(
                draft.draft_id, "operator-a", expected_revision=1, expected_recipient=self.key
            )
        # The stuck draft is never retried automatically.
        with self.assertRaises(PolicyViolation):
            reopened.send("draft-1", CountingSender(), expected_recipient=self.key)

        resolved = reopened.resolve_delivery(
            "draft-1",
            outcome=DeliveryOutcome.NOT_SENT,
            operator_id="operator-a",
            evidence="Kênh không có tin",
            expected_recipient=self.key,
        )
        self.assertEqual(DraftState.FAILED, resolved.state)
        replacement.approve(draft.draft_id, "operator-a", expected_revision=1, expected_recipient=self.key)

    def test_racing_receive_of_the_same_event_is_stored_once(self) -> None:
        self.advisor().receive(InboundEvent(self.key, "e0", "mở đầu"))
        event = InboundEvent(self.key, "e1", "Cho tôi hỏi giờ mở cửa?")

        results = self.run_threads(lambda i, advisor: advisor.receive(event))

        self.assertEqual(1, results.count(True), results)
        self.assertEqual(THREADS - 1, results.count(False), results)
        conversation = self.advisor().get_conversation(self.key)
        self.assertEqual(2, conversation.version)
        self.assertEqual(["e0", "e1"], [item.event_id for item in conversation.events])

    def test_concurrent_distinct_events_lose_no_version_increments(self) -> None:
        self.advisor().receive(InboundEvent(self.key, "e0", "mở đầu"))

        results = self.run_threads(
            lambda i, advisor: advisor.receive(InboundEvent(self.key, f"event-{i}", f"tin {i}")),
        )

        self.assertEqual([True] * THREADS, results)
        conversation = self.advisor().get_conversation(self.key)
        self.assertEqual(THREADS + 1, conversation.version)
        self.assertEqual(THREADS + 1, len(conversation.events))

    def test_takeover_racing_a_new_message_leaves_consistent_state(self) -> None:
        self.seed_approved_draft()

        def work(index: int, advisor: Advisor) -> object:
            if index == 0:
                advisor.takeover(self.key)
                return "takeover"
            return advisor.receive(InboundEvent(self.key, f"late-{index}", "tin"))

        self.run_threads(work, count=4)

        final = self.advisor()
        conversation = final.get_conversation(self.key)
        self.assertTrue(conversation.human_owned)
        # 1 initial event + 3 late events + 1 takeover bump, regardless of interleaving.
        self.assertEqual(5, conversation.version)
        # Whichever order won, the approved draft can no longer be sent.
        draft = final.get_draft("draft-1")
        self.assertEqual(DraftState.CANCELLED, draft.state)
        with self.assertRaises(PolicyViolation):
            final.send("draft-1", CountingSender(), expected_recipient=self.key)


if __name__ == "__main__":
    unittest.main()
