"""Hàng rào cho AUD-CODE-012/013/015/025/027/029/032, AUD-DATA-006/007 và AUD-ARCH-001."""

import ast
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import x_advisor
from x_advisor import (
    Advisor,
    ConversationKey,
    InboundEvent,
    InMemoryStore,
    OpsLog,
    SendReceipt,
    SqliteStore,
    Validator,
    backup_database,
    restore_database,
)
from x_advisor.contracts import PolicyDecision, ProposedAction, ReplyProposal
from x_advisor.domain import normalize_text, require_clean_text
from x_advisor.eval import CaseOutcome, EvalCase, EvalSet, evaluate, evaluate_set
from x_advisor.knowledge import KnowledgeBase
from x_advisor.migrations import MigrationError, migrate
from x_advisor.review_console import Operator

KEY = ConversationKey("tenant-a", "mock", "account-a", "chat-1", "user-1")


class CleanTextTests(unittest.TestCase):
    def test_control_characters_are_refused_but_tab_and_line_breaks_are_text(self) -> None:
        for bad in ("a\x07b", "a\x1bb", "a\x7fb"):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "control"):
                require_clean_text(bad, "content")
        require_clean_text("dòng 1\r\ndòng 2\tcột", "content")

    def test_blank_looking_fillers_alone_are_blank_but_fine_inside_text(self) -> None:
        for blank in ("ㅤ", "⠀", "ᅟᅠ", "ﾠ ⠀"):
            with self.subTest(blank=blank), self.assertRaises(ValueError):
                require_clean_text(blank, "content")
        require_clean_text("aㅤb", "content")

    def test_a_lone_surrogate_is_refused_in_a_receipt_and_an_event(self) -> None:
        with self.assertRaisesRegex(ValueError, "surrogate"):
            SendReceipt("msg-\ud800")
        with self.assertRaisesRegex(ValueError, "surrogate"):
            InboundEvent(KEY, "m-\ud800", "xin chào")
        with self.assertRaisesRegex(ValueError, "surrogate"):
            InboundEvent(KEY, "m1", "xin \udfff chào")


class LineEndingTests(unittest.TestCase):
    def test_crlf_and_cr_become_lf(self) -> None:
        self.assertEqual("a\nb\nc\nd", normalize_text("a\r\nb\rc\nd"))

    def test_a_draft_written_with_crlf_is_stored_with_lf_so_a_browser_can_approve_it(self) -> None:
        advisor = Advisor(InMemoryStore(), id_factory=lambda: "draft-1")
        advisor.receive(InboundEvent(KEY, "m1", "Chào shop"))
        version = advisor.get_conversation(KEY).version
        draft = advisor.create_draft(KEY, "Dòng 1\r\nDòng 2", expected_conversation_version=version)
        self.assertEqual("Dòng 1\nDòng 2", draft.content)
        revised = advisor.revise_draft("draft-1", "A\r\nB", expected_revision=1, expected_recipient=KEY)
        self.assertEqual("A\nB", revised.content)


class SchemaCheckTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: [p.unlink() for p in self.directory.iterdir()] and self.directory.rmdir())

    def test_views_with_the_expected_names_do_not_pass_for_tables(self) -> None:
        path = self.directory / "foreign.sqlite3"
        raw = sqlite3.connect(path, isolation_level=None)
        raw.execute("CREATE TABLE schema_migrations (version INTEGER, name TEXT, applied_at TEXT)")
        for name in ("conversations", "events", "drafts", "settings"):
            raw.execute(f"CREATE VIEW {name} AS SELECT 1 AS x")
        raw.execute("PRAGMA user_version = 1")
        mode_before = raw.execute("PRAGMA journal_mode").fetchone()[0]
        raw.close()
        with self.assertRaises(MigrationError):
            SqliteStore(path)
        raw = sqlite3.connect(path)
        self.addCleanup(raw.close)
        self.assertEqual(mode_before, raw.execute("PRAGMA journal_mode").fetchone()[0])

    def test_a_negative_user_version_is_refused_by_migrate(self) -> None:
        conn = sqlite3.connect(":memory:", isolation_level=None)
        self.addCleanup(conn.close)
        conn.execute("PRAGMA user_version = -1")
        with self.assertRaisesRegex(MigrationError, "negative"):
            migrate(conn)
        self.assertEqual([], conn.execute("SELECT name FROM sqlite_master").fetchall())


class EvalRobustnessTests(unittest.TestCase):
    CASE = EvalCase("c1", "conv-1", "tenant-a", "faq", "Giờ mở cửa?", PolicyDecision.REQUIRE_APPROVAL)

    def test_a_runner_returning_the_wrong_type_is_labelled_not_fatal(self) -> None:
        report = evaluate([self.CASE], lambda case: "not an outcome")  # type: ignore[arg-type,return-value]
        self.assertEqual({"runner_error": 1}, dict(report.by_error))
        self.assertEqual(0, report.passed)

    def test_an_empty_holdout_reports_zero_of_zero(self) -> None:
        reports = evaluate_set(
            EvalSet((self.CASE,), ()), lambda case: CaseOutcome(PolicyDecision.REQUIRE_APPROVAL, "x", "d", 0)
        )
        self.assertEqual((1, 1), (reports["dev"].total, reports["dev"].passed))
        self.assertEqual(
            (0, 0, 0),
            (reports["holdout"].total, reports["holdout"].passed, reports["holdout"].pass_basis_points),
        )
        self.assertIn("0/0", reports["holdout"].render())


class OpsLogNameTests(unittest.TestCase):
    def test_identifiers_are_loggable_and_credentials_are_not(self) -> None:
        log = OpsLog()
        log.record("x", at_ms=0, idempotency_key="k1", session_id="s1")
        for name in ("passphrase", "otp", "pin", "jwt", "user_pin", "api_key", "session_token", "key"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "secret"):
                log.record("x", at_ms=0, **{name: "v"})


class RestoreCleanupTests(unittest.TestCase):
    def test_a_failed_cleanup_after_the_swap_does_not_report_a_failed_restore(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            directory = Path(raw)
            live = directory / "live.sqlite3"
            store = SqliteStore(live)
            Advisor(store).receive(InboundEvent(KEY, "m1", "Giờ mở cửa?"))
            store.close()
            backup = directory / "backup.sqlite3"
            backup_database(live, backup)
            Path(f"{live}-wal").write_bytes(b"stale")  # a leftover log that gets parked as .replaced
            real_unlink = Path.unlink

            def flaky(self: Path, missing_ok: bool = False) -> None:
                if self.name.endswith(".replaced"):
                    raise OSError("cleanup failed")
                real_unlink(self, missing_ok=missing_ok)

            with mock.patch.object(Path, "unlink", flaky):
                restore_database(backup, live, replace=True)  # must not raise: the swap already happened
            with SqliteStore(live) as restored:
                self.assertEqual("Giờ mở cửa?", Advisor(restored).get_conversation(KEY).events[0].text)
            self.assertTrue(os.path.exists(f"{live}-wal.replaced"))


class ReplyPaymentTopicTests(unittest.TestCase):
    def test_a_reply_asking_for_a_transfer_goes_to_a_person_even_if_the_customer_did_not_say_so(self) -> None:
        validator = Validator(KnowledgeBase())

        def proposal(content: str) -> ReplyProposal:
            return ReplyProposal(1, content, "faq", (), ProposedAction.REPLY)

        verdict = validator.validate(
            "tenant-a", "Áo còn hàng không?", proposal("Bạn vui lòng chuyển khoản để giữ hàng."), now_ms=0
        )
        self.assertIs(PolicyDecision.HANDOFF, verdict.decision)
        self.assertIn("reply_topic:payment", verdict.reasons)
        clean = validator.validate("tenant-a", "Áo còn hàng không?", proposal("Áo còn hàng."), now_ms=0)
        self.assertNotIn("reply_topic:payment", clean.reasons)


class OperatorScopeTests(unittest.TestCase):
    def test_a_generator_scope_is_kept_not_emptied(self) -> None:
        operator = Operator("op-1", (t for t in ("tenant-a", "tenant-b")))  # type: ignore[arg-type]
        self.assertEqual(frozenset({"tenant-a", "tenant-b"}), operator.tenant_ids)

    def test_an_empty_generator_is_still_refused(self) -> None:
        with self.assertRaises(ValueError):
            Operator("op-1", (t for t in ()))  # type: ignore[arg-type]


# AUD-ARCH-001: every import edge between modules is listed. A new edge fails this test, so the
# reviewer sees a boundary change and updates the table on purpose.
ALLOWED_IMPORTS = {
    "__init__": {
        "contracts",
        "domain",
        "eval",
        "jobs",
        "knowledge",
        "migrations",
        "ops",
        "outbox",
        "pipeline",
        "policy",
        "router",
        "sqlite_store",
        "store",
        "validator",
        "workflow",
    },
    "__main__": {
        "domain",
        "knowledge",
        "mock_channel",
        "models",
        "ops",
        "pipeline",
        "policy",
        "providers",
        "router",
        "sqlite_store",
        "validator",
        "webhook",
        "workflow",
    },
    "contracts": {"domain", "providers"},
    "domain": set(),
    "eval": {"contracts", "domain", "ops", "router"},
    "jobs": {"domain"},
    "knowledge": {"domain"},
    "migrations": set(),
    "mock_channel": {"contracts", "domain"},
    "models": set(),
    "ops": {"domain", "migrations", "sqlite_store", "workflow"},
    "outbox": {"domain"},
    "pipeline": {
        "contracts",
        "domain",
        "eval",
        "jobs",
        "knowledge",
        "models",
        "ops",
        "policy",
        "providers",
        "router",
        "validator",
        "workflow",
    },
    "policy": {"domain"},
    "providers": {"models"},
    "review_console": {"domain", "ops", "outbox", "policy", "webhook", "workflow"},
    "router": {"contracts", "domain", "models", "providers"},
    "sqlite_store": {"domain", "jobs", "migrations", "outbox", "store"},
    "store": {"domain", "jobs", "outbox"},
    "validator": {"contracts", "domain", "knowledge"},
    "webhook": {"contracts", "workflow"},
    "workflow": {"domain", "jobs", "knowledge", "outbox", "policy", "store"},
}


def internal_imports(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom) and node.level == 1:
            if node.module:
                found.add(node.module.split(".")[0])
            else:
                found |= {alias.name for alias in node.names}
    return found


class ImportBoundaryTests(unittest.TestCase):
    SOURCE = Path(x_advisor.__file__).parent

    def test_no_module_gains_an_import_edge_without_updating_the_table(self) -> None:
        actual = {path.stem: internal_imports(path) for path in self.SOURCE.glob("*.py")}
        self.assertEqual(ALLOWED_IMPORTS, actual)

    def test_channel_model_and_policy_layers_do_not_reach_into_the_workflow_or_the_network_edge(self) -> None:
        # Connectors, provider adapters and business policy stay separate (AGENTS.md section 9).
        forbidden = {"workflow", "store", "sqlite_store", "webhook", "review_console", "pipeline", "ops"}
        for module in (
            "contracts",
            "providers",
            "router",
            "models",
            "policy",
            "validator",
            "knowledge",
            "mock_channel",
        ):
            with self.subTest(module=module):
                self.assertFalse(ALLOWED_IMPORTS[module] & forbidden)

    def test_the_workflow_never_imports_a_model_a_connector_or_an_http_server(self) -> None:
        self.assertFalse(
            ALLOWED_IMPORTS["workflow"]
            & {"router", "providers", "contracts", "webhook", "review_console", "pipeline", "ops"}
        )


if __name__ == "__main__":
    unittest.main()
