# M2 Stage 1: prototype versus authoritative schema equivalence

ASSESSMENT ONLY, NOT RUN. Base `c5125cf`. Static read of `prototypes/conflict_override_stage1/schema.sql` (P) and `database/personal/0001..0033` (A, last definition). Nothing was executed; no prototype result is evidence about the real schema until the section 5 tests pass natively. Architecture rev 3 is `M2_CONFLICT_OVERRIDE_ARCHITECTURE.md`.

## 1. Difference table

Transfer: YES / PARTIAL / NO.

| Object | Prototype (P) | Authoritative (A) | Difference | Transfer |
|---|---|---|---|---|
| occurrence columns | `schema.sql:22-29`: adds `generation`, `override_offer`, `delivered`; id identity, `UNIQUE(rule,starts)`, CHECK ends/duration | `0001:44-47`; `0011:10-14` adds `duration_minutes`, `ends`, two CHECKs (ends = starts + duration, finite) | P lacks the finite/ends-equals CHECK; `generation`, `override_offer` do not exist in A; FK targets `beta.proposal`, not P `rule` | PARTIAL: shape matches, new columns are unproven additions |
| `beta_active_start` | `:31` `proto_active_start` UNIQUE(starts) WHERE enabled AND override_offer IS NULL | `0001:48` UNIQUE(starts) WHERE enabled | Real index must be dropped and recreated under the same name (handlers match the name: `0011:144,200,219`, `0012` ui_decide); P never exercises recreate over populated data or `ON CONFLICT(rule,starts)` arbitration (`0011:133`) | PARTIAL |
| `beta_active_duration` | `:32-33` EXCLUDE gist, same predicate plus stamp test | `0011:15-16` | Same as above; A has live rows and the btree_gist dependency; recreate takes a full lock and a rebuild | PARTIAL |
| proposal vs `rule` | `:9-12` uuid, duration, offsets, int `revision`, `retries` | `0001:37-43`: request_id, uuid epoch, expires, frequency, starts, at_time, state incl. `pending`, `paused`; `0011:9` duration | P has no pending lifecycle, request id, epoch uuid or frequency; `authority.epoch` is int in P, uuid in A | NO |
| decision functions | `consume` `:183-229`, `make_offer` `:153-170` (own offer, advisory lock, RC check) | `ui_decide` `0012:248-309` (pending-proposal branch, replace via `review_change`/`apply_change`, handled `unique_violation`/`exclusion_violation` -> `conflict`), `ui_decide_v2` `0011:233`, `journal_decide` `0019:132-142` | P never calls `ui_decide`, `ui_call`, `journal_*`; A's conflict handler would catch the guard's 23505/23P01 and mark the proposal `expired` (not accepted) | NO |
| proposal and ui_* functions | `details` `:172-181`, `plan` `:126-144` | `ui_agenda_v2` `0027:9-...` (start-day, LIMIT 16, active rules, current epoch), `ui_rule_page_v2`, `ui_availability_v2`, `ui_projection_conflicts` (`0011:299-373`); Python preview `daily_review.py:244-261` | P planner uses the two SQL predicates only; real preview and agenda use different filters (state active, epoch, LIMIT) | NO |
| enable/disable semantics | `:86-95` stamp cleared on disable, `generation+1` on re-enable; `consume` `:216-217` re-enables disabled rows | `apply_change` `0001:134-160` (`UPDATE ... SET enabled=(p.state='active') WHERE starts>now()`, then `project`); `fence_restore` `0020:40`; `0017:131-136`; `fence_generic_enable` `0012:421-430` (BEFORE UPDATE OF enabled, blocks generic lunar re-enable) | A re-enables in bulk, not row by row, before `project` skips existing rows (`0011:155`); the lunar trigger interacts; prototype `delivered` stands in for real non-scheduling updates (`slot`, `delivery` tables) | PARTIAL |
| duration snapshot trigger | `occ_before` `:78-123`: snapshot and guard in one SECURITY DEFINER function | `beta.snapshot_duration` `0011:18-31` (BEFORE INSERT OR UPDATE, not definer) plus `fence_generic_enable` | A has separate triggers; fire order is by trigger name; P hides ordering by merging them. The real guard must run after `snapshot_duration`, so `NEW.ends` is set | PARTIAL |
| lunar identity | none | `lunar_generic_rule` (`0012:40-46`, `first_identity jsonb`), `lunar_generic_occurrence` PK(rule,identity), disposition `materialized|conflict`, immutable trigger (`0012:45-52,72`); members `0015:153-215`; legacy `0006:63-78` / `0009:105-125` | P has no identity, marker or forecast. Sticky conflict marker, batch withholding and P2001 are untested | NO |
| reminder slot tables | none; `consume` inserts occurrences with no slots | `beta.slot` `0001:49-59` UNIQUE(occurrence,minutes), CHECKs; `materialize_candidate` `0011:136-139` inserts only `due>now()`; `claim()` `0011:282-297` | P cannot show slot creation, resume re-pending (`0001:149-151`), `uncertain` handling, `0033` status reporting | NO |
| authority, fence, journal marker | `authority`, `marker`, `fence_restore` `:243-248`, `violations` `:231`, `activate` `:249` | `0020:28-41`, `0024:66`, `0026:27`, `journal_intent`/`journal_operation` `0019:12-25` | Stand-ins only; no recovery_epoch_fence, no attestation | NO |

Rated NO: 6 (proposal vs rule, decision functions, proposal and ui_* functions, lunar identity, reminder slots, authority/fence/journal marker).

## 2. Planner equivalence

Architecture requires one read-only enumerator shared with materialization. The civil path must enumerate:
- one-off: `frequency='once'`, only `d = p.starts`;
- daily: every day from `greatest(p.starts, today IST)` to today + 400;
- weekly: `(d - p.starts) % 7 = 0`;
- supported civil annual (`yearly`): `to_char(d,'MM-DD') = to_char(p.starts,'MM-DD')`.

Current enumeration is inline in `project_candidates` (`0011:150-166`), which calls `materialize_candidate` (`0011:130-148`) per candidate. Dispatch is `project` (`0012:238`) and `roll_forward` (`0012:311-326`), then `project_lunar` (`0011:241`, `0009:105`), `project_generic_lunar` (`0017:128-140` over `0012:190`/`0015:217`), `project_lunar_members` (`0015:153`). There is no read-only planner today.

Divergences the prototype cannot show:
1. P's `plan()` takes a candidate array; A derives candidates inside the loop, filtering `NOT EXISTS occurrence(rule,starts)` (including disabled rows) and `> now()`.
2. A skips candidates for which a row already exists (even disabled), so nothing re-enables a cancelled/paused row; P `consume` does.
3. `Feb 29` and `yearly` MM-DD matching, `at_time` AT TIME ZONE 'Asia/Kolkata' DST-less conversion, horizon 400 days: none modelled.
4. Rolling versus strict: A isolates conflicts per occurrence into `projection_conflict` (`0011:144-146`); strict raises. P has one mode.
5. Slots are created with the row (`0011:136`), filtered by `due>now()`; P has none.
6. Qualification gates (`lunar_rule_allowed`, P2001) and legacy `lunar_schedule` / `monthly_dashami` inputs.
7. `ON CONFLICT DO NOTHING` swallows `(rule,starts)` duplicates; `legacy project_lunar` uses bare `ON CONFLICT DO NOTHING` (any arbiter), so a conflict is silently dropped there.
8. A replace cancels the target and projects in one transaction (`0012:263-270`); P excludes target rows via `p_replaced` only.

## 3. Journal compatibility

Existing: kind `approval_consumption`, object `{proposal_id, revision, decision}` with decision in `accept|reject` (`authority_journal.py:212-217`), evidence `{request_id, receipt_sha256}`, dedupe keys `("approval",(proposal,revision))`, `("request",id)` (`:552-558`). SQL: binding built at `0019:116-130`, `journal_decide` `0019:132-142`, replay `0025:14-32`, intent `binding_text` <= 4096 bytes (`0019:17`), event CHECK last replaced at `0020:85`.

An `accept_override` decision requires:
- Python reader accepting a third decision value and, if extended, extra object fields (`offer_id`, `digest_sha256`, `digest_version`) without breaking `_exact` key sets for old records;
- an unchanged shape for `accept`/`reject` records so old journals, checkpoints and existing replay still verify byte for byte (canonical encoding, key sets, digest of `binding_text`);
- the SQL binding builder producing identical bytes for existing decisions (`0019:116-126`);
- replay (`0025`) distinguishing the decision kind (today it ignores it);
- dedupe keys unchanged, so an override cannot reuse a burned approval;
- reader and recovery parser shipped before any writer emits the new value;
- a new event, if used, requires replacing the CHECK (`0020:85`) and the Python `kinds`/role tables (`:32`, `:43`, `:967`).

## 4. Restore ordering

`scripts/daily-restore.sh`: `pg_restore -e -1` at `:34` (single transaction, constraints and triggers load after data); then `:35` `REVOKE ...; SELECT beta.fence_restore(); COMMIT`; `:36` asserts zero enabled authority rows.

`fence_restore` (`0020:28-42`): advisory lock `:32`, epoch renewed `:33-35`, pending proposals expired `:36`, pending slots cancelled `:38-39`, then **`:40` disables every enabled future occurrence**, `:41` ui_call uncertain. Enable is blocked afterward by `0020:18-26`, `0026:18`; activation re-checks (`0024:66-76` rejects enabled future rows and pending slots; `0026:27-50` activation).

Evidence (stamps, overlapping enabled pairs) is therefore erased from `:40` onward. The invariant check must run after `:34` and before `:35` (a separate statement in the same script between those lines), then again after `:35`, and inside `check_activation_plan`. The `-e -1` single transaction means a check before the fence sees raw restored rows; this must be proven on a real archive.

## 5. Required integration tests (real schema) - all NOT RUN

1. `T-real-index-recreate`: recreate both indexes over populated rows; names preserved; handlers still classify.
2. `T-real-trigger-order`: guard runs after `snapshot_duration`; durations judged correctly.
3. `T-real-ui-decide-conflict`: guard errors surface as `conflict`, not stamp.
4. `T-real-override-accept` (civil once/daily/weekly/yearly): offer, consume, rows, slots.
5. `T-real-enumerator-vs-materialize`: equal output per path, including existing-row skip and Feb 29.
6. `T-real-slots`: slot creation, `due>now()`, UNIQUE(occurrence,minutes), resume/pause.
7. `T-real-lunar-marker`: generic, paired, legacy untouched.
8. `T-real-journal-replay`: old records replay byte-identical; accept_override recorded and replayed.
9. `T-real-restore-order`: invariant before fence on a restored archive; pre-new-migration archive.
10. `T-real-concurrent`: worker versus decision under READ COMMITTED and a non-default role isolation.
11. `T-real-fence-generic-enable`: trigger coexists with the guard.
12. `T-real-agenda-preview`: preview matches SQL for interior points.

## 6. Verification plan and native prerequisites (no execution)

Prerequisites: native PostgreSQL 17 in the personal candidate database (`0001..0033` applied; `0033` is pinned last by `docs/daily-release.sha256`), roles from `daily-restore.sh:33`, `btree_gist`, a real `pg_dump -Fc` archive for restore ordering, Python journal fixtures from existing operations, and the golden journal vectors for byte-compatibility. Next migration number is 0034 (not designed here).

Plan: apply 0001..0033 and run the existing suites for a baseline; record the frozen SHAs of historic migrations; run the section 5 tests; run the prototype suite only as a comparison. The independent Codex reviewer judges the evidence. Acceptance requires native results. Prototype results remain design evidence only.
