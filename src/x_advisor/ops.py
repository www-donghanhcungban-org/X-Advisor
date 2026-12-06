"""Operations for the reference core: logs without secrets, traces, budgets, alerts, backup and restore.

Nothing here reads a clock, a network or an environment variable: every function that needs the time
takes ``now_ms`` (milliseconds since the Unix epoch). ``OpsLog`` refuses a field whose name looks like a
secret, so a secret has to be written into a log deliberately under a misleading name instead of by
accident. ``trace_draft`` follows one send back to its sources, model, approval and result and never
includes message text.

``restore_database`` is the one supported way to bring a backup back. A backup can miss messages sent
after it was taken, so the restored file must never send anything before someone has compared its history
with the channel. The restore therefore puts the hold (kill switch on, reconciliation pending, every
unsent draft cancelled) into a temporary file and only then renames it to the target, so the target never
exists without the hold. Replacing a database that another process has open is not safe: stop every
worker first.
"""

from __future__ import annotations

import contextlib
import os
import re
import sqlite3
import stat
from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .domain import content_digest, require_identifier
from .migrations import LATEST_VERSION, MigrationError
from .sqlite_store import SqliteStore, expected_tables
from .workflow import Advisor

MAX_FIELD_CHARS = 500
DAY_MS = 86_400_000
_SECRET_NAME = re.compile(
    r"secret|token|passw|pwd|authorization|bearer|api[_-]?key|access[_-]?key|private|credential|passphrase"
    r"|cookie|session[_-]?(?:key|secret|token|cookie)|signature|(?:^|[_-])key$|signing[_-]?key"
    r"|(?:^|[_-])(?:otp|pin|jwt|auth|pass|passcode|pw|creds?|hmac|sig|dsn|totp|cvv|ssn|seed|salt)(?:$|[_-])"
    r"|webhook[_-]?url|connection[_-]?string|card[_-]?number",
    re.IGNORECASE,
)
# Identifiers that end in "key" or start with "session" but are not secrets.
_NOT_SECRET_NAMES = frozenset({"idempotency_key", "idempotency-key", "session_id", "session-id"})


def _whole(value: object, name: str, *, minimum: int = 0) -> int:
    if type(value) is not int or value < minimum:
        raise ValueError(f"{name} must be an integer of at least {minimum}")
    return value


@dataclass(frozen=True, slots=True)
class OpsEvent:
    at_ms: int
    kind: str
    fields: Mapping[str, str | int | bool] = field(default_factory=dict)


class OpsLog:
    """A bounded in-memory event log. It is data for operators; it holds no secret by construction."""

    # Events that anyone who can reach the console can produce at will. They live in their own small ring so a
    # flood of them can never push approvals and edits out of the main one.
    VOLATILE_KINDS = frozenset({"console.auth_failed"})

    def __init__(self, capacity: int = 1000, *, volatile_capacity: int = 100) -> None:
        self._events: deque[tuple[int, OpsEvent]] = deque(maxlen=_whole(capacity, "capacity", minimum=1))
        self._volatile: deque[tuple[int, OpsEvent]] = deque(
            maxlen=_whole(volatile_capacity, "volatile_capacity", minimum=1)
        )
        self._sequence = 0

    def record(self, kind: str, *, at_ms: int, **fields: str | int | bool) -> None:
        require_identifier(kind, "kind")
        _whole(at_ms, "at_ms")
        for name, value in fields.items():
            if name.lower() not in _NOT_SECRET_NAMES and _SECRET_NAME.search(name):
                raise ValueError(f"field {name!r} looks like a secret and is never logged")
            if type(value) not in (str, int, bool):
                raise ValueError(f"field {name!r} must be a string, an integer or a boolean")
            if isinstance(value, str) and len(value) > MAX_FIELD_CHARS:
                raise ValueError(f"field {name!r} is longer than {MAX_FIELD_CHARS} characters")
        self._sequence += 1
        ring = self._volatile if kind in self.VOLATILE_KINDS else self._events
        ring.append((self._sequence, OpsEvent(at_ms, kind, dict(fields))))

    def events(self, kind: str | None = None) -> tuple[OpsEvent, ...]:
        merged = sorted([*self._events, *self._volatile], key=lambda item: item[0])
        return tuple(event for _, event in merged if kind is None or event.kind == kind)


@dataclass(frozen=True, slots=True)
class DraftTrace:
    """Why a message was sent, and what became of it. It carries a digest and a length, never the text."""

    draft_id: str
    revision: int
    state: str
    recipient: dict[str, str]
    content_sha256: str
    content_length: int
    conversation_version: int
    provenance: dict[str, Any] | None
    approval: dict[str, Any] | None
    provider_message_id: str | None
    failure_reason: str | None
    resolution: dict[str, str] | None
    earlier_resolutions: list[dict[str, str]]
    outbox: list[dict[str, Any]]

    def as_dict(self) -> dict[str, Any]:
        return {name: getattr(self, name) for name in self.__slots__}


def trace_draft(advisor: Advisor, draft_id: str) -> DraftTrace:
    """Follow one draft back to its sources, model, approval and delivery. Raises ``UnknownDraftError``."""
    draft = advisor.get_draft(draft_id)
    key = draft.key
    provenance = draft.provenance
    approval = draft.approval
    resolution = draft.resolution
    return DraftTrace(
        draft_id=draft.draft_id,
        revision=draft.revision,
        state=draft.state.value,
        recipient={
            "tenant_id": key.tenant_id,
            "channel": key.channel,
            "channel_account_id": key.channel_account_id,
            "conversation_id": key.conversation_id,
            "customer_id": key.customer_id,
        },
        content_sha256=content_digest(draft.content),
        content_length=len(draft.content),
        conversation_version=draft.conversation_version,
        provenance=None
        if provenance is None
        else {
            "deployment_id": provenance.deployment_id,
            "model_id": provenance.model_id,
            "prompt_version": provenance.prompt_version,
            "knowledge_revision": provenance.knowledge_revision,
            "source_refs": list(provenance.source_refs),
        },
        approval=None
        if approval is None
        else {
            "approver_id": approval.approver_id,
            "draft_revision": approval.draft_revision,
            "conversation_version": approval.conversation_version,
            "content_sha256": approval.content_sha256,
        },
        provider_message_id=draft.provider_message_id,
        failure_reason=draft.failure_reason,
        resolution=None
        if resolution is None
        else {"outcome": resolution.outcome.value, "operator_id": resolution.operator_id},
        earlier_resolutions=[
            {"outcome": r.outcome.value, "operator_id": r.operator_id} for r in draft.earlier_resolutions
        ],
        outbox=[
            {"outbox_id": e.outbox_id, "state": e.state.value, "attempts": e.attempts, "note": e.note}
            for e in advisor.outbox_entries(draft_id)
        ],
    )


class BudgetExceededError(Exception):
    """A charge would pass the tenant's daily limit, or the tenant has no budget at all."""


class BudgetTracker:
    """A daily spending limit per tenant, in the budget's smallest unit, counted per UTC day.

    A tenant that is not listed has no budget and every charge is refused. A refused charge costs nothing.
    A warning is logged once a day when spending first reaches ``warn_percent`` of the limit.
    """

    def __init__(
        self, limits: Mapping[str, int], *, warn_percent: int = 80, log: OpsLog | None = None
    ) -> None:
        for tenant_id, limit in limits.items():
            require_identifier(tenant_id, "tenant_id")
            _whole(limit, f"limit for {tenant_id}")
        _whole(warn_percent, "warn_percent", minimum=1)
        self._limits = dict(limits)
        self._warn_percent = warn_percent
        self._log = log
        self._spent: dict[tuple[str, int], int] = {}
        self._warned: set[tuple[str, int]] = set()

    def _limit(self, tenant_id: str) -> int:
        if tenant_id not in self._limits:
            raise BudgetExceededError("the tenant has no budget")
        return self._limits[tenant_id]

    def remaining(self, tenant_id: str, now_ms: int) -> int:
        _whole(now_ms, "now_ms")
        return self._limit(tenant_id) - self._spent.get((tenant_id, now_ms // DAY_MS), 0)

    def charge(self, tenant_id: str, cost_minor: int, now_ms: int) -> None:
        _whole(cost_minor, "cost_minor")
        _whole(now_ms, "now_ms")
        limit = self._limit(tenant_id)
        slot = (tenant_id, now_ms // DAY_MS)
        spent = self._spent.get(slot, 0)
        if spent + cost_minor > limit:
            if self._log is not None:
                self._log.record(
                    "budget.exceeded", at_ms=now_ms, tenant_id=tenant_id, limit=limit, spent=spent
                )
            raise BudgetExceededError("the charge would pass the daily limit")
        self._spent[slot] = spent + cost_minor
        reached = limit > 0 and (spent + cost_minor) * 100 >= limit * self._warn_percent
        if reached and slot not in self._warned:
            self._warned.add(slot)
            if self._log is not None:
                spent_now = spent + cost_minor
                self._log.record(
                    "budget.warning", at_ms=now_ms, tenant_id=tenant_id, limit=limit, spent=spent_now
                )


class AuthFailureMonitor:
    """Raises one alert when a source fails to authenticate ``threshold`` times within ``window_ms``."""

    def __init__(self, *, threshold: int, window_ms: int, log: OpsLog | None = None) -> None:
        self._threshold = _whole(threshold, "threshold", minimum=1)
        self._window_ms = _whole(window_ms, "window_ms", minimum=1)
        self._log = log
        self._failures: dict[str, list[int]] = {}
        self._alerted: set[str] = set()

    def failure(self, source: str, now_ms: int) -> bool:
        """Record a failure; True only on the failure that first raises the alert for this burst."""
        require_identifier(source, "source")
        _whole(now_ms, "now_ms")
        recent = [t for t in self._failures.get(source, []) if now_ms - t < self._window_ms]
        recent.append(now_ms)
        self._failures[source] = recent
        if len(recent) < self._threshold:
            self._alerted.discard(source)
            return False
        if source in self._alerted:
            return False
        self._alerted.add(source)
        if self._log is not None:
            self._log.record("auth.failures_high", at_ms=now_ms, source=source, count=len(recent))
        return True

    def success(self, source: str) -> None:
        require_identifier(source, "source")
        self._failures.pop(source, None)
        self._alerted.discard(source)


def credential_status(expires_at_ms: int, now_ms: int, warn_before_ms: int) -> str:
    """``ok``, ``expiring`` (inside the warning window) or ``expired`` for a credential with an expiry."""
    _whole(expires_at_ms, "expires_at_ms")
    _whole(now_ms, "now_ms")
    _whole(warn_before_ms, "warn_before_ms")
    if now_ms >= expires_at_ms:
        return "expired"
    return "expiring" if expires_at_ms - now_ms <= warn_before_ms else "ok"


class RestoreError(Exception):
    """A backup or restore was refused or failed; the target was left as it was."""


def _read_only(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)


def _verify(path: Path) -> None:
    """Refuse anything that is not an intact X-Advisor database this software can read."""
    try:
        connection = _read_only(path)
    except sqlite3.Error as exc:
        raise RestoreError("the file cannot be opened as a database") from exc
    try:
        if connection.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise RestoreError("the database failed its integrity check")
        if connection.execute("PRAGMA foreign_key_check").fetchall():
            raise RestoreError("the database has broken references")
        version = int(connection.execute("PRAGMA user_version").fetchone()[0])
        if not 1 <= version <= LATEST_VERSION:
            raise RestoreError(f"unsupported schema version {version}")
        names = {
            r[0]
            for r in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            )
        }
        if not names >= expected_tables(version):
            raise RestoreError("the file is not an X-Advisor database")
    except sqlite3.Error as exc:
        raise RestoreError("the file cannot be read as an X-Advisor database") from exc
    finally:
        connection.close()


def _copy(source: Path, destination: Path) -> None:
    """Copy through SQLite's backup API, which is consistent even while the source is being written."""
    # Create the file private to its owner first: SQLite would otherwise use the umask, and a database
    # holds customer conversations. An existing file is never reused here.
    os.close(os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    reader = _read_only(source)
    writer = sqlite3.connect(destination)
    try:
        reader.backup(writer)
        writer.execute(
            "PRAGMA journal_mode = DELETE"
        )  # a single self-contained file, no -wal or -shm beside it
    finally:
        writer.close()
        reader.close()


def _remove_database_files(path: Path) -> None:
    for suffix in ("", "-wal", "-shm", "-journal"):
        Path(f"{path}{suffix}").unlink(missing_ok=True)


def backup_database(source: str | Path, destination: str | Path) -> None:
    """Write a consistent copy of a live database; never overwrites ``destination``."""
    src, dst = Path(source), Path(destination)
    if not src.is_file():
        raise RestoreError("the source database was not found")
    if dst.exists():
        raise RestoreError("the destination already exists")
    partial = dst.with_name(dst.name + ".partial")
    _remove_database_files(partial)
    done = False
    try:
        _copy(src, partial)
        _verify(partial)
        os.replace(partial, dst)
        done = True
    except (sqlite3.Error, OSError) as exc:
        raise RestoreError("the backup could not be written") from exc
    finally:
        if not done:
            _remove_database_files(partial)


def restore_database(backup: str | Path, target: str | Path, *, replace: bool = False) -> None:
    """Restore a backup into ``target`` so that it is already held when it first appears.

    The backup is checked, copied, brought to the current schema, held (see the module notes) and only then
    renamed over the target. ``replace=True`` is needed when the target exists and requires that no process
    has it open. On any failure the target is untouched and no temporary file is left.
    """
    bak, tgt = Path(backup), Path(target)
    if not bak.is_file():
        raise RestoreError("the backup was not found")
    if tgt.exists() and not replace:
        raise RestoreError("the target exists; pass replace=True once every worker is stopped")
    temporary = tgt.with_name(tgt.name + ".restoring")
    _remove_database_files(temporary)
    done = False
    try:
        _verify(bak)
        _copy(bak, temporary)
        _verify(temporary)
        store = SqliteStore(temporary)
        try:
            Advisor(store).hold_after_restore()
        finally:
            store.close()
        if tgt.exists():
            os.chmod(temporary, stat.S_IMODE(tgt.stat().st_mode))  # keep the mode the operator chose
        # A leftover log must not be replayed into the copy, but it may hold the only copy of recent
        # commits: set it aside and put it back if the swap fails, delete it only once the swap is done.
        aside = [(Path(f"{tgt}{s}"), Path(f"{tgt}{s}.replaced")) for s in ("-wal", "-shm", "-journal")]
        moved: list[tuple[Path, Path]] = []
        try:
            for original, parked in aside:
                if original.exists():
                    os.replace(original, parked)
                    moved.append((original, parked))
            os.replace(temporary, tgt)
        except BaseException:
            # The temporary copy is gone only if the swap itself went through (a signal can arrive after it).
            if not temporary.exists():
                # The swap went through and the signal came after: the parked log belongs to the database
                # that was just replaced and must not be put beside the restored one.
                for _, parked in moved:
                    with contextlib.suppress(OSError):
                        parked.unlink(missing_ok=True)
            else:
                # Also an interrupt: the parked log may hold the only copy of recent commits.
                for original, parked in moved:
                    os.replace(parked, original)
            raise
        done = True  # the swap is complete: a failed cleanup below must not report a failed restore
        for _, parked in moved:
            with contextlib.suppress(OSError):
                parked.unlink(missing_ok=True)
    except (sqlite3.Error, MigrationError, OSError) as exc:
        raise RestoreError("the restore failed") from exc
    finally:
        if not done:
            _remove_database_files(temporary)
