"""X-Advisor reference foundation; offline and in-memory by design."""

from .domain import (
    Approval,
    Conversation,
    ConversationKey,
    DeliveryRejectedError,
    DeliveryUncertainError,
    Draft,
    DraftState,
    InboundEvent,
    OutboundMessage,
    Sender,
    SendReceipt,
)
from .policy import PolicyViolation
from .workflow import EventConflictError, InMemoryAdvisor

__all__ = [
    "Approval", "Conversation", "ConversationKey", "DeliveryRejectedError",
    "DeliveryUncertainError", "Draft", "DraftState", "EventConflictError",
    "InboundEvent", "InMemoryAdvisor", "OutboundMessage", "PolicyViolation",
    "Sender", "SendReceipt",
]
