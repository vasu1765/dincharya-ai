# WORKER-RECOVERY-OFFLINE-01 (Track D, TEST-INFRA-COMPLETION-02)

Base: frozen L1 candidate `1993a7b0f120fc62501b74446e1f1d5af0d03cc8`, branch `development/m2-worker-recovery-01`.
Offline only. No product (`dincharya/`), `database/`, migration or harness (`native_worker.py`) change.
No native, Docker, PostgreSQL, Telegram or grant use; G4 is not re-consumed or simulated; G5 and G6 stay unused.

## 1. OD-27 reconciliation (read-only, local refs only, no fetch)

Searched every local branch and `refs/remotes/origin/*` for OD-27, G4 retry, G5 and G6 records.

| Item | Recorded in Git (committed, sanitized) | Only owner-reported | Closure |
| --- | --- | --- | --- |
| G4 first invocation at `ed534b5` | Yes. `docs/evidence/l1l2/native/README.md` (OD-26 worker batch) and `native/G4-report.json` on `origin/development/m2-l1-l2-completion-01`: consumed once, exit 1 after 122.191 s, PostgreSQL start status 124, six cases unrun, scratch removal failed, container removed by ID | n/a | Recorded as a failed, consumed attempt. Cause of the 124 is not identified in any record. |
| G4 retry | No report, hash, UTC window, per-case outcome or cleanup evidence | Yes (OD-27 text in `docs/engineering/M2-VM-BOOTSTRAP-01.md` and `HYBRID-03.md` only) | Not durable. |
| G5 (civil-worker-pre-send) | Recorded only as unused, stopped by the G4 failure | Success reported | Not durable. |
| G6 (civil-worker-unknown) | Recorded only as unused, stopped by the G4 failure | Success reported | Not durable. |

`OD-27` appears in no committed evidence file; the only mentions are the owner-reported assignment lines above. The
launcher `__main__.py` also differs between `ed534b5` and `1993a7b`, so a retry at `ed534b5` and any later run are not
the same launcher bytes. Durable closure of G4-retry, G5 and G6 must not be claimed until the owner commits the
sanitized launcher reports (hashes, UTC windows, per-case outcomes, cleanup and host inventory) to the ledger.
Nothing here fabricates or infers those results.

## 2. Current behaviour (characterisation)

- Lease: two minutes, set at claim (`database/personal/0017_lunar_scope_hardening.sql` `beta.claim`, earlier copies at
  `0001_civil.sql:178`, `0004:30`, `0011:289`).
- Expiry is a lazy sweep inside the next claim (`0017:151`): `UPDATE beta.slot SET state='uncertain',lease=NULL,deadline=NULL
  WHERE state='sending' AND deadline<=clock_timestamp()`. The slot is never returned to `pending` and never replayed.
- The journal path cannot finish an expired lease: `journal_test_finish` requires `s.attempts=r.attempt AND s.lease=r.lease`
  under `INTO STRICT` (`0021_synthetic_journal_delivery.sql`), and the sweep nulls the lease.
- `PostgresJournalDelivery.reconcile_sent` always raises `InvalidTransition` (`dincharya/journal_delivery_pg.py`).
  The only settlement route is `ReviewedPostgresReceipt.attest`, `review`, `consume`, backed by `0023_reviewed_delivery_recovery.sql`.
  That SQL requires: operator and attestor session users, a disabled authority epoch with a recovery fence (`NOT a.enabled`),
  recipient equal to the evidence chat, a review window of at most one hour, a single-use permit, and a slot still in
  `cancelled` or `uncertain`. Python first requires `JournalDelivery.verified_sent`: a durable journal `sent` outcome plus authenticated
  evidence whose digest matches (`dincharya/journal_delivery.py`).
- `tools/uat/isolated/native_worker.py` `interruption` (lines ~541-572) finishes only a still-live lease (`assert deadline >
  database_now()`). `NATIVE-WORKER.md` states that expiry, uncertain transition and reviewed reconciliation are outside the case.
  The only prior expiry test, `test_expired_interrupted_lease_refuses_harness_finish`, asserts refusal.
- Fencing: after an uncertain slot the restarted worker's claim fails (`sqlstate P0001`, "requires inspection"); the harness
  fencing cases show the same and that `attest` refuses an attempt with no sent outcome.

## 3. Tests added

`tests/test_uat_native_worker.py` 21 -> 29 (new `RecoveryPersistence` fake, `ExpiredLeaseRecoveryTests`, `SourcePinTests`);
`tests/test_reminder_worker.py` 12 -> 14. Both run green with the pinned venv.

| Test | Proves |
| --- | --- |
| `test_expiry_becomes_uncertain_on_next_claim_and_is_never_replayed` | After durable sent evidence and expiry, restart plus tick sweeps the slot to `uncertain` (attempts 1, lease and deadline null), fenced on every later tick, zero transport calls, reservations and journal tip unchanged |
| `test_harness_style_finish_after_expiry_fails_closed` | The live-lease finish route is refused after expiry (STRICT lease match); slot stays uncertain, no extra attempt row |
| `test_live_authority_refuses_receipt_attestation_so_recovery_is_not_autonomous` | On an enabled authority the receipt attestation is refused and `reconcile_sent` has no direct path |
| `test_reviewed_receipt_permit_settles_exact_slot_without_resend_and_is_idempotent` | With a fenced epoch, attest, review and consume settle only the exact slot to `sent` with the receipt chat and message, no resend, no journal append, receipt inventory intact; repeat attest is idempotent, repeat consume and re-review are refused |
| `test_recovery_refuses_tampered_foreign_or_unknown_evidence_before_any_sql` | Tampered payload, other cluster's evidence or operation, unknown operation, different journal and shared attestor/operator connection are refused with no recovery SQL issued |
| `test_permit_for_another_operation_expired_unreviewed_or_overlong_is_refused` | Unreviewed, wrongly bound, over-one-hour and expired permits are refused; the slot stays `uncertain` (quarantine) |
| `test_uncertain_attempt_without_sent_outcome_is_quarantined_not_reconcilable` | Pre-send and unknown-outcome attempts cannot be reconciled; slot stays uncertain |
| `SourcePinTests.test_reviewed_sql_guards_behind_the_recovery_model` | Pins the SQL guards the fake models, so the fake cannot silently drift from `0017`, `0021` and `0023` |
| `test_lease_expiry_before_acknowledgement_then_restart_never_resends` (reminder) | Expired lease raises `DeliveryUncertain`; a restarted worker is offered no claim and the transport is never touched |
| `test_late_acknowledgement_after_expiry_is_not_a_retry...` (reminder) | A re-offered claim in the same batch still sends once and acknowledges once |

Limitation: the SQL behaviour is a model in the test fake, pinned by source-text guards. It is not execution against PostgreSQL.

## 4. Genuine gaps (decision for owner and Director; no product change made)

1. No autonomous recovery exists. Expiry always yields `uncertain`; settlement requires a disabled and fenced authority epoch,
   a separate operator review permit (at most one hour) and an attestor. A live, enabled epoch cannot settle an expired lease
   even when authenticated sent evidence is durable.
2. A durable SQL attested outcome (`journal_delivery_outcome`) plus journal `sent` outcome exist after interruption, yet
   `journal_test_finish` cannot use them once the lease is swept. Whether the product should offer a bounded same-epoch
   finish for exactly that state is a design decision.
3. The sweep is lazy (runs only inside a claim). A slot stays `sending` past its deadline until a worker claim runs.
4. Pre-send and unknown outcomes have no authenticated rejection; they stay quarantined by design (recorded product limitation).

## 5. Native qualification that would close autonomous recovery

A separate exact grant, serial, fresh cluster, from an exact export of the adopted candidate: run `tests/native_recovery_receipt.py`
(plus its fresh-cluster variant) on the final 56-migration chain with a case that lets a real two-minute lease expire after durable
sent evidence, sweeps via a claim, then runs attest, review and consume under the fenced epoch, and checks no resend, slot, journal
and receipt consistency, and refusal of a different worker, lease or cluster. This also presupposes the owner has committed the OD-27
G4-retry, G5 and G6 sanitized reports. Until a native run and any owner decision on gaps 1-2, autonomous post-lease-expiry recovery
remains unverified.
