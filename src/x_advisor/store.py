"""Storage port for the advisor workflow, plus a single-process in-memory store.

The workflow owns every business rule; a store only persists records and gives
the workflow a transaction boundary. ``InMemoryStore`` has no durability and no
rollback: it exists for examples and contract tests.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from typing import Protocol

from .domain import Conversation, ConversationKey, Draft, DraftState, InboundEvent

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


class InMemoryStore:
    def __init__(self) -> None:
        self._conversations: dict[ConversationKey, Conversation] = {}
        self._events: dict[EventIdentity, InboundEvent] = {}
        self._drafts: dict[str, Draft] = {}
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
