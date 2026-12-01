"""Immutable deployment metadata and deterministic, policy-aware selection.

This module describes deployments; it never authenticates, calls a model, or
proves a provider's terms of service. ``verified`` is an operator-controlled
configuration decision, not an entitlement inferred from a cached login.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path


class Transport(str, Enum):
    API = "api"
    CLI = "cli"
    LOCAL = "local"


class ExecutionLocation(str, Enum):
    LOCAL = "local"
    CLOUD = "cloud"


class EntitlementStatus(str, Enum):
    UNVERIFIED = "unverified"
    VERIFIED = "verified"
    DENIED = "denied"


class DataClass(str, Enum):
    PUBLIC = "public"
    INTERNAL = "internal"
    RESTRICTED = "restricted"


_MODALITIES = frozenset({"text", "image", "audio", "video"})


def _identifier(value: object, name: str) -> str:
    if not isinstance(value, str) or not value or value != value.strip():
        raise ValueError(f"{name} must be a nonempty string without outer whitespace")
    if value == "*":
        raise ValueError(f"{name} does not accept wildcard access")
    return value


def _reject_duplicate_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """Standard JSON lets the last duplicate win, which silently flips a setting such as ``enabled``."""
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key in registry JSON: {key}")
        result[key] = value
    return result


def _string_set(values: Iterable[str], name: str) -> frozenset[str]:
    if isinstance(values, (str, bytes, Mapping)):
        raise ValueError(f"{name} must be a collection, not a string or object")
    return frozenset(_identifier(value, name) for value in values)


def _modalities(values: Iterable[str]) -> frozenset[str]:
    result = _string_set(values, "input_modalities")
    if not result or not result <= _MODALITIES:
        raise ValueError("input_modalities must contain supported modality names")
    return result


def _boolean(value: object, name: str) -> None:
    if type(value) is not bool:
        raise ValueError(f"{name} must be a boolean")


@dataclass(frozen=True, slots=True)
class RequestRequirements:
    tenant_id: str
    data_class: DataClass = DataClass.PUBLIC
    local_only: bool = False
    input_modalities: frozenset[str] = field(default_factory=lambda: frozenset({"text"}))
    requires_structured_output: bool = False

    def __post_init__(self) -> None:
        _identifier(self.tenant_id, "tenant_id")
        object.__setattr__(self, "data_class", DataClass(self.data_class))
        object.__setattr__(self, "input_modalities", _modalities(self.input_modalities))
        _boolean(self.local_only, "local_only")
        _boolean(self.requires_structured_output, "requires_structured_output")


@dataclass(frozen=True, slots=True)
class Deployment:
    id: str
    provider: str
    model_id: str
    transport: Transport
    execution_location: ExecutionLocation
    enabled: bool = False
    entitlement_status: EntitlementStatus = EntitlementStatus.UNVERIFIED
    allowed_tenants: frozenset[str] = field(default_factory=frozenset)
    allowed_data_classes: frozenset[DataClass] = field(default_factory=frozenset)
    input_modalities: frozenset[str] = field(default_factory=lambda: frozenset({"text"}))
    supports_structured_output: bool = False
    priority: int = 100
    entitlement_note: str = ""

    def __post_init__(self) -> None:
        for name in ("id", "provider", "model_id"):
            _identifier(getattr(self, name), name)
        object.__setattr__(self, "transport", Transport(self.transport))
        object.__setattr__(self, "execution_location", ExecutionLocation(self.execution_location))
        object.__setattr__(self, "entitlement_status", EntitlementStatus(self.entitlement_status))
        object.__setattr__(self, "allowed_tenants", _string_set(self.allowed_tenants, "allowed_tenants"))
        if isinstance(self.allowed_data_classes, (str, bytes, Mapping)):
            raise ValueError("allowed_data_classes must be a collection, not a string or object")
        object.__setattr__(
            self,
            "allowed_data_classes",
            frozenset(DataClass(v) for v in self.allowed_data_classes),
        )
        object.__setattr__(self, "input_modalities", _modalities(self.input_modalities))
        _boolean(self.enabled, "enabled")
        _boolean(self.supports_structured_output, "supports_structured_output")
        if type(self.priority) is not int or self.priority < 0:
            raise ValueError("priority must be a nonnegative integer")
        if not isinstance(self.entitlement_note, str):
            raise ValueError("entitlement_note must be a string")
        if self.transport is Transport.LOCAL and self.execution_location is not ExecutionLocation.LOCAL:
            raise ValueError("local transport requires local execution_location")


def rejection_reasons(deployment: Deployment, requirements: RequestRequirements) -> tuple[str, ...]:
    """Return every failed constraint; no constraint is relaxed for fallback."""
    reasons: list[str] = []
    if not deployment.enabled:
        reasons.append("disabled")
    if deployment.entitlement_status is not EntitlementStatus.VERIFIED:
        reasons.append("entitlement_not_verified")
    if requirements.tenant_id not in deployment.allowed_tenants:
        reasons.append("tenant_not_allowed")
    if requirements.data_class not in deployment.allowed_data_classes:
        reasons.append("data_class_not_allowed")
    if requirements.local_only and deployment.execution_location is not ExecutionLocation.LOCAL:
        reasons.append("local_execution_required")
    if not requirements.input_modalities <= deployment.input_modalities:
        reasons.append("unsupported_input_modality")
    if requirements.requires_structured_output and not deployment.supports_structured_output:
        reasons.append("structured_output_not_supported")
    return tuple(reasons)


class DeploymentNotEligibleError(ValueError):
    def __init__(self, deployment_id: str, reasons: tuple[str, ...]) -> None:
        self.deployment_id = deployment_id
        self.reasons = reasons
        super().__init__(f"Deployment {deployment_id!r} rejected: {', '.join(reasons)}")


class NoEligibleDeploymentError(LookupError):
    """No deployment meets the request; callers must preserve the requirements."""


def require_eligible(deployment: Deployment, requirements: RequestRequirements) -> None:
    reasons = rejection_reasons(deployment, requirements)
    if reasons:
        raise DeploymentNotEligibleError(deployment.id, reasons)


@dataclass(frozen=True, slots=True)
class DeploymentRegistry:
    deployments: tuple[Deployment, ...]

    def __post_init__(self) -> None:
        deployments = tuple(self.deployments)
        if not all(isinstance(value, Deployment) for value in deployments):
            raise ValueError("registry entries must be Deployment instances")
        if len({value.id for value in deployments}) != len(deployments):
            raise ValueError("deployment IDs must be unique")
        object.__setattr__(self, "deployments", deployments)

    def eligible(self, requirements: RequestRequirements) -> tuple[Deployment, ...]:
        return tuple(
            sorted(
                (value for value in self.deployments if not rejection_reasons(value, requirements)),
                key=lambda value: (value.priority, value.id),
            )
        )

    def select(self, requirements: RequestRequirements) -> Deployment:
        candidates = self.eligible(requirements)
        if not candidates:
            raise NoEligibleDeploymentError("No deployment satisfies all request requirements")
        return candidates[0]

    @classmethod
    def from_json_file(cls, path: str | Path) -> DeploymentRegistry:
        return cls.from_json(Path(path).read_text(encoding="utf-8"))

    @classmethod
    def from_json(cls, content: str) -> DeploymentRegistry:
        raw = json.loads(content, object_pairs_hook=_reject_duplicate_keys)
        if not isinstance(raw, dict) or set(raw) != {"schema_version", "deployments"}:
            raise ValueError("registry requires only schema_version and deployments")
        if type(raw["schema_version"]) is not int or raw["schema_version"] != 1:
            raise ValueError("unsupported deployment registry schema_version")
        if not isinstance(raw["deployments"], list):
            raise ValueError("deployments must be an array")
        entries: list[Deployment] = []
        for entry in raw["deployments"]:
            if not isinstance(entry, dict):
                raise ValueError("each deployment must be an object")
            try:
                entries.append(Deployment(**entry))
            except TypeError as exc:
                raise ValueError("invalid deployment fields or collection types") from exc
        return cls(tuple(entries))
