"""Offline demonstration: no network, real AI, or customer messaging."""

from __future__ import annotations

import argparse
import itertools
import json
import sqlite3
from collections.abc import Sequence
from importlib import metadata
from pathlib import Path
from uuid import uuid4

from .domain import (
    ConversationKey,
    DraftState,
    InboundEvent,
    OutboundMessage,
    Provenance,
    SendReceipt,
)
from .knowledge import EntryKind, KnowledgeBase, KnowledgeEntry, SourceGuard
from .mock_channel import AUTH_HEADER, MockChannel
from .models import (
    DataClass,
    Deployment,
    DeploymentRegistry,
    EntitlementStatus,
    ExecutionLocation,
    RequestRequirements,
    Transport,
)
from .ops import OpsLog, trace_draft
from .pipeline import KnowledgeAnswerer, Pipeline
from .policy import PolicyViolation
from .providers import GenerationRequest, MockProvider
from .router import Router
from .sqlite_store import SqliteStore
from .validator import Validator
from .webhook import WebhookReceiver
from .workflow import Advisor, InMemoryAdvisor


class DemoSender:
    """Collect synthetic messages in memory; never contact a messaging service."""

    def __init__(self) -> None:
        self.messages: list[OutboundMessage] = []

    def send(self, message: OutboundMessage) -> SendReceipt:
        self.messages.append(message)
        return SendReceipt(f"demo-receipt-{len(self.messages)}")


def demo_registry() -> DeploymentRegistry:
    """Built-in configuration keeps an installed demo independent of the cwd."""
    return DeploymentRegistry(
        (
            Deployment(
                id="demo-mock",
                provider="mock",
                model_id="deterministic-template-not-ai",
                transport=Transport.LOCAL,
                execution_location=ExecutionLocation.LOCAL,
                enabled=True,
                entitlement_status=EntitlementStatus.VERIFIED,
                allowed_tenants=frozenset({"demo"}),
                allowed_data_classes=frozenset({DataClass.PUBLIC, DataClass.INTERNAL}),
                supports_structured_output=True,
                entitlement_note="Built-in offline test double; no real model or customer traffic.",
            ),
        )
    )


def run_demo(config_path: Path | None = None, db_path: Path | None = None) -> dict[str, object]:
    """Run the synthetic flow in memory, or on a SQLite file that holds only demo data."""
    if db_path is None:
        return _run_demo(config_path, InMemoryAdvisor(id_factory=lambda: "draft-demo"), "demo")
    run_id = uuid4().hex[:8]
    with SqliteStore(db_path) as store:
        foreign = store.tenant_ids() - {"demo"}
        if foreign:
            raise ValueError("database holds non-demo tenants; refusing to write demo data into it")
        advisor = Advisor(store, id_factory=lambda: f"draft-demo-{run_id}")
        try:
            return _run_demo(config_path, advisor, run_id, storage="sqlite")
        finally:
            # The switch is persistent: never leave dispatch enabled in the file.
            advisor.set_kill_switch(True)


def _run_demo(
    config_path: Path | None,
    advisor: Advisor,
    run_id: str,
    *,
    storage: str = "memory",
) -> dict[str, object]:
    registry = DeploymentRegistry.from_json_file(config_path) if config_path is not None else demo_registry()
    requirements = RequestRequirements(
        tenant_id="demo",
        data_class=DataClass.PUBLIC,
        local_only=True,
        requires_structured_output=True,
    )
    deployment = registry.select(requirements)
    provider = MockProvider(deployment)
    key = ConversationKey("demo", "mock", "account-demo", f"chat-{run_id}", "customer-demo")
    event = InboundEvent(key, f"event-{run_id}", "Khách mẫu hỏi giờ tư vấn.")
    advisor.receive(event)
    duplicate_ignored = not advisor.receive(event)
    context_version = advisor.get_conversation(key).version

    proposal = provider.generate(
        GenerationRequest(
            requirements=requirements,
            prompt=event.text,
            evidence_text="Giờ tư vấn trong ví dụ: 08:00–17:00. Đây là dữ liệu giả lập.",
        )
    )
    draft = advisor.create_draft(
        key,
        proposal.reply_text,
        expected_conversation_version=context_version,
        provenance=Provenance(
            tenant_id=requirements.tenant_id,
            deployment_id=deployment.id,
            model_id=deployment.model_id,
            prompt_version="demo-none",
            knowledge_revision="demo-inline",
        ),
    )
    advisor.approve(
        draft.draft_id,
        "operator-demo",
        expected_revision=draft.revision,
        expected_recipient=key,
    )
    advisor.set_kill_switch(False)
    sender = DemoSender()
    result = advisor.send(draft.draft_id, sender, expected_recipient=key)
    if result.state is not DraftState.SENT or len(sender.messages) != 1:
        raise RuntimeError("Offline workflow did not produce exactly one demo receipt")
    return {
        "mode": "offline-demo",
        "storage": storage,
        "is_real_ai": False,
        "external_messages_sent": 0,
        "deployment_id": proposal.deployment_id,
        "duplicate_event_ignored": duplicate_ignored,
        "conversation_version": context_version,
        "draft_revision": result.revision,
        "state": result.state.value,
        "demo_receipt": result.provider_message_id,
        "reply_text": result.content,
        "note": "SENT chỉ là xác nhận của sender giả lập; không có tin nhắn thật nào được gửi.",
    }


_DEMO_KEY = "demo-only-key"


def run_pipeline_demo() -> dict[str, object]:
    """Run the whole synthetic flow in memory: event, cited draft, approval, send, handoff, newer message.

    Everything is made up and local: a channel that records instead of sending, a knowledge lookup that
    is not an AI, and fixed timestamps. Nothing leaves the process.
    """
    ids = itertools.count(1)
    knowledge = KnowledgeBase()
    now = 1_000
    advisor = InMemoryAdvisor(
        id_factory=lambda: f"draft-demo-{next(ids)}",
        source_guard=SourceGuard(knowledge, lambda: now),
    )
    advisor.set_kill_switch(False)
    knowledge.add(
        KnowledgeEntry(
            "demo",
            "hours",
            EntryKind.FAQ,
            1,
            "Giờ mở cửa",
            "Cửa hàng mở cửa 08:00–17:00 mỗi ngày.",
            0,
            "demo-owner",
        )
    )
    knowledge.add(
        KnowledgeEntry(
            "demo",
            "sku-1",
            EntryKind.PRODUCT,
            1,
            "Áo thun cotton",
            "Áo thun cotton 100%.",
            0,
            "demo-owner",
            price_minor=199_000,
            currency="VND",
        )
    )
    registry = demo_registry()
    pipeline = Pipeline(
        advisor,
        knowledge,
        Validator(knowledge),
        Router(registry, {"demo-mock": KnowledgeAnswerer("demo-mock")}),
        registry=registry,
        log=OpsLog(),
    )
    channel = MockChannel(_DEMO_KEY, tenant_id="demo", channel_account_id="account-demo")
    receiver = WebhookReceiver(advisor, channel)

    def customer_says(chat: str, message_id: str, text: str) -> str:
        body = {
            "type": "text",
            "message_id": message_id,
            "chat_id": chat,
            "user_id": "customer-demo",
            "text": text,
        }
        return receiver.handle(
            {AUTH_HEADER: _DEMO_KEY}, json.dumps(body, ensure_ascii=False).encode()
        ).outcome

    def key(chat: str) -> ConversationKey:
        return ConversationKey("demo", "mock", "account-demo", chat, "customer-demo")

    first = customer_says("chat-a", "a1", "Cửa hàng mở cửa lúc mấy giờ vậy?")
    replay = customer_says("chat-a", "a1", "Cửa hàng mở cửa lúc mấy giờ vậy?")
    drafted = pipeline.process_next(owner="demo-worker", now_ms=now)
    (answer,) = advisor.pending_drafts(key("chat-a"))
    advisor.approve_and_enqueue(
        answer.draft_id, "operator-demo", expected_revision=1, expected_recipient=key("chat-a")
    )
    sent = advisor.dispatch_next(channel, owner="demo-sender", now_ms=now)

    customer_says("chat-b", "b1", "Tôi muốn hoàn tiền đơn hôm qua")
    refund = pipeline.process_next(owner="demo-worker", now_ms=now)

    customer_says("chat-c", "c1", "Áo thun cotton giá bao nhiêu?")
    pipeline.process_next(owner="demo-worker", now_ms=now)
    (stale,) = advisor.pending_drafts(key("chat-c"))
    customer_says("chat-c", "c2", "Cho mình hỏi thêm một việc")
    refused = ""
    try:
        advisor.approve_and_enqueue(
            stale.draft_id, "operator-demo", expected_revision=1, expected_recipient=key("chat-c")
        )
    except PolicyViolation as exc:
        refused = str(exc)

    return {
        "mode": "offline-pipeline-demo",
        "answered": {
            "event": first,
            "replay": replay,
            "step": drafted.outcome,
            "state": advisor.get_draft(answer.draft_id).state.value,
            "send": sent.outcome,
            "trace": trace_draft(advisor, answer.draft_id).as_dict(),
        },
        "refund": {
            "outcome": refund.outcome,
            "reasons": list(refund.reasons),
            "human_owned": advisor.get_conversation(key("chat-b")).human_owned,
        },
        "newer_message": {
            "draft_voided": advisor.get_draft(stale.draft_id).state is DraftState.CANCELLED,
            "approval_refused": refused,
        },
        "channel_messages_recorded": len(channel.sent),
        "external_messages_sent": 0,
    }


def _installed_version() -> str:
    """The single source of truth is pyproject.toml, which release-please bumps."""
    try:
        return metadata.version("x-advisor")
    except metadata.PackageNotFoundError:
        return "(not installed)"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="X-Advisor offline foundation")
    parser.add_argument("--version", action="version", version=f"x-advisor {_installed_version()}")
    commands = parser.add_subparsers(dest="command", required=True)
    demo = commands.add_parser("demo", help="Run the synthetic, offline approval workflow")
    demo.add_argument("--config", type=Path, help="Optional deployment registry JSON file")
    demo.add_argument(
        "--db",
        type=Path,
        help="Run on a SQLite file that holds only demo data (created if missing); default is in memory",
    )
    demo.add_argument(
        "--pipeline",
        action="store_true",
        help="Run the whole synthetic flow (event, draft, approval, send, handoff) instead of the basic demo",
    )
    args = parser.parse_args(argv)
    if args.pipeline and (args.config is not None or args.db is not None):
        parser.error("--pipeline cannot be combined with --config or --db")
    try:
        output = run_pipeline_demo() if args.pipeline else run_demo(args.config, args.db)
    except (ValueError, LookupError, OSError, RuntimeError, sqlite3.Error) as exc:
        parser.exit(2, f"Demo could not run: {exc}\n")
    try:
        print(json.dumps(output, ensure_ascii=False, indent=2))
    except UnicodeEncodeError:
        # A terminal that cannot show Vietnamese (for example cp1252) still gets the whole result, escaped.
        print(json.dumps(output, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
