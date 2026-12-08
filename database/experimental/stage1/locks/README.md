# Experimental Stage 1: writer-lock verification checks

Status: **NOT EXECUTED.** Nothing in this directory or in `tests/experimental_stage1/locks/` has been run.
No PostgreSQL, psql, Docker, network or Codex was used. The SQL has not been parsed by PostgreSQL, so
syntax or semantic mistakes are possible (open item O1). Only the lock-first detector logic was
cross-checked offline, with Python `re` approximating the PostgreSQL regex dialect, against the
function bodies in `database/personal/0001..0033` and the compat script body (all matched the
expectations below).

Scope: experimental, disposable or explicitly approved databases only. Not a replacement for any
accepted evidence. `database/personal/*`, `database/migrations/*`, `scripts/*` and
`scripts/daily-feedback-compat.sql` are unmodified.

## Files

`database/experimental/stage1/locks/helpers.sql` (this directory): session-local `pg_temp` helpers
and the writer inventory. Creates nothing persistent and writes no `beta.*` table.

`tests/experimental_stage1/locks/` (run in this order; `run_all.psql` does so with `ON_ERROR_STOP`):

| File | Labels | What a PASS establishes | What it cannot establish |
|---|---|---|---|
| `00_precondition_installed_definitions.sql` | LK-PRE-01..05, 10..15, 20..22, 30, 31, 32, 32b, 99, LK-GATE | Environment suitable; the detector flags the compat-script `roll_forward` and 4 other bad shapes (negative controls A, C, D, E, F) and accepts the 0012 one (control B); every inventoried writer resolves with one overload; installed `roll_forward` has no compat fingerprint and carries `pg_advisory_xact_lock(18890421)` unconditionally before any DML or row lock; same for all own-lock writers; delegated writers call their lock provider first | Runtime behaviour; anything about callers |
| `10_role_privileges.sql` | LK-PRIV-01..06b, 10, 11, 12, 13, 13b (+ INFO 90, 91) | Effective privileges via `has_table_privilege`, `has_any_column_privilege`, `has_function_privilege`: no app role and not PUBLIC can write `beta.occurrence`; owner is NOLOGIN non-superuser; PUBLIC has no EXECUTE on any writer; the effective EXECUTE set per writer equals the declared expectation; owner, SECURITY DEFINER flag and pinned `search_path`; default ACL does not grant PUBLIC EXECUTE | Roles created or granted after the run; the expectations themselves are from source, a mismatch needs human reconciliation |
| `20_direct_dml_rejection.sql` | LK-DML-01..04 | Every `personal_*` non-owner role is denied INSERT, UPDATE and DELETE on `beta.occurrence` at execution (SQLSTATE 42501); probes cannot change a row | TRUNCATE (never executed; covered by LK-PRIV-04); denial for superuser or owner |
| `30_isolation_defaults.sql` | LK-ISO-01..05 (+ INFO 90) | Catalogue-derived effective `default_transaction_isolation` (db+role > role > db > server) is `read committed` for every `personal_*` role; no writer pins isolation; no role/db override of read-only or replication role | Client-supplied options (PGOPTIONS, `SET SESSION CHARACTERISTICS`); behaviour under other levels |
| `40_lock_order_installed_definitions.sql` | LK-ORD-01..07 (+ INFO 04b, 90, 91) | As installed: each own-lock writer takes the advisory lock before DML or row locks, unconditionally, with only `beta.owned()` before it; delegated writers likewise; lock-free writers have no caller outside the inventory; no function with literal occurrence DML is missing from the inventory; occurrence trigger set is exactly the two known and enabled; `roll_forward` locks proposals ORDER BY id; nobody session-locks the key inside `beta` | Deadlock freedom; dynamic SQL; locks already held by a caller's outer transaction |
| `50_admin_maintenance_paths.sql` | LK-ADM-01..05b (+ INFO 03, 06, 07) | No non-superuser member of the owner role (compat script path); triggers enabled and no `session_replication_role` override; compat fingerprints 1 (roll_forward) and 2 (`ui_rules` body) absent | Past maintenance DML (undetectable from the catalogue); superuser actions |
| `run_all.psql` | | Order and abort-on-first-FAIL | |
| `90_native_two_session_observer.sql` | LK-NAT-01..06 | Observer for scenarios S1-S6; NOT in `run_all.psql` | Only meaningful with two live sessions |

Label count: 52 distinct label IDs in the six single-session files and 6 in the observer (58 static IDs,
plus `LK-GATE`, which every file calls first). Labels marked `[signature]` or `[role]` expand per
inventoried writer (19) or per role at run time, so a full run emits well over 100 PASS lines. INFO lines
are evidence and never a pass criterion.

## Handling of `scripts/daily-feedback-compat.sql`

The script redefines `beta.roll_forward()` without `pg_advisory_xact_lock(18890421)` and replaces
`beta.ui_rules`. Every test file begins with `pg_temp.lk_gate(...)`, which reads `pg_get_functiondef` of
each own-lock writer from the installed catalogue and raises `FAIL LK-GATE ... NOT an authoritative target`.
`LK-PRE-30/31` and `LK-ADM-05a/05b` name the compat fingerprints explicitly. These FAIL, never skip. A
database on which `tests/daily_feedback_delta.sh` reached its `compatibility_rollback` stage (line ~499)
must be treated as non-authoritative until `roll_forward` is reinstalled from the migrations and the
precondition passes. The script itself is unmodified.

Finding to carry back to the audit: part 2 says the compat script "requires `beta.lunar_schedule`, which is
not in the final schema". That is not supported by the source: `0015_lunar_members.sql:279,297`,
`0012_generic_lunar.sql` and `0033_one_off_confirmation_reminders.sql` still reference it and no migration
drops it. So the script's own gate (database name, table present, runtime roles stopped, no 943821/2 lock)
can admit a final-schema `dincharya_personal_candidate`. `LK-ADM-06` reports whether the gate would
currently admit the database. The installed-definition check is therefore the only discriminator.

## Two-session scenarios (NOT EXECUTED)

Conventions. H = holder, W = waiter, M = maintenance session, O = observer (superuser, runs
`90_native_two_session_observer.sql`). Disposable database with the authority enabled and fixtures loaded
only. `SELECT beta.acquire();` must return true in W before the writer call (session ownership keys
943821,1 / 943821,2 are separate from the writer key). W must run nothing that writes before the writer
call, otherwise LK-NAT-04 is meaningless. After H releases, `roll_forward` in W projects and WRITES to the
disposable database.

Exact lock-wait queries (also in the observer file). Key 18890421 is a single bigint, so `pg_locks` shows
`classid=0, objid=18890421, objsubid=1, mode=ExclusiveLock`:

```sql
-- queued waiter, wait event and blocker
SELECT a.pid, a.usename, a.state, a.wait_event_type, a.wait_event,
       l.locktype, l.classid, l.objid, l.objsubid, l.mode, l.granted,
       pg_blocking_pids(a.pid) AS blocked_by, left(a.query, 70) AS query
FROM pg_stat_activity a JOIN pg_locks l ON l.pid = a.pid
WHERE a.datname = current_database() AND l.locktype = 'advisory'
ORDER BY l.granted DESC, a.pid;
-- expected for the waiter: granted=f, wait_event_type=Lock, wait_event=advisory, state=active
-- queued waiter holds no row-level lock (deadlock-avoidance observable)
SELECT l.locktype, l.mode, l.relation::regclass, l.granted FROM pg_locks l
WHERE l.pid = :waiter_pid AND l.granted AND (l.locktype IN ('transactionid','tuple')
 OR (l.locktype = 'relation' AND l.mode <> 'AccessShareLock'
     AND l.relation IN (SELECT oid FROM pg_class WHERE relnamespace = 'beta'::regnamespace)));
-- expected: zero rows
```

| ID | Sessions and steps | Expected observable (PASS criterion) |
|---|---|---|
| S1 worker behind advisory holder | H: `BEGIN; SELECT pg_advisory_xact_lock(18890421); SELECT pg_backend_pid();` W (personal_worker): `SELECT beta.acquire(); SELECT pg_backend_pid(); SELECT beta.roll_forward();` O: run file. H: `COMMIT;` O: second pass with `-v after_release=1 -v deadlocks_before=N` | LK-NAT-01..04 PASS while queued; W completes after COMMIT; LK-NAT-05/06 PASS |
| S2 gateway behind advisory holder | As S1 with W = personal_gateway: `SELECT beta.acquire(); SELECT * FROM beta.journal_decide(gen_random_uuid(),1,1,gen_random_uuid(),1,true);` (queues at the lock before argument validation; after release it errors on the missing intent and writes nothing). Repeat for `beta.journal_replay_decision(1,1,gen_random_uuid(),1,true)` | Same as S1 |
| S3 cross-role contention | H as personal_gateway: `BEGIN; SELECT pg_advisory_xact_lock(18890421);` W as personal_worker runs `roll_forward` | `blocked_by` of W contains H's pid; no deadlock |
| S4 real gateway/worker concurrency | G (personal_gateway): `BEGIN;` then `journal_decide` with a valid intent fixture (not designed here), leave open. W: `roll_forward`. O: queries. G: `COMMIT;` | W queued on the key with `blocked_by` = G; G's nested chain (`journal_decide` -> `ui_decide_v2` -> `ui_decide` -> `apply_change`) does not self-block; W then proceeds |
| S5 session-level hold (checkpoint_pg style) | H: `SELECT pg_advisory_lock(18890421);` (autocommit, stays held), W: `roll_forward` with `SHOW lock_timeout` = 0. H later `SELECT pg_advisory_unlock(18890421);` | W waits indefinitely (state `active`, `Lock/advisory`), H shows `idle`; demonstrates a worker stall with no timeout |
| S6a unguarded maintenance path | H holds the key as in S1. M (superuser, `SET ROLE personal_executor`): `BEGIN; UPDATE beta.occurrence SET enabled = enabled WHERE id = (SELECT min(id) FROM beta.occurrence);` | M returns immediately and shows no advisory request: documents that owner DML is not guarded by the lock. A characterisation, not a PASS target |
| S6b negative control for the forbidden order | Two superuser sessions, `SET deadlock_timeout='30s'` in each. M1: `BEGIN; UPDATE beta.occurrence SET enabled=enabled WHERE id=X;`. M2: `BEGIN; SELECT pg_advisory_xact_lock(18890421); UPDATE beta.occurrence SET enabled=enabled WHERE id=X;` (M2 waits on the row). M1: `SELECT pg_advisory_xact_lock(18890421);` | Cycle: M2 holds the key and waits `Lock/transactionid`, M1 holds the row and waits `Lock/advisory`; PostgreSQL aborts one with 40P01 after the timeout. Proves the order rule matters and that the observer queries tell the two waits apart. Not a test of the installed writers |
| S7 live isolation per runtime role | For each of personal_gateway, personal_worker, personal_operator, personal_journal_attestor, open the connection exactly as the application does: `SHOW default_transaction_isolation; BEGIN; SHOW transaction_isolation; COMMIT; SELECT current_setting('lock_timeout'), current_setting('statement_timeout');` | `read committed` for all; records timeouts actually in force |
| S8 compat negative control | Throwaway database only, never an authoritative one: build final schema, apply `scripts/daily-feedback-compat.sql`, run `00_precondition_installed_definitions.sql`, then S1 | LK-PRE-10..15 PASS; LK-PRE-30 and LK-PRE-31 FAIL; in S1, W is not queued on the key (roll_forward does not wait) |
| S9 worker uniqueness | Two sessions as personal_worker: both `SELECT beta.acquire();` then `roll_forward` | Second `acquire()` returns false and `roll_forward` raises `worker fenced`; it does not queue on 18890421 |

## Self-review: what these checks still cannot prove (open items)

- O1 OPEN. The SQL has never been parsed or run. Expect small errors on first execution. The regex
  detector was validated only with Python `re`, not PostgreSQL's engine (`\m`, `\M`, `regexp_instr` flags).
- O2 OPEN. Deadlock freedom is NOT claimed. Static text order inside each writer is checked; interaction with
  callers is not. Callers that already hold row locks in an outer transaction (`daily-restore.sh` and
  `personal-archive.sh` run `BEGIN; ...; fence_restore(); COMMIT`; the psycopg transaction in
  `journal_operations.py`) are unchecked. Only S1-S6 can observe it, and absence of a deadlock in a
  finite run is not proof.
- O3 OPEN. `LK-ORD-91` lists functions with DML or row locks on proposal/authority/occurrence/slot that take no
  advisory lock and are outside the inventory. They can hold a proposal row while `roll_forward` (advisory held)
  waits for it. The earlier audits covered occurrence writers only. Each listed function needs a human
  classification.
- O4 OPEN. Lock-free inventory members (`decide`, `project*`, `materialize_candidate`) are safe only if no
  non-owner role can call them (LK-PRIV-11) and no unlisted function calls them (LK-ORD-03). Owner and
  superuser can still call them with no lock.
- O5 OPEN. Direct maintenance DML by superuser or owner bypasses the lock by design. State-based detection
  only (LK-ADM-01/04). Past events are undetectable; tuple counters (LK-ADM-07) cannot be attributed.
- O6 OPEN. Isolation is catalogue-derived. Client options and driver defaults are invisible (S7). The
  serialization-failure (40001) behaviour under REPEATABLE READ or SERIALIZABLE is untested.
- O7 OPEN. `pg_advisory_xact_lock` is PUBLIC-executable; any connected role can stall all writers
  (LK-PRIV-91 INFO). Other software using the same key in the database would also interfere; unverifiable.
- O8 OPEN. EXECUTE expectations in `lk_writer.expect_exec` come from source grants; roles or grants created
  outside the migrations will appear as FAIL and need a human decision, not an edit-to-pass.
- O9 OPEN. Text analysis ignores string-literal contents, `EXECUTE` dynamic SQL (LK-ORD-04b lists suspects),
  `CASE`/`EXIT`/early-`RETURN` control flow, and exception blocks around the lock call.
- O10 OPEN. `database/personal_beta` and `dincharya_beta_rehearsal` (`beta_dispatch.py:45` calls `beta.decide` without
  the lock) are not covered at all.
- O11 OPEN. The checks assume the final 0033 schema. Intermediate schema states are not authoritative.
- O12 OPEN. Repository HEAD in this worktree was 8882059 when these files were written, not the 2a64ab1 named
  in the assignment; the inventory is from the 0001..0033 sources present and was not re-diffed against 2a64ab1.

## Changes needed in files I do not own

None required for these files to exist. Recommended, for the owner of those files: (1) correct part 2 of the
audit on `beta.lunar_schedule` (above); (2) make `tests/daily_feedback_delta.sh` (or its caller) record that its
database is non-authoritative after the `compatibility_rollback` stage, so the experimental harness can refuse
it by name as well as by installed definition.
