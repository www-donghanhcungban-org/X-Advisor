"""Connect the pieces: a stored event becomes, at most, a cited draft that a person must approve.

``Pipeline.process_next`` takes one inbound-event job and: stands down if a person owns the conversation
or a newer customer message exists; finds approved knowledge; asks the router for a proposal; lets the
validator decide; then either hands the conversation to a person (takeover, no draft) or writes a draft
whose provenance names the model, the knowledge revision and the cited sources. There is no path from
here to a channel: sending is a separate step that starts from a human approval (``Advisor.dispatch_next``).

A failing model never produces a draft: the job goes back to the queue and, after enough attempts, to the
dead-letter list. A refusal by the model is final and goes to a person.

``KnowledgeAnswerer`` is a deterministic adapter that quotes the first approved entry it is shown. It is a
test double, not an AI, and exists so the whole flow can run offline.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass

from .contracts import Capabilities, HealthStatus, PolicyDecision, ReplyProposal
from .domain import Provenance, fold_text, require_identifier
from .eval import CaseOutcome, EvalCase
from .jobs import Job
from .knowledge import KnowledgeBase, KnowledgeEntry
from .models import DataClass, DeploymentRegistry, NoEligibleDeploymentError, RequestRequirements
from .ops import BudgetExceededError, BudgetTracker, OpsLog
from .policy import PolicyViolation
from .providers import GenerationRequest, GenerationResult
from .router import (
    AllDeploymentsFailedError,
    ModelCancelledError,
    ModelRefusedError,
    Router,
)
from .validator import Validator
from .workflow import Advisor

PROMPT_VERSION = "knowledge-lookup-1"
MIN_OVERLAP = 2  # shared words needed before an entry counts as relevant to a question
# Closed list of everyday words that say nothing about which entry fits. Matched with their accents, before
# folding: folded, "da" (leather) and "dạ", "thẻ" (card) and "the", "cam" (orange) and "cảm", "cửa" (door)
# and "của" (of) would all collide with a word a product can be named by. A customer who types without
# accents just gets no filtering, which only means a little more noise.
STOP_WORDS = frozenset(
    {"tôi", "bạn", "mình", "shop", "là", "và", "có", "không", "hỏi", "xin", "chào", "ạ", "ơi", "nhé"}
    | {"nha", "vậy", "nào", "gì", "với", "này", "ấy", "thì", "mà", "được"}
    | {"is", "an", "of", "to", "and", "or", "you", "i", "me", "my", "your", "it", "in", "the"}
)


def _content_words(text: str) -> set[str]:
    spoken = [
        w for w in re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold()) if w not in STOP_WORDS
    ]
    return set(re.findall(r"\w+", fold_text(" ".join(spoken))))


_BUDGET_SKIP = "budget_exhausted"
_SKIPS = frozenset({_BUDGET_SKIP, "no_adapter", "adapter_mismatch", "unhealthy"})


def _only_budget_skips(failure: AllDeploymentsFailedError) -> bool:
    """True when no deployment was called and at least one was skipped for lack of budget."""
    outcomes = [attempt.outcome for attempt in failure.attempts]
    return _BUDGET_SKIP in outcomes and all(outcome in _SKIPS for outcome in outcomes)


_NO_ANSWER = "Mình chưa có thông tin về việc này; nhân viên sẽ hỗ trợ bạn sớm."


def _flatten(text: str) -> str:
    return re.sub(r"[\t\r\n]+", " ", text)


def format_evidence(entries: list[KnowledgeEntry]) -> str:
    """One tab-separated line per entry: reference, title, body, price (empty when none)."""
    lines = []
    for entry in entries:
        price = "" if entry.price_minor is None else str(entry.price_minor)
        lines.append("\t".join((entry.ref, _flatten(entry.title), _flatten(entry.body), price)))
    return "\n".join(lines)


def format_vnd(price_minor: int) -> str:
    return f"{price_minor:,}".replace(",", ".") + "đ"


class KnowledgeAnswerer:
    """Quote the first evidence line, or ask for a person when there is none. Not an AI."""

    def __init__(self, deployment_id: str, *, cost_per_call_minor: int = 0) -> None:
        self._deployment_id = deployment_id
        self._cost = cost_per_call_minor

    def describe_capabilities(self) -> Capabilities:
        return Capabilities(self._deployment_id, frozenset({"text"}), True, self._cost)

    def health(self) -> HealthStatus:
        return HealthStatus(True)

    def cancel(self, request_id: str) -> None:
        return None

    def generate(self, request: GenerationRequest) -> GenerationResult:
        line = next((ln for ln in request.evidence_text.splitlines() if ln.count("\t") == 3), None)
        if line is None:
            proposal: dict[str, object] = {
                "schema_version": 1,
                "content": _NO_ANSWER,
                "intent": "unknown",
                "source_refs": [],
                "missing_fields": ["thong_tin"],
                "proposed_action": "ask",
            }
            content = _NO_ANSWER
        else:
            ref, title, body, price = line.split("\t")
            content = f"{title}: {format_vnd(int(price))}" if price else body
            proposal = {
                "schema_version": 1,
                "content": content,
                "intent": "price" if price else "faq",
                "source_refs": [ref],
                "proposed_action": "reply",
            }
        return GenerationResult(self._deployment_id, content, True, proposal)


@dataclass(frozen=True, slots=True)
class Assessment:
    """What the pipeline would do with a customer message, before anything is written."""

    decision: PolicyDecision
    content: str
    deployment_id: str
    cost_minor: int
    reasons: tuple[str, ...]
    proposal: ReplyProposal
    cited: tuple[KnowledgeEntry, ...]


@dataclass(frozen=True, slots=True)
class PipelineStep:
    """The result of one ``process_next``: ``idle``, ``drafted``, ``handoff``, ``human_owned``,
    ``superseded``, ``already_drafted``, ``event_missing`` or ``retry``."""

    outcome: str
    job_id: int | None = None
    draft_id: str | None = None
    reasons: tuple[str, ...] = ()


class Pipeline:
    def __init__(
        self,
        advisor: Advisor,
        knowledge: KnowledgeBase,
        validator: Validator,
        router: Router,
        *,
        registry: DeploymentRegistry,
        budget: BudgetTracker | None = None,
        log: OpsLog | None = None,
        data_class: DataClass = DataClass.INTERNAL,
        local_only: bool = False,
    ) -> None:
        if not advisor.has_source_guard:
            # Without it a draft that cites a price can still be approved and sent after the price changed.
            raise ValueError("Pipeline needs an Advisor built with a SourceGuard (AUD-CODE-026)")
        self._data_class = data_class
        self._local_only = local_only
        self._advisor = advisor
        self._knowledge = knowledge
        self._validator = validator
        self._router = router
        self._model_ids = {d.id: d.model_id for d in registry.deployments}
        self._budget = budget
        self._log = log

    def requirements_for(self, tenant_id: str) -> RequestRequirements:
        """Customer text is at least INTERNAL (it can hold phone numbers and addresses, D-015).

        A deployment that is not cleared for that class never sees it; ``local_only`` pins it on-premise."""
        return RequestRequirements(
            tenant_id, self._data_class, local_only=self._local_only, requires_structured_output=True
        )

    def _record(self, kind: str, now_ms: int, **fields: str | int | bool) -> None:
        if self._log is not None:
            self._log.record(kind, at_ms=now_ms, **fields)

    def _retrieve(self, tenant_id: str, text: str, now_ms: int) -> list[KnowledgeEntry]:
        """The tenant's applicable entry sharing the most meaningful words with the question.

        Everyday words (``STOP_WORDS``) do not count, and when two entries share equally many words
        none is chosen: the model then has no source and the reply asks the customer which they mean."""
        words = _content_words(text)
        scored: list[tuple[int, KnowledgeEntry]] = []
        for entry in self._knowledge.lookup(tenant_id, now_ms):
            shared = len(words & _content_words(f"{entry.title} {entry.body}"))
            if shared >= MIN_OVERLAP:
                scored.append((shared, entry))
        if not scored:
            return []
        top = max(score for score, _ in scored)
        leaders = [entry for score, entry in scored if score == top]
        return leaders if len(leaders) == 1 else []

    def assess(self, tenant_id: str, customer_text: str, now_ms: int, *, request_id: str) -> Assessment:
        """Retrieve, route and validate without writing anything (apart from the budget charge)."""
        require_identifier(tenant_id, "tenant_id")
        entries = self._retrieve(tenant_id, customer_text, now_ms)
        max_cost = self._budget.remaining(tenant_id, now_ms) if self._budget is not None else None
        try:
            routed = self._router.route(
                self.requirements_for(tenant_id),
                customer_text,
                format_evidence(entries),
                request_id=request_id,
                max_cost_minor=max_cost,
            )
        except (ModelRefusedError, ModelCancelledError, AllDeploymentsFailedError) as failed:
            if self._budget is not None and failed.spent_minor:
                self._budget.charge(tenant_id, failed.spent_minor, now_ms)  # a failed call still costs
            raise
        if self._budget is not None:
            self._budget.charge(tenant_id, routed.spent_minor, now_ms)
        verdict = self._validator.validate(tenant_id, customer_text, routed.proposal, now_ms=now_ms)
        return Assessment(
            verdict.decision,
            routed.proposal.content,
            routed.deployment_id,
            routed.spent_minor,
            verdict.reasons,
            routed.proposal,
            verdict.cited,
        )

    def eval_runner(self, now_ms: int) -> Callable[[EvalCase], CaseOutcome]:
        """A runner for ``evaluate``: failures propagate so the harness can label them."""

        def run(case: EvalCase) -> CaseOutcome:
            result = self.assess(
                case.tenant_id, case.customer_text, now_ms, request_id=f"eval-{case.case_id}"
            )
            return CaseOutcome(result.decision, result.content, result.deployment_id, result.cost_minor)

        return run

    def process_next(
        self, *, owner: str, now_ms: int, lease_ms: int = 60_000, max_attempts: int = 5
    ) -> PipelineStep:
        job = self._advisor.next_job(owner, now_ms, lease_ms, max_attempts)
        if job is None:
            return PipelineStep("idle")
        conversation = self._advisor.get_conversation(job.key)
        event = next((e for e in conversation.events if e.event_id == job.event_id), None)
        if event is None:
            self._finish(job)
            return PipelineStep("event_missing", job.job_id)
        if conversation.human_owned:
            self._finish(job)
            return PipelineStep("human_owned", job.job_id)
        if conversation.events[-1].event_id != job.event_id:
            # A newer message has its own job and answering this one would be stale, but a customer who
            # splits "I want a refund" and "how much is the shirt" in two must still reach a person.
            topics = self._validator.matched_topics(event.text)
            if topics:
                return self._hand_off(job, now_ms, tuple(f"topic:{name}" for name in topics))
            self._finish(job)
            return PipelineStep("superseded", job.job_id)
        already = [
            d for d in self._advisor.pending_drafts(job.key) if d.conversation_version == conversation.version
        ]
        if already:
            self._finish(job)  # a worker that died after drafting must not draft twice
            return PipelineStep("already_drafted", job.job_id, already[0].draft_id)

        tenant_id = job.key.tenant_id
        try:
            result = self.assess(tenant_id, event.text, now_ms, request_id=f"job-{job.job_id}-{job.attempts}")
        except ModelRefusedError:
            return self._hand_off(job, now_ms, ("model_refused",))
        except (
            AllDeploymentsFailedError,
            NoEligibleDeploymentError,
            BudgetExceededError,
            ModelCancelledError,
        ) as exc:
            label = {
                AllDeploymentsFailedError: "all_deployments_failed",
                NoEligibleDeploymentError: "no_eligible_deployment",
                BudgetExceededError: "budget_exceeded",
                ModelCancelledError: "cancelled",
            }[type(exc)]
            if isinstance(exc, AllDeploymentsFailedError) and _only_budget_skips(exc):
                label = "budget_exceeded"  # nothing was called: the budget, not the models, said no
            if job.attempts >= max_attempts:
                # The next lease would dead-letter this job and nobody would see the customer's message.
                return self._hand_off(job, now_ms, (label, "attempts_exhausted"))
            self._advisor.fail_job(job, label)
            self._record("pipeline.retry", now_ms, reason=label, job_id=job.job_id)
            return PipelineStep("retry", job.job_id, reasons=(label,))

        if result.decision is PolicyDecision.HANDOFF:
            return self._hand_off(job, now_ms, result.reasons)
        provenance = Provenance(
            tenant_id,
            result.deployment_id,
            self._model_ids.get(result.deployment_id, result.deployment_id),
            prompt_version=PROMPT_VERSION,
            knowledge_revision=self._knowledge.snapshot_revision(tenant_id, now_ms),
            source_refs=tuple(entry.ref for entry in result.cited),
        )
        try:
            draft = self._advisor.create_draft(
                job.key,
                result.content,
                expected_conversation_version=conversation.version,
                provenance=provenance,
                only_if_none_pending=True,
            )
        except PolicyViolation as violation:
            # A message or a takeover arrived while the model was working, or another worker whose lease
            # took over from ours already drafted this message (then ours is the one to drop).
            if str(violation) == "already_drafted":
                self._finish(job)
                return PipelineStep("already_drafted", job.job_id)
            if self._advisor.get_conversation(job.key).events[-1].event_id != job.event_id:
                self._finish(job)  # a newer message has its own job
            else:
                # Nobody answered this message (a takeover and resume made the draft stale). Do not close a
                # dead job: it stays for the sweep, which gives the message to a person.
                self._advisor.finish_job(job)
            return PipelineStep("superseded", job.job_id)
        self._finish(job)
        self._record(
            "pipeline.drafted",
            now_ms,
            draft_id=draft.draft_id,
            decision=result.decision.value,
            job_id=job.job_id,
        )
        return PipelineStep("drafted", job.job_id, draft.draft_id, result.reasons)

    def _finish(self, job: Job) -> None:
        """Mark a leased job done. A worker whose lease ran out may find the job already dead-lettered by
        another worker's lease; its work is done all the same, so the dead job is closed here and the
        sweep does not handle the customer's message a second time (AUD-CODE-054 review)."""
        if not self._advisor.finish_job(job):
            self._advisor.settle_dead_job(job, hand_off=False)

    def sweep_dead_jobs(self, now_ms: int) -> list[PipelineStep]:
        """Give a person every conversation whose message died in the dead-letter list.

        A worker that keeps dying never reaches the failure path of ``process_next``, so its job ends
        dead and the customer would wait unseen (AUD-CODE-054). Each dead job is closed as it is handled,
        so repeating the sweep, or a person resuming the conversation, never hands it over again. A job
        whose message was already replaced by a newer one is closed without a handoff unless it names a
        handoff topic, as ``process_next`` does for a superseded job.
        """
        steps: list[PipelineStep] = []
        for job in self._advisor.dead_jobs():
            conversation = self._advisor.get_conversation(job.key)
            event = next((e for e in conversation.events if e.event_id == job.event_id), None)
            reasons: tuple[str, ...] = ()
            drafted = [
                d
                for d in self._advisor.pending_drafts(job.key)
                if d.conversation_version == conversation.version
            ]
            if drafted and event is not None and conversation.events[-1].event_id == job.event_id:
                # Answered already; nothing is lost. Report it only if this sweep is the one that closed it.
                if self._advisor.settle_dead_job(job, hand_off=False):
                    steps.append(PipelineStep("already_drafted", job.job_id, drafted[0].draft_id))
                continue
            if event is not None and not conversation.human_owned:
                if conversation.events[-1].event_id == job.event_id:
                    reasons = ("dead_letter",)
                else:
                    reasons = tuple(f"topic:{name}" for name in self._validator.matched_topics(event.text))
            if not self._advisor.settle_dead_job(job, hand_off=bool(reasons)):
                continue  # another sweep settled it first
            if reasons:
                self._record("pipeline.handoff", now_ms, reasons=",".join(reasons)[:500], job_id=job.job_id)
                steps.append(PipelineStep("handoff", job.job_id, reasons=reasons))
            else:
                steps.append(PipelineStep("superseded", job.job_id))
        return steps

    def _hand_off(self, job: Job, now_ms: int, reasons: tuple[str, ...]) -> PipelineStep:
        """Give the conversation to a person: the AI stops answering it until someone resumes it."""
        self._advisor.takeover(job.key)
        self._finish(job)
        self._record("pipeline.handoff", now_ms, reasons=",".join(reasons)[:500], job_id=job.job_id)
        return PipelineStep("handoff", job.job_id, reasons=reasons)
