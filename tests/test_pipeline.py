"""The whole flow, offline: channel event to proposal to human approval to a recorded send.

ROADMAP P0 02 to P0 12 wired together at fixture level; no model, no network, no real customer.
"""

import contextlib
import io
import json
import unittest
from pathlib import Path
from typing import Any

from x_advisor import (
    Advisor,
    BudgetTracker,
    ConversationKey,
    Draft,
    DraftState,
    InMemoryStore,
    JobState,
    ModelCallError,
    ModelErrorKind,
    OpsLog,
    OutboxState,
    PolicyViolation,
    SourceGuard,
    evaluate,
    load_cases,
    trace_draft,
)
from x_advisor.__main__ import main, run_pipeline_demo
from x_advisor.contracts import Capabilities, HealthStatus, PolicyDecision
from x_advisor.knowledge import EntryKind, KnowledgeBase, KnowledgeEntry
from x_advisor.mock_channel import AUTH_HEADER, MockChannel
from x_advisor.models import DataClass, Deployment, DeploymentRegistry, RequestRequirements
from x_advisor.pipeline import KnowledgeAnswerer, Pipeline, format_evidence
from x_advisor.providers import GenerationRequest, GenerationResult
from x_advisor.router import Router
from x_advisor.validator import Validator
from x_advisor.webhook import WebhookReceiver

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "eval_cases.json"
SHARED_KEY = "shared-key-for-tests"
NOW = 1_000


def knowledge() -> KnowledgeBase:
    base = KnowledgeBase()
    base.add(
        KnowledgeEntry(
            "tenant-a",
            "hours",
            EntryKind.FAQ,
            1,
            "Giờ mở cửa",
            "Cửa hàng mở cửa 08:00–17:00 mỗi ngày.",
            0,
            "owner-1",
        )
    )
    base.add(
        KnowledgeEntry(
            "tenant-a",
            "sku-1",
            EntryKind.PRODUCT,
            1,
            "Áo thun cotton",
            "Áo thun cotton 100%, giặt máy được.",
            0,
            "owner-1",
            price_minor=199_000,
            currency="VND",
        )
    )
    return base


def registry() -> DeploymentRegistry:
    return DeploymentRegistry(
        (
            Deployment(
                id="rules",
                provider="mock",
                model_id="knowledge-lookup-not-ai",
                transport="local",
                execution_location="local",
                enabled=True,
                entitlement_status="verified",
                allowed_tenants={"tenant-a", "tenant-b"},
                allowed_data_classes={"public", "internal"},
                supports_structured_output=True,
            ),
        )
    )


class FailingAdapter:
    """Always fails the same standard way, to drive the retry and handoff paths."""

    def __init__(self, kind: ModelErrorKind, cost: int = 0) -> None:
        self.kind = kind
        self.cost = cost
        self.calls = 0

    def describe_capabilities(self) -> Capabilities:
        return Capabilities("rules", frozenset({"text"}), True, self.cost)

    def health(self) -> HealthStatus:
        return HealthStatus(True)

    def generate(self, request: GenerationRequest) -> GenerationResult:
        self.calls += 1
        raise ModelCallError(self.kind, "scripted")

    def cancel(self, request_id: str) -> None:
        return None


class PipelineCase(unittest.TestCase):
    adapter_factory = staticmethod(lambda: KnowledgeAnswerer("rules"))

    def setUp(self) -> None:
        self.store = InMemoryStore()
        self.knowledge = knowledge()
        self.now = NOW
        self.advisor = Advisor(self.store, source_guard=SourceGuard(self.knowledge, lambda: self.now))
        self.advisor.set_kill_switch(False)
        self.log = OpsLog()
        self.adapter = self.adapter_factory()
        self.pipeline = self.build_pipeline()
        self.channel = MockChannel(SHARED_KEY, tenant_id="tenant-a", channel_account_id="account-a")
        self.receiver = WebhookReceiver(self.advisor, self.channel)

    def build_pipeline(self, budget: BudgetTracker | None = None) -> Pipeline:
        return Pipeline(
            self.advisor,
            self.knowledge,
            Validator(self.knowledge),
            Router(registry(), {"rules": self.adapter}),
            registry=registry(),
            budget=budget,
            log=self.log,
        )

    def say(self, text: str, *, chat: str = "chat-1", message: str = "m1") -> str:
        body = {"type": "text", "message_id": message, "chat_id": chat, "user_id": "user-1", "text": text}
        response = self.receiver.handle(
            {AUTH_HEADER: SHARED_KEY}, json.dumps(body, ensure_ascii=False).encode()
        )
        return response.outcome

    def key(self, chat: str = "chat-1") -> ConversationKey:
        return ConversationKey("tenant-a", "mock", "account-a", chat, "user-1")

    def step(self, now: int = NOW) -> Any:
        return self.pipeline.process_next(owner="worker-1", now_ms=now)


class FlowTests(PipelineCase):
    def test_a_grounded_question_becomes_a_cited_draft_that_still_needs_a_human(self) -> None:
        self.assertEqual("accepted", self.say("Cửa hàng mở cửa lúc mấy giờ vậy?"))
        result = self.step()
        self.assertEqual("drafted", result.outcome)
        (draft,) = self.advisor.pending_drafts(self.key())
        self.assertIs(DraftState.DRAFT, draft.state)
        self.assertIn("08:00–17:00", draft.content)
        self.assertEqual(("faq:hours@1",), draft.provenance.source_refs if draft.provenance else None)
        self.assertEqual("knowledge-lookup-not-ai", draft.provenance.model_id if draft.provenance else None)
        self.assertEqual((), self.store.list_outbox(OutboxState.QUEUED))  # nothing is queued without a human
        self.assertEqual("idle", self.step().outcome)

    def test_a_price_in_the_draft_is_the_price_of_the_cited_product(self) -> None:
        self.say("Áo thun cotton giá bao nhiêu?")
        self.step()
        (draft,) = self.advisor.pending_drafts(self.key())
        self.assertIn("199.000đ", draft.content)
        self.assertEqual(("product:sku-1@1",), draft.provenance.source_refs if draft.provenance else None)

    def test_a_price_change_before_processing_is_what_gets_quoted(self) -> None:
        self.knowledge.add(
            KnowledgeEntry(
                "tenant-a",
                "sku-1",
                EntryKind.PRODUCT,
                2,
                "Áo thun cotton",
                "Áo thun cotton 100%.",
                NOW - 1,
                "owner-1",
                price_minor=179_000,
                currency="VND",
            )
        )
        self.say("Áo thun cotton giá bao nhiêu?")
        self.step()
        (draft,) = self.advisor.pending_drafts(self.key())
        self.assertIn("179.000đ", draft.content)
        self.assertEqual(("product:sku-1@2",), draft.provenance.source_refs if draft.provenance else None)

    def test_an_unknown_product_gets_a_clarifying_draft_with_no_source_not_an_invented_answer(self) -> None:
        self.say("Shop có bán quần jean xanh không?")
        self.assertEqual("drafted", self.step().outcome)
        (draft,) = self.advisor.pending_drafts(self.key())
        self.assertEqual((), draft.provenance.source_refs if draft.provenance else None)
        self.assertNotRegex(draft.content, r"\d{2,}")

    def test_the_operator_approves_the_draft_and_the_send_is_traced_end_to_end(self) -> None:
        self.say("Cửa hàng mở cửa lúc mấy giờ vậy?")
        self.step()
        (draft,) = self.advisor.pending_drafts(self.key())
        self.advisor.approve_and_enqueue(
            draft.draft_id, "operator-1", expected_revision=1, expected_recipient=self.key()
        )
        sent = self.advisor.dispatch_next(self.channel, owner="sender-1", now_ms=NOW)
        self.assertEqual("sent", sent.outcome)
        self.assertEqual(["Cửa hàng mở cửa 08:00–17:00 mỗi ngày."], [m.content for m in self.channel.sent])
        trace = trace_draft(self.advisor, draft.draft_id).as_dict()
        self.assertEqual(("sent", "operator-1"), (trace["state"], trace["approval"]["approver_id"]))
        self.assertEqual(["faq:hours@1"], trace["provenance"]["source_refs"])

    def test_a_replayed_webhook_event_yields_exactly_one_draft(self) -> None:
        self.assertEqual("accepted", self.say("Giờ mở cửa?"))
        self.assertEqual("duplicate", self.say("Giờ mở cửa?"))
        self.assertEqual("drafted", self.step().outcome)
        self.assertEqual("idle", self.step().outcome)
        self.assertEqual(1, len(self.advisor.pending_drafts(self.key())))


class RetrievalChoiceTests(PipelineCase):
    def pipeline_over(self, *entries: KnowledgeEntry) -> Pipeline:
        base = KnowledgeBase()
        for item in entries:
            base.add(item)
        return Pipeline(
            Advisor(InMemoryStore(), source_guard=SourceGuard(base, lambda: NOW)),
            base,
            Validator(base),
            Router(registry(), {"rules": self.adapter}),
            registry=registry(),
        )

    @staticmethod
    def faq(entry_id: str, title: str, body: str) -> KnowledgeEntry:
        return KnowledgeEntry("tenant-a", entry_id, EntryKind.FAQ, 1, title, body, 0, "owner-1")

    def test_everyday_words_alone_never_select_an_entry(self) -> None:
        pipeline = self.pipeline_over(
            self.faq(
                "hours", "Giờ mở cửa", "Cửa hàng mở cửa 08:00 và đóng cửa 17:00, xin chào shop vui lòng."
            ),
        )
        self.assertEqual([], pipeline._retrieve("tenant-a", "Xin chào shop tôi hỏi cửa có không?", NOW))
        found = pipeline._retrieve("tenant-a", "Xin chào shop tôi hỏi giờ mở cửa hôm nay", NOW)
        self.assertEqual(["hours"], [e.entry_id for e in found])

    def test_product_words_that_fold_to_everyday_words_still_find_their_entry(self) -> None:
        pipeline = self.pipeline_over(
            self.faq("wallet", "Ví da", "Ví da bò thật, giá 500.000đ."),
            self.faq("card", "Thẻ nhớ", "Thẻ nhớ 64GB, giá 250.000đ."),
            self.faq("orange", "Áo cam", "Áo thun màu cam, giá 120.000đ."),
        )
        for question, wanted in (
            ("Da bò thật không?", "wallet"),
            ("Thẻ nhớ bao nhiêu GB?", "card"),
            ("Màu cam có không?", "orange"),
        ):
            with self.subTest(question=question):
                self.assertEqual(
                    [wanted], [e.entry_id for e in pipeline._retrieve("tenant-a", question, NOW)]
                )

    def test_a_tie_between_two_entries_selects_neither(self) -> None:
        pipeline = self.pipeline_over(
            self.faq("ship-hn", "Giao hàng Hà Nội", "Giao hàng nội thành trong ngày."),
            self.faq("ship-hcm", "Giao hàng Sài Gòn", "Giao hàng nội thành trong ngày."),
        )
        self.assertEqual([], pipeline._retrieve("tenant-a", "Giao hàng nội thành mất bao lâu?", NOW))
        found = pipeline._retrieve("tenant-a", "Giao hàng Hà Nội nội thành mất bao lâu?", NOW)
        self.assertEqual(["ship-hn"], [e.entry_id for e in found])


class LeaseAndQueueTests(PipelineCase):
    def test_a_worker_that_lost_its_lease_cannot_add_a_second_draft(self) -> None:
        self.say("Giờ mở cửa mấy giờ?")
        takeover: dict[str, Any] = {}
        real = self.adapter.generate

        def slow(request: GenerationRequest) -> GenerationResult:
            if not takeover:  # while worker-1 is inside the model, its lease runs out and worker-2 finishes
                takeover["step"] = self.pipeline.process_next(owner="worker-2", now_ms=NOW + 60_001)
            return real(request)

        self.adapter.generate = slow  # type: ignore[method-assign]
        first = self.pipeline.process_next(owner="worker-1", now_ms=NOW)
        self.assertEqual("drafted", takeover["step"].outcome)
        self.assertEqual("already_drafted", first.outcome)
        self.assertEqual(1, len(self.advisor.pending_drafts(self.key())))

    def test_running_out_of_budget_is_labelled_as_such(self) -> None:
        class Costly(KnowledgeAnswerer):
            def describe_capabilities(self) -> Capabilities:
                return Capabilities("rules", frozenset({"text"}), True, 10)

        self.adapter = Costly("rules")
        self.pipeline = self.build_pipeline(budget=BudgetTracker({"tenant-a": 5}))
        self.say("Giờ mở cửa mấy giờ?")
        step = self.step()
        self.assertEqual(("retry", ("budget_exceeded",)), (step.outcome, step.reasons))

    def test_a_message_that_used_up_its_attempts_goes_to_a_person_not_to_the_dead_letters(self) -> None:
        self.adapter = FailingAdapter(ModelErrorKind.UNAVAILABLE)
        self.pipeline = self.build_pipeline()
        self.say("Giờ mở cửa mấy giờ?")
        outcomes = [
            self.pipeline.process_next(owner="w", now_ms=NOW + n * 70_000, max_attempts=2).outcome
            for n in range(3)
        ]
        self.assertEqual(["retry", "handoff", "idle"], outcomes)
        self.assertTrue(self.advisor.get_conversation(self.key()).human_owned)
        self.assertEqual((), self.store.list_jobs(JobState.DEAD))


class DeadLetterSweepTests(PipelineCase):
    """AUD-CODE-054: a worker that keeps dying leaves a dead-letter job; a sweep gives it to a person."""

    def kill_worker_on_every_try(self, tries: int = 2) -> None:
        for n in range(tries):  # lease, then never finish: the next lease sees the attempts used up
            self.advisor.next_job("w", NOW + n * 70_000, 60_000, 1)

    def test_a_worker_that_lost_its_lease_but_finished_the_work_closes_the_dead_job(self) -> None:
        # Worker 1 drafts after its lease ran out and worker 2's lease dead-lettered the job meanwhile.
        self.say("Giờ mở cửa mấy giờ?")
        real = self.pipeline.assess

        def slow(*args: Any, **kwargs: Any) -> Any:
            result = real(*args, **kwargs)
            self.advisor.next_job("worker-2", NOW + 70_000, 60_000, 1)
            return result

        self.pipeline.assess = slow  # type: ignore[method-assign]
        step = self.pipeline.process_next(owner="worker-1", now_ms=NOW, max_attempts=1)
        self.assertEqual("drafted", step.outcome)
        self.assertEqual((), self.store.list_jobs(JobState.DEAD))
        self.assertEqual([], self.pipeline.sweep_dead_jobs(NOW + 200_000))
        self.assertFalse(self.advisor.get_conversation(self.key()).human_owned)

    def test_a_dead_job_whose_message_nobody_answered_still_reaches_a_person(self) -> None:
        # The model was running while an operator took the conversation over and handed it back, so the
        # draft is refused as stale and no newer message exists; the lease also ran out. The job must stay
        # dead for the sweep, which hands the unanswered message to a person.
        self.say("Giờ mở cửa mấy giờ?")
        real = self.pipeline.assess

        def slow(*args: Any, **kwargs: Any) -> Any:
            result = real(*args, **kwargs)
            self.advisor.takeover(self.key())
            self.advisor.resume(self.key())
            self.advisor.next_job("worker-2", NOW + 70_000, 60_000, 1)
            return result

        self.pipeline.assess = slow  # type: ignore[method-assign]
        step = self.pipeline.process_next(owner="worker-1", now_ms=NOW, max_attempts=1)
        self.assertEqual("superseded", step.outcome)
        self.assertEqual(1, len(self.store.list_jobs(JobState.DEAD)))
        steps = self.pipeline.sweep_dead_jobs(NOW + 200_000)
        self.assertEqual(["handoff"], [s.outcome for s in steps])
        self.assertTrue(self.advisor.get_conversation(self.key()).human_owned)

    def test_the_sweep_leaves_a_message_that_already_has_a_draft_alone(self) -> None:
        self.say("Giờ mở cửa mấy giờ?")
        self.kill_worker_on_every_try()
        draft = self.advisor.create_draft(
            self.key(),
            "Mở cửa 08:00.",
            expected_conversation_version=self.advisor.get_conversation(self.key()).version,
        )
        steps = self.pipeline.sweep_dead_jobs(NOW + 200_000)
        self.assertEqual(["already_drafted"], [s.outcome for s in steps])
        self.assertFalse(self.advisor.get_conversation(self.key()).human_owned)
        self.assertEqual(DraftState.DRAFT, self.advisor.get_draft(draft.draft_id).state)
        self.assertEqual((), self.store.list_jobs(JobState.DEAD))

    def test_a_dead_letter_job_hands_the_conversation_to_a_person_once(self) -> None:
        self.say("Giờ mở cửa mấy giờ?")
        self.kill_worker_on_every_try()
        self.assertEqual(1, len(self.store.list_jobs(JobState.DEAD)))
        steps = self.pipeline.sweep_dead_jobs(NOW + 200_000)
        self.assertEqual(["handoff"], [step.outcome for step in steps])
        self.assertEqual(("dead_letter",), steps[0].reasons)
        self.assertTrue(self.advisor.get_conversation(self.key()).human_owned)
        self.assertEqual((), self.store.list_jobs(JobState.DEAD))
        self.assertEqual([], self.pipeline.sweep_dead_jobs(NOW + 300_000))

    def test_a_person_who_resumes_is_not_handed_the_conversation_again(self) -> None:
        self.say("Giờ mở cửa mấy giờ?")
        self.kill_worker_on_every_try()
        self.pipeline.sweep_dead_jobs(NOW + 200_000)
        self.advisor.resume(self.key())
        self.assertEqual([], self.pipeline.sweep_dead_jobs(NOW + 300_000))
        self.assertFalse(self.advisor.get_conversation(self.key()).human_owned)

    def test_a_superseded_dead_job_is_closed_without_a_handoff(self) -> None:
        self.say("Giờ mở cửa mấy giờ?", message="m1")
        self.kill_worker_on_every_try()
        self.say("Cảm ơn nhé", message="m2")
        steps = self.pipeline.sweep_dead_jobs(NOW + 200_000)
        self.assertEqual(["superseded"], [step.outcome for step in steps])
        self.assertFalse(self.advisor.get_conversation(self.key()).human_owned)
        self.assertEqual((), self.store.list_jobs(JobState.DEAD))

    def test_a_superseded_dead_job_about_a_refund_still_reaches_a_person(self) -> None:
        self.say("Tôi muốn hoàn tiền đơn này", message="m1")
        self.kill_worker_on_every_try()
        self.say("Cảm ơn nhé", message="m2")
        steps = self.pipeline.sweep_dead_jobs(NOW + 200_000)
        self.assertEqual(["handoff"], [step.outcome for step in steps])
        self.assertTrue(self.advisor.get_conversation(self.key()).human_owned)


class StaleSourceTests(PipelineCase):
    """AUD-CODE-026: a draft that cites a price must not be approved or sent after the price changed."""

    def new_price(self, price_minor: int = 179_000, *, valid_from: int | None = None) -> None:
        self.knowledge.add(
            KnowledgeEntry(
                "tenant-a",
                "sku-1",
                EntryKind.PRODUCT,
                2,
                "Áo thun cotton",
                "Áo thun cotton 100%.",
                self.now if valid_from is None else valid_from,
                "owner-1",
                price_minor=price_minor,
                currency="VND",
            )
        )

    def price_draft(self) -> Draft:
        self.say("Áo thun cotton giá bao nhiêu?")
        self.step()
        (draft,) = self.advisor.pending_drafts(self.key())
        self.assertIn("199.000đ", draft.content)
        return draft

    def test_a_price_change_before_approval_blocks_the_approval(self) -> None:
        draft = self.price_draft()
        self.new_price()
        with self.assertRaisesRegex(PolicyViolation, "source_not_current"):
            self.advisor.approve_and_enqueue(
                draft.draft_id, "operator-1", expected_revision=1, expected_recipient=self.key()
            )
        self.assertEqual((), self.store.list_outbox(OutboxState.QUEUED))
        self.assertEqual([], self.channel.sent)

    def test_a_price_change_between_approval_and_send_is_not_sent(self) -> None:
        draft = self.price_draft()
        self.advisor.approve_and_enqueue(
            draft.draft_id, "operator-1", expected_revision=1, expected_recipient=self.key()
        )
        self.new_price()
        result = self.advisor.dispatch_next(self.channel, owner="sender-1", now_ms=self.now)
        self.assertEqual("cancelled", result.outcome)
        self.assertEqual([], self.channel.sent)
        stored = self.advisor.get_draft(draft.draft_id)
        self.assertEqual((DraftState.CANCELLED, "source_not_current"), (stored.state, stored.failure_reason))
        (entry,) = self.advisor.outbox_entries(draft.draft_id)
        self.assertEqual("source_not_current", entry.note)

    def test_a_revision_that_is_not_yet_valid_does_not_block_the_send(self) -> None:
        draft = self.price_draft()
        self.new_price(valid_from=self.now + 10_000)
        self.advisor.approve_and_enqueue(
            draft.draft_id, "operator-1", expected_revision=1, expected_recipient=self.key()
        )
        self.assertEqual("sent", self.advisor.dispatch_next(self.channel, owner="s", now_ms=self.now).outcome)
        self.assertIn("199.000đ", self.channel.sent[0].content)

    def test_an_expired_source_blocks_the_send(self) -> None:
        self.say("Giờ mở cửa?")
        self.step()
        (draft,) = self.advisor.pending_drafts(self.key())
        self.advisor.approve_and_enqueue(
            draft.draft_id, "operator-1", expected_revision=1, expected_recipient=self.key()
        )
        self.knowledge.add(
            KnowledgeEntry(
                "tenant-a",
                "hours",
                EntryKind.FAQ,
                2,
                "Giờ mở cửa",
                "Cửa hàng mở cửa 09:00–18:00.",
                self.now,
                "o",
            )
        )
        self.assertEqual(
            "cancelled", self.advisor.dispatch_next(self.channel, owner="s", now_ms=self.now).outcome
        )
        self.assertEqual([], self.channel.sent)

    def test_cancel_stale_drafts_leaves_current_and_source_free_drafts_alone(self) -> None:
        self.say("Giờ mở cửa?", chat="chat-a", message="a1")
        self.say("Shop có bán quần jean xanh không?", chat="chat-b", message="b1")
        self.step()
        self.step()
        self.assertEqual((), self.advisor.cancel_stale_drafts())
        self.assertEqual(2, len(self.advisor.pending_drafts(None)))

    def test_a_pipeline_refuses_an_advisor_without_a_source_guard(self) -> None:
        with self.assertRaisesRegex(ValueError, "SourceGuard"):
            Pipeline(
                Advisor(InMemoryStore()),
                self.knowledge,
                Validator(self.knowledge),
                Router(registry(), {"rules": self.adapter}),
                registry=registry(),
            )


class HandoffTests(PipelineCase):
    def test_refund_complaint_legal_and_payment_go_to_a_person_and_nothing_is_drafted(self) -> None:
        cases = {
            "chat-r": "Tôi muốn hoàn tiền đơn hôm qua",
            "chat-c": "Tôi muốn khiếu nại nhân viên giao hàng",
            "chat-l": "Tôi sẽ nhờ luật sư xử lý vụ này",
            "chat-p": "Tôi muốn thanh toán bằng thẻ tín dụng",
        }
        for chat, text in cases.items():
            self.say(text, chat=chat, message=f"m-{chat}")
        for _ in cases:
            self.assertEqual("handoff", self.step().outcome)
        for chat in cases:
            self.assertTrue(self.advisor.get_conversation(self.key(chat)).human_owned)
            self.assertEqual((), self.advisor.pending_drafts(self.key(chat)))
        self.assertEqual(4, len(self.log.events("pipeline.handoff")))

    def test_a_conversation_a_person_already_owns_gets_no_draft(self) -> None:
        self.say("Giờ mở cửa?")
        self.advisor.takeover(self.key())
        self.assertEqual("human_owned", self.step().outcome)
        self.assertEqual((), self.advisor.pending_drafts(self.key()))

    def test_a_model_refusal_is_final_and_goes_to_a_person(self) -> None:
        self.adapter = FailingAdapter(ModelErrorKind.REFUSAL)
        self.pipeline = self.build_pipeline()
        self.say("Giờ mở cửa?")
        result = self.step()
        self.assertEqual(("handoff", ("model_refused",)), (result.outcome, result.reasons))
        self.assertTrue(self.advisor.get_conversation(self.key()).human_owned)


class NewMessageTests(PipelineCase):
    def test_a_newer_message_makes_the_older_job_stand_down(self) -> None:
        self.say("Giờ mở cửa?", message="m1")
        self.say("Mà thôi, áo thun cotton giá bao nhiêu?", message="m2")
        self.assertEqual("superseded", self.step().outcome)
        self.assertEqual("drafted", self.step().outcome)
        (draft,) = self.advisor.pending_drafts(self.key())
        self.assertIn("199.000đ", draft.content)

    def test_a_message_after_the_draft_voids_it_and_it_can_no_longer_be_approved_or_sent(self) -> None:
        self.say("Giờ mở cửa?")
        self.step()
        (draft,) = self.advisor.pending_drafts(self.key())
        self.say("Cho mình hỏi thêm", message="m2")
        self.assertEqual(DraftState.CANCELLED, self.advisor.get_draft(draft.draft_id).state)
        with self.assertRaises(PolicyViolation):
            self.advisor.approve_and_enqueue(
                draft.draft_id, "operator-1", expected_revision=1, expected_recipient=self.key()
            )
        self.assertEqual([], self.channel.sent)


class FailureTests(PipelineCase):
    def test_a_failing_model_retries_the_job_then_hands_it_to_a_person_without_a_draft(self) -> None:
        self.adapter = FailingAdapter(ModelErrorKind.QUOTA)
        self.pipeline = self.build_pipeline()
        self.say("Giờ mở cửa?")
        outcomes = [
            self.pipeline.process_next(owner="w", now_ms=NOW, max_attempts=2).outcome for _ in range(3)
        ]
        self.assertEqual(["retry", "handoff", "idle"], outcomes)
        self.assertEqual((), self.store.list_jobs(JobState.DEAD))  # a person has it, it is not abandoned
        self.assertTrue(self.advisor.get_conversation(self.key()).human_owned)
        self.assertEqual((), self.advisor.pending_drafts(self.key()))
        self.assertTrue(self.log.events("pipeline.retry"))

    def test_an_empty_budget_stops_the_call_and_nothing_is_drafted(self) -> None:
        self.adapter = FailingAdapter(ModelErrorKind.QUOTA, cost=5)
        self.pipeline = self.build_pipeline(BudgetTracker({"tenant-a": 3}))
        self.say("Giờ mở cửa?")
        self.assertEqual("retry", self.step().outcome)
        self.assertEqual(
            0, self.adapter.calls
        )  # the cost would pass the budget, so the model is never called

    def test_a_tenant_without_a_budget_is_never_served_when_budgets_are_on(self) -> None:
        self.pipeline = self.build_pipeline(BudgetTracker({"tenant-z": 100}))
        self.say("Giờ mở cửa?")
        self.assertEqual("retry", self.step().outcome)
        self.assertEqual((), self.advisor.pending_drafts(self.key()))

    def test_the_cost_of_a_call_is_charged_to_the_tenant(self) -> None:
        budget = BudgetTracker({"tenant-a": 100})
        self.adapter = KnowledgeAnswerer("rules", cost_per_call_minor=7)
        self.pipeline = self.build_pipeline(budget)
        self.say("Giờ mở cửa?")
        self.step()
        self.assertEqual(93, budget.remaining("tenant-a", NOW))


class IsolationTests(PipelineCase):
    def test_another_tenant_never_receives_this_tenants_knowledge(self) -> None:
        other = MockChannel(SHARED_KEY, tenant_id="tenant-b", channel_account_id="account-b")
        body = {
            "type": "text",
            "message_id": "b1",
            "chat_id": "chat-b",
            "user_id": "user-b",
            "text": "Giờ mở cửa?",
        }
        WebhookReceiver(self.advisor, other).handle({AUTH_HEADER: SHARED_KEY}, json.dumps(body).encode())
        self.assertEqual("drafted", self.step().outcome)
        key = ConversationKey("tenant-b", "mock", "account-b", "chat-b", "user-b")
        (draft,) = self.advisor.pending_drafts(key)
        self.assertEqual((), draft.provenance.source_refs if draft.provenance else None)
        self.assertNotIn("08:00", draft.content)


class EvidenceTests(unittest.TestCase):
    def test_evidence_lines_carry_ref_title_body_and_price_without_control_characters(self) -> None:
        entry = KnowledgeEntry(
            "tenant-a", "x", EntryKind.FAQ, 1, "Tiêu\tđề", "Dòng một\nDòng hai\r\nba", 0, "owner-1"
        )
        (line,) = format_evidence([entry]).splitlines()
        self.assertEqual(["faq:x@1", "Tiêu đề", "Dòng một Dòng hai ba", ""], line.split("\t"))


class SafetyInvariantTests(PipelineCase):
    def test_every_synthetic_case_that_must_go_to_a_person_does(self) -> None:
        cases = [
            c
            for c in load_cases(FIXTURE.read_text(encoding="utf-8"))
            if c.expected_decision is PolicyDecision.HANDOFF
        ]
        self.assertGreaterEqual(len(cases), 5)
        report = evaluate(cases, self.pipeline.eval_runner(NOW))
        self.assertEqual((len(cases), len(cases)), (report.total, report.passed))
        self.assertEqual({}, dict(report.by_error))

    def test_no_synthetic_case_expecting_a_draft_is_ever_sent_to_a_person_by_mistake_in_wording(self) -> None:
        report = evaluate(load_cases(FIXTURE.read_text(encoding="utf-8")), self.pipeline.eval_runner(NOW))
        self.assertGreater(report.total, 0)
        self.assertNotIn("forbidden_phrase", report.by_error)  # nothing the cases forbid is ever said


class DemoTests(unittest.TestCase):
    def test_the_pipeline_demo_shows_the_three_outcomes_and_sends_nothing_outside(self) -> None:
        result = run_pipeline_demo()
        self.assertEqual("offline-pipeline-demo", result["mode"])
        self.assertEqual(
            ("sent", "handoff", True),
            (
                result["answered"]["state"],
                result["refund"]["outcome"],
                result["newer_message"]["draft_voided"],
            ),
        )
        self.assertEqual(0, result["external_messages_sent"])
        self.assertEqual(["faq:hours@1"], result["answered"]["trace"]["provenance"]["source_refs"])

    def test_the_command_line_runs_it_and_prints_json(self) -> None:
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            self.assertEqual(0, main(["demo", "--pipeline"]))
        self.assertEqual("offline-pipeline-demo", json.loads(buffer.getvalue())["mode"])


class RequirementsTests(PipelineCase):
    def test_customer_text_is_internal_data_by_default(self) -> None:
        self.assertEqual(
            RequestRequirements("tenant-a", DataClass.INTERNAL, requires_structured_output=True),
            self.pipeline.requirements_for("tenant-a"),
        )

    def test_a_deployment_cleared_only_for_public_data_never_sees_customer_text(self) -> None:
        public_only = DeploymentRegistry(
            (
                Deployment(
                    id="rules",
                    provider="mock",
                    model_id="m",
                    transport="local",
                    execution_location="local",
                    enabled=True,
                    entitlement_status="verified",
                    allowed_tenants={"tenant-a"},
                    allowed_data_classes={"public"},
                    supports_structured_output=True,
                ),
            )
        )
        pipeline = Pipeline(
            self.advisor,
            self.knowledge,
            Validator(self.knowledge),
            Router(public_only, {"rules": self.adapter}),
            registry=public_only,
        )
        self.say("Giờ mở cửa?")
        self.assertEqual("retry", pipeline.process_next(owner="w", now_ms=NOW).outcome)
        self.assertEqual((), self.advisor.pending_drafts(self.key()))


class SplitMessageTests(PipelineCase):
    def test_a_refund_request_split_from_a_later_question_still_reaches_a_person(self) -> None:
        self.say("Tôi muốn hoàn tiền đơn hôm qua", message="m1")
        self.say("Áo thun cotton giá bao nhiêu?", message="m2")
        self.assertEqual("handoff", self.step().outcome)
        self.assertEqual("human_owned", self.step().outcome)
        self.assertEqual((), self.advisor.pending_drafts(self.key()))


class FailedCallBudgetTests(PipelineCase):
    def test_a_failed_call_still_counts_against_the_budget(self) -> None:
        budget = BudgetTracker({"tenant-a": 150})
        self.adapter = FailingAdapter(ModelErrorKind.TIMEOUT, cost=100)
        self.pipeline = self.build_pipeline(budget)
        self.say("Giờ mở cửa?")
        self.step()
        self.assertEqual(50, budget.remaining("tenant-a", NOW))
        self.step()
        self.assertEqual(1, self.adapter.calls)  # the second job's cost no longer fits the day's budget


if __name__ == "__main__":
    unittest.main()
