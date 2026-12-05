"""Versioned SQLite schema with forward and backward migrations.

``PRAGMA user_version`` is the authoritative schema version; the
``schema_migrations`` table is an audit log of what ran. Each step runs in one
``BEGIN IMMEDIATE`` transaction, so a failed step leaves the database unchanged
and concurrent migrators serialize. A database newer than this code is refused.

Going backward drops data and is meant for development; take a backup first.
Never run it against a database holding real customer data.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass

_KEY_COLUMNS = "tenant_id, channel, channel_account_id, conversation_id, customer_id"
_DRAFT_STATES = "'draft','approved','sending','sent','delivery_unknown','failed','cancelled'"


class MigrationError(RuntimeError):
    """A migration could not be applied; the database was left at its prior version."""


class SchemaTooNewError(MigrationError):
    """The database was created by a newer version of this software."""


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    up: tuple[str, ...]
    down: tuple[str, ...]


_V1_UP = (
    """CREATE TABLE conversations (
        tenant_id TEXT NOT NULL,
        channel TEXT NOT NULL,
        channel_account_id TEXT NOT NULL,
        conversation_id TEXT NOT NULL,
        customer_id TEXT NOT NULL,
        version INTEGER NOT NULL CHECK (version >= 0),
        human_owned INTEGER NOT NULL CHECK (human_owned IN (0, 1)),
        PRIMARY KEY (tenant_id, channel, channel_account_id, conversation_id, customer_id)
    ) STRICT""",
    f"""CREATE TABLE events (
        seq INTEGER PRIMARY KEY AUTOINCREMENT,
        tenant_id TEXT NOT NULL,
        channel TEXT NOT NULL,
        channel_account_id TEXT NOT NULL,
        conversation_id TEXT NOT NULL,
        customer_id TEXT NOT NULL,
        event_id TEXT NOT NULL,
        text TEXT NOT NULL,
        UNIQUE (tenant_id, channel, channel_account_id, conversation_id, event_id),
        FOREIGN KEY ({_KEY_COLUMNS}) REFERENCES conversations ({_KEY_COLUMNS})
    ) STRICT""",
    f"""CREATE TABLE drafts (
        draft_id TEXT PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        channel TEXT NOT NULL,
        channel_account_id TEXT NOT NULL,
        conversation_id TEXT NOT NULL,
        customer_id TEXT NOT NULL,
        content TEXT NOT NULL,
        conversation_version INTEGER NOT NULL CHECK (conversation_version >= 0),
        revision INTEGER NOT NULL CHECK (revision >= 1),
        state TEXT NOT NULL CHECK (state IN ({_DRAFT_STATES})),
        approval_json TEXT,
        provider_message_id TEXT,
        failure_reason TEXT,
        provenance_json TEXT,
        resolution_json TEXT,
        FOREIGN KEY ({_KEY_COLUMNS}) REFERENCES conversations ({_KEY_COLUMNS})
    ) STRICT""",
    f"CREATE INDEX drafts_by_conversation ON drafts ({_KEY_COLUMNS}, state)",
    "CREATE INDEX drafts_by_state ON drafts (state)",
    "CREATE TABLE settings (name TEXT PRIMARY KEY, value TEXT NOT NULL) STRICT",
)
_V1_DOWN = (
    "DROP TABLE settings",
    "DROP TABLE drafts",
    "DROP TABLE events",
    "DROP TABLE conversations",
)

_JOB_STATES = "'queued','leased','done','dead'"

# Expand only: a new table, no change to v1 tables. v1 code still refuses a newer file, so run the
# down-migration before opening a v2 file with it.
_V2_UP = (
    f"""CREATE TABLE jobs (
        job_id INTEGER PRIMARY KEY AUTOINCREMENT,
        tenant_id TEXT NOT NULL,
        channel TEXT NOT NULL,
        channel_account_id TEXT NOT NULL,
        conversation_id TEXT NOT NULL,
        customer_id TEXT NOT NULL,
        event_id TEXT NOT NULL,
        state TEXT NOT NULL CHECK (state IN ({_JOB_STATES})),
        attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
        lease_owner TEXT,
        lease_expires_ms INTEGER,
        last_error TEXT,
        UNIQUE (tenant_id, channel, channel_account_id, conversation_id, event_id),
        FOREIGN KEY ({_KEY_COLUMNS}) REFERENCES conversations ({_KEY_COLUMNS})
    ) STRICT""",
    "CREATE INDEX jobs_by_state ON jobs (state, job_id)",
)
_V2_DOWN = ("DROP TABLE jobs",)

_OUTBOX_STATES = "'queued','leased','sent','failed','held','cancelled'"

# Expand only. One entry per (draft, revision) is what stops a replayed approval from queueing a second send.
_V3_UP = (
    f"""CREATE TABLE outbox (
        outbox_id INTEGER PRIMARY KEY AUTOINCREMENT,
        draft_id TEXT NOT NULL REFERENCES drafts (draft_id),
        draft_revision INTEGER NOT NULL CHECK (draft_revision >= 1),
        state TEXT NOT NULL CHECK (state IN ({_OUTBOX_STATES})),
        attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
        lease_owner TEXT,
        lease_expires_ms INTEGER,
        note TEXT,
        UNIQUE (draft_id, draft_revision)
    ) STRICT""",
    "CREATE INDEX outbox_by_state ON outbox (state, outbox_id)",
)
_V3_DOWN = ("DROP TABLE outbox",)

MIGRATIONS: tuple[Migration, ...] = (
    Migration(1, "initial_workflow_schema", _V1_UP, _V1_DOWN),
    Migration(2, "inbox_job_queue", _V2_UP, _V2_DOWN),
    Migration(3, "outbox", _V3_UP, _V3_DOWN),
)
LATEST_VERSION = MIGRATIONS[-1].version

_LOG_TABLE = (
    "CREATE TABLE IF NOT EXISTS schema_migrations ("
    "version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL) STRICT"
)


def current_version(conn: sqlite3.Connection) -> int:
    row = conn.execute("PRAGMA user_version").fetchone()
    return int(row[0])


def _validate(migrations: Sequence[Migration]) -> None:
    versions = [m.version for m in migrations]
    if versions != list(range(1, len(versions) + 1)):
        raise MigrationError("migration versions must be consecutive integers starting at 1")


def migrate(
    conn: sqlite3.Connection,
    *,
    target: int | None = None,
    migrations: Sequence[Migration] = MIGRATIONS,
    allow_data_loss: bool = False,
) -> int:
    """Move the database to ``target`` (default: latest) and return the new version.

    The connection must be in autocommit mode (``isolation_level=None``, or
    ``autocommit=True`` on Python 3.12+) and not inside a transaction. Moving to a
    lower version requires ``allow_data_loss``.
    """
    _validate(migrations)
    latest = len(migrations)
    goal = latest if target is None else target
    if not 0 <= goal <= latest:
        raise MigrationError(f"target version {goal} is outside 0..{latest}")
    # Python 3.12+ also offers ``autocommit=True``, where ``isolation_level`` stays at its default.
    autocommit = conn.isolation_level is None or getattr(conn, "autocommit", None) is True
    if not autocommit or conn.in_transaction:
        raise MigrationError("connection must be in autocommit mode outside a transaction")
    # Foreign keys cannot be toggled inside a transaction, so set them first.
    conn.execute("PRAGMA foreign_keys = ON")
    version = current_version(conn)
    if version < 0:
        raise MigrationError(f"database schema version {version} is negative")
    if version > latest:
        raise SchemaTooNewError(f"database schema {version} is newer than supported {latest}")
    if version == goal:
        # Fast path: already there. Skipping BEGIN IMMEDIATE keeps opening a store from taking
        # the write lock, so it never waits behind (or stalls) another process's transaction.
        return version
    while True:
        conn.execute("BEGIN IMMEDIATE")
        try:
            version = current_version(conn)
            if version < 0:
                raise MigrationError(f"database schema version {version} is negative")
            if version > latest:
                raise SchemaTooNewError(f"database schema {version} is newer than supported {latest}")
            if version == goal:
                conn.execute("COMMIT")
                return version
            if version > goal and not allow_data_loss:
                raise MigrationError("moving to an older schema drops data; pass allow_data_loss=True")
            conn.execute(_LOG_TABLE)
            if version < goal:
                step = migrations[version]
                _run(conn, step.up)
                conn.execute(
                    "INSERT INTO schema_migrations (version, name, applied_at) "
                    "VALUES (?, ?, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))",
                    (step.version, step.name),
                )
                conn.execute(f"PRAGMA user_version = {step.version}")
            else:
                step = migrations[version - 1]
                _run(conn, step.down)
                conn.execute("DELETE FROM schema_migrations WHERE version = ?", (step.version,))
                conn.execute(f"PRAGMA user_version = {step.version - 1}")
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise


def _run(conn: sqlite3.Connection, statements: Sequence[str]) -> None:
    for statement in statements:
        try:
            conn.execute(statement)
        except sqlite3.Error as exc:
            raise MigrationError(f"migration statement failed: {exc}") from exc
