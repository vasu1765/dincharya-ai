# Unified M2 native coverage matrix

The Stage 1 baseline was accepted at `50107669df58f705823d3c666eef80bf37734afd`.
Unified groups are prepared for the next authorized disposable run. The Python
gateway fixture uses simulated Telegram transport and real PostgreSQL calls.
The archive group uses genuine PostgreSQL dump/restore with synthetic records.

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
| 313 | `tests/experimental_unified/EXPECTED_LABELS.txt` |
| 32 | `tests/experimental_unified/JOURNEY_EXPECTED_LABELS.txt` |

The first six files sum to 620 (77+106+17+122+11+287). LU-10 is a separate required label printed by the lunar guard run and is not in
the 17. The separate restore rehearsal inventory (62), preserved at the accepted
Stage 1 revision, is excluded from the 620.
The unified adds 313 SQL labels (15 candidate/review assertions, 213 decision,
recovery, transition and gateway boundary assertions, 12 initial lunar
approval assertions, 5 production-path assertions, 61 remediation
assertions, 7 two-session paired race assertions) and 32 end-to-end labels (21 gateway and contention, 11
archive). The integrated run also exercises the seven original REM-01 native
assertions, giving 972 inventoried assertions (620 + 313 + 32 + 7) plus LU-10
and the existing Stage 1 mandatory gates.

The runner repeats the 106 behavioral contract labels, both contention
scenarios and the 11 existing gateway labels on fresh overlay installations.
It also repeats the civil planner and lunar suites on the overlay. These
repetitions are required regression evidence and are excluded from the unique
inventories. The Stage 1 installed-definition scan and archive lifecycle run
on their original pinned schema. The unified SQL privilege tests and genuine
unified archive tests run with the overlay.

New native SQL groups, listed in native run order (count command: `grep -cE "^SELECT t_lr\.(chk|expect|expect_val|chk_sqlstate)\('U[DVTG]-" <file>`).
Each scenario is a BEGIN ... ROLLBACK transaction with synthetic fixtures; the shared prelude is `_unified_prelude.sql`; the new groups
add fixture includes for legacy paths, journeys, foreign offers and
initial lunar approvals. The run order below follows the two original groups.

| File | Labels |
| --- | --- |
| `tests/experimental_unified/run_occurrence_decisions.sql` | 45 |
| `tests/experimental_unified/run_occurrence_recovery.sql` | 43 |
| `tests/experimental_unified/run_legacy_paths.sql` | 25 |
| `tests/experimental_unified/run_rule_transitions.sql` | 40 |
| `tests/experimental_unified/run_modification_journey.sql` | 21 |
| `tests/experimental_unified/run_gateway_boundaries.sql` | 39 |
| `tests/experimental_unified/run_initial_lunar_approval.sql` | 12 |
| `tests/experimental_unified/run_production_paths.sql` | 5 |
| `tests/experimental_unified/run_remediation.sql` | 61 |

The paired race (`run_paired_race.sh`, SQL in `race_*.sql`, 7 labels, count command
`grep -cE "^SELECT t_lr\.chk\('UD-race-" tests/experimental_unified/race_observe.sql tests/experimental_unified/race_verify.sql`)
is the only group that commits. It runs last in `run_native.sh` against the empty database that the rolled-back groups leave.

## Families

Remediation (`run_remediation.sql`, 61 labels, COVERED-SQL-UNEXECUTED): B1 event-bound accepting outcome
(`UV-remediation-*series*`), B3 complete lunar skip markers at pre-fence and activation (`UV-remediation-*skip*`), B2 held-batch
dismissal for a cleared partner and a passed member with renewed review rounds and a terminal round-2 decision
(`UD-dismissal-*`, `UD-dismissed-*`, `UD-renewed-*`, `UV-remediation-dismissal-*`), recoverable dismissal access through an
owner-requested prompt (`UD-held-*`, `UD-owner-*`, `UD-prompted-*`, `UD-after-prompted-*`) and dismissal archive completeness at
pre-fence and activation for a missing, mismatched or incomplete row, a wrong-event-type intent and a missing dismissal
table (`UV-remediation-*dismissal-row*`, `UV-remediation-wrong-event-*`, `UV-remediation-missing-dismissal-table-*`,
`UV-remediation-incomplete-dismissal-row-*`), resume of a withheld start and N1 fail-closed resume (`UT-remediation-*`), and N2
integrity classification (`UD-remediation-*`). Offline: test_held_batch_dismissal, test_occurrence_recovery,
test_occurrence_revalidation, test_lunar_approval.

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

## End-to-end groups pending native execution

- `gateway_journey.py` uses the durable action router, journal operations and
  actual PostgreSQL connections to test exact restart receipts, notices, skip,
  and four-member paired approval and replay. A competing transaction inserts
  an overlap while the receipt-bound approval and the worker wait on the
  shared advisory lock. The fixture requires lock-wait evidence and checks that
  stale approval projects no batch member.
- `archive_roundtrip.sh` dumps the resulting state with the actual backup role
  and restores into fresh temporary targets. It verifies archive-bound
  validation and fencing, post-fence validation, synthetic activation,
  independent activation refusal after a deliberately corrupted receipt and
  refusal to fence a separate genuine archive containing a corrupt receipt.
- `run_initial_lunar_approval.sql` covers qualified initial generic monthly and
  annual, paired and legacy lunar approvals. It includes injected
  second-member failure and exact SQLSTATE rejection of an unqualified offer.

## Two-session paired post-write, pre-commit contention and fixture evaluation (added after the prior self-review)

`run_paired_race.sh`: the gateway session A runs the real `beta.journal_decide_occurrence` for a four-member paired batch and, after
all member writes, stays in its open transaction (a gate advisory key, not an injected failure, holds it). The worker session B runs the real
`beta.roll_forward()` and queues on advisory 18890421. A third session records `pg_locks`, `pg_stat_activity` wait events,
`pg_blocking_pids` and the proposal row lock (`FOR UPDATE NOWAIT` refused), then releases A. Two gateway sessions cannot coexist
(`beta.acquire` takes one singleton advisory lock per role), so the contender of the paired batch is the worker projection.
`run_production_paths.sql` replaces reachable fixture writes: the preview call and activation (real `ui_draft_v2`, `ui_finish`,
`journal_decide`), the re-enable (real pause and resume, generation 2) and the projection (real worker `roll_forward`).
Still fixtures, with reasons: conflicting partner occurrences (a conflicting rule cannot be approved by the ordinary path and the
rolling horizon cannot advance in a test), offer aging (15 real minutes), the injected last-member failure (injection is the
test), and the corrupted receipt. Bridge-pair acceptance, the paired row counts and the generation bump remain native-run
assumptions until the run observes them.

Scope of this evidence: it is post-write, pre-commit contention. Session A has completed every member write before it
waits, so the run shows the writer lock and the proposal row lock held until commit and the worker queued behind them. It is
not a stress test and it does not interleave another session between member writes (no mid-member contention is claimed).
The label suffix `mid-batch` of `UD-race-approver-holds-the-writer-lock-and-the-proposal-row-mid-batch` is kept unchanged for
continuity with the preserved native evidence and means the same post-write, pre-commit state.

The controlled conflict race checks that the stale path leaves the whole batch
unwritten. The SQL injection fixtures check rollback after a later write
fails. A failure induced by real operations after the batch starts writing
remains outside the proposed test inventory.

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
- The authority table holds one owner. The gateway fixtures exercise foreign
  actor, bot and origin, and the SQL fixture re-freezes an offer under a
  different chat to exercise the cross-owner row check.
- Fixed in passing: both original native files called `t_lr.seed()` after `00_helpers.sql` had already seeded the singleton
  authority row (duplicate key on the first statement); the redundant call was removed. No label changed.
- The runner requires zero skips in the umbrella application gate, pinned
  Panchang gate and standalone unified suite.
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
