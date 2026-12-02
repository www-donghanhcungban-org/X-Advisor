"""Receive channel events: verify, store, acknowledge (ROADMAP P0 04, offline fixture level).

The receiver does four things and nothing else: authenticate the request with the channel,
turn it into an event, store the event and its job in one transaction, and answer. It never waits
for a model and has no way to reach one, so the acknowledgement time does not depend on how slow
inference is. An event the core cannot represent is acknowledged (so the channel stops resending
it) and counted in ``stats``, never dropped silently. Nothing from a request is written to a log.

``make_server`` listens on loopback only and handles one request at a time on the calling thread,
because ``SqliteStore`` must stay on the thread that created it. A client that sends nothing is cut off
after ``READ_TIMEOUT_SECONDS``. The timeout applies to each read, not to a whole request, so a client that
trickles bytes slowly can still hold the server; a reverse proxy that buffers the whole request before
passing it on removes that, and exposing the server to a network needs one (with TLS) and a real
connector, both outside this offline core.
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
READ_TIMEOUT_SECONDS = 5.0
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost"})
_MAX_LENGTH_DIGITS = len(str(MAX_BODY_BYTES)) + 1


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
        """Handle one request. ``headers`` reach the channel with lowercase names.

        Only a connector that answers exactly ``True`` authenticates a request. A failure inside the
        connector or the store gives a fixed outcome (``connector_error``, ``unavailable``) and a
        non-2xx status, so the channel resends; nothing from the exception is returned.
        """
        if len(body) > MAX_BODY_BYTES:
            return self._reply(413, "too_large")
        lowered = {str(name).lower(): value for name, value in headers.items()}
        try:
            verified = self._channel.verify_inbound(lowered, body)
        # BLE001: có chủ ý; connector lỗi khi xác thực thì từ chối, không để lộ nội dung lỗi.
        except Exception:  # noqa: BLE001
            verified = False
        if verified is not True:
            return self._reply(401, "unauthorized")
        try:
            raw = json.loads(body.decode("utf-8"))
        except (ValueError, RecursionError):  # includes UnicodeDecodeError, JSONDecodeError and deep nesting
            return self._reply(400, "bad_json")
        if not isinstance(raw, dict):
            return self._reply(400, "bad_json")
        try:
            event = self._channel.normalize_inbound(raw)
        except ContractError:
            return self._reply(200, "ignored_unsupported")
        except ValueError:
            return self._reply(200, "ignored_invalid")
        # BLE001: có chủ ý; lỗi lạ của connector trả mã cố định để kênh gửi lại, không lộ nội dung lỗi.
        except Exception:  # noqa: BLE001
            return self._reply(500, "connector_error")
        try:
            is_new = self._advisor.ingest(event)
        except EventConflictError:
            # Acknowledged so the channel stops resending; the stored event is untouched, the count is kept.
            return self._reply(200, "conflict")
        except ValueError:
            return self._reply(200, "ignored_invalid")
        # BLE001: có chủ ý; kho lỗi thì trả 503 để kênh gửi lại, không lộ nội dung lỗi.
        except Exception:  # noqa: BLE001
            return self._reply(503, "unavailable")
        return self._reply(200, "accepted" if is_new else "duplicate")


class QuietHTTPServer(HTTPServer):
    """An ``HTTPServer`` that prints nothing about a failed request (the default prints a traceback)."""

    def handle_error(self, request: Any, client_address: Any) -> None:
        return


class LengthError(Exception):
    """A request's declared body length is missing, malformed or too large; carries the answer to give."""

    def __init__(self, status: int, outcome: str) -> None:
        self.status = status
        self.outcome = outcome
        super().__init__(outcome)


def declared_body_length(headers: Any) -> int:
    """The body length a request declares, or ``LengthError``.

    Refused: a missing length (411), a repeated length, any ``Transfer-Encoding`` and anything that is not
    plain ASCII digits (400), and a length above ``MAX_BODY_BYTES`` (413).
    """
    lengths = headers.get_all("Content-Length") or []
    if len(lengths) > 1 or "Transfer-Encoding" in headers:
        raise LengthError(400, "bad_length")
    if not lengths:
        raise LengthError(411, "length_required")
    declared = lengths[0]
    if not (declared.isascii() and declared.isdigit()) or len(declared) > _MAX_LENGTH_DIGITS:
        raise LengthError(400, "bad_length")
    if int(declared) > MAX_BODY_BYTES:
        raise LengthError(413, "too_large")
    return int(declared)


def make_server(receiver: WebhookReceiver, host: str = "127.0.0.1", port: int = 0) -> HTTPServer:
    """HTTP server for ``POST /webhook``, loopback only; run it with ``handle_request``."""
    if host not in LOOPBACK_HOSTS:
        raise ValueError("the webhook receiver only listens on loopback; put a TLS reverse proxy in front")

    class Handler(BaseHTTPRequestHandler):
        server_version = "x-advisor-webhook"
        sys_version = ""
        timeout = READ_TIMEOUT_SECONDS

        def log_message(self, format: str, *args: Any) -> None:
            return  # nothing from a request is logged

        def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
            self._answer(code, "error")  # the stdlib's HTML error page would leak its own wording

        def _answer(self, status: int, outcome: str) -> None:
            payload = json.dumps({"ok": status == 200, "outcome": outcome}).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(payload)

        def do_POST(self) -> None:
            if self.path != "/webhook":
                self._answer(404, "not_found")
                return
            try:
                length = declared_body_length(self.headers)
            except LengthError as error:
                self.close_connection = True  # the body is never read
                self._answer(error.status, error.outcome)
                return
            try:
                body = self.rfile.read(length)
            except OSError:  # includes the read timeout: a client that stalls is dropped
                self.close_connection = True
                return
            response = receiver.handle(dict(self.headers.items()), body)
            self._answer(response.status, response.outcome)

        def do_GET(self) -> None:
            self._answer(405, "method_not_allowed")

        do_PUT = do_DELETE = do_PATCH = do_HEAD = do_GET

    return QuietHTTPServer((host, port), Handler)
