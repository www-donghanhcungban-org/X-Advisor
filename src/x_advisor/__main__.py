"""Offline demonstration: no network, real AI, or customer messaging."""

from __future__ import annotations

import argparse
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
from .models import (
    DataClass,
    Deployment,
    DeploymentRegistry,
    EntitlementStatus,
    ExecutionLocation,
    RequestRequirements,
    Transport,
)
from .providers import GenerationRequest, MockProvider
from .sqlite_store import SqliteStore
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
                allowed_data_classes=frozenset({DataClass.PUBLIC}),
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
    args = parser.parse_args(argv)
    try:
        output = run_demo(args.config, args.db)
    except (ValueError, LookupError, OSError, RuntimeError, sqlite3.Error) as exc:
        parser.exit(2, f"Demo could not run: {exc}\n")
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
