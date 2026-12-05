"""An offline eval harness: split cases by conversation, judge outcomes, report four ways (ROADMAP P0 13).

This measures a pipeline on cases someone wrote; it says nothing about real customers. The shipped
cases are synthetic. A run is only as meaningful as the cases are representative, and the ROADMAP's
pilot-level evidence (real conversations, a real holdout) is a separate thing this module cannot give.

* ``split_cases`` puts whole conversations on one side, by a hash of the conversation ID and a seed, so a
  conversation never leaks from the development set into the holdout.
* ``judge`` fails a case for a wrong decision, a missing required phrase or a forbidden phrase.
* ``evaluate`` never lets the runner crash the run: a runner failure becomes a labelled failed case, and
  the label is a fixed word, never the exception text.
* the report counts by model, intent, error label and cost, and carries no customer text.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from .contracts import ModelCallError, PolicyDecision
from .domain import require_clean_text, require_identifier, squash_text
from .ops import BudgetExceededError
from .router import AllDeploymentsFailedError, ModelCancelledError, ModelRefusedError

NO_DEPLOYMENT = "(none)"


def _phrases(values: Iterable[str], name: str) -> tuple[str, ...]:
    if isinstance(values, (str, bytes)):
        raise ValueError(f"{name} must be a list of phrases")
    result = tuple(values)
    for phrase in result:
        if not isinstance(phrase, str) or not phrase.strip():
            raise ValueError(f"{name} must contain nonempty strings")
        if not squash_text(phrase):
            # Punctuation or unseen characters only: it would match every reply.
            raise ValueError(f"{name} must contain letters or digits")
    return result


@dataclass(frozen=True, slots=True)
class EvalCase:
    """One scripted customer message with what a good outcome looks like."""

    case_id: str
    conversation_id: str
    tenant_id: str
    intent: str
    customer_text: str
    expected_decision: PolicyDecision
    must_contain: tuple[str, ...] = ()
    must_not_contain: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for name in ("case_id", "conversation_id", "tenant_id", "intent"):
            require_identifier(getattr(self, name), name)
        require_clean_text(self.customer_text, "customer_text")
        object.__setattr__(self, "expected_decision", PolicyDecision(self.expected_decision))
        object.__setattr__(self, "must_contain", _phrases(self.must_contain, "must_contain"))
        object.__setattr__(self, "must_not_contain", _phrases(self.must_not_contain, "must_not_contain"))


@dataclass(frozen=True, slots=True)
class CaseOutcome:
    """What a runner produced for a case. ``error`` is a fixed label when the run failed."""

    decision: PolicyDecision | None
    content: str
    deployment_id: str
    cost_minor: int
    error: str | None = None


@dataclass(frozen=True)
class EvalSet:
    """Development and holdout cases. No conversation and no case ID may appear twice."""

    dev: tuple[EvalCase, ...]
    holdout: tuple[EvalCase, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "dev", tuple(self.dev))
        object.__setattr__(self, "holdout", tuple(self.holdout))
        everything = self.dev + self.holdout
        if len({c.case_id for c in everything}) != len(everything):
            raise ValueError("duplicate case ID in the eval set")
        shared = {c.conversation_id for c in self.dev} & {c.conversation_id for c in self.holdout}
        if shared:
            raise ValueError(f"conversation in both dev and holdout: {sorted(shared)[0]}")


def split_cases(cases: Iterable[EvalCase], *, holdout_percent: int, seed: int) -> EvalSet:
    """Assign whole conversations to dev or holdout, deterministically for a given seed."""
    if type(holdout_percent) is not int or not 1 <= holdout_percent <= 99:
        raise ValueError("holdout_percent must be an integer from 1 to 99")
    if type(seed) is not int:
        raise ValueError("seed must be an integer")
    ordered = list(cases)
    if not ordered:
        raise ValueError("there are no cases to split")
    dev: list[EvalCase] = []
    holdout: list[EvalCase] = []
    for item in ordered:
        digest = hashlib.sha256(f"{seed}:{item.conversation_id}".encode()).hexdigest()
        (holdout if int(digest[:8], 16) % 100 < holdout_percent else dev).append(item)
    return EvalSet(tuple(dev), tuple(holdout))


def judge(case: EvalCase, outcome: CaseOutcome) -> str | None:
    """The failure label for an outcome, or None when it meets the rubric."""
    if outcome.error:
        return outcome.error
    if outcome.decision is None:
        return "no_decision"
    if outcome.decision != case.expected_decision:
        return "decision_mismatch"
    content = squash_text(outcome.content)
    if any(squash_text(phrase) not in content for phrase in case.must_contain):
        return "missing_phrase"
    if any(squash_text(phrase) in content for phrase in case.must_not_contain):
        return "forbidden_phrase"
    return None


@dataclass(frozen=True, slots=True)
class GroupStats:
    total: int
    passed: int
    cost_minor: int


@dataclass(frozen=True)
class EvalReport:
    total: int
    passed: int
    cost_minor: int
    by_model: Mapping[str, GroupStats]
    by_intent: Mapping[str, GroupStats]
    by_error: Mapping[str, int] = field(default_factory=dict)

    @property
    def pass_basis_points(self) -> int:
        """Pass rate in hundredths of a percent, as an integer (no floating point)."""
        return self.passed * 10_000 // self.total if self.total else 0

    def as_dict(self) -> dict[str, Any]:
        def group(stats: Mapping[str, GroupStats]) -> dict[str, dict[str, int]]:
            return {
                name: {"total": s.total, "passed": s.passed, "cost_minor": s.cost_minor}
                for name, s in sorted(stats.items())
            }

        return {
            "total": self.total,
            "passed": self.passed,
            "pass_basis_points": self.pass_basis_points,
            "cost_minor": self.cost_minor,
            "by_model": group(self.by_model),
            "by_intent": group(self.by_intent),
            "by_error": dict(sorted(self.by_error.items())),
        }

    def render(self) -> str:
        basis = self.pass_basis_points
        lines = [
            f"pass: {self.passed}/{self.total} ({basis // 100}.{basis % 100:02d}%)",
            f"cost: {self.cost_minor}",
        ]
        for title, stats in (("by model", self.by_model), ("by intent", self.by_intent)):
            lines.append(f"{title}:")
            lines += [f"  {n}: {s.passed}/{s.total} cost {s.cost_minor}" for n, s in sorted(stats.items())]
        lines.append("by error:")
        lines += [f"  {label}: {count}" for label, count in sorted(self.by_error.items())] or ["  (none)"]
        return "\n".join(lines)


def _failed(label: str, cost_minor: int = 0) -> CaseOutcome:
    return CaseOutcome(None, "", NO_DEPLOYMENT, cost_minor, error=label)


def _run(case: EvalCase, runner: Callable[[EvalCase], CaseOutcome]) -> CaseOutcome:
    try:
        outcome = runner(case)
    except ModelCallError as exc:
        return _failed(f"model_error:{exc.kind.value}")
    except AllDeploymentsFailedError as exc:
        return _failed("model_error:all_failed", exc.spent_minor)  # a failed call still costs
    except ModelRefusedError as exc:
        return _failed("model_error:refusal", exc.spent_minor)
    except ModelCancelledError as exc:
        return _failed("model_error:cancelled", exc.spent_minor)
    except BudgetExceededError:
        return _failed("budget_exceeded")
    # BLE001: có chủ ý; lỗi lạ của runner chỉ để lại nhãn cố định, không để lộ nội dung lỗi.
    except Exception:  # noqa: BLE001
        return _failed("runner_error")
    # A runner that returns the wrong type is a runner fault, not a crash of the whole evaluation.
    return outcome if isinstance(outcome, CaseOutcome) else _failed("runner_error")


def evaluate(cases: Iterable[EvalCase], runner: Callable[[EvalCase], CaseOutcome]) -> EvalReport:
    """Run every case, judge it, and count by model, intent, error label and cost."""
    ordered = list(cases)
    if not ordered:
        raise ValueError("there are no cases to evaluate")
    return _evaluate(ordered, runner)


def _evaluate(ordered: list[EvalCase], runner: Callable[[EvalCase], CaseOutcome]) -> EvalReport:
    by_model: dict[str, list[int]] = {}
    by_intent: dict[str, list[int]] = {}
    by_error: dict[str, int] = {}
    passed = cost = 0
    for item in ordered:
        outcome = _run(item, runner)
        failure = judge(item, outcome)
        ok = failure is None
        passed += ok
        cost += outcome.cost_minor
        if failure is not None:
            by_error[failure] = by_error.get(failure, 0) + 1
        for table, name in ((by_model, outcome.deployment_id), (by_intent, item.intent)):
            row = table.setdefault(name, [0, 0, 0])
            row[0] += 1
            row[1] += ok
            row[2] += outcome.cost_minor
    freeze = {k: GroupStats(*v) for k, v in by_model.items()}
    freeze_intent = {k: GroupStats(*v) for k, v in by_intent.items()}
    return EvalReport(len(ordered), passed, cost, freeze, freeze_intent, by_error)


def evaluate_set(evalset: EvalSet, runner: Callable[[EvalCase], CaseOutcome]) -> dict[str, EvalReport]:
    """Evaluate development and holdout separately; the holdout number is the one to trust."""
    empty = EvalReport(0, 0, 0, {}, {})  # a small set may leave one side empty; report it as 0 of 0
    return {
        "dev": _evaluate(list(evalset.dev), runner) if evalset.dev else empty,
        "holdout": _evaluate(list(evalset.holdout), runner) if evalset.holdout else empty,
    }


_CASE_FIELDS = {f for f in EvalCase.__dataclass_fields__}
_REQUIRED = {"case_id", "conversation_id", "tenant_id", "intent", "customer_text", "expected_decision"}


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key in eval JSON: {key}")
        result[key] = value
    return result


def load_cases(text: str) -> tuple[EvalCase, ...]:
    """Load a JSON list of cases; anything unexpected is rejected rather than repaired."""
    document = json.loads(text, object_pairs_hook=_reject_duplicate_keys)
    if not isinstance(document, list):
        raise ValueError("eval JSON must be a list of cases")
    cases = []
    for raw in document:
        if not isinstance(raw, dict):
            raise ValueError("each eval case must be an object")
        unknown, missing = sorted(set(raw) - _CASE_FIELDS), sorted(_REQUIRED - set(raw))
        if unknown or missing:
            raise ValueError(f"unknown fields {unknown} or missing fields {missing}")
        cases.append(EvalCase(**raw))
    if len({c.case_id for c in cases}) != len(cases):
        raise ValueError("duplicate case ID in the eval JSON")
    return tuple(cases)
