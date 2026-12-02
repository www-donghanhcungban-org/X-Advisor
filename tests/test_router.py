"""Router: primary and fallback deployments, standard failures, budget, data scope (ROADMAP P0 07)."""

import unittest
from typing import Any

from x_advisor.contracts import (
    SCHEMA_VERSION,
    Capabilities,
    HealthStatus,
    ModelCallError,
    ModelErrorKind,
)
from x_advisor.models import (
    DataClass,
    Deployment,
    DeploymentRegistry,
    NoEligibleDeploymentError,
    RequestRequirements,
)
from x_advisor.providers import GenerationRequest, GenerationResult
from x_advisor.router import AllDeploymentsFailedError, ModelCancelledError, ModelRefusedError, Router

TENANT = "tenant-a"


def deployment(
    dep_id: str, priority: int, *, local: bool = False, tenants: set[str] | None = None
) -> Deployment:
    return Deployment(
        id=dep_id,
        provider="vendor",
        model_id=f"model-{dep_id}",
        transport="local" if local else "api",
        execution_location="local" if local else "cloud",
        enabled=True,
        entitlement_status="verified",
        allowed_tenants=tenants if tenants is not None else {TENANT},
        allowed_data_classes={"public", "internal"},
        supports_structured_output=True,
        priority=priority,
    )


def good_output() -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "content": "Mở cửa 08:00–17:00.",
        "intent": "opening_hours",
        "source_refs": ["faq:hours@1"],
        "proposed_action": "reply",
    }


def ok(dep_id: str) -> GenerationResult:
    return GenerationResult(dep_id, "Mở cửa 08:00–17:00.", False, good_output())


class FakeAdapter:
    """Plays back one behavior per call: a result, an exception to raise, or a callable."""

    def __init__(self, dep_id: str, *behaviors: object, cost: int = 0, healthy: bool = True) -> None:
        self.dep_id = dep_id
        self.behaviors = list(behaviors) or [ok(dep_id)]
        self.cost = cost
        self.healthy = healthy
        self.calls = 0
        self.cancelled: list[str] = []

    def describe_capabilities(self) -> Capabilities:
        return Capabilities(self.dep_id, frozenset({"text"}), True, self.cost)

    def health(self) -> HealthStatus:
        return HealthStatus(self.healthy, "" if self.healthy else "down")

    def generate(self, request: GenerationRequest) -> GenerationResult:
        behavior = self.behaviors[min(self.calls, len(self.behaviors) - 1)]
        self.calls += 1
        if isinstance(behavior, BaseException):
            raise behavior
        if callable(behavior):
            return behavior()  # type: ignore[no-any-return]
        if not isinstance(behavior, GenerationResult):
            raise TypeError("a FakeAdapter behavior is a result, an exception or a callable")
        return behavior

    def cancel(self, request_id: str) -> None:
        self.cancelled.append(request_id)


def quota() -> ModelCallError:
    return ModelCallError(ModelErrorKind.QUOTA, "daily limit")


class RouterTestCase(unittest.TestCase):
    def build(
        self,
        adapters: dict[str, FakeAdapter],
        *,
        deployments: list[Deployment] | None = None,
    ) -> Router:
        registry = DeploymentRegistry(
            tuple(
                deployments
                if deployments is not None
                else [deployment("primary", 1), deployment("backup", 2), deployment("local", 3, local=True)]
            )
        )
        return Router(registry, adapters)

    def route(self, router: Router, **kwargs: Any) -> Any:
        requirements = kwargs.pop("requirements", RequestRequirements(TENANT, DataClass.PUBLIC))
        return router.route(
            requirements, "Giờ mở cửa?", "faq", request_id=kwargs.pop("request_id", "req-1"), **kwargs
        )


class RoutingTests(RouterTestCase):
    def test_the_best_eligible_deployment_answers_and_is_recorded(self) -> None:
        adapters = {name: FakeAdapter(name) for name in ("primary", "backup", "local")}
        result = self.route(self.build(adapters))
        self.assertEqual("primary", result.deployment_id)
        self.assertEqual("opening_hours", result.proposal.intent)
        self.assertEqual([("primary", "ok")], [(a.deployment_id, a.outcome) for a in result.attempts])
        self.assertEqual(0, adapters["backup"].calls)

    def test_each_standard_failure_falls_back_to_the_next_deployment(self) -> None:
        failures: dict[str, object] = {
            "quota": quota(),
            "timeout": ModelCallError(ModelErrorKind.TIMEOUT, "30s"),
            "unavailable": ModelCallError(ModelErrorKind.UNAVAILABLE, "503"),
            "malformed-adapter-error": ModelCallError(ModelErrorKind.MALFORMED, "bad json"),
            "no-structured-output": GenerationResult("primary", "chỉ có chữ", False),
            "invalid-proposal": GenerationResult(
                "primary", "x", False, {**good_output(), "schema_version": 9}
            ),
            "wrong-deployment": ok("somebody-else"),
            "unexpected": RuntimeError("secret-token-123 leaked in a stack trace"),
        }
        for name, failure in failures.items():
            with self.subTest(failure=name):
                adapters = {
                    "primary": FakeAdapter("primary", failure),
                    "backup": FakeAdapter("backup"),
                    "local": FakeAdapter("local"),
                }
                result = self.route(self.build(adapters))
                self.assertEqual("backup", result.deployment_id)
                self.assertEqual(2, len(result.attempts))
                self.assertNotEqual("ok", result.attempts[0].outcome)
                self.assertNotIn("secret-token", repr(result.attempts))

    def test_a_refusal_is_final_and_never_shopped_around(self) -> None:
        adapters = {
            "primary": FakeAdapter("primary", ModelCallError(ModelErrorKind.REFUSAL, "policy")),
            "backup": FakeAdapter("backup"),
            "local": FakeAdapter("local"),
        }
        with self.assertRaises(ModelRefusedError) as caught:
            self.route(self.build(adapters))
        self.assertEqual("primary", caught.exception.deployment_id)
        self.assertEqual(0, adapters["backup"].calls)

    def test_when_every_deployment_fails_the_error_lists_each_attempt(self) -> None:
        adapters = {
            "primary": FakeAdapter("primary", quota()),
            "backup": FakeAdapter("backup", ModelCallError(ModelErrorKind.TIMEOUT)),
            "local": FakeAdapter("local", ModelCallError(ModelErrorKind.UNAVAILABLE)),
        }
        with self.assertRaises(AllDeploymentsFailedError) as caught:
            self.route(self.build(adapters))
        self.assertEqual(
            [("primary", "quota"), ("backup", "timeout"), ("local", "unavailable")],
            [(a.deployment_id, a.outcome) for a in caught.exception.attempts],
        )

    def test_max_attempts_bounds_how_many_deployments_are_tried(self) -> None:
        adapters = {name: FakeAdapter(name, quota()) for name in ("primary", "backup", "local")}
        with self.assertRaises(AllDeploymentsFailedError):
            self.route(self.build(adapters), max_attempts=1)
        self.assertEqual((1, 0, 0), tuple(adapters[n].calls for n in ("primary", "backup", "local")))

    def test_an_unhealthy_or_missing_or_mismatched_adapter_is_skipped_without_a_call(self) -> None:
        adapters = {
            "primary": FakeAdapter("primary", healthy=False),
            # no adapter at all for "backup"
            "local": FakeAdapter("local"),
        }
        result = self.route(self.build(adapters))
        self.assertEqual("local", result.deployment_id)
        self.assertEqual(
            [("primary", "unhealthy"), ("backup", "no_adapter"), ("local", "ok")],
            [(a.deployment_id, a.outcome) for a in result.attempts],
        )
        self.assertEqual(0, adapters["primary"].calls)

    def test_an_adapter_that_reports_another_deployment_is_not_trusted(self) -> None:
        adapters = {"primary": FakeAdapter("someone-else")}
        router = self.build(adapters, deployments=[deployment("primary", 1)])
        with self.assertRaises(AllDeploymentsFailedError) as caught:
            self.route(router)
        self.assertEqual(
            [("primary", "adapter_mismatch")],
            [(a.deployment_id, a.outcome) for a in caught.exception.attempts],
        )
        self.assertEqual(0, adapters["primary"].calls)


class DataScopeTests(RouterTestCase):
    def test_a_local_only_request_never_reaches_a_cloud_adapter_even_when_local_fails(self) -> None:
        adapters = {
            "primary": FakeAdapter("primary"),
            "backup": FakeAdapter("backup"),
            "local": FakeAdapter("local", ModelCallError(ModelErrorKind.UNAVAILABLE)),
        }
        requirements = RequestRequirements(TENANT, DataClass.INTERNAL, local_only=True)
        with self.assertRaises(AllDeploymentsFailedError):
            self.route(self.build(adapters), requirements=requirements)
        self.assertEqual(0, adapters["primary"].calls + adapters["backup"].calls)
        self.assertEqual(1, adapters["local"].calls)

    def test_a_local_only_request_with_no_local_deployment_is_not_served(self) -> None:
        adapters = {"primary": FakeAdapter("primary")}
        router = self.build(adapters, deployments=[deployment("primary", 1)])
        with self.assertRaises(NoEligibleDeploymentError):
            self.route(router, requirements=RequestRequirements(TENANT, local_only=True))
        self.assertEqual(0, adapters["primary"].calls)

    def test_a_deployment_not_allowed_for_the_tenant_is_never_called(self) -> None:
        adapters = {"primary": FakeAdapter("primary"), "backup": FakeAdapter("backup")}
        router = self.build(
            adapters,
            deployments=[deployment("primary", 1, tenants={"tenant-z"}), deployment("backup", 2)],
        )
        result = self.route(router)
        self.assertEqual("backup", result.deployment_id)
        self.assertEqual(0, adapters["primary"].calls)


class BudgetAndCancelTests(RouterTestCase):
    def test_a_call_that_would_exceed_the_budget_is_not_made(self) -> None:
        adapters = {
            "primary": FakeAdapter("primary", quota(), cost=5),
            "backup": FakeAdapter("backup", cost=5),
        }
        router = self.build(adapters, deployments=[deployment("primary", 1), deployment("backup", 2)])
        with self.assertRaises(AllDeploymentsFailedError) as caught:
            self.route(router, max_cost_minor=7)
        self.assertEqual(
            [("primary", "quota"), ("backup", "budget_exhausted")],
            [(a.deployment_id, a.outcome) for a in caught.exception.attempts],
        )
        self.assertEqual(0, adapters["backup"].calls)

    def test_a_failed_attempt_still_spends_its_cost_and_the_total_is_reported(self) -> None:
        adapters = {
            "primary": FakeAdapter("primary", quota(), cost=3),
            "backup": FakeAdapter("backup", cost=4),
        }
        router = self.build(adapters, deployments=[deployment("primary", 1), deployment("backup", 2)])
        result = self.route(router, max_cost_minor=7)
        self.assertEqual(7, result.spent_minor)
        self.assertEqual("backup", result.deployment_id)

    def test_a_zero_budget_allows_only_free_deployments(self) -> None:
        free = {"primary": FakeAdapter("primary", cost=0)}
        router = self.build(free, deployments=[deployment("primary", 1)])
        self.assertEqual("primary", self.route(router, max_cost_minor=0).deployment_id)
        paid = {"primary": FakeAdapter("primary", cost=1)}
        with self.assertRaises(AllDeploymentsFailedError):
            self.route(self.build(paid, deployments=[deployment("primary", 1)]), max_cost_minor=0)

    def test_cancelling_before_a_call_stops_everything_and_tells_the_adapters(self) -> None:
        adapters = {name: FakeAdapter(name) for name in ("primary", "backup", "local")}
        with self.assertRaises(ModelCancelledError):
            self.route(self.build(adapters), cancelled=lambda: True)
        self.assertEqual(0, sum(a.calls for a in adapters.values()))

    def test_cancelling_after_a_failure_cancels_the_attempted_adapters_only(self) -> None:
        adapters = {
            "primary": FakeAdapter("primary", quota()),
            "backup": FakeAdapter("backup"),
            "local": FakeAdapter("local"),
        }
        state = {"calls": 0}

        def cancelled() -> bool:
            state["calls"] += 1
            return state["calls"] > 1  # false before the first attempt, true before the second

        with self.assertRaises(ModelCancelledError):
            self.route(self.build(adapters), cancelled=cancelled, request_id="req-9")
        self.assertEqual(["req-9"], adapters["primary"].cancelled)
        self.assertEqual([], adapters["backup"].cancelled)
        self.assertEqual(0, adapters["backup"].calls)

    def test_an_adapter_reporting_cancelled_ends_the_request(self) -> None:
        adapters = {
            "primary": FakeAdapter("primary", ModelCallError(ModelErrorKind.CANCELLED)),
            "backup": FakeAdapter("backup"),
        }
        router = self.build(adapters, deployments=[deployment("primary", 1), deployment("backup", 2)])
        with self.assertRaises(ModelCancelledError):
            self.route(router)
        self.assertEqual(0, adapters["backup"].calls)


class ArgumentTests(RouterTestCase):
    def test_bad_arguments_and_adapters_are_rejected(self) -> None:
        router = self.build({"primary": FakeAdapter("primary")}, deployments=[deployment("primary", 1)])
        for kwargs in (
            {"max_attempts": 0},
            {"max_attempts": True},
            {"max_cost_minor": -1},
            {"max_cost_minor": 1.5},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.route(router, **kwargs)
        with self.assertRaises(ValueError):
            self.route(router, request_id="")
        with self.assertRaises(ValueError):
            Router(DeploymentRegistry(()), {"x": object()})  # type: ignore[dict-item]

    def test_the_callable_type_is_used_for_the_cancel_hook(self) -> None:
        def hook() -> bool:
            return False

        router = self.build({"primary": FakeAdapter("primary")}, deployments=[deployment("primary", 1)])
        self.assertEqual("primary", self.route(router, cancelled=hook).deployment_id)


if __name__ == "__main__":
    unittest.main()
