# M2 conflict override architecture (revision 2)

DESIGN ONLY. Base `5bc6e9d`. No SQL, Python or test file is created or changed by this document, and nothing here is
authorized for implementation. Revision 2 replaces revision 1 after an independent Codex review (gpt-6.2-sol, high,
read-only) returned **REDESIGN** with nine findings. Consolidated authorization request:
`M2_CONFLICT_OVERRIDE_AUTHORIZATION_PACKET.md`.

## A. Verified current facts

Every line reference below was re-read in the working tree at `5bc6e9d` (grep/sed only; nothing executed).

- `beta.occurrence` constraints: `beta_active_start` is a unique index on `starts` WHERE enabled (`0001_civil.sql:48`);
  `beta_active_duration` is `EXCLUDE gist tstzrange(starts,ends,'[)') WHERE enabled AND ends IS NOT NULL`
  (`0011_duration.sql:15-16`). A point row (ends NULL) is checked only for an identical start. A point strictly inside a
  duration is NOT blocked by SQL. `occurrence.id` is `GENERATED ALWAYS AS IDENTITY` (`0001:44`).
- Insertion funnel: `materialize_candidate` (`0011:130`) does `INSERT ... ON CONFLICT(rule,starts) DO NOTHING`, creates
  slots from `p.offsets` (`0011:137-139`) and, in rolling mode, converts a unique/exclusion violation on the two named
  constraints into a `projection_conflict` row (`0011:144-149`). Candidates come from `project_candidates` (`0011:150-166`,
  a 400-day generate_series filtered by frequency); `project` (`0012:238`) calls it strict or the generic lunar projector.
- `ui_decide` (`0012:248`) takes lock `18890421`, then `FOR UPDATE` on the proposal, and on a constraint violation expires the
  proposal and returns `conflict` (`0012:273-276,290-297`). For a replace it first runs `apply_change` cancel on the target
  inside a handled block (`0012:263-270`), so a conflict rolls the cancel back.
- Journal path: `ui_decide`/`ui_decide_v2` are revoked from `personal_gateway` (`0019:74-75`). Live decisions go through
  `journal_decide` (`0019:132`), which needs an attested intent whose object is exactly `{proposal_id,revision,decision}`
  with decision in `accept|reject` (`authority_journal.py:212-217`). Dedupe keys are `("approval",(proposal,revision))` and
  `("request",request_id)` (`authority_journal.py:552-558`). Replay is `journal_replay_decision` (`0025:14-32`), which matches
  proposal, receipt digest and event, **not** the decision kind (`0025:24`).
- `journal_approval_binding` (`0019:116-126`) binds proposal id, revision, decision, request id and a preview receipt digest
  only. It binds nothing about conflicts or timing.
- Offsets: slots are generated from the proposal row's `p.offsets` (`0011:137-139`); `0013:129-146` binds a preference
  revision per proposal (`proposal_preference`) and adds no conflict logic.
- Preview: `daily_review.py:218` calls `overlaps()` (`:244-261`), which queries `ui_agenda_v2` for the start day only
  (`day,day`, `:254-255`). `ui_agenda_v2` returns at most 16 rows (`0027:29`) and no ids. Its Python predicate flags a point
  inside a duration (`:259`), which SQL accepts. Callback token is `confirm|cancel/<uuid>` (`:241,287`).
- `ui_call` has `UNIQUE(proposal,method)` (`0002:19`): one reservation per proposal and method.
- Modification: replacement is a new proposal; its confirm cancels the target first. The UI refuses lunar replacement
  (`daily_live.py:467`).
- Legacy lunar: `roll_forward` calls `project_candidates(p,true)` then legacy `project_lunar(p)` (`0012:325-326`);
  `project_lunar` (`0011:241-263`) always materializes with `rolling=true`. A paired lunar collision writes a sticky
  `lunar_generic_occurrence.disposition='conflict'` marker (`0015:208,244`) that stops later projection (`0015:167-172`).
- Restore: `daily-restore.sh:34` runs `pg_restore -e -1`; `fence_restore` (`0020:28-45`) renews the epoch, disables authority,
  expires pending proposals and disables only occurrences with `starts>clock_timestamp()` (`0020:40`).
- `apply_change` cancel/pause disables only `starts>now()` (`0001:148`); resume re-enables those rows then calls `project`.
- Lock order everywhere: advisory `18890421` first, then row locks. No repository scheduling writer sets a transaction
  isolation level (grep: only `checkpoint_pg.py:76` and a rollback script use REPEATABLE READ, both read-only). The
  database's `default_transaction_isolation` cannot be verified offline.
- Migration lineage: `database/personal/` (0001..0033, contiguous) is authoritative for the personal `beta` schema;
  `database/migrations/` is the synthetic application series. `docs/daily-release.sha256:249` pins 0033 last;
  `tests/native_fresh_recovery.sh:215-220,266-273` applies through 0033. **Next number: 0034.**

### A.1 Facts in revision 1 that the reviewer contradicted (corrected)

| Revision 1 said | Correction (evidence) |
|---|---|
| Races are serialised by the existing locks | A lock orders writers but does not refresh a REPEATABLE READ snapshot taken before the wait (reviewer finding 1; `0012:311-316`). Safe only if every writer is READ COMMITTED, which is unverified. |
| Rehearsal records pairs and returns, so it sees all conflicts and matches confirmation by construction | The rehearsal row would still hit the unique index and exclusion constraint (`0001:48`, `0011:15`), so the first collision aborts; identity sequences advance despite rollback (`0001:44`). |
| A stale offer leaves the proposal pending; owner retries | A committed marker burns `(proposal,revision)` and `request_id` (`authority_journal.py:552-558`); `UNIQUE(proposal,method)` (`0002:19`) blocks a second reservation. Stale must be terminal. |
| A restore changes the epoch so offers are inert | Only future enabled rows are disabled (`0020:40`); elapsed enabled rows stay; archive restore loads data before post-data triggers. |
| Rollback: cancel one side of each pair, then rebuild the indexes | Cancel disables future rows only (`0001:148`); a past enabled pair blocks the rebuild. |
| `approval_consumption` can simply carry `accept_override` | The reader rejects any decision but accept/reject (`authority_journal.py:216`); replay ignores decision kind (`0025:24`). |
| Later conflicts are withheld and "need a new offer" | No UI path reviews an active series (sticky marker `0015:167`); legacy `project_lunar` runs rolling-only outside any rehearsal (`0012:326`). |
| Modification excludes the source | The Python preview has no target exclusion; the UI blocks lunar replace (`daily_live.py:467`). |

## B. Chosen design (simplest design the reviewer would accept)

One occurrence table. The two narrowed indexes are kept. Everything else is a read-only planner, an expiring offer, one
journaled transaction and an always-on validator.

**B1. Occurrence column and indexes.** `beta.occurrence.override_offer uuid NULL` references `override_offer(id)`.
`beta_active_start` becomes `WHERE enabled AND override_offer IS NULL`; `beta_active_duration` gains
`AND override_offer IS NULL` (same names, one transaction). Pre-existing rows are NULL.

**B2. Offer and pair evidence.**
`beta.override_offer(id uuid PK, epoch, proposal, proposal_revision, target uuid NULL, target_revision int NULL,
ticket uuid FK ui_call, digest_version smallint, digest char(64), pair_count int>0, expires timestamptz,
state offered|consumed|stale|expired|declined, operation uuid NULL, consumed_xid xid8 NULL)`; at most one `offered` per proposal.
`beta.override_pair(offer FK, a_rule, a_starts, b_rule, b_starts, a_ends, b_ends, PK(offer,a_rule,a_starts,b_rule,b_starts))`
with each pair stored once in canonical order. Both tables are immutable except the single `offered`->terminal transition.
Pair rows are keyed by `(rule,starts)` because the new occurrence ids do not exist at planning time.

**B3. Read-only planner.** `beta.plan_override(p, target)` is `VOLATILE`, writes nothing, consumes no sequence, and returns the
FULL conflict set: every candidate of the proposal (the same enumeration as `project_candidates`, same horizon and
qualification), compared with (i) every enabled occurrence of other rules except the target's `starts>now()` rows that the
transaction will itself disable, and (ii) the other candidates of the same proposal. Predicates are exactly the two index
predicates (identical start, or both durations with overlapping `[)` ranges). No write-then-abort rehearsal exists anywhere.

**B4. Offer binding.** Created after `reserve_preview`, bound to the preview's `ui_call` ticket (receipt), epoch, proposal id and
revision, and target id and revision. `digest` is sha256 over a versioned canonical text: line 1 `override-v1`; proposal id,
revision, epoch; frequency, starts, at_time, duration_minutes, offsets, preference revision; target id and revision; then
each pair sorted by `(a_starts,a_rule,b_starts,b_rule)` as `a_rule,a_starts,a_ends,b_rule,b_starts,b_ends` in UTC
ISO-8601, `\n`-terminated. The preview must list affected activity titles, dates and the proposed offsets. Callback is
`override/<offer uuid>` (45 bytes); the digest lives server-side and in the journal intent, not in the callback.
Expiry is at most the proposal's expiry.

**B5. One journaled override transaction** `journal_decide_override(op,actor,bot,offer,origin)`, in this order:
1. Gateway ownership; reject any isolation other than READ COMMITTED; take lock `18890421` before any scheduling read.
2. `ui_owner` (actor, bot, epoch); lock the offer, then the proposal; check `origin` equals the received preview message.
3. Replay: a terminal offer returns its stored outcome with no write, after verifying actor, bot, origin and epoch.
4. Check expiry with `clock_timestamp()` now that the lock is held; check proposal pending and same revision; for a replace,
   target active at the bound revision.
5. Re-run `plan_override`; compare the digest for equality. Mismatch or expiry: mark the offer `stale`/`expired`, expire the
   proposal (existing terminal semantics), record outcome `conflict_changed` or `offer_expired`, commit the journal marker.
   No occurrence, slot or target is touched. The owner needs a fresh proposal, request and preview.
6. Equal: inside one subtransaction, mark the offer `consumed` with `consumed_xid = pg_current_xact_id()` (the pair rows were
   stored when the offer was created) and call the unchanged `ui_decide_v2(...,true)`. Because the consumed offer exists in
   this transaction, the guard (B6) stamps the new rows. A replace cancels the target first, as today.
7. After materialization, recompute the pair set from the stamped rows and require equality with the offer. Any deviation
   (including a `conflict` result from `ui_decide_v2`) rolls back the subtransaction and takes the stale path of step 5.
8. Insert the `journal_operation` marker and commit. Existing activities are never updated; their slots and offsets are kept.

**B6. Pair guard (always enforced for enabled rows).** `BEFORE INSERT OR UPDATE` trigger on `occurrence`, sorted after
`snapshot_duration`. Disabling (`NEW.enabled` false) always returns immediately. For an enabled row it rejects any isolation
other than READ COMMITTED, takes lock `18890421` itself, finds enabled partners by the two index predicates, and then:
no partner -> allow (stamp NULL); partners all covered by `override_pair` rows of an offer that is `consumed` in the CURRENT
transaction for this row's rule -> server-assign `NEW.override_offer` to that offer; otherwise raise `23P01` carrying
constraint name `beta_active_start` or `beta_active_duration`, so existing handlers (`conflict`, `projection_conflict`) behave
as today. `override_offer` is overwritten on insert and immutable afterwards. No role, GUC or function argument can set it, no
role has table write grants, and workers and ordinary confirmation never hold a consumed offer. Re-enabling (pause/resume, any
UPDATE to enabled) that would recreate a conflict therefore fails unless a fresh offer is consumed in that transaction. A
resume that cannot be satisfied fails closed, exactly as an unexempt conflict does today.

**B7. Restore and bulk loads.** `beta.override_invariant_violations()` returns every enabled pair (any date, elapsed or future)
that is not covered by `override_pair` evidence of an offer that is `consumed`, whose `journal_intent` binding digest matches
the offer digest, and whose `journal_operation` marker exists. A new trigger on `beta.authority` refuses `enabled=true` while
the set is non-empty, so no restored or bulk-loaded database can activate with an unauthorized overlap, regardless of load
order or of triggers being absent during `pg_restore`. `daily-restore.sh` and the bulk-load script additionally call the same
function while the target is fenced and fail on any row. The check proves database-internal evidence; authenticity of the
external journal chain remains in the existing recovery inspection.

**B8. Ordinary confirmation** is unchanged. A conflict still expires the proposal and returns `conflict`.

**B9. Journal extension.** `approval_consumption` gains decision `accept_override` with object
`{proposal_id,revision,decision,offer_id,digest_sha256,digest_version}`; evidence unchanged; both dedupe keys
(`approval`, `request`) are retained, so a second decision on the same proposal revision is refused. The Python reader and
recovery readers must ship before the first offer is issued. `journal_replay_decision` (0025) is replaced to require the stored
decision kind to equal the requested one; `journal_replay_override` replays the exact stored operation.

**B10. Scope tiers.** Tier 1 (designed): new once, daily, weekly, yearly schedules. Tier 2 (designed): replace of a civil rule.
Tier 3: generic lunar, paired lunar, legacy annual/monthly lunar, lunar replace and later-rolled conflicts are **not designed
here** (section E).

## C. Security and compatibility

Grants: offer creation and the `journal_*override*` functions to `personal_gateway`; the internal decision function to nobody
(0019's revoke posture); SELECT on the new tables to `personal_backup` (extend 0029 scope). All SECURITY DEFINER, owned by
`personal_executor`, `search_path=pg_catalog,pg_temp`. `ui_decide`, `ui_decide_v2`, `materialize_candidate`, `project*` bodies,
`apply_change`, `fence_restore`, `roll_forward` are not replaced (subject to decision D5). Replaced: `journal_replay_decision`.
Existing callers and tests are unaffected because plain confirmation has no stamp path.

## D. Rollback

Preferred: disable the offer feature in the application; keep the schema, the guard, the invariant and the journal reader.
Physical downgrade is allowed only after: app stopped, target fenced, `override_invariant_violations()` reviewed, **zero**
enabled stamped rows (elapsed ones included; cancellation cannot clear them), and a recovery plan that preserves the
authenticated journal. It cannot roll back: committed overlapping occurrences and reminders already sent, `accept_override`
journal records (an old reader rejects them), and burned request/proposal identities. Otherwise restore from backup.

## E. Finding resolution

| # | Reviewer finding | Status | How the revised design handles it |
|---|---|---|---|
| 1 | Blocker: lock does not give a fresh snapshot | RESOLVED by design, test-gated | Lock taken before any scheduling read; planner and guard are VOLATILE and run after the lock; every writer that can create an enabled overlap (override function and the guard) raises unless READ COMMITTED. Unverified offline: the database default isolation; the guard makes a wrong default a loud failure instead of a silent miss. Needs the queued-worker-vs-override native test. |
| 2 | Blocker: stored approval too broad a permit | RESOLVED by design | Stamp is server-assigned and immutable; authorization requires exact pair evidence for every enabled collision, and an offer consumed in the same transaction as the write. Re-enabling needs a fresh offer. Disabling is never blocked. No grant or code path mints a stamp for workers or ordinary confirmation. |
| 3 | Blocker: rehearsal cannot collect all conflicts | RESOLVED for Tier 1-2 only; NOT resolved for lunar | Rehearsal removed; read-only planner returns the full set and burns no sequence. The planner must mirror `project_candidates`; safety does not depend on that (guard rejects undisclosed overlaps, post-check rejects extra pairs) but drift would cause false stale outcomes. Generic lunar enumeration (first identity, qualification, markers) is not specified. Sharing code with the materializer requires D5. |
| 4 | Blocker: stale result strands the retry | RESOLVED by design | Stale and expired are terminal outcomes with no schedule mutation; owner gets a fresh proposal, request and preview. Replay verifies actor, bot, origin, epoch, then returns the stored result. Expiry uses `clock_timestamp()` after the lock. |
| 5 | Blocker: restore loads rows before the trigger exists | RESOLVED by design | Invariant function over all enabled pairs (elapsed included) with journal-backed evidence, enforced by a trigger on authority activation plus the restore and bulk-load scripts. Limit: it checks database evidence, not the external journal chain. The pg_dump section order is the reviewer's cited fact (not verifiable offline). |
| 6 | Major: approval must bind what the owner saw | RESOLVED by design | Exact pairs, proposal timing, offsets, preference revision, target revision, epoch and receipt in a versioned canonical digest; live set compared for equality; slots use the bound `p.offsets`. Preview text must list activities and dates (Python work). |
| 7 | Major: recurrence and modification uncovered paths | **NOT resolved** | Later conflicts rolled in by `roll_forward` stay withheld and have no review path. Legacy `project_lunar` is outside the planner. Paired-lunar sticky marker review and lunar identity/batch rules are unspecified. Replace excludes only the target rows the transaction will disable and binds the source revision (civil only). Lunar modification remains blocked by the UI (`daily_live.py:467`). Needs PM decision D1 and D4. |
| 8 | Major: preview and enforcement disagree | PARTLY resolved | Preview, normal confirm and override would all use the database planner over the full recurrence (no 16-row cap, no start-day-only check). The policy for interior points is a PM decision (D3); tightening it needs historical row validation. |
| 9 | Major: rollback cannot handle elapsed overlaps or new history | RESOLVED by design, with stated limits | Disable-feature-first; physical downgrade gated on zero enabled stamped rows including elapsed ones; `approval_consumption` extended compatibly with both dedupe keys; replay verifies decision kind. Part of the history cannot be rolled back (section D). |

Count: 6 resolved, 2 partly resolved (3, 8), 1 not resolved (7).

## F. Tests (names; no file is created by this document)

Native SQL: `tests/conflict_override_acceptance.sql`, `_modify.sql`, `_recurrence.sql`, `_concurrent.sql`, `_journal.sql`,
`_restore.sql`, `_upgrade.sql`, `_verify.sql`; `_lunar.sql` only if D1 admits lunar. Offline: `tests/test_conflict_override.py`;
extend `test_conflict_disclosure.py`, `test_authority_journal.py`, `test_journal_operations.py`, `test_daily_review.py`. Key cases:
plain confirm over a conflict still returns `conflict` (green before and after); one-off duration override (red before, green
after) with existing rows and slots byte-identical; identical-start point override; planner returns every pair of a daily series
including later ones; queued worker versus override commit under READ COMMITTED, and a REPEATABLE READ writer refused; stale and
expired offers leave no schedule change, then a fresh preview works; replay and double tap give one outcome, foreign actor, bot,
origin or epoch gives none; forged stamp insert refused; pause then unrelated occupant then resume refused without a fresh offer;
disabling always succeeds; restore with an elapsed unauthorized pair cannot activate; replace conflict leaves the original
schedule; callback length <= 64 bytes; digest golden vectors; `pg_get_functiondef` of `ui_decide` unchanged.

## G. Unresolved items needing a PM decision

- **D1 Scope.** Are lunar (generic, paired, legacy annual/monthly) and modification sources in scope at all? The UI blocks
  lunar replace today. Recommendation: Tier 1-2 only; lunar remains unresolved (findings 3, 7).
- **D2 Callback.** The prior 114-byte `approve_overlap/<proposal>/<hash>` exceeds Telegram's 64-byte limit (not verifiable
  offline). This design uses `override/<offer uuid>` (45 bytes) so the callback carries a short ticket, not the digest. Confirm.
- **D3 Interior points.** Keep the SQL predicate (a point inside a duration is not a conflict) and make previews match it, or
  tighten SQL and validate historical rows.
- **D4 Later conflicts.** Accept that occurrences rolled in after approval remain withheld with no review flow, or fund a
  separate withheld-occurrence review feature (includes the sticky lunar marker).
- **D5 Existing functions.** Permission to extract a shared read-only enumerator from `project_candidates` (behaviour-preserving
  but touches 0011) and to replace `journal_replay_decision`; otherwise the planner duplicates the enumeration and relies on
  equivalence tests.
- **D6 Resume.** Accept that resuming a paused rule whose re-enabled rows would recreate a conflict fails closed and requires
  cancelling one side or a fresh offer.
