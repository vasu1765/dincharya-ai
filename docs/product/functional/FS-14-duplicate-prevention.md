# FS-14 Duplicate prevention

Purpose: specify the layered controls that stop a reminder, a notice, an approval or an offset from being applied twice, and what the system does when it cannot know whether a send happened.

Sources: `database/personal/0001_civil.sql`, `0021_synthetic_journal_delivery.sql`, `0025_journal_callback_replay.sql`; `database/migrations/0004_telegram_receipts.sql`, `0015_managed_receipt_safety.sql`; `docs/M2_REMAINING_GATES.md` (P1/2E), `docs/M2_RECEIPTS_ADVERSARIAL_RESULTS.md`, `docs/M2_RECONCILIATION_RESULTS.md`, `docs/M2_RESTART_RECOVERY_RESULTS.md`, `docs/REC001C_JOURNAL_HARDENING.md`, `docs/REC006_FRESH_CLUSTER.md`, `docs/M2_COMPLETION_READINESS.md`; code `dincharya/reminders.py`, `journal_delivery.py`, `reconciliation.py`, `authority_journal.py`.

Highest evidence level: **E3 Synthetic native** with fake transport (isolated acceptance: one send across restoration, verified receipt permit, quarantine for uncertain delivery, exact-tip and legacy rejection; `docs/M2_REMAINING_GATES.md` P1/2E; REC-006 native at `e798d909e4a577ccc20aea1120f7e8deec25bc25` and `0b8f702589854bdc0c5edebc19925ce758a6bc77`). **Actual duplicate prevention against the real Telegram Bot API (REM-08, OPS-02) is NOT operationally accepted at the base commit**; it is class M in `docs/M2_COMPLETION_READINESS.md` and step 9 of `docs/M2_OPERATIONAL_RELEASE.md`.

Related: [FS-13](FS-13-reminders.md) (delivery), [FS-16](FS-16-owner-approval.md) (approval replay), [FS-18](FS-18-journal-integrity.md) (journal), [FS-19](FS-19-backup-recovery.md) (restore fences), [FS-20](FS-20-runtime-lifecycle.md).

Register mapping: REM-08 (M), OPS-02 (M), OPS-01 (M), SEC-03 (R, stale and replay safeguards), REM-01 (R, consistent offsets), accepted debt "duplicate `/held` prompt after redelivery" (see [FS-12](FS-12-held-occurrences.md)).

## Control matrix

| Layer | Control | Where |
| --- | --- | --- |
| Offsets | Each offset appears once per rule: `UNIQUE(occurrence, minutes)` on `beta.slot`; the parser rejects duplicates and more than nine. | `0001_civil.sql`; `recurring_intent.notification`; `preferences._validate` |
| Occurrence | `UNIQUE(rule, starts)`; one enabled start globally (`beta_active_start`) unless an override stamp exists. | `0001`, `e0034` |
| Slot lease | One `sending` slot at a time, lease uuid, 2-minute deadline; a stale lease turns `uncertain`, not `pending`. | `beta.claim`, `beta.recording_claim` |
| Receipt | `sent` requires a chat and message id (CHECK); `UNIQUE(chat, message)`; a duplicate receipt pair rolls back and the row quarantines. | `0001`; `0004_telegram_receipts.sql` for the managed legacy ledger |
| Managed legacy ledger | A sent acknowledgement without a paired chat and message id is refused (`22023`); sent rows lacking receipts are `NOT VALID` constrained and never inferred. | `0015_managed_receipt_safety.sql` |
| Journal delivery identity | Rule UUID, UTC occurrence start and offset minutes; one intent holds the identity until an outcome; only a definite rejection in the same epoch allows the next consecutive attempt (maximum five) with a globally fresh lease; sent, uncertain and unresolved keys stay fenced across epochs. | `authority_journal.py`, `0021` (`UNIQUE(rule, starts, minutes, attempt)`) |
| Approval replay | Dedupe on request id and `(proposal, revision)`; callback replay returns the stored outcome. | `0019`, `0025`, `journal_replay_decision` |
| Notices | A durable reservation precedes every owner notice; an uncertain notice send stays reserved across restart. | `occurrence_review_notice` (`e0035_02`) |
| Restore | `fence_restore` disables authority and renews the epoch; verified receipts reconcile only through a reviewed recovery permit; an earlier epoch can never append a positive outcome. | `0020`, `0023`, `0024`, `0026` |

## FS-14.1 Reminder delivery idempotency

| Field | Content |
| --- | --- |
| Requirement identifier | FS-14.1 |
| Purpose | A reminder slot produces at most one confirmed Telegram message. |
| Supported commands and natural-language inputs | None. Inspect via `/status` ("Delivery uncertain", "Replies need review"). |
| Preconditions | Runtime holds the single-owner release lock (`beta.acquire()` on gateway and worker connections). |
| Business rules | Never resend an uncertain slot. Never turn a missing receipt into `sent` (`process_batch` rejects a transport return that is not a `DeliveryReceipt`). A database failure after a send raises `DeliveryUncertain`; acknowledgement-lease loss is also uncertain. Journal-first: intent recorded and transport reserved before the send; a failure at or after the reservation leaves a consumed reservation handled by inspection, never by replaying that lease. |
| Step-by-step process flow | claim, journal intent, reserve transport, send, verify receipt (`SyntheticTransportVerifier` in tests; reviewed receipt verifier in the runtime), journal `reminder_outcome`, finish. |
| Relevant state transitions | `sending` to `sent`, `uncertain`, `pending` (definite rejection), `dead` (5 attempts). |
| Approval requirements | None per send. Resolving an uncertain slot requires reviewed reconciliation with separately retained receipt evidence (`JournalDelivery.reconcile_sent`, `OperatorReconciliation`). |
| Expected outcomes | One confirmed message per `(rule, start, offset)`. |
| Error handling | Quarantine (`store.quarantine`) on epoch mismatch, reservation denial or persistence failure. |
| Edge cases | Crash between Telegram acceptance and acknowledgement yields `uncertain` and the owner may see one message with no ledger `sent`; this is by design (no duplicate, possible missing state). Restore of a pre-send archive plus a reviewed permit adds the receipt without a second send (REC-006). |
| Database impact | `beta.slot`, `beta.attempt`, `beta.receipt_evidence`, `beta.reconcile_permit`, `beta.resolution`, journal delivery tables (0021), `public.reminder_deliveries` (legacy). |
| Implementation paths | `dincharya/reminders.py`, `dincharya/journal_delivery.py`, `dincharya/journal_delivery_pg.py`, `dincharya/reconciliation.py`, `dincharya/reminder_adapters.py`. |
| Associated automated tests | `tests/test_reminder_worker.py`, `test_receipt_safety.py`, `test_journal_delivery.py`, `test_reconciliation.py`, `test_authority_journal.py`, `test_journal_runtime.py`; native `tests/native_fresh_recovery.sh` (journey, upgrade), `tests/journal_delivery_pg.sql`, `tests/native_daily_relay.py`. |
| Manual acceptance examples | Live (not yet performed): schedule two reminders, restart the runtime between them, confirm each message appears once and each slot has one stored message id. Use placeholders. |
| Known limitations | Telegram offers no idempotency key; exactly-once is not claimed. Real-API behaviour is unverified. |
| Evidence level | E3 (fake transport, native PG17). E5 not reached. |

## FS-14.2 Duplicate offsets, notices and approvals

| Field | Content |
| --- | --- |
| Requirement identifier | FS-14.2 |
| Purpose | Prevent repeated offsets and repeated owner-visible side effects other than reminders. |
| Supported commands and natural-language inputs | Offset grammar in FS-13.1; repeated button taps. |
| Preconditions | Preview or notice exists. |
| Business rules | Duplicate offset in a request: clarification. Repeated Confirm tap: one effect, then "Already confirmed" notice text (`daily_review.NOTICE`). Repeated review-notice reservation: ignored via `ON CONFLICT DO NOTHING` on `(rule, candidate_starts)`. |
| Step-by-step process flow | Database refuses the second write or returns the stored outcome. |
| Relevant state transitions | proposal terminal states (`active`, `cancelled`, `expired`); offer terminal states. |
| Approval requirements | See FS-16. |
| Expected outcomes | A single effect per owner action. |
| Error handling | Replay returns the original outcome and writes nothing. |
| Edge cases | One-off confirmation reports per-offset status, so a repeated confirmation does not duplicate slots. |
| Database impact | `ui_call UNIQUE(proposal, method)`, `ui_preview_origin` index, `occurrence_review UNIQUE(rule, candidate_starts)`. |
| Implementation paths | `dincharya/daily_review.py`, `dincharya/conflict_review_notice.py`, `dincharya/authority_journal.py` (`_apply_semantics`). |
| Associated automated tests | `tests/test_daily_review.py`, `tests/test_m2_feedback_regressions.py`, `tests/experimental_unified/test_review_notice.py`, `tests/test_authority_journal.py`. |
| Manual acceptance examples | Tap Confirm twice on one preview: second tap shows "Already confirmed". |
| Known limitations | Accepted debt: duplicate `/held` prompt after redelivery. |
| Evidence level | E3. |

## Verification classes

Mocked: worker and adapter tests. Deterministic: journal state machine (22 tests), segmented journal. Synthetic native: restart, receipts, adversarial, REC-006 fresh cluster. Actual-data rehearsal: none. Live: none; owner-approved attended acceptance (OPS-01/02) is pending.

## Open inconsistencies

1. `docs/M2_REMAINING_GATES.md` calls P1/2E "approved prior live and new native fake-transport evidence" and "accepted"; `docs/M2_COMPLETION_READINESS.md` classes REM-08 and OPS-01/02 as outstanding. The prior live evidence belongs to an earlier release scope and is not re-claimed here.
2. Readiness lists the duplicate `/held` prompt as accepted debt but no document specifies its exact trigger.
