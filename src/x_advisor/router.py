"""Choose a deployment, call it, and fall back safely (ROADMAP P0 07).

The router asks ``DeploymentRegistry`` which deployments may serve a request and tries them in
priority order. Eligibility is never relaxed for a fallback: a ``local_only`` request is only ever
sent to a local deployment, and a deployment a tenant or data class is not allowed on is never
called. Failures are reported as plain labels, not exception text, so nothing a vendor puts in an
error message can reach a log through the router.

A refusal is final: asking another model after one declined would be shopping for an answer.
Budget is checked before each call from the adapter's own worst-case cost, and a failed call still
counts, because it may have been billed.
"""

from __future__ import annotations

import contextlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from .contracts import ContractError, ModelAdapter, ModelCallError, ModelErrorKind, ReplyProposal
from .domain import require_identifier
from .models import DeploymentRegistry, NoEligibleDeploymentError, RequestRequirements
from .providers import GenerationRequest, GenerationResult


@dataclass(frozen=True, slots=True)
class Attempt:
    """One deployment considered for a request and what became of it (``ok`` or a failure label)."""

    deployment_id: str
    outcome: str


@dataclass(frozen=True, slots=True)
class RouteResult:
    proposal: ReplyProposal
    deployment_id: str
    attempts: tuple[Attempt, ...]
    spent_minor: int


class ModelRefusedError(Exception):
    """The chosen deployment declined the request; no other deployment was tried."""

    def __init__(self, deployment_id: str, attempts: tuple[Attempt, ...], spent_minor: int = 0) -> None:
        self.deployment_id = deployment_id
        self.attempts = attempts
        self.spent_minor = spent_minor
        super().__init__(f"deployment {deployment_id} refused the request")


class ModelCancelledError(Exception):
    """The request was cancelled by the caller or reported cancelled by an adapter."""

    def __init__(self, attempts: tuple[Attempt, ...], spent_minor: int = 0) -> None:
        self.attempts = attempts
        self.spent_minor = spent_minor
        super().__init__("the request was cancelled")


class AllDeploymentsFailedError(RuntimeError):
    """Every eligible deployment failed, was skipped or was out of budget; see ``attempts``.

    ``spent_minor`` is what the failed calls cost: a failed call still counts against a budget."""

    def __init__(self, attempts: tuple[Attempt, ...], spent_minor: int = 0) -> None:
        self.attempts = attempts
        self.spent_minor = spent_minor
        super().__init__("no deployment produced a valid proposal")


def _whole(value: object, name: str, *, minimum: int) -> int:
    if type(value) is not int or value < minimum:
        raise ValueError(f"{name} must be an integer of at least {minimum}")
    return value


class Router:
    def __init__(self, registry: DeploymentRegistry, adapters: Mapping[str, ModelAdapter]) -> None:
        for name, adapter in adapters.items():
            if not isinstance(adapter, ModelAdapter):
                raise ValueError(f"adapter for {name} does not implement ModelAdapter")
        self._registry = registry
        self._adapters = dict(adapters)

    def route(
        self,
        requirements: RequestRequirements,
        prompt: str,
        evidence_text: str = "",
        *,
        request_id: str,
        max_attempts: int = 3,
        max_cost_minor: int | None = None,
        cancelled: Callable[[], bool] | None = None,
    ) -> RouteResult:
        require_identifier(request_id, "request_id")
        _whole(max_attempts, "max_attempts", minimum=1)
        if max_cost_minor is not None:
            _whole(max_cost_minor, "max_cost_minor", minimum=0)
        candidates = self._registry.eligible(requirements)
        if not candidates:
            raise NoEligibleDeploymentError("No deployment satisfies all request requirements")

        attempts: list[Attempt] = []
        tried: list[ModelAdapter] = []
        spent = 0
        calls = 0
        for deployment in candidates:
            if calls >= max_attempts:
                break
            if cancelled is not None and cancelled():
                self._cancel(tried, request_id)
                raise ModelCancelledError(tuple(attempts), spent)
            adapter, cost, skip = self._probe(deployment.id)
            if skip is None and max_cost_minor is not None and spent + cost > max_cost_minor:
                skip = "budget_exhausted"
            if adapter is None or skip is not None:
                attempts.append(Attempt(deployment.id, skip or "no_adapter"))
                continue

            calls += 1
            spent += cost
            tried.append(adapter)
            outcome, proposal = self._call(adapter, deployment.id, requirements, prompt, evidence_text)
            attempts.append(Attempt(deployment.id, outcome))
            if outcome == ModelErrorKind.REFUSAL.value:
                raise ModelRefusedError(deployment.id, tuple(attempts), spent)
            if outcome == ModelErrorKind.CANCELLED.value:
                self._cancel(tried, request_id)
                raise ModelCancelledError(tuple(attempts), spent)
            if proposal is not None:
                return RouteResult(proposal, deployment.id, tuple(attempts), spent)
        raise AllDeploymentsFailedError(tuple(attempts), spent)

    def _probe(self, deployment_id: str) -> tuple[ModelAdapter | None, int, str | None]:
        """The adapter, its per-call cost, and why it must be skipped (None when it can be called)."""
        adapter = self._adapters.get(deployment_id)
        if adapter is None:
            return None, 0, "no_adapter"
        try:
            capabilities = adapter.describe_capabilities()
            if capabilities.deployment_id != deployment_id:
                return adapter, 0, "adapter_mismatch"
            if not adapter.health().ok:
                return adapter, 0, "unhealthy"
        # BLE001: có chủ ý; adapter lỗi khi dò thì bỏ qua, không để lộ nội dung lỗi.
        except Exception:  # noqa: BLE001
            return adapter, 0, "unhealthy"
        return adapter, capabilities.cost_per_call_minor, None

    @staticmethod
    def _call(
        adapter: ModelAdapter,
        deployment_id: str,
        requirements: RequestRequirements,
        prompt: str,
        evidence_text: str,
    ) -> tuple[str, ReplyProposal | None]:
        try:
            result = adapter.generate(GenerationRequest(requirements, prompt, evidence_text))
        except ModelCallError as exc:
            return exc.kind.value, None
        # BLE001: có chủ ý; lỗi lạ của adapter chỉ để lại nhãn, không để lộ nội dung (có thể chứa bí mật).
        except Exception:  # noqa: BLE001
            return "unexpected_error", None
        if not isinstance(result, GenerationResult):
            return "malformed", None
        if result.deployment_id != deployment_id:
            return "deployment_mismatch", None
        if result.structured_output is None:
            return "malformed", None
        try:
            proposal = ReplyProposal.from_mapping(result.structured_output)
        except ContractError:
            return "malformed", None
        return "ok", proposal

    @staticmethod
    def _cancel(adapters: list[ModelAdapter], request_id: str) -> None:
        for adapter in adapters:
            # Cancelling is best effort: a failing cancel must not hide the real outcome.
            with contextlib.suppress(Exception):
                adapter.cancel(request_id)
