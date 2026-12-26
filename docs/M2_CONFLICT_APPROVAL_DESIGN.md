# M2 conflict approval: design investigation

Status: design only (base 48b9061). No code, SQL or tests changed.

## 1. Current behaviour

- Safeguards: `beta_active_start` unique index (`database/personal/0001_civil.sql:48`) and
  `beta_active_duration` EXCLUDE gist on `tstzrange(starts,ends,'[)')` where `enabled AND ends IS NOT NULL`
  (`0011_duration.sql:15`). Both are on `beta.occurrence`.
- Preview: one-off and recurring previews (`dincharya/daily_live.py:636-644`, `reserve_preview` ~663) show only
  Confirm / Cancel buttons. They do not look for overlaps. The owner learns of a conflict only after pressing Confirm.
- Confirm: `beta.ui_decide` (the live definition is `0012_generic_lunar.sql:248`, which supersedes `0011:173`) calls
  `beta.decide` (`0001_civil.sql:98`), which calls `beta.project` -> `project_candidates(p,false)` -> `materialize_candidate`
  (`0011:128-147`). In strict (non-rolling) mode the exclusion violation is re-raised.
- `ui_decide` catches it (`0012:~289-296`; same code at `0011:217-222`). It checks that the constraint is
  `beta_active_start` or `beta_active_duration`, then sets `proposal.state='expired'` and returns outcome `'conflict'`.
  `ui_decide_v2` (`0011:~236`) wraps `ui_decide`. The replace/cancel branch (`0012:~275`) also returns `'conflict'`,
  rolls back the cancel in a subtransaction, and expires the replacement.
- Owner sees: Telegram text "Schedule conflict. No appointment was created." (`lunar_development.py:446`) or "Time
  already occupied / Please choose another time." (`daily_review.py:13,16`). The text does not say which appointment
  clashes. The proposal is dead and the owner must start again.
- `lunar_development.py:412-421` shows only a count ("Existing appointments on that date: N"). That is the separate
  owner-engine path. `ui_projection_conflicts` (`daily_live.py:446`) returns only a count, and only for rolling
  (lunar) withholds.

## 2. Why ordinary confirmation must not override

The preview and the Confirm button cover only title, time and offsets. The owner has not been shown any overlap, so a
Confirm press is consent to that schedule only. If Confirm also meant "double-book", a stale preview, a retry or a
mis-tap could create overlapping occurrences. The exclusion constraints are the last line of defence and exist
precisely because confirmation is cheap. Consent to an overlap needs its own action, taken after disclosure, naming
what is being overlapped.

## 3. Proposed minimal design

(a) Separate decision. `confirm/<proposal>` keeps today's meaning and still fails with a conflict. A new
`approve_overlap/<proposal>/<set_hash>` callback is created only on a conflict preview. The override record binds:
proposal id, proposal revision, and the sorted list of conflicting occurrence ids with their `(starts,ends,revision)`,
reduced to `set_hash`. It is single-use and expires with the proposal.

(b) Preview text, shown before any decision:
"Conflict: <title> <start>-<end> overlaps <other title> <start>-<end> (and N more). Approve anyway keeps both
appointments, so they will overlap." Buttons: Approve anyway | Modify | Reject. "Approve anyway" is never the default
and never appears on a non-conflicting preview.

(c) Revalidation. At approval, in one transaction holding the existing advisory lock `18890421` and the proposal row
lock, recompute the overlap set. If it differs from the disclosed set in any way (added, removed or changed), refuse
with `'conflict_changed'` and show a new preview. If it is empty, treat it as an ordinary confirm. The proposal must
still be pending and unexpired, and the epoch/owner/origin message checks in `ui_decide` still apply.

(d) The constraints are unchanged. An approved overlap needs a data representation that the EXCLUDE clause can
tolerate without dropping it (see section 4). It must be explicit and per-occurrence, never a session or global
bypass.

## 4. SQL contract change

| Change | Class |
|---|---|
| Add `beta.ui_conflicts(actor,bot,proposal)` (read-only; returns the overlap set with ids, titles and times) and call it for the preview | MIGRATION-REQUIRED (new function and grants). Python could instead query `beta.ui_agenda_v2` (exists, `0011`) to compute overlaps client-side, which is NO-MIGRATION. |
| New table `beta.overlap_approval(proposal,revision,set_hash,approved_at,consumed)` | MIGRATION-REQUIRED |
| New `beta.ui_decide_overlap(actor,bot,p,origin,set_hash)`, `SECURITY DEFINER`, which revalidates, records the approval and projects | MIGRATION-REQUIRED |
| Let the approved occurrence coexist. Add a nullable `overlap_approval` column to `beta.occurrence` and narrow both constraints to `WHERE enabled AND overlap_approval IS NULL`. The EXCLUDE is rebuilt with that predicate | MIGRATION-REQUIRED, highest risk. Two rows approved against each other would both be exempt. Alternative: keep the EXCLUDE as is and store the second item as a linked "overlap-approved" row in a separate table that agenda and reminders union in. That is larger, but it never weakens the constraint. |
| Expiry: a pending overlap approval expires with the proposal; `ui_decide` keeps `expired` on plain Confirm | Part of the above |
| Python: conflict preview text, three-button keyboard, callback routing, reply strings | NO-MIGRATION |

All SQL items need owner approval before any migration is drafted.

## 5. Risks and failure modes

- Stale conflict set: handled by revalidation in 3(c). The hash must cover times as well as ids, because an occurrence
  could be moved or replaced under the same rule.
- Concurrent edits: the advisory lock plus `FOR UPDATE` on the proposal serialise the decision. The existing occurrence
  rows must also be locked, or revalidation must run in the same snapshot as the insert.
- Replay: the approval is single-use (`consumed`), keyed by proposal and `set_hash`, and goes through the existing
  `ui_call` origin-message check. A replayed callback returns the stored outcome.
- Partial rollback: the replace flow already uses a subtransaction (cancel, then decide). An overlap approval inside a
  replace must roll back the cancel on any failure, as the `0012:~275` path does for plain conflict.
- Existing expired-on-conflict behaviour is kept for plain Confirm. Tests that depend on it:
  `tests/duration_acceptance.sql:35` ("overlap allowed", expects `conflict`), `:49-51` ("replacement failed to roll
  back"), and `:64` ("conflicted projections must be atomic"). `tests/lunar_verify.sql:16-40` covers rolling
  withheld conflicts. All stay valid if plain Confirm is unchanged. If `ui_decide` were changed to keep the proposal
  pending after a conflict, these would break, so do not do that.
- Overlapping reminders: two simultaneous appointments produce simultaneous slots. Delivery and the `beta_active_start`
  unique index (same start time) need an explicit decision. An identical start time is the hardest case.
- Rolling (lunar) projection withholds conflicts by design and is out of scope. It must not auto-use an approval.

## 6. Smallest safe first step (NO-MIGRATION)

Python only. On Confirm returning `'conflict'`, run a read-only overlap lookup (existing `ui_agenda_v2` for the date
range, filtered in Python) and reply with the clashing appointment's title and time, plus "Nothing was scheduled.
Send a new time or Reject." This improves on the generic message, needs no schema change, and keeps all tests valid.
Optionally show the same overlap warning in the preview, advisory only, with the Confirm button unchanged. Defer the
override action.

## 7. Open questions (PM/owner)

1. Approve the override action at all, given it needs a migration? (yes/no)
2. Must identical start times be overlap-approvable, or only partial overlaps? (A: both / B: partial only)
3. Constraint handling: A) narrow the EXCLUDE with an approval column, or B) keep it and use a separate overlap table?
4. Do overlapping approved appointments both get reminders? (yes/no)
5. Should the first step also add the advisory warning to the preview, before Confirm? (yes/no)
6. Is the approval valid until the proposal's normal expiry (15 min), or shorter? (A: same / B: 5 min)
7. Can an override be used on replace/cancel-replace flows, or only on new appointments? (A: both / B: new only)
