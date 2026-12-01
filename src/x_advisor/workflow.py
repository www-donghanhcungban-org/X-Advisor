"""Single-process, in-memory workflow for offline examples and contract tests.

No durability, multi-process concurrency, user authentication, or real connector
is implemented. Never use this store to send production customer messages.
"""

from dataclasses import replace
from typing import Callable
from uuid import uuid4

from .domain import (
    Approval,
    Conversation,
    ConversationKey,
    DeliveryRejectedError,
    Draft,
    DraftState,
    InboundEvent,
    OutboundMessage,
    Sender,
    SendReceipt,
    content_digest,
    require_text,
)
from .policy import PolicyViolation, validate_send


class EventConflictError(ValueError):
    """A channel event ID was reused with a different recipient or payload."""


class InMemoryAdvisor:
    def __init__(self, *, id_factory: Callable[[], str] | None = None) -> None:
        self._id_factory = id_factory or (lambda: uuid4().hex)
        self._conversations: dict[ConversationKey, Conversation] = {}
        self._events: dict[tuple[str, str, str, str, str], InboundEvent] = {}
        self._drafts: dict[str, Draft] = {}
        self._kill_switch = True

    def get_conversation(self, key: ConversationKey) -> Conversation:
        return self._conversations[key]

    def get_draft(self, draft_id: str) -> Draft:
        return self._drafts[draft_id]

    def receive(self, event: InboundEvent) -> bool:
        """Return False for an exact replay; reject conflicting ID reuse."""
        key = event.key
        identity = (
            key.tenant_id, key.channel, key.channel_account_id,
            key.conversation_id, event.event_id,
        )
        previous = self._events.get(identity)
        if previous is not None:
            if previous != event:
                raise EventConflictError("event ID reused with a different payload")
            return False
        conversation = self._conversations.get(key, Conversation(key))
        self._events[identity] = event
        self._conversations[key] = replace(
            conversation,
            version=conversation.version + 1,
            events=conversation.events + (event,),
        )
        self._cancel_pending(key)
        return True

    def create_draft(
        self, key: ConversationKey, content: str, *, expected_conversation_version: int,
    ) -> Draft:
        """Attach generated text only to the snapshot it was generated from."""
        require_text(content, "content")
        conversation = self.get_conversation(key)
        if expected_conversation_version != conversation.version:
            raise PolicyViolation("stale_conversation")
        draft_id = self._id_factory()
        require_text(draft_id, "draft_id")
        if draft_id in self._drafts:
            raise ValueError("draft ID already exists")
        draft = Draft(draft_id, key, content, conversation.version)
        self._drafts[draft_id] = draft
        return draft

    def revise_draft(
        self, draft_id: str, content: str, *, expected_revision: int,
    ) -> Draft:
        require_text(content, "content")
        draft = self.get_draft(draft_id)
        if expected_revision != draft.revision:
            raise PolicyViolation("stale_draft_revision")
        if draft.state not in (DraftState.DRAFT, DraftState.APPROVED):
            raise PolicyViolation("draft_not_editable")
        if draft.conversation_version != self.get_conversation(draft.key).version:
            raise PolicyViolation("stale_conversation")
        revised = replace(
            draft, content=content, revision=draft.revision + 1,
            state=DraftState.DRAFT, approval=None,
        )
        self._drafts[draft_id] = revised
        return revised

    def approve(
        self, draft_id: str, approver_id: str, *,
        expected_revision: int, expected_recipient: ConversationKey,
    ) -> Draft:
        """An authenticated UI must establish the approver identity in production."""
        require_text(approver_id, "approver_id")
        draft = self.get_draft(draft_id)
        if expected_revision != draft.revision:
            raise PolicyViolation("stale_draft_revision")
        if expected_recipient != draft.key:
            raise PolicyViolation("recipient_mismatch")
        if draft.state != DraftState.DRAFT:
            raise PolicyViolation("draft_not_approvable")
        approval = Approval(
            draft_id=draft.draft_id,
            draft_revision=draft.revision,
            recipient=draft.key,
            conversation_version=draft.conversation_version,
            content_sha256=content_digest(draft.content),
            approver_id=approver_id,
        )
        approved = replace(draft, state=DraftState.APPROVED, approval=approval)
        # Pausing dispatch does not prevent an operator reviewing a new draft.
        self._validate(approved, expected_recipient=draft.key, check_kill_switch=False)
        self._drafts[draft_id] = approved
        return approved

    def takeover(self, key: ConversationKey) -> None:
        conversation = self.get_conversation(key)
        self._conversations[key] = replace(
            conversation, human_owned=True, version=conversation.version + 1,
        )
        self._cancel_pending(key)

    def resume(self, key: ConversationKey) -> None:
        """Resuming never revives prior approvals."""
        conversation = self.get_conversation(key)
        self._conversations[key] = replace(
            conversation, human_owned=False, version=conversation.version + 1,
        )
        self._cancel_pending(key)

    def set_kill_switch(self, enabled: bool) -> None:
        self._kill_switch = enabled
        if enabled:
            self._cancel_pending()

    def send(
        self, draft_id: str, sender: Sender, *, expected_recipient: ConversationKey,
    ) -> Draft:
        """Attempt dispatch once. Unknown outcomes hold this conversation.

        The sender must not silently retry non-idempotent sends. No automatic
        retry or force-resolution API is provided for ambiguous outcomes here.
        A kill switch cannot recall a request already accepted by the sender.
        """
        draft = self.get_draft(draft_id)
        self._validate(draft, expected_recipient=expected_recipient)
        sending = replace(draft, state=DraftState.SENDING)
        self._drafts[draft_id] = sending
        message = OutboundMessage(
            recipient=draft.key,
            content=draft.content,
            operation_id=f"{draft.draft_id}:{draft.revision}",
        )
        try:
            receipt = sender.send(message)
            if not isinstance(receipt, SendReceipt):
                raise TypeError("sender returned no valid receipt")
        except DeliveryRejectedError:
            result = replace(
                sending, state=DraftState.FAILED, failure_reason="sender_rejected",
            )
        except Exception:
            # A transport/parser failure may occur after the provider accepted
            # the message. Do not turn an unknown exception into a safe retry.
            result = replace(
                sending, state=DraftState.DELIVERY_UNKNOWN,
                failure_reason="delivery_ambiguous",
            )
        else:
            result = replace(
                sending, state=DraftState.SENT,
                provider_message_id=receipt.provider_message_id,
            )
        self._drafts[draft_id] = result
        return result

    def _validate(
        self, draft: Draft, *, expected_recipient: ConversationKey,
        check_kill_switch: bool = True,
    ) -> None:
        unresolved = any(
            item.key == draft.key
            and item.state in (DraftState.SENDING, DraftState.DELIVERY_UNKNOWN)
            for item in self._drafts.values()
        )
        validate_send(
            draft, self.get_conversation(draft.key),
            expected_recipient=expected_recipient,
            kill_switch=self._kill_switch if check_kill_switch else False,
            has_unresolved_delivery=unresolved,
        )

    def _cancel_pending(self, key: ConversationKey | None = None) -> None:
        for draft_id, draft in tuple(self._drafts.items()):
            if (key is None or draft.key == key) and draft.state in (
                DraftState.DRAFT, DraftState.APPROVED,
            ):
                self._drafts[draft_id] = replace(
                    draft, state=DraftState.CANCELLED, approval=None,
                )
