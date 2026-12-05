"""SQLite-backed ``Store`` using only the standard library.

One ``SqliteStore`` owns one connection and must stay on the thread that created
it; several processes (or threads, each with its own store) may share a database
file. ``transaction`` uses ``BEGIN IMMEDIATE`` so writers serialize and a failure
rolls back every write in the block. Durability is ``synchronous=FULL`` so a
``sending`` mark is on disk before the sender is called.

This is a persistence layer for the reference workflow, not a production outbox.
Job and outbox leases exist and are fenced, but they are only exercised on one
machine and there is no retry scheduler, encryption at rest, retention job or
tested backup procedure here.
"""

from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from types import TracebackType
from typing import Any

from .domain import (
    Approval,
    Conversation,
    ConversationKey,
    DeliveryOutcome,
    DeliveryResolution,
    Draft,
    DraftState,
    InboundEvent,
    Provenance,
)
from .jobs import (
    MAX_ATTEMPTS_EXCEEDED,
    Job,
    JobState,
    check_error_text,
    check_lease_arguments,
    check_revision,
)
from .migrations import LATEST_VERSION, MigrationError, SchemaTooNewError, migrate
from .outbox import FINAL_OUTBOX_STATES, OutboxEntry, OutboxState
from .store import PENDING_STATES, UNRESOLVED_STATES, EventIdentity

MIN_SQLITE = (3, 37, 0)  # STRICT tables
_KEY_COLUMNS = "tenant_id, channel, channel_account_id, conversation_id, customer_id"
_KEY_MATCH = (
    "tenant_id = ? AND channel = ? AND channel_account_id = ? AND conversation_id = ? AND customer_id = ?"
)
_DRAFT_COLUMNS = (
    f"draft_id, {_KEY_COLUMNS}, content, conversation_version, revision, state, approval_json, "
    "provider_message_id, failure_reason, provenance_json, resolution_json"
)


_OUTBOX_COLUMNS = "outbox_id, draft_id, draft_revision, state, attempts, lease_owner, lease_expires_ms, note"


def _outbox_from(row: tuple[Any, ...]) -> OutboxEntry:
    return OutboxEntry(
        outbox_id=row[0],
        draft_id=row[1],
        draft_revision=row[2],
        state=OutboxState(row[3]),
        attempts=row[4],
        lease_owner=row[5],
        lease_expires_ms=row[6],
        note=row[7],
    )


_KEY_COLUMN_LIST = tuple(_KEY_COLUMNS.split(", "))
_JOB_COLUMNS = f"job_id, {_KEY_COLUMNS}, event_id, state, attempts, lease_owner, lease_expires_ms, last_error"


def _job_from(row: tuple[Any, ...]) -> Job:
    return Job(
        job_id=row[0],
        key=ConversationKey(*row[1:6]),
        event_id=row[6],
        state=JobState(row[7]),
        attempts=row[8],
        lease_owner=row[9],
        lease_expires_ms=row[10],
        last_error=row[11],
    )


def _key_values(key: ConversationKey) -> tuple[str, str, str, str, str]:
    return (key.tenant_id, key.channel, key.channel_account_id, key.conversation_id, key.customer_id)


def _key_dict(key: ConversationKey) -> dict[str, str]:
    return {
        "tenant_id": key.tenant_id,
        "channel": key.channel,
        "channel_account_id": key.channel_account_id,
        "conversation_id": key.conversation_id,
        "customer_id": key.customer_id,
    }


def _approval_json(approval: Approval | None) -> str | None:
    if approval is None:
        return None
    return json.dumps(
        {
            "draft_id": approval.draft_id,
            "draft_revision": approval.draft_revision,
            "recipient": _key_dict(approval.recipient),
            "conversation_version": approval.conversation_version,
            "content_sha256": approval.content_sha256,
            "approver_id": approval.approver_id,
        },
        ensure_ascii=False,
    )


def _approval_from(raw: str | None) -> Approval | None:
    if raw is None:
        return None
    data: Mapping[str, Any] = json.loads(raw)
    return Approval(
        draft_id=data["draft_id"],
        draft_revision=data["draft_revision"],
        recipient=ConversationKey(**data["recipient"]),
        conversation_version=data["conversation_version"],
        content_sha256=data["content_sha256"],
        approver_id=data["approver_id"],
    )


def _provenance_json(value: Provenance | None) -> str | None:
    if value is None:
        return None
    return json.dumps(
        {
            "tenant_id": value.tenant_id,
            "deployment_id": value.deployment_id,
            "model_id": value.model_id,
            "prompt_version": value.prompt_version,
            "knowledge_revision": value.knowledge_revision,
            "source_refs": list(value.source_refs),
        },
        ensure_ascii=False,
    )


def _provenance_from(raw: str | None) -> Provenance | None:
    if raw is None:
        return None
    data = json.loads(raw)
    # A record written before source_refs existed has no such key; that is "no cited sources".
    # Pass the stored value as it is: Provenance checks its type, so a corrupt value is refused.
    return Provenance(**{**data, "source_refs": data.get("source_refs", [])})


def _resolution_dict(value: DeliveryResolution) -> dict[str, str]:
    return {"outcome": value.outcome.value, "operator_id": value.operator_id, "evidence": value.evidence}


def _resolution_of(data: dict[str, Any]) -> DeliveryResolution:
    return DeliveryResolution(DeliveryOutcome(data["outcome"]), data["operator_id"], data["evidence"])


def _resolution_json(
    value: DeliveryResolution | None, earlier: tuple[DeliveryResolution, ...] = ()
) -> str | None:
    """The current resolution; earlier ones ride in the same column so no migration is needed."""
    if value is None:
        return None
    data: dict[str, Any] = _resolution_dict(value)
    if earlier:
        data["earlier"] = [_resolution_dict(r) for r in earlier]
    return json.dumps(data, ensure_ascii=False)


def _resolution_from(raw: str | None) -> tuple[DeliveryResolution | None, tuple[DeliveryResolution, ...]]:
    if raw is None:
        return None, ()
    data = json.loads(raw)
    return _resolution_of(data), tuple(_resolution_of(item) for item in data.get("earlier", ()))


def _draft_from(row: tuple[Any, ...]) -> Draft:
    resolution, earlier_resolutions = _resolution_from(row[14])
    return Draft(
        draft_id=row[0],
        key=ConversationKey(*row[1:6]),
        content=row[6],
        conversation_version=row[7],
        revision=row[8],
        state=DraftState(row[9]),
        approval=_approval_from(row[10]),
        provider_message_id=row[11],
        failure_reason=row[12],
        provenance=_provenance_from(row[13]),
        resolution=resolution,
        earlier_resolutions=earlier_resolutions,
    )


# Tables every migrated X-Advisor database has (see migrations._V1_UP); a lone look-alike name is not enough.
_EXPECTED_TABLES = frozenset({"schema_migrations", "conversations", "events", "drafts", "settings"})


def expected_tables(version: int) -> frozenset[str]:
    """The tables a database at schema ``version`` must have; a look-alike name is not enough."""
    return (
        _EXPECTED_TABLES
        | ({"jobs"} if version >= 2 else frozenset())
        | ({"outbox"} if version >= 3 else frozenset())
    )


def _refuse_foreign_database(conn: sqlite3.Connection) -> None:
    """Refuse a file that is not ours before any PRAGMA changes it.

    A database at schema 0 must be empty (a fully downgraded one keeps only its log table).
    One claiming a version must carry our migration log, and must not be newer than we know.
    """
    # One read transaction: another process may migrate a new file between two separate reads.
    conn.execute("BEGIN")
    try:
        version = int(conn.execute("PRAGMA user_version").fetchone()[0])
        names = {
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")
        }
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            )
        }
    finally:
        conn.execute("ROLLBACK")
    if version == 0 and names - {"schema_migrations"}:
        raise MigrationError("database already holds other tables; refusing to add the X-Advisor schema")
    if version > LATEST_VERSION:
        raise SchemaTooNewError(f"database schema {version} is newer than supported {LATEST_VERSION}")
    if version < 0:
        raise MigrationError("database has a negative schema version; it is not an X-Advisor database")
    if version >= 1 and not tables >= expected_tables(version):
        raise MigrationError("database claims a schema version but lacks the X-Advisor tables")


def _enable_wal(conn: sqlite3.Connection, timeout_seconds: float) -> None:
    """Switch to WAL; unlike normal statements this PRAGMA fails at once instead of waiting.

    Several processes opening a brand-new file can collide here, so retry until the
    same busy timeout the connection uses elsewhere has passed.
    """
    deadline = time.monotonic() + timeout_seconds
    while True:
        try:
            conn.execute("PRAGMA journal_mode = WAL")
            return
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc) and "busy" not in str(exc):
                raise
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.02)


class SqliteStore:
    def __init__(self, path: str | Path, *, busy_timeout_seconds: float = 5.0) -> None:
        if sqlite3.sqlite_version_info < MIN_SQLITE:
            raise MigrationError(f"SQLite {'.'.join(map(str, MIN_SQLITE))} or newer is required")
        self._conn = sqlite3.connect(str(path), isolation_level=None, timeout=busy_timeout_seconds)
        self._depth = 0
        try:
            _refuse_foreign_database(self._conn)
            self._conn.execute("PRAGMA foreign_keys = ON")
            _enable_wal(self._conn, busy_timeout_seconds)  # stays "memory" for :memory:
            self._conn.execute("PRAGMA synchronous = FULL")
            migrate(self._conn)
        except BaseException:
            self._conn.close()
            raise

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> SqliteStore:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    @contextmanager
    def transaction(self) -> Iterator[None]:
        if self._depth > 0:
            self._depth += 1
            try:
                yield
            finally:
                self._depth -= 1
            return
        self._conn.execute("BEGIN IMMEDIATE")
        self._depth = 1
        try:
            yield
            self._conn.execute("COMMIT")
        except BaseException:
            # Also covers a failed COMMIT; an exception in a nested block that the
            # caller swallows would still commit the outer block, so callers must
            # let exceptions propagate out of ``transaction``.
            if self._conn.in_transaction:
                self._conn.execute("ROLLBACK")
            raise
        finally:
            self._depth = 0

    def get_conversation(self, key: ConversationKey) -> Conversation | None:
        row = self._conn.execute(
            # S608: chỉ nối hằng của module và dấu ?; mọi giá trị đi qua tham số SQL.
            f"SELECT version, human_owned FROM conversations WHERE {_KEY_MATCH}",  # noqa: S608
            _key_values(key),
        ).fetchone()
        if row is None:
            return None
        events = self._conn.execute(
            "SELECT event_id, text FROM events "
            "WHERE tenant_id = ? AND channel = ? AND channel_account_id = ? AND conversation_id = ? "
            "AND customer_id = ? ORDER BY seq",
            _key_values(key),
        ).fetchall()
        return Conversation(
            key,
            row[0],
            bool(row[1]),
            tuple(InboundEvent(key, event_id, text) for event_id, text in events),
        )

    def put_conversation(self, conversation: Conversation) -> None:
        self._conn.execute(
            # S608: chỉ nối hằng của module và dấu ?; mọi giá trị đi qua tham số SQL.
            f"INSERT INTO conversations ({_KEY_COLUMNS}, version, human_owned) VALUES (?, ?, ?, ?, ?, ?, ?) "  # noqa: S608
            f"ON CONFLICT ({_KEY_COLUMNS}) DO UPDATE SET "
            "version = excluded.version, human_owned = excluded.human_owned",
            (*_key_values(conversation.key), conversation.version, int(conversation.human_owned)),
        )

    def get_event(self, identity: EventIdentity) -> InboundEvent | None:
        row = self._conn.execute(
            "SELECT customer_id, text FROM events WHERE tenant_id = ? AND channel = ? "
            "AND channel_account_id = ? AND conversation_id = ? AND event_id = ?",
            identity,
        ).fetchone()
        if row is None:
            return None
        tenant_id, channel, account_id, conversation_id, event_id = identity
        key = ConversationKey(tenant_id, channel, account_id, conversation_id, row[0])
        return InboundEvent(key, event_id, row[1])

    def add_event(self, event: InboundEvent) -> None:
        self._conn.execute(
            # S608: chỉ nối hằng của module và dấu ?; mọi giá trị đi qua tham số SQL.
            f"INSERT INTO events ({_KEY_COLUMNS}, event_id, text) VALUES (?, ?, ?, ?, ?, ?, ?)",  # noqa: S608
            (*_key_values(event.key), event.event_id, event.text),
        )

    def get_draft(self, draft_id: str) -> Draft | None:
        row = self._conn.execute(
            # S608: chỉ nối hằng của module và dấu ?; mọi giá trị đi qua tham số SQL.
            f"SELECT {_DRAFT_COLUMNS} FROM drafts WHERE draft_id = ?",  # noqa: S608
            (draft_id,),
        ).fetchone()
        return None if row is None else _draft_from(row)

    def put_draft(self, draft: Draft) -> None:
        self._conn.execute(
            # S608: chỉ nối hằng của module và dấu ?; mọi giá trị đi qua tham số SQL.
            f"INSERT INTO drafts ({_DRAFT_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "  # noqa: S608
            "ON CONFLICT (draft_id) DO UPDATE SET "
            "content = excluded.content, conversation_version = excluded.conversation_version, "
            "revision = excluded.revision, state = excluded.state, "
            "approval_json = excluded.approval_json, "
            "provider_message_id = excluded.provider_message_id, "
            "failure_reason = excluded.failure_reason, provenance_json = excluded.provenance_json, "
            "resolution_json = excluded.resolution_json",
            (
                draft.draft_id,
                *_key_values(draft.key),
                draft.content,
                draft.conversation_version,
                draft.revision,
                draft.state.value,
                _approval_json(draft.approval),
                draft.provider_message_id,
                draft.failure_reason,
                _provenance_json(draft.provenance),
                _resolution_json(draft.resolution, draft.earlier_resolutions),
            ),
        )

    def pending_drafts(self, key: ConversationKey | None) -> tuple[Draft, ...]:
        states = ", ".join("?" for _ in PENDING_STATES)
        params: tuple[str, ...] = tuple(state.value for state in PENDING_STATES)
        where = f"state IN ({states})"
        if key is not None:
            where += f" AND {_KEY_MATCH}"
            params += _key_values(key)
        rows = self._conn.execute(
            # S608: chỉ nối hằng của module và dấu ?; mọi giá trị đi qua tham số SQL.
            f"SELECT {_DRAFT_COLUMNS} FROM drafts WHERE {where} ORDER BY rowid",  # noqa: S608
            params,
        ).fetchall()
        return tuple(_draft_from(row) for row in rows)

    def has_unresolved_delivery(self, key: ConversationKey) -> bool:
        states = ", ".join("?" for _ in UNRESOLVED_STATES)
        row = self._conn.execute(
            # S608: chỉ nối hằng của module và dấu ?; mọi giá trị đi qua tham số SQL.
            f"SELECT 1 FROM drafts WHERE state IN ({states}) AND {_KEY_MATCH} LIMIT 1",  # noqa: S608
            (*(state.value for state in UNRESOLVED_STATES), *_key_values(key)),
        ).fetchone()
        return row is not None

    def add_job(self, key: ConversationKey, event_id: str) -> Job | None:
        # The unique key leaves out the customer, so a wrong customer on a known event would be a silent
        # no-op before the foreign key is checked; ask for the conversation first, as the memory store does.
        known = self._conn.execute(
            # S608: chỉ nối hằng của module và dấu ?; mọi giá trị đi qua tham số SQL.
            f"SELECT 1 FROM conversations WHERE {_KEY_MATCH}",  # noqa: S608
            _key_values(key),
        ).fetchone()
        if known is None:
            raise ValueError("unknown conversation")
        try:
            cursor = self._conn.execute(
                # S608: chỉ nối hằng của module và dấu ?; mọi giá trị đi qua tham số SQL.
                f"INSERT INTO jobs ({_KEY_COLUMNS}, event_id, state) VALUES (?, ?, ?, ?, ?, ?, 'queued') "  # noqa: S608
                "ON CONFLICT (tenant_id, channel, channel_account_id, conversation_id, event_id) DO NOTHING",
                (*_key_values(key), event_id),
            )
        except sqlite3.IntegrityError as exc:
            if "FOREIGN KEY" in str(exc):
                raise ValueError("unknown conversation") from None
            raise
        if cursor.rowcount == 0:
            return None
        return self.get_job(int(cursor.lastrowid or 0))

    def get_job(self, job_id: int) -> Job | None:
        row = self._conn.execute(
            # S608: chỉ nối hằng của module và dấu ?; mọi giá trị đi qua tham số SQL.
            f"SELECT {_JOB_COLUMNS} FROM jobs WHERE job_id = ?",  # noqa: S608
            (job_id,),
        ).fetchone()
        return None if row is None else _job_from(row)

    def list_jobs(self, state: JobState) -> tuple[Job, ...]:
        rows = self._conn.execute(
            # S608: chỉ nối hằng của module và dấu ?; mọi giá trị đi qua tham số SQL.
            f"SELECT {_JOB_COLUMNS} FROM jobs WHERE state = ? ORDER BY job_id",  # noqa: S608
            (state.value,),
        ).fetchall()
        return tuple(_job_from(row) for row in rows)

    def lease_next_job(self, owner: str, now_ms: int, lease_ms: int, max_attempts: int) -> Job | None:
        check_lease_arguments(owner, now_ms, lease_ms, max_attempts)
        same_conversation = " AND ".join(f"older.{column} = jobs.{column}" for column in _KEY_COLUMN_LIST)
        with self.transaction():  # BEGIN IMMEDIATE: a second connection waits instead of racing
            while True:
                row = self._conn.execute(
                    # S608: chỉ nối hằng của module và dấu ?; mọi giá trị đi qua tham số SQL.
                    f"SELECT {_JOB_COLUMNS} FROM jobs WHERE state IN ('queued', 'leased') "  # noqa: S608
                    "AND job_id = (SELECT MIN(older.job_id) FROM jobs AS older "
                    f"WHERE older.state IN ('queued', 'leased') AND {same_conversation}) "
                    "AND (state = 'queued' OR lease_expires_ms <= ?) ORDER BY job_id LIMIT 1",
                    (now_ms,),
                ).fetchone()
                if row is None:
                    return None
                job = _job_from(row)
                if job.attempts >= max_attempts:
                    self._conn.execute(
                        "UPDATE jobs SET state = 'dead', lease_owner = NULL, lease_expires_ms = NULL, "
                        "last_error = COALESCE(last_error, ?) WHERE job_id = ?",
                        (MAX_ATTEMPTS_EXCEEDED, job.job_id),
                    )
                    continue
                self._conn.execute(
                    "UPDATE jobs SET state = 'leased', attempts = attempts + 1, lease_owner = ?, "
                    "lease_expires_ms = ? WHERE job_id = ?",
                    (owner, now_ms + lease_ms, job.job_id),
                )
                return self.get_job(job.job_id)

    def complete_job(self, job: Job) -> bool:
        cursor = self._conn.execute(
            "UPDATE jobs SET state = 'done', lease_owner = NULL, lease_expires_ms = NULL "
            "WHERE job_id = ? AND state = 'leased' AND lease_owner = ? AND attempts = ?",
            (job.job_id, job.lease_owner, job.attempts),
        )
        return cursor.rowcount == 1

    def fail_job(self, job: Job, error: str) -> bool:
        check_error_text(error)
        cursor = self._conn.execute(
            "UPDATE jobs SET state = 'queued', lease_owner = NULL, lease_expires_ms = NULL, last_error = ? "
            "WHERE job_id = ? AND state = 'leased' AND lease_owner = ? AND attempts = ?",
            (error, job.job_id, job.lease_owner, job.attempts),
        )
        return cursor.rowcount == 1

    def settle_dead_job(self, job: Job) -> bool:
        cursor = self._conn.execute(
            "UPDATE jobs SET state = 'done' WHERE job_id = ? AND state = 'dead'", (job.job_id,)
        )
        return cursor.rowcount == 1

    def enqueue_outbox(self, draft_id: str, draft_revision: int) -> OutboxEntry | None:
        check_revision(draft_revision)
        try:
            cursor = self._conn.execute(
                "INSERT INTO outbox (draft_id, draft_revision, state) VALUES (?, ?, 'queued') "
                "ON CONFLICT (draft_id, draft_revision) DO NOTHING",
                (draft_id, draft_revision),
            )
        except sqlite3.IntegrityError as exc:
            if "FOREIGN KEY" in str(exc):
                raise ValueError("unknown draft") from None
            raise
        if cursor.rowcount == 0:
            return None
        return self.get_outbox(int(cursor.lastrowid or 0))

    def get_outbox(self, outbox_id: int) -> OutboxEntry | None:
        row = self._conn.execute(
            # S608: chỉ nối hằng của module và dấu ?; mọi giá trị đi qua tham số SQL.
            f"SELECT {_OUTBOX_COLUMNS} FROM outbox WHERE outbox_id = ?",  # noqa: S608
            (outbox_id,),
        ).fetchone()
        return None if row is None else _outbox_from(row)

    def list_outbox(self, state: OutboxState) -> tuple[OutboxEntry, ...]:
        rows = self._conn.execute(
            # S608: chỉ nối hằng của module và dấu ?; mọi giá trị đi qua tham số SQL.
            f"SELECT {_OUTBOX_COLUMNS} FROM outbox WHERE state = ? ORDER BY outbox_id",  # noqa: S608
            (state.value,),
        ).fetchall()
        return tuple(_outbox_from(row) for row in rows)

    def lease_outbox(self, owner: str, now_ms: int, lease_ms: int, max_attempts: int) -> OutboxEntry | None:
        check_lease_arguments(owner, now_ms, lease_ms, max_attempts)
        with self.transaction():  # BEGIN IMMEDIATE: a second connection waits instead of racing
            while True:
                row = self._conn.execute(
                    # S608: chỉ nối hằng của module và dấu ?; mọi giá trị đi qua tham số SQL.
                    f"SELECT {_OUTBOX_COLUMNS} FROM outbox WHERE state = 'queued' "  # noqa: S608
                    "OR (state = 'leased' AND lease_expires_ms <= ?) ORDER BY outbox_id LIMIT 1",
                    (now_ms,),
                ).fetchone()
                if row is None:
                    return None
                entry = _outbox_from(row)
                if entry.attempts >= max_attempts:
                    self._conn.execute(
                        "UPDATE outbox SET state = 'held', lease_owner = NULL, lease_expires_ms = NULL, "
                        "note = ? WHERE outbox_id = ?",
                        (MAX_ATTEMPTS_EXCEEDED, entry.outbox_id),
                    )
                    continue
                self._conn.execute(
                    "UPDATE outbox SET state = 'leased', attempts = attempts + 1, lease_owner = ?, "
                    "lease_expires_ms = ? WHERE outbox_id = ?",
                    (owner, now_ms + lease_ms, entry.outbox_id),
                )
                return self.get_outbox(entry.outbox_id)

    def finish_outbox(self, entry: OutboxEntry, state: OutboxState, note: str) -> bool:
        if state not in FINAL_OUTBOX_STATES:
            raise ValueError("an outbox entry finishes in sent, failed, held or cancelled")
        check_error_text(note)
        cursor = self._conn.execute(
            "UPDATE outbox SET state = ?, lease_owner = NULL, lease_expires_ms = NULL, note = ? "
            "WHERE outbox_id = ? AND state = 'leased' AND lease_owner = ? AND attempts = ?",
            (state.value, note, entry.outbox_id, entry.lease_owner, entry.attempts),
        )
        return cursor.rowcount == 1

    def release_held_outbox(self, outbox_id: int, state: OutboxState, note: str) -> bool:
        if state is OutboxState.LEASED or state is OutboxState.HELD:
            raise ValueError("a held entry is closed or queued again, not leased or held again")
        check_error_text(note)
        cursor = self._conn.execute(
            "UPDATE outbox SET state = ?, attempts = CASE WHEN ? = 'queued' THEN 0 ELSE attempts END, "
            "lease_owner = NULL, lease_expires_ms = NULL, note = ? WHERE outbox_id = ? AND state = 'held'",
            (state.value, state.value, note, outbox_id),
        )
        return cursor.rowcount == 1

    def unresolved_deliveries(self) -> tuple[Draft, ...]:
        states = ", ".join("?" for _ in UNRESOLVED_STATES)
        rows = self._conn.execute(
            # S608: chỉ nối hằng của module và dấu ?; mọi giá trị đi qua tham số SQL.
            f"SELECT {_DRAFT_COLUMNS} FROM drafts WHERE state IN ({states}) ORDER BY rowid",  # noqa: S608
            tuple(state.value for state in UNRESOLVED_STATES),
        ).fetchall()
        return tuple(_draft_from(row) for row in rows)

    def reconcile_pending(self) -> bool:
        row = self._conn.execute("SELECT value FROM settings WHERE name = 'reconcile_pending'").fetchone()
        return row is not None and row[0] == "1"

    def set_reconcile_pending(self, pending: bool, note: str = "") -> None:
        with self.transaction():
            self._conn.execute(
                "INSERT INTO settings (name, value) VALUES ('reconcile_pending', ?) "
                "ON CONFLICT (name) DO UPDATE SET value = excluded.value",
                ("1" if pending else "0",),
            )
            if note:
                self._conn.execute(
                    "INSERT INTO settings (name, value) VALUES ('reconcile_note', ?) "
                    "ON CONFLICT (name) DO UPDATE SET value = excluded.value",
                    (note,),
                )

    def tenant_ids(self) -> frozenset[str]:
        """Tenants that have a conversation here; lets tools refuse a database they do not own."""
        rows = self._conn.execute("SELECT DISTINCT tenant_id FROM conversations").fetchall()
        return frozenset(row[0] for row in rows)

    def kill_switch(self) -> bool:
        """Dispatch is paused unless an operator explicitly disabled the switch."""
        row = self._conn.execute("SELECT value FROM settings WHERE name = 'kill_switch'").fetchone()
        return True if row is None else row[0] != "0"

    def set_kill_switch(self, enabled: bool) -> None:
        self._conn.execute(
            "INSERT INTO settings (name, value) VALUES ('kill_switch', ?) "
            "ON CONFLICT (name) DO UPDATE SET value = excluded.value",
            ("1" if enabled else "0",),
        )
