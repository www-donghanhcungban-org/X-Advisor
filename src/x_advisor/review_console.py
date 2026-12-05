"""A local console for the people who approve drafts (ROADMAP P0 10, offline fixture level).

``ReviewConsole`` is the logic: it maps a bearer token to an operator, lists the drafts waiting for a
human with the customer, the recent customer messages and the cited sources, and lets that operator
approve or edit one. Every decision names the revision and the recipient the operator saw; the
approver recorded is the operator behind the token, never a name the caller supplies. An edit makes a
new revision and voids the old approval.

``make_console_server`` serves it on loopback. The page it serves is static and carries no draft or
customer text; it fetches data through the authenticated JSON API and draws it with ``textContent``,
so customer text can never run as markup. Production use needs real operator accounts and TLS in
front; neither is part of this offline core.
"""

from __future__ import annotations

import hmac
import json
import secrets
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any
from urllib.parse import unquote

from . import webhook as _webhook
from .domain import ConversationKey, Draft, DraftState, UnknownDraftError, normalize_text, require_identifier
from .ops import OpsLog
from .outbox import OutboxState
from .policy import PolicyViolation
from .webhook import LOOPBACK_HOSTS, LengthError, QuietHTTPServer, declared_body_length
from .workflow import Advisor

_RECIPIENT_FIELDS = ("tenant_id", "channel", "channel_account_id", "conversation_id", "customer_id")


class ConsoleError(Exception):
    """A console request that cannot be done; ``status`` is the HTTP status and ``code`` the reason."""

    def __init__(self, status: int, code: str) -> None:
        self.status = status
        self.code = code
        super().__init__(code)


class ConsoleAuthError(ConsoleError):
    """The request has no valid operator token."""

    def __init__(self) -> None:
        super().__init__(401, "unauthorized")


@dataclass(frozen=True, slots=True)
class DraftView:
    """What the operator sees about one draft; ``stale`` means the conversation has moved on."""

    draft_id: str
    revision: int
    state: str
    recipient: dict[str, str]
    content: str
    customer_messages: list[str]
    sources: list[str]
    deployment_id: str
    model_id: str
    knowledge_revision: str
    conversation_version: int
    stale: bool

    def as_dict(self) -> dict[str, Any]:
        return {name: getattr(self, name) for name in self.__slots__}


@dataclass(frozen=True, slots=True)
class ApprovalResult:
    draft_id: str
    revision: int
    outbox_id: int
    outbox_state: OutboxState


def _recipient_dict(key: ConversationKey) -> dict[str, str]:
    return {name: getattr(key, name) for name in _RECIPIENT_FIELDS}


@dataclass(frozen=True)
class Operator:
    """A person who may review, and the tenants whose drafts they may see and decide.

    The scope is an explicit, nonempty set of tenant IDs; there is no wildcard.
    """

    operator_id: str
    tenant_ids: frozenset[str]

    def __post_init__(self) -> None:
        require_identifier(self.operator_id, "operator_id")
        if isinstance(self.tenant_ids, (str, bytes)):
            raise ValueError("tenant_ids must be a nonempty collection of tenant IDs")
        scope = frozenset(self.tenant_ids)  # materialize once: an iterator would be spent by the checks below
        if not scope:
            raise ValueError("tenant_ids must be a nonempty collection of tenant IDs")
        for tenant_id in scope:
            require_identifier(tenant_id, "tenant_id")
            if tenant_id == "*":
                raise ValueError("tenant_ids does not accept wildcard access")
        object.__setattr__(self, "tenant_ids", scope)


class ReviewConsole:
    """Review logic. With ``log`` and ``clock`` (milliseconds since the Unix epoch) given together, every
    approval, edit and failed sign-in is recorded for tracing; the log never receives a token."""

    def __init__(
        self,
        advisor: Advisor,
        *,
        operators: Mapping[str, Operator],
        recent_events: int = 5,
        log: OpsLog | None = None,
        clock: Callable[[], int] | None = None,
    ) -> None:
        if type(recent_events) is not int or recent_events < 1:
            raise ValueError("recent_events must be a positive integer")
        if (log is None) != (clock is None):
            raise ValueError("log and clock are given together or not at all")
        self._log = log
        self._clock = clock
        entries = []
        for token, operator in operators.items():
            if not isinstance(token, str) or not token or not token.isascii():
                # HTTP header values reach the console decoded as Latin-1, so only ASCII compares reliably.
                raise ValueError("operator tokens must be nonempty ASCII strings")
            if not isinstance(operator, Operator):
                raise ValueError("each operator must be an Operator")
            entries.append((token.encode("ascii"), operator))
        self._advisor = advisor
        self._operators = entries
        self._recent_events = recent_events

    def __repr__(self) -> str:
        return f"ReviewConsole(operators={len(self._operators)})"  # tokens never appear in a repr

    def authenticate(self, token: str | None) -> Operator:
        """The operator behind a token; raises ``ConsoleAuthError`` for anything else."""
        found: Operator | None = None
        if isinstance(token, str) and token:
            presented = token.encode("utf-8", "surrogatepass")  # a lone surrogate is a mismatch, not an error
            for known, operator in self._operators:  # every entry is compared, so a match does not exit early
                if hmac.compare_digest(presented, known):
                    found = operator
        if found is None:
            self._record("console.auth_failed")
            raise ConsoleAuthError
        return found

    def _record(self, kind: str, **fields: str | int | bool) -> None:
        if self._log is not None and self._clock is not None:
            self._log.record(kind, at_ms=self._clock(), **fields)

    @staticmethod
    def _require_scope(operator: Operator, tenant_id: str) -> None:
        if tenant_id not in operator.tenant_ids:
            raise ConsoleError(403, "tenant_not_allowed")

    def _require_visible(self, operator: Operator, draft_id: str) -> None:
        """A draft outside the operator's tenants looks exactly like a draft that does not exist."""
        try:
            draft = self._advisor.get_draft(draft_id)
        except UnknownDraftError:
            raise ConsoleError(404, "unknown_draft") from None
        if draft.key.tenant_id not in operator.tenant_ids:
            raise ConsoleError(404, "unknown_draft")

    def _view(self, draft: Draft) -> DraftView:
        conversation = self._advisor.get_conversation(draft.key)
        provenance = draft.provenance
        return DraftView(
            draft_id=draft.draft_id,
            revision=draft.revision,
            state=draft.state.value,
            recipient=_recipient_dict(draft.key),
            content=draft.content,
            customer_messages=[event.text for event in conversation.events[-self._recent_events :]],
            sources=list(provenance.source_refs) if provenance else [],
            deployment_id=provenance.deployment_id if provenance else "",
            model_id=provenance.model_id if provenance else "",
            knowledge_revision=provenance.knowledge_revision if provenance else "",
            conversation_version=draft.conversation_version,
            stale=draft.conversation_version != conversation.version,
        )

    def pending(self, token: str | None) -> list[DraftView]:
        """Drafts waiting for a human decision in the operator's tenants, oldest first."""
        operator = self.authenticate(token)
        return [
            self._view(d)
            for d in self._advisor.pending_drafts()
            if d.state is DraftState.DRAFT and d.key.tenant_id in operator.tenant_ids
        ]

    def approve(
        self,
        token: str | None,
        draft_id: str,
        *,
        revision: int,
        recipient: ConversationKey,
        content: str,
    ) -> ApprovalResult:
        """Approve what the operator saw: ``content`` must equal the stored text, or nothing is approved.

        This is what stops a page from approving text the operator has edited but not saved, which
        would send the old text while the screen shows the new one.
        """
        operator = self.authenticate(token)
        self._require_scope(operator, recipient.tenant_id)
        self._require_visible(operator, draft_id)
        if not isinstance(content, str):
            raise ConsoleError(400, "bad_request")
        stored = self._advisor.pending_drafts(recipient)
        shown = next((d for d in stored if d.draft_id == draft_id), None)
        if shown is not None and normalize_text(content) != shown.content:
            raise ConsoleError(409, "content_mismatch")
        try:
            approved, entry = self._advisor.approve_and_enqueue(
                draft_id, operator.operator_id, expected_revision=revision, expected_recipient=recipient
            )
        except UnknownDraftError:
            raise ConsoleError(404, "unknown_draft") from None
        except PolicyViolation as exc:
            raise ConsoleError(409, str(exc)) from None
        except ValueError:
            raise ConsoleError(400, "bad_request") from None
        self._record(
            "console.approve", operator_id=operator.operator_id, draft_id=draft_id, revision=approved.revision
        )
        return ApprovalResult(approved.draft_id, approved.revision, entry.outbox_id, entry.state)

    def revise(
        self, token: str | None, draft_id: str, content: str, *, revision: int, recipient: ConversationKey
    ) -> DraftView:
        operator = self.authenticate(token)
        self._require_scope(operator, recipient.tenant_id)
        self._require_visible(operator, draft_id)
        try:
            revised = self._advisor.revise_draft(
                draft_id, content, expected_revision=revision, expected_recipient=recipient
            )
        except UnknownDraftError:
            raise ConsoleError(404, "unknown_draft") from None
        except PolicyViolation as exc:
            raise ConsoleError(409, str(exc)) from None
        except ValueError:
            raise ConsoleError(400, "bad_request") from None
        self._record(
            "console.revise", operator_id=operator.operator_id, draft_id=draft_id, revision=revised.revision
        )
        return self._view(revised)


_PAGE = """<!doctype html>
<html lang="vi"><head><meta charset="utf-8"><title>X-Advisor — duyệt nháp</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style nonce="{nonce}">
body{{font:16px/1.5 system-ui,sans-serif;margin:1rem auto;max-width:48rem;padding:0 1rem}}
.draft{{border:1px solid #999;border-radius:6px;margin:1rem 0;padding:.75rem}}
.stale{{border-color:#b00}} textarea{{width:100%;min-height:5rem}} button{{margin-right:.5rem}}
</style></head><body>
<h1>Duyệt nháp</h1>
<label>Token người duyệt <input id="token" type="password" autocomplete="off"></label>
<button id="load">Tải danh sách</button> <span id="status" role="status"></span>
<div id="list"></div>
<script nonce="{nonce}">
const $ = (id) => document.getElementById(id);
const headers = () => ({{"Authorization": "Bearer " + $("token").value, "Content-Type": "application/json"}});
async function call(method, path, body) {{
  const options = {{method, headers: headers(), body: body ? JSON.stringify(body) : undefined}};
  const reply = await fetch(path, options);
  const data = await reply.json();
  if (!reply.ok) throw new Error(data.error || reply.status);
  return data;
}}
function line(parent, label, text) {{
  const p = document.createElement("p"); p.textContent = label + ": " + text; parent.appendChild(p);
}}
function render(drafts) {{
  const list = $("list"); list.replaceChildren();
  for (const d of drafts) {{
    const box = document.createElement("div"); box.className = "draft" + (d.stale ? " stale" : "");
    line(box, "Khách", d.recipient.customer_id + " / " + d.recipient.conversation_id);
    line(box, "Tin gần đây", d.customer_messages.join(" | "));
    line(box, "Căn cứ", d.sources.join(", ") || "(không có)");
    line(box, "Mô hình", d.model_id + " · tri thức " + d.knowledge_revision);
    const text = document.createElement("textarea"); text.value = d.content; box.appendChild(text);
    const buttons = {{}};
    const sync = () => {{ buttons.approve.disabled = text.value !== d.content; }};
    const send = (kind) => async () => {{
      try {{
        const body = {{revision: d.revision, recipient: d.recipient, content: text.value}};
        await call("POST", "/api/drafts/" + encodeURIComponent(d.draft_id) + "/" + kind, body);
        $("status").textContent = kind === "approve" ? "Đã duyệt" : "Đã sửa";
        load();
      }} catch (e) {{ $("status").textContent = "Lỗi: " + e.message; }}
    }};
    for (const [kind, label] of [["approve", "Duyệt và gửi"], ["revise", "Lưu bản sửa"]]) {{
      const b = document.createElement("button");
      b.textContent = label; b.onclick = send(kind); buttons[kind] = b; box.appendChild(b);
    }}
    text.oninput = sync; sync();
    list.appendChild(box);
  }}
}}
async function load() {{
  try {{ render((await call("GET", "/api/drafts")).drafts); $("status").textContent = ""; }}
  catch (e) {{ $("status").textContent = "Lỗi: " + e.message; }}
}}
$("load").onclick = load;
</script></body></html>
"""


def make_console_server(console: ReviewConsole, host: str = "127.0.0.1", port: int = 0) -> HTTPServer:
    """HTTP server for the console, loopback only; run it with ``handle_request``."""
    if host not in LOOPBACK_HOSTS:
        raise ValueError("the review console only listens on loopback; put a TLS reverse proxy in front")

    class Handler(BaseHTTPRequestHandler):
        server_version = "x-advisor-console"
        sys_version = ""
        timeout = _webhook.READ_TIMEOUT_SECONDS  # read when the server is built, so one setting serves both

        def log_message(self, format: str, *args: Any) -> None:
            return  # nothing from a request is logged

        def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
            self._json(code, {"error": "error"})  # the stdlib's HTML error page would leak its own wording

        def _send(
            self, status: int, body: bytes, content_type: str, extra: Mapping[str, str] | None = None
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for name, value in (extra or {}).items():
                self.send_header(name, value)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, status: int, payload: Mapping[str, Any]) -> None:
            self._send(status, json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json")

        def _token(self) -> str | None:
            header = self.headers.get("Authorization", "")
            return header[7:] if header.startswith("Bearer ") else None

        def _recipient(self, raw: Any) -> ConversationKey:
            if not isinstance(raw, dict) or set(raw) != set(_RECIPIENT_FIELDS):
                raise ConsoleError(400, "bad_request")
            try:
                return ConversationKey(**{name: raw[name] for name in _RECIPIENT_FIELDS})
            except (TypeError, ValueError):
                raise ConsoleError(400, "bad_request") from None

        def _body(self) -> dict[str, Any]:
            try:
                length = declared_body_length(self.headers)
            except LengthError as error:
                self.close_connection = True  # the body is never read
                raise ConsoleError(error.status, error.outcome) from None
            try:
                data = json.loads(self.rfile.read(length).decode("utf-8"))
            except OSError:  # includes the read timeout: a client that stalls is dropped
                self.close_connection = True
                raise ConsoleError(408, "timeout") from None
            except (ValueError, RecursionError):
                raise ConsoleError(400, "bad_request") from None
            if not isinstance(data, dict):
                raise ConsoleError(400, "bad_request")
            return data

        def do_GET(self) -> None:
            try:
                if self.path == "/":
                    nonce = secrets.token_urlsafe(16)
                    policy = (
                        f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
                        "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
                    )
                    page = _PAGE.format(nonce=nonce).encode("utf-8")
                    self._send(200, page, "text/html; charset=utf-8", {"Content-Security-Policy": policy})
                elif self.path == "/api/drafts":
                    views = console.pending(self._token())
                    self._json(200, {"drafts": [view.as_dict() for view in views]})
                else:
                    self._json(404, {"error": "not_found"})
            except ConsoleError as error:
                self._json(error.status, {"error": error.code})
            # BLE001: có chủ ý; lỗi lạ trả mã cố định, không lộ nội dung lỗi.
            except Exception:  # noqa: BLE001
                self._json(503, {"error": "unavailable"})

        def do_POST(self) -> None:
            parts = [unquote(part) for part in self.path.strip("/").split("/")]
            try:
                if len(parts) != 4 or parts[:2] != ["api", "drafts"] or parts[3] not in ("approve", "revise"):
                    raise ConsoleError(404, "not_found")
                token = self._token()
                console.authenticate(token)  # authenticate before reading or judging the body
                body = self._body()
                revision = body.get("revision")
                if type(revision) is not int:
                    raise ConsoleError(400, "bad_request")
                recipient = self._recipient(body.get("recipient"))
                if parts[3] == "approve":
                    shown = body.get("content")
                    if not isinstance(shown, str):
                        raise ConsoleError(400, "bad_request")
                    result = console.approve(
                        token, parts[2], revision=revision, recipient=recipient, content=shown
                    )
                    self._json(
                        200,
                        {
                            "draft_id": result.draft_id,
                            "revision": result.revision,
                            "outbox_id": result.outbox_id,
                            "outbox_state": result.outbox_state.value,
                        },
                    )
                else:
                    content = body.get("content")
                    if not isinstance(content, str):
                        raise ConsoleError(400, "bad_request")
                    view = console.revise(token, parts[2], content, revision=revision, recipient=recipient)
                    self._json(200, view.as_dict())
            except ConsoleError as error:
                self._json(error.status, {"error": error.code})
            # BLE001: có chủ ý; lỗi lạ (ví dụ kho hỏng) trả mã cố định, không lộ nội dung lỗi.
            except Exception:  # noqa: BLE001
                self._json(503, {"error": "unavailable"})

        def _not_allowed(self) -> None:
            self._json(405, {"error": "method_not_allowed"})

        do_PUT = do_DELETE = do_PATCH = do_HEAD = _not_allowed

    return QuietHTTPServer((host, port), Handler)
