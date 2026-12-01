"""Hàng rào cho AUD-DATA-002, AUD-DATA-003, AUD-CODE-010."""

import re
import sqlite3
import sys
import unittest

from x_advisor.domain import DraftState, require_clean_text
from x_advisor.migrations import MIGRATIONS, MigrationError, migrate


class DraftStateCheckTests(unittest.TestCase):
    def test_sql_check_matches_enum(self):
        sql = "\n".join(m.sql if hasattr(m, "sql") else str(m) for m in MIGRATIONS)
        conn = sqlite3.connect(":memory:", isolation_level=None)
        self.addCleanup(conn.close)
        migrate(conn)
        ddl = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'drafts'").fetchone()[0]
        listed = re.search(r"state IN \(([^)]*)\)", ddl or sql)
        self.assertIsNotNone(listed)
        states = set(re.findall(r"'([a-z_]+)'", listed.group(1)))
        self.assertEqual({s.value for s in DraftState}, states)


class AutocommitTests(unittest.TestCase):
    def test_default_connection_is_rejected_with_clear_message(self):
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        with self.assertRaisesRegex(MigrationError, "autocommit"):
            migrate(conn)

    @unittest.skipIf(sys.version_info < (3, 12), "sqlite3 autocommit attribute needs Python 3.12")
    def test_autocommit_true_connection_is_accepted(self):
        conn = sqlite3.connect(":memory:", autocommit=True)
        self.addCleanup(conn.close)
        self.assertGreaterEqual(migrate(conn), 1)


class CleanTextTests(unittest.TestCase):
    def test_only_combining_marks_or_vs16_is_blank(self):
        for value in ("́", "️", " ́​", "⃣"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                require_clean_text(value, "content")

    def test_real_text_with_marks_is_accepted(self):
        require_clean_text("é", "content")
        require_clean_text("❤️", "content")


if __name__ == "__main__":
    unittest.main()
