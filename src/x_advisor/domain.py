"""Immutable reference records; these are not a durable database schema."""

from dataclasses import dataclass
from enum import Enum
from hashlib import sha256
from typing import Protocol


def require_text(value: str, field: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")


@dataclass(frozen=True)
class ConversationKey:
    tenant_id: str
    channel: str
    channel_account_id: str
    conversation_id: str
    customer_id: str

    def __post_init__(self) -> None:
        for name in self.__dataclass_fields__:
            require_text(getattr(self, name), name)


@dataclass(frozen=True)
class InboundEvent:
    key: ConversationKey
    event_id: str
    text: str

    def __post_init__(self) -> None:
        require_text(self.event_id, "event_id")
        require_text(self.text, "text")


@dataclass(frozen=True)
class Conversation:
    key: ConversationKey
    version: int = 0
    human_owned: bool = False
    events: tuple[InboundEvent, ...] = ()


class DraftState(str, Enum):
    DRAFT = "draft"
    APPROVED = "approved"
    SENDING = "sending"
    SENT = "sent"
    DELIVERY_UNKNOWN = "delivery_unknown"
    FAILED = "failed"
    CANCELLED = "cancelled"


def content_digest(content: str) -> str:
    """Hash exact UTF-8 content; do not normalize whitespace after approval."""
    return sha256(content.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Approval:
    draft_id: str
    draft_revision: int
    recipient: ConversationKey
    conversation_version: int
    content_sha256: str
    approver_id: str


@dataclass(frozen=True)
class Draft:
    draft_id: str
    key: ConversationKey
    content: str
    conversation_version: int
    revision: int = 1
    state: DraftState = DraftState.DRAFT
    approval: Approval | None = None
    provider_message_id: str | None = None
    failure_reason: str | None = None


@dataclass(frozen=True)
class OutboundMessage:
    recipient: ConversationKey
    content: str
    operation_id: str


@dataclass(frozen=True)
class SendReceipt:
    """Connector confirmation, not proof that the customer read the message."""

    provider_message_id: str

    def __post_init__(self) -> None:
        require_text(self.provider_message_id, "provider_message_id")


class DeliveryUncertainError(Exception):
    """The connector cannot establish whether the provider accepted the send."""


class DeliveryRejectedError(Exception):
    """Use only when the connector knows no message was accepted."""


class Sender(Protocol):
    def send(self, message: OutboundMessage) -> SendReceipt:
        """Return confirmation or raise; callers must not assume retry safety."""
        ...
