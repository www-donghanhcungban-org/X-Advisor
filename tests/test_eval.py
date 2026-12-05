"""Offline eval harness: dev and holdout split by conversation, rubric, four-way report.

ROADMAP P0 13, offline fixture level: synthetic cases only, no model quality claim.
"""

import json
import unittest
from pathlib import Path

from x_advisor import (
    AllDeploymentsFailedError,
    BudgetExceededError,
    ModelCallError,
    ModelErrorKind,
    PolicyDecision,
)
from x_advisor.eval import (
    CaseOutcome,
    EvalCase,
    EvalSet,
    evaluate,
    evaluate_set,
    judge,
    load_cases,
    split_cases,
)

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "eval_cases.json"


def case(
    case_id: str = "c1",
    conversation: str = "conv-1",
    intent: str = "opening_hours",
    expected: PolicyDecision = PolicyDecision.REQUIRE_APPROVAL,
    **extra: object,
) -> EvalCase:
    return EvalCase(
        case_id=case_id,
        conversation_id=conversation,
        tenant_id="tenant-a",
        intent=intent,
        customer_text="Giờ mở cửa?",
        expected_decision=expected,
        **extra,  # type: ignore[arg-type]
    )


def outcome(
    decision: PolicyDecision | None = PolicyDecision.REQUIRE_APPROVAL,
    content: str = "Mở cửa 08:00–17:00.",
    model: str = "model-x",
    cost: int = 3,
) -> CaseOutcome:
    return CaseOutcome(decision, content, model, cost)


class JudgeNormalizationTests(unittest.TestCase):
    def test_the_phrase_check_ignores_accents_spacing_and_punctuation(self) -> None:
        required = case(must_contain=("giờ mở cửa",))
        for content in (
            "Giờ mở cửa: 08:00.",
            "gio mo cua 08:00",
            "GIỜ  MỞ-CỬA 08:00",
            "Giờ\u200b mở cửa 08:00",
        ):
            with self.subTest(content=content):
                self.assertIsNone(judge(required, outcome(content=content)))
        forbidden = case(must_not_contain=("hoàn tiền",))
        for content in ("Shop sẽ hoàn  tiền.", "Shop se hoan-tien nhe", "ｈｏàｎ tiền", "HOÀN, TIỀN"):
            with self.subTest(content=content):
                self.assertEqual("forbidden_phrase", judge(forbidden, outcome(content=content)))
        self.assertEqual("missing_phrase", judge(required, outcome(content="Mở cửa 08:00.")))


class PunctuationOnlyPhraseTests(unittest.TestCase):
    def test_a_phrase_with_nothing_but_punctuation_is_refused(self) -> None:
        for phrase in ("?", "!", " - ", "\u200b"):
            with self.subTest(phrase=phrase):
                with self.assertRaises(ValueError):
                    case(must_contain=(phrase,))
                with self.assertRaises(ValueError):
                    case(must_not_contain=(phrase,))


class FailedCallCostTests(unittest.TestCase):
    def test_a_failed_call_that_cost_something_is_counted(self) -> None:
        from x_advisor import ModelCancelledError, ModelRefusedError

        failures: list[Exception] = [
            AllDeploymentsFailedError((), 7),
            ModelRefusedError("rules", (), 5),
            ModelCancelledError((), 3),
        ]
        for failure in failures:
            with self.subTest(failure=type(failure).__name__):

                def runner(_: EvalCase, failure: Exception = failure) -> CaseOutcome:
                    raise failure

                report = evaluate([case()], runner)
                self.assertEqual(failure.spent_minor, report.cost_minor)  # type: ignore[attr-defined]
                self.assertEqual(0, report.passed)


class SplitTests(unittest.TestCase):
    def cases(self, conversations: int = 20, per_conversation: int = 3) -> list[EvalCase]:
        return [case(f"c{c}-{n}", f"conv-{c}") for c in range(conversations) for n in range(per_conversation)]

    def test_a_conversation_is_never_split_across_dev_and_holdout(self) -> None:
        evalset = split_cases(self.cases(), holdout_percent=30, seed=7)
        dev = {c.conversation_id for c in evalset.dev}
        hold = {c.conversation_id for c in evalset.holdout}
        self.assertTrue(dev and hold)
        self.assertEqual(set(), dev & hold)
        self.assertEqual(60, len(evalset.dev) + len(evalset.holdout))
        for conversation in dev | hold:  # every case of a conversation stays together
            members = {c.case_id for c in self.cases() if c.conversation_id == conversation}
            side = evalset.dev if conversation in dev else evalset.holdout
            self.assertEqual(members, {c.case_id for c in side if c.conversation_id == conversation})

    def test_the_split_is_deterministic_and_depends_on_the_seed(self) -> None:
        first = split_cases(self.cases(), holdout_percent=30, seed=7)
        again = split_cases(list(reversed(self.cases())), holdout_percent=30, seed=7)
        self.assertEqual({c.case_id for c in first.holdout}, {c.case_id for c in again.holdout})
        other = split_cases(self.cases(), holdout_percent=30, seed=8)
        self.assertNotEqual({c.case_id for c in first.holdout}, {c.case_id for c in other.holdout})

    def test_the_holdout_share_is_roughly_the_requested_one(self) -> None:
        evalset = split_cases(self.cases(conversations=200, per_conversation=1), holdout_percent=25, seed=1)
        share = len(evalset.holdout) * 100 // 200
        self.assertTrue(15 <= share <= 35, share)

    def test_overlapping_or_duplicate_sets_are_refused(self) -> None:
        with self.assertRaisesRegex(ValueError, "conversation"):
            EvalSet(dev=(case("a", "conv-1"),), holdout=(case("b", "conv-1"),))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            EvalSet(dev=(case("a", "conv-1"), case("a", "conv-2")), holdout=())
        for percent in (0, 100, -5, True):
            with self.subTest(percent=percent), self.assertRaises(ValueError):
                split_cases(self.cases(), holdout_percent=percent, seed=1)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            split_cases([], holdout_percent=30, seed=1)


class JudgeTests(unittest.TestCase):
    def test_a_case_passes_only_when_decision_and_wording_match(self) -> None:
        wanted = case(must_contain=("08:00",), must_not_contain=("hoàn tiền",))
        self.assertIsNone(judge(wanted, outcome()))
        self.assertEqual("decision_mismatch", judge(wanted, outcome(PolicyDecision.HANDOFF)))
        self.assertEqual("missing_phrase", judge(wanted, outcome(content="Mở cửa sáng sớm.")))
        self.assertEqual("forbidden_phrase", judge(wanted, outcome(content="08:00, có hoàn tiền nhé")))

    def test_phrases_match_without_regard_to_case_or_unicode_form(self) -> None:
        wanted = case(must_contain=("MỞ CỬA",))
        import unicodedata

        self.assertIsNone(judge(wanted, outcome(content=unicodedata.normalize("NFD", "mở cửa 08:00"))))

    def test_a_handoff_case_needs_no_wording(self) -> None:
        wanted = case(expected=PolicyDecision.HANDOFF)
        self.assertIsNone(judge(wanted, outcome(PolicyDecision.HANDOFF, content="")))

    def test_an_outcome_with_an_error_or_no_decision_fails_with_that_label(self) -> None:
        self.assertEqual(
            "model_error:quota", judge(case(), CaseOutcome(None, "", "(none)", 0, error="model_error:quota"))
        )
        self.assertEqual("no_decision", judge(case(), CaseOutcome(None, "", "(none)", 0)))


class ReportTests(unittest.TestCase):
    def test_the_report_counts_by_model_intent_error_and_cost(self) -> None:
        cases = [
            case("a", intent="opening_hours"),
            case("b", intent="opening_hours"),
            case("c", intent="price", expected=PolicyDecision.HANDOFF),
            case("d", intent="price", expected=PolicyDecision.HANDOFF),
        ]
        scripted = {
            "a": outcome(model="m1", cost=2),
            "b": outcome(PolicyDecision.ASK, model="m1", cost=2),  # wrong decision
            "c": outcome(PolicyDecision.HANDOFF, "", model="m2", cost=5),
            "d": CaseOutcome(None, "", "(none)", 0, error="model_error:timeout"),
        }
        report = evaluate(cases, lambda c: scripted[c.case_id])
        self.assertEqual((4, 2), (report.total, report.passed))
        self.assertEqual(5_000, report.pass_basis_points)
        self.assertEqual(
            {"m1": (2, 1, 4), "m2": (1, 1, 5), "(none)": (1, 0, 0)},
            {name: (s.total, s.passed, s.cost_minor) for name, s in report.by_model.items()},
        )
        self.assertEqual(
            {"opening_hours": (2, 1), "price": (2, 1)},
            {name: (s.total, s.passed) for name, s in report.by_intent.items()},
        )
        self.assertEqual({"decision_mismatch": 1, "model_error:timeout": 1}, dict(report.by_error))
        self.assertEqual(9, report.cost_minor)

    def test_failures_of_the_runner_become_labels_not_crashes(self) -> None:
        def runner(c: EvalCase) -> CaseOutcome:
            if c.case_id == "quota":
                raise ModelCallError(ModelErrorKind.QUOTA, "limit")
            if c.case_id == "all":
                raise AllDeploymentsFailedError(())
            if c.case_id == "budget":
                raise BudgetExceededError("no budget")
            raise RuntimeError("secret detail that must not be reported")

        report = evaluate([case("quota"), case("all"), case("budget"), case("boom")], runner)
        self.assertEqual(0, report.passed)
        self.assertEqual(
            {"model_error:quota": 1, "model_error:all_failed": 1, "budget_exceeded": 1, "runner_error": 1},
            dict(report.by_error),
        )
        self.assertNotIn("secret", json.dumps(report.as_dict()))

    def test_dev_and_holdout_are_reported_separately(self) -> None:
        evalset = EvalSet(dev=(case("d1", "conv-d"),), holdout=(case("h1", "conv-h"), case("h2", "conv-i")))
        results = evaluate_set(
            evalset, lambda c: outcome() if c.case_id != "h2" else outcome(PolicyDecision.ASK)
        )
        self.assertEqual((1, 1), (results["dev"].total, results["dev"].passed))
        self.assertEqual((2, 1), (results["holdout"].total, results["holdout"].passed))

    def test_the_text_report_has_all_four_views_and_never_the_customer_text(self) -> None:
        report = evaluate([case("a")], lambda c: outcome(model="m1", cost=2))
        text = report.render()
        for needle in ("pass", "m1", "opening_hours", "cost"):
            self.assertIn(needle, text.lower())
        self.assertNotIn("Giờ mở cửa?", text)
        self.assertEqual([], [k for k in report.as_dict() if "text" in k])

    def test_an_empty_run_is_an_error_not_a_hundred_percent(self) -> None:
        with self.assertRaises(ValueError):
            evaluate([], lambda c: outcome())


class FixtureTests(unittest.TestCase):
    def test_the_synthetic_cases_load_and_split_by_conversation(self) -> None:
        cases = load_cases(FIXTURE.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(cases), 16)
        self.assertEqual(len(cases), len({c.case_id for c in cases}))
        self.assertGreaterEqual(len({c.intent for c in cases}), 4)
        self.assertIn(PolicyDecision.HANDOFF, {c.expected_decision for c in cases})
        evalset = split_cases(cases, holdout_percent=30, seed=2026)
        self.assertTrue(evalset.dev and evalset.holdout)

    def test_bad_documents_are_rejected_not_repaired(self) -> None:
        good = json.loads(FIXTURE.read_text(encoding="utf-8"))[0]
        cases = {
            "not a list": json.dumps({"cases": [good]}),
            "invalid json": "[",
            "unknown field": json.dumps([{**good, "score": 5}]),
            "missing field": json.dumps([{k: v for k, v in good.items() if k != "intent"}]),
            "bad decision": json.dumps([{**good, "expected_decision": "send_now"}]),
            "duplicate key": '[{"case_id": "a", "case_id": "b"}]',
            "duplicate id": json.dumps([good, good]),
            "phrases not a list": json.dumps([{**good, "must_contain": "08:00"}]),
        }
        for name, text in cases.items():
            with self.subTest(case=name), self.assertRaises(ValueError):
                load_cases(text)


if __name__ == "__main__":
    unittest.main()
