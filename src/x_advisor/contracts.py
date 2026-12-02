"""Contracts between the core, channel connectors and model adapters (ROADMAP P0 02).

A model's output is a proposal. ``ReplyProposal`` carries what the model says; the
decision about what may happen to it is computed here from the proposal's facts by
``decide_policy`` and never read from the model's own output. Nothing in this module
opens a connection, reads credentials or imports a vendor SDK.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from typing import Any, Protocol, runtime_checkable

from .domain import (
    InboundEvent,
    OutboundMessage,
    SendReceipt,
    normalize_text,
    require_clean_text,
    require_identifier,
)
from .providers import GenerationRequest, GenerationResult

SCHEMA_VERSION = 1
"""Version of the ``ReplyProposal`` mapping. A different value is rejected, never coerced."""


class ContractError(ValueError):
    """A connector or model produced data that does not satisfy its contract."""


class ProposedAction(str, Enum):
    """What the model suggests; a suggestion only, see ``PolicyDecision`` for what the code allows."""

    REPLY = "reply"
    ASK = "ask"
    HANDOFF = "handoff"


class PolicyDecision(str, Enum):
    """What the code allows for a proposal. There is no automatic send in the MVP."""

    REQUIRE_APPROVAL = "require_approval"
    ASK = "ask"
    HANDOFF = "handoff"


_REQUIRED = ("schema_version", "content", "intent", "source_refs", "proposed_action")
_OPTIONAL = ("product_refs", "missing_fields", "risk_flags")
# Claimed by a model but never trusted: recorded in ``ignored_fields`` instead of rejected.
_IGNORED = ("policy_decision",)


def _refs(data: Mapping[str, Any], field: str, *, required: bool) -> tuple[str, ...]:
    if field not in data:
        if required:
            raise ContractError(f"{field} is required")
        return ()
    value = data[field]
    if not isinstance(value, (list, tuple)):
        raise ContractError(f"{field} must be a list of strings")
    result = []
    for item in value:
        if not isinstance(item, str):
            raise ContractError(f"{field} must contain only strings")
        try:
            require_identifier(item, field)
        except ValueError as exc:
            raise ContractError(str(exc)) from None
        result.append(normalize_text(item))
    return tuple(result)


@dataclass(frozen=True, slots=True)
class ReplyProposal:
    """A model's proposed reply with the facts that justify it. Build it with ``from_mapping``."""

    schema_version: int
    content: str
    intent: str
    source_refs: tuple[str, ...]
    proposed_action: ProposedAction
    product_refs: tuple[str, ...] = ()
    missing_fields: tuple[str, ...] = ()
    risk_flags: tuple[str, ...] = ()
    ignored_fields: tuple[str, ...] = ()

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> ReplyProposal:
        if not isinstance(data, Mapping):
            raise ContractError("a reply proposal must be a mapping")
        version = data.get("schema_version")
        if type(version) is not int or version != SCHEMA_VERSION:
            raise ContractError(f"schema_version must be {SCHEMA_VERSION}")
        for field in _REQUIRED:
            if field not in data:
                raise ContractError(f"{field} is required")
        known = set(_REQUIRED) | set(_OPTIONAL) | set(_IGNORED)
        unknown = sorted(str(key) for key in data if key not in known)
        if unknown:
            raise ContractError(f"unknown proposal fields: {', '.join(unknown)}")
        content = data["content"]
        if not isinstance(content, str):
            raise ContractError("content must be a string")
        try:
            require_clean_text(content, "content")
            intent = data["intent"]
            if not isinstance(intent, str):
                raise ContractError("intent must be a string")
            require_identifier(intent, "intent")
        except ValueError as exc:
            if isinstance(exc, ContractError):
                raise
            raise ContractError(str(exc)) from None
        try:
            action = ProposedAction(data["proposed_action"])
        except ValueError:
            raise ContractError("proposed_action must be one of reply, ask, handoff") from None
        return cls(
            schema_version=version,
            content=normalize_text(content),
            intent=intent,
            source_refs=_refs(data, "source_refs", required=True),
            proposed_action=action,
            product_refs=_refs(data, "product_refs", required=False),
            missing_fields=_refs(data, "missing_fields", required=False),
            risk_flags=_refs(data, "risk_flags", required=False),
            ignored_fields=tuple(field for field in _IGNORED if field in data),
        )


def decide_policy(proposal: ReplyProposal) -> PolicyDecision:
    """Decide from the proposal's facts, never from anything the model claims about permission.

    Risk flags or a handoff suggestion go to a person; a missing field or a reply without any
    source means asking the customer; everything else still waits for a human approval.
    """
    if proposal.risk_flags or proposal.proposed_action is ProposedAction.HANDOFF:
        return PolicyDecision.HANDOFF
    if proposal.missing_fields or not proposal.source_refs:
        return PolicyDecision.ASK
    return PolicyDecision.REQUIRE_APPROVAL


@dataclass(frozen=True, slots=True)
class Capabilities:
    """What a deployment can do, reported by its adapter.

    ``cost_per_call_minor`` is the worst-case cost of one call in the budget's smallest unit; an
    adapter that cannot tell reports a conservative figure rather than ``0``.
    """

    deployment_id: str
    input_modalities: frozenset[str]
    structured_output: bool = False
    cost_per_call_minor: int = 0

    def __post_init__(self) -> None:
        require_identifier(self.deployment_id, "deployment_id")
        if not self.input_modalities:
            raise ValueError("input_modalities must not be empty")
        if type(self.structured_output) is not bool:
            raise ValueError("structured_output must be a boolean")
        if type(self.cost_per_call_minor) is not int or self.cost_per_call_minor < 0:
            raise ValueError("cost_per_call_minor must be a nonnegative integer")


class ModelErrorKind(str, Enum):
    """The standard failures an adapter reports, whatever its vendor calls them."""

    QUOTA = "quota"
    TIMEOUT = "timeout"
    UNAVAILABLE = "unavailable"
    MALFORMED = "malformed"
    REFUSAL = "refusal"
    CANCELLED = "cancelled"


class ModelCallError(Exception):
    """A model call failed in one of the standard ways; the message must not contain secrets."""

    def __init__(self, kind: ModelErrorKind, message: str = "") -> None:
        self.kind = ModelErrorKind(kind)
        super().__init__(f"{self.kind.value}: {message}" if message else self.kind.value)


@dataclass(frozen=True, slots=True)
class HealthStatus:
    """Result of an adapter health probe."""

    ok: bool
    detail: str = ""

    def __post_init__(self) -> None:
        if type(self.ok) is not bool:
            raise ValueError("ok must be a boolean")
        if not isinstance(self.detail, str):
            raise ValueError("detail must be a string")


@runtime_checkable
class ChannelPort(Protocol):
    """A channel connector: verify and normalize inbound events, send outbound messages.

    ``verify_inbound`` follows the channel's own authentication scheme. ``normalize_inbound``
    must reject event types the core cannot represent (a sticker, an image) with ``ContractError``
    instead of dropping them silently. ``send`` classifies its result as a ``SendReceipt`` or
    raises ``DeliveryRejectedError`` or ``DeliveryUncertainError``.
    """

    kind: str

    def verify_inbound(self, headers: Mapping[str, str], body: bytes) -> bool: ...

    def normalize_inbound(self, raw: Mapping[str, Any]) -> InboundEvent: ...

    def send(self, message: OutboundMessage) -> SendReceipt: ...


@runtime_checkable
class ModelAdapter(Protocol):
    """One model deployment. An adapter returns proposals and never holds a channel secret."""

    def describe_capabilities(self) -> Capabilities: ...

    def health(self) -> HealthStatus: ...

    def generate(self, request: GenerationRequest) -> GenerationResult: ...

    def cancel(self, request_id: str) -> None: ...
