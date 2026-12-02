"""Boundary behavior: missing vs empty vs zero, explicit timeouts, UTC schema, no hidden configuration."""

import re
import sqlite3
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path

from x_advisor import (
    Advisor,
    ConversationKey,
    DeliveryOutcome,
    DraftState,
    InboundEvent,
    InMemoryAdvisor,
    PolicyViolation,
    Provenance,
    SendReceipt,
)
from x_advisor.domain import Conversation, Draft
from x_advisor.models import (
    DataClass,
    Deployment,
    DeploymentRegistry,
    RequestRequirements,
    rejection_reasons,
)
from x_advisor.providers import GenerationResult
from x_advisor.sqlite_store import SqliteStore

SRC = Path(__file__).resolve().parent.parent / "src" / "x_advisor"


def deployment(**overrides: object) -> Deployment:
    values: dict[str, object] = {
        "id": "d1",
        "provider": "mock",
        "model_id": "m",
        "transport": "local",
        "execution_location": "local",
        "enabled": True,
        "entitlement_status": "verified",
        "allowed_tenants": {"t"},
        "allowed_data_classes": {"public"},
    }
    values.update(overrides)
    return Deployment(**values)  # type: ignore[arg-type]


class MissingEmptyAndZeroTests(unittest.TestCase):
    def setUp(self) -> None:
        self.key = ConversationKey("tenant-a", "mock", "account-a", "chat-a", "customer-a")

    def test_priority_zero_is_a_real_value_and_none_or_bool_is_not(self) -> None:
        first = deployment(id="a", priority=0)
        second = deployment(id="b", priority=1)
        registry = DeploymentRegistry((second, first))
        requirements = RequestRequirements("t", DataClass.PUBLIC)
        self.assertEqual("a", registry.select(requirements).id)
        for bad in (None, True, -1, 1.5):
            with self.subTest(priority=bad), self.assertRaises(ValueError):
                deployment(priority=bad)

    def test_empty_allowed_sets_mean_nobody_not_everybody(self) -> None:
        nobody = deployment(allowed_tenants=set(), allowed_data_classes=set())
        reasons = rejection_reasons(nobody, RequestRequirements("t", DataClass.PUBLIC))
        self.assertIn("tenant_not_allowed", reasons)
        self.assertIn("data_class_not_allowed", reasons)
        with self.assertRaises(ValueError):
            deployment(allowed_tenants={"*"})

    def test_empty_string_is_not_a_provider_message_id(self) -> None:
        for bad in ("", "  ", None):
            with self.subTest(value=bad), self.assertRaises(ValueError):
                SendReceipt(bad)  # type: ignore[arg-type]
        advisor = InMemoryAdvisor()
        advisor.set_kill_switch(False)
        advisor.receive(InboundEvent(self.key, "e1", "hi"))
        draft = advisor.create_draft(self.key, "x", expected_conversation_version=1)
        advisor.approve(draft.draft_id, "op", expected_revision=1, expected_recipient=self.key)

        class Broken:
            def send(self, message):
                raise RuntimeError("timeout")

        advisor.send(draft.draft_id, Broken(), expected_recipient=self.key)
        for missing in (None, ""):
            with self.subTest(provider_message_id=missing), self.assertRaises(ValueError):
                advisor.resolve_delivery(
                    draft.draft_id,
                    outcome=DeliveryOutcome.SENT,
                    operator_id="op",
                    evidence="đã thấy trên kênh",
                    provider_message_id=missing,
                    expected_recipient=self.key,
                )
        self.assertEqual(DraftState.DELIVERY_UNKNOWN, advisor.get_draft(draft.draft_id).state)

    def test_provenance_distinguishes_unspecified_empty_from_none(self) -> None:
        self.assertEqual("", Provenance("t", "d", "m").prompt_version)
        with self.assertRaises(ValueError):
            Provenance("t", "d", "m", prompt_version=None)  # type: ignore[arg-type]

    def test_structured_output_none_and_empty_mapping_stay_different(self) -> None:
        self.assertIsNone(GenerationResult("d", "r", True).structured_output)
        empty = GenerationResult("d", "r", True, {})
        self.assertIsNotNone(empty.structured_output)
        self.assertEqual({}, dict(empty.structured_output))  # type: ignore[arg-type]

    def test_version_zero_conversation_is_present_not_missing(self) -> None:
        with tempfile.TemporaryDirectory() as directory, SqliteStore(Path(directory) / "z.sqlite3") as store:
            store.put_conversation(Conversation(self.key, version=0))
            loaded = store.get_conversation(self.key)
            self.assertIsNotNone(loaded)
            self.assertEqual(0, loaded.version)  # type: ignore[union-attr]
            advisor = Advisor(store)
            self.assertEqual(0, advisor.get_conversation(self.key).version)
            with self.assertRaisesRegex(PolicyViolation, "stale_conversation"):
                advisor.create_draft(self.key, "x", expected_conversation_version=1)
            self.assertEqual(
                DraftState.DRAFT,
                advisor.create_draft(self.key, "x", expected_conversation_version=0).state,
            )

    def test_store_keeps_none_empty_and_text_distinct_for_optional_draft_fields(self) -> None:
        base = Draft("d", self.key, "nội dung", 0)
        cases = [
            {},
            {"provider_message_id": "", "failure_reason": ""},
            {"provider_message_id": "m-1", "failure_reason": "lý do"},
        ]
        with tempfile.TemporaryDirectory() as directory, SqliteStore(Path(directory) / "o.sqlite3") as store:
            store.put_conversation(Conversation(self.key))
            for index, extra in enumerate(cases):
                with self.subTest(extra=extra):
                    draft = replace(base, draft_id=f"d{index}", **extra)
                    store.put_draft(draft)
                    self.assertEqual(draft, store.get_draft(f"d{index}"))


class ExplicitTimeoutTests(unittest.TestCase):
    def test_a_locked_database_fails_within_the_configured_timeout(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "busy.sqlite3"
            SqliteStore(path).close()
            holder = sqlite3.connect(path, isolation_level=None)
            holder.execute("BEGIN IMMEDIATE")
            try:
                with SqliteStore(path, busy_timeout_seconds=0.2) as store:
                    started = time.monotonic()
                    with self.assertRaisesRegex(sqlite3.OperationalError, "locked"), store.transaction():
                        self.fail("the transaction must not start while another connection holds the lock")
                    self.assertLess(time.monotonic() - started, 3.0)
            finally:
                holder.execute("ROLLBACK")
                holder.close()


class SchemaAndSourceTests(unittest.TestCase):
    def test_schema_has_no_floating_point_columns_and_logs_utc_timestamps(self) -> None:
        with tempfile.TemporaryDirectory() as directory, SqliteStore(Path(directory) / "s.sqlite3") as store:
            sql = " ".join(
                row[0] for row in store._conn.execute("SELECT sql FROM sqlite_master WHERE sql IS NOT NULL")
            )
            self.assertNotRegex(sql.upper(), r"\b(FLOAT|REAL|DOUBLE|NUMERIC|DECIMAL)\b")
            stamps = [row[0] for row in store._conn.execute("SELECT applied_at FROM schema_migrations")]
        self.assertTrue(stamps)
        for stamp in stamps:
            self.assertRegex(stamp, r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$")

    def test_source_has_no_naive_clock_environment_reads_or_embedded_urls(self) -> None:
        sources = {path.name: path.read_text(encoding="utf-8") for path in SRC.glob("*.py")}
        self.assertGreater(len(sources), 8)
        for name, text in sources.items():
            with self.subTest(file=name):
                self.assertNotRegex(text, r"datetime\.(now|utcnow|today)\(")
                self.assertNotIn("os.environ", text)
                self.assertNotIn("getenv", text)
                self.assertNotRegex(text, r"https?://")

    def test_cli_accepts_no_secret_on_the_command_line(self) -> None:
        text = (SRC / "__main__.py").read_text(encoding="utf-8")
        flags = re.findall(r'add_argument\(\s*"(--[a-z-]+)"', text)
        self.assertEqual({"--version", "--config", "--db", "--pipeline"}, set(flags))
        for flag in flags:
            self.assertNotRegex(flag, r"password|secret|token|key")


if __name__ == "__main__":
    unittest.main()
