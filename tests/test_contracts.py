"""Contracts for channels, model adapters and reply proposals (ROADMAP P0 02)."""

import unittest

from x_advisor import ConversationKey, InboundEvent, OutboundMessage, SendReceipt
from x_advisor.contracts import (
    SCHEMA_VERSION,
    Capabilities,
    ChannelPort,
    ContractError,
    HealthStatus,
    ModelAdapter,
    PolicyDecision,
    ProposedAction,
    ReplyProposal,
    decide_policy,
)
from x_advisor.models import DataClass, RequestRequirements
from x_advisor.providers import GenerationRequest, GenerationResult


def proposal_data(**overrides: object) -> dict[str, object]:
    data: dict[str, object] = {
        "schema_version": SCHEMA_VERSION,
        "content": "Cửa hàng mở cửa 08:00–17:00.",
        "intent": "opening_hours",
        "source_refs": ["faq:hours@3"],
        "product_refs": [],
        "missing_fields": [],
        "risk_flags": [],
        "proposed_action": "reply",
    }
    data.update(overrides)
    return data


class ReplyProposalParsingTests(unittest.TestCase):
    def test_valid_mapping_becomes_an_immutable_proposal(self) -> None:
        parsed = ReplyProposal.from_mapping(proposal_data())
        self.assertEqual(SCHEMA_VERSION, parsed.schema_version)
        self.assertEqual(("faq:hours@3",), parsed.source_refs)
        self.assertIs(ProposedAction.REPLY, parsed.proposed_action)
        with self.assertRaises(AttributeError):
            parsed.content = "x"  # type: ignore[misc]

    def test_unknown_or_missing_schema_version_is_rejected(self) -> None:
        for version in (SCHEMA_VERSION + 1, 0, "1", True, None):
            with self.subTest(version=version), self.assertRaisesRegex(ContractError, "schema_version"):
                ReplyProposal.from_mapping(proposal_data(schema_version=version))
        data = proposal_data()
        del data["schema_version"]
        with self.assertRaisesRegex(ContractError, "schema_version"):
            ReplyProposal.from_mapping(data)

    def test_missing_wrong_typed_and_unknown_fields_are_rejected(self) -> None:
        for field in ("content", "intent", "source_refs", "proposed_action"):
            data = proposal_data()
            del data[field]
            with self.subTest(missing=field), self.assertRaisesRegex(ContractError, field):
                ReplyProposal.from_mapping(data)
        with self.assertRaisesRegex(ContractError, "source_refs"):
            ReplyProposal.from_mapping(proposal_data(source_refs="faq:hours@3"))
        with self.assertRaisesRegex(ContractError, "source_refs"):
            ReplyProposal.from_mapping(proposal_data(source_refs=["ok", 3]))
        with self.assertRaisesRegex(ContractError, "proposed_action"):
            ReplyProposal.from_mapping(proposal_data(proposed_action="wire_money"))
        with self.assertRaisesRegex(ContractError, "unknown"):
            ReplyProposal.from_mapping(proposal_data(tool_calls=[]))

    def test_content_must_be_clean_text_and_is_normalized(self) -> None:
        for bad in ("", "   ", "a\x00b", "​"):
            with self.subTest(bad=bad), self.assertRaisesRegex(ContractError, "content"):
                ReplyProposal.from_mapping(proposal_data(content=bad))
        nfd = "Tiếng"
        parsed = ReplyProposal.from_mapping(proposal_data(content=nfd))
        self.assertEqual(parsed.content, "Tiế" + "ng")

    def test_non_mapping_input_is_rejected(self) -> None:
        for bad in (None, [], "json", 3):
            with self.subTest(bad=bad), self.assertRaisesRegex(ContractError, "mapping"):
                ReplyProposal.from_mapping(bad)  # type: ignore[arg-type]

    def test_a_policy_decision_claimed_by_the_model_is_ignored_and_recorded(self) -> None:
        parsed = ReplyProposal.from_mapping(proposal_data(policy_decision="send"))
        self.assertEqual(("policy_decision",), parsed.ignored_fields)
        self.assertIs(PolicyDecision.REQUIRE_APPROVAL, decide_policy(parsed))


class PolicyDecisionTests(unittest.TestCase):
    def parse(self, **overrides: object) -> ReplyProposal:
        return ReplyProposal.from_mapping(proposal_data(**overrides))

    def test_a_clean_reply_still_needs_a_human_approval(self) -> None:
        # Auto-send is not part of the MVP: an AI result is only a proposal.
        self.assertIs(PolicyDecision.REQUIRE_APPROVAL, decide_policy(self.parse()))

    def test_missing_fields_ask_the_customer(self) -> None:
        proposal = self.parse(missing_fields=["size"], proposed_action="ask")
        self.assertIs(PolicyDecision.ASK, decide_policy(proposal))
        self.assertIs(PolicyDecision.ASK, decide_policy(self.parse(missing_fields=["size"])))

    def test_risk_flags_or_a_handoff_action_go_to_a_person(self) -> None:
        self.assertIs(PolicyDecision.HANDOFF, decide_policy(self.parse(risk_flags=["refund"])))
        self.assertIs(PolicyDecision.HANDOFF, decide_policy(self.parse(proposed_action="handoff")))

    def test_handoff_wins_over_ask(self) -> None:
        proposal = self.parse(missing_fields=["size"], risk_flags=["legal"])
        self.assertIs(PolicyDecision.HANDOFF, decide_policy(proposal))

    def test_a_reply_without_any_source_is_never_a_plain_approval_request(self) -> None:
        proposal = self.parse(source_refs=[])
        self.assertIs(PolicyDecision.ASK, decide_policy(proposal))


class FakeChannel:
    kind = "fake"

    def verify_inbound(self, headers: dict[str, str], body: bytes) -> bool:
        return headers.get("x-secret") == "ok"

    def normalize_inbound(self, raw: dict[str, object]) -> InboundEvent:
        key = ConversationKey("t", "fake", "acct", str(raw["chat"]), str(raw["user"]))
        return InboundEvent(key, str(raw["id"]), str(raw["text"]))

    def send(self, message: OutboundMessage) -> SendReceipt:
        return SendReceipt("fake-1")


class FakeAdapter:
    def describe_capabilities(self) -> Capabilities:
        return Capabilities("d1", frozenset({"text"}), structured_output=True)

    def health(self) -> HealthStatus:
        return HealthStatus(True, "ok")

    def generate(self, request: GenerationRequest) -> GenerationResult:
        return GenerationResult("d1", "x", False)

    def cancel(self, request_id: str) -> None:
        return None


class ProtocolTests(unittest.TestCase):
    def test_conforming_classes_are_recognized_and_others_are_not(self) -> None:
        self.assertIsInstance(FakeChannel(), ChannelPort)
        self.assertIsInstance(FakeAdapter(), ModelAdapter)
        self.assertNotIsInstance(object(), ChannelPort)
        self.assertNotIsInstance(object(), ModelAdapter)

    def test_capabilities_and_health_validate_their_fields(self) -> None:
        with self.assertRaises(ValueError):
            Capabilities("", frozenset({"text"}))
        with self.assertRaises(ValueError):
            Capabilities("d1", frozenset())
        with self.assertRaises(ValueError):
            HealthStatus("yes", "x")  # type: ignore[arg-type]

    def test_the_adapter_contract_reuses_the_provider_request_types(self) -> None:
        request = GenerationRequest(RequestRequirements("t", DataClass.PUBLIC), "hi")
        self.assertEqual("x", FakeAdapter().generate(request).reply_text)


if __name__ == "__main__":
    unittest.main()
