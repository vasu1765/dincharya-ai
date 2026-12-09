# Unified M2 lunar capability matrix

Revision base `a71d76a`. All unified SQL is unexecuted: no PostgreSQL parser has run on any `e0035_*` file.
Citations are `migration-number:line name`; `tests/experimental_unified/test_lunar_capability.py` checks every one.
Migration numbers: `e0035_*` = `database/experimental/unified`, `e0034_*` = `database/experimental/stage1/migration`,
four digits = `database/personal` (installed base). Python entry point for every decision row: `OccurrenceGateway`
(`dincharya/conflict_occurrence_decision.py:96`; `reserve` 104, `decide` 129, `recover` 187).

Status: COVERED-OFFLINE = enforced by a Python path or a text invariant that an offline test fails on;
COVERED-SQL-UNEXECUTED = enforced only by SQL no database has run (offline tests are static reads of it); MISSING = absent.
Native labels: only 15 `UC-`/`UR-` labels exist for the unified SQL (candidate selection and capture); none exercises a lunar
approval. Offline ids below are in `tests/experimental_unified` (`test_lunar_approval` = LA, `test_lunar_capability` = LC).

| Row | Requirement | SQL (unified, then installed base) | Tests | Status |
| --- | --- | --- | --- | --- |
| L01 | Monthly lunar conflict override | `e0035_00:129 legacy_lunar_candidates` (monthly_dashami source), `e0035_00:115 single_lunar_candidates` (monthly generic profile), `e0035_01:34 capture_occurrence_review`, `e0035_03:350 journal_decide_occurrence`, `e0035_05:181 apply_occurrence_approval`; base `0011:241 project_lunar`, `0012:190 project_generic_lunar`, `0009:63 monthly_dashami_rule` | UC-equivalence-unified-month (native, pending); LC legacy_candidates_cover_both_annual_and_monthly_sources, installed_projectors_consume_the_shared_candidate_selection; LA CandidateQualificationTests | COVERED-SQL-UNEXECUTED |
| L02 | Annual lunar conflict override | same functions; annual source `l.annual` in `e0035_00:129 legacy_lunar_candidates`; base `0006:17 lunar_schedule`, `0012:40 lunar_generic_rule` | UC-equivalence-unified-year (native, pending); LC legacy_candidates_cover_both_annual_and_monthly_sources, generic_and_paired_candidates_have_no_frequency_fence | COVERED-SQL-UNEXECUTED |
| L03 | Generic recurrence | `e0035_00:115 single_lunar_candidates`, `e0035_00:201 project_generic_lunar_scope_base`, `e0035_05:139 occurrence_review_candidates` (path generic); base `0017:128 project_generic_lunar`, `0012:190 project_generic_lunar` | UC-equivalence-unified-month/-year; LC capture_records_every_lunar_path_from_the_shared_plan | COVERED-SQL-UNEXECUTED |
| L04 | Paired recurrence | `e0035_00:81 paired_lunar_window`, `e0035_00:100 paired_lunar_candidates`, `e0035_05:37 project_lunar_members`, `e0035_05:28 lunar_conflict_unresolved`; base `0015:153 project_lunar_members`, `0015:10 lunar_rule_member` | UC-equivalence-unified-pair-a, UR-paired-conflict-retains-entire-batch, UR-paired-repeat-keeps-one-batch (native, pending); LA PairedWriterTests | COVERED-SQL-UNEXECUTED |
| L05 | Legacy recurrence | `e0035_00:129 legacy_lunar_candidates`, `e0035_00:228 project_lunar`, `e0035_04:83 legacy_lunar_candidates` (skip predicate), `e0035_05:139 occurrence_review_candidates` (path legacy); base `0011:241 project_lunar` | UC-equivalence-legacy (native, pending); Stage 1 LR-01..LR-21 (accepted native, installed projector only); LC installed_projectors_consume_the_shared_candidate_selection | COVERED-SQL-UNEXECUTED |
| L06 | Explicit approval of the complete affected conflict set | `e0035_03:179 occurrence_review_snapshot` (digests the full candidate and partner set via `e0034_03:91 override_pairs_of`), `e0035_03:217 reserve_occurrence_offer`, `e0035_05:181 apply_occurrence_approval`; guard `e0034_05:63 override_guard` | LC decision_function_is_path_agnostic_and_delegates_to_the_path_aware_appliers; test_occurrence_revalidation SqlRevalidationShapeTests; test_occurrence_decision (receipt, binding) | COVERED-SQL-UNEXECUTED |
| L07 | Batch-atomic materialization where required | `e0035_05:181 apply_occurrence_approval` (one loop, count check), `e0035_03:350 journal_decide_occurrence` (one exception block), `e0035_05:37 project_lunar_members`; base `0015:153 project_lunar_members` | LA BatchAtomicityTests; Stage 1 lunar_regression 40_paired_atomicity (accepted native, installed writer only) | COVERED-SQL-UNEXECUTED |
| L08 | Fresh calendar qualification at decision time | `e0035_05:139 occurrence_review_candidates` (rechecks allowed, withdrawal, forecast `selected`, sunrise exclusions, window ready, whole batch); base `0017:39 lunar_rule_allowed`, `0017:34 lunar_profile_allowed` | LA CandidateQualificationTests; UC-unqualified-withheld (native, pending) | COVERED-SQL-UNEXECUTED |
| L09 | Conflict revalidation at decision time | `e0035_03:179 occurrence_review_snapshot` recomputed after the writer lock inside `e0035_03:350 journal_decide_occurrence` (candidate, pair set, plan digests; stale on any change) | test_occurrence_revalidation FreshReviewTests, SqlRevalidationShapeTests; test_action_routing DecisionRoutingTests.test_stale_decisions_surface_a_fresh_review_refusal (Python, behavioral) | COVERED-OFFLINE |
| L10 | Recovery and replay of authorized lunar decisions | `e0035_03:419 journal_replay_occurrence` (read-only), `e0035_04:154 recover_occurrence_intent`, `e0035_04:226 occurrence_violations`, `e0035_04:277 violations` | test_occurrence_recovery RecoveryJournalTests (Python fake, behavioral), ArchiveValidationShapeTests, test_occurrence_revalidation ReplayTests | COVERED-SQL-UNEXECUTED |
| L11 | Unsafe lunar re-enable stays refused | accepted `e0034_05:63 override_guard` (false-to-true on a generic or paired lunar occurrence raises); base `0012:421 fence_generic_enable`; `e0035_05` writes no UPDATE of `beta.occurrence` | LA FencesStayInPlaceTests; LC lunar_path_is_never_a_second_grant_architecture; accepted Stage 1 native: 17 guard labels plus LU-10 | COVERED-OFFLINE |
| L12 | Unrelated lunar editing out of scope | `e0035_06:30 rule_is_lunar`, `e0035_06:37 modification_unsupported` (`lunar_unsupported`), `e0035_06:152 rule_transition_unsupported` (`lunar_resume_fenced`) | LC unrelated_lunar_changes_are_refused_by_classification; test_rule_transition TransitionGatewayTests.test_resume_into_a_conflict_and_lunar_resume_are_refused_not_overridden (Python, behavioral) | COVERED-OFFLINE |

## Result

12 rows: COVERED-OFFLINE 3 (L09, L11, L12), COVERED-SQL-UNEXECUTED 9, MISSING 0.

## Shared-mechanism verification (read from code)

- One approval path: `journal_decide_occurrence` and `occurrence_review_snapshot` never branch on `rv.path`; lunar differences live only in
  `occurrence_review_candidates`, `apply_occurrence_approval` and `apply_occurrence_skip` (`e0035_05`), which reuse the Stage 1
  bridge offer and `override_guard`. `e0035_05` has one GRANT (`supersede_occurrence_skip`) and creates no table, trigger or role.
- The guard permits an INSERT of a new lunar occurrence under a consumed bridge offer (only UPDATE false-to-true is refused), so a
  lunar override never re-enables an old row. This is the intended Stage 1 boundary.
- Creation-time (non-rolling) lunar conflicts keep the installed strict refusal (`P2001`); only rolling future conflicts are
  captured for review. This is a deliberate scope limit, not a gap in the requirements as written.

## Gaps

None requiring SQL. `database/experimental/unified/e0035_08_lunar_gap.sql` is not created and `MANIFEST.sha256` is unchanged.
Residual risk: every lunar approval, skip and recovery behavior is verified only by static reads until native execution;
no native label exercises a lunar approval end to end. This is an execution gap, not an implementation gap.
