"""Approved product and FAQ knowledge with revisions, validity windows and tenant scope (ROADMAP P0 08).

Only content a named person approved can enter. A change is a new revision; an old revision is
never rewritten, so a past answer can always be traced to the exact text and price it used. A
lookup returns, per item, the one revision that applies at the asked time and only for the asked
tenant, so expired, not-yet-valid and foreign-tenant knowledge cannot reach a proposal.

Prices are whole numbers of the currency's smallest unit (``price_minor``); ``None`` means "no
price listed" and is different from ``0``. This store is in memory and loads from JSON text; it
does not read files, reach a network or persist anything.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import Enum
from typing import Any

from .domain import Draft, normalize_text, require_clean_text, require_identifier


class KnowledgeError(ValueError):
    """A knowledge entry or document breaks the revision, scope or format rules."""


class EntryKind(str, Enum):
    PRODUCT = "product"
    FAQ = "faq"
    POLICY = "policy"


_CURRENCY = re.compile(r"[A-Z]{3}")
_REF = re.compile(r"(?P<kind>[a-z]+):(?P<id>[^@]+)@(?P<revision>[1-9][0-9]*)")


def _whole(value: object, name: str, *, minimum: int) -> int:
    if type(value) is not int or value < minimum:
        raise ValueError(f"{name} must be an integer of at least {minimum}")
    return value


@dataclass(frozen=True, slots=True)
class KnowledgeEntry:
    """One revision of one approved item. ``valid_until_ms`` is exclusive; ``None`` stays open."""

    tenant_id: str
    entry_id: str
    kind: EntryKind
    revision: int
    title: str
    body: str
    valid_from_ms: int
    approved_by: str
    valid_until_ms: int | None = None
    price_minor: int | None = None
    currency: str | None = None

    def __post_init__(self) -> None:
        for name in ("tenant_id", "entry_id", "approved_by"):
            require_identifier(getattr(self, name), name)
        if not isinstance(self.kind, EntryKind):
            raise ValueError("kind must be an EntryKind")
        _whole(self.revision, "revision", minimum=1)
        _whole(self.valid_from_ms, "valid_from_ms", minimum=0)
        if (
            self.valid_until_ms is not None
            and _whole(self.valid_until_ms, "valid_until_ms", minimum=0) <= self.valid_from_ms
        ):
            raise ValueError("valid_until_ms must be after valid_from_ms")
        for name in ("title", "body"):
            text = getattr(self, name)
            if not isinstance(text, str):
                raise ValueError(f"{name} must be a string")
            require_clean_text(text, name)
            object.__setattr__(self, name, normalize_text(text))
        if self.price_minor is not None:
            _whole(self.price_minor, "price_minor", minimum=0)
        if self.kind is not EntryKind.PRODUCT and (self.price_minor is not None or self.currency is not None):
            raise ValueError("only a product has a price")
        if (self.price_minor is None) != (self.currency is None):
            raise ValueError("price_minor and currency are given together or not at all")
        if self.currency is not None and not (
            isinstance(self.currency, str) and _CURRENCY.fullmatch(self.currency)
        ):
            raise ValueError("currency must be a three-letter uppercase code")

    @property
    def ref(self) -> str:
        """The citation a proposal uses: ``kind:id@revision``."""
        return f"{self.kind.value}:{self.entry_id}@{self.revision}"

    def valid_at(self, now_ms: int) -> bool:
        return self.valid_from_ms <= now_ms and (self.valid_until_ms is None or now_ms < self.valid_until_ms)


def _tokens(text: str) -> list[str]:
    return normalize_text(text).casefold().split()


_FIELDS = {field for field in KnowledgeEntry.__dataclass_fields__}
_REQUIRED_FIELDS = {
    "tenant_id",
    "entry_id",
    "kind",
    "revision",
    "title",
    "body",
    "valid_from_ms",
    "approved_by",
}


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise KnowledgeError(f"duplicate key in knowledge JSON: {key}")
        result[key] = value
    return result


class KnowledgeBase:
    def __init__(self) -> None:
        self._history: dict[tuple[str, str], list[KnowledgeEntry]] = {}

    def __len__(self) -> int:
        return sum(len(revisions) for revisions in self._history.values())

    def add(self, entry: KnowledgeEntry) -> None:
        """Append the next revision of an item (or revision 1 of a new one); never replace one."""
        revisions = self._history.setdefault((entry.tenant_id, entry.entry_id), [])
        expected = revisions[-1].revision + 1 if revisions else 1
        if entry.revision != expected:
            if not revisions:
                self._history.pop((entry.tenant_id, entry.entry_id))
            raise KnowledgeError(f"{entry.ref}: expected revision {expected}")
        if revisions and revisions[-1].kind is not entry.kind:
            raise KnowledgeError(f"{entry.ref}: an item keeps its kind across revisions")
        revisions.append(entry)

    def _applicable(self, tenant_id: str, now_ms: int) -> list[KnowledgeEntry]:
        _whole(now_ms, "now_ms", minimum=0)
        found = []
        for (tenant, _), revisions in self._history.items():
            if tenant != tenant_id:
                continue
            # The newest revision that has started replaces every older one for good: when it ends, the
            # item has no answer, it does not fall back to a revision someone already corrected.
            started = [item for item in revisions if item.valid_from_ms <= now_ms]
            if started:
                latest = max(started, key=lambda item: item.revision)
                if latest.valid_at(now_ms):
                    found.append(latest)
        return sorted(found, key=lambda item: (item.kind.value, item.entry_id))

    def lookup(
        self,
        tenant_id: str,
        now_ms: int,
        *,
        query: str | None = None,
        kind: EntryKind | None = None,
        limit: int | None = None,
    ) -> tuple[KnowledgeEntry, ...]:
        """Entries that apply to this tenant at ``now_ms``; every query word must appear in title or body."""
        require_identifier(tenant_id, "tenant_id")
        if limit is not None:
            _whole(limit, "limit", minimum=1)
        words = _tokens(query) if query else []
        result = []
        for item in self._applicable(tenant_id, now_ms):
            if kind is not None and item.kind is not kind:
                continue
            haystack = _tokens(f"{item.title} {item.body}")
            joined = " ".join(haystack)
            if all(word in joined for word in words):
                result.append(item)
        return tuple(result[:limit])

    def resolve(self, tenant_id: str, ref: str, now_ms: int) -> KnowledgeEntry | None:
        """The entry a citation points to, only if it is the revision that applies at ``now_ms``."""
        match = _REF.fullmatch(ref) if isinstance(ref, str) else None
        if match is None:
            return None
        wanted = int(match["revision"])
        for item in self._applicable(tenant_id, now_ms):
            if item.kind.value == match["kind"] and item.entry_id == match["id"] and item.revision == wanted:
                return item
        return None

    def get_revision(self, tenant_id: str, ref: str) -> KnowledgeEntry | None:
        """Any stored revision of this tenant, valid or not, for audit and replay."""
        match = _REF.fullmatch(ref) if isinstance(ref, str) else None
        if match is None:
            return None
        for item in self._history.get((tenant_id, match["id"]), []):
            if item.kind.value == match["kind"] and item.revision == int(match["revision"]):
                return item
        return None

    def snapshot_revision(self, tenant_id: str, now_ms: int) -> str:
        """A stable digest of exactly which revisions apply now; goes into a proposal's provenance."""
        refs = sorted(item.ref for item in self._applicable(tenant_id, now_ms))
        digest = hashlib.sha256("\n".join([tenant_id, *refs]).encode("utf-8")).hexdigest()
        return f"sha256:{digest}"

    @classmethod
    def from_json(cls, text: str) -> KnowledgeBase:
        """Load a JSON list of entries; anything unexpected is rejected rather than repaired."""
        document = json.loads(text, object_pairs_hook=_reject_duplicate_keys)
        if not isinstance(document, list):
            raise KnowledgeError("knowledge JSON must be a list of entries")
        base = cls()
        for raw in document:
            if not isinstance(raw, Mapping):
                raise KnowledgeError("each knowledge entry must be an object")
            unknown = sorted(set(raw) - _FIELDS)
            missing = sorted(_REQUIRED_FIELDS - set(raw))
            if unknown or missing:
                raise KnowledgeError(f"unknown fields {unknown} or missing fields {missing}")
            values = dict(raw)
            try:
                values["kind"] = EntryKind(values["kind"])
            except ValueError:
                raise KnowledgeError("kind must be one of product, faq, policy") from None
            base.add(KnowledgeEntry(**values))
        return base


class SourceGuard:
    """Re-checks, at approval and at send, that every source a draft cites is still the revision that applies.

    A draft records the revisions it was written from. Between drafting and sending a price can change,
    so the workflow asks this guard again with a clock the caller controls; a draft whose citations no
    longer resolve must not reach the customer. A draft without provenance cites nothing and passes.
    """

    def __init__(self, knowledge: KnowledgeBase, clock_ms: Callable[[], int]) -> None:
        if not callable(clock_ms):
            raise TypeError("clock_ms must be callable")
        self.knowledge = knowledge
        self._clock_ms = clock_ms

    def is_current(self, draft: Draft) -> bool:
        provenance = draft.provenance
        if provenance is None or not provenance.source_refs:
            return True
        now_ms = self._clock_ms()
        return all(
            self.knowledge.resolve(provenance.tenant_id, ref, now_ms) is not None
            for ref in provenance.source_refs
        )
