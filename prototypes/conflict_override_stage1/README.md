# Conflict override Stage 1 prototype

**Status: PROTOTYPE, UNEXECUTED.** No file here has been run. No SQL in this directory is claimed to be correct; syntax errors, wrong
assumptions and failing tests are all possible until the run authorized in `docs/M2_CONFLICT_STAGE1_PACKET.md` section D happens.
Synthetic data only. Schema `cd_proto` in a throwaway PostgreSQL 17 container. Not a migration. Touches no repository database, role or service.

## Files

- `schema.sql`: schema, narrowed unique/exclusion constraints, one combined BEFORE trigger (snapshot, then guard), offer/pair/marker tables,
  planner `plan`, `make_offer`, `details`, `consume`, `violations`, `fence_restore`, `activate`.
- `tests/00_helpers.sql`: assert/expect helpers (each prints `PASS <label>` or `FAIL <label>` as a NOTICE).
- `tests/01..10`: the ten scenarios (93 unique labels, listed in `tests/EXPECTED_LABELS.txt`; T04 is three files: `04_isolation_refused`, `04_concurrent_a`, `04_concurrent_b`).
- `run_prototype.sh`: disposable runner. Refuses unless `ALLOW_EXECUTE=1`.

## Exact commands (only after written authorization)

```
cd prototypes/conflict_override_stage1
bash -n run_prototype.sh                                  # syntax only, safe
# Values are computed from the committed revision (see docs/M2_CONFLICT_STAGE1_EXECUTION_REQUEST.md for the exact commands):
ALLOW_EXECUTE=1 EVIDENCE_DIR=<absolute dir outside repo> EXPECT_REV=<HEAD> EXPECT_RUNNER_SHA=<sha256 run_prototype.sh> \
  EXPECT_TREE_SHA=<tree sha> ./run_prototype.sh           # the script re-executes itself under `timeout -k 30 600`
```

Without `ALLOW_EXECUTE=1` the script exits 64 before touching Docker or git. Hardening, all in `run_prototype.sh`:

1. Binding: prints git HEAD, sha256 of the runner, schema and every `tests/*.sql` plus `tests/EXPECTED_LABELS.txt`; refuses unless `EXPECT_REV`,
   `EXPECT_RUNNER_SHA` and `EXPECT_TREE_SHA` (sha256 of the sorted `sha256sum` listing of those files) match, and refuses on any dirty or untracked file in this directory.
2. Both background psql sessions are waited on; non-zero exit of either is an infrastructure FAIL.
3. Readiness: session A polls `pg_locks` joined to `pg_stat_activity` (wait_event_type `Lock`) for B queued on advisory lock 18890421 (60 s bound), records it in
   `t_barrier`, then commits; the runner requires the barrier row and label T04h, else FAIL.
4. Every expected rejection is asserted inside SQL by SQLSTATE and label (`t_expect`); the runner requires `got == want` for all 29 and a documented SQLSTATE. Any other
   psql error exits non-zero and is an infrastructure FAIL.
5. Sanitized evidence is written to `$EVIDENCE_DIR/cdproto-evidence-<nonce>.txt` (must be outside this directory, the repository and the run temp directory); raw logs stay in the temp directory, which is removed.
6. The set and count of PASS labels must equal `tests/EXPECTED_LABELS.txt` (93).
7. Protected containers `dincharya-personal-db-1`, `-personal-relay-1`, `dincharya-ai-postgres-1`, `-ai-n8n-1` are recorded read-only before and after (id, status, health, restarts, StartedAt, or `absent`); any difference is FAIL.
8. Trap on EXIT/INT/TERM removes only the container whose recorded id (cidfile) carries this run's nonce label, plus the temp directory. No name patterns, no prune. The run
   creates no volumes (tmpfs) and no networks (`--network none`), so it removes none.
9. The local image ID and `SELECT version()` (must be 17.x) are recorded in the evidence; no pull.

### SQLSTATE asserted per scenario

| Scenario | Labels: SQLSTATE |
|---|---|
| T01 | a, e: 23P01; b, c: 23505 |
| T02 | f: 23P01 |
| T03 | b, c, d: 23P01 |
| T04 | a, b, c: 25000 (isolation refused); e: 23P01 |
| T05 | b, c: 23P01 |
| T06 | d: P0001; i, o: 23P01 |
| T07 | b, c, e, f: 23P01 |
| T08 | e, f, o: 22023; g, k: 55000; m: 22003 |
| T09 | g, h: 42501 |

## Two-session concurrency test (T04)

Session A loads the fixture, calls `consume` inside an open transaction (it now holds advisory lock 18890421 and has inserted a stamped row
overlapping an unstamped one), sets readiness flag `pg_advisory_lock(777)`, then polls `pg_locks` until a waiter on 18890421 exists, then commits.
The runner starts session B only after the flag is visible. B inserts an ordinary row that overlaps ONLY A's new stamped row (outside both narrowed
native indexes). B's statement began before A's commit; after the lock wait its guard scan takes a fresh READ COMMITTED snapshot, sees A's row and
must raise 23P01 (T04e). T04a-c show that REPEATABLE READ and SERIALIZABLE writers and planners are refused outright.

## What the tests prove when they run and pass

Only that this model behaves as designed on one PostgreSQL 17 instance: ordinary overlaps are rejected; an exact consumed offer admits exactly its
disclosed pairs and binds real row ids and generations; a third overlap, a stamped-only overlap and a forged stamp are rejected; snapshot-before-guard
catches different-start durations and discards caller-supplied durations; disable/re-enable starts a new generation that no earlier grant matches;
recreated rules and re-occupied partner slots inherit nothing; stale and expired offers change nothing and burn only the offer's counter; exact replay
writes nothing and mismatched replay is refused; unserved disclosure pages block approval; the restore validator sees invalid future and elapsed pairs
before fencing, and fencing first can erase future evidence; approved overlaps survive allowed updates.

## What they cannot prove

- Behavior of the real schema (`beta.*`), real `pg_restore` section ordering, real `0020` fence, real journal chain, gateway reservation, Telegram
  rendering, role grants (the prototype runs as superuser, so "no role can mint a stamp" is untested), or the `scripts/daily-restore.sh` flow.
- Equivalence of the planner with the real `materialize_candidate`/`project_*` paths; lunar paths (Stage 2/3).
- Deadlock freedom with real maintenance writers; the database default isolation level of the personal cluster.
- That identity defaults are applied before BEFORE triggers on the real table (T02c is the check, on the prototype table only).
- Any property of historical rows, upgrade from a real archive, or failure injection (crash mid-consume).
