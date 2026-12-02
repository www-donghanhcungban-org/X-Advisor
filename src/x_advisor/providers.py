"""Provider boundary and an explicitly non-AI, local deterministic test double.

There are deliberately no API clients, subprocesses, cached-login readers, or
network operations here. Real providers require a separate implementation and
an independently verified deployment configuration.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Protocol, runtime_checkable

from .models import Deployment, ExecutionLocation, RequestRequirements, Transport, require_eligible


@dataclass(frozen=True, slots=True)
class GenerationRequest:
    requirements: RequestRequirements
    prompt: str
    evidence_text: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.requirements, RequestRequirements):
            raise ValueError("requirements must be RequestRequirements")
        if not isinstance(self.prompt, str) or not self.prompt.strip():
            raise ValueError("prompt must be a nonempty string")
        if not isinstance(self.evidence_text, str):
            raise ValueError("evidence_text must be a string")


@dataclass(frozen=True, slots=True)
class GenerationResult:
    deployment_id: str
    reply_text: str
    is_mock: bool
    # Parsed JSON object (lists and nested values allowed); the router validates it as a ReplyProposal.
    structured_output: Mapping[str, Any] | None = None

    def __post_init__(self) -> None:
        if self.structured_output is not None:
            object.__setattr__(self, "structured_output", MappingProxyType(dict(self.structured_output)))


@runtime_checkable
class Provider(Protocol):
    def generate(self, request: GenerationRequest) -> GenerationResult:
        """Generate a proposal; this method never grants permission to send it."""
        ...


@dataclass(frozen=True, slots=True)
class MockProvider:
    """Return a fixed demo template without interpreting the customer prompt."""

    deployment: Deployment

    def __post_init__(self) -> None:
        if (
            self.deployment.provider != "mock"
            or self.deployment.transport is not Transport.LOCAL
            or self.deployment.execution_location is not ExecutionLocation.LOCAL
            or self.deployment.input_modalities != frozenset({"text"})
        ):
            raise ValueError("MockProvider requires a local, text-only mock deployment")

    def generate(self, request: GenerationRequest) -> GenerationResult:
        # Validate again at the provider boundary so bypassing registry.select
        # cannot bypass tenant, data, entitlement, or capability restrictions.
        require_eligible(self.deployment, request.requirements)
        if request.evidence_text.strip():
            reply = "DEMO — nội dung mẫu từ dữ liệu được truyền vào: " + request.evidence_text.strip()
        else:
            reply = "DEMO — chưa có dữ liệu tham chiếu. Cần người phụ trách bổ sung thông tin."
        structured: dict[str, str | bool] | None = None
        if request.requirements.requires_structured_output:
            structured = {
                "reply_text": reply,
                "is_mock": True,
                "needs_human_review": True,
            }
        return GenerationResult(self.deployment.id, reply, True, structured)
