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
| 228 | `tests/experimental_unified/EXPECTED_LABELS.txt` |

The first six files sum to 620 (77+106+17+122+11+287). LU-10 is a separate required label printed by the lunar guard run and is not in
the 17. The restore file (62) belongs to the separate restore rehearsal and is not in the 620. The 228 unified labels are the only
native labels for `e0035_*`: 15 original (7 `UC-` candidate equivalence and withheld, 8 `UR-` review inbox and notice) plus 213 new
(`UD-` decisions and legacy paths, `UV-` replay, recovery and archive, `UT-` transitions and modification journey, `UG-` gateway), all UNEXECUTED. REM-01: 7 assertions
in `tests/integration/rem01_confirmation_native.py` (group pending, NATIVE-PENDING in `REGRESSION_INVENTORY.txt`).

New native SQL groups, listed in native run order (count command: `grep -cE "^SELECT t_lr\.(chk|expect|expect_val|chk_sqlstate)\('U[DVTG]-" <file>`).
Each scenario is a BEGIN ... ROLLBACK transaction with synthetic fixtures; the shared prelude is `_unified_prelude.sql`; the new groups
add the fixture includes `_legacy_fixtures.sql`, `_journey_fixtures.sql` and `_foreign_offer.sql`. The run order of `run_native.sh` is
decisions, recovery, legacy paths, transitions, modification journey, gateway.

| File | Labels |
| --- | --- |
| `tests/experimental_unified/run_occurrence_decisions.sql` | 45 |
| `tests/experimental_unified/run_occurrence_recovery.sql` | 43 |
| `tests/experimental_unified/run_legacy_paths.sql` | 25 |
| `tests/experimental_unified/run_rule_transitions.sql` | 40 |
| `tests/experimental_unified/run_modification_journey.sql` | 21 |
| `tests/experimental_unified/run_gateway_boundaries.sql` | 39 |

## Families

| Family | New native SQL labels (count by `grep -cE` on the label prefix) | Offline tests | Native status |
| --- | --- | --- | --- |
| Approval and skip | `UD-approve-*` and `UD-skip-*` (13, `run_occurrence_decisions.sql`); `UV-supersede-*` (7, `run_occurrence_recovery.sql`). Stage 1: OD, OV, gateway-journal-applied-exact-disclosed-offer | test_occurrence_decision; test_action_routing DecisionRoutingTests | COVERED-SQL-UNEXECUTED (20) |
| Stale and changed conflict sets | `UD-stale-*` and `UD-expired-*` (15, `run_occurrence_decisions.sql`: added partner, removed partner, revision change, paused rule, aged offer). Stage 1: OV-15..OV-21, WH-00..13 | test_occurrence_revalidation | COVERED-SQL-UNEXECUTED (15) |
| Duplicate decisions | `UD-duplicate-*` (5, `run_occurrence_decisions.sql`). Duplicate notices: UR-notice-*, UR-civil-repeat-keeps-review-identity, UR-paired-repeat-keeps-one-batch | test_review_notice; test_occurrence_revalidation ReplayTests | COVERED-SQL-UNEXECUTED (5) for decisions; notices LABELS-EXIST |
| Replay and orphan recovery | `UV-replay-*` and `UV-orphan-*` (26, `run_occurrence_recovery.sql`). Stage 1: JR-00..33 | test_occurrence_recovery RecoveryJournalTests | COVERED-SQL-UNEXECUTED (26) |
| Civil and lunar future occurrences | Selection and capture: UC-*, UR-civil-*, UR-paired-*. Approval paths: `UD-lunar-*` (4, generic approve and skip, `run_occurrence_decisions.sql`) plus the civil `UD-approve-*`. Legacy-path approval: `UD-legacy-*` (25, `run_legacy_paths.sql`: annual lunar approval with a receipt-bound offer, replay with stored outcome and no writes, duplicate decision, changed conflict set, foreign receipt, monthly Dashami approval) | test_lunar_capability; test_lunar_approval; test_native_coverage | LABELS-EXIST (selection, capture); COVERED-SQL-UNEXECUTED (4 lunar approval); COVERED-SQL-UNEXECUTED (25 legacy approval, `run_legacy_paths.sql`) |
| Paired batch atomicity | `UD-paired-*` (8, `run_occurrence_decisions.sql`: approval writes every member; injected last-member failure leaves none). Stage 1 lunar_regression 40_paired_atomicity | test_lunar_approval BatchAtomicityTests | COVERED-SQL-UNEXECUTED (8) |
| Pause and resume | `UT-*` except `UT-modify-*` and `UT-journey-*` (31, `run_rule_transitions.sql`: pause, replay, resume, old revision, generation change, resume conflict, changed conflict set, rejections, lunar fence) | test_rule_transition (TransitionGatewayTests, TransitionSqlShapeTests); test_action_routing TransitionRoutingTests | COVERED-SQL-UNEXECUTED (31) |
| Supported modification | `UT-modify-*` (9, `run_rule_transitions.sql`: source identity exclusion, stranger conflict, classification, 22023 rejections). End-to-end journey: `UT-journey-*` (21, `run_modification_journey.sql`: `ui_change_draft` or `ui_change_revision_v2`, `ui_finish`, `offer_override`, receipt-bound `journal_decide`, stale drafts) | test_rule_transition ModificationShapeTests; test_native_coverage | COVERED-SQL-UNEXECUTED (9) for `civil_enumerate`; COVERED-SQL-UNEXECUTED (21) for the end-to-end journey |
| Reminder consistency | REM-01 seven assertions (pending); `UD-approve-reminder-slots-follow-the-written-occurrences` (1) | test_native_coverage ReminderConsistencyTests | LABELS-EXIST (REM-01, pending); COVERED-SQL-UNEXECUTED (1) |
| Gateway routing and disclosure | `UG-*` (39, `run_gateway_boundaries.sql`: foreign actor, bot, origin, offer; non-gateway fence; disclosure; status; privileges; 7 cross-owner and unknown-offer intent labels `UG-cross-owner-*`, `UG-unknown-offer-*`). Stage 1: gateway-* (11), DG-01..06 | test_action_routing (RoutingRefusalTests, DisclosureSqlShapeTests); test_native_coverage | COVERED-SQL-UNEXECUTED (39) |
| Recovery of unified authorization state | `UV-archive-*` (10, `run_occurrence_recovery.sql`: validator over archive copies). Stage 1: archive LC-* (77), restore (62) | test_occurrence_recovery ArchiveValidationShapeTests | COVERED-SQL-UNEXECUTED (10) |

## GAP list

COVERED-SQL-UNEXECUTED since this revision (written against the real entry points, never parsed or run):
- approval of the `legacy` path (annual lunar and monthly Dashami) through `journal_decide_occurrence`: `tests/experimental_unified/run_legacy_paths.sql`,
  25 labels (`UD-legacy-*`);
- the gateway modification journey (`ui_change_draft` / `ui_change_revision_v2`, `ui_finish`, `offer_override`, `journal_decide`, stale drafts):
  `tests/experimental_unified/run_modification_journey.sql`, 21 labels (`UT-journey-*`);
- crafted intents that name an offer of another owner or an unknown offer: `tests/experimental_unified/run_gateway_boundaries.sql`
  scenarios E and F, 7 labels (`UG-cross-owner-*`, `UG-unknown-offer-*`). P2110 is the code the migration actually raises, but only
  from `beta.recover_occurrence_intent` (e0035_04, message "occurrence intent has no offer for this owner"). The same crafted intent
  against `journal_decide_occurrence` raises 42501 ("occurrence offer unavailable") and against `journal_occurrence_binding` raises
  P0002; both are asserted as such. `apply_occurrence_approval` also raises P2110 ("occurrence path not enabled") for a path that is not
  civil, legacy, generic or paired; no scenario can reach it because the review path check admits only those four values.

Still OPEN (no native SQL label): a mid-batch failure of a paired approval that is NOT injected (a real race needs two sessions and is
native-only). Everything else in the nine requested families is COVERED-SQL-UNEXECUTED: written against the real entry points but never
parsed or run. The first run may fail on defects in the migrations or in the scenarios; see the self-review below.

## Self-review: scenarios not fully grounded (all OPEN until a native run)

- Fixed in 8b90519 (unexecuted): `beta.journal_occurrence_binding` and `beta.journal_replay_occurrence` (e0035_03) compared
  `o.origin=origin` where `origin` was also a function parameter (PL/pgSQL 42702 at run time); the parameter is now `origin_arg`.
  Labels `UV-replay-*` and `UG-binding-*` are still unexecuted.
- OPEN fixture-only writes: the rule preview call (`beta.ui_call` row), partner occurrences, direct occurrence and proposal UPDATEs
  that change the world after an offer, offer aging (offer frozen-column trigger disabled for one UPDATE, `_age_offer.sql`) and the
  injected last-member failure (BEFORE INSERT trigger raising 23505 on one start). None is the asserted action.
- OPEN unverified assumptions: bridge pairs of a lunar approval pass `beta.override_guard`; paired approval yields 4 occurrences, 1
  stamped pair row and 3 `materialized` plus 1 preserved `conflict` marker; re-enabling an occurrence bumps its generation; the
  exact `applied` counts and refusal reasons asserted; resume preview counts after a pause.
- OPEN not covered: see the GAP list (the non-injected mid-batch race). The authority table holds one owner, so a foreign owner is a
  foreign actor, bot or origin, or (cross-owner scenario E) an offer re-frozen under another chat by a fixture UPDATE.
- Fixed in passing: both original native files called `t_lr.seed()` after `00_helpers.sql` had already seeded the singleton
  authority row (duplicate key on the first statement); the redundant call was removed. No label changed.
- Offline count is unchanged at 114: the inventory checks (`native_inventory.py`) run inside the existing coverage test, so the Stage 1
  runner pin did not change.
- OPEN new scenarios not fully grounded in the real entry point (added with the three gap closures; reasons, not defects):
  - `UD-legacy-*`: the synthetic `lunar_reference` row, the partner occurrences and the `beta.ui_call` row are direct fixture writes; the
    monthly Dashami scenario depends on the run date (the fixed 2027..2028 calendar needs a future day inside the 400 day window; it
    fails with T0003 otherwise). That a legacy bridge pair passes `beta.override_guard` exactly as a civil one is an unverified assumption.
  - `UD-legacy-stale-*` and `UT-journey-*` expired outcomes are returned status values (`stale|0|conflict_set_changed`, `expired`), not
    raised SQLSTATEs: the writers raise P2103 internally and the decision functions convert it. The only SQLSTATEs asserted are 42501
    (foreign receipt) and P2105 (stale draft offer).
  - `UD-legacy-intent-with-a-foreign-receipt-is-rejected-42501`, `UT-journey-intent-with-a-foreign-receipt-is-rejected-42501` and the
    override variant build the corrupted intent by editing the real binding (`t_u.attest bad_receipt`, `jsonb_set`); no gateway call
    produces a wrong receipt.
  - `UT-journey-*`: the source rule and its projection (`t_u.mk_source`, `t_u.mk_active_rule`) and the stranger partner are fixtures.
    `ui_decide` is revoked from the gateway (0019), so the journey decides through `journal_decide`, which calls `ui_decide_v2`; the
    approvals use `ui_change_draft` for a source without a duration and `ui_change_revision_v2` for a source with one (the ten-argument
    `ui_change_draft` returns no row for it). The expected reminder slot states (source `cancelled`, replacement `pending`), the
    stamped-row count of the override replacement (exactly the stranger overlap) and `ui_call` uniqueness per proposal and method are
    derived from the migrations, not observed.
  - `UG-cross-owner-*`: a second owner cannot exist (singleton authority), so scenario E re-freezes the offer under chat 9003 with the
    frozen-column trigger disabled for one UPDATE (`_foreign_offer.sql`, rolled back). Scenario F crafts the intent binding directly.
    `UG-cross-owner-offer-disclosure-returns-no-row` is the only owner-binding assertion on an open offer; replay of an undecided offer
    returns no row regardless of owner, so no replay label is made for it.
