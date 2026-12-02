"""Receive channel events: verify, store, acknowledge (ROADMAP P0 04, offline fixture level).

The receiver does four things and nothing else: authenticate the request with the channel,
turn it into an event, store the event and its job in one transaction, and answer. It never waits
for a model and has no way to reach one, so the acknowledgement time does not depend on how slow
inference is. An event the core cannot represent is acknowledged (so the channel stops resending
it) and counted in ``stats``, never dropped silently. Nothing from a request is written to a log.

``make_server`` listens on loopback only and handles one request at a time on the calling thread,
because ``SqliteStore`` must stay on the thread that created it. Exposing it to a network needs a
TLS reverse proxy in front and a real connector; both are outside this offline core.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

from .contracts import ChannelPort, ContractError
from .workflow import Advisor, EventConflictError

MAX_BODY_BYTES = 65_536
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost"})


@dataclass(frozen=True, slots=True)
class WebhookResponse:
    status: int
    outcome: str


class WebhookReceiver:
    def __init__(self, advisor: Advisor, channel: ChannelPort) -> None:
        if not isinstance(channel, ChannelPort):
            raise ValueError("channel must implement ChannelPort")
        self._advisor = advisor
        self._channel = channel
        self.stats: dict[str, int] = {}

    def _reply(self, status: int, outcome: str) -> WebhookResponse:
        self.stats[outcome] = self.stats.get(outcome, 0) + 1
        return WebhookResponse(status, outcome)

    def handle(self, headers: Mapping[str, str], body: bytes) -> WebhookResponse:
        """Handle one request. ``headers`` reach the channel with lowercase names."""
        if len(body) > MAX_BODY_BYTES:
            return self._reply(413, "too_large")
        lowered = {str(name).lower(): value for name, value in headers.items()}
        try:
            verified = self._channel.verify_inbound(lowered, body)
        # BLE001: có chủ ý; connector lỗi khi xác thực thì từ chối, không để lộ nội dung lỗi.
        except Exception:  # noqa: BLE001
            verified = False
        if not verified:
            return self._reply(401, "unauthorized")
        try:
            raw = json.loads(body.decode("utf-8"))
        except ValueError:  # includes UnicodeDecodeError and json.JSONDecodeError
            return self._reply(400, "bad_json")
        if not isinstance(raw, dict):
            return self._reply(400, "bad_json")
        try:
            event = self._channel.normalize_inbound(raw)
        except ContractError:
            return self._reply(200, "ignored_unsupported")
        except ValueError:
            return self._reply(200, "ignored_invalid")
        try:
            is_new = self._advisor.ingest(event)
        except EventConflictError:
            return self._reply(409, "conflict")
        except ValueError:
            return self._reply(200, "ignored_invalid")
        return self._reply(200, "accepted" if is_new else "duplicate")


def make_server(receiver: WebhookReceiver, host: str = "127.0.0.1", port: int = 0) -> HTTPServer:
    """HTTP server for ``POST /webhook``, loopback only; run it with ``handle_request``."""
    if host not in LOOPBACK_HOSTS:
        raise ValueError("the webhook receiver only listens on loopback; put a TLS reverse proxy in front")

    class Handler(BaseHTTPRequestHandler):
        server_version = "x-advisor-webhook"

        def log_message(self, format: str, *args: Any) -> None:
            return  # nothing from a request is logged

        def _answer(self, status: int, outcome: str) -> None:
            payload = json.dumps({"ok": status == 200, "outcome": outcome}).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_POST(self) -> None:
            if self.path != "/webhook":
                self._answer(404, "not_found")
                return
            declared = self.headers.get("Content-Length")
            if declared is None or not declared.isdigit():
                self._answer(411, "length_required")
                return
            length = int(declared)
            if length > MAX_BODY_BYTES:
                self.close_connection = True  # the body is never read
                self._answer(413, "too_large")
                return
            body = self.rfile.read(length)
            response = receiver.handle(dict(self.headers.items()), body)
            self._answer(response.status, response.outcome)

        def do_GET(self) -> None:
            self._answer(405, "method_not_allowed")

        do_PUT = do_DELETE = do_PATCH = do_HEAD = do_GET

    return HTTPServer((host, port), Handler)
