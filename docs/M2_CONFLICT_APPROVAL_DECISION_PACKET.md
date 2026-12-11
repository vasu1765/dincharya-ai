# M2 conflict approval: decision packet

**DESIGN ONLY. NOT AUTHORIZED FOR IMPLEMENTATION. Owner/PM decision required.**
Base `a0faa48`. No SQL, Python or tests are changed by this document. Supersedes the open questions in
`docs/M2_CONFLICT_APPROVAL_DESIGN.md`.

## 1. Current constraint and behaviour

- `beta_active_start`: unique index on `beta.occurrence(starts) WHERE enabled` (`database/personal/0001_civil.sql:48`).
- `beta_active_duration`: `EXCLUDE USING gist (tstzrange(starts,ends,'[)') WITH &&) WHERE (enabled AND ends IS NOT NULL)`
  (`database/personal/0011_duration.sql:15`).
- `beta.decide` locks the proposal and calls `beta.project` (`0001_civil.sql:98-111`). Any violation aborts the call.
- Strict projection re-raises (`0011_duration.sql:144`). `beta.ui_decide` (live copy `0012_generic_lunar.sql:286-299`,
  earlier `0011:211-221`) catches only the two constraint names, sets the proposal `expired`, returns `conflict`. The
  replace branch (`0012:264-281`) rolls the cancel back. Rolling lunar projection records `beta.projection_conflict`
  instead (`0011:141-146`).
- Preview already discloses up to three overlaps and says "cannot be confirmed as drafted"
  (`dincharya/daily_review.py:203-219`, via `overlaps()` at `:225`). The keyboard still shows Confirm and Cancel
  (`:221-222`). Section 1 of the older design note, which says previews do not look for overlaps, is out of date.
- The disclosure is advisory and unbound. Nothing records that the owner saw it.

## 2. Proposed migration (hypothetical `0034`, not drafted)

New objects:
- Table `beta.overlap_approval(id, proposal, revision, set_hash, state, created, expires, decided_at, actor)`.
- Function `beta.ui_conflicts(actor,bot,proposal)` (read-only, returns the overlap set).
- Function `beta.ui_decide_overlap(actor,bot,p,origin,set_hash)` (`SECURITY DEFINER`, fixed `search_path`).
- Grants to `personal_gateway` only. No grant to worker or backup roles beyond SELECT for backup.

Touched objects: `beta.occurrence`, `beta.proposal`, `beta.ui_call`, `beta.ui_decide`, `beta.ui_decide_v2`,
`beta.ui_agenda_v2`, `beta.project`/`project_candidates`/`materialize_candidate`, and the two constraints.

## 3. Changing the exclusion constraint

Option A, exempt column: add `occurrence.overlap_approval uuid` and rebuild both constraints with
`WHERE enabled AND overlap_approval IS NULL`. Risk: an exempt row is invisible to every later check, so a third
appointment can overlap it unchecked and two exempt rows can overlap each other. Rebuild takes an ACCESS EXCLUSIVE
lock and rewrites the gist index.

Option B, keep both constraints, store the approved item in a separate table `beta.overlap_occurrence` that agenda,
reminders and cancel/replace union in. Risk: larger change; every reader of `beta.occurrence` (agenda, reminder
worker, backup) must be found and tested; a missed reader silently drops an appointment.

Option C, approval inserts a shifted shadow row. Rejected: it falsifies times.

**Must NOT be weakened:** the constraint stays enabled for ordinary Confirm and for rolling lunar projection; no
session, role or global bypass setting; `beta_active_start` (identical start) stays absolute unless the owner
explicitly answers question 2 otherwise; no `DROP CONSTRAINT` on a live database; exempt only the single approved row.

## 4. Approval record and lifecycle

States: `offered` -> `approved` -> `consumed`; terminal alternatives `rejected`, `expired`, `superseded`,
`changed`. Only the single authority recipient recorded in `beta.authority` may approve, in the current epoch, from
the original message (`ui_call` origin check). Binding: proposal id, proposal revision, and `set_hash = sha256` of the
sorted list of `(occurrence id, starts, ends, revision, enabled)` for every conflicting occurrence, plus the
proposal's own `(starts, ends)`. Callback `approve_overlap/<proposal>/<set_hash>`. Single use.

## 5. Revalidation at approval

In one transaction: take advisory lock `18890421`, `SELECT ... FOR UPDATE` the proposal, lock the conflicting
occurrence rows, recompute the set and hash. Equal hash: record approval, project, mark `consumed`. Different or
empty hash: no write, outcome `conflict_changed`, proposal stays pending, fresh preview offered. Proposal must be
pending, unexpired, start in the future, and revision unchanged.

## 6. Newly appearing conflicts after preview

A conflict that appears after the preview changes the hash, so approval is refused and the owner sees the new set.
Plain Confirm keeps today's behaviour (`expired`, `conflict`). A conflict that disappears downgrades to plain
confirm only after a fresh preview, never silently.

## 7. Replay and expiry

Replayed callbacks return the stored outcome with no new write (existing `ui_call` pattern). Approval expiry never
exceeds the proposal expiry (15 minutes) and may be shorter (question 6). Expired, consumed or superseded records
cannot be reactivated. A late callback after expiry yields `expired`.

## 8. Recurring schedules

Approval would cover only the first occurrence disclosed. Later occurrences of a recurring rule are still projected
under the unchanged constraints; rolling projection keeps withholding conflicts into `projection_conflict`. Recurring
rules must not receive blanket approval. Recommended: one-off only.

## 9. Rollback and migration

No down path exists in this repository's forward-only `0001..0033` sequence. Rollback is restore from backup.
Option A rewrites the index and mutates `beta.occurrence`; Option B only adds objects. Data written: approval rows,
and for A the exempt marker on one occurrence. Pre-migration backup and a populated-upgrade digest check
(pattern of `tests/native_recovery_upgrade_digest.sql`) are required.

## 10. Required native regression tests (to be created)

`tests/overlap_approval_acceptance.sql`, `tests/overlap_approval_concurrent.sql`,
`tests/overlap_approval_verify.sql`, `tests/overlap_approval_replay.sql`, `tests/overlap_approval_upgrade.sql`.
Plus existing tests that must stay green: `tests/duration_acceptance.sql` (lines 35, 49-51, 64),
`tests/lunar_verify.sql`, `tests/daily_feedback.sql`, `tests/preference_*.sql`.
Python: `tests/test_overlap_approval.py`, extend `tests/test_conflict_disclosure.py`.

## 11. Simpler alternatives

1. **Keep refusing, disclose better.** Existing preview disclosure plus naming the clash on a refused Confirm, and
   removing the Confirm button on a conflicted preview. No migration, nothing weakened. Cost: the owner can never
   double-book deliberately.
2. **Owner edits the time.** Override only by an explicit Modify that moves the new appointment; no overlap ever
   persists. No migration. Cost: still no intentional overlap.
3. **Move only the new item on request** (offer the next free slot as a new proposal). Small Python change; the
   owner must still confirm the new time.

## 12. Recommendation

1. Adopt alternative 1 now (Python only, remove Confirm from conflicted previews, name the clash on refusal).
2. Do not authorize any constraint change. If overlap approval is later wanted, choose Option B, new appointments
   only, one-off only, identical start times excluded.
3. Require a separate written authorization before any `0034` draft, and run native acceptance (see
   `docs/M2_NATIVE_ACCEPTANCE_PLAN.md`) before any merge.
