# Lock order (EXPERIMENTAL, NOT EXECUTED, NOT PROVEN)

Scope: experimental Stage 1 candidate only. Nothing here has been run against PostgreSQL. This document states a rule, lists what the
SQL text says, and lists the checks written to test it. It does not claim deadlock freedom; the only claim is that the *text* of
every mutating function was written to follow the rule below, and tests exist that would show a violation.

## 1. The rule

For every code path that writes `proposal`, `change_review`, `occurrence`, `slot`, `authority`, `override_offer`, `override_pair`
or a journal table, the transaction order is:

1. session-ownership check (`beta.owned(role)`; takes no database lock: it consults `pg_locks` for `(943821,1|2)`);
2. `pg_advisory_xact_lock(18890421)` (one bigint key: `pg_locks` classid 0, objid 18890421, objsubid 1);
3. `beta.ui_owner` (authority `FOR SHARE`), then proposal `FOR UPDATE`, then offer `FOR UPDATE`, then writes.

Why it is needed: `beta.override_guard` (e0034_05, advisory call at line 94) takes 18890421 inside the occurrence write. A writer that
already held a proposal or authority row lock and then reached an occurrence write would wait for 18890421 while the advisory
holder waited for that row: a cycle. `fence_restore` (0020:32) takes 18890421 and then authority `FOR UPDATE`, so a writer holding
authority `FOR SHARE` before the advisory lock would also close a cycle with it.

## 2. Per-function table (live definition after the full sequence)

`Before` = sequence in the superseded definition. `After` = the installed one. `Defined at` = file:line of the winning definition.

| Function | Before | After | Defined at |
|---|---|---|---|
| `beta.decide(bigint,uuid,boolean)` | authority share, proposal `FOR UPDATE` (0001:100-101), advisory only in the guard (late) | advisory, authority share, proposal `FOR UPDATE` | e0034_06_lock_order.sql:52 (advisory :56); was 0001:98 |
| `beta.review_change(bigint,bigint,uuid,text)` | authority share, proposal `FOR SHARE`, advisory absent | advisory first | e0034_06:72 (:76); was 0001:119 |
| `beta.ui_change_draft_v2(...)` | `ui_owner`, target `FOR UPDATE`, callee later | owned, advisory, `ui_owner`, target `FOR UPDATE` | e0034_06:92 (:98); was 0011:93 |
| `beta.ui_change_draft(...)` | `ui_owner` ran before the callee's first lock | owned, advisory, `ui_owner` | e0034_06:122 (:128); was 0011:118 |
| `beta.ui_change_revision_v2(...)` | target `FOR UPDATE` before the callee | owned, advisory, `ui_owner`, target `FOR UPDATE` | e0034_06:137 (:143); was 0011:318 |
| `beta.ui_change_revision(...)` | target `FOR UPDATE` before the callee | owned, advisory, `ui_owner`, target `FOR UPDATE` | e0034_06:155 (:161); was 0008:50 |
| `beta.journal_decide(uuid,...)` | owned, advisory (0019:138), then `ui_decide_v2` | owned, advisory, derive offer from intent (read-only), route; ordinary: `require_journal_intent`, `ui_owner`, proposal, offer | e0034_08:50 (:56); was 0019:132 |
| `beta.journal_decide_override` | (new in e0034_04) | owned, READ COMMITTED check, advisory, `ui_owner`, proposal, offer, `ui_decide_v2` | e0034_04:209 (:219) |
| `beta.offer_override` / `beta.reoffer_override` | (new) | owned, advisory, `ui_owner`, proposal, offer | e0034_04:92 (:101) / :144 (:150) |
| `beta.journal_replay_decision` | advisory then historical acknowledgement writer | stable exact journal lookup | e0034_04 |
| `beta.cancel_offer` | (new) | owned, advisory, `ui_owner`, proposal, offer, update | e0034_07:125 (:130) |
| `beta.record_inspection` | (new) | owned, advisory, `ui_owner`, insert | e0034_07:104 (:109) |
| `beta.recover_override_intent` | (new) | owned, advisory, `ui_owner`, proposal, offer, offer/proposal update, marker | e0034_07:175 (:181) |
| `beta.civil_materialize` / `beta.project_candidates` | (new / 0011:150) | advisory first (re-entrant when called under a holder) | e0034_03:44 (:49) / :67 (:70) |
| `beta.override_guard()` (trigger) | (new) | takes advisory inside the occurrence write on enabling transitions; it is reached only from writers above that already hold it | e0034_05:63 (:94) |
| `beta.ui_decide` | advisory first | unchanged | 0012:248 (:255) |
| `beta.roll_forward` | advisory first | unchanged; compat redefinition (`scripts/daily-feedback-compat.sql`) has no advisory call and is refused by the precondition of e0034_06:42 | 0012:311 (:316) |
| `beta.apply_change` | advisory first | unchanged | 0001:134 (:138) |
| `beta.claim` | advisory first | unchanged | 0017:144 (:149) |
| `beta.fence_restore` | advisory, then authority `FOR UPDATE` | unchanged | 0020:28 (:32) |
| `beta.ui_decide_preference`, `beta.journal_decide_preference` | advisory first | unchanged | 0013:105 (:110), 0020:104 |
| `beta.attest_journal_intent`, `beta.require_journal_intent` | attestor session check, advisory | unchanged | 0019:31 (:38), 0019:57 (:60) |
| `beta.check_activation_plan` | authority `FOR UPDATE` in its own text | unchanged; every caller (0024:104, 0024:126, 0026:39) takes the advisory lock first | e0034_05:163 |

## 3. Disclosure and worker recovery

`ui_conflicts_v1` takes the scheduling advisory lock before the authority
share lock and reads its snapshot at READ COMMITTED. Its count wrapper
delegates to the same query. Frozen disclosure reads the stored immutable pair
rows and takes the authority share lock. It does not subsequently request the
advisory lock. The gateway issues its reads as separate autocommit calls.

The installed historical `claim()` from migration 0017 takes 18890421 before
the authority share lock and slot row claim. The historical `fence_restore()`
from 0020 takes the same advisory key before it locks authority for update.
That pair in the pinned lineage does not exhibit the previously reported
inversion. Native contention and the installed-definition check remain
required. Direct owner or superuser transactions retain administrative trust.

## 4. Exempt (no 18890421 anywhere in the call tree)

`beta.finish`, `beta.reconcile` (0001:199, :253; revoked from the operator at 0026:131), the drafting chain `ui_draft`, `ui_draft_v2`,
`reserve_duration_draft`, `ui_finish`, `ui_reply`, `log_attempt`, `draft`, `draft_v2` (authority share only). The exact list is the
`NOT IN(...)` set of check LC-DEF-30 in `tests/experimental_stage1/contract/00_installed_definitions.sql`; if a function in that
list gains an advisory call the exemption must be removed and the function added to section 2.

## 5. What is still outside the rule (stated, not hidden)

* Direct DML on `occurrence` by a superuser or the table owner, outside any function above, takes the row lock first and then the
  guard's advisory request. No application role has that privilege; it is not defended by the SQL.
* `ON CONFLICT DO NOTHING` inserts and FK key-share locks (`override_inspection` -> `override_offer`) take row locks after the advisory
  lock in the same transaction; no function takes them before.
* `pg_advisory_xact_lock` waits are subject to `deadlock_timeout` detection like any lock; an external session that takes row
  locks and then 18890421 (for example `psql`) can still deadlock with these functions. Only repository code was reviewed.

## 6. Tests that would show a violation (written, not run)

* `tests/experimental_stage1/contract/00_installed_definitions.sql`: reads `pg_get_functiondef` of every inventoried mutating
  function; FAILS if the advisory call is missing or is not before the first row lock (LC-DEF-20/21), if the compat
  `roll_forward` is installed (LC-DEF-32), or if a new unlisted writer appears (LC-DEF-30). Detector controls LC-DEF-01a/b/c show it
  fails on a bad definition. A regex over function text can be fooled by dynamic SQL; the inventory contains none.
* `tests/experimental_stage1/contract/concurrency/run_two_session.sh` (native, needs authorization): holder takes 18890421; an
  ordinary decision and `roll_forward` queue; then an override decision and `roll_forward` queue. The lock-wait query
  (`concurrency/observe.sql`) must show, for each contender, `wait_event=advisory`, the lock queued on 18890421, `backend_xid IS NULL`
  and no granted `transactionid`/`tuple` lock (it holds no row lock when it queues) and the holder in `pg_blocking_pids`. After release
  both finish with status 0, no `40P01`, and `pg_stat_database.deadlocks` is unchanged. This is evidence for two interleavings only.
