"""Local review console: who may approve, what they see, and that an approval binds a snapshot.

ROADMAP P0 10, offline fixture level.
"""

import json
import threading
import unittest
import urllib.error
import urllib.request
from typing import Any

from x_advisor import (
    Advisor,
    ConversationKey,
    DraftState,
    InboundEvent,
    InMemoryStore,
    OutboxState,
    Provenance,
)
from x_advisor.review_console import ConsoleAuthError, ConsoleError, ReviewConsole, make_console_server

KEY = ConversationKey("tenant-a", "mock", "account-a", "chat-1", "user-1")
OTHER = ConversationKey("tenant-a", "mock", "account-a", "chat-2", "user-2")
OPERATOR_KEY = "token-of-operator-a"
PROVENANCE = Provenance(
    "tenant-a",
    "deployment-1",
    "model-x",
    prompt_version="p1",
    knowledge_revision="sha256:abc",
    source_refs=("faq:hours@1",),
)


class ConsoleCase(unittest.TestCase):
    def setUp(self) -> None:
        self.store = InMemoryStore()
        self.advisor = Advisor(self.store)
        self.advisor.set_kill_switch(False)
        operators = {OPERATOR_KEY: "operator-a", "token-b": "operator-b"}
        self.console = ReviewConsole(self.advisor, operators=operators)

    def customer_says(self, text: str, key: ConversationKey = KEY, event_id: str = "m1") -> None:
        self.advisor.ingest(InboundEvent(key, event_id, text))

    def draft(self, content: str = "Mở cửa 08:00–17:00.", key: ConversationKey = KEY) -> str:
        version = self.advisor.get_conversation(key).version
        return self.advisor.create_draft(
            key, content, expected_conversation_version=version, provenance=PROVENANCE
        ).draft_id


class AccessTests(ConsoleCase):
    def test_every_call_needs_a_known_token(self) -> None:
        self.customer_says("Giờ mở cửa?")
        draft_id = self.draft()
        for bad in (None, "", "nope", OPERATOR_KEY + "x", "é" * len(OPERATOR_KEY)):
            with self.subTest(token=bad):
                with self.assertRaises(ConsoleAuthError):
                    self.console.pending(bad)
                with self.assertRaises(ConsoleAuthError):
                    self.console.approve(bad, draft_id, revision=1, recipient=KEY)
                with self.assertRaises(ConsoleAuthError):
                    self.console.revise(bad, draft_id, "x", revision=1, recipient=KEY)
        self.assertIs(DraftState.DRAFT, self.advisor.get_draft(draft_id).state)

    def test_the_approver_is_the_operator_behind_the_token_and_never_a_caller_claim(self) -> None:
        self.customer_says("Giờ mở cửa?")
        draft_id = self.draft()
        self.console.approve(OPERATOR_KEY, draft_id, revision=1, recipient=KEY)
        approval = self.advisor.get_draft(draft_id).approval
        self.assertEqual("operator-a", approval.approver_id if approval else None)

    def test_the_token_is_not_kept_in_a_repr(self) -> None:
        self.assertNotIn(OPERATOR_KEY, repr(self.console))


class ViewTests(ConsoleCase):
    def test_a_pending_draft_shows_the_customer_the_text_and_the_sources(self) -> None:
        self.customer_says("Giờ mở cửa?")
        self.customer_says("Và chủ nhật thì sao?", event_id="m2")
        draft_id = self.draft()
        (view,) = self.console.pending(OPERATOR_KEY)
        self.assertEqual(draft_id, view.draft_id)
        self.assertEqual(
            ("tenant-a", "mock", "account-a", "chat-1", "user-1"),
            (
                view.recipient["tenant_id"],
                view.recipient["channel"],
                view.recipient["channel_account_id"],
                view.recipient["conversation_id"],
                view.recipient["customer_id"],
            ),
        )
        self.assertEqual("Mở cửa 08:00–17:00.", view.content)
        self.assertEqual(["Giờ mở cửa?", "Và chủ nhật thì sao?"], view.customer_messages)
        self.assertEqual(["faq:hours@1"], view.sources)
        self.assertEqual(
            ("deployment-1", "model-x", "sha256:abc"),
            (view.deployment_id, view.model_id, view.knowledge_revision),
        )
        self.assertFalse(view.stale)

    def test_only_drafts_waiting_for_a_human_are_listed_oldest_first(self) -> None:
        self.customer_says("A")
        self.customer_says("B", key=OTHER)
        first, second = self.draft("Một"), self.draft("Hai", key=OTHER)
        self.assertEqual([first, second], [v.draft_id for v in self.console.pending(OPERATOR_KEY)])
        self.advisor.takeover(OTHER)
        self.assertEqual([first], [v.draft_id for v in self.console.pending(OPERATOR_KEY)])

    def test_a_new_customer_message_removes_the_draft_it_made_stale(self) -> None:
        self.customer_says("Giờ mở cửa?")
        self.draft()
        self.customer_says("Mà thôi, tôi hỏi việc khác", event_id="m2")
        self.assertEqual([], self.console.pending(OPERATOR_KEY))

    def test_customer_text_is_returned_as_data_and_cut_to_the_recent_messages(self) -> None:
        for number in range(8):
            self.customer_says(f"<script>alert({number})</script>", event_id=f"m{number}")
        self.draft()
        (view,) = self.console.pending(OPERATOR_KEY)
        self.assertEqual(5, len(view.customer_messages))
        self.assertEqual("<script>alert(7)</script>", view.customer_messages[-1])


class DecisionTests(ConsoleCase):
    def test_approving_binds_the_exact_revision_and_recipient_and_queues_the_send(self) -> None:
        self.customer_says("Giờ mở cửa?")
        draft_id = self.draft()
        result = self.console.approve(OPERATOR_KEY, draft_id, revision=1, recipient=KEY)
        self.assertIs(DraftState.APPROVED, self.advisor.get_draft(draft_id).state)
        self.assertEqual((OutboxState.QUEUED, 1), (result.outbox_state, result.revision))
        self.assertEqual(1, len(self.store.list_outbox(OutboxState.QUEUED)))

    def test_approving_the_wrong_revision_or_recipient_is_refused(self) -> None:
        self.customer_says("Giờ mở cửa?")
        draft_id = self.draft()
        with self.assertRaisesRegex(ConsoleError, "stale_draft_revision"):
            self.console.approve(OPERATOR_KEY, draft_id, revision=2, recipient=KEY)
        with self.assertRaisesRegex(ConsoleError, "recipient_mismatch"):
            self.console.approve(OPERATOR_KEY, draft_id, revision=1, recipient=OTHER)
        self.assertIs(DraftState.DRAFT, self.advisor.get_draft(draft_id).state)

    def test_a_draft_made_stale_by_a_new_message_cannot_be_approved(self) -> None:
        self.customer_says("Giờ mở cửa?")
        draft_id = self.draft()
        self.customer_says("Hỏi lại", event_id="m2")
        with self.assertRaises(ConsoleError):
            self.console.approve(OPERATOR_KEY, draft_id, revision=1, recipient=KEY)
        self.assertEqual((), self.store.list_outbox(OutboxState.QUEUED))

    def test_editing_makes_a_new_revision_and_voids_the_old_approval(self) -> None:
        self.customer_says("Giờ mở cửa?")
        draft_id = self.draft()
        self.console.approve(OPERATOR_KEY, draft_id, revision=1, recipient=KEY)
        revised = self.console.revise(
            OPERATOR_KEY, draft_id, "Mở cửa 07:30–17:00.", revision=1, recipient=KEY
        )
        self.assertEqual((2, "Mở cửa 07:30–17:00."), (revised.revision, revised.content))
        stored = self.advisor.get_draft(draft_id)
        self.assertEqual((DraftState.DRAFT, None), (stored.state, stored.approval))
        with self.assertRaisesRegex(ConsoleError, "stale_draft_revision"):
            self.console.approve(
                OPERATOR_KEY, draft_id, revision=1, recipient=KEY
            )  # the page still showed revision 1
        self.console.approve(OPERATOR_KEY, draft_id, revision=2, recipient=KEY)

    def test_unknown_drafts_and_bad_input_have_their_own_errors(self) -> None:
        with self.assertRaisesRegex(ConsoleError, "unknown_draft"):
            self.console.approve(OPERATOR_KEY, "no-such-draft", revision=1, recipient=KEY)
        self.customer_says("Giờ mở cửa?")
        draft_id = self.draft()
        with self.assertRaises(ConsoleError):
            self.console.revise(OPERATOR_KEY, draft_id, "  ", revision=1, recipient=KEY)


class HttpCase(ConsoleCase):
    def setUp(self) -> None:
        super().setUp()
        self.server = make_console_server(self.console, port=0)
        self.server.timeout = 5
        self.addCleanup(self.server.server_close)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def call(
        self, method: str, path: str, body: Any = None, token: str | None = OPERATOR_KEY
    ) -> tuple[int, dict[str, Any] | str, dict[str, str]]:
        """Serve exactly one request on this thread (the store stays on it) while a client thread sends it."""
        data = None if body is None else json.dumps(body).encode("utf-8")
        headers = {} if token is None else {"Authorization": f"Bearer {token}"}
        # S310: máy chủ thử chỉ nghe loopback, địa chỉ do chính test dựng.
        request = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)  # noqa: S310
        result: dict[str, Any] = {}

        def client() -> None:
            try:
                # S310: yêu cầu trỏ vào máy chủ loopback của chính test.
                with urllib.request.urlopen(request, timeout=5) as reply:  # noqa: S310
                    result["status"], result["raw"], result["headers"] = (
                        reply.status,
                        reply.read(),
                        dict(reply.headers),
                    )
            except urllib.error.HTTPError as error:
                with error:
                    result["status"], result["raw"], result["headers"] = (
                        error.code,
                        error.read(),
                        dict(error.headers),
                    )

        thread = threading.Thread(target=client)
        thread.start()
        self.server.handle_request()
        thread.join(timeout=10)
        raw = result["raw"].decode("utf-8")
        content_type = result["headers"].get("Content-Type", "")
        return result["status"], (json.loads(raw) if "json" in content_type else raw), result["headers"]


class HttpTests(HttpCase):
    def test_the_page_is_static_carries_no_data_and_sets_a_strict_csp(self) -> None:
        self.customer_says("<img src=x onerror=alert(1)>")
        self.draft("<b>nội dung</b>")
        status, page, headers = self.call("GET", "/", token=None)
        self.assertEqual(200, status)
        self.assertNotIn("onerror", page)
        self.assertNotIn("nội dung", page)
        policy = headers["Content-Security-Policy"]
        self.assertIn("default-src 'none'", policy)
        self.assertNotIn("'unsafe-inline'", policy)
        self.assertEqual("no-store", headers["Cache-Control"])
        self.assertEqual("nosniff", headers["X-Content-Type-Options"])

    def test_the_drafts_api_needs_a_bearer_token(self) -> None:
        self.customer_says("Giờ mở cửa?")
        self.draft()
        for token in (None, "wrong"):
            status, body, _ = self.call("GET", "/api/drafts", token=token)
            self.assertEqual((401, "unauthorized"), (status, body["error"]))
        status, body, headers = self.call("GET", "/api/drafts")
        self.assertEqual(200, status)
        self.assertEqual(["Mở cửa 08:00–17:00."], [item["content"] for item in body["drafts"]])
        self.assertEqual("no-store", headers["Cache-Control"])

    def test_approve_and_revise_over_http_follow_the_same_rules(self) -> None:
        self.customer_says("Giờ mở cửa?")
        draft_id = self.draft()
        recipient = {
            "tenant_id": "tenant-a",
            "channel": "mock",
            "channel_account_id": "account-a",
            "conversation_id": "chat-1",
            "customer_id": "user-1",
        }
        status, body, _ = self.call(
            "POST",
            f"/api/drafts/{draft_id}/revise",
            {"content": "Bản sửa", "revision": 1, "recipient": recipient},
        )
        self.assertEqual((200, 2), (status, body["revision"]))
        status, body, _ = self.call(
            "POST", f"/api/drafts/{draft_id}/approve", {"revision": 1, "recipient": recipient}
        )
        self.assertEqual((409, "stale_draft_revision"), (status, body["error"]))
        status, body, _ = self.call(
            "POST", f"/api/drafts/{draft_id}/approve", {"revision": 2, "recipient": recipient}
        )
        self.assertEqual((200, "queued"), (status, body["outbox_state"]))

    def test_bad_requests_get_clear_statuses(self) -> None:
        self.assertEqual(404, self.call("GET", "/api/nope")[0])
        self.assertEqual(404, self.call("POST", "/api/drafts/x/delete", {})[0])
        self.assertEqual(400, self.call("POST", "/api/drafts/x/approve", {"revision": "1"})[0])
        self.assertEqual(405, self.call("PUT", "/api/drafts")[0])

    def test_the_console_only_binds_to_loopback(self) -> None:
        # S104: 0.0.0.0 là đầu vào xấu mà test chứng minh bị từ chối, không phải địa chỉ để bind.
        for host in ("0.0.0.0", "192.0.2.1", ""):  # noqa: S104
            with self.subTest(host=host), self.assertRaises(ValueError):
                make_console_server(self.console, host=host, port=0)


if __name__ == "__main__":
    unittest.main()
