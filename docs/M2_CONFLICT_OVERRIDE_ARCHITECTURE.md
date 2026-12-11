# M2 conflict override architecture (revision 3)

DESIGN ONLY. Base `da4784e` (docs-only commit over `5bc6e9d`; every line number below was re-read in this tree with grep/sed, nothing executed).
No SQL, Python or test file is created or changed; nothing is authorized for implementation. Revision 3 applies PM/owner decisions D1-D6 and replaces
revision 2. The independent Codex verdict (REDESIGN, nine findings) stays binding: section G maps each finding, decision and extra requirement to a status and
the evidence still to be produced. Packet: `M2_CONFLICT_OVERRIDE_AUTHORIZATION_PACKET.md`.

## A. Verified facts

- **Occurrence identity.** `beta.occurrence(id bigint GENERATED ALWAYS AS IDENTITY PK, rule uuid FK proposal, starts, enabled, UNIQUE(rule,starts))` (`0001:44-47`);
  `duration_minutes`, `ends` added `0011:10-14`. `snapshot_duration` forbids changing `rule,starts,duration_minutes,ends` (`0011:18-31`). No `DELETE FROM beta.occurrence`
  exists in `database/personal`; updates only set `enabled` (`0001:148`, `0012:233`, `0015:264`, `0017:135`, `0020:40`). `cancelled` is terminal (`review_change` allows only
  active->pause/cancel, paused->resume/cancel, `0001:126`). Hence `(rule,starts)` is unique forever and a row id is never reused, but a start TIME is reused freely by other
  rules after cancel, replace or recreate (new proposal uuid, new row ids). Delivery journals key `(rule,starts)` (`0021:97`).
- **What SQL blocks (D3).** `beta_active_start` = UNIQUE(starts) WHERE enabled (`0001:48`): identical start between any two enabled rows, point or duration.
  `beta_active_duration` = EXCLUDE gist `tstzrange(starts,ends,'[)') &&` WHERE `enabled AND ends IS NOT NULL` (`0011:15-16`): overlap only between two durations; touching
  end==start allowed; point rows (`ends` NULL) are outside it. So a point strictly inside a duration (either direction) or on its end boundary is NOT blocked. Both constraints see ALL enabled rows, any rule state or epoch.
- **Preview disagrees.** `daily_review.py:244-261` asks `ui_agenda_v2` for the start day only, flags a point inside a duration (`:259`); that query is `LIMIT 16`, current-epoch active rules only (`0027:29`).
- **Funnel.** `materialize_candidate` `0011:130-148`: `INSERT ... ON CONFLICT(rule,starts) DO NOTHING`, slots from `p.offsets` (`:137-139`); rolling violations of the two constraints become `projection_conflict(rule,starts,revision)`
  (`:144-146`) and are retried every tick (no row exists). `project_candidates` `0011:150-166` (400-day horizon). Strict path `ui_decide` (`0012:248`: lock, proposal `FOR UPDATE`, replace cancels the target in a handled block `:263-270`).
  Rolling path `roll_forward` (`0012:311-326`): `project_candidates(p,true)` then legacy `project_lunar` (`0011:241-263`, rolling only; `lunar_rule_allowed` is vacuously true for rules without `lunar_rule_member` rows, `0017:39-42`).
- **Lunar.** Generic single `project_generic_lunar` (`0015:217-245`; renamed `_scope_base` and wrapped by the `lunar_rule_allowed` gate, P2001 when strict, `0017:126-140`). Marker `lunar_generic_occurrence` PK(rule,identity), immutable by trigger
  (`0012:45-52,72`); a conflict marker is never retried. Paired `project_lunar_members` (`0015:153-215`): a rolling conflict withholds the whole batch, writes a sticky marker (`:208`); any marker halts rolling and raises P2001
  'lunar recurrence needs review' when strict (`:167-170`). Generic/paired rows can never be re-enabled (`fence_generic_enable` `0012:421-430`). Lunar replace is blocked (`0006:49`, `daily_live.py:467,486`); the rule page offers no Modify for lunar (`:599`); the UI has no pause/resume.
- **Journal.** `ui_decide*` revoked from the gateway (`0019:74`); `journal_decide` (`0019:132`); binding `{proposal_id,revision,decision}` + request id + receipt digest (`0019:116-126`); reader accepts only `accept|reject`
  (`authority_journal.py:212-217`); dedupe `("approval",(proposal,revision))`, `("request",id)` (`:552-558`); `journal_intent.event` CHECK lists five DB events (`0020:85`); `binding_text` <=4096 bytes (`0019:17`);
  `journal_replay_decision` ignores decision kind (`0025:14-32`).
- **Callback.** Today `confirm|cancel/<uuid>` = 44 bytes (`daily_review.py:240,285-287`), inside Telegram's 64-byte limit. `ui_call UNIQUE(proposal,method)` (`0002:19`): one preview send per proposal, so a rule cannot get a second ui_call message.
- **Isolation.** All gateway/worker/operator connections are `autocommit=True` (`personal_service.py:67`, `daily_live.py:1007`, `daily_review.py:113`). No repository writer sets an isolation level or `default_transaction_isolation` (grep of `database/ dincharya/ scripts/`);
  the only REPEATABLE READ uses are read-only (`checkpoint_pg.py:76`, `rem01_rollback_verify.py:72`). Server default unverifiable offline; `M2F_POSTGRESQL_DESIGN.md:277` assumes READ COMMITTED. Every enabling writer takes advisory `18890421` first
  (`ui_decide`, `roll_forward`, `apply_change` `0001:138`, `withdraw_synthetic_lunar`, `fence_restore` `0020:30`). Pre-existing: `claim()` takes `authority FOR SHARE` before the advisory lock (`0001:176-177`) while `fence_restore` takes advisory then `authority FOR UPDATE`; deadlock detection resolves it; unchanged here.
- **Recovery.** `daily-restore.sh:34` `pg_restore -e -1`, then `fence_restore` (`0020:28-41`): renews epoch, expires pending proposals, disables only `starts>clock_timestamp()`. Activation: `activate_recovered_epoch` -> `check_activation_plan` (`0024:66-85`, rejects only future enabled rows).
  Backup is `pg_dump -Fc` as `personal_backup` (`daily-backup.sh:29`), so each new table needs `SELECT` for it (precedent `0029`).
- **Lineage.** `database/personal/0001..0033` contiguous; `docs/daily-release.sha256:249` pins 0033 last; `native_fresh_recovery.sh:215-220` applies through 0033. **Next: 0034.**

## B. Design alternatives

| Option | Verdict |
|---|---|
| Drop both constraints, trigger only | Rejected: loses native protection for ordinary rows. |
| Narrow both indexes by a server-assigned stamp, plus pair guard (chosen) | Ordinary rows keep native constraints; stamped rows protected by guard and invariant. |
| Separate table for overridden occurrences | Rejected: breaks slots, agenda and delivery-journal joins. |
| Shift or truncate the new activity | Rejected: changes what the owner approved. |
| Write-then-abort rehearsal | Rejected (finding 3): first collision aborts, sequences burn. Replaced by a read-only shared enumerator. |
| Pending-proposal callback for later conflicts | Rejected: active rules have no pending proposal; per-occurrence review (D4). |

## C. Architecture

**C1 Objects (0034).** `occurrence.override_offer uuid NULL` FK; `beta_active_start` and `beta_active_duration` recreated under the same names with `AND override_offer IS NULL`; new `beta_enabled_starts` (btree WHERE enabled) and
`beta_enabled_range` (gist WHERE enabled AND ends IS NOT NULL) for the guard. `beta.override_offer(id, kind series|replace|occurrence, owner, bot, epoch, preview_call, proposal, proposal_revision, target, target_revision, review, digest_version, digest char(64),
pair_count, expires, state offered|consumed|stale|expired|declined, operation, consumed_xid)`; one `offered` per proposal or review. `beta.override_pair(offer, new_rule, new_starts, new_occurrence NULL, partner_occurrence, partner_rule, partner_rule_revision,
partner_starts, partner_ends, partner_title_sha, ord)`: `new_occurrence` is filled once by an AFTER trigger, so authorization ends bound to REAL row ids. Both tables are immutable except `offered`->terminal and that single fill.

**C2 Shared read-only enumerator (D5).** `beta.enumerate_candidates(p, rolling)` (VOLATILE, writes nothing) returns `(path, candidate_starts, identity jsonb, qualified, review_state)` for `civil` (`0011:150`), `generic` (`0015:217`), `paired` (`0015:153`), `legacy` (`0011:241`).
0034 replaces the four project functions to loop over it; `materialize_candidate` stays the only inserter. It carries existing qualification: `lunar_rule_allowed` gate and strict P2001 (`0017:131`), withdrawal, first-identity and common-window checks (`0015:169-196`), reference evidence for legacy.
An unqualified candidate is never enumerated, so never offered. Equivalence test: enumerator output equals what the unchanged old functions materialize on a fixture corpus, per path. `beta.plan_override(p,target)` compares enumerator output with every enabled row of any rule or epoch
(excluding only target `starts>now()` rows the transaction itself disables; an in-progress target row remains a real conflict) by exactly the two SQL predicates: identical start, or both durations with overlapping `[)`. Interior points are not conflicts (D3); preview, planner, guard and SQL share one definition. History is not touched.

**C3 Offer and callback (D2).** The offer is created after the preview reservation and before send. The preview lists affected activities (title, date, time, duration), proposed offsets and buttons `ovr/<offer uuid>` (40 bytes), `ovd/<offer uuid>/<page>` (<=46), `cancel/<proposal>`; plain Confirm is not offered when conflicts exist.
The random uuid carries nothing; the server resolves it to owner, bot, preview message (via `preview_call` chat/message), proposal, revision, epoch, expiry, operation (set at consumption) and the canonical digest, which never leaves the server except inside the journal intent.
Digest preimage `override-v2`: kind; proposal id/revision/epoch; frequency, dates, duration, offsets, preference revision; target id/revision; every candidate (path, starts, identity); pairs sorted by `(new_starts,partner_occurrence)` with partner row id, rule revision, times, title hash.

**C4 Decision transaction** `journal_decide_override(op,actor,bot,offer,origin)`: (1) gateway ownership and READ COMMITTED check; (2) advisory `18890421`; (3) `FOR UPDATE` proposal (then target), then offer/review; (4) owner, bot, epoch, origin, expiry by `clock_timestamp()`; a terminal offer returns its stored outcome, no write;
(5) re-run `plan_override`, compare digest; mismatch -> `stale`/`expired`, a terminal no-mutation outcome with a committed journal marker (the proposal expires as today; a review stays open and may be re-offered); (6) equal -> mark offer `consumed` (`pg_current_xact_id()`) and call the unchanged `ui_decide_v2(...,true)` in a subtransaction;
(7) recompute pairs from the stamped rows, require equality, else roll back to step 5; (8) insert the journal marker. Existing activities, slots and offsets are never updated.

**C5 Guard semantics (b)** (`override_guard`, BEFORE INSERT OR UPDATE on occurrence, after `snapshot_duration`; SECURITY DEFINER, pinned search_path):
- INSERT disabled: allowed. INSERT enabled, or UPDATE false->true: reject unless READ COMMITTED; take the advisory lock; find enabled partners by the two predicates; none -> stamp NULL; all covered by `override_pair` rows (new rule+starts, partner row id, matching partner times) of an offer `consumed` in the CURRENT transaction -> `NEW.override_offer := offer`;
  else raise `23505` (CONSTRAINT `beta_active_start`) or `23P01` (`beta_active_duration`), so existing handlers (`conflict`, rolling `projection_conflict`) behave as today. The stamp is server-assigned on each enabling transition.
- UPDATE leaving `enabled` unchanged: stamp, rule, starts, ends forced to OLD; no revalidation, authorization neither invalidated nor broadened. Time or identity cannot change in place (`snapshot_duration`); a change is a new rule and new rows needing a new offer.
- UPDATE true->false (pause, cancel, fence, withdrawal): always allowed; the authorization episode ends.
- Re-enable (resume): same check as INSERT. A prior grant is never reused; resuming into the same still-enabled pair needs a fresh consumed offer, otherwise it fails closed.
No role, GUC or argument can set a stamp; workers and ordinary confirmation never hold a consumed offer.

**C6 Complete disclosure (c).** `ui_override_details(actor,bot,offer,page)` returns 10 pairs per page from the frozen `override_pair` order with the total, owner/bot/epoch checked. Hard cap `pair_count<=50` (tunable, PM to confirm); above it no offer exists and the preview says to change the time.
Approve is shown only with Details. Inspection is available, not forced; a pair that cannot be paged is never authorizable.

**C7 Journal (D5).** `approval_consumption` gains decision `accept_override`, object `{proposal_id,revision,decision,offer_id,digest_sha256,digest_version}`; dedupe keys unchanged. New event `occurrence_review` (object `{review_id,rule_id,rule_revision,decision accept_override|skip,offer_id,digest_sha256,digest_version}`, dedupe `("review",id)`,`("offer",id)`),
needed because `("approval",(rule,1))` is already burned by the rule's own approval; its CHECK is replaced in 0034. `journal_replay_decision` is replaced to require equal decision kind; new `journal_replay_override`/`journal_replay_review` verify actor, bot, origin, epoch, receipt, return the stored result, write nothing.
Readers (Python and recovery) ship before the first offer. Journal authenticity (external chain, attested intent before mutation, operation identity, replay protection) is unchanged.

## D. Recurrence and lunar design

`beta.occurrence_review(id, epoch, rule, rule_revision, path, candidate_starts, identity, state withheld|offered|approved|skipped|lapsed|superseded, conflict_digest, occurrence NULL, notice_state, notified_at, UNIQUE(rule,candidate_starts))`.
- **Approved series.** Disclosed pairs inside the 400-day horizon are authorized for those rows only; reminders come from `p.offsets`. Nothing later is authorized (D4).
- **Later conflict.** The rolling projection (worker, advisory lock held) withholds only that occurrence (keeps `projection_conflict` for `/status`), upserts one review row (`ON CONFLICT DO NOTHING`; while `withheld` only the digest refreshes) and queues ONE notice. **Dedupe key `(rule,candidate_starts)`**; reserve-before-send states (reserved/sent/uncertain) make a crash yield `uncertain`, never a second push;
  a changed conflict set shows on pull (`/status` list), not by re-push. The notice carries `ovo/<review uuid>` (40 bytes); tapping creates a fresh 15-minute offer showing the disclosure with Approve (`ovr/`), Skip (`ovs/`), Details, and Modify (civil only). Approve runs C4 for that one occurrence, bound to review id, rule revision, identity and disclosed pairs;
  rule not `active` or revision changed -> stale. Skip is journaled, terminal, never retried even if the conflict clears. If the conflict clears before a decision the next tick inserts normally and the review lapses. A review lapses when `candidate_starts` passes. Never auto-approved.
- **Modified series.** Modify = replace (civil only): a new proposal, new rule uuid, new offer; the old rule is cancelled in the same transaction. Old grants name old row ids and give nothing to the new rule; old reviews become `superseded`.
- **Paused / cancelled / recreated (D6).** Pause disables future rows; cancel is terminal; recreate = new rule and rows, full disclosure. Resume has no UI path; at SQL level it fails closed under the guard on any overlap and has no fresh-review route (H3).
- **Identity reuse (a).** An activity created at a freed time is a different rule and row id; grants name partner row ids, so earlier approval cannot admit it.
- **Generic single lunar.** The enumerator yields forecast identities; the immutable marker (`0012:72`) stays as evidence; a conflict marker plus `approved` review with NULL occurrence is treated as pending; the review row links the new occurrence.
- **Legacy annual / monthly Dashami.** `project_lunar` runs through the enumerator as `legacy`; identity `{lunar_key,month_kind,day}` or `{convention,day}`; no marker; per-candidate review as civil; qualification = reviewed reference rows and `state='active'`.
- **Paired lunar.** Enumerator and review designed, existing batch atomicity kept: a rolling conflict withholds the whole new batch with one review; the sticky halt becomes "halted only while a review is unresolved"; skipped batch identities are never retried. Granularity vs D4 wording is UNRESOLVED (H1).
- **Lunar limits (unchanged, documented).** No lunar replace/modify, no re-enable of generic/paired rows, no lunar resume.

## E. Concurrency and isolation (d)

Order for every writer: (1) advisory `18890421` before any scheduling read; (2) `FOR UPDATE` proposal (new, then target); (3) offer/review row; (4) occurrence rows (written; not pre-locked, the advisory lock serialises scheduling writers). Enabling writers: `journal_decide`/`ui_decide` (gateway), `roll_forward` (worker, all four paths),
`apply_change` resume, the new override and review functions; disabling-only: `fence_restore`, `withdraw_synthetic_lunar`, 0017 gate.
**Acquiring a lock does not refresh a transaction snapshot**: under REPEATABLE READ the snapshot is fixed at the first statement (the outer `SELECT fn()` under autocommit), before the wait. So (i) the guard and new functions raise unless `current_setting('transaction_isolation')='read committed'`; (ii) planner, enumerator and the guard's partner scan are VOLATILE plpgsql whose statements start after the lock and each take a fresh snapshot under READ COMMITTED
(STABLE helpers like `lunar_rule_allowed` run inside an enclosing statement that starts after the lock); (iii) a legacy writer reading candidates under a stale snapshot fails loudly at the guard rather than missing a conflict. The database default is unverified; the concurrent test also runs with a role-level non-default isolation.

## F. Restore and recovery (f)

A full `pg_restore` loads data before post-data indexes, constraints and triggers (dump-section order cited by the reviewer; to be proven on a real archive). The guard is therefore absent while rows load, and stamped rows sit outside the narrowed indexes. Hence `override_invariant_violations()` examines ALL enabled pairs, elapsed and future, and requires for each a grant row whose offer is `consumed`,
whose `journal_intent` binding digest equals the offer digest, and whose `journal_operation` marker exists. It is called by (1) `daily-restore.sh` after `fence_restore` (any row fails; `to_regprocedure` detects a pre-0034 archive, which cannot contain stamps and keeps native constraints, and must receive 0034 under the fence before activation), (2) the replaced `check_activation_plan`, so `activate_recovered_epoch`
(`0024`) cannot enable an authority with violations, (3) any bulk-load script. `fence_restore` is not replaced: epoch renewal already makes old-epoch offers and reviews inert (epoch equality is checked everywhere; `roll_forward` projects only current-epoch rules, `0012:320`). New tables get `SELECT` for `personal_backup`.
**A database invariant check is NOT a substitute for the authenticated recovery chain** (journal tip, checkpoint, activation review, owner approval); it proves internal evidence consistency and adds an activation gate.

## G. Resolution table

| # | Item | Status | Evidence still required |
|---|---|---|---|
| F1 | Lock does not refresh snapshot | RESOLVED-BY-DESIGN | Native concurrent test (queued worker vs override); RR writer refused; run under non-default role isolation |
| F2 | Stored approval too broad | RESOLVED-BY-DESIGN | Forged stamp refused; pause, occupy, resume refused; no mint path; INSERT/UPDATE/disable/re-enable matrix |
| F3 | Rehearsal misses conflicts | PARTIAL | Civil, generic, legacy via shared enumerator; paired UNRESOLVED; enumerator-vs-materializer equivalence per path |
| F4 | Stale strands retry | RESOLVED-BY-DESIGN | Stale/expired change nothing then fresh flow works; replay verifies actor/bot/origin/epoch |
| F5 | Restore before trigger | RESOLVED-BY-DESIGN | Elapsed unauthorized pair cannot activate; pre-0034 archive test; dump order proven on real archive |
| F6 | Bind what owner saw | RESOLVED-BY-DESIGN | Digest golden vectors incl. row ids, offsets, preference revision; paging test |
| F7 | Recurrence/modification | PARTIAL | Civil, generic, legacy designed; paired UNRESOLVED (H1); notice channel unverified (H2); lunar modify/resume unsupported |
| F8 | Preview vs enforcement | RESOLVED-BY-DESIGN | Interior point accepted by preview and SQL; full horizon; non-active and other-epoch rows covered |
| F9 | Rollback | PARTIAL | Feature disable; zero-stamped-rows downgrade gate; reader compatibility; irreversible history stays (packet) |
| D1 | Scope | RESOLVED-BY-DESIGN | Section D limits documented; no new lunar editing |
| D2 | Callback ticket | RESOLVED-BY-DESIGN | <=64-byte test; binding columns |
| D3 | Point events | RESOLVED-BY-DESIGN | Section A SQL statement; planner/guard/preview equivalence; history unchanged |
| D4 | Later conflicts | PARTIAL | Civil, generic, legacy designed; paired (H1); notice delivery (H2) |
| D5 | Enumerator, journal replay | RESOLVED-BY-DESIGN | Equivalence tests; replay distinguishes accept/reject/override; no historical file edited |
| D6 | Resume fails closed | RESOLVED-BY-DESIGN | Resume with new occupant refused; no fresh-review path for resume (H3) |
| a | Occurrence identity | RESOLVED-BY-DESIGN | Native test that BEFORE INSERT sees `NEW.id`; recreate/replace gets new ids |
| b | Updates to authorized rows | RESOLVED-BY-DESIGN | C5 matrix test |
| c | Complete disclosure | RESOLVED-BY-DESIGN | Paging test; cap confirmed |
| d | Concurrency | RESOLVED-BY-DESIGN | As F1 |
| e | Calendar qualification | PARTIAL | Generic/legacy inside enumerator; paired UNRESOLVED; legacy qualification is reference evidence only (`lunar_rule_allowed` vacuous) |
| f | Recovery | RESOLVED-BY-DESIGN | As F5; authenticated chain unchanged |

Original findings: 6 RESOLVED-BY-DESIGN, 3 PARTIAL, 0 wholly unresolved. "By design" is not proof; native tests gate acceptance.

## H. Remaining unresolved

- **H1 Paired lunar granularity.** Batch-atomic review (kept) vs per-occurrence (D4 wording): owner decision plus lunar-members equivalence evidence.
- **H2 Notice channel.** No unsolicited-send path was verified; `ui_call` cannot be reused. Needs a gateway tick and reserve-before-send state; delivery semantics unproven.
- **H3 Resume.** No Telegram path; SQL resume fails closed with no fresh review (owner cancels and recreates).
- **H4 Isolation default** unverifiable offline; guard enforces, test proves.
- **H5 Pair cap** (50) and page size (10) are proposals.
- **H6** Pre-existing `claim()`/`fence_restore` lock-order inversion untouched.

## I. Stage 1 implementation addendum (experimental, NOT EXECUTED): identities and keys as implemented

Where this document and the experimental SQL differ, the SQL below is what is written; each row is recorded in
`database/experimental/stage1/contract/CONTRACT_CHANGES.md`. Sections A-H above are the design intent and are not rewritten.

| Topic | This document | As implemented in `database/experimental/stage1/migration` |
|---|---|---|
| Enumerator | `beta.enumerate_candidates(p, rolling)` for four paths | `beta.civil_enumerate(beta.proposal,uuid,timestamptz)` (e0034_02:36) and `beta.civil_materialize` (e0034_03:44), CIVIL only. Generic, paired and legacy lunar paths are not routed through it and are unchanged. |
| Approval event | `approval_consumption` with decision `accept_override`, object `{..., offer_id, digest_sha256, digest_version}` | `approval_consumption`, decision `accept`, object unchanged. The offer is bound ONLY through the evidence receipt `receipt_sha256 = e0034_restore.override_receipt(call, chat, message, offer, digest)`. `beta.journal_decide` derives the offer from the attested intent (`beta.override_offer_for_intent`, e0034_04:78) and routes to `journal_decide_override`. No Python change. |
| `occurrence_review` event, table, `journal_replay_review`, `ovo/ ovs/` notices | specified (C7, D) | NOT implemented in Stage 1. A later conflict is withheld by the existing projection as today; no review row, no notice. (H2 stays open.) |
| Offer states | offered / consumed / stale / expired | plus `cancelled` (terminal for that offer only; e0034_01:63, `beta.cancel_offer`). |
| Inspection | "available, not forced" | `beta.override_inspection(offer,page)` insert-only evidence via `beta.record_inspection`; whether Approve requires it is a gateway rule, not enforced in SQL. |
| Ordinary confirmation | not specified | An ordinary `accept` for a proposal with an OPEN offer is WITHHELD: marker `withheld`, status `expired`, offer `stale`, proposal expired, nothing written (e0034_08). An ordinary `reject` cancels the open offer. |
| Dedupe key `("approval",(proposal,revision))` | burned by the approval | Burned by a withheld attempt too; that is why the offer is closed (stale) in the same transaction instead of left open. |
| Disclosure retrieval | paged list | `beta.ui_conflicts_v1` (no LIMIT, full titles, recomputed live by the same derivation as the offer), e0034_07:70; `beta.ui_conflicts_count_v1` for the declared count. |
| Offerability | per-function predicates | one shared predicate `beta.override_offerable(beta.proposal)` (e0034_04:63). |
| Generic lunar re-enable | fence of 0012 plus wrapper gate of 0017 | both unchanged; the occurrence guard repeats the refusal and adds an enabling-write qualification gate (e0034_05:80-100). Stage 1 issues no enabling generation to a lunar occurrence. See `contract/STAGE1_VS_STAGE3.md`. |
| H6 lock-order inversion | "claim()/fence_restore untouched" | Six further inversions (decide, review_change, four `ui_change_*`) were found by reading the live text and fixed in e0034_06; `claim` and `fence_restore` both take the advisory lock first in their text and were not changed. Not proven (`contract/LOCK_ORDER.md`). |
