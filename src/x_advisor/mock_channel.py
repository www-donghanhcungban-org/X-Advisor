"""A channel connector for tests and demos: it speaks a made-up JSON format and talks to nobody.

``MockChannel`` implements ``ChannelPort`` the way a real connector must: it authenticates inbound
events with a shared secret, binds every event to the tenant and account it was configured with
(never to values inside the payload), refuses event types the core cannot represent, and records
what it was asked to send instead of sending it. Real connectors authenticate with the scheme their
own channel documents; this one only shows the shape.
"""

from __future__ import annotations

import hmac
from collections.abc import Mapping
from typing import Any

from .contracts import ContractError
from .domain import ConversationKey, InboundEvent, OutboundMessage, SendReceipt, require_identifier

AUTH_HEADER = "x-mock-secret-token"


class MockChannel:
    kind = "mock"

    def __init__(self, secret: str, *, tenant_id: str, channel_account_id: str) -> None:
        if not isinstance(secret, str) or not secret or not secret.isascii():
            # HTTP header values reach the connector decoded as Latin-1, so only ASCII compares reliably.
            raise ValueError("secret must be a nonempty ASCII string")
        require_identifier(tenant_id, "tenant_id")
        require_identifier(channel_account_id, "channel_account_id")
        self._secret = secret.encode("utf-8")
        self._tenant_id = tenant_id
        self._channel_account_id = channel_account_id
        self.sent: list[OutboundMessage] = []

    def __repr__(self) -> str:
        # The secret is deliberately left out so it cannot reach a log through a repr.
        return f"MockChannel(tenant_id={self._tenant_id!r}, channel_account_id={self._channel_account_id!r})"

    def verify_inbound(self, headers: Mapping[str, str], body: bytes) -> bool:
        """Constant-time comparison of the presented token; header names are matched without case."""
        presented = next((value for name, value in headers.items() if name.lower() == AUTH_HEADER), None)
        if not isinstance(presented, str):
            return False
        # Compare bytes: ``compare_digest`` rejects non-ASCII ``str``; ``surrogatepass`` keeps a lone
        # surrogate from raising, so any mismatch is simply False.
        return hmac.compare_digest(presented.encode("utf-8", "surrogatepass"), self._secret)

    def normalize_inbound(self, raw: Mapping[str, Any]) -> InboundEvent:
        if raw.get("type") != "text":
            raise ContractError("unsupported event type")
        text = raw.get("text")
        if not isinstance(text, str):
            raise ContractError("the event has no text")
        for field in ("message_id", "chat_id", "user_id"):
            if not isinstance(raw.get(field), str):
                raise ContractError(f"{field} is missing")
        key = ConversationKey(
            self._tenant_id, self.kind, self._channel_account_id, raw["chat_id"], raw["user_id"]
        )
        return InboundEvent(key, raw["message_id"], text)

    def send(self, message: OutboundMessage) -> SendReceipt:
        self.sent.append(message)
        return SendReceipt(f"mock-{len(self.sent)}")
