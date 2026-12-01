"""NFC normalization at the boundary and UTF-8 round trips (blueprint BASE-DATA-001, BASE-DATA-002)."""

import tempfile
import unicodedata
import unittest
from pathlib import Path

from x_advisor import (
    Advisor,
    ConversationKey,
    DeliveryOutcome,
    EventConflictError,
    InboundEvent,
    InMemoryAdvisor,
    SendReceipt,
)
from x_advisor.domain import content_digest, normalize_text
from x_advisor.sqlite_store import SqliteStore

NFC = "Tiếng Việt: Nguyễn Thị Hương, đường Lê Lợi — 100% ✓ 🇻🇳"
NFD = unicodedata.normalize("NFD", NFC)


class CapturingSender:
    def __init__(self) -> None:
        self.messages: list[str] = []

    def send(self, message):
        self.messages.append(message.content)
        return SendReceipt("m-1")


class NormalizationTests(unittest.TestCase):
    def test_the_two_spellings_really_differ_before_normalization(self) -> None:
        self.assertNotEqual(NFC, NFD)
        self.assertEqual(NFC, normalize_text(NFD))
        self.assertEqual(NFC, normalize_text(NFC))  # idempotent

    def test_only_nfc_is_applied_compatibility_characters_are_kept(self) -> None:
        text = "ﬁle ① ｆｕｌｌ"  # ligature, circled digit, fullwidth letters: NFKC would rewrite these
        self.assertEqual(text, normalize_text(text))


class BoundaryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.key = ConversationKey("tenant-a", "mock", "account-a", "chat-a", "customer-a")

    def test_inbound_text_is_stored_as_nfc(self) -> None:
        self.assertEqual(NFC, InboundEvent(self.key, "e1", NFD).text)

    def test_replay_in_the_other_spelling_is_a_duplicate_not_a_conflict(self) -> None:
        advisor = InMemoryAdvisor()
        self.assertTrue(advisor.receive(InboundEvent(self.key, "e1", NFC)))
        self.assertFalse(advisor.receive(InboundEvent(self.key, "e1", NFD)))
        self.assertEqual(1, advisor.get_conversation(self.key).version)
        with self.assertRaises(EventConflictError):
            advisor.receive(InboundEvent(self.key, "e1", NFC + " khác"))

    def test_blank_text_is_still_rejected_and_lone_combining_marks_are_kept(self) -> None:
        for blank in ("", "   ", "\n\t"):
            with self.subTest(blank=blank), self.assertRaises(ValueError):
                InboundEvent(self.key, "e1", blank)
        self.assertEqual("́", InboundEvent(self.key, "e2", "́").text)

    def test_draft_content_is_normalized_before_it_is_approved_and_sent_exactly(self) -> None:
        advisor = InMemoryAdvisor()
        advisor.set_kill_switch(False)
        advisor.receive(InboundEvent(self.key, "e1", NFD))
        draft = advisor.create_draft(self.key, NFD, expected_conversation_version=1)
        self.assertEqual(NFC, draft.content)
        approved = advisor.approve(
            draft.draft_id,
            "operator-a",
            expected_revision=1,
            expected_recipient=self.key,
        )
        self.assertEqual(content_digest(NFC), approved.approval.content_sha256)
        sender = CapturingSender()
        advisor.send(draft.draft_id, sender, expected_recipient=self.key)
        self.assertEqual([NFC], sender.messages)

    def test_revision_and_operator_evidence_are_normalized_too(self) -> None:
        advisor = InMemoryAdvisor()
        advisor.set_kill_switch(False)
        advisor.receive(InboundEvent(self.key, "e1", "xin chào"))
        draft = advisor.create_draft(self.key, "bản đầu", expected_conversation_version=1)
        revised = advisor.revise_draft(draft.draft_id, NFD, expected_revision=1)
        self.assertEqual(NFC, revised.content)
        advisor.approve(draft.draft_id, "operator-a", expected_revision=2, expected_recipient=self.key)

        class Broken:
            def send(self, message):
                raise RuntimeError("timeout")

        advisor.send(draft.draft_id, Broken(), expected_recipient=self.key)
        resolved = advisor.resolve_delivery(
            draft.draft_id,
            outcome=DeliveryOutcome.NOT_SENT,
            operator_id="operator-a",
            evidence=NFD,
        )
        self.assertEqual(NFC, resolved.resolution.evidence)

    def test_identifiers_are_compared_exactly_and_are_not_normalized(self) -> None:
        composed = ConversationKey("t", "c", "a", "chat-é", "u")
        decomposed = ConversationKey("t", "c", "a", unicodedata.normalize("NFD", "chat-é"), "u")
        self.assertNotEqual(composed, decomposed)

    def test_sqlite_round_trip_keeps_vietnamese_text_exactly_and_dedupes_across_spellings(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "unicode.sqlite3"
            with SqliteStore(path) as store:
                advisor = Advisor(store, id_factory=lambda: "draft-1")
                advisor.receive(InboundEvent(self.key, "e1", NFD))
                advisor.create_draft(self.key, NFD, expected_conversation_version=1)
            with SqliteStore(path) as store:
                advisor = Advisor(store)
                conversation = advisor.get_conversation(self.key)
                self.assertEqual([NFC], [event.text for event in conversation.events])
                self.assertEqual(NFC, advisor.get_draft("draft-1").content)
                self.assertFalse(advisor.receive(InboundEvent(self.key, "e1", NFD)))
                self.assertEqual(1, advisor.get_conversation(self.key).version)


if __name__ == "__main__":
    unittest.main()
