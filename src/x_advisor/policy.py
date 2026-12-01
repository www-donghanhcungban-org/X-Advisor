"""Deterministic send checks, separate from any model's suggested action."""

from .domain import Conversation, ConversationKey, Draft, DraftState, content_digest


class PolicyViolation(ValueError):
    """A send or edit was refused by deterministic policy; ``reason`` is a stable machine code."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


def validate_send(
    draft: Draft,
    conversation: Conversation,
    *,
    expected_recipient: ConversationKey,
    kill_switch: bool,
    has_unresolved_delivery: bool = False,
) -> None:
    """Validate a snapshot immediately before dispatch.

    Production code must also enforce actor authorization, channel permission,
    approval expiry, knowledge freshness, budgets, and transactional fencing.
    This function alone cannot prevent races across processes or recall sends.
    """
    if kill_switch:
        raise PolicyViolation("kill_switch_active")
    if draft.key != conversation.key:
        raise PolicyViolation("conversation_mismatch")
    if expected_recipient != draft.key:
        raise PolicyViolation("recipient_mismatch")
    if conversation.human_owned:
        raise PolicyViolation("human_owned")
    if draft.conversation_version != conversation.version:
        raise PolicyViolation("stale_conversation")
    if draft.state != DraftState.APPROVED:
        raise PolicyViolation("not_approved")
    approval = draft.approval
    if approval is None:
        raise PolicyViolation("approval_missing")
    if approval.draft_id != draft.draft_id:
        raise PolicyViolation("approval_draft_mismatch")
    if approval.recipient != draft.key:
        raise PolicyViolation("approval_recipient_mismatch")
    if approval.draft_revision != draft.revision:
        raise PolicyViolation("stale_revision")
    if approval.conversation_version != conversation.version:
        raise PolicyViolation("stale_approval")
    if approval.content_sha256 != content_digest(draft.content):
        raise PolicyViolation("approved_content_changed")
    if not approval.approver_id.strip():
        raise PolicyViolation("approver_missing")
    if has_unresolved_delivery:
        raise PolicyViolation("unresolved_delivery")
