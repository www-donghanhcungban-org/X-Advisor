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
from .domain import require_identifier, squash_text
from .knowledge import EntryKind, KnowledgeBase, KnowledgeEntry


def _phrase_pattern(phrase: str) -> str:
    """A pattern for a topic phrase that survives spacing and punctuation changes and plural endings.

    Words may be run together (``hoàntiền``) and digits may touch the phrase (``otp123``): only a
    letter next to the phrase makes it part of another word (AUD-CODE-032)."""
    words = [re.escape(word) for word in squash_text(phrase).split()]
    joined = r"\s*".join(words)
    return rf"(?<![^\W\d_]){joined}(?:s|es)?(?![^\W\d_])"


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
    r"(?:(?P<unit>k|nghìn|nghin|ngàn|ngan|triệu|trieu|tr)(?:vnđ|vnd|đ|₫|đồng|dong)?(?!\w)"
    r"|(?P<cur>đ|₫|vnđ|vnd|đồng|dong)(?!\w))",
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


_SPLIT_UNIT = re.compile(
    r"(?<![\w.,])\d+\s*(?:k|nghìn|nghin|ngàn|ngan|triệu|trieu|tr)\s*\d+(?![\w.,]\d)", re.IGNORECASE
)
_HALF = re.compile(r"(?<!\w)rưỡi(?!\w)|(?<!\w)ruoi(?!\w)", re.IGNORECASE)
_BARE = re.compile(
    r"(?<![\w.,])\d{1,3}(?:[.,]\d{3})+(?![\w.,]\d)"
    r"|(?<![\w.,])\d{1,3}(?:[  ]\d{3})+(?![\w.,]\d)(?!\w)"
    r"|(?<![\w.,])\d{5,}(?!\w)"
)


def extract_price_like_vnd(text: str) -> list[int | None]:
    """Every amount a reader could take for a price, including ones with no currency marker.

    Marked amounts come first (``extract_amounts_vnd``). Beyond them: a bare number of 1,000 or more with
    thousands separators, or a plain run of five or more digits, counts at face value, and a spelling
    that cannot be read exactly (``1tr5``, ``199k5``, ``rưỡi``) counts as ``None``. A reply that
    mentions one of these without a cited product price behind it must go to a person."""
    found = extract_amounts_vnd(text)
    rest = _AMOUNT.sub(" ", text)
    found += [None for _ in _SPLIT_UNIT.finditer(rest)]
    rest = _SPLIT_UNIT.sub(" ", rest)
    found += [None for _ in _HALF.finditer(rest)]
    found += [int(re.sub(r"[.,\s]", "", m.group())) for m in _BARE.finditer(rest)]
    return found


# Closed lists (D-611): topics a reply must never touch without a person, and the quantity words whose
# presence in a reply needs the same words in a cited source. Words are matched with their accents: folded,
# "sáu", "ba", "tầm" and "bảy" collide with "sau" (after), "ba" (father), "tam" and "bay" (fly). "một", "năm"
# and "ba" are left out on purpose: they are everyday words more often than quantities, and a real amount
# carries a unit that is caught above.
REPLY_HANDOFF_TOPICS = ("refund", "legal", "payment")
_NUMBER_WORDS = frozenset(
    {"hai", "bốn", "sáu", "bảy", "tám", "chín", "mười", "trăm", "nghìn", "ngàn", "triệu", "tỷ"}
    | {"two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"}
    | {"twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"}
    | {"hundred", "thousand", "million", "billion"}
)
_DIGIT_RUN = re.compile(r"\d+")


def _plain_words(text: str) -> set[str]:
    return set(re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold()))


def _unbacked_numbers(reply: str, sources: str, backed_prices: set[int]) -> bool:
    """True when the reply holds a digit or quantity word that no cited source or cited price backs."""
    reply = unicodedata.normalize("NFKC", reply)  # circled, full-width and superscript digits become digits
    sources = unicodedata.normalize("NFKC", sources)
    rest = _AMOUNT.sub(" ", reply)  # marked amounts are judged by the price check
    rest = _BARE.sub(
        lambda m: " " if int(re.sub(r"[.,\s]", "", m.group())) in backed_prices else m.group(), rest
    )
    known = {int(run) for run in _DIGIT_RUN.findall(sources)}
    known |= {int(run) for price in backed_prices for run in _DIGIT_RUN.findall(str(price))}
    if any(int(run) not in known for run in _DIGIT_RUN.findall(rest)):
        return True
    source_words = _plain_words(sources)
    return any(word in _NUMBER_WORDS and word not in source_words for word in _plain_words(rest))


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
            (name, [re.compile(_phrase_pattern(phrase)) for phrase in phrases])
            for name, phrases in topics.phrases.items()
        ]

    def matched_topics(self, text: str) -> list[str]:
        """Mandatory-handoff topics ``text`` touches; spacing, punctuation and accents are ignored.

        An unseen character may hide a word from the middle (``re\u200bfund``) or stand between two words
        (``hoàn\u200btiền``), so both readings are checked."""
        readings = {squash_text(text), squash_text(text, hidden_as_space=True)}
        return [
            name for name, patterns in self._topics if any(p.search(r) for p in patterns for r in readings)
        ]

    def validate(
        self, tenant_id: str, customer_text: str, proposal: ReplyProposal, *, now_ms: int
    ) -> Verdict:
        reasons: list[str] = []
        handoff = False

        for name in self.matched_topics(customer_text):
            reasons.append(f"topic:{name}")
            handoff = True

        # A reply that asks the customer to pay or hand over card or OTP data needs a person even when
        # the customer did not mention payment (AUD-CODE-025).
        for name in self.matched_topics(proposal.content):
            if name in REPLY_HANDOFF_TOPICS:
                reasons.append(f"reply_topic:{name}")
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
        content = unicodedata.normalize("NFKC", proposal.content)  # one reading of digits and spaces
        marked = len(extract_amounts_vnd(content))
        for index, amount in enumerate(extract_price_like_vnd(content)):
            if amount is not None and amount in backed:
                continue
            if amount is None:
                reasons.append("unsupported_price:unparsable")
            elif index < marked:
                reasons.append(f"unsupported_price:{amount}")
            else:
                # A bare number may be a phone, account or OTP: never copy its digits into a reason or log.
                reasons.append("unsupported_price:unmarked")
            handoff = True

        sources = " ".join(f"{entry.title} {entry.body}" for entry in cited)
        if _unbacked_numbers(content, sources, set(backed)):
            # Never copy the digits into a reason or log: they may be a phone, account or OTP.
            reasons.append("unsupported_number")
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
