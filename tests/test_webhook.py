"""Webhook receiver: verify, store, ACK; never wait for a model (ROADMAP P0 04, offline fixture level)."""

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import x_advisor
from x_advisor import Advisor, ConversationKey, InMemoryStore, JobState, SqliteStore
from x_advisor.mock_channel import AUTH_HEADER, MockChannel
from x_advisor.webhook import MAX_BODY_BYTES, WebhookReceiver, make_server

SHARED_KEY = "s3cret-token-for-tests"
KEY = ConversationKey("tenant-a", "mock", "account-a", "chat-1", "user-1")


def payload(**overrides: Any) -> bytes:
    data: dict[str, Any] = {
        "type": "text",
        "message_id": "m1",
        "chat_id": "chat-1",
        "user_id": "user-1",
        "text": "Cho tôi hỏi giờ mở cửa?",
    }
    data.update(overrides)
    return json.dumps(data, ensure_ascii=False).encode("utf-8")


def headers(credential: str | None = SHARED_KEY) -> dict[str, str]:
    return {} if credential is None else {AUTH_HEADER: credential}


class ReceiverCase(unittest.TestCase):
    def make_store(self) -> InMemoryStore | SqliteStore:
        return InMemoryStore()

    def setUp(self) -> None:
        self.store = self.make_store()
        self.advisor = Advisor(self.store)
        self.channel = MockChannel(SHARED_KEY, tenant_id="tenant-a", channel_account_id="account-a")
        self.receiver = WebhookReceiver(self.advisor, self.channel)

    def queued(self) -> list[str]:
        return [job.event_id for job in self.store.list_jobs(JobState.QUEUED)]


class AcceptanceTests(ReceiverCase):
    def test_a_valid_event_is_stored_and_queued_before_the_ack(self) -> None:
        response = self.receiver.handle(headers(), payload())
        self.assertEqual((200, "accepted"), (response.status, response.outcome))
        self.assertEqual("Cho tôi hỏi giờ mở cửa?", self.advisor.get_conversation(KEY).events[0].text)
        self.assertEqual(["m1"], self.queued())

    def test_a_replayed_event_is_acknowledged_without_a_second_job(self) -> None:
        self.receiver.handle(headers(), payload())
        again = self.receiver.handle(headers(), payload())
        self.assertEqual((200, "duplicate"), (again.status, again.outcome))
        self.assertEqual(["m1"], self.queued())
        self.assertEqual(1, len(self.advisor.get_conversation(KEY).events))

    def test_a_reused_event_id_with_other_content_is_a_conflict_and_changes_nothing(self) -> None:
        self.receiver.handle(headers(), payload())
        clash = self.receiver.handle(headers(), payload(text="Nội dung khác hẳn"))
        self.assertEqual((409, "conflict"), (clash.status, clash.outcome))
        self.assertEqual("Cho tôi hỏi giờ mở cửa?", self.advisor.get_conversation(KEY).events[0].text)

    def test_the_tenant_comes_from_the_channel_setup_never_from_the_payload(self) -> None:
        response = self.receiver.handle(
            headers(), payload(tenant_id="tenant-evil", channel_account_id="account-evil", message_id="m2")
        )
        self.assertEqual(200, response.status)
        self.assertEqual(["m2"], self.queued())
        self.assertEqual("tenant-a", self.store.list_jobs(JobState.QUEUED)[0].key.tenant_id)
        with self.assertRaises(x_advisor.UnknownConversationError):
            self.advisor.get_conversation(
                ConversationKey("tenant-evil", "mock", "account-evil", "chat-1", "user-1")
            )


class RejectionTests(ReceiverCase):
    def test_a_missing_or_wrong_secret_is_refused_and_nothing_is_stored(self) -> None:
        for bad in (None, "", "wrong", SHARED_KEY + "x", SHARED_KEY[:-1], "é" * len(SHARED_KEY)):
            with self.subTest(credential=bad):
                response = self.receiver.handle(headers(bad), payload())
                self.assertEqual((401, "unauthorized"), (response.status, response.outcome))
        self.assertEqual([], self.queued())
        self.assertEqual(6, self.receiver.stats["unauthorized"])

    def test_header_names_match_case_insensitively(self) -> None:
        response = self.receiver.handle({AUTH_HEADER.upper(): SHARED_KEY}, payload())
        self.assertEqual(200, response.status)

    def test_the_secret_never_appears_in_a_repr_or_a_response(self) -> None:
        self.assertNotIn(SHARED_KEY, repr(self.channel))
        response = self.receiver.handle(headers("wrong"), payload())
        self.assertNotIn(SHARED_KEY, repr(response))

    def test_malformed_bodies_are_refused_with_a_clear_status(self) -> None:
        cases = {
            "not json": (b"{", 400, "bad_json"),
            "json but not an object": (b"[1, 2]", 400, "bad_json"),
            "not utf-8": (b"\xff\xfe\x00", 400, "bad_json"),
            "too large": (b" " * (MAX_BODY_BYTES + 1), 413, "too_large"),
        }
        for name, (body, status, outcome) in cases.items():
            with self.subTest(case=name):
                response = self.receiver.handle(headers(), body)
                self.assertEqual((status, outcome), (response.status, response.outcome))
        self.assertEqual([], self.queued())

    def test_the_size_limit_is_checked_before_the_secret_work(self) -> None:
        response = self.receiver.handle(headers("wrong"), b" " * (MAX_BODY_BYTES + 1))
        self.assertEqual(413, response.status)


class UnsupportedEventTests(ReceiverCase):
    def test_events_the_core_cannot_represent_are_acknowledged_and_counted_not_silently_lost(self) -> None:
        for raw in (
            payload(type="sticker", text=""),
            payload(type="image"),
            json.dumps({"type": "text", "message_id": "m9", "chat_id": "c", "user_id": "u"}).encode(),
        ):
            response = self.receiver.handle(headers(), raw)
            self.assertEqual((200, "ignored_unsupported"), (response.status, response.outcome))
        self.assertEqual(3, self.receiver.stats["ignored_unsupported"])
        self.assertEqual([], self.queued())

    def test_blank_text_is_acknowledged_as_invalid_and_stores_nothing(self) -> None:
        response = self.receiver.handle(headers(), payload(text="   ", message_id="m3"))
        self.assertEqual((200, "ignored_invalid"), (response.status, response.outcome))
        self.assertEqual([], self.queued())
        self.assertEqual(1, self.receiver.stats["ignored_invalid"])


class BoundaryTests(ReceiverCase):
    def test_the_receiver_has_no_path_to_a_model_or_a_sender(self) -> None:
        source = (Path(x_advisor.__file__).parent / "webhook.py").read_text(encoding="utf-8")
        for word in ("Router", "ModelAdapter", "Provider", ".generate(", ".send(", "dispatch_next"):
            self.assertNotIn(word, source)

    def test_importing_the_package_does_not_load_the_http_server(self) -> None:
        code = "import sys, x_advisor; assert 'http.server' not in sys.modules, 'http.server loaded'"
        src = str(Path(x_advisor.__file__).resolve().parent.parent)
        result = subprocess.run(
            [sys.executable, "-c", code],
            env={**os.environ, "PYTHONPATH": src},
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(("", 0), (result.stderr, result.returncode))


class DurableAckTests(unittest.TestCase):
    def test_the_ack_is_fast_and_the_event_survives_a_restart(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "inbox.sqlite3"
            store = SqliteStore(path)
            receiver = WebhookReceiver(
                Advisor(store), MockChannel(SHARED_KEY, tenant_id="tenant-a", channel_account_id="account-a")
            )
            started = time.monotonic()
            response = receiver.handle(headers(), payload())
            elapsed = time.monotonic() - started
            self.assertEqual(200, response.status)
            self.assertLess(elapsed, 0.5)  # ROADMAP: the channel waits at most 2 s; the target here is 500 ms
            store.close()

            reopened = SqliteStore(path)
            self.addCleanup(reopened.close)
            self.assertEqual(["m1"], [job.event_id for job in reopened.list_jobs(JobState.QUEUED)])


class HttpServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = InMemoryStore()
        channel = MockChannel(SHARED_KEY, tenant_id="tenant-a", channel_account_id="account-a")
        self.receiver = WebhookReceiver(Advisor(self.store), channel)
        self.server = make_server(self.receiver, port=0)
        self.server.timeout = 5
        self.addCleanup(self.server.server_close)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/webhook"

    def call(self, request: urllib.request.Request) -> tuple[int, dict[str, Any]]:
        """Serve exactly one request on this thread (the store stays on it) while a client thread sends it."""
        result: dict[str, Any] = {}

        def client() -> None:
            try:
                # S310: máy chủ thử chỉ nghe loopback, địa chỉ do chính test dựng.
                with urllib.request.urlopen(request, timeout=5) as reply:  # noqa: S310
                    result["status"], result["body"] = reply.status, json.loads(reply.read())
            except urllib.error.HTTPError as error:
                with error:  # closes the response so no socket is left to the garbage collector
                    result["status"], result["body"] = error.code, json.loads(error.read() or b"{}")

        thread = threading.Thread(target=client)
        thread.start()
        self.server.handle_request()
        thread.join(timeout=10)
        return result["status"], result["body"]

    def post(
        self, body: bytes, credential: str | None = SHARED_KEY, path: str = "/webhook"
    ) -> tuple[int, dict[str, Any]]:
        # S310: máy chủ thử chỉ nghe loopback, địa chỉ do chính test dựng.
        request = urllib.request.Request(  # noqa: S310
            self.url.replace("/webhook", path), data=body, method="POST", headers=headers(credential)
        )
        return self.call(request)

    def test_a_post_with_the_secret_is_accepted_over_http(self) -> None:
        status, body = self.post(payload())
        self.assertEqual((200, True, "accepted"), (status, body["ok"], body["outcome"]))
        self.assertEqual(["m1"], [job.event_id for job in self.store.list_jobs(JobState.QUEUED)])

    def test_a_wrong_secret_gets_401_and_stores_nothing(self) -> None:
        status, body = self.post(payload(), credential="wrong")
        self.assertEqual((401, False), (status, body["ok"]))
        self.assertEqual((), self.store.list_jobs(JobState.QUEUED))

    def test_other_paths_and_methods_are_refused(self) -> None:
        self.assertEqual(404, self.post(payload(), path="/elsewhere")[0])
        # S310: máy chủ thử chỉ nghe loopback, địa chỉ do chính test dựng.
        request = urllib.request.Request(self.url, method="GET")  # noqa: S310
        self.assertEqual(405, self.call(request)[0])

    def test_a_declared_body_over_the_limit_is_refused_without_reading_it(self) -> None:
        # S310: máy chủ thử chỉ nghe loopback, địa chỉ do chính test dựng.
        request = urllib.request.Request(  # noqa: S310
            self.url,
            data=b"{}",
            method="POST",
            headers={**headers(), "Content-Length": str(MAX_BODY_BYTES + 1)},
        )
        # urllib declares a huge length but sends two bytes; the server must answer without waiting for more.
        self.assertEqual(413, self.call(request)[0])

    def test_the_server_only_binds_to_loopback(self) -> None:
        # S104: chuỗi 0.0.0.0 là đầu vào xấu mà test chứng minh bị từ chối, không phải địa chỉ để bind.
        for host in ("0.0.0.0", "192.0.2.1", "example.invalid", ""):  # noqa: S104
            with self.subTest(host=host), self.assertRaises(ValueError):
                make_server(self.receiver, host=host, port=0)


if __name__ == "__main__":
    unittest.main()
