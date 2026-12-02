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
)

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


def _same_lease(current: Job | None, job: Job) -> bool:
    return (
        current is not None
        and current.state is JobState.LEASED
        and current.lease_owner == job.lease_owner
        and current.attempts == job.attempts
    )


class InMemoryStore:
    def __init__(self) -> None:
        self._conversations: dict[ConversationKey, Conversation] = {}
        self._events: dict[EventIdentity, InboundEvent] = {}
        self._drafts: dict[str, Draft] = {}
        self._jobs: dict[int, Job] = {}
        self._job_events: set[EventIdentity] = set()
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
