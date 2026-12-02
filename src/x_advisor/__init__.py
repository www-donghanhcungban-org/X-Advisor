"""X-Advisor reference foundation; offline, with in-memory and SQLite reference stores."""

from .contracts import (
    Capabilities,
    ChannelPort,
    ContractError,
    HealthStatus,
    ModelAdapter,
    PolicyDecision,
    ProposedAction,
    ReplyProposal,
    decide_policy,
)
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
from .jobs import Job, JobState
from .migrations import MigrationError, SchemaTooNewError
from .policy import PolicyViolation
from .sqlite_store import SqliteStore
from .store import InMemoryStore, Store
from .workflow import Advisor, EventConflictError, InMemoryAdvisor

__all__ = [
    "Advisor",
    "Capabilities",
    "ChannelPort",
    "ContractError",
    "HealthStatus",
    "ModelAdapter",
    "PolicyDecision",
    "ProposedAction",
    "ReplyProposal",
    "decide_policy",
    "InMemoryStore",
    "MigrationError",
    "SchemaTooNewError",
    "SqliteStore",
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
    "Job",
    "JobState",
    "OutboundMessage",
    "PolicyViolation",
    "Provenance",
    "Sender",
    "SendReceipt",
    "UnknownConversationError",
    "UnknownDraftError",
]
