# PERSONAL-L2R-FINAL: independent-review defects, new journeys, bounded suite

Base `85ce9b6`, branch `development/m2-personal-l2r`, policy D26 (simplest working fixes, no new hardening). The
independent review accepted the architecture and found five blocking defects. L2-05 is documentation and was handled
separately (`docs/QUALIFICATION.md` is not touched here). Product code is unchanged.

## Findings (reproduced on 85ce9b6, fixed, regression-tested)

| Id | Reproduced failure on 85ce9b6 | Fix | Regression |
| --- | --- | --- | --- |
| L2-01 | Readiness ran `docker exec ... psql -U postgres -h 127.0.0.1`. The image's `pg_hba.conf` has `host all all 127.0.0.1/32 trust`: the probe returned `1` with a wrong password (`PGPASSWORD=WRONG-PASSWORD` rc 0), while a host connection with the same wrong password failed (`FATAL`). It never used the generated credential. | `Postgres.authenticated()`: the host connects over the mapped port with the generated administrator credential (scram-sha-256, final server only). Every other `psql` call stays on the container's Unix socket. | `PostgresReadinessAuthenticates` (Docker): right credential accepted, wrong one refused, no volume, container gone. Failed with `AttributeError: no attribute 'authenticated'`. |
| L2-02 | `LiveApi.last_poll = time.time()` at construction, and `Env.wait_ready` accepted `api.last_poll >= _t0`. With a `last_poll` of "now", `wait_ready` returned without any worker communication. | `wait_ready` asks `api.worker_ready(t0)`. Offline: the worker's own `getMe` and `getUpdates` must both reach the local API after the start. Live: a probe `/help` is sent (at most every 10 s) and ready means a bot message recorded after the start. | `ReadinessNeedsRealCommunication` (3 tests; uses a fake Telethon). `test_wait_ready_does_not_trust_a_timestamp` failed with `RuntimeError not raised`. |
| L2-03 | KILL-AFTER-SEND passed with slot `sending`, `restart_exit 1` and the log line `Daily release stopped: Exception`; any startup exception satisfied it. Same for UNKNOWN-OUTCOME. | The product hides the cause by design. The harness launcher calls the unchanged `daily_live.main` and prints the chained exception as `CAUSE`. No product change. The cases assert: the exact cause, the stop line, unchanged attempts, reservations, slots and journal rows (SQL read before and after), `beta.recording_ready()` false, and zero Bot API requests after the restart. | `RestartMustBeFencedForTheSpecificReason` (4 tests: wrong or generic causes, changed rows, any traffic are refused). Failed: no `restart_fenced`. |
| L2-04 | `remove()` ignored the `docker rm -f` return code and verified nothing. | `remove()` checks the return code, polls `docker ps -a` until the exact name is gone, checks the run's mounts had no volume, and raises `CleanupError` (container name, Docker error). `Env.close` records it; the runner prints `CLEANUP-FAILED` and exits 1. Only the run's own `dincharya-l2test-<hex>` name is ever passed to Docker. | `CleanupIsChecked` (5 tests). Failed: `no attribute 'CleanupError'` / `unexpected keyword 'run'`. |

Observed product behaviour now asserted:
- Kill after send: restart stops with `InvalidTransition: Unresolved journal operations require inspection` (raised by
  `journal.require_settled_operations()` in `assert_daily_binding`); slot `sending`.
- Unknown outcome: the worker stops itself with `InvalidTransition: Journaled delivery requires inspection`, slot
  `uncertain`; restart stops with `RuntimeError: Release requires inspection` (`recording_ready()` false).

## New journeys (in the 23-case harness)
- `L2-CONFLICT-OVERRIDE`: overlapping request discloses the conflict (approve, inspect, cancel controls and the partner);
  nothing is active before approval; approve overrides exactly once (one journal operation, offer `consumed`); a replay
  changes nothing; a second overlap is declined with cancel and stays inactive.
- `L2-SLOW-DUPLICATES`: `editMessageText` answered 2.5 s late with three confirm presses and a `/help` in flight: one
  active rule, one occurrence, one journal operation, one confirmation edit, no unsettled UI call. Same for a rule Cancel.
- `L2-DISCONNECT-RESTORE`: the Bot API listener and its connections are closed 12 s before the due minute. Product
  behaviour: no in-process retry or backoff; `httpx.ConnectError` stops the worker (`Daily release stopped:
  ConnectError`); slot `pending`, no reservation or attempt, nothing sent. After the endpoint returns, a restart
  delivers exactly once (late) and the slot is `sent`.
- `L2-LUNAR-SCHEDULE`: the reviewed `incident/purnimanta-11` profile (bytes and review pins verified by
  `lunar_fixture.load`) is granted and published into the disposable database through the journaled attestor, reviewer
  and publisher sessions, as the lunar-functional plan does, before the worker starts. Then the real worker handles
  schedule, automatic approval (occurrences equal the reviewed selected days still ahead, all 06:00 IST, one slot per
  occurrence), `/rules` inspection and cancellation. Fixture bytes and the approval digest are untouched.

Clock: the 2026-12-21..2027-01-03 window is the native harness's injected clock (`FIXTURE_CLOCK`, `allow_clock`). The
real worker uses real time, and the case derives its expectation from the reviewed forecast against the real clock, so
it runs today (19 Dec 2026, `20 Dec 2026 06:00 AM IST` first). The only bound is data: after 2027-02-17 06:00 IST fewer than
two selected days remain and the case reports `NOT-RUN` with the exact reason and exit code 3 (tested without Docker).

## Bounded suite
`scripts/run-tests.py` runs the ordinary discovery in one child, excluding `tests/test_lunar_application.py` (it runs
only through `tests/test_lunar_application_bounded.py`). The overall timeout sends SIGTERM to the process group (so a
Docker-backed test's harness removes its container), then SIGKILL, prints `FAIL: TIMEOUT ... while running module X` and
exits 2. Tested in `BoundedRunner` with a hanging module.

## Results
Complete harness, `PYTHONDONTWRITEBYTECODE=1 $HOME/venvs/m2-context-safe/bin/python -B scripts/l2test.py --keep-on-failure`:
23/23 passed, exit 0, no `dincharya-l2test-*` container left. Bounded suite: 2375 tests, OK (skipped 10), 154 s. The
focused patterns (`test_uat_native_worker.py` 49, `test_uat_worker_restart.py` 11, `test_uat_restart_adapters.py` 12,
`test_uat_lunar_functional.py` 27, `test_l2*.py` 30) pass. Per-case timings are in the task report.
