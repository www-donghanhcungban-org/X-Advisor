"""Per-conversation jobs with leases and dead letters (ROADMAP P0 05).

A job says "this inbound event still needs processing". The store keeps jobs; a worker leases
one, processes it and completes or fails it. Rules every store follows:

* one job per (conversation, event ID); adding it again changes nothing;
* jobs of one conversation run strictly in order and one at a time;
* a lease that is not completed expires and the job is leased again, so a crashed worker loses
  nothing; the old holder is fenced out because completing needs the exact lease it was given;
* a job leased ``max_attempts`` times without completing is dead-lettered, so a poison event
  cannot loop forever. A dead job no longer blocks later jobs of its conversation.

Time is an argument (``now_ms``, milliseconds since the Unix epoch). Nothing here reads a clock.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from .domain import ConversationKey, require_identifier


class JobState(str, Enum):
    QUEUED = "queued"
    LEASED = "leased"
    DONE = "done"
    DEAD = "dead"


UNFINISHED_JOB_STATES = (JobState.QUEUED, JobState.LEASED)
MAX_ATTEMPTS_EXCEEDED = "max_attempts_exceeded"


@dataclass(frozen=True, slots=True)
class Job:
    """A unit of work. ``attempts`` counts leases; with ``lease_owner`` it identifies a lease."""

    job_id: int
    key: ConversationKey
    event_id: str
    state: JobState
    attempts: int = 0
    lease_owner: str | None = None
    lease_expires_ms: int | None = None
    last_error: str | None = None


MAX_STORED_INT = 2**63 - 1  # the largest whole number a SQLite INTEGER holds; both stores refuse more


def _whole_number(value: object, name: str, *, minimum: int) -> int:
    if type(value) is not int or not minimum <= value <= MAX_STORED_INT:
        raise ValueError(f"{name} must be an integer from {minimum} to {MAX_STORED_INT}")
    return value


def check_lease_arguments(owner: str, now_ms: int, lease_ms: int, max_attempts: int) -> None:
    require_identifier(owner, "owner")
    _whole_number(now_ms, "now_ms", minimum=0)
    _whole_number(lease_ms, "lease_ms", minimum=1)
    _whole_number(max_attempts, "max_attempts", minimum=1)
    if now_ms + lease_ms > MAX_STORED_INT:
        raise ValueError("now_ms + lease_ms is too large")


def check_revision(value: object, name: str = "draft_revision") -> int:
    """A draft revision starts at 1; both stores refuse anything else the same way."""
    return _whole_number(value, name, minimum=1)


def check_error_text(error: str) -> None:
    if not isinstance(error, str) or not error.strip():
        raise ValueError("error must be a nonempty string")
