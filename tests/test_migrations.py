import sqlite3
import unittest
from dataclasses import replace

from x_advisor.migrations import (
    LATEST_VERSION,
    MIGRATIONS,
    Migration,
    MigrationError,
    SchemaTooNewError,
    current_version,
    migrate,
)


def connect() -> sqlite3.Connection:
    return sqlite3.connect(":memory:", isolation_level=None)


def tables(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    return {row[0] for row in rows} - {"sqlite_sequence"}


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.conn = connect()
        self.addCleanup(self.conn.close)

    def test_empty_database_migrates_to_latest(self):
        self.assertEqual(0, current_version(self.conn))
        self.assertEqual(LATEST_VERSION, migrate(self.conn))
        self.assertEqual(LATEST_VERSION, current_version(self.conn))
        self.assertEqual(
            {"conversations", "events", "drafts", "settings", "jobs", "outbox", "schema_migrations"},
            tables(self.conn),
        )
        logged = self.conn.execute("SELECT version, name FROM schema_migrations").fetchall()
        self.assertEqual([(m.version, m.name) for m in MIGRATIONS], logged)

    def test_the_job_queue_migration_only_adds_a_table_and_keeps_workflow_data(self):
        migrate(self.conn, target=1)
        self.conn.execute(
            "INSERT INTO conversations VALUES ('t', 'c', 'a', 'chat', 'cust', 3, 0)",
        )
        self.conn.execute(
            "INSERT INTO events (tenant_id, channel, channel_account_id, conversation_id, customer_id, "
            "event_id, text) VALUES ('t', 'c', 'a', 'chat', 'cust', 'e1', 'xin chào')",
        )
        self.assertNotIn("jobs", tables(self.conn))
        self.assertEqual(2, migrate(self.conn, target=2))
        self.assertIn("jobs", tables(self.conn))
        self.assertEqual(1, self.conn.execute("SELECT COUNT(*) FROM events").fetchone()[0])
        self.assertEqual(0, self.conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0])
        # Going back is the documented development-only path and removes just the new table.
        self.assertEqual(1, migrate(self.conn, target=1, allow_data_loss=True))
        self.assertNotIn("jobs", tables(self.conn))
        self.assertEqual(1, self.conn.execute("SELECT COUNT(*) FROM events").fetchone()[0])

    def test_migrating_again_changes_nothing(self):
        migrate(self.conn)
        before = self.conn.execute("SELECT * FROM schema_migrations").fetchall()
        self.assertEqual(LATEST_VERSION, migrate(self.conn))
        self.assertEqual(before, self.conn.execute("SELECT * FROM schema_migrations").fetchall())

    def test_already_current_database_is_not_locked_for_writing(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "current.sqlite3"
            first = sqlite3.connect(path, isolation_level=None)
            self.addCleanup(first.close)
            migrate(first)
            first.execute("BEGIN IMMEDIATE")  # another process holds the write lock
            second = sqlite3.connect(path, isolation_level=None, timeout=0.05)
            self.addCleanup(second.close)
            self.assertEqual(LATEST_VERSION, migrate(second))  # must not wait for or fail on the lock
            first.execute("ROLLBACK")

    def test_database_newer_than_code_is_refused_and_untouched(self):
        self.conn.execute(f"PRAGMA user_version = {LATEST_VERSION + 1}")
        with self.assertRaises(SchemaTooNewError):
            migrate(self.conn)
        self.assertEqual(LATEST_VERSION + 1, current_version(self.conn))
        self.assertEqual(set(), tables(self.conn))

    def test_downgrade_requires_explicit_data_loss_consent(self):
        migrate(self.conn)
        with self.assertRaisesRegex(MigrationError, "allow_data_loss"):
            migrate(self.conn, target=0)
        self.assertEqual(LATEST_VERSION, current_version(self.conn))
        self.assertEqual(0, migrate(self.conn, target=0, allow_data_loss=True))
        self.assertEqual({"schema_migrations"}, tables(self.conn))
        self.assertEqual([], self.conn.execute("SELECT * FROM schema_migrations").fetchall())

    def test_round_trip_upgrade_downgrade_upgrade(self):
        migrate(self.conn)
        migrate(self.conn, target=0, allow_data_loss=True)
        self.assertEqual(LATEST_VERSION, migrate(self.conn))
        self.assertIn("drafts", tables(self.conn))

    def test_failed_step_rolls_back_schema_and_version(self):
        broken = (
            MIGRATIONS[0],
            Migration(2, "broken", ("CREATE TABLE ok_table (x TEXT) STRICT", "NOT VALID SQL"), ()),
        )
        migrate(self.conn, migrations=broken[:1])
        with self.assertRaises(MigrationError):
            migrate(self.conn, migrations=broken)
        self.assertEqual(1, current_version(self.conn))
        self.assertNotIn("ok_table", tables(self.conn))
        self.assertEqual([(1,)], self.conn.execute("SELECT version FROM schema_migrations").fetchall())
        self.assertFalse(self.conn.in_transaction)

    def test_invalid_targets_and_connection_modes_are_rejected(self):
        with self.assertRaises(MigrationError):
            migrate(self.conn, target=LATEST_VERSION + 1)
        with self.assertRaises(MigrationError):
            migrate(self.conn, target=-1)
        with self.assertRaises(MigrationError):
            migrate(self.conn, migrations=(replace(MIGRATIONS[0], version=2),))
        manual = sqlite3.connect(":memory:")
        self.addCleanup(manual.close)
        with self.assertRaises(MigrationError):
            migrate(manual)

    def test_schema_enforces_state_ownership_and_foreign_keys(self):
        migrate(self.conn)
        key = ("t", "c", "a", "conv", "u")
        self.conn.execute("INSERT INTO conversations VALUES (?, ?, ?, ?, ?, 0, 0)", key)
        insert_draft = (
            "INSERT INTO drafts (draft_id, tenant_id, channel, channel_account_id, conversation_id, "
            "customer_id, content, conversation_version, revision, state) "
            "VALUES (?, ?, ?, ?, ?, ?, 'x', 0, 1, ?)"
        )
        self.conn.execute(insert_draft, ("d1", *key, "draft"))
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute(insert_draft, ("d2", *key, "bogus"))
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute(insert_draft, ("d3", "other", *key[1:], "draft"))
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("INSERT INTO conversations VALUES ('t', 'c', 'a', 'x', 'u', 0, 2)")
        event = (
            "INSERT INTO events (tenant_id, channel, channel_account_id, conversation_id, "
            "customer_id, event_id, text) VALUES (?, ?, ?, ?, ?, 'e1', 'hi')"
        )
        self.conn.execute(event, key)
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute(event, key)


if __name__ == "__main__":
    unittest.main()
