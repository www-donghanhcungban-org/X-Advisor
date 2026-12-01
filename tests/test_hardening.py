import unittest

from x_advisor import (
    ConversationKey,
    DeliveryOutcome,
    DeliveryUncertainError,
    DraftState,
    InboundEvent,
    InMemoryAdvisor,
    PolicyViolation,
    Provenance,
    SendReceipt,
    UnknownConversationError,
    UnknownDraftError,
)


class FailingSender:
    def __init__(self, error):
        self.error = error
        self.messages = []

    def send(self, message):
        self.messages.append(message)
        raise self.error


class OkSender:
    def __init__(self):
        self.messages = []

    def send(self, message):
        self.messages.append(message)
        return SendReceipt("ok-1")


class HardeningTests(unittest.TestCase):
    def setUp(self):
        self.key = ConversationKey("tenant-a", "mock", "account-a", "chat-a", "customer-a")
        self.advisor = InMemoryAdvisor()
        self.advisor.set_kill_switch(False)
        self.advisor.receive(InboundEvent(self.key, "e1", "Xin chào"))

    def version(self):
        return self.advisor.get_conversation(self.key).version

    def draft(self, content="Nội dung", **kwargs):
        return self.advisor.create_draft(
            self.key,
            content,
            expected_conversation_version=self.version(),
            **kwargs,
        )

    def approve(self, draft):
        return self.advisor.approve(
            draft.draft_id,
            "operator-a",
            expected_revision=draft.revision,
            expected_recipient=self.key,
        )

    def unknown_draft(self, error=None):
        draft = self.approve(self.draft())
        sender = FailingSender(error or RuntimeError("timeout"))
        result = self.advisor.send(draft.draft_id, sender, expected_recipient=self.key)
        self.assertEqual(DraftState.DELIVERY_UNKNOWN, result.state)
        return result

    # --- input boundary (AUD-CODE-003/004/005/006) -------------------------

    def test_text_that_cannot_be_stored_or_shown_is_rejected_at_the_boundary(self):
        for bad in ("a\ud800b", "​‌", "tr\x00ước"):
            with self.subTest(text=repr(bad)):
                # The rule applies when text enters the workflow, not when a stored record is rebuilt.
                with self.assertRaises(ValueError):
                    self.advisor.receive(InboundEvent(self.key, "e-bad", bad))
                with self.assertRaises(ValueError):
                    self.draft(bad)
        bad_key = ConversationKey("tenant-a", "mock", "account-a", "​", "customer-a")
        with self.assertRaises(ValueError):
            self.advisor.receive(InboundEvent(bad_key, "e-key", "xin chào"))
        self.assertEqual(1, self.version())  # nothing was recorded for the rejected input
        # Ordinary text with a zero-width joiner or a newline is still fine.
        self.assertEqual("a\nb", self.draft("a\nb").content)
        self.assertEqual("a‍b", self.draft("a‍b").content)

    def test_a_boolean_is_not_a_version(self):
        self.assertEqual(1, self.version())
        with self.assertRaises(ValueError):
            self.advisor.create_draft(self.key, "x", expected_conversation_version=True)
        draft = self.draft()
        self.assertEqual(1, draft.revision)
        with self.assertRaises(ValueError):
            self.advisor.revise_draft(
                draft.draft_id, "y", expected_revision=True, expected_recipient=self.key
            )
        with self.assertRaises(ValueError):
            self.advisor.approve(
                draft.draft_id, "operator-a", expected_revision=True, expected_recipient=self.key
            )

    def test_not_sent_rejects_a_provider_message_id(self):
        draft = self.unknown_draft()
        with self.assertRaises(ValueError):
            self.advisor.resolve_delivery(
                draft.draft_id,
                outcome=DeliveryOutcome.NOT_SENT,
                operator_id="operator-a",
                evidence="kênh không có tin",
                provider_message_id="msg-1",
                expected_recipient=self.key,
            )
        self.assertIs(DraftState.DELIVERY_UNKNOWN, self.advisor.get_draft(draft.draft_id).state)

    # --- resolve_delivery -------------------------------------------------

    def test_unknown_delivery_holds_conversation_until_resolved_not_sent(self):
        unknown = self.unknown_draft()
        self.advisor.receive(InboundEvent(self.key, "e2", "Alô?"))
        blocked = self.draft("Bản mới")
        with self.assertRaisesRegex(PolicyViolation, "unresolved_delivery"):
            self.approve(blocked)

        resolved = self.advisor.resolve_delivery(
            unknown.draft_id,
            outcome=DeliveryOutcome.NOT_SENT,
            operator_id="operator-a",
            evidence="Lịch sử kênh không có tin này",
            expected_recipient=self.key,
        )
        self.assertEqual(DraftState.FAILED, resolved.state)
        self.assertEqual("confirmed_not_sent", resolved.failure_reason)
        self.assertEqual("operator-a", resolved.resolution.operator_id)
        # The resolved draft is not revived and the hold is released.
        sender = OkSender()
        with self.assertRaisesRegex(PolicyViolation, "stale_conversation"):
            self.advisor.send(unknown.draft_id, sender, expected_recipient=self.key)
        self.approve(blocked)
        self.assertEqual(
            DraftState.SENT,
            self.advisor.send(blocked.draft_id, sender, expected_recipient=self.key).state,
        )
        self.assertEqual(1, len(sender.messages))

    def test_resolve_as_sent_requires_message_id_and_never_resends(self):
        unknown = self.unknown_draft(DeliveryUncertainError("response lost"))
        self.assertEqual("delivery_uncertain", unknown.failure_reason)
        with self.assertRaises(ValueError):
            self.advisor.resolve_delivery(
                unknown.draft_id,
                outcome=DeliveryOutcome.SENT,
                operator_id="operator-a",
                evidence="Thấy trên kênh",
                expected_recipient=self.key,
            )
        self.assertEqual(DraftState.DELIVERY_UNKNOWN, self.advisor.get_draft(unknown.draft_id).state)
        resolved = self.advisor.resolve_delivery(
            unknown.draft_id,
            outcome=DeliveryOutcome.SENT,
            operator_id="operator-a",
            evidence="Thấy trên kênh",
            provider_message_id="msg-77",
            expected_recipient=self.key,
        )
        self.assertEqual(DraftState.SENT, resolved.state)
        self.assertEqual("msg-77", resolved.provider_message_id)
        self.assertIsNone(resolved.failure_reason)

    def test_resolve_rejects_evidence_missing_resolved_and_unknown_drafts(self):
        unknown = self.unknown_draft()
        with self.assertRaises(ValueError):
            self.advisor.resolve_delivery(
                unknown.draft_id,
                outcome=DeliveryOutcome.NOT_SENT,
                operator_id="operator-a",
                evidence="  ",
                expected_recipient=self.key,
            )
        with self.assertRaises(ValueError):
            self.advisor.resolve_delivery(
                unknown.draft_id,
                outcome="maybe",
                operator_id="operator-a",
                evidence="x",
                expected_recipient=self.key,
            )
        self.advisor.resolve_delivery(
            unknown.draft_id,
            outcome=DeliveryOutcome.NOT_SENT,
            operator_id="operator-a",
            evidence="x",
            expected_recipient=self.key,
        )
        with self.assertRaisesRegex(PolicyViolation, "delivery_not_unresolved"):
            self.advisor.resolve_delivery(
                unknown.draft_id,
                outcome=DeliveryOutcome.NOT_SENT,
                operator_id="operator-a",
                evidence="x",
                expected_recipient=self.key,
            )
        with self.assertRaises(UnknownDraftError):
            self.advisor.resolve_delivery(
                "missing",
                outcome=DeliveryOutcome.NOT_SENT,
                operator_id="operator-a",
                evidence="x",
                expected_recipient=self.key,
            )

    def test_late_receipt_is_kept_and_conversation_stays_held(self):
        advisor = self.advisor
        advisor.receive(InboundEvent(self.key, "late-receipt", "tin mới"))
        draft = self.approve(self.draft("Nội dung gửi muộn"))

        class ResolvingSender:
            def send(self, message):
                advisor.resolve_delivery(
                    draft.draft_id,
                    outcome=DeliveryOutcome.NOT_SENT,
                    operator_id="operator-b",
                    evidence="kênh chưa thấy tin",
                    expected_recipient=draft.key,
                )
                return SendReceipt("REAL-PROVIDER-ID-123")

        with self.assertRaisesRegex(PolicyViolation, "delivery_resolved_during_send"):
            advisor.send(draft.draft_id, ResolvingSender(), expected_recipient=self.key)
        final = advisor.get_draft(draft.draft_id)
        # The provider accepted the message after the operator said it was not sent: keep the evidence
        # and keep holding the conversation until the operator reconciles again.
        self.assertEqual("REAL-PROVIDER-ID-123", final.provider_message_id)
        self.assertIs(DraftState.DELIVERY_UNKNOWN, final.state)
        self.assertEqual("late_receipt_after_resolution", final.failure_reason)
        self.assertTrue(self.advisor._store.has_unresolved_delivery(self.key))
        # A replacement draft cannot even be approved while the hold stays, so the customer cannot
        # receive the same answer twice.
        with self.assertRaisesRegex(PolicyViolation, "unresolved_delivery"):
            self.approve(self.draft("Một nháp khác"))
        advisor.resolve_delivery(
            draft.draft_id,
            outcome=DeliveryOutcome.SENT,
            operator_id="operator-b",
            evidence="đối chiếu id nhà cung cấp",
            provider_message_id=final.provider_message_id,
            expected_recipient=self.key,
        )
        self.assertIs(DraftState.SENT, advisor.get_draft(draft.draft_id).state)

    def test_a_draft_approved_during_the_send_cannot_follow_a_late_receipt(self):
        # Review of PR 14: D2 approved while D1 was still sending used to survive the late receipt.
        advisor = self.advisor
        advisor.receive(InboundEvent(self.key, "late-window", "tin mới"))
        first = self.approve(self.draft("Nội dung một"))
        holder = {}

        class ResolvingSender:
            def send(self, message):
                advisor.resolve_delivery(
                    first.draft_id,
                    outcome=DeliveryOutcome.NOT_SENT,
                    operator_id="operator-b",
                    evidence="kênh chưa thấy tin",
                    expected_recipient=first.key,
                )
                # The conversation is not held now, so a replacement can be drafted and approved.
                version = advisor.get_conversation(first.key).version
                second = advisor.create_draft(
                    first.key, "Nội dung hai", expected_conversation_version=version
                )
                holder["second"] = advisor.approve(
                    second.draft_id,
                    "operator-b",
                    expected_revision=second.revision,
                    expected_recipient=first.key,
                )
                return SendReceipt("PROV-1")

        with self.assertRaisesRegex(PolicyViolation, "delivery_resolved_during_send"):
            advisor.send(first.draft_id, ResolvingSender(), expected_recipient=self.key)
        second = advisor.get_draft(holder["second"].draft_id)
        self.assertIs(DraftState.CANCELLED, second.state)
        advisor.resolve_delivery(
            first.draft_id,
            outcome=DeliveryOutcome.SENT,
            operator_id="operator-b",
            evidence="đối chiếu id nhà cung cấp",
            provider_message_id="PROV-1",
            expected_recipient=self.key,
        )
        with self.assertRaises(PolicyViolation):
            advisor.send(second.draft_id, OkSender(), expected_recipient=self.key)

    def test_operator_resolution_during_send_is_never_overwritten_by_the_late_result(self):
        advisor = self.advisor
        cases = ((DeliveryOutcome.SENT, "msg-9", DeliveryUncertainError("late"), DraftState.SENT, None),)
        for index, (outcome, message_id, late, expected_state, expected_reason) in enumerate(cases):
            with self.subTest(outcome=outcome):
                self.advisor.receive(InboundEvent(self.key, f"case-{index}", "tin mới"))
                draft = self.approve(self.draft(f"Nội dung {index}"))

                class ResolvingSender:
                    def send(self, message, _draft=draft, _outcome=outcome, _id=message_id, _late=late):
                        advisor.resolve_delivery(
                            _draft.draft_id,
                            outcome=_outcome,
                            operator_id="operator-b",
                            evidence="đối soát trong lúc gửi",
                            provider_message_id=_id,
                            expected_recipient=_draft.key,
                        )
                        if isinstance(_late, Exception):
                            raise _late
                        return _late

                with self.assertRaisesRegex(PolicyViolation, "delivery_resolved_during_send"):
                    advisor.send(draft.draft_id, ResolvingSender(), expected_recipient=self.key)
                final = advisor.get_draft(draft.draft_id)
                self.assertEqual(expected_state, final.state)
                self.assertEqual(expected_reason, final.failure_reason)
                self.assertEqual("operator-b", final.resolution.operator_id)

    def test_resolve_cannot_touch_unsent_or_sent_drafts(self):
        draft = self.approve(self.draft())
        with self.assertRaisesRegex(PolicyViolation, "delivery_not_unresolved"):
            self.advisor.resolve_delivery(
                draft.draft_id,
                outcome=DeliveryOutcome.SENT,
                operator_id="operator-a",
                evidence="x",
                provider_message_id="m",
                expected_recipient=self.key,
            )
        self.assertEqual(DraftState.APPROVED, self.advisor.get_draft(draft.draft_id).state)

    def test_revise_and_resolve_require_the_expected_recipient(self):
        key_b = ConversationKey("tenant-b", "mock", "account-b", "chat-b", "customer-b")
        self.advisor.receive(InboundEvent(key_b, "b1", "Xin chào từ B"))
        draft_b = self.advisor.create_draft(
            key_b,
            "Nội dung của B",
            expected_conversation_version=self.advisor.get_conversation(key_b).version,
        )
        approved_b = self.advisor.approve(
            draft_b.draft_id,
            "operator-b",
            expected_revision=draft_b.revision,
            expected_recipient=key_b,
        )
        with self.assertRaisesRegex(PolicyViolation, "recipient_mismatch"):
            self.advisor.revise_draft(
                approved_b.draft_id,
                "Bị tenant A ghi đè",
                expected_revision=approved_b.revision,
                expected_recipient=self.key,
            )
        self.assertEqual(approved_b, self.advisor.get_draft(approved_b.draft_id))

        sent_b = self.advisor.send(
            approved_b.draft_id, FailingSender(RuntimeError("timeout")), expected_recipient=key_b
        )
        self.assertEqual(DraftState.DELIVERY_UNKNOWN, sent_b.state)
        hold_before = self.advisor.get_conversation(key_b)
        with self.assertRaisesRegex(PolicyViolation, "recipient_mismatch"):
            self.advisor.resolve_delivery(
                sent_b.draft_id,
                outcome=DeliveryOutcome.NOT_SENT,
                operator_id="operator-a",
                evidence="Tenant A cố giải phóng hold của B",
                expected_recipient=self.key,
            )
        self.assertEqual(sent_b, self.advisor.get_draft(sent_b.draft_id))
        self.assertEqual(hold_before, self.advisor.get_conversation(key_b))

        resolved = self.advisor.resolve_delivery(
            sent_b.draft_id,
            outcome=DeliveryOutcome.NOT_SENT,
            operator_id="operator-b",
            evidence="Đối soát đúng người nhận",
            expected_recipient=key_b,
        )
        self.assertEqual(DraftState.FAILED, resolved.state)

        fresh = self.advisor.create_draft(
            key_b,
            "Bản mới",
            expected_conversation_version=self.advisor.get_conversation(key_b).version,
        )
        revised = self.advisor.revise_draft(
            fresh.draft_id, "Bản mới sửa", expected_revision=fresh.revision, expected_recipient=key_b
        )
        self.assertEqual(2, revised.revision)

    # --- provenance --------------------------------------------------------

    def test_provenance_is_kept_through_revision_and_send(self):
        provenance = Provenance("tenant-a", "dep-1", "model-x", "prompt-v1", "kb-3")
        draft = self.draft(provenance=provenance)
        revised = self.advisor.revise_draft(
            draft.draft_id,
            "Sửa",
            expected_revision=1,
            expected_recipient=self.key,
        )
        self.assertEqual(provenance, revised.provenance)
        approved = self.approve(revised)
        sent = self.advisor.send(approved.draft_id, OkSender(), expected_recipient=self.key)
        self.assertEqual(provenance, sent.provenance)

    def test_provenance_from_another_tenant_is_rejected(self):
        with self.assertRaisesRegex(PolicyViolation, "provenance_tenant_mismatch"):
            self.draft(provenance=Provenance("tenant-b", "dep-1", "model-x"))
        with self.assertRaises(ValueError):
            Provenance("tenant-a", "", "model-x")

    # --- audit ---------------------------------------------------------------

    def test_cancelled_draft_keeps_approval_and_reason(self):
        approved = self.approve(self.draft())
        self.advisor.receive(InboundEvent(self.key, "e2", "Tin mới"))
        cancelled = self.advisor.get_draft(approved.draft_id)
        self.assertEqual(DraftState.CANCELLED, cancelled.state)
        self.assertEqual("stale_conversation", cancelled.failure_reason)
        self.assertEqual(approved.approval, cancelled.approval)
        with self.assertRaisesRegex(PolicyViolation, "stale_conversation"):
            self.advisor.send(approved.draft_id, OkSender(), expected_recipient=self.key)

    def test_cancel_reasons_distinguish_takeover_and_kill_switch(self):
        first = self.draft("A")
        self.advisor.takeover(self.key)
        self.assertEqual("human_takeover", self.advisor.get_draft(first.draft_id).failure_reason)
        self.advisor.resume(self.key)
        second = self.draft("B")
        self.advisor.set_kill_switch(True)
        self.assertEqual("kill_switch", self.advisor.get_draft(second.draft_id).failure_reason)

    # --- human ownership ------------------------------------------------------

    def test_draft_cannot_be_created_while_human_owned(self):
        self.advisor.takeover(self.key)
        with self.assertRaisesRegex(PolicyViolation, "human_owned"):
            self.draft()

    def test_takeover_and_resume_are_idempotent(self):
        base = self.version()
        self.advisor.resume(self.key)
        self.assertEqual(base, self.version())
        self.advisor.takeover(self.key)
        self.assertEqual(base + 1, self.version())
        self.advisor.takeover(self.key)
        self.assertEqual(base + 1, self.version())
        self.advisor.resume(self.key)
        self.advisor.resume(self.key)
        self.assertEqual(base + 2, self.version())
        self.assertFalse(self.advisor.get_conversation(self.key).human_owned)

    # --- errors and identifiers -------------------------------------------------

    def test_unknown_ids_raise_domain_errors_that_remain_keyerrors(self):
        other = ConversationKey("tenant-a", "mock", "account-a", "nope", "customer-a")
        for action in (
            lambda: self.advisor.takeover(other),
            lambda: self.advisor.resume(other),
            lambda: self.advisor.get_conversation(other),
            lambda: self.advisor.create_draft(other, "x", expected_conversation_version=0),
        ):
            with self.assertRaises(UnknownConversationError):
                action()
        with self.assertRaises(UnknownDraftError):
            self.advisor.get_draft("missing")
        self.assertTrue(issubclass(UnknownDraftError, KeyError))

    def test_identifiers_with_outer_whitespace_are_rejected(self):
        for field in range(5):
            values = ["t", "c", "a", "i", "u"]
            values[field] = f" {values[field]}"
            with self.assertRaises(ValueError):
                ConversationKey(*values)
        with self.assertRaises(ValueError):
            InboundEvent(self.key, "e3 ", "x")
        with self.assertRaises(ValueError):
            self.advisor.approve(
                self.draft().draft_id,
                " op",
                expected_revision=1,
                expected_recipient=self.key,
            )


if __name__ == "__main__":
    unittest.main()
