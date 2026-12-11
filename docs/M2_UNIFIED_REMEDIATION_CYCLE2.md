# Unified M2 remediation cycle 2

This record covers the independent cycle-1 review of candidate `278bd5759faed71a38a39fca8fdb46a109bc098a`. The review
returned CHANGES REQUIRED with four blockers, B1 to B4. This document is the engineering record of the corrections. Claude
(Sonnet) implemented them. Codex `gpt-6.2-sol` at medium effort ran the cycle-2 review. The remediation SQL has NOT been
executed: native execution needs a separate bounded authorization.

The native evidence for `278bd57` is preserved privately with verified checksums: 911 of 911 inventoried checks and 1,101
offline tests. That evidence remains the record for the code it ran. The corrections below change that code, so native
re-verification is pending.

## Blockers

| ID | Defect at 278bd57 | Correction | Regressions |
| --- | --- | --- | --- |
| B1 | e0035_04 added `approved` to the global Stage 1 `accepting_outcomes()`. An `approved` marker on a series operation was therefore accepted. | The Stage 1 function is unchanged and asserted to be exactly `['active','replaced']`. In the Stage 1 `marker_ok` predicate (a third exactly-once anchor), `approved` is accepted only when the operation is an `occurrence_review` intent of the same epoch. An override bridge of an `occurrence_review` operation without a matching approved decision is reported as `bridge_without_decision`. | Native: `UV-remediation-series-*`. A damaged series marker produces `journal_marker_missing`, the pre-fence evidence records violations, and the fence is rejected with 42501 before any mutation. Offline: `test_approved_is_accepted_only_for_an_occurrence_review_operation`. |
| B2 | A paired review that can no longer be decided (partner cleared, or a captured member passed) kept the rule halted permanently. | e0035_09 adds an owner-bound, journaled dismissal (event `occurrence_dismissal`, role gateway). It is allowed only for a paired review whose live snapshot is `no_conflict` or `candidate_unavailable`, and only from the owner's delivered notice or an acknowledged offer. The dismissal is terminal and writes nothing else: no decision, no occurrence and no lunar marker. Dismissed identities are neither approved nor skipped. A conflict marker is released while the latest paired review naming it is dismissed. The next projection then qualifies and conflict-checks the batch normally. A renewed conflict at the same start captures a new review round and a new notice. | Native: `UD-dismissal-*`, `UD-dismissed-*`, `UD-renewed-*` and `UV-remediation-dismissal-*`, covering the cleared-partner and passed-member scenarios. Offline: test_held_batch_dismissal. |
| B3 | The archive validator did not require the permanent markers of a skipped lunar review. | `incomplete_skip_markers` reports any skipped generic or paired review where a captured identity has no `conflict` marker. If the marker table is absent from the archive, every lunar skip is reported. | Native: `UV-remediation-*skip*`. One missing marker of four is reported, then rejected at pre-fence (fence 42501) and at activation (activation guard 42501). Offline: `test_skipped_lunar_review_requires_a_conflict_marker_for_every_identity`. |
| B4 | The Skip message understated the batch it suppresses. | Before Skip, the decision message and Details list the complete batch size and every affected start (IST). They also state that Skip permanently suppresses all of them: lunar starts are never scheduled, and civil starts stay suppressed unless reinstated. If the scope cannot be read completely, or it exceeds 60 starts, nothing is sent. | Offline: ScopeDisclosureTests and the updated inspection and routing tests. |

## Other corrections

- **Resume snapshot:** the snapshot now includes every future civil start with no row yet, including a start withheld before the pause. The preview therefore refuses instead of the apply failing on a scheduling constraint. Native: `UT-remediation-*withheld*`.
- **Replay:** a committed outcome is returned only when the supplied receipt digest equals the digest of the stored, acknowledged offer. Offline: `test_replay_is_bound_to_the_receipt_digest_of_the_stored_offer`.
- **Error classification (N2):** only `beta_active_start` and `beta_active_duration` violations are reported as `conflict_set_changed`. Any other integrity error, and an internal fault (P2117, which was P2103 for "not realized" or "no preview call"), raises and writes nothing; the journal intent stays open for recovery. The paired last-member fixture now injects a `beta_active_start` violation. Native: `UD-remediation-unrelated-integrity-fault-*`.
- **Pause after an approved grant (N1):** fail-closed behaviour is kept. A pause ends the enabling generation, and a resume that meets the same partner is refused rather than reusing the expired grant. Native: `UT-remediation-resume-after-an-approved-override-is-refused` and `UT-remediation-override-occurrence-stays-disabled-after-the-refused-resume`.
- **N3:** not a defect for supported inputs, and no redesign was made. Pair admission (`database/personal/0015_lunar_members.sql`) rejects a duplicate selected day across both profiles over the whole future common window, including dates beyond the projection horizon. Forecasts are immutable (`0012_generic_lunar.sql`). A count discrepancy requires bypassing admission or damaged data.
- **Contention wording:** the two-session paired race is post-write, pre-commit contention. Session A has completed every member write when it waits. The race shows the writer lock and the proposal row held until commit, with the worker queued behind them. It is not a stress test, and no mid-member interleaving is claimed. The label suffix `mid-batch` is unchanged so it stays comparable with the preserved evidence.

## Inventory

| Inventory | At 278bd57 | This candidate |
| --- | --- | --- |
| Offline tests (`tests`, `tests/panchang`, `tests/experimental_unified`) | 871 + 86 + 144 = 1,101 | 871 + 86 + 172 = 1,129 (cycle 2: 1,121; 1458cd8: 1,128) |
| Unified native SQL labels (`EXPECTED_LABELS.txt`) | 252 | 313 (+61 in `run_remediation.sql`; cycle 2: 282; 1458cd8: 298) |
| Total inventoried native assertions (Stage 1 620 + unified SQL + journeys 32 + REM-01 7) | 911 | 972 (cycle 2: 941; 1458cd8: 957) |
| Unified migrations | e0035_00..08 | e0035_00..09 (53 migrations in the integrated install) |

No test was removed or weakened. Two existing assertions now assert the corrected semantics instead of the defect:
- `test_approved_is_an_accepting_outcome` is replaced by the event-bound test.
- The native `UV-archive-installed-validator-wraps-stage1-and-accepts-approved-bridge-pairs` predicate keeps its label and now checks the event binding.

The `stale` count in the exception-block test rose from 2 to 3 because the integrity branch is now classified.

## Final B2 corrections (after the cycle-2 review of ed10921)

The cycle-2 review (Codex `gpt-6.2-sol`, medium) accepted B1, B3, B4 and the related corrections at source-review level. It
found two remaining B2 defects; both are corrected here without changing the reviewed mechanisms.

- **B2.1 recoverable dismissal access.** The owner command `/held` reaches `ActionRouter.present_held_review()`, which calls
  `beta.reserve_occurrence_dismissal_prompt`. That function reserves a fresh prompt for the oldest still-held paired review of
  the owner whose live snapshot is `no_conflict` or `candidate_unavailable`. It takes the writer lock and the proposal row,
  and does not depend on the notice, its acknowledgement, the offer, the withheld `projection_conflict` row or the conflict
  start. The prompt discloses that Dismiss neither approves, skips nor schedules anything. It is sent with one Dismiss
  button and acknowledged (`beta.finish_occurrence_dismissal_prompt`), after which its message is a valid dismissal origin
  for the existing owner-bound, journaled `beta.journal_dismiss_occurrence`. That function rechecks eligibility under the
  writer lock. A held review that is still decidable is not prompted; it is decided through its offer.
  Native: scenario J (no acknowledged notice, deleted conflict row, passed member, foreign owner P0002, unreceived origin
  42501, successful dismissal, duplicate dismissal and no second prompt, normal projection of the remaining batch).
  Offline: HeldReviewRecoveryTests, PromptGatewayTests and the prompt shape test.
- **B2.2 archive completeness.** `dismissal_missing`: every dismissal intent with a `dismissed` marker requires a row with
  the same operation, the bound review and the same epoch. `dismissal_incomplete`: a row with any missing column or an
  invalid reason is reported. A mismatched row is reported through `dismissal_unjournaled` and `receipt_mismatch`, as before.
  Native: scenario K (mismatch, missing row, pre-fence violations, fence rejected 42501) and scenario L (activation guard
  rejected 42501).
  Cycle-3 correction (PM-mandated; implemented by Codex `gpt-6.2-sol` medium, independently reviewed by Claude): the check is
  driven from every `dismissed` marker regardless of the intent's recorded event. Each marker requires a valid
  `occurrence_dismissal` intent whose binding names a review of the same epoch (`dismissal_intent_invalid`) and a complete row
  for that operation and review (`dismissal_missing`). When `occurrence_dismissal` or `occurrence_review` is absent, a
  dismissal intent or a `dismissed` marker yields `evidence_missing`. Native scenarios M–R cover a wrong-event-type intent,
  a missing dismissal table and a present but incomplete row, each rejected at pre-fence (fence 42501) and at activation
  (activation guard 42501).
- **Renewed-offer regression.** Scenario E now completes the renewed round with a terminal Skip. It checks permanent
  markers for every round-2 identity, the released halt and a clean archive.

## Accepted limitation: duplicate `/held` prompt after Telegram redelivery

The PM accepted this as non-blocking technical debt for the current single-user release (directive of 2026-12-10, after
the cycle-3 review of 1458cd8). No other delivery architecture is introduced for it.

- **Failure window.** `/held` reaches `ActionRouter.present_held_review()` without the Telegram update id
  (`dincharya/daily_live.py`, `/held` handler). The poller advances its durable cursor (`gate("ack", update_id + 1)`) only
  after dispatch returns. If the process stops after Telegram accepts the prompt but before that cursor write (including
  between the send and `finish_occurrence_dismissal_prompt`), Telegram redelivers the same `/held` update. The restarted
  process then reserves and sends another prompt.
- **Residual behaviour.** The owner may receive two prompts for the same held review. If the first prompt was not
  acknowledged, its message is not a dismissal origin. Pressing Dismiss on it is refused (`mismatch: origin` in the router,
  42501 in the database), and the owner uses the newer prompt. If both were acknowledged, either is a valid origin. The
  first dismissal is journaled and returns `dismissed`; any later press returns `duplicate`.
- **Protections unchanged.** Owner authentication (`beta.ui_owner`), the owner-bound origin check, the eligibility recheck
  under the writer lock and journal attestation all still apply. Dismissal idempotency (one immutable
  `occurrence_dismissal` row per review; `duplicate` for a dismissed or decided review) is unchanged. A duplicate prompt
  cannot approve, skip, materialize or dismiss anything by itself.
- **If later required.** Bind the prompt reservation to (authority epoch, update id) with a durable unique key, and suppress
  a resend for the same update.

## Native verification plan (not executed)

This plan is one bounded packet under a separate authorization.

1. **Targeted remediation verification:** launcher `--diagnostic`. It runs every group without stopping at the first failure and reports `run_remediation.sql` (61 labels), the corrected scenario I and the validator label, plus the gateway, archive and REM-01 phases. This is diagnostic evidence, not acceptance.
2. **Complete integrated run:** launcher `--run`, fail-fast, on the same pinned revision. The run is accepted only if all 972 inventoried assertions pass, LU-10 passes, and protection and cleanup are verified.
