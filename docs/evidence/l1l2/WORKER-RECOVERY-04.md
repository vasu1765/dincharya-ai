# WORKER-RECOVERY-04

Scope: native restart wiring for W-04, the fifth-attempt `retry_after` model correction and the lunar asyncio teardown
investigation. Nothing was executed natively (no Docker, no PostgreSQL). OD-27 stays open; no grant was consumed and no
evidence was created.

## W-04 adapters and launcher wiring

New profile `civil-worker-restart` (`environment.WORKER_RESTART_MODE`, a member of `WORKER_MODES` and `NATIVE_MODES`), run
by the standard OD-09 launcher as `native-civil-worker-restart` with the same two-factor gate (`UAT_ISOLATED_ALLOW` and
`UAT_ISOLATED_PLAN_SHA256` equal to the approval digest), the same archive pins and the same container plan as the other
worker profiles. Cases: `WORKER-BIND`, `WORKER-MISSED`, `WORKER-UNKNOWN` (leaves a real uncertain slot), `WORKER-RESTART`.
Manifest: `tools/uat/isolated/civil-worker-restart-manifest.json`. Existing plan digests are unchanged.

- `tools/uat/isolated/restart_adapters.py` supplies the concrete collaborators for `WorkerRestartProbe`:
  `spawn_worker` starts a real child OS process (`python -B -m ... child`) that connects to the same cluster as
  `personal_worker`, calls `beta.acquire()` and prints `ready <backend pid>`; `ProcessWorker.kill()` is SIGKILL and `wait()`
  is bounded; `run_restart` closes the in-process worker session, waits for ownership release, then runs the probe (capture
  rows through SQL, kill, ownership-release proof, journal reopen at the independent tip, respawn, verify) and always kills
  stray children and closes the reopened journal.
- `CivilWorker.restart_custody` calls it; `validate_proof` pins its commitments (state uncertain, no transport call,
  worker killed, pid and backend replaced, journal head equals tip, receipt custody unchanged, no resend).
- The host launcher (`__main__.native_run`) consumes the approval digest for this mode only, O_EXCL in a private directory
  (`UAT_ISOLATED_CONSUMED_DIR`, default `~/.dincharya-uat-consumed`), after the gate and before any Docker or scratch step.
  A second run with the same digest is refused.
- Limit: the child holds the personal_worker database ownership; it does not run the product delivery loop. The proof is
  process kill, ownership release, journal reopen and quarantine/no-resend custody, not delivery. The vault is empty at that
  point (WORKER-UNKNOWN records no positive receipt), so the inventory check is "still empty and unchanged".
- `WorkerHarness.create_custody` now keeps `journal_path` and `journal_key` for the reopen.

Tests: `tests/test_uat_restart_adapters.py` (12): real processes for spawn/kill/wait/not-ready/bad-line, `child_main` with a
fake session, an end-to-end `run_restart` over a real journal, tip and vault with real child processes (SQL faked only),
plan/manifest/proof wiring, launcher refusal, single-use consumption, other modes unaffected.

## Fifth-attempt retry_after

SQL (`database/personal/0001_civil.sql:204-206`, never redefined later): `state` is `dead` when `attempts>=5`, but
`retry_after` is `CASE WHEN result='not_accepted' THEN now()+30*2^(attempts-1) s END` independent of that branch.
Before: the offline model set `retry_after=None` for a dead slot. After: a dead slot keeps `now + 480 s` (attempt 5).
Regression: `test_w03_rejected_outcome_returns_to_pending_with_backoff_then_dead_on_the_fifth_attempt` now asserts 480 s;
with the old model line restored it fails (verified), with the corrected model it passes.

## asyncio teardown hang (`tests/test_lunar_application.py`)
Not reproduced again. New runs on top of the 03 evidence: three further full-suite module shuffles (seeds 11, 12, 13; 1482
tests, lunar at position 280 in seed 11) under `-X dev`, `PYTHONFAULTHANDLER=1`, `timeout -s ABRT 240` and the new teardown
timeout: all exit 0, no stall. No task dump exists to cite, so the root cause is unidentified. The only product-side hazard
seen is unchanged from 03: the fixed `0.0.0.0:8080` bind in `dincharya/attended_operator.py:190` (not changed, report only).

Added, so a hang can never read as a pass:
- `tests/test_lunar_application.py`: a faulthandler watchdog (`DINCHARYA_LUNAR_WATCHDOG_S`, default 300 s, prints all thread
  stacks, never skips) and an opt-in `DINCHARYA_LUNAR_TEARDOWN_TIMEOUT_S=N`: `asyncTearDown` bounds `Application.shutdown`
  and on timeout FAILS with `asyncio.all_tasks()` (coroutine stacks, done, cancelled, cancelling) plus every thread stack.
  Demonstrated with a deliberately hung `shutdown` (fails after the bound with the dump).
- `tests/test_lunar_application_bounded.py`: runs the module in a bounded subprocess (180 s, own process group, teardown
  timeout 30 s); on timeout it sends SIGABRT (stacks), then SIGKILL, and FAILS printing the captured output. Limitation: a hang
  outside `asyncTearDown` (for example in the loop's own executor shutdown) is caught by the wrapper and the watchdog, not by
  the in-test timeout; the direct module still runs in plain discovery and can stall that process.
