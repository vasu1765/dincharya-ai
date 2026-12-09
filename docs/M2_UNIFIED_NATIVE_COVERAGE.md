# Unified M2 native coverage matrix

Revision base `a71d76a`. No PostgreSQL or Docker has been executed for this document. "Native" means a label a disposable PostgreSQL
run would print. LABELS-EXIST = a unified native label exists, pending execution. STAGE1-ONLY = only the accepted Stage 1 civil
labels cover it, not the new unified SQL. GAP = no unified native label. Every GAP has offline coverage (static SQL reads or Python
fakes); offline coverage is not native evidence.

## Label counts (command output)

```
for f in <file>; do printf '%s %s\n' "$(grep -cvE '^\s*$|^#' "$f")" "$f"; done
```

| Count | File |
| --- | --- |
| 77 | `tests/experimental_stage1/archive_lifecycle/EXPECTED_LABELS.txt` |
| 106 | `tests/experimental_stage1/contract/EXPECTED_LABEL_IDS.txt` |
| 17 | `tests/experimental_stage1/contract/lunar/EXPECTED_LABELS.txt` |
| 122 | `tests/experimental_stage1/lunar_regression/sql/EXPECTED_LABELS.txt` |
| 11 | `tests/experimental_stage1/native/GATEWAY_EXPECTED_LABELS.txt` |
| 287 | `tests/experimental_stage1/planner/EXPECTED_LABELS.txt` |
| 62 | `tests/experimental_stage1/restore/EXPECTED_LABELS.txt` |
| 15 | `tests/experimental_unified/EXPECTED_LABELS.txt` |

The first six files sum to 620 (77+106+17+122+11+287). LU-10 is a separate required label printed by the lunar guard run and is not in
the 17. The restore file (62) belongs to the separate restore rehearsal and is not in the 620. The 15 unified labels are the only
native labels for `e0035_*`: 7 `UC-` (candidate equivalence and withheld) and 8 `UR-` (review inbox and notice). REM-01: 7 assertions
in `tests/integration/rem01_confirmation_native.py` (group pending, NATIVE-PENDING in `REGRESSION_INVENTORY.txt`).

## Families

| Family | Native labels | Offline tests (`tests/experimental_unified`) | Native status |
| --- | --- | --- | --- |
| Approval and skip | Stage 1: OD-00..14, OV-00..31, gateway-journal-applied-exact-disclosed-offer. Unified occurrence decisions: none | test_occurrence_decision (GatewayDecisionTests, JournalEventTests); test_action_routing DecisionRoutingTests | GAP (STAGE1-ONLY) |
| Stale and changed conflict sets | Stage 1: OV-15..OV-21, WH-00..13. Unified: none | test_occurrence_revalidation (FreshReviewTests, SqlRevalidationShapeTests) | GAP (STAGE1-ONLY) |
| Duplicate actions and notifications | UR-notice-reserve-once-even-without-ack, UR-notice-receipt-remains-bound-to-original-message, UR-notice-schedule-revision-does-not-repeat-push, UR-notice-worker-cannot-reserve, UR-civil-repeat-keeps-review-identity, UR-paired-repeat-keeps-one-batch; Stage 1 OV-13, JR-24, gateway-duplicate-owner-callback-closed. Duplicate occurrence decision: none | test_review_notice; test_occurrence_revalidation ReplayTests | LABELS-EXIST for notices and review identity; GAP for duplicate decisions |
| Replay and orphan recovery | Stage 1: JR-00..33, gateway-replay-read-only, gateway-restart-recovers-page-receipts. Unified `journal_replay_occurrence`, `recover_occurrence_intent`: none | test_occurrence_recovery RecoveryJournalTests; test_occurrence_revalidation ReplayTests | GAP (STAGE1-ONLY) |
| Civil and lunar future occurrences | UC-equivalence-civil, -legacy, -unified-month, -unified-year, -unified-pair-a, UC-unqualified-withheld, UC-paused-withheld; UR-civil-one-review-and-unaffected-occurrences; Stage 1 planner S01..S15, lunar_regression LR/DS | test_lunar_capability; test_lunar_approval | LABELS-EXIST (selection and capture only) |
| Paired batch atomicity | UR-paired-conflict-retains-entire-batch; Stage 1 lunar_regression 40_paired_atomicity (historical writer). Unified paired approval: none | test_lunar_approval BatchAtomicityTests | LABELS-EXIST for capture; GAP for approval |
| Pause and resume | None (Stage 1 has no label for the revision/generation-bound transition) | test_rule_transition (TransitionGatewayTests, TransitionSqlShapeTests); test_action_routing TransitionRoutingTests | GAP |
| Supported modification | Stage 1: OV-30, OV-31, planner S08a..S08e (source-rule exclusion). Unified identity-exact exclusion (`e0035_06`): none | test_rule_transition ModificationShapeTests | GAP (STAGE1-ONLY) |
| Reminder consistency | REM-01 seven assertions (pending); Stage 1 planner 50_slots_offsets_overlap | test_native_coverage ReminderConsistencyTests (added; no direct slot writes, digests bind offsets) | LABELS-EXIST (REM-01, pending) |
| Gateway routing and disclosure | Stage 1: gateway-* (11), DG-01..06. Unified routing and `occurrence_offer_disclosure`: none | test_action_routing (RoutingRefusalTests, DisclosureSqlShapeTests) | GAP (STAGE1-ONLY) |
| Recovery of unified authorization state | Stage 1: archive LC-* (77), restore (62). `e0035_04` occurrence validation: none | test_occurrence_recovery ArchiveValidationShapeTests | GAP (STAGE1-ONLY) |

## GAP list

Approval and skip; stale and changed sets; duplicate decisions; replay and orphan recovery; paired approval atomicity; pause and
resume; supported modification; gateway routing and disclosure; recovery of unified authorization state. The remaining native
work is one new SQL group that runs the `e0035_03` to `e0035_07` decision, recovery, transition and disclosure paths on a
disposable database. Writing it needs new SQL test files and a runner change, so it is outside this offline-only session and is
recommended as the next implementation tranche; it needs PM scoping. No family lacks offline coverage.
