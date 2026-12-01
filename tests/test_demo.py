import contextlib
import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from x_advisor import Advisor, ConversationKey, InboundEvent
from x_advisor.__main__ import main, run_demo
from x_advisor.sqlite_store import SqliteStore


class DemoTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = Path(directory.name) / "demo.sqlite3"

    def kill_switch_value(self) -> str:
        with contextlib.closing(sqlite3.connect(self.db)) as conn:
            return conn.execute("SELECT value FROM settings WHERE name = 'kill_switch'").fetchone()[0]

    def test_memory_demo_is_unchanged_in_shape(self) -> None:
        result = run_demo()
        self.assertEqual("memory", result["storage"])
        self.assertEqual("sent", result["state"])
        self.assertTrue(result["duplicate_event_ignored"])
        self.assertEqual(0, result["external_messages_sent"])

    def test_sqlite_demo_runs_repeatedly_and_leaves_dispatch_paused(self) -> None:
        first = run_demo(db_path=self.db)
        second = run_demo(db_path=self.db)
        self.assertEqual("sqlite", first["storage"])
        self.assertEqual(["sent", "sent"], [first["state"], second["state"]])
        self.assertEqual("1", self.kill_switch_value())
        with SqliteStore(self.db) as store:
            self.assertEqual(frozenset({"demo"}), store.tenant_ids())

    def test_sqlite_demo_refuses_a_database_with_other_tenants(self) -> None:
        with SqliteStore(self.db) as store:
            Advisor(store).receive(
                InboundEvent(ConversationKey("customer-tenant", "zalo", "a", "c", "u"), "e1", "hi"),
            )
        with self.assertRaisesRegex(ValueError, "non-demo tenants"):
            run_demo(db_path=self.db)
        with SqliteStore(self.db) as store:
            self.assertEqual(frozenset({"customer-tenant"}), store.tenant_ids())

    def test_sqlite_demo_leaves_a_foreign_database_untouched(self) -> None:
        with contextlib.closing(sqlite3.connect(self.db)) as conn:
            conn.execute("CREATE TABLE invoices (id INTEGER PRIMARY KEY)")
        with self.assertRaisesRegex(RuntimeError, "other tables"):
            run_demo(db_path=self.db)
        with contextlib.closing(sqlite3.connect(self.db)) as conn:
            names = {row[0] for row in conn.execute("SELECT name FROM sqlite_master")}
            self.assertEqual({"invoices"}, names)
            self.assertEqual(0, conn.execute("PRAGMA user_version").fetchone()[0])

    def test_cli_db_option_and_error_exit(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(0, main(["demo", "--db", str(self.db)]))
        self.assertEqual("sqlite", json.loads(out.getvalue())["storage"])
        bad = self.db.parent / "not-a-database.sqlite3"
        bad.write_bytes(b"this is not a sqlite database" * 100)
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as raised:
            main(["demo", "--db", str(bad)])
        self.assertEqual(2, raised.exception.code)
        # One readable line: no traceback, no internal path, no SQL.
        message = err.getvalue()
        self.assertEqual(1, len(message.strip().splitlines()), message)
        self.assertNotRegex(message, r"Traceback|File \"|SELECT |INSERT |/home/|/tmp/")

    def test_cli_unknown_config_file_is_a_clean_error(self) -> None:
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as raised:
            main(["demo", "--config", str(self.db.parent / "missing.json")])
        self.assertEqual(2, raised.exception.code)
        self.assertEqual(1, len(err.getvalue().strip().splitlines()))
        self.assertNotIn("Traceback", err.getvalue())


if __name__ == "__main__":
    unittest.main()
