import unittest

from x_advisor import (
    ConversationKey,
    DeliveryRejectedError,
    DeliveryUncertainError,
    DraftState,
    EventConflictError,
    InboundEvent,
    InMemoryAdvisor,
    PolicyViolation,
    SendReceipt,
)


class RecordingSender:
    def __init__(self, error=None):
        self.messages = []
        self.error = error

    def send(self, message):
        self.messages.append(message)
        if self.error:
            raise self.error
        return SendReceipt("mock-message-1")


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.key = ConversationKey("tenant-a", "mock", "account-a", "chat-a", "customer-a")
        self.advisor = InMemoryAdvisor()
        self.advisor.set_kill_switch(False)
        self.event = InboundEvent(self.key, "incoming-1", "Cho tôi hỏi giờ mở cửa?")
        self.advisor.receive(self.event)
        self.sender = RecordingSender()

    def approved_draft(self):
        draft = self.advisor.create_draft(
            self.key,
            "Giờ mở cửa: 08:00–17:00.",
            expected_conversation_version=self.advisor.get_conversation(self.key).version,
        )
        return self.advisor.approve(
            draft.draft_id,
            "operator-a",
            expected_revision=draft.revision,
            expected_recipient=self.key,
        )

    def dispatch(self, draft):
        return self.advisor.send(draft.draft_id, self.sender, expected_recipient=self.key)

    def test_unapproved_draft_never_calls_sender(self):
        draft = self.advisor.create_draft(
            self.key,
            "Câu trả lời chưa duyệt",
            expected_conversation_version=1,
        )
        with self.assertRaisesRegex(PolicyViolation, "not_approved"):
            self.dispatch(draft)
        self.assertEqual([], self.sender.messages)

    def test_dispatch_starts_paused_but_drafts_can_be_approved(self):
        advisor = InMemoryAdvisor()
        advisor.receive(self.event)
        draft = advisor.create_draft(
            self.key,
            "Bản nháp đã duyệt khi đang dừng gửi",
            expected_conversation_version=1,
        )
        advisor.approve(
            draft.draft_id,
            "operator-a",
            expected_revision=draft.revision,
            expected_recipient=self.key,
        )
        with self.assertRaisesRegex(PolicyViolation, "kill_switch_active"):
            advisor.send(draft.draft_id, self.sender, expected_recipient=self.key)
        self.assertEqual([], self.sender.messages)
        advisor.set_kill_switch(False)
        self.assertEqual(
            DraftState.SENT,
            advisor.send(draft.draft_id, self.sender, expected_recipient=self.key).state,
        )

    def test_confirmed_send_uses_exact_content_and_cannot_be_sent_twice(self):
        draft = self.approved_draft()
        result = self.dispatch(draft)
        self.assertEqual(DraftState.SENT, result.state)
        self.assertEqual("mock-message-1", result.provider_message_id)
        self.assertEqual(draft.content, self.sender.messages[0].content)
        self.assertEqual(self.key, self.sender.messages[0].recipient)
        with self.assertRaisesRegex(PolicyViolation, "stale_conversation"):
            self.dispatch(draft)
        self.assertEqual(1, len(self.sender.messages))

    def test_second_approved_draft_is_cancelled_when_first_is_sent(self):
        first = self.approved_draft()
        second = self.approved_draft()
        self.dispatch(first)
        cancelled = self.advisor.get_draft(second.draft_id)
        self.assertEqual(DraftState.CANCELLED, cancelled.state)
        self.assertEqual("superseded_by_send", cancelled.failure_reason)
        with self.assertRaisesRegex(PolicyViolation, "stale_conversation"):
            self.dispatch(second)
        self.assertEqual(1, len(self.sender.messages))

    def test_draft_written_for_the_sent_version_cannot_be_created_after_send(self):
        version = self.advisor.get_conversation(self.key).version
        self.dispatch(self.approved_draft())
        with self.assertRaisesRegex(PolicyViolation, "stale_conversation"):
            self.advisor.create_draft(self.key, "Viết cho bản cũ", expected_conversation_version=version)

    def test_draft_created_while_sender_runs_cannot_be_sent(self):
        version = self.advisor.get_conversation(self.key).version
        advisor = self.advisor
        key = self.key
        late = {}

        class CreatingSender:
            def send(self, message):
                # Created against the version the sender is about to supersede.
                try:
                    advisor.create_draft(key, "Viết trong lúc gửi", expected_conversation_version=version)
                except PolicyViolation as exc:
                    late["error"] = str(exc)
                return SendReceipt("m-1")

        self.advisor.send(self.approved_draft().draft_id, CreatingSender(), expected_recipient=self.key)
        self.assertEqual("stale_conversation", late.get("error"))
        self.assertEqual((), tuple(self.advisor._store.pending_drafts(self.key)))

    def test_exact_duplicate_does_not_invalidate_approval(self):
        draft = self.approved_draft()
        self.assertFalse(self.advisor.receive(self.event))
        self.assertEqual(1, self.advisor.get_conversation(self.key).version)
        self.assertEqual(DraftState.SENT, self.dispatch(draft).state)

    def test_conflicting_event_reuse_is_rejected(self):
        with self.assertRaises(EventConflictError):
            self.advisor.receive(InboundEvent(self.key, "incoming-1", "Nội dung khác"))
        self.assertEqual(1, self.advisor.get_conversation(self.key).version)

    def test_new_message_invalidates_existing_approval(self):
        draft = self.approved_draft()
        self.advisor.receive(InboundEvent(self.key, "incoming-2", "Ý tôi là ngày Chủ nhật"))
        with self.assertRaisesRegex(PolicyViolation, "stale_conversation"):
            self.dispatch(draft)
        self.assertEqual(DraftState.CANCELLED, self.advisor.get_draft(draft.draft_id).state)
        self.assertEqual([], self.sender.messages)

    def test_old_generation_cannot_be_attached_to_new_conversation_context(self):
        generation_version = self.advisor.get_conversation(self.key).version
        self.advisor.receive(InboundEvent(self.key, "incoming-2", "Tôi đổi yêu cầu"))
        with self.assertRaisesRegex(PolicyViolation, "stale_conversation"):
            self.advisor.create_draft(
                self.key,
                "Kết quả được tạo từ câu hỏi cũ",
                expected_conversation_version=generation_version,
            )
        self.assertEqual([], self.sender.messages)

    def test_revision_requires_fresh_approval(self):
        draft = self.approved_draft()
        revised = self.advisor.revise_draft(
            draft.draft_id,
            "Nội dung đã sửa",
            expected_revision=draft.revision,
            expected_recipient=self.key,
        )
        self.assertEqual(2, revised.revision)
        self.assertIsNone(revised.approval)
        with self.assertRaisesRegex(PolicyViolation, "not_approved"):
            self.dispatch(revised)
        self.advisor.approve(
            revised.draft_id,
            "operator-b",
            expected_revision=revised.revision,
            expected_recipient=self.key,
        )
        self.dispatch(revised)
        self.assertEqual("Nội dung đã sửa", self.sender.messages[0].content)

    def test_recipient_mismatch_never_dispatches(self):
        draft = self.approved_draft()
        other = ConversationKey("tenant-a", "mock", "account-a", "chat-b", "customer-b")
        with self.assertRaisesRegex(PolicyViolation, "recipient_mismatch"):
            self.advisor.send(draft.draft_id, self.sender, expected_recipient=other)
        self.assertEqual([], self.sender.messages)

    def test_stale_operator_view_cannot_approve_an_unseen_revision(self):
        displayed = self.advisor.create_draft(
            self.key,
            "Nội dung người duyệt đã thấy",
            expected_conversation_version=1,
        )
        self.advisor.revise_draft(
            displayed.draft_id,
            "Nội dung đã đổi ở cửa sổ khác",
            expected_revision=displayed.revision,
            expected_recipient=self.key,
        )
        with self.assertRaisesRegex(PolicyViolation, "stale_draft_revision"):
            self.advisor.approve(
                displayed.draft_id,
                "operator-a",
                expected_revision=displayed.revision,
                expected_recipient=self.key,
            )
        self.assertEqual(DraftState.DRAFT, self.advisor.get_draft(displayed.draft_id).state)

    def test_stale_operator_edit_cannot_overwrite_a_newer_revision(self):
        displayed = self.advisor.create_draft(
            self.key,
            "Nội dung ban đầu",
            expected_conversation_version=1,
        )
        current = self.advisor.revise_draft(
            displayed.draft_id,
            "Nội dung đã sửa ở cửa sổ khác",
            expected_revision=displayed.revision,
            expected_recipient=self.key,
        )
        with self.assertRaisesRegex(PolicyViolation, "stale_draft_revision"):
            self.advisor.revise_draft(
                displayed.draft_id,
                "Chỉnh sửa từ cửa sổ cũ",
                expected_revision=displayed.revision,
                expected_recipient=self.key,
            )
        self.assertEqual(current, self.advisor.get_draft(displayed.draft_id))

    def test_takeover_and_resume_do_not_revive_old_approval(self):
        draft = self.approved_draft()
        self.advisor.takeover(self.key)
        with self.assertRaisesRegex(PolicyViolation, "human_owned"):
            self.dispatch(draft)
        self.advisor.resume(self.key)
        with self.assertRaisesRegex(PolicyViolation, "stale_conversation"):
            self.dispatch(draft)
        self.assertEqual([], self.sender.messages)

    def test_kill_switch_blocks_and_cancels_pending_dispatch(self):
        draft = self.approved_draft()
        self.advisor.set_kill_switch(True)
        with self.assertRaisesRegex(PolicyViolation, "kill_switch_active"):
            self.dispatch(draft)
        self.advisor.set_kill_switch(False)
        with self.assertRaisesRegex(PolicyViolation, "not_approved"):
            self.dispatch(draft)
        self.assertEqual([], self.sender.messages)

    def test_ambiguous_send_is_not_retried_and_holds_conversation(self):
        draft = self.approved_draft()
        self.sender.error = DeliveryUncertainError("response lost after dispatch")
        result = self.dispatch(draft)
        self.assertEqual(DraftState.DELIVERY_UNKNOWN, result.state)
        with self.assertRaises(PolicyViolation):
            self.dispatch(draft)
        replacement = self.advisor.create_draft(
            self.key,
            "Một bản nháp khác",
            expected_conversation_version=self.advisor.get_conversation(self.key).version,
        )
        with self.assertRaisesRegex(PolicyViolation, "unresolved_delivery"):
            self.advisor.approve(
                replacement.draft_id,
                "operator-a",
                expected_revision=replacement.revision,
                expected_recipient=self.key,
            )
        self.assertEqual(1, len(self.sender.messages))

    def test_unclassified_transport_failure_is_conservatively_unknown(self):
        draft = self.approved_draft()
        self.sender.error = RuntimeError("connection closed")
        self.assertEqual(DraftState.DELIVERY_UNKNOWN, self.dispatch(draft).state)

    def test_known_rejection_is_failed_and_not_automatically_retried(self):
        draft = self.approved_draft()
        self.sender.error = DeliveryRejectedError("provider rejected before accept")
        self.assertEqual(DraftState.FAILED, self.dispatch(draft).state)
        with self.assertRaises(PolicyViolation):
            self.dispatch(draft)
        self.assertEqual(1, len(self.sender.messages))

    def test_event_ids_are_scoped_by_tenant_and_account(self):
        other = ConversationKey("tenant-b", "mock", "account-a", "chat-a", "customer-a")
        self.assertTrue(self.advisor.receive(InboundEvent(other, "incoming-1", "Hello")))
        self.assertEqual(1, self.advisor.get_conversation(other).version)
        self.assertEqual(self.event, self.advisor.get_conversation(self.key).events[0])

    def test_message_ids_can_repeat_in_different_conversations(self):
        other = ConversationKey("tenant-a", "mock", "account-a", "chat-b", "customer-b")
        self.assertTrue(self.advisor.receive(InboundEvent(other, "incoming-1", "Hello")))
        self.assertEqual(1, self.advisor.get_conversation(other).version)


if __name__ == "__main__":
    unittest.main()
