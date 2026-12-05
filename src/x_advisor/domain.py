"""Immutable reference records; these are not a durable database schema."""

import re
import unicodedata
from dataclasses import dataclass
from enum import Enum
from hashlib import sha256
from typing import Protocol


def require_text(value: str, field: str) -> None:
    """The permissive rule: non-empty after trimming. Also used when a stored record is rebuilt.

    Keep this lenient. Stricter rules belong in ``require_clean_text`` at the write boundary,
    otherwise rows an earlier version accepted become unreadable after an upgrade.
    """
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")


# Letters that render as blank: Hangul fillers, Braille blank.
_INVISIBLE_FILLERS = frozenset("\u115f\u1160\u3164\uffa0\u2800")


def _require_encodable(value: str, field: str) -> None:
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError(f"{field} must be valid Unicode text (no lone surrogates)") from None


def require_clean_text(value: str, field: str) -> None:
    """Reject text no store can hold or no person can read: blank, NUL, or not valid UTF-8.

    Zero-width and other format characters alone count as blank; a ZWJ inside real text is fine.
    Call this where text enters the workflow, never when reading a stored record back.
    """
    require_text(value, field)
    _require_encodable(value, field)
    # Cc = control: NUL and the like corrupt stores and logs; only tab, LF and CR are text.
    for ch in value:
        if unicodedata.category(ch) == "Cc" and ch not in "\t\n\r":
            raise ValueError(f"{field} must not contain control characters")
    # Cf = format, M* = combining marks (alone they render nothing), whitespace, blank-looking fillers.
    if all(
        unicodedata.category(ch) in ("Cf", "Mn", "Me", "Mc") or ch.isspace() or ch in _INVISIBLE_FILLERS
        for ch in value
    ):
        raise ValueError(f"{field} must be a non-empty string")


def require_version(value: int, field: str) -> None:
    """Versions are plain integers; ``True`` equals 1 but is a different intent."""
    if type(value) is not int:
        raise ValueError(f"{field} must be an integer")


def fold_text(text: str, *, hidden_as_space: bool = False) -> str:
    """Lowercase, drop diacritics and map đ to d, so topic phrases match with or without accents.

    Full-width and other compatibility forms fold to plain letters (NFKC), and format characters such as
    zero-width spaces and soft hyphens are dropped, so a word cannot be hidden by what a reader never sees
    (AUD-CODE-046). With ``hidden_as_space`` they count as a gap instead, for text where one separates
    words. Only matching uses this; the text itself is never rewritten."""
    compat = unicodedata.normalize("NFKC", text)
    gap = " " if hidden_as_space else ""
    visible = "".join(gap if unicodedata.category(ch) == "Cf" else ch for ch in compat)
    decomposed = unicodedata.normalize("NFD", visible.casefold())
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return stripped.replace("đ", "d")


def squash_text(text: str, *, hidden_as_space: bool = False) -> str:
    """Folded text with every run of spaces, tabs, hyphens, underscores and punctuation as one space."""
    return re.sub(r"[\W_]+", " ", fold_text(text, hidden_as_space=hidden_as_space)).strip()


def normalize_text(value: str) -> str:
    """NFC only (composed Vietnamese letters) and LF line ends.

    Never NFKC, which also folds ligatures and width variants.

    NFC still rewrites singleton canonical equivalents (for example U+2126 OHM SIGN becomes U+03A9).
    CRLF and lone CR become LF: a browser textarea does the same, so a draft with CRLF could never be
    approved as shown (AUD-CODE-015).
    """
    return unicodedata.normalize("NFC", value).replace("\r\n", "\n").replace("\r", "\n")


def require_identifier(value: str, field: str) -> None:
    """Identifiers are compared exactly, so outer whitespace is rejected, not trimmed."""
    require_text(value, field)
    if value != value.strip():
        raise ValueError(f"{field} must not have leading or trailing whitespace")


class UnknownConversationError(KeyError):
    """No conversation exists for the key; no state was changed."""

    def __str__(self) -> str:
        return "unknown conversation"


class UnknownDraftError(KeyError):
    """No draft exists for the ID; no state was changed."""

    def __str__(self) -> str:
        return "unknown draft"


@dataclass(frozen=True)
class ConversationKey:
    tenant_id: str
    channel: str
    channel_account_id: str
    conversation_id: str
    customer_id: str

    def __post_init__(self) -> None:
        for name in self.__dataclass_fields__:
            require_identifier(getattr(self, name), name)


@dataclass(frozen=True)
class InboundEvent:
    key: ConversationKey
    event_id: str
    text: str

    def __post_init__(self) -> None:
        require_identifier(self.event_id, "event_id")
        require_text(self.text, "text")
        # Customer text is read back from storage through this constructor, so only what no store can
        # hold is refused here (AUD-CODE-012); the stricter clean-text rules are for operator input.
        for name in ("event_id", "text"):
            _require_encodable(getattr(self, name), name)
        # Normalize at the boundary so NFD and NFC spellings of the same words are one value. A control
        # character such as a Word soft break (U+000B) or a form feed is a line break to the customer, not
        # a reason to lose the message, so it becomes a space; NUL stays and is refused on intake.
        text = "".join(
            " " if unicodedata.category(ch) == "Cc" and ch not in "\t\n\r\x00" else ch for ch in self.text
        )
        object.__setattr__(self, "text", normalize_text(text))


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
class Provenance:
    """Where a proposal came from, kept for audit; it never grants permission."""

    tenant_id: str
    deployment_id: str
    model_id: str
    prompt_version: str = ""
    knowledge_revision: str = ""
    source_refs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for name in ("tenant_id", "deployment_id", "model_id"):
            require_identifier(getattr(self, name), name)
        for name in ("prompt_version", "knowledge_revision"):
            if not isinstance(getattr(self, name), str):
                raise ValueError(f"{name} must be a string")
        if isinstance(self.source_refs, (str, bytes)) or not isinstance(self.source_refs, (tuple, list)):
            raise ValueError("source_refs must be a tuple of strings")
        for ref in self.source_refs:
            if not isinstance(ref, str):
                raise ValueError("source_refs must contain only strings")
            require_identifier(ref, "source_ref")
        object.__setattr__(self, "source_refs", tuple(self.source_refs))


class DeliveryOutcome(str, Enum):
    SENT = "sent"
    NOT_SENT = "not_sent"


@dataclass(frozen=True)
class DeliveryResolution:
    """Operator reconciliation of an unknown outcome, with the evidence relied on."""

    outcome: DeliveryOutcome
    operator_id: str
    evidence: str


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
    provenance: Provenance | None = None
    resolution: DeliveryResolution | None = None
    earlier_resolutions: tuple[DeliveryResolution, ...] = ()  # superseded reconciliations, oldest first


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
        require_clean_text(self.provider_message_id, "provider_message_id")


class DeliveryUncertainError(Exception):
    """The connector cannot establish whether the provider accepted the send."""


class DeliveryRejectedError(Exception):
    """Use only when the connector knows no message was accepted."""


class Sender(Protocol):
    def send(self, message: OutboundMessage) -> SendReceipt:
        """Return confirmation or raise; callers must not assume retry safety."""
        ...
