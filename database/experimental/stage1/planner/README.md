# Stage 1 shared civil enumerator (experimental)

**NOT EXECUTED. NON-AUTHORITATIVE.** Nothing here has been run: no PostgreSQL, Docker, psql, network or Codex was used, and the SQL was not even syntax-checked by a server. Expect typos until the authorized run. This is not a migration, is not in `database/personal/`, and no applied migration was edited. Synthetic data only.

Base: worktree `dincharya-stage1-exp`, branch `development/m2-stage1-experimental`, commit `2a64ab1`. Uncommitted.

## What it is (Blocker 2)

One read-only enumerator, `beta.civil_enumerate(p, replaced_rule, as_of)`, is the only place civil candidates are computed.

- Planner (what the owner is shown) = `beta.civil_enumerate` rows: candidate start, local day, end, bound reminder minutes, future-only due times, predicted conflict kind and partner ids, self-excluded ids. `beta.civil_plan_digest` freezes it.
- Materializer (what is written) = `beta.civil_materialize(p, rolling, replaced_rule)`: loops over `civil_enumerate(...)` at `now()` and writes each candidate through the unchanged authoritative `beta.materialize_candidate`.
- `beta.project_candidates(p, rolling)` is replaced (CREATE OR REPLACE, same signature) by a one-line call to `civil_materialize`, so `beta.project`, `beta.decide` and `beta.roll_forward` reach the shared enumerator with no other change.

Files (all new):

| File | Purpose |
|---|---|
| `database/experimental/stage1/planner/e0034_shared_enumerator.sql` | enumerator, digest, materializer, `project_candidates` replacement |
| `tests/experimental_stage1/planner/00_run_all.sql` | one transaction, always ROLLBACK |
| `.../01_helpers.sql` | PASS/FAIL helpers, fixtures, independent reference |
| `.../10_..50_*.sql` | scenarios |
| `.../EXPECTED_LABELS.txt` | 287 expected labels (286 scenario labels plus `S99`) |

Requires a fresh disposable PG17 `dincharya_personal_candidate` with `0001..0033` applied, then `e0034_shared_enumerator.sql`, run as superuser or database owner. The run must finish within 15 minutes of `BEGIN` (owner proposals and change reviews expire at `now()+15 min` against `clock_timestamp()`).

Command, only after written authorization (not run):
`psql -X -v ON_ERROR_STOP=1 -f 00_run_all.sql` from `tests/experimental_stage1/planner/`; compare the `PASS <label>` notices with `EXPECTED_LABELS.txt`.

## Supersession (CREATE OR REPLACE only)

| Superseded authoritative definition | Replaced by |
|---|---|
| `beta.project_candidates(beta.proposal,boolean)`, `database/personal/0011_duration.sql:150-166` | delegation to `beta.civil_materialize` |

Called unchanged: `beta.materialize_candidate` (`0011:130-148`), `beta.project` (`0012:238`), `beta.roll_forward` (`0012:311`), `beta.decide`/`review_change`/`apply_change` (`0001:98-160`).

## Decisions

- `civil_enumerate` is VOLATILE: a STABLE function would reuse the calling statement's snapshot, but a caller that has just taken advisory lock 18890421 under READ COMMITTED needs a fresh snapshot per inner statement. It is read-only by construction (no write statement) and proven by state-digest equality in every comparison. Not SECURITY DEFINER; EXECUTE revoked from PUBLIC and granted to nobody (a gateway wrapper is a migration-phase item).
- Output is fully materialized before the first write (`RETURN QUERY`), so writes cannot change the iteration.
- The materializer has no `as_of` argument, so it cannot be time-shifted away from the planner. `as_of` exists only on the enumerator, for planner-only checks (Feb 29, boundaries).
- Self-exclusion: with `replaced_rule`, occurrences of that rule with `starts > as_of` are ignored as partners. That is exactly what `apply_change` disables (`0001:148`, `starts>now()`); a running occurrence (`starts <= as_of`) stays a conflict. The materializer verifies the claim before writing: if any enabled future occurrence of `replaced_rule` remains it raises `55000` and writes nothing. In the real `ui_decide` flow the disable has already happened, so the plan before and after the disable is identical (tested via digest).
- Atomicity comes from the authoritative function: occurrence and slots are written by `materialize_candidate` in one exception block; the shared materializer never swallows an error beyond the two projection-conflict names in rolling mode (`0011:144`), so any failure aborts the caller's (sub)transaction, which removes earlier candidates and all slots.

## Scenario list (labels in `EXPECTED_LABELS.txt`)

- S01 one-off via real `beta.decide`; S01b/c past and strict materialize.
- S02 daily via decide (horizon first/last day, 400 occurrences, independent future-only slot count, distinct slot ids); S02b daily with 1440 min duration (touching ranges); S02c daily past start, rolling.
- S03 weekly via decide; S03b/c past start strict and rolling.
- S04 yearly via decide; S04b/c past anniversaries, one and two anniversaries in horizon.
- S05 February 29: real clock (never Feb 28/Mar 1) and planner-only `as_of` cases (2028, 2032, non-leap empty, start on the leap day, Mar 1 control).
- S06 disabled duplicates: own disabled row skipped and left disabled with no slots; other rule's disabled row is not a conflict.
- S07 strict versus rolling: exact start (23505), duration overlap (23P01), interior points both directions (no conflict), double conflict (23505 or 23P01), rolling marker, idempotent rerun, marker cleared when the partner is disabled, partner schedule digest unchanged, self-exclusion hides only the named rule.
- S08 replace with self-exclusion: all-collide without exclusion, all-clear with it, `55000` refusal, real `review_change` -> `apply_change` -> `decide`, plan before = after = written, running occurrence not excluded (23P01), third-party collision survives (strict 23P01, rolling marker).
- S09 atomic rollback: duplicate offsets (23505) and negative offset (23514) in both modes, candidate-3 failure undoes candidates 1-2 and slots, failed replacement leaves original schedule, reminders, state and revision byte-identical, control proves the disable alone would have cancelled reminders.
- S10 SIMULATED authorized overlap (constraints dropped inside the rolled-back scenario only): existing schedule and reminders byte-identical, new slots carry only the new offsets and real ids.
- S11 bound offsets versus a newer preference revision; S12 digest stability/time drift/new conflict; S13 input rejections 22023 (null proposal, null/infinite instant, self, unknown and other-epoch replaced rule); S14 catalog facts; S15 future-only due times and the `due = instant` boundary.

Every expected rejection asserts an explicit SQLSTATE (`chk_sqlstate`); the one case that depends on constraint check order (S07e, S10b) accepts exactly `{23505, 23P01}` and prints the observed value.

## Authoritative behaviour not reproduced exactly

1. Execution strategy of `project_candidates` (`0011:150-166`): the authoritative loop streams a cursor; this materializes the plan first. Result semantics are the same (its `NOT EXISTS` also saw the loop-open snapshot), but the execution is not identical.
2. Which constraint fires first when both `beta_active_start` (`0001:48`) and `beta_active_duration` (`0011:15`) are violated: the planner reports `start`; the real order is an index-order assumption, untested. Strict materialization is asserted only as `{23505, 23P01}` for that case.
3. Authorized overlap: the guard (narrowed `beta_active_*` with override stamps, `docs/M2_CONFLICT_STAGE1_PACKET.md` section A) does not exist here; S10 only models authorization by dropping the two constraints. The real guard integration is untested.
4. `ui_decide` pre-checks and handlers (`0012:248-309`: advisory lock `:255`, `expires`, stale-start check, revision check, conflict-to-outcome mapping) are not reproduced; tests call `review_change`/`apply_change`/`decide` directly and catch the SQLSTATE in an explicit block.
5. Lunar and legacy lunar candidates (`project_lunar` `0011:241`/`0009:105`, `project_generic_lunar` `0012:190`/`0017:128`, `project_lunar_members` `0015:153`) are not enumerated. A legacy lunar or monthly Dashami rule passes through `project_candidates` today and gets only its civil start; the planner shows the same civil portion only. `beta.lunar_generic_rule` rules never reach `project_candidates` (`0012:238-246`).
6. `snapshot_duration` (`0011:18-26`) reads the duration from the proposal row at insert time; the enumerator uses the `p` it is given. Equal when `p` is a fresh row (all tests read it fresh).

## Self-review: planner/materializer divergence risks

| ID | Risk | Status |
|---|---|---|
| R1 | Candidate logic duplicated between preview and write | FIXED: single function; `project_candidates` delegates; S14c/S14d inspect definitions |
| R2 | Different `now()` in planner and materializer within one transaction | FIXED: both use `now()`; materializer has no `as_of` |
| R2b | Preview transaction versus decision transaction (days shift, first candidate elapses) | OPEN: needs `civil_plan_digest` compared at consume by the caller (not in files I own); drift is detectable (S12c) |
| R3 | Lazy evaluation lets writes alter later candidates | FIXED: `RETURN QUERY` materializes first |
| R4 | Disabled duplicates re-created or re-enabled | FIXED: S06a |
| R5 | Self-exclusion too wide (running occurrence) or too narrow | FIXED: predicate equals `apply_change`; S08h, S07f; claim verified before writing (`55000`, S08c) |
| R6 | Conflict kind attribution when both constraints fire | OPEN (cosmetic; conflict detection and rolling behaviour unaffected) |
| R7 | Concurrent writer commits a partner between plan and insert | OPEN: constraints stay the arbiter; callers must hold advisory lock 18890421 as `ui_decide`/`roll_forward` do; no concurrency test |
| R8 | Non-READ-COMMITTED isolation hides newer commits from the enumerator | OPEN: the Stage 1 guard design refuses non-RC; not in this deliverable |
| R9 | Candidates of one proposal overlapping each other | FIXED by construction and tested at the boundary (daily, 1440 min, `[)` ranges, S02b) |
| R10 | Preference changes after binding alter reminders | FIXED: enumerator reads `p.offsets` only (S11); `ui_bind_preferences` itself not exercised |
| R11 | Lunar candidates computed by separate non-shared code | OPEN (out of civil scope) |
| R12 | Authorized overlap through the real guard | OPEN (simulated only) |
| R13 | `p` passed stale versus table row (duration/revision) | OPEN-low: callers pass a freshly read row |
| R14 | Grants: no caller can execute the planner | OPEN: wrapper with owner/epoch check is a migration-phase item |
