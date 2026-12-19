# WORKER-RECOVERY-OFFLINE-02 (Track D, TEST-INFRA-COMPLETION-02)

Base `659402e` (WORKER-RECOVERY-OFFLINE-01), branch `development/m2-worker-recovery-02`. Offline only. No `dincharya/`,
`database/` or migration change; no new settlement authority. No native, Docker, PostgreSQL, Telegram or grant use.
The Codex review text is not in the repository; the defects below were found by diffing the offline model against
the actual SQL in `database/personal`.

## 1. Model divergences (W-01 to W-03)

Model code is `RecoveryPersistence` in `tests/test_uat_native_worker.py` (new line numbers; base numbers from `659402e`).

| ID | Divergence in the base model | Actual SQL | Fix | Regression test |
| --- | --- | --- | --- | --- |
| W-01 expiry-sweep ordering | Base `execute` (base lines ~1000-1004) swept inside the claim and then fell through to the base `ready()` check, so the sweeping tick raised `P0001`. The OFFLINE-01 test pinned that. | `0021 journal_test_claim` calls `0004 recording_claim`: `recording_ready()` (0004:28) runs BEFORE the advisory lock (0004:29) and the sweep (0004:30); `IF FOUND OR EXISTS(sending) THEN RETURN` (0004:33) returns no row and no error on the sweeping call, before `claim_notice()`. Only the NEXT claim raises `recording requires inspection`. | Model order is ready, sweep, return-if-swept, claim; it records `order` (model lines 1050-1068). Existing tests use `swept_and_fenced` (sweep tick is silent, next tick is `P0001`). | `test_w01_sweeping_claim_checks_readiness_then_sweeps_and_returns_no_work`; `test_w01_w03_pins_...` pins the 0004 statement order. |
| W-02 new fenced epoch | Base `attest` (base line 1011) accepted the reservation epoch whenever a boolean `authority_enabled` was false. No fence row, no new epoch. | `0020:34-37` `fence_restore` inserts `recovery_epoch_fence(renewed, prior)`, sets authority `enabled=false, epoch=renewed`, sends -> uncertain, pending -> cancelled. `attest` (0023:55-56) requires `authority JOIN recovery_epoch_fence USING(epoch)`, `a.epoch=ep`, `NOT a.enabled`, `a.recipient=chat_arg`. `review` and `apply` (0023:75, 91) require the evidence epoch to equal the current disabled authority epoch. Python passes the journal head epoch (`journal_delivery_pg.py:84-89`), i.e. the renewed epoch, never the reservation epoch. | Model has `fence_restore()` (creates the renewed epoch and fence row, applies the slot side effects, presents the journal head under the renewed epoch), `fences`, `authority_epoch`, `fenced_disabled`; `review` and `apply` check the current epoch. | `test_w02_attestation_needs_a_renewed_fenced_epoch_not_merely_a_disabled_authority`; `test_w02_fence_restore_quarantines_an_open_send_and_cancels_pending_with_no_resend`. |
| W-03a canonical timestamps | Base `binding` hashed `str(starts)` as passed and `apply` compared raw values, so the same instant in another offset or format changed the hash or was refused. | `recovery_receipt_binding` (0023:44) hashes `to_char(starts AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.US"Z"')`: UTC, six fractional digits, literal `Z`. All `timestamptz` comparisons (apply, UNIQUE keys, slot lookup) are by instant. | `instant()` and `canonical_instant()`; binding, apply, evidence and slot lookup use instants. Naive text is session-TimeZone dependent and is deliberately unmodelled (assert). | `test_w03_binding_and_instant_equality_use_utc_microsecond_canonical_timestamps` (literal expected hash for `+05:30`, `+00:00` and aware-datetime inputs; apply with an IST rendering). |
| W-03b uniqueness and checks | Base overwrote reservations and evidence silently and had no unique or CHECK semantics; `reserve` asserted instead of returning false and had no deadline test. | Reservation: `operation` PK, `lease UNIQUE` (0021:11), `intent_sha256 UNIQUE` (0021:17), `UNIQUE(rule,starts,minutes,attempt)` (0021:18), `ON CONFLICT DO NOTHING` returns `FOUND`, requires `s.deadline>clock_timestamp()` (0021:64). Evidence: `outcome_sha256 UNIQUE` (0023:15), `UNIQUE(rule,starts,minutes)` (0023:19), hex and `minutes`/`message` CHECKs; conflict only arbitrated on `operation`. Permit: PK and `review_sha256 UNIQUE` (0023:24). Resolution: `operation` and `slot` UNIQUE (0023:30-31). Slot `UNIQUE(chat,message)` (0001:54). | Model raises `UniqueViolation` (23505) or `CheckViolation` (23514) for each key, `reserve` returns false on any conflict or non-live lease. | `test_w03_unique_keys_refuse_duplicate_slot_outcome_review_permit_and_message`; `test_w03_check_constraints_refuse_malformed_evidence`; `test_w03_reservation_unique_keys_and_live_lease_requirement`. |

Verification that the regressions bite: the 659402e `RecoveryPersistence` was swapped into a scratch copy of the final
test module (plus three shims: `fence_restore` that only clears `authority_enabled`, `authority_epoch`, `order`). Result:
all 7 new W tests and the 6 sweep-dependent existing tests failed (11 errors, 2 failures); with the corrected model all pass.
The scratch file was deleted and is not committed.

Quarantine and no-resend are preserved and now asserted by `quarantined()` after every refused step in the W tests: slot
stays `uncertain`, no resolution, zero extra transport calls, `ready()` false. SourcePinTests gained
`test_w01_w03_pins_for_sweep_order_fence_epoch_canonical_time_and_unique_keys` so the model cannot drift from 0004, 0020, 0021, 0023 and 0001.

## 2. W-04 prepared, not executed

- Source: `tools/uat/isolated/native_worker_restart.py` (`WorkerRestartProbe`, `consume_grant`, `run_native`).
  No entry point; not imported by the launcher; not a `test_*` file, so discovery never runs it.
- Grant: `DINCHARYA_WORKER_RESTART_GRANT` must equal `sha256(canonical({grant, candidate, system id, plan digest of the exact child argv and step list}))`.
  It is a separate exact owner grant, not G4 to G6. A `<digest>.consumed` marker is created O_EXCL before any side effect, so a grant cannot repeat.
- Native sequence (one fresh disposable cluster, serial): capture rows, journal head, tip, vault digests and pids; SIGKILL the real worker; prove the advisory ownership lock
  is released; close and reopen `SegmentedJournal.open(trusted_head=independent tip)` and rebind the custodian; spawn a new worker process; verify new OS pid and new backend pid,
  exactly one ownership lock, slots, reservations, outcomes and attempts unchanged (uncertain stays uncertain, no resend, no new attempt), zero transport calls,
  journal head equals the independent tip, vault inventory and bytes unchanged, every saved receipt still authenticates under `FileReceiptCustody`.
- Offline tests: `tests/test_uat_worker_restart.py` (8) use real journal, tip custody and receipt vault in a temp dir with a fake cluster and process. They cover absent, wrong, rebound and consumed grants (no side effect), consumption before failure, clean restart, and each mismatch class (resend, released slot, new attempt, reservation or outcome change, vault tamper, extra receipt, journal drift, unreleased ownership, reused pid, same backend, hung worker).
- Not done: the real child command (the reviewed worker runner argv), the `spawn` and probe factory wiring to a live harness, and the grant digest issuance. These need the native session.

## 3. OD-27 (repository history only, `git log --all`, all local refs, nothing fetched)

- G4 first invocation at `ed534b5`: recorded in `dbc06c5` ("record OD-26 worker stop, provisioning and regression plans") as
  `docs/evidence/l1l2/native/G4-report.json` (blob `f29bc05`, identical on every branch carrying it) and `native/README.md`:
  consumed, `start-postgres` failed `rc=124`, later steps not run. Plans rendered in `1a272db`.
- G1 to G3 evidence: `427776d`. No G5 or G6 report and no G4-retry report exist in any ref: the only `native/G*-report.json` files are G1 to G4, and the sole G4 file has one blob.
- `OD-27` appears only in `docs/engineering/HYBRID-03.md:307`, `M2-VM-BOOTSTRAP-01.md:64`, `TEST-INFRA-COMPLETION-02-OWNER-PROCEDURE.md:224` and `TEST-INFRA-COMPLETION-02-REVIEW.md:128` on the tic02 branches, all stating that no durable record exists.
- Conclusion unchanged: G4-retry, G5 and G6 success is owner-reported only and not durable. Nothing was inferred or fabricated.

## 4. Remaining native gate

Unchanged from OFFLINE-01 section 5, plus: one separate exact owner grant for the W-04 restart probe, a fresh serial cluster,
the committed sanitized OD-27 reports, and an owner decision on gaps 1 and 2 (autonomous same-epoch settlement is not implemented).
The model is still a model; only a native run on the final chain confirms it.
