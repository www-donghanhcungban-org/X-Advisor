"""Outbox entries: one record of "this approved draft revision is to be sent" (ROADMAP P0 11).

``Advisor.approve_and_enqueue`` writes the approval and its entry in one transaction, and the
store keeps at most one entry per (draft, revision), so a replayed approval cannot queue a second
send. ``Advisor.dispatch_next`` is the worker step: it leases an entry, sends through
``Advisor.send`` and records the result. The rules that matter:

* an entry only ever causes a send while its draft is still ``approved`` at the same revision;
* a draft that is already ``sending``, ``sent`` or ``delivery_unknown`` is never sent again,
  whatever its entry says, so a worker that died at any point cannot cause a duplicate;
* an unknown outcome puts the entry on hold and nothing retries it; only an operator resolves it;
* an entry leased too many times without finishing is held, not retried forever.

Time is an argument (``now_ms``, milliseconds since the Unix epoch). Nothing here reads a clock.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from .domain import Draft


class OutboxState(str, Enum):
    QUEUED = "queued"
    LEASED = "leased"
    SENT = "sent"
    FAILED = "failed"
    HELD = "held"
    CANCELLED = "cancelled"


FINAL_OUTBOX_STATES = (OutboxState.SENT, OutboxState.FAILED, OutboxState.HELD, OutboxState.CANCELLED)


@dataclass(frozen=True, slots=True)
class OutboxEntry:
    """A request to send one draft revision. ``attempts`` with ``lease_owner`` identifies a lease."""

    outbox_id: int
    draft_id: str
    draft_revision: int
    state: OutboxState
    attempts: int = 0
    lease_owner: str | None = None
    lease_expires_ms: int | None = None
    note: str | None = None


@dataclass(frozen=True, slots=True)
class DispatchResult:
    """What one ``dispatch_next`` step did: ``idle``, ``paused``, ``sent``, ``failed``, ``held``,
    ``cancelled`` or ``lease_lost``, with the entry it touched and the draft it concerned."""

    outcome: str
    entry: OutboxEntry | None = None
    draft: Draft | None = None
