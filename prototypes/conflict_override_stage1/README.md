# Conflict override Stage 1 prototype

**Status: PROTOTYPE, UNEXECUTED.** No file here has been run. No SQL in this directory is claimed to be correct; syntax errors, wrong
assumptions and failing tests are all possible until the run authorized in `docs/M2_CONFLICT_STAGE1_PACKET.md` section D happens.
Synthetic data only. Schema `cd_proto` in a throwaway PostgreSQL 17 container. Not a migration. Touches no repository database, role or service.

## Files

- `schema.sql`: schema, narrowed unique/exclusion constraints, one combined BEFORE trigger (snapshot, then guard), offer/pair/marker tables,
  planner `plan`, `make_offer`, `details`, `consume`, `violations`, `fence_restore`, `activate`.
- `tests/00_helpers.sql`: assert/expect helpers (each prints `PASS <label>` or `FAIL <label>` as a NOTICE).
- `tests/01..10`: the ten scenarios (92 unique labels; T04 is three files: `04_isolation_refused`, `04_concurrent_a`, `04_concurrent_b`).
- `run_prototype.sh`: disposable runner. Refuses unless `ALLOW_EXECUTE=1`.

## Exact commands (only after written authorization)

```
cd prototypes/conflict_override_stage1
bash -n run_prototype.sh                                  # syntax only, safe
ALLOW_EXECUTE=1 timeout 600 ./run_prototype.sh            # starts one networkless container, runs all tests, removes it
```

Without `ALLOW_EXECUTE=1` the script exits 64 before touching Docker. The runner prints every PASS/FAIL line, fails if any label is missing or
FAIL, and fails if the container/volume/network inventory differs before and after.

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
