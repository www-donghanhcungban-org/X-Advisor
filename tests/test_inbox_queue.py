"""Inbox, dedupe and a per-conversation job queue with leases and dead letters (ROADMAP P0 05).

The same contract runs against ``InMemoryStore`` and ``SqliteStore``. Time is always passed in
as ``now_ms``, so no test sleeps or reads a clock.
"""

import tempfile
import unittest
from pathlib import Path

from x_advisor import (
    Advisor,
    Conversation,
    ConversationKey,
    EventConflictError,
    InboundEvent,
    InMemoryStore,
    SqliteStore,
)
from x_advisor.jobs import Job, JobState

LEASE = 1_000


def key(chat: str = "chat-a", customer: str = "customer-a") -> ConversationKey:
    return ConversationKey("tenant-a", "mock", "account-a", chat, customer)


def need(job: Job | None) -> Job:
    """Narrow ``Job | None`` for the type checker; a missing job is a test failure."""
    if job is None:
        raise AssertionError("expected a job")
    return job


class QueueContract:
    """Behavior every store must show. Subclasses supply ``make_store``."""

    def make_store(self) -> InMemoryStore | SqliteStore:
        raise NotImplementedError

    def setUp(self) -> None:
        self.store = self.make_store()
        for chat in ("chat-a", "chat-b"):
            self.store.put_conversation(Conversation(key(chat)))

    def add(self, event_id: str, chat: str = "chat-a") -> Job:
        return need(self.store.add_job(key(chat), event_id))

    def maybe_lease(self, owner: str = "w1", now: int = 0, max_attempts: int = 3) -> Job | None:
        return self.store.lease_next_job(owner, now, LEASE, max_attempts)

    def lease(self, owner: str = "w1", now: int = 0, max_attempts: int = 3) -> Job:
        return need(self.maybe_lease(owner, now, max_attempts))

    def test_a_new_job_is_queued_and_a_duplicate_event_adds_none(self) -> None:
        job = self.add("e1")
        self.assertIs(JobState.QUEUED, job.state)
        self.assertEqual(0, job.attempts)
        self.assertIsNone(self.store.add_job(key(), "e1"))
        self.assertEqual(1, len(self.store.list_jobs(JobState.QUEUED)))
        self.assertEqual(job, self.store.get_job(job.job_id))

    def test_a_job_needs_an_existing_conversation(self) -> None:
        with self.assertRaises(ValueError):
            self.store.add_job(key("chat-missing"), "e1")

    def test_leasing_is_fifo_and_marks_the_job_leased(self) -> None:
        first, second = self.add("e1"), self.add("e2", "chat-b")
        leased = self.lease("w1", now=10)
        self.assertEqual(first.job_id, leased.job_id)
        self.assertIs(JobState.LEASED, leased.state)
        self.assertEqual(
            ("w1", 1, 10 + LEASE), (leased.lease_owner, leased.attempts, leased.lease_expires_ms)
        )
        other = self.lease("w2", now=10)
        self.assertEqual(second.job_id, other.job_id)
        self.assertIsNone(self.maybe_lease("w3", now=10))

    def test_one_conversation_runs_one_job_at_a_time_in_order(self) -> None:
        first, second = self.add("e1"), self.add("e2")
        leased = self.lease("w1", now=0)
        self.assertEqual(first.job_id, leased.job_id)
        self.assertIsNone(self.maybe_lease("w2", now=1))
        self.assertTrue(self.store.complete_job(leased))
        self.assertEqual(second.job_id, self.lease("w2", now=2).job_id)

    def test_an_expired_lease_is_taken_over_and_the_old_owner_is_fenced_out(self) -> None:
        self.add("e1")
        crashed = self.lease("w1", now=0)
        self.assertIsNone(self.maybe_lease("w2", now=LEASE - 1))
        taken = self.lease("w2", now=LEASE)
        self.assertEqual((crashed.job_id, 2, "w2"), (taken.job_id, taken.attempts, taken.lease_owner))
        self.assertFalse(self.store.complete_job(crashed))
        self.assertFalse(self.store.fail_job(crashed, "late"))
        self.assertTrue(self.store.complete_job(taken))
        self.assertIs(JobState.DONE, need(self.store.get_job(taken.job_id)).state)
        self.assertIsNone(self.maybe_lease("w3", now=10 * LEASE))

    def test_a_failed_job_goes_back_to_the_queue_with_its_error(self) -> None:
        self.add("e1")
        leased = self.lease("w1")
        self.assertTrue(self.store.fail_job(leased, "timeout"))
        stored = need(self.store.get_job(leased.job_id))
        self.assertEqual(
            (JobState.QUEUED, 1, "timeout", None),
            (stored.state, stored.attempts, stored.last_error, stored.lease_owner),
        )
        self.assertEqual(2, self.lease("w2").attempts)

    def test_a_job_that_keeps_failing_is_dead_lettered_and_does_not_block_the_conversation(self) -> None:
        poison, behind = self.add("e1"), self.add("e2")
        for _ in range(2):
            leased = self.lease("w1", max_attempts=2)
            self.assertEqual(poison.job_id, leased.job_id)
            self.assertTrue(self.store.fail_job(leased, "boom"))
        self.assertEqual(behind.job_id, self.lease("w1", max_attempts=2).job_id)
        dead = self.store.list_jobs(JobState.DEAD)
        self.assertEqual([poison.job_id], [job.job_id for job in dead])
        self.assertEqual("boom", dead[0].last_error)

    def test_a_crash_loop_does_not_retry_forever(self) -> None:
        job = self.add("e1")
        now = 0
        for _ in range(2):
            self.assertIsNotNone(self.maybe_lease("w1", now=now, max_attempts=2))
            now += LEASE  # the worker dies each time; the lease simply expires
        self.assertIsNone(self.maybe_lease("w1", now=now, max_attempts=2))
        stored = need(self.store.get_job(job.job_id))
        self.assertIs(JobState.DEAD, stored.state)
        self.assertEqual("max_attempts_exceeded", stored.last_error)

    def test_bad_arguments_are_rejected(self) -> None:
        self.add("e1")
        bad = [
            ("", 0, LEASE, 3),
            (" w1", 0, LEASE, 3),
            ("w1", True, LEASE, 3),
            ("w1", -1, LEASE, 3),
            ("w1", 0, 0, 3),
            ("w1", 0, LEASE, 0),
            ("w1", 0, LEASE, True),
        ]
        for args in bad:
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.store.lease_next_job(*args)  # type: ignore[arg-type]
        self.assertIsNotNone(self.maybe_lease())

    def test_ingest_stores_the_event_and_its_job_together_and_ignores_replays(self) -> None:
        advisor = Advisor(self.store)
        event = InboundEvent(key("chat-c"), "m1", "Cho tôi hỏi giá?")
        self.assertTrue(advisor.ingest(event))
        self.assertFalse(advisor.ingest(event))
        queued = [job for job in self.store.list_jobs(JobState.QUEUED) if job.key == key("chat-c")]
        self.assertEqual(["m1"], [job.event_id for job in queued])
        with self.assertRaises(EventConflictError):
            advisor.ingest(InboundEvent(key("chat-c"), "m1", "Nội dung khác"))
        queued = [job for job in self.store.list_jobs(JobState.QUEUED) if job.key == key("chat-c")]
        self.assertEqual(1, len(queued))

    def test_a_failed_job_insert_rolls_the_event_back(self) -> None:
        advisor = Advisor(self.store)
        original = self.store.add_job

        def broken(*args: object, **kwargs: object) -> object:
            raise RuntimeError("disk full")

        self.store.add_job = broken  # type: ignore[method-assign,assignment]
        event = InboundEvent(key("chat-c"), "m1", "Xin chào")
        try:
            with self.assertRaises(RuntimeError):
                advisor.ingest(event)
        finally:
            self.store.add_job = original  # type: ignore[method-assign]
        if isinstance(self.store, SqliteStore):  # the in-memory store has no rollback by design
            self.assertIsNone(self.store.get_event(("tenant-a", "mock", "account-a", "chat-c", "m1")))


class InMemoryQueueTests(QueueContract, unittest.TestCase):
    def make_store(self) -> InMemoryStore:
        return InMemoryStore()


class SqliteQueueTests(QueueContract, unittest.TestCase):
    def make_store(self) -> SqliteStore:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        store = SqliteStore(Path(directory.name) / "queue.sqlite3")
        self.addCleanup(store.close)
        return store


class SqliteDurabilityTests(unittest.TestCase):
    def test_an_acked_event_and_its_job_survive_a_crash_and_are_recovered(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "inbox.sqlite3"
            first = SqliteStore(path)
            self.assertTrue(Advisor(first).ingest(InboundEvent(key(), "m1", "Giá bao nhiêu?")))
            leased = need(first.lease_next_job("worker-1", 0, LEASE, 3))
            first.close()  # the process dies while holding the lease

            second = SqliteStore(path)
            self.addCleanup(second.close)
            self.assertIsNotNone(second.get_event(("tenant-a", "mock", "account-a", "chat-a", "m1")))
            self.assertIsNone(second.lease_next_job("worker-2", LEASE - 1, LEASE, 3))
            recovered = need(second.lease_next_job("worker-2", LEASE, LEASE, 3))
            self.assertEqual((leased.job_id, 2), (recovered.job_id, recovered.attempts))
            self.assertFalse(second.complete_job(leased))
            self.assertTrue(second.complete_job(recovered))

    def test_two_connections_never_lease_the_same_job(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "race.sqlite3"
            one, two = SqliteStore(path), SqliteStore(path)
            self.addCleanup(one.close)
            self.addCleanup(two.close)
            Advisor(one).ingest(InboundEvent(key(), "m1", "Xin chào"))
            winners = [store.lease_next_job(name, 0, LEASE, 3) for store, name in ((one, "a"), (two, "b"))]
            self.assertEqual(1, len([job for job in winners if job is not None]))


if __name__ == "__main__":
    unittest.main()
