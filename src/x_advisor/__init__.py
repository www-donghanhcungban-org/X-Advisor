"""X-Advisor reference foundation; offline and in-memory by design."""

from .domain import (
    Approval,
    Conversation,
    ConversationKey,
    DeliveryOutcome,
    DeliveryRejectedError,
    DeliveryResolution,
    DeliveryUncertainError,
    Draft,
    DraftState,
    InboundEvent,
    OutboundMessage,
    Provenance,
    Sender,
    SendReceipt,
    UnknownConversationError,
    UnknownDraftError,
)
from .policy import PolicyViolation
from .store import InMemoryStore, Store
from .workflow import Advisor, EventConflictError, InMemoryAdvisor

__all__ = [
    "Advisor",
    "InMemoryStore",
    "Store",
    "Approval",
    "Conversation",
    "ConversationKey",
    "DeliveryOutcome",
    "DeliveryRejectedError",
    "DeliveryResolution",
    "DeliveryUncertainError",
    "Draft",
    "DraftState",
    "EventConflictError",
    "InboundEvent",
    "InMemoryAdvisor",
    "OutboundMessage",
    "PolicyViolation",
    "Provenance",
    "Sender",
    "SendReceipt",
    "UnknownConversationError",
    "UnknownDraftError",
]
