# Unified M2 native coverage matrix

Revision base `a71d76a`. No PostgreSQL or Docker has been executed for this document. "Native" means a label a disposable PostgreSQL
run would print. LABELS-EXIST = a unified native label exists, pending execution. STAGE1-ONLY = only the accepted Stage 1 civil
labels cover it, not the new unified SQL. COVERED-SQL-UNEXECUTED = native SQL labels now exist for the family and name the real
entry points, but no PostgreSQL has parsed or run them (a first run may expose defects in the SQL or in the new scenarios). GAP = no
unified native label. Every family also has offline coverage (static SQL reads or Python fakes); offline coverage is not native
evidence.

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
| 175 | `tests/experimental_unified/EXPECTED_LABELS.txt` |

The first six files sum to 620 (77+106+17+122+11+287). LU-10 is a separate required label printed by the lunar guard run and is not in
the 17. The restore file (62) belongs to the separate restore rehearsal and is not in the 620. The 175 unified labels are the only
native labels for `e0035_*`: 15 original (7 `UC-` candidate equivalence and withheld, 8 `UR-` review inbox and notice) plus 160 new
(`UD-` decisions, `UV-` replay, recovery and archive, `UT-` transitions, `UG-` gateway), all UNEXECUTED. REM-01: 7 assertions
in `tests/integration/rem01_confirmation_native.py` (group pending, NATIVE-PENDING in `REGRESSION_INVENTORY.txt`).

New native SQL groups (count command: `grep -cE "^SELECT t_lr\.(chk|expect|expect_val|chk_sqlstate)\('U[DVTG]-" <file>`). Each scenario is a
BEGIN ... ROLLBACK transaction with synthetic fixtures; the shared prelude is `_unified_prelude.sql`.

| File | Labels |
| --- | --- |
| `tests/experimental_unified/run_occurrence_decisions.sql` | 45 |
| `tests/experimental_unified/run_occurrence_recovery.sql` | 43 |
| `tests/experimental_unified/run_rule_transitions.sql` | 40 |
| `tests/experimental_unified/run_gateway_boundaries.sql` | 32 |

## Families

| Family | New native SQL labels (count by `grep -cE` on the label prefix) | Offline tests | Native status |
| --- | --- | --- | --- |
| Approval and skip | `UD-approve-*` and `UD-skip-*` (13, `run_occurrence_decisions.sql`); `UV-supersede-*` (7, `run_occurrence_recovery.sql`). Stage 1: OD, OV, gateway-journal-applied-exact-disclosed-offer | test_occurrence_decision; test_action_routing DecisionRoutingTests | COVERED-SQL-UNEXECUTED (20) |
| Stale and changed conflict sets | `UD-stale-*` and `UD-expired-*` (15, `run_occurrence_decisions.sql`: added partner, removed partner, revision change, paused rule, aged offer). Stage 1: OV-15..OV-21, WH-00..13 | test_occurrence_revalidation | COVERED-SQL-UNEXECUTED (15) |
| Duplicate decisions | `UD-duplicate-*` (5, `run_occurrence_decisions.sql`). Duplicate notices: UR-notice-*, UR-civil-repeat-keeps-review-identity, UR-paired-repeat-keeps-one-batch | test_review_notice; test_occurrence_revalidation ReplayTests | COVERED-SQL-UNEXECUTED (5) for decisions; notices LABELS-EXIST |
| Replay and orphan recovery | `UV-replay-*` and `UV-orphan-*` (26, `run_occurrence_recovery.sql`). Stage 1: JR-00..33 | test_occurrence_recovery RecoveryJournalTests | COVERED-SQL-UNEXECUTED (26) |
| Civil and lunar future occurrences | Selection and capture: UC-*, UR-civil-*, UR-paired-*. Approval paths: `UD-lunar-*` (4, generic approve and skip, `run_occurrence_decisions.sql`) plus the civil `UD-approve-*`. Legacy-path approval: none | test_lunar_capability; test_lunar_approval | LABELS-EXIST (selection, capture); COVERED-SQL-UNEXECUTED (4 lunar approval) ; legacy approval GAP |
| Paired batch atomicity | `UD-paired-*` (8, `run_occurrence_decisions.sql`: approval writes every member; injected last-member failure leaves none). Stage 1 lunar_regression 40_paired_atomicity | test_lunar_approval BatchAtomicityTests | COVERED-SQL-UNEXECUTED (8) |
| Pause and resume | `UT-*` except `UT-modify-*` (31, `run_rule_transitions.sql`: pause, replay, resume, old revision, generation change, resume conflict, changed conflict set, rejections, lunar fence) | test_rule_transition (TransitionGatewayTests, TransitionSqlShapeTests); test_action_routing TransitionRoutingTests | COVERED-SQL-UNEXECUTED (31) |
| Supported modification | `UT-modify-*` (9, `run_rule_transitions.sql`: source identity exclusion, stranger conflict, classification, 22023 rejections). The full gateway modification journey (ui_change_draft, ui_decide): none | test_rule_transition ModificationShapeTests | COVERED-SQL-UNEXECUTED (9) for `civil_enumerate`; end-to-end journey GAP |
| Reminder consistency | REM-01 seven assertions (pending); `UD-approve-reminder-slots-follow-the-written-occurrences` (1) | test_native_coverage ReminderConsistencyTests | LABELS-EXIST (REM-01, pending); COVERED-SQL-UNEXECUTED (1) |
| Gateway routing and disclosure | `UG-*` (32, `run_gateway_boundaries.sql`: foreign actor, bot, origin, offer; non-gateway fence; disclosure; status; privileges). Stage 1: gateway-* (11), DG-01..06 | test_action_routing (RoutingRefusalTests, DisclosureSqlShapeTests) | COVERED-SQL-UNEXECUTED (32) |
| Recovery of unified authorization state | `UV-archive-*` (10, `run_occurrence_recovery.sql`: validator over archive copies). Stage 1: archive LC-* (77), restore (62) | test_occurrence_recovery ArchiveValidationShapeTests | COVERED-SQL-UNEXECUTED (10) |

## GAP list

Still GAP (no native SQL label): approval of the `legacy` path (annual lunar and monthly Dashami) through `journal_decide_occurrence`;
the full gateway modification journey (`ui_change_draft` then `ui_decide` against the e0035_06 enumerator); a mid-batch failure of a
paired approval that is NOT injected (a real race needs two sessions); crafted intents that name an offer of another owner (P2110
"no offer for this owner"). Everything else in the nine requested families is COVERED-SQL-UNEXECUTED: written against the real entry
points but never parsed or run. The first run may fail on defects in the migrations or in the scenarios; see the self-review in the
commit message of the tranche.

## Self-review: scenarios not fully grounded (all OPEN until a native run)

- OPEN suspected defect, not fixed (migration pins): `beta.journal_occurrence_binding` and `beta.journal_replay_occurrence` (e0035_03)
  compare `o.origin=origin` / `x.origin=origin` where `origin` is also a function parameter; PL/pgSQL raises 42702 (ambiguous
  reference) at run time under the default `variable_conflict`. Labels `UV-replay-*` and `UG-binding-*` fail until it is fixed.
- OPEN fixture-only writes: the rule preview call (`beta.ui_call` row), partner occurrences, direct occurrence and proposal UPDATEs
  that change the world after an offer, offer aging (offer frozen-column trigger disabled for one UPDATE, `_age_offer.sql`) and the
  injected last-member failure (BEFORE INSERT trigger raising 23505 on one start). None is the asserted action.
- OPEN unverified assumptions: bridge pairs of a lunar approval pass `beta.override_guard`; paired approval yields 4 occurrences, 1
  stamped pair row and 3 `materialized` plus 1 preserved `conflict` marker; re-enabling an occurrence bumps its generation; the
  exact `applied` counts and refusal reasons asserted; resume preview counts after a pause.
- OPEN not covered: see the GAP list. The foreign owner can only be a foreign actor, bot or origin because the authority table holds one
  owner.
- Fixed in passing: both original native files called `t_lr.seed()` after `00_helpers.sql` had already seeded the singleton
  authority row (duplicate key on the first statement); the redundant call was removed. No label changed.
- Offline count is unchanged at 114: the inventory checks (`native_inventory.py`) run inside the existing coverage test, so the Stage 1
  runner pin did not change.
