"""Approval workflow over a pluggable ``Store``.

The workflow holds every business rule and uses the store only for persistence
and a transaction boundary. ``InMemoryAdvisor`` keeps the single-process,
non-durable reference behavior and must never send production customer messages.
Authentication of operators and real connectors are not implemented here.
"""

from collections.abc import Callable
from dataclasses import replace
from uuid import uuid4

from .domain import (
    Approval,
    Conversation,
    ConversationKey,
    DeliveryOutcome,
    DeliveryRejectedError,
    DeliveryResolution,
    DeliveryUncertainError,
    Draft,
    DraftState,
    InboundEvent,
    OutboundMessage,
    Provenance,
    Sender,
    SendReceipt,
    UnknownConversationError,
    UnknownDraftError,
    content_digest,
    normalize_text,
    require_clean_text,
    require_identifier,
    require_text,
    require_version,
)
from .jobs import MAX_ATTEMPTS_EXCEEDED, Job, JobState
from .knowledge import SourceGuard
from .outbox import DispatchResult, OutboxEntry, OutboxState
from .policy import PolicyViolation, validate_send
from .store import InMemoryStore, Store, event_identity

MAX_EVENT_ID_LENGTH = 256


class EventConflictError(ValueError):
    """A channel event ID was reused with a different recipient or payload."""


class Advisor:
    def __init__(
        self,
        store: Store,
        *,
        id_factory: Callable[[], str] | None = None,
        source_guard: SourceGuard | None = None,
    ) -> None:
        self._store = store
        self._id_factory = id_factory or (lambda: uuid4().hex)
        self._source_guard = source_guard

    @property
    def has_source_guard(self) -> bool:
        return self._source_guard is not None

    def cancel_stale_drafts(self) -> tuple[Draft, ...]:
        """Cancel unsent drafts whose cited knowledge is no longer current (``source_not_current``).

        Nothing is sent for them; an operator or a new draft must answer the customer instead.
        """
        cancelled = []
        with self._store.transaction():
            for draft in self._store.pending_drafts(None):
                if not self._sources_current(draft):
                    stale = replace(draft, state=DraftState.CANCELLED, failure_reason="source_not_current")
                    self._store.put_draft(stale)
                    cancelled.append(stale)
        return tuple(cancelled)

    def _sources_current(self, draft: Draft) -> bool:
        return self._source_guard is None or self._source_guard.is_current(draft)

    def get_conversation(self, key: ConversationKey) -> Conversation:
        conversation = self._store.get_conversation(key)
        if conversation is None:
            raise UnknownConversationError(key)
        return conversation

    def get_draft(self, draft_id: str) -> Draft:
        draft = self._store.get_draft(draft_id)
        if draft is None:
            raise UnknownDraftError(draft_id)
        return draft

    def next_job(self, owner: str, now_ms: int, lease_ms: int = 60_000, max_attempts: int = 5) -> Job | None:
        """Lease the next inbound-event job (see ``jobs``); None when there is nothing to do."""
        return self._store.lease_next_job(owner, now_ms, lease_ms, max_attempts)

    def finish_job(self, job: Job) -> bool:
        """Mark a leased job done; False when the lease was lost."""
        return self._store.complete_job(job)

    def fail_job(self, job: Job, error: str) -> bool:
        """Give a leased job back to the queue with a reason; False when the lease was lost."""
        return self._store.fail_job(job, error)

    def dead_jobs(self) -> tuple[Job, ...]:
        """The dead-letter list: jobs whose attempts ran out without the pipeline handling them."""
        return self._store.list_jobs(JobState.DEAD)

    def settle_dead_job(self, job: Job, *, hand_off: bool) -> bool:
        """Close a dead-letter job and, when asked, give its conversation to a person, in one transaction.

        False when the job was no longer dead (another sweep settled it first); then nothing changes.
        """
        with self._store.transaction():
            if not self._store.settle_dead_job(job):
                return False
            if hand_off:
                self.takeover(job.key)
            return True

    def pending_drafts(self, key: ConversationKey | None = None) -> tuple[Draft, ...]:
        """Drafts still ``draft`` or ``approved``, oldest first; all conversations when ``key`` is None."""
        return self._store.pending_drafts(key)

    def receive(self, event: InboundEvent) -> bool:
        """Return False for an exact replay; reject conflicting ID reuse."""
        key = event.key
        identity = event_identity(event)
        with self._store.transaction():
            previous = self._store.get_event(identity)
            if previous is not None:
                if previous != event:
                    raise EventConflictError("event ID reused with a different payload")
                return False
            # Strict text rules apply to new input only; an exact replay of an older record returned above.
            require_clean_text(event.text, "text")
            require_clean_text(event.event_id, "event_id")
            if len(event.event_id) > MAX_EVENT_ID_LENGTH:
                raise ValueError("event_id is too long")
            conversation = self._store.get_conversation(key)
            if conversation is None:
                for name in key.__dataclass_fields__:
                    require_clean_text(getattr(key, name), name)
                conversation = Conversation(key)
            self._store.put_conversation(replace(conversation, version=conversation.version + 1))
            self._store.add_event(event)
            self._cancel_pending(key, "stale_conversation")
            return True

    def ingest(self, event: InboundEvent) -> bool:
        """Store an inbound event and queue its job in one transaction; the channel may ACK after this.

        Returns whether the event was new. An exact replay changes nothing but still makes sure the
        event has a job, so an event received without one is picked up; a conflicting reuse raises.
        Earlier events of the conversation that were stored by a bare ``receive`` get their jobs first,
        so jobs keep the order the events arrived in (AUD-CODE-044).
        """
        with self._store.transaction():
            is_new = self.receive(event)
            for earlier in self.get_conversation(event.key).events:
                self._store.add_job(event.key, earlier.event_id)  # a no-op for an event that has its job
                if earlier.event_id == event.event_id:
                    break
            return is_new

    def create_draft(
        self,
        key: ConversationKey,
        content: str,
        *,
        expected_conversation_version: int,
        provenance: Provenance | None = None,
        only_if_none_pending: bool = False,
    ) -> Draft:
        """Attach generated text only to the snapshot it was generated from.

        ``provenance`` is audit data; when given, its tenant must be the
        conversation's tenant so another tenant's output cannot be attached.
        ``only_if_none_pending`` refuses with ``already_drafted`` when a draft of this conversation
        version is still pending, in the same transaction, so two workers cannot both draft one message.
        """
        require_clean_text(content, "content")
        require_version(expected_conversation_version, "expected_conversation_version")
        content = normalize_text(content)  # approval hashes this exact, normalized text
        with self._store.transaction():
            conversation = self.get_conversation(key)
            if expected_conversation_version != conversation.version:
                raise PolicyViolation("stale_conversation")
            if conversation.human_owned:
                raise PolicyViolation("human_owned")
            if only_if_none_pending and any(
                d.conversation_version == conversation.version for d in self._store.pending_drafts(key)
            ):
                raise PolicyViolation("already_drafted")
            if provenance is not None and provenance.tenant_id != key.tenant_id:
                raise PolicyViolation("provenance_tenant_mismatch")
            draft_id = self._id_factory()
            require_identifier(draft_id, "draft_id")
            if self._store.get_draft(draft_id) is not None:
                raise ValueError("draft ID already exists")
            draft = Draft(draft_id, key, content, conversation.version, provenance=provenance)
            self._store.put_draft(draft)
            return draft

    def revise_draft(
        self,
        draft_id: str,
        content: str,
        *,
        expected_revision: int,
        expected_recipient: ConversationKey,
    ) -> Draft:
        require_clean_text(content, "content")
        require_version(expected_revision, "expected_revision")
        content = normalize_text(content)
        with self._store.transaction():
            draft = self.get_draft(draft_id)
            if expected_recipient != draft.key:
                raise PolicyViolation("recipient_mismatch")
            if expected_revision != draft.revision:
                raise PolicyViolation("stale_draft_revision")
            if draft.state not in (DraftState.DRAFT, DraftState.APPROVED):
                raise PolicyViolation("draft_not_editable")
            if draft.conversation_version != self.get_conversation(draft.key).version:
                raise PolicyViolation("stale_conversation")
            revised = replace(
                draft,
                content=content,
                revision=draft.revision + 1,
                state=DraftState.DRAFT,
                approval=None,
            )
            self._store.put_draft(revised)
            return revised

    def approve(
        self,
        draft_id: str,
        approver_id: str,
        *,
        expected_revision: int,
        expected_recipient: ConversationKey,
    ) -> Draft:
        """An authenticated UI must establish the approver identity in production."""
        require_identifier(approver_id, "approver_id")
        require_version(expected_revision, "expected_revision")
        with self._store.transaction():
            draft = self.get_draft(draft_id)
            if expected_revision != draft.revision:
                raise PolicyViolation("stale_draft_revision")
            if expected_recipient != draft.key:
                raise PolicyViolation("recipient_mismatch")
            if draft.state != DraftState.DRAFT:
                raise PolicyViolation("draft_not_approvable")
            approval = Approval(
                draft_id=draft.draft_id,
                draft_revision=draft.revision,
                recipient=draft.key,
                conversation_version=draft.conversation_version,
                content_sha256=content_digest(draft.content),
                approver_id=approver_id,
            )
            approved = replace(draft, state=DraftState.APPROVED, approval=approval)
            # Pausing dispatch does not prevent an operator reviewing a new draft.
            self._validate(approved, expected_recipient=draft.key, check_kill_switch=False)
            self._store.put_draft(approved)
            return approved

    def takeover(self, key: ConversationKey) -> None:
        """Idempotent: repeating it keeps the version, so replays invalidate nothing new."""
        with self._store.transaction():
            conversation = self.get_conversation(key)
            if conversation.human_owned:
                return
            self._store.put_conversation(
                replace(conversation, human_owned=True, version=conversation.version + 1),
            )
            self._cancel_pending(key, "human_takeover")

    def resume(self, key: ConversationKey) -> None:
        """Resuming never revives prior approvals. Idempotent when not human-owned."""
        with self._store.transaction():
            conversation = self.get_conversation(key)
            if not conversation.human_owned:
                return
            self._store.put_conversation(
                replace(conversation, human_owned=False, version=conversation.version + 1),
            )
            self._cancel_pending(key, "human_resume")

    def set_kill_switch(self, enabled: bool) -> None:
        with self._store.transaction():
            if not enabled and self._store.reconcile_pending():
                raise PolicyViolation("reconciliation_pending")
            self._store.set_kill_switch(enabled)
            if enabled:
                self._cancel_pending(None, "kill_switch")

    def hold_after_restore(self) -> None:
        """Call after restoring a backup: stop all sending and cancel every unsent draft.

        A backup can miss messages sent after it was taken, so nothing queued before the restore may
        be flushed. Sending stays off until ``confirm_reconciled``.
        """
        with self._store.transaction():
            self.set_kill_switch(True)
            self._store.set_reconcile_pending(True, "restore")

    def confirm_reconciled(self, operator_id: str, evidence: str) -> None:
        """Record that the delivery history was checked against the channel after a restore.

        Refused while any delivery is still ``sending`` or ``delivery_unknown``; resolve those first.
        This does not turn sending back on: use ``set_kill_switch(False)`` afterwards.
        """
        require_identifier(operator_id, "operator_id")
        require_text(evidence, "evidence")
        evidence = normalize_text(evidence)
        with self._store.transaction():
            if self._store.unresolved_deliveries():
                raise PolicyViolation("unresolved_deliveries_remain")
            self._store.set_reconcile_pending(False, f"{operator_id}: {evidence}")

    def approve_and_enqueue(
        self,
        draft_id: str,
        approver_id: str,
        *,
        expected_revision: int,
        expected_recipient: ConversationKey,
    ) -> tuple[Draft, OutboxEntry]:
        """Approve a draft and queue its send in one transaction, so neither exists without the other."""
        with self._store.transaction():
            approved = self.approve(
                draft_id,
                approver_id,
                expected_revision=expected_revision,
                expected_recipient=expected_recipient,
            )
            entry = self._store.enqueue_outbox(approved.draft_id, approved.revision)
            if entry is None:
                raise PolicyViolation("already_queued")
            return approved, entry

    def dispatch_next(
        self,
        sender: Sender,
        *,
        owner: str,
        now_ms: int,
        lease_ms: int = 60_000,
        max_attempts: int = 5,
    ) -> DispatchResult:
        """One worker step: lease the next outbox entry and send it, or explain why not.

        Nothing is leased while the kill switch is on. ``lease_ms`` must be longer than the sender's own
        timeout, otherwise another worker may take over an entry that is still being sent; the draft's
        ``sending`` mark still prevents a second send, and the late worker sees ``lease_lost``.
        """
        if self._store.kill_switch():
            return DispatchResult("paused")
        entry = self._store.lease_outbox(owner, now_ms, lease_ms, max_attempts)
        if entry is None:
            return DispatchResult("idle")
        draft = self._store.get_draft(entry.draft_id)
        if draft is None:
            settled = (OutboxState.CANCELLED, "draft_missing")
        else:
            settled_without_send = self._settle_without_sending(entry, draft)
            if settled_without_send is not None:
                settled = settled_without_send
            else:
                try:
                    sent = self.send(
                        draft.draft_id,
                        sender,
                        expected_recipient=draft.key,
                        expected_revision=entry.draft_revision,
                    )
                except PolicyViolation as exc:
                    code = str(exc)
                    if code == "kill_switch_active":
                        # Paused between the check and the send: leave the lease to expire, nothing was sent.
                        return DispatchResult("paused", entry, draft)
                    if code == "delivery_resolved_during_send":
                        draft = self._store.get_draft(entry.draft_id) or draft  # as it is now, not before
                        settled = (OutboxState.HELD, code)
                    elif code == "source_not_current":
                        self.cancel_stale_drafts()
                        draft = self._store.get_draft(entry.draft_id) or draft
                        settled = (OutboxState.CANCELLED, code)
                    else:
                        # The draft changed after it was read; record what is true now, not the stale read.
                        fresh = self._store.get_draft(entry.draft_id) or draft
                        draft = fresh
                        settled = self._settle_without_sending(entry, fresh) or (OutboxState.CANCELLED, code)
                else:
                    draft = sent
                    settled = {
                        DraftState.SENT: (OutboxState.SENT, "sent"),
                        DraftState.FAILED: (OutboxState.FAILED, sent.failure_reason or "failed"),
                    }.get(sent.state, (OutboxState.HELD, sent.failure_reason or "delivery_unknown"))
        state, note = settled
        if not self._store.finish_outbox(entry, state, note):
            return DispatchResult("lease_lost", entry, draft)
        return DispatchResult(state.value, self._store.get_outbox(entry.outbox_id), draft)

    def outbox_entries(self, draft_id: str) -> tuple[OutboxEntry, ...]:
        """Every outbox entry of one draft, oldest first; for tracing a send."""
        entries = [
            e for state in OutboxState for e in self._store.list_outbox(state) if e.draft_id == draft_id
        ]
        return tuple(sorted(entries, key=lambda e: e.outbox_id))

    def reconcile_outbox(self) -> tuple[OutboxEntry, ...]:
        """Close held entries whose draft has since reached a final state; return the ones closed.

        An entry is held while a delivery is unknown. Once an operator resolves the draft (or a worker
        that lost its lease finished the send), the entry should say what really happened. Entries whose
        draft is still unresolved, or still approved, are left alone.
        """
        closed: list[OutboxEntry] = []
        with self._store.transaction():
            for entry in self._store.list_outbox(OutboxState.HELD):
                draft = self._store.get_draft(entry.draft_id)
                if draft is None:
                    target: tuple[OutboxState, str] | None = (OutboxState.CANCELLED, "draft_missing")
                elif draft.state in (DraftState.SENDING, DraftState.DELIVERY_UNKNOWN, DraftState.APPROVED):
                    target = None
                else:
                    target = self._settle_without_sending(entry, draft)
                if target is None:
                    continue
                state, note = target
                note = f"reconciled_{note}" if state is OutboxState.SENT else note
                if self._store.release_held_outbox(entry.outbox_id, state, note):
                    closed.append(replace(entry, state=state, note=note))
        return tuple(closed)

    def requeue_held_outbox(
        self, outbox_id: int, operator_id: str, *, expected_recipient: ConversationKey
    ) -> OutboxEntry:
        """Put an entry back in the queue after it was held for leasing too often, never after a send.

        Only an entry held with ``max_attempts_exceeded`` whose draft is still ``approved`` at the same
        revision qualifies: no send was ever started, so trying again cannot duplicate one. An entry
        held for an unknown delivery stays held until an operator resolves the draft.
        ``expected_recipient`` must equal the draft's recipient, as for ``resolve_delivery``, so an
        operator of one tenant cannot release another tenant's entry (AUD-CODE-040).
        """
        require_identifier(operator_id, "operator_id")
        with self._store.transaction():
            entry = self._store.get_outbox(outbox_id)
            if entry is None or entry.state is not OutboxState.HELD or entry.note != MAX_ATTEMPTS_EXCEEDED:
                raise PolicyViolation("not_requeueable")
            draft = self._store.get_draft(entry.draft_id)
            if draft is not None and expected_recipient != draft.key:
                raise PolicyViolation("recipient_mismatch")
            if (
                draft is None
                or draft.revision != entry.draft_revision
                or draft.state is not DraftState.APPROVED
            ):
                raise PolicyViolation("not_requeueable")
            if not self._store.release_held_outbox(
                outbox_id, OutboxState.QUEUED, f"requeued_by:{operator_id}"
            ):
                raise PolicyViolation("not_requeueable")
            requeued = self._store.get_outbox(outbox_id)
            if requeued is None:
                raise PolicyViolation("not_requeueable")
            return requeued

    @staticmethod
    def _settle_without_sending(entry: OutboxEntry, draft: Draft) -> tuple[OutboxState, str] | None:
        """The final state for an entry whose draft must not be sent, or None when it may be."""
        if draft.revision != entry.draft_revision:
            return OutboxState.CANCELLED, "superseded"
        if draft.state in (DraftState.SENDING, DraftState.DELIVERY_UNKNOWN):
            return OutboxState.HELD, "unresolved_delivery"
        if draft.state is DraftState.SENT:
            return OutboxState.SENT, "already_sent"
        if draft.state is DraftState.FAILED:
            return OutboxState.FAILED, draft.failure_reason or "already_failed"
        if draft.state is not DraftState.APPROVED:
            return OutboxState.CANCELLED, f"not_approved:{draft.failure_reason or draft.state.value}"
        return None

    def send(
        self,
        draft_id: str,
        sender: Sender,
        *,
        expected_recipient: ConversationKey,
        expected_revision: int | None = None,
    ) -> Draft:
        """Attempt dispatch once. Unknown outcomes hold this conversation.

        Starting a send cancels every other unsent draft of the same conversation
        (``superseded_by_send``), so two drafts cannot both reach the customer.
        A caller that approved one specific revision passes ``expected_revision``; a draft
        that has moved on is refused with ``stale_draft_revision`` instead of sending newer text.

        The draft is marked ``sending`` in its own transaction before the sender
        is called, and the sender runs outside any transaction so a slow channel
        never holds a store lock. A crash in between leaves ``sending``, which
        holds the conversation like ``delivery_unknown``. The sender must not
        silently retry non-idempotent sends. A kill switch cannot recall a
        request already accepted by the sender. Do not call ``send`` inside an outer
        ``store.transaction()``: the sender would then run while the lock is held.
        If an operator reconciled the
        draft while the sender ran, the operator's record is kept and
        ``PolicyViolation("delivery_resolved_during_send")`` reports the late result.
        The exception is a late success or a still-unknown outcome after the operator recorded
        ``NOT_SENT``: the draft becomes ``delivery_unknown`` (with the provider message ID attached
        for a success), which holds the conversation until the operator reconciles it again.
        """
        with self._store.transaction():
            draft = self.get_draft(draft_id)
            if expected_revision is not None and draft.revision != expected_revision:
                raise PolicyViolation("stale_draft_revision")
            self._validate(draft, expected_recipient=expected_recipient)
            sending = replace(draft, state=DraftState.SENDING)
            self._store.put_draft(sending)
            # One customer-visible message per conversation version: other drafts were
            # written against the context this send is about to change. Cancelling the
            # existing ones is not enough; bumping the version also makes drafts created
            # while the sender runs, or after it returns, fail as ``stale_conversation``.
            self._cancel_pending(draft.key, "superseded_by_send")
            conversation = self.get_conversation(draft.key)
            self._store.put_conversation(replace(conversation, version=conversation.version + 1))
        message = OutboundMessage(
            recipient=draft.key,
            content=draft.content,
            operation_id=f"{draft.draft_id}:{draft.revision}",
        )
        try:
            receipt = sender.send(message)
            if not isinstance(receipt, SendReceipt):
                raise TypeError("sender returned no valid receipt")
        except DeliveryRejectedError:
            result = replace(
                sending,
                state=DraftState.FAILED,
                failure_reason="sender_rejected",
            )
        except DeliveryUncertainError:
            result = replace(
                sending,
                state=DraftState.DELIVERY_UNKNOWN,
                failure_reason="delivery_uncertain",
            )
        # BLE001: có chủ ý; lỗi lạ của sender thành delivery_unknown, không retry mù.
        except Exception:  # noqa: BLE001
            # A transport/parser failure may occur after the provider accepted
            # the message. Do not turn an unknown exception into a safe retry.
            result = replace(
                sending,
                state=DraftState.DELIVERY_UNKNOWN,
                failure_reason="delivery_ambiguous",
            )
        else:
            result = replace(
                sending,
                state=DraftState.SENT,
                provider_message_id=receipt.provider_message_id,
            )
        resolved_during_send = False
        with self._store.transaction():
            # Compare-and-set: an operator may have reconciled this draft while the
            # sender was running. Never overwrite that record with a late result.
            current = self.get_draft(draft_id)
            if current.state is DraftState.SENDING:
                self._store.put_draft(result)
            else:
                resolved_during_send = True
                if current.failure_reason == "confirmed_not_sent" and result.state is not DraftState.FAILED:
                    # The sender did not agree with the operator's NOT_SENT: the provider accepted the
                    # message (keep its evidence) or the outcome is still unknown (the operator may have
                    # decided while the request was in flight). Hold the conversation until the operator
                    # reconciles again, so a replacement draft cannot reach the customer twice.
                    reason = (
                        "late_receipt_after_resolution"
                        if result.state is DraftState.SENT
                        else "late_unknown_after_resolution"
                    )
                    self._store.put_draft(
                        replace(
                            current,
                            state=DraftState.DELIVERY_UNKNOWN,
                            failure_reason=reason,
                            provider_message_id=result.provider_message_id or current.provider_message_id,
                        ),
                    )
                    # A replacement approved while this send was still running must not follow it.
                    self._cancel_pending(current.key, reason)
        # Raised after the transaction closes so the record written above is committed.
        if resolved_during_send:
            raise PolicyViolation("delivery_resolved_during_send")
        return result

    def resolve_delivery(
        self,
        draft_id: str,
        *,
        outcome: DeliveryOutcome,
        operator_id: str,
        evidence: str,
        expected_recipient: ConversationKey,
        provider_message_id: str | None = None,
    ) -> Draft:
        """Record a human reconciliation of an unknown outcome; this never resends.

        Only an operator with channel evidence should call this, and an
        authenticated UI must establish ``operator_id`` in production. Confirming
        ``NOT_SENT`` is refused as ``provider_receipt_exists`` once the draft holds a provider
        message ID from a late receipt. ``SENT`` requires the provider message ID (kept from a late
        receipt; a different typed ID is refused as ``provider_message_id_mismatch``); a repeated
        reconciliation keeps the earlier ones in ``Draft.earlier_resolutions``. ``NOT_SENT`` releases the
        conversation hold but does not revive the draft, so a new draft is needed.
        ``expected_recipient`` must equal the draft's recipient, as for ``approve``
        and ``send``, so one conversation's operator cannot release another's hold.
        """
        require_identifier(operator_id, "operator_id")
        require_text(evidence, "evidence")
        evidence = normalize_text(evidence)
        outcome = DeliveryOutcome(outcome)
        if outcome is DeliveryOutcome.NOT_SENT and provider_message_id is not None:
            raise ValueError("provider_message_id only applies when the outcome is SENT")
        with self._store.transaction():
            draft = self.get_draft(draft_id)
            if expected_recipient != draft.key:
                raise PolicyViolation("recipient_mismatch")
            if draft.state not in (DraftState.DELIVERY_UNKNOWN, DraftState.SENDING):
                raise PolicyViolation("delivery_not_unresolved")
            resolution = DeliveryResolution(outcome, operator_id, evidence)
            if outcome is DeliveryOutcome.NOT_SENT and draft.provider_message_id:
                # The provider's own receipt says it accepted the message; only a SENT confirmation fits it,
                # otherwise a replacement draft could reach the customer a second time.
                raise PolicyViolation("provider_receipt_exists")
            earlier = draft.earlier_resolutions + ((draft.resolution,) if draft.resolution else ())
            if outcome is DeliveryOutcome.SENT:
                if draft.provider_message_id and provider_message_id not in (None, draft.provider_message_id):
                    # The id came from the provider's own late receipt; a typed one must not replace it.
                    raise PolicyViolation("provider_message_id_mismatch")
                receipt = SendReceipt(provider_message_id or draft.provider_message_id or "")
                resolved = replace(
                    draft,
                    state=DraftState.SENT,
                    failure_reason=None,
                    provider_message_id=receipt.provider_message_id,
                    resolution=resolution,
                    earlier_resolutions=earlier,
                )
            else:
                resolved = replace(
                    draft,
                    state=DraftState.FAILED,
                    failure_reason="confirmed_not_sent",
                    resolution=resolution,
                    earlier_resolutions=earlier,
                )
            self._store.put_draft(resolved)
            return resolved

    def _validate(
        self,
        draft: Draft,
        *,
        expected_recipient: ConversationKey,
        check_kill_switch: bool = True,
    ) -> None:
        if not self._sources_current(draft):
            raise PolicyViolation("source_not_current")
        validate_send(
            draft,
            self.get_conversation(draft.key),
            expected_recipient=expected_recipient,
            kill_switch=self._store.kill_switch() if check_kill_switch else False,
            has_unresolved_delivery=self._store.has_unresolved_delivery(draft.key),
        )

    def _cancel_pending(self, key: ConversationKey | None, reason: str) -> None:
        """Cancel unsent drafts but keep the approval record for audit."""
        for draft in self._store.pending_drafts(key):
            self._store.put_draft(
                replace(draft, state=DraftState.CANCELLED, failure_reason=reason),
            )


class InMemoryAdvisor(Advisor):
    """Single-process, non-durable reference; see ``Advisor`` for the rules."""

    def __init__(
        self, *, id_factory: Callable[[], str] | None = None, source_guard: SourceGuard | None = None
    ) -> None:
        super().__init__(InMemoryStore(), id_factory=id_factory, source_guard=source_guard)
