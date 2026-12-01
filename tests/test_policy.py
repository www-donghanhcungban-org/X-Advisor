import unittest
from dataclasses import replace

from x_advisor.domain import (
    Approval,
    Conversation,
    ConversationKey,
    Draft,
    DraftState,
    content_digest,
)
from x_advisor.policy import PolicyViolation, validate_send


class SendPolicyTests(unittest.TestCase):
    def setUp(self):
        self.key = ConversationKey("tenant-a", "mock", "account-a", "chat-a", "customer-a")
        self.conversation = Conversation(self.key, version=4)
        content = "Giá tham khảo: 100.000 đồng."
        approval = Approval("draft-1", 2, self.key, 4, content_digest(content), "operator-a")
        self.draft = Draft(
            "draft-1",
            self.key,
            content,
            4,
            revision=2,
            state=DraftState.APPROVED,
            approval=approval,
        )

    def validate(self, draft):
        validate_send(
            draft,
            self.conversation,
            expected_recipient=self.key,
            kill_switch=False,
        )

    def test_exact_approval_is_accepted(self):
        self.validate(self.draft)

    def test_even_whitespace_changes_invalidate_approved_content(self):
        with self.assertRaisesRegex(PolicyViolation, "approved_content_changed"):
            self.validate(replace(self.draft, content=self.draft.content + " "))

    def test_approval_cannot_be_copied_to_a_different_draft(self):
        with self.assertRaisesRegex(PolicyViolation, "approval_draft_mismatch"):
            self.validate(replace(self.draft, draft_id="draft-2"))

    def test_approval_is_bound_to_revision_and_context(self):
        for draft, expected in (
            (replace(self.draft, revision=3), "stale_revision"),
            (
                replace(self.draft, approval=replace(self.draft.approval, conversation_version=3)),
                "stale_approval",
            ),
        ):
            with self.subTest(expected=expected), self.assertRaisesRegex(PolicyViolation, expected):
                self.validate(draft)

    def test_approval_is_bound_to_full_recipient_identity(self):
        other = replace(self.key, tenant_id="tenant-b")
        approval = replace(self.draft.approval, recipient=other)
        with self.assertRaisesRegex(PolicyViolation, "approval_recipient_mismatch"):
            self.validate(replace(self.draft, approval=approval))

    def test_approved_state_without_approval_cannot_send(self):
        with self.assertRaisesRegex(PolicyViolation, "approval_missing"):
            self.validate(replace(self.draft, approval=None))


if __name__ == "__main__":
    unittest.main()
