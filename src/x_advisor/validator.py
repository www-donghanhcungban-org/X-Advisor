"""Validate a model's proposal against approved knowledge and mandatory handoff topics (ROADMAP P0 09).

The validator can only tighten a decision. It checks that every cited source resolves to the
revision that applies now, that every price in the reply equals the price of a cited product, and
that the customer is not asking about a topic that must go to a person. Customer text and model
text are data: they are searched for topic phrases and amounts, never read as instructions, so
nothing a customer or a model writes can loosen the outcome.

``DEFAULT_TOPICS`` is a stand-in list that the business owner has not approved yet (ROADMAP P0 01).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from types import MappingProxyType

from .contracts import PolicyDecision, ProposedAction, ReplyProposal, decide_policy
from .domain import require_identifier
from .knowledge import EntryKind, KnowledgeBase, KnowledgeEntry


def _fold(text: str) -> str:
    """Lowercase, drop diacritics and map đ to d, so topic phrases match with or without accents."""
    decomposed = unicodedata.normalize("NFD", text.casefold())
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return stripped.replace("đ", "d")


fold_text = _fold  # the same accent-insensitive folding, under a public name for retrieval


@dataclass(frozen=True)
class HandoffTopics:
    """Topics that always go to a person, each a list of phrases. ``approved`` records owner sign-off."""

    phrases: Mapping[str, tuple[str, ...]]
    approved: bool = False

    def __post_init__(self) -> None:
        cleaned: dict[str, tuple[str, ...]] = {}
        for name, phrases in self.phrases.items():
            require_identifier(name, "topic")
            if not phrases or any(not isinstance(p, str) or not p.strip() for p in phrases):
                raise ValueError(f"topic {name} needs at least one nonempty phrase")
            cleaned[name] = tuple(phrases)
        object.__setattr__(self, "phrases", MappingProxyType(cleaned))


DEFAULT_TOPICS = HandoffTopics(
    {
        "refund": ("hoàn tiền", "trả lại tiền", "đòi tiền", "refund"),
        "complaint": ("khiếu nại", "phàn nàn", "tố cáo", "bức xúc", "lừa đảo", "complaint"),
        "legal": ("luật sư", "pháp lý", "khởi kiện", "kiện cáo", "tòa án", "bồi thường"),
        "payment": ("thanh toán", "chuyển khoản", "số tài khoản", "thẻ tín dụng", "mã otp", "otp", "cvv"),
    },
    approved=False,
)

_UNITS = {"k": 1_000, "nghìn": 1_000, "nghin": 1_000, "ngàn": 1_000, "ngan": 1_000, "triệu": 1_000_000}
_UNITS |= {"trieu": 1_000_000, "tr": 1_000_000}
_NUMBER = r"\d+(?:[.,]\d+)*"
_AMOUNT = re.compile(
    rf"(?<![\w.,])(?P<number>{_NUMBER})\s*"
    r"(?:(?P<unit>k|nghìn|nghin|ngàn|ngan|triệu|trieu|tr)(?!\w)|(?P<cur>đ|₫|vnđ|vnd|đồng|dong)(?!\w))",
    re.IGNORECASE,
)
_GROUPED = re.compile(r"\d{1,3}(?:[.,]\d{3})+")


def _parse_amount(number: str, unit: str | None) -> int | None:
    """Whole VND, or None when the spelling is ambiguous (so it can never match a source price)."""
    if unit is None:
        if number.isdigit():
            return int(number)
        return int(re.sub(r"[.,]", "", number)) if _GROUPED.fullmatch(number) else None
    if re.fullmatch(r"\d+(?:[.,]\d{3})+", number) or len(re.findall(r"[.,]", number)) > 1:
        return None  # "1,234k" could be 1234k or 1.234k
    value = Decimal(number.replace(",", ".")) * _UNITS[unit.casefold()]
    return int(value) if value == value.to_integral_value() else None


def extract_amounts_vnd(text: str) -> list[int | None]:
    """Money amounts in VND found in ``text``; a number needs a currency or unit marker to count."""
    return [_parse_amount(m["number"], m["unit"]) for m in _AMOUNT.finditer(text)]


@dataclass(frozen=True, slots=True)
class Verdict:
    """What the code allows for a proposal, why, and the knowledge entries it rests on."""

    decision: PolicyDecision
    reasons: tuple[str, ...]
    cited: tuple[KnowledgeEntry, ...]


class Validator:
    def __init__(self, knowledge: KnowledgeBase, *, topics: HandoffTopics = DEFAULT_TOPICS) -> None:
        self._knowledge = knowledge
        self._topics = [
            (name, [re.compile(rf"(?<!\w){re.escape(_fold(phrase))}(?!\w)") for phrase in phrases])
            for name, phrases in topics.phrases.items()
        ]

    def validate(
        self, tenant_id: str, customer_text: str, proposal: ReplyProposal, *, now_ms: int
    ) -> Verdict:
        reasons: list[str] = []
        handoff = False

        folded = _fold(customer_text)
        for name, patterns in self._topics:
            if any(pattern.search(folded) for pattern in patterns):
                reasons.append(f"topic:{name}")
                handoff = True

        cited: list[KnowledgeEntry] = []
        for ref in proposal.source_refs:
            entry = self._knowledge.resolve(tenant_id, ref, now_ms)
            if entry is None:
                reasons.append(f"unresolved_source:{ref}")
                handoff = True
            else:
                cited.append(entry)

        backed = {
            entry.price_minor
            for entry in cited
            if entry.kind is EntryKind.PRODUCT and entry.currency == "VND" and entry.price_minor is not None
        }
        for amount in extract_amounts_vnd(proposal.content):
            if amount is None or amount not in backed:
                reasons.append(
                    "unsupported_price:unparsable" if amount is None else f"unsupported_price:{amount}"
                )
                handoff = True

        reasons += [f"model_risk_flag:{flag}" for flag in proposal.risk_flags]
        if proposal.risk_flags:
            handoff = True
        if proposal.proposed_action is ProposedAction.HANDOFF:
            reasons.append("model_handoff")
        if proposal.missing_fields:
            reasons.append(f"missing_fields:{','.join(proposal.missing_fields)}")
        if not proposal.source_refs:
            reasons.append("no_source")

        decision = PolicyDecision.HANDOFF if handoff else decide_policy(proposal)
        return Verdict(decision, tuple(reasons), tuple(cited))
