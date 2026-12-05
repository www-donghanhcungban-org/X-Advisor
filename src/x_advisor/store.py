"""Storage port for the advisor workflow, plus a single-process in-memory store.

The workflow owns every business rule; a store only persists records and gives
the workflow a transaction boundary. ``InMemoryStore`` has no durability and no
rollback: it exists for examples and contract tests.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import replace
from typing import Protocol

from .domain import Conversation, ConversationKey, Draft, DraftState, InboundEvent
from .jobs import (
    MAX_ATTEMPTS_EXCEEDED,
    UNFINISHED_JOB_STATES,
    Job,
    JobState,
    check_error_text,
    check_lease_arguments,
    check_revision,
)
from .outbox import FINAL_OUTBOX_STATES, OutboxEntry, OutboxState

EventIdentity = tuple[str, str, str, str, str]

PENDING_STATES = (DraftState.DRAFT, DraftState.APPROVED)
UNRESOLVED_STATES = (DraftState.SENDING, DraftState.DELIVERY_UNKNOWN)


def event_identity(event: InboundEvent) -> EventIdentity:
    key = event.key
    return (key.tenant_id, key.channel, key.channel_account_id, key.conversation_id, event.event_id)


class Store(Protocol):
    """Persistence contract. Implementations must make ``transaction`` atomic.

    ``transaction`` is re-entrant for the same caller: a nested use joins the
    outer transaction. Reads and writes outside it have no isolation guarantee.
    The kill switch starts enabled (dispatch paused) in a store with no history.
    """

    def transaction(self) -> AbstractContextManager[None]: ...

    def get_conversation(self, key: ConversationKey) -> Conversation | None: ...

    def put_conversation(self, conversation: Conversation) -> None:
        """Insert or replace version and ownership; events are added by ``add_event``."""
        ...

    def get_event(self, identity: EventIdentity) -> InboundEvent | None: ...

    def add_event(self, event: InboundEvent) -> None:
        """Record an event for dedupe and for the conversation's event list."""
        ...

    def get_draft(self, draft_id: str) -> Draft | None: ...

    def put_draft(self, draft: Draft) -> None: ...

    def pending_drafts(self, key: ConversationKey | None) -> tuple[Draft, ...]:
        """Drafts in ``PENDING_STATES`` for one conversation, or for all when ``key`` is None."""
        ...

    def has_unresolved_delivery(self, key: ConversationKey) -> bool:
        """True if any draft of the conversation is in ``UNRESOLVED_STATES``."""
        ...

    def kill_switch(self) -> bool: ...

    def set_kill_switch(self, enabled: bool) -> None: ...

    def add_job(self, key: ConversationKey, event_id: str) -> Job | None:
        """Queue a job for an event of an existing conversation.

        Returns None when the conversation already has a job for this event ID; raises
        ``ValueError`` for a conversation that does not exist.
        """
        ...

    def get_job(self, job_id: int) -> Job | None: ...

    def list_jobs(self, state: JobState) -> tuple[Job, ...]:
        """Jobs in one state, oldest first (``DEAD`` is the dead-letter list)."""
        ...

    def lease_next_job(self, owner: str, now_ms: int, lease_ms: int, max_attempts: int) -> Job | None:
        """Lease the oldest eligible job, or return None. See ``jobs`` for the ordering rules."""
        ...

    def complete_job(self, job: Job) -> bool:
        """Mark a leased job done; False when the lease was lost (expired and taken over)."""
        ...

    def fail_job(self, job: Job, error: str) -> bool:
        """Release a leased job back to the queue with an error; False when the lease was lost."""
        ...

    def settle_dead_job(self, job: Job) -> bool:
        """Close a dead-letter job as done, keeping its error; False unless the stored job is still dead.

        It is how a sweep takes a dead-letter job off the list once a person has been given the
        conversation, so the next sweep does not hand the conversation over again (AUD-CODE-054).
        """
        ...

    def enqueue_outbox(self, draft_id: str, draft_revision: int) -> OutboxEntry | None:
        """Queue a send for one draft revision; None if that revision already has an entry.

        Raises ``ValueError`` for a draft that does not exist or a revision that is not a whole number
        of at least 1.
        """
        ...

    def get_outbox(self, outbox_id: int) -> OutboxEntry | None: ...

    def list_outbox(self, state: OutboxState) -> tuple[OutboxEntry, ...]:
        """Entries in one state, oldest first."""
        ...

    def lease_outbox(self, owner: str, now_ms: int, lease_ms: int, max_attempts: int) -> OutboxEntry | None:
        """Lease the oldest queued entry, or one whose lease expired. An entry already leased
        ``max_attempts`` times is held (``max_attempts_exceeded``) instead of leased again."""
        ...

    def finish_outbox(self, entry: OutboxEntry, state: OutboxState, note: str) -> bool:
        """Move a leased entry to a final state; False when the lease was lost.

        ``state`` must be one of ``FINAL_OUTBOX_STATES``; ``note`` says why.
        """
        ...

    def release_held_outbox(self, outbox_id: int, state: OutboxState, note: str) -> bool:
        """Close a held entry, or queue it again with attempts reset; False if it is not held."""
        ...

    def unresolved_deliveries(self) -> tuple[Draft, ...]:
        """Drafts in ``UNRESOLVED_STATES`` across all conversations."""
        ...

    def reconcile_pending(self) -> bool:
        """True while a restore is waiting for the delivery history to be reconciled."""
        ...

    def set_reconcile_pending(self, pending: bool, note: str = "") -> None: ...


def _same_lease(current: Job | None, job: Job) -> bool:
    return (
        current is not None
        and current.state is JobState.LEASED
        and current.lease_owner == job.lease_owner
        and current.attempts == job.attempts
    )


def _same_outbox_lease(current: OutboxEntry | None, entry: OutboxEntry) -> bool:
    return (
        current is not None
        and current.state is OutboxState.LEASED
        and current.lease_owner == entry.lease_owner
        and current.attempts == entry.attempts
    )


class InMemoryStore:
    def __init__(self) -> None:
        self._conversations: dict[ConversationKey, Conversation] = {}
        self._events: dict[EventIdentity, InboundEvent] = {}
        self._drafts: dict[str, Draft] = {}
        self._jobs: dict[int, Job] = {}
        self._job_events: set[EventIdentity] = set()
        self._outbox: dict[int, OutboxEntry] = {}
        self._outbox_revisions: set[tuple[str, int]] = set()
        self._reconcile_pending = False
        self._kill_switch = True

    @contextmanager
    def transaction(self) -> Iterator[None]:
        yield

    def get_conversation(self, key: ConversationKey) -> Conversation | None:
        return self._conversations.get(key)

    def put_conversation(self, conversation: Conversation) -> None:
        existing = self._conversations.get(conversation.key)
        events = existing.events if existing is not None else ()
        self._conversations[conversation.key] = Conversation(
            conversation.key,
            conversation.version,
            conversation.human_owned,
            events,
        )

    def get_event(self, identity: EventIdentity) -> InboundEvent | None:
        return self._events.get(identity)

    def add_event(self, event: InboundEvent) -> None:
        self._events[event_identity(event)] = event
        conversation = self._conversations.get(event.key, Conversation(event.key))
        self._conversations[event.key] = Conversation(
            conversation.key,
            conversation.version,
            conversation.human_owned,
            conversation.events + (event,),
        )

    def get_draft(self, draft_id: str) -> Draft | None:
        return self._drafts.get(draft_id)

    def put_draft(self, draft: Draft) -> None:
        self._drafts[draft.draft_id] = draft

    def pending_drafts(self, key: ConversationKey | None) -> tuple[Draft, ...]:
        return tuple(
            draft
            for draft in self._drafts.values()
            if (key is None or draft.key == key) and draft.state in PENDING_STATES
        )

    def has_unresolved_delivery(self, key: ConversationKey) -> bool:
        return any(draft.key == key and draft.state in UNRESOLVED_STATES for draft in self._drafts.values())

    def kill_switch(self) -> bool:
        return self._kill_switch

    def set_kill_switch(self, enabled: bool) -> None:
        self._kill_switch = enabled

    def add_job(self, key: ConversationKey, event_id: str) -> Job | None:
        if key not in self._conversations:
            raise ValueError("unknown conversation")
        identity = (key.tenant_id, key.channel, key.channel_account_id, key.conversation_id, event_id)
        if identity in self._job_events:
            return None
        self._job_events.add(identity)
        job = Job(len(self._jobs) + 1, key, event_id, JobState.QUEUED)
        self._jobs[job.job_id] = job
        return job

    def get_job(self, job_id: int) -> Job | None:
        return self._jobs.get(job_id)

    def list_jobs(self, state: JobState) -> tuple[Job, ...]:
        return tuple(job for _, job in sorted(self._jobs.items()) if job.state is state)

    def lease_next_job(self, owner: str, now_ms: int, lease_ms: int, max_attempts: int) -> Job | None:
        check_lease_arguments(owner, now_ms, lease_ms, max_attempts)
        while True:
            heads: dict[ConversationKey, Job] = {}
            for _, job in sorted(self._jobs.items()):
                if job.state in UNFINISHED_JOB_STATES and job.key not in heads:
                    heads[job.key] = job
            candidate = next(
                (
                    job
                    for job in heads.values()
                    if job.state is JobState.QUEUED or (job.lease_expires_ms or 0) <= now_ms
                ),
                None,
            )
            if candidate is None:
                return None
            if candidate.attempts >= max_attempts:
                self._jobs[candidate.job_id] = replace(
                    candidate,
                    state=JobState.DEAD,
                    lease_owner=None,
                    lease_expires_ms=None,
                    last_error=candidate.last_error or MAX_ATTEMPTS_EXCEEDED,
                )
                continue
            leased = replace(
                candidate,
                state=JobState.LEASED,
                attempts=candidate.attempts + 1,
                lease_owner=owner,
                lease_expires_ms=now_ms + lease_ms,
            )
            self._jobs[leased.job_id] = leased
            return leased

    def complete_job(self, job: Job) -> bool:
        if not _same_lease(self._jobs.get(job.job_id), job):
            return False
        self._jobs[job.job_id] = replace(job, state=JobState.DONE, lease_owner=None, lease_expires_ms=None)
        return True

    def fail_job(self, job: Job, error: str) -> bool:
        check_error_text(error)
        if not _same_lease(self._jobs.get(job.job_id), job):
            return False
        self._jobs[job.job_id] = replace(
            job, state=JobState.QUEUED, lease_owner=None, lease_expires_ms=None, last_error=error
        )
        return True

    def settle_dead_job(self, job: Job) -> bool:
        stored = self._jobs.get(job.job_id)
        if stored is None or stored.state is not JobState.DEAD:
            return False
        self._jobs[job.job_id] = replace(stored, state=JobState.DONE)
        return True

    def enqueue_outbox(self, draft_id: str, draft_revision: int) -> OutboxEntry | None:
        check_revision(draft_revision)
        if draft_id not in self._drafts:
            raise ValueError("unknown draft")
        if (draft_id, draft_revision) in self._outbox_revisions:
            return None
        self._outbox_revisions.add((draft_id, draft_revision))
        entry = OutboxEntry(len(self._outbox) + 1, draft_id, draft_revision, OutboxState.QUEUED)
        self._outbox[entry.outbox_id] = entry
        return entry

    def get_outbox(self, outbox_id: int) -> OutboxEntry | None:
        return self._outbox.get(outbox_id)

    def list_outbox(self, state: OutboxState) -> tuple[OutboxEntry, ...]:
        return tuple(entry for _, entry in sorted(self._outbox.items()) if entry.state is state)

    def lease_outbox(self, owner: str, now_ms: int, lease_ms: int, max_attempts: int) -> OutboxEntry | None:
        check_lease_arguments(owner, now_ms, lease_ms, max_attempts)
        for _, entry in sorted(self._outbox.items()):
            due = entry.state is OutboxState.QUEUED or (
                entry.state is OutboxState.LEASED and (entry.lease_expires_ms or 0) <= now_ms
            )
            if not due:
                continue
            if entry.attempts >= max_attempts:
                self._outbox[entry.outbox_id] = replace(
                    entry,
                    state=OutboxState.HELD,
                    lease_owner=None,
                    lease_expires_ms=None,
                    note=MAX_ATTEMPTS_EXCEEDED,
                )
                continue
            leased = replace(
                entry,
                state=OutboxState.LEASED,
                attempts=entry.attempts + 1,
                lease_owner=owner,
                lease_expires_ms=now_ms + lease_ms,
            )
            self._outbox[entry.outbox_id] = leased
            return leased
        return None

    def finish_outbox(self, entry: OutboxEntry, state: OutboxState, note: str) -> bool:
        if state not in FINAL_OUTBOX_STATES:
            raise ValueError("an outbox entry finishes in sent, failed, held or cancelled")
        check_error_text(note)
        if not _same_outbox_lease(self._outbox.get(entry.outbox_id), entry):
            return False
        self._outbox[entry.outbox_id] = replace(
            entry, state=state, lease_owner=None, lease_expires_ms=None, note=note
        )
        return True

    def release_held_outbox(self, outbox_id: int, state: OutboxState, note: str) -> bool:
        if state is OutboxState.LEASED or state is OutboxState.HELD:
            raise ValueError("a held entry is closed or queued again, not leased or held again")
        check_error_text(note)
        entry = self._outbox.get(outbox_id)
        if entry is None or entry.state is not OutboxState.HELD:
            return False
        attempts = 0 if state is OutboxState.QUEUED else entry.attempts
        self._outbox[outbox_id] = replace(
            entry, state=state, attempts=attempts, lease_owner=None, lease_expires_ms=None, note=note
        )
        return True

    def unresolved_deliveries(self) -> tuple[Draft, ...]:
        return tuple(draft for draft in self._drafts.values() if draft.state in UNRESOLVED_STATES)

    def reconcile_pending(self) -> bool:
        return self._reconcile_pending

    def set_reconcile_pending(self, pending: bool, note: str = "") -> None:
        self._reconcile_pending = pending
