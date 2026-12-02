"""Local review console: who may approve, what they see, and that an approval binds a snapshot.

ROADMAP P0 10, offline fixture level.
"""

import contextlib
import io
import json
import socket
import threading
import time
import unicodedata
import unittest
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any
from unittest import mock

from x_advisor import (
    Advisor,
    ConversationKey,
    DraftState,
    InboundEvent,
    InMemoryStore,
    OutboxState,
    Provenance,
    webhook,
)
from x_advisor.ops import OpsLog
from x_advisor.review_console import (
    _PAGE,
    ConsoleAuthError,
    ConsoleError,
    Operator,
    ReviewConsole,
    make_console_server,
)

KEY = ConversationKey("tenant-a", "mock", "account-a", "chat-1", "user-1")
OTHER = ConversationKey("tenant-a", "mock", "account-a", "chat-2", "user-2")
FOREIGN = ConversationKey("tenant-b", "mock", "account-b", "chat-9", "user-9")
OPERATOR_KEY = "key-of-operator-a"
SECOND_KEY = "key-of-operator-c"
FOREIGN_KEY = "key-of-operator-b"
PROVENANCE = Provenance(
    "tenant-a",
    "deployment-1",
    "model-x",
    prompt_version="p1",
    knowledge_revision="sha256:abc",
    source_refs=("faq:hours@1",),
)
RECIPIENT = {
    "tenant_id": "tenant-a",
    "channel": "mock",
    "channel_account_id": "account-a",
    "conversation_id": "chat-1",
    "customer_id": "user-1",
}


def operators() -> dict[str, Operator]:
    return {
        OPERATOR_KEY: Operator("operator-a", frozenset({"tenant-a"})),
        SECOND_KEY: Operator("operator-c", frozenset({"tenant-a"})),
        FOREIGN_KEY: Operator("operator-b", frozenset({"tenant-b"})),
    }


class ConsoleCase(unittest.TestCase):
    def setUp(self) -> None:
        self.store = InMemoryStore()
        self.advisor = Advisor(self.store)
        self.advisor.set_kill_switch(False)
        self.console = ReviewConsole(self.advisor, operators=operators())

    def customer_says(self, text: str, key: ConversationKey = KEY, event_id: str = "m1") -> None:
        self.advisor.ingest(InboundEvent(key, event_id, text))

    def draft(self, content: str = "Mở cửa 08:00–17:00.", key: ConversationKey = KEY) -> str:
        version = self.advisor.get_conversation(key).version
        provenance = Provenance(
            key.tenant_id, "deployment-1", "model-x", "p1", "sha256:abc", source_refs=("faq:hours@1",)
        )
        return self.advisor.create_draft(
            key, content, expected_conversation_version=version, provenance=provenance
        ).draft_id

    def approve(
        self,
        draft_id: str,
        *,
        revision: int = 1,
        recipient: ConversationKey = KEY,
        content: str | None = None,
        token: str = OPERATOR_KEY,
    ) -> Any:
        """Approve what the operator saw: by default the draft's stored text."""
        shown = self.advisor.get_draft(draft_id).content if content is None else content
        return self.console.approve(token, draft_id, revision=revision, recipient=recipient, content=shown)


class AccessTests(ConsoleCase):
    def test_every_call_needs_a_known_token(self) -> None:
        self.customer_says("Giờ mở cửa?")
        draft_id = self.draft()
        for bad in (None, "", "nope", OPERATOR_KEY + "x", "é" * len(OPERATOR_KEY), "\ud800"):
            with self.subTest(token=bad):
                with self.assertRaises(ConsoleAuthError):
                    self.console.pending(bad)
                with self.assertRaises(ConsoleAuthError):
                    self.approve(draft_id, token=bad)  # type: ignore[arg-type]
                with self.assertRaises(ConsoleAuthError):
                    self.console.revise(bad, draft_id, "x", revision=1, recipient=KEY)
        self.assertIs(DraftState.DRAFT, self.advisor.get_draft(draft_id).state)

    def test_the_approver_is_the_operator_behind_the_token(self) -> None:
        self.customer_says("Giờ mở cửa?")
        first, second = self.draft("Một"), self.draft("Hai")
        self.approve(first, token=OPERATOR_KEY)
        self.approve(second, token=SECOND_KEY)
        approvers = [self.advisor.get_draft(d).approval for d in (first, second)]
        self.assertEqual(["operator-a", "operator-c"], [a.approver_id if a else None for a in approvers])

    def test_the_token_is_not_kept_in_a_repr(self) -> None:
        self.assertNotIn(OPERATOR_KEY, repr(self.console))

    def test_tokens_and_operators_are_validated(self) -> None:
        scope = frozenset({"tenant-a"})
        for bad_token in ("", "é"):
            with self.subTest(token=bad_token), self.assertRaises(ValueError):
                ReviewConsole(self.advisor, operators={bad_token: Operator("operator-a", scope)})
        with self.assertRaises(ValueError):
            ReviewConsole(self.advisor, operators={"k": "operator-a"})  # type: ignore[dict-item]
        for tenants in (frozenset(), frozenset({"*"}), "tenant-a"):
            with self.subTest(tenants=tenants), self.assertRaises(ValueError):
                Operator("operator-a", tenants)  # type: ignore[arg-type]


class TraceTests(ConsoleCase):
    def setUp(self) -> None:
        super().setUp()
        self.log = OpsLog()
        self.console = ReviewConsole(self.advisor, operators=operators(), log=self.log, clock=lambda: 1_234)

    def test_edits_approvals_and_failed_sign_ins_are_recorded_without_any_token(self) -> None:
        self.customer_says("Giờ mở cửa?")
        draft_id = self.draft()
        with self.assertRaises(ConsoleAuthError):
            self.console.pending("wrong-key")
        self.console.revise(OPERATOR_KEY, draft_id, "Bản sửa", revision=1, recipient=KEY)
        self.console.approve(SECOND_KEY, draft_id, revision=2, recipient=KEY, content="Bản sửa")
        kinds = [(event.kind, event.at_ms) for event in self.log.events()]
        self.assertEqual(
            [("console.auth_failed", 1_234), ("console.revise", 1_234), ("console.approve", 1_234)], kinds
        )
        revise, approve = self.log.events("console.revise")[0], self.log.events("console.approve")[0]
        self.assertEqual(
            ("operator-a", draft_id, 2),
            tuple(revise.fields[k] for k in ("operator_id", "draft_id", "revision")),
        )
        self.assertEqual("operator-c", approve.fields["operator_id"])
        everything = repr(self.log.events())
        for secret in ("wrong-key", OPERATOR_KEY, SECOND_KEY):
            self.assertNotIn(secret, everything)

    def test_a_refused_request_is_not_recorded_as_a_decision(self) -> None:
        self.customer_says("Giờ mở cửa?")
        draft_id = self.draft()
        with self.assertRaises(ConsoleError):
            self.console.approve(OPERATOR_KEY, draft_id, revision=1, recipient=KEY, content="khác")
        self.assertEqual((), self.log.events("console.approve"))

    def test_log_and_clock_come_together(self) -> None:
        with self.assertRaises(ValueError):
            ReviewConsole(self.advisor, operators=operators(), log=OpsLog())
        with self.assertRaises(ValueError):
            ReviewConsole(self.advisor, operators=operators(), clock=lambda: 0)


class ScopeTests(ConsoleCase):
    def setUp(self) -> None:
        super().setUp()
        self.customer_says("Giờ mở cửa?")
        self.customer_says("Hỏi giá", key=FOREIGN, event_id="f1")
        self.own, self.foreign = self.draft("Của tenant A"), self.draft("Của tenant B", key=FOREIGN)

    def test_an_operator_sees_only_the_drafts_of_their_own_tenants(self) -> None:
        self.assertEqual([self.own], [v.draft_id for v in self.console.pending(OPERATOR_KEY)])
        self.assertEqual([self.foreign], [v.draft_id for v in self.console.pending(FOREIGN_KEY)])

    def test_another_tenants_draft_looks_exactly_like_one_that_does_not_exist(self) -> None:
        for revision in (1, 2):  # a guessed revision must reveal nothing either
            with self.subTest(revision=revision):
                with self.assertRaisesRegex(ConsoleError, "unknown_draft") as foreign:
                    self.approve(self.foreign, revision=revision, recipient=KEY, content="x")
                with self.assertRaisesRegex(ConsoleError, "unknown_draft") as missing:
                    self.approve("no-such-draft", revision=revision, recipient=KEY, content="x")
                self.assertEqual(missing.exception.status, foreign.exception.status)
        with self.assertRaisesRegex(ConsoleError, "unknown_draft"):
            self.console.revise(OPERATOR_KEY, self.foreign, "x", revision=1, recipient=KEY)

    def test_an_operator_cannot_approve_or_edit_another_tenants_draft(self) -> None:
        with self.assertRaisesRegex(ConsoleError, "tenant_not_allowed"):
            self.approve(self.foreign, recipient=FOREIGN)
        with self.assertRaisesRegex(ConsoleError, "tenant_not_allowed"):
            self.console.revise(OPERATOR_KEY, self.foreign, "x", revision=1, recipient=FOREIGN)
        self.assertEqual((), self.store.list_outbox(OutboxState.QUEUED))
        stored = self.advisor.get_draft(self.foreign)
        self.assertEqual((DraftState.DRAFT, 1), (stored.state, stored.revision))
        self.approve(self.foreign, recipient=FOREIGN, token=FOREIGN_KEY)  # its own operator may


class ViewTests(ConsoleCase):
    def test_a_pending_draft_shows_the_customer_the_text_and_the_sources(self) -> None:
        self.customer_says("Giờ mở cửa?")
        self.customer_says("Và chủ nhật thì sao?", event_id="m2")
        draft_id = self.draft()
        (view,) = self.console.pending(OPERATOR_KEY)
        self.assertEqual(draft_id, view.draft_id)
        self.assertEqual(RECIPIENT, view.recipient)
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
        self.approve(first)  # approved drafts wait for the sender, not for a human
        self.assertEqual([second], [v.draft_id for v in self.console.pending(OPERATOR_KEY)])
        self.advisor.takeover(OTHER)
        self.assertEqual([], self.console.pending(OPERATOR_KEY))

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
        result = self.approve(draft_id)
        self.assertIs(DraftState.APPROVED, self.advisor.get_draft(draft_id).state)
        self.assertEqual((OutboxState.QUEUED, 1), (result.outbox_state, result.revision))
        self.assertEqual(1, len(self.store.list_outbox(OutboxState.QUEUED)))

    def test_the_text_approved_must_be_the_text_stored(self) -> None:
        self.customer_says("Giờ mở cửa?")
        draft_id = self.draft("Giá 100k")
        with self.assertRaisesRegex(ConsoleError, "content_mismatch"):
            self.approve(draft_id, content="Giá 120k (đã sửa, chưa lưu)")
        stored = self.advisor.get_draft(draft_id)
        self.assertEqual((DraftState.DRAFT, "Giá 100k"), (stored.state, stored.content))
        self.assertEqual((), self.store.list_outbox(OutboxState.QUEUED))
        # The same text in another Unicode form is the same text.
        self.approve(draft_id, content=unicodedata.normalize("NFD", "Giá 100k"))

    def test_approving_the_wrong_revision_or_recipient_is_refused(self) -> None:
        self.customer_says("Giờ mở cửa?")
        draft_id = self.draft()
        with self.assertRaisesRegex(ConsoleError, "stale_draft_revision"):
            self.approve(draft_id, revision=2)
        with self.assertRaisesRegex(ConsoleError, "recipient_mismatch"):
            self.approve(draft_id, recipient=OTHER)
        self.assertIs(DraftState.DRAFT, self.advisor.get_draft(draft_id).state)

    def test_a_draft_made_stale_by_a_new_message_cannot_be_approved(self) -> None:
        self.customer_says("Giờ mở cửa?")
        draft_id = self.draft()
        text = self.advisor.get_draft(draft_id).content
        self.customer_says("Hỏi lại", event_id="m2")
        with self.assertRaises(ConsoleError):
            self.approve(draft_id, content=text)
        self.assertEqual((), self.store.list_outbox(OutboxState.QUEUED))

    def test_editing_makes_a_new_revision_and_voids_the_old_approval(self) -> None:
        self.customer_says("Giờ mở cửa?")
        draft_id = self.draft()
        self.approve(draft_id)
        new_text = "Mở cửa 07:30–17:00."
        revised = self.console.revise(OPERATOR_KEY, draft_id, new_text, revision=1, recipient=KEY)
        self.assertEqual((2, new_text), (revised.revision, revised.content))
        stored = self.advisor.get_draft(draft_id)
        self.assertEqual((DraftState.DRAFT, None), (stored.state, stored.approval))
        with self.assertRaisesRegex(ConsoleError, "stale_draft_revision"):
            self.approve(draft_id, revision=1, content=new_text)  # the page still showed revision 1
        self.approve(draft_id, revision=2)

    def test_unknown_drafts_and_bad_input_have_their_own_errors(self) -> None:
        with self.assertRaisesRegex(ConsoleError, "unknown_draft"):
            self.console.approve(OPERATOR_KEY, "no-such-draft", revision=1, recipient=KEY, content="x")
        self.customer_says("Giờ mở cửa?")
        draft_id = self.draft()
        with self.assertRaises(ConsoleError):
            self.console.revise(OPERATOR_KEY, draft_id, "  ", revision=1, recipient=KEY)
        with self.assertRaisesRegex(ConsoleError, "bad_request"):
            self.console.approve(OPERATOR_KEY, draft_id, revision=1, recipient=KEY, content=5)  # type: ignore[arg-type]


class PageTests(unittest.TestCase):
    def test_the_page_only_draws_text_and_blocks_an_unsaved_edit_from_being_approved(self) -> None:
        for forbidden in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval("):
            self.assertNotIn(forbidden, _PAGE)
        self.assertIn("textContent", _PAGE)
        self.assertIn("buttons.approve.disabled = text.value !== d.content", _PAGE)
        self.assertIn("text.oninput = sync; sync();", _PAGE)  # re-checked on every edit and once at the start
        self.assertIn("content: text.value", _PAGE)  # the approval carries the text that was on screen


def exchange(port: int, data: bytes) -> bytes:
    """Send raw bytes and read until the server closes; a stalled server shows up as an empty answer."""
    chunks: list[bytes] = []
    with socket.create_connection(("127.0.0.1", port), timeout=5) as conn:
        conn.sendall(data)
        while True:
            try:
                chunk = conn.recv(4096)
            except (TimeoutError, ConnectionError):
                break
            if not chunk:
                break
            chunks.append(chunk)
    return b"".join(chunks)


def status_of(raw: bytes) -> int | None:
    return int(raw.split(b" ", 2)[1]) if raw.startswith(b"HTTP/") else None


class HttpCase(ConsoleCase):
    def setUp(self) -> None:
        super().setUp()
        patcher = mock.patch.object(webhook, "READ_TIMEOUT_SECONDS", 0.3)  # read when the server is built
        patcher.start()
        self.addCleanup(patcher.stop)
        self.server = make_console_server(self.console, port=0)
        self.server.timeout = 5
        self.addCleanup(self.server.server_close)
        self.port = self.server.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"

    def serve(self, *clients: Callable[[], Any]) -> list[Any]:
        """Run the clients on threads and serve that many requests here, with stderr captured."""
        results: list[Any] = [None] * len(clients)

        def run(index: int, client: Callable[[], Any]) -> None:
            results[index] = client()

        threads = [threading.Thread(target=run, args=(i, c)) for i, c in enumerate(clients)]
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            for thread in threads:
                thread.start()
                time.sleep(0.05)  # connect in order
            for _ in clients:
                self.server.handle_request()
            for thread in threads:
                thread.join(timeout=10)
        self.assertEqual("", stderr.getvalue())  # nothing about a request is ever printed
        return results

    def call(
        self, method: str, path: str, body: Any = None, token: str | None = OPERATOR_KEY
    ) -> tuple[int, Any, dict[str, str]]:
        data = None if body is None else json.dumps(body).encode("utf-8")
        headers = {} if token is None else {"Authorization": f"Bearer {token}"}
        # S310: máy chủ thử chỉ nghe loopback, địa chỉ do chính test dựng.
        request = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)  # noqa: S310

        def client() -> dict[str, Any]:
            result: dict[str, Any] = {}
            try:
                # S310: yêu cầu trỏ vào máy chủ loopback của chính test.
                with urllib.request.urlopen(request, timeout=5) as reply:  # noqa: S310
                    result.update(status=reply.status, raw=reply.read(), headers=dict(reply.headers))
            except urllib.error.HTTPError as error:
                with error:
                    result.update(status=error.code, raw=error.read(), headers=dict(error.headers))
            return result

        (result,) = self.serve(client)
        content_type = result["headers"].get("Content-Type", "")
        raw = result["raw"].decode("utf-8")
        return result["status"], (json.loads(raw) if "json" in content_type else raw), result["headers"]

    def raw_post(self, token: str | None, declared: bytes, body: bytes = b"") -> bytes:
        auth = b"" if token is None else f"Authorization: Bearer {token}\r\n".encode()
        head = (
            b"POST /api/drafts/x/approve HTTP/1.0\r\n" + auth + b"Content-Length: " + declared + b"\r\n\r\n"
        )
        (answer,) = self.serve(lambda: exchange(self.port, head + body))
        return answer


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
        self.assertIn("script-src 'nonce-", policy)
        self.assertNotIn("'unsafe-inline'", policy)
        self.assertEqual("no-store", headers["Cache-Control"])
        self.assertEqual("nosniff", headers["X-Content-Type-Options"])

    def test_the_nonce_is_new_for_every_page_load_and_matches_the_page(self) -> None:
        _, first, first_headers = self.call("GET", "/", token=None)
        _, second, second_headers = self.call("GET", "/", token=None)

        def nonce(headers: dict[str, str]) -> str:
            return headers["Content-Security-Policy"].split("script-src 'nonce-")[1].split("'")[0]

        self.assertNotEqual(nonce(first_headers), nonce(second_headers))
        self.assertIn(f'nonce="{nonce(first_headers)}"', first)
        self.assertIn(f'nonce="{nonce(second_headers)}"', second)

    def test_no_response_allows_another_origin_to_read_it(self) -> None:
        self.customer_says("Giờ mở cửa?")
        self.draft()
        for method, path, token in (
            ("GET", "/", None),
            ("GET", "/api/drafts", OPERATOR_KEY),
            ("GET", "/api/drafts", "wrong"),
            ("GET", "/nope", None),
            ("OPTIONS", "/api/drafts", None),
        ):
            with self.subTest(method=method, path=path):
                _, _, headers = self.call(method, path, token=token)
                self.assertFalse([h for h in headers if h.lower().startswith("access-control-")])

    def test_the_drafts_api_needs_a_bearer_token_and_lists_only_the_operators_tenants(self) -> None:
        self.customer_says("Giờ mở cửa?")
        self.draft()
        for token in (None, "wrong"):
            status, body, _ = self.call("GET", "/api/drafts", token=token)
            self.assertEqual((401, "unauthorized"), (status, body["error"]))
        status, body, headers = self.call("GET", "/api/drafts")
        self.assertEqual(200, status)
        self.assertEqual(["Mở cửa 08:00–17:00."], [item["content"] for item in body["drafts"]])
        self.assertEqual("no-store", headers["Cache-Control"])
        _, body, _ = self.call("GET", "/api/drafts", token=FOREIGN_KEY)
        self.assertEqual([], body["drafts"])

    def test_approve_and_revise_over_http_follow_the_same_rules(self) -> None:
        self.customer_says("Giờ mở cửa?")
        draft_id = self.draft()
        status, body, _ = self.call(
            "POST",
            f"/api/drafts/{draft_id}/revise",
            {"content": "Bản sửa", "revision": 1, "recipient": RECIPIENT},
        )
        self.assertEqual((200, 2), (status, body["revision"]))
        stale = {"revision": 1, "recipient": RECIPIENT, "content": "Bản sửa"}
        status, body, _ = self.call("POST", f"/api/drafts/{draft_id}/approve", stale)
        self.assertEqual((409, "stale_draft_revision"), (status, body["error"]))
        unsaved = {"revision": 2, "recipient": RECIPIENT, "content": "Bản sửa nữa, chưa lưu"}
        status, body, _ = self.call("POST", f"/api/drafts/{draft_id}/approve", unsaved)
        self.assertEqual((409, "content_mismatch"), (status, body["error"]))
        good = {"revision": 2, "recipient": RECIPIENT, "content": "Bản sửa"}
        status, body, _ = self.call("POST", f"/api/drafts/{draft_id}/approve", good)
        self.assertEqual((200, "queued"), (status, body["outbox_state"]))

    def test_an_operator_name_in_the_body_is_ignored_and_the_token_decides(self) -> None:
        self.customer_says("Giờ mở cửa?")
        draft_id = self.draft()
        body = {
            "revision": 1,
            "recipient": RECIPIENT,
            "content": "Mở cửa 08:00–17:00.",
            "approver_id": "boss",
        }
        status, _, _ = self.call("POST", f"/api/drafts/{draft_id}/approve", body, token=SECOND_KEY)
        self.assertEqual(200, status)
        approval = self.advisor.get_draft(draft_id).approval
        self.assertEqual("operator-c", approval.approver_id if approval else None)

    def test_another_tenants_draft_is_refused_over_http(self) -> None:
        self.customer_says("Hỏi giá", key=FOREIGN, event_id="f1")
        draft_id = self.draft("Của tenant B", key=FOREIGN)
        foreign = {**RECIPIENT, "tenant_id": "tenant-b", "channel_account_id": "account-b"}
        foreign |= {"conversation_id": "chat-9", "customer_id": "user-9"}
        body = {"revision": 1, "recipient": foreign, "content": "Của tenant B"}
        status, result, _ = self.call("POST", f"/api/drafts/{draft_id}/approve", body)
        self.assertEqual((403, "tenant_not_allowed"), (status, result["error"]))

    def test_bad_requests_get_clear_statuses(self) -> None:
        self.assertEqual(404, self.call("GET", "/api/nope")[0])
        self.assertEqual(404, self.call("POST", "/api/drafts/x/delete", {})[0])
        self.assertEqual(400, self.call("POST", "/api/drafts/x/approve", {"revision": "1"})[0])
        self.assertEqual(
            400, self.call("POST", "/api/drafts/x/approve", {"revision": 1, "recipient": RECIPIENT})[0]
        )
        self.assertEqual(405, self.call("PUT", "/api/drafts")[0])

    def test_head_has_no_body_and_a_broken_store_gives_a_fixed_503(self) -> None:
        (head,) = self.serve(lambda: exchange(self.port, b"HEAD /api/drafts HTTP/1.0\r\n\r\n"))
        self.assertEqual(405, status_of(head))
        self.assertTrue(head.endswith(b"\r\n\r\n"), "a HEAD answer carries no body")

        def broken(*args: object, **kwargs: object) -> object:
            raise RuntimeError("disk full: secret detail")

        self.advisor.pending_drafts = broken  # type: ignore[method-assign]
        status, body, _ = self.call("GET", "/api/drafts")
        self.assertEqual((503, "unavailable"), (status, body["error"]))
        self.assertNotIn("secret", json.dumps(body))

    def test_a_broken_store_during_a_post_gives_a_fixed_503(self) -> None:
        self.customer_says("Giờ mở cửa?")
        draft_id = self.draft()

        def broken(*args: object, **kwargs: object) -> object:
            raise RuntimeError("disk full: secret detail")

        self.advisor.approve_and_enqueue = broken  # type: ignore[method-assign]
        body = {"revision": 1, "recipient": RECIPIENT, "content": "Mở cửa 08:00–17:00."}
        status, result, _ = self.call("POST", f"/api/drafts/{draft_id}/approve", body)
        self.assertEqual((503, "unavailable"), (status, result["error"]))
        self.assertNotIn("secret", json.dumps(result))

    def test_the_server_only_binds_to_loopback(self) -> None:
        # S104: 0.0.0.0 là đầu vào xấu mà test chứng minh bị từ chối, không phải địa chỉ để bind.
        for host in ("0.0.0.0", "192.0.2.1", ""):  # noqa: S104
            with self.subTest(host=host), self.assertRaises(ValueError):
                make_console_server(self.console, host=host, port=0)


class HttpHardeningTests(HttpCase):
    def test_the_token_is_checked_before_the_body_is_read(self) -> None:
        answer = self.raw_post("wrong", b"100", b"only ten b")  # declares 100 bytes, sends 10
        self.assertEqual(401, status_of(answer))

    def test_a_missing_token_is_refused_before_any_body_work(self) -> None:
        self.assertEqual(401, status_of(self.raw_post(None, b"5", b"{}")))

    def test_odd_content_lengths_are_refused_cleanly(self) -> None:
        for name, declared in (
            ("unicode digit", "²".encode("latin-1")),
            ("huge", b"9" * 5000),
            ("minus", b"-1"),
        ):
            with self.subTest(case=name):
                self.assertEqual(400, status_of(self.raw_post(OPERATOR_KEY, declared)))

    def test_deeply_nested_json_is_a_bad_request_not_a_crash(self) -> None:
        body = b"[" * 60_000
        self.assertEqual(400, status_of(self.raw_post(OPERATOR_KEY, str(len(body)).encode(), body)))

    def test_a_stalled_body_is_cut_off_and_the_server_goes_on(self) -> None:
        stalled = self.raw_post(OPERATOR_KEY, b"100", b"only ten b")
        self.assertEqual(408, status_of(stalled))
        status, body, _ = self.call("GET", "/api/drafts")
        self.assertEqual((200, []), (status, body["drafts"]))


if __name__ == "__main__":
    unittest.main()
