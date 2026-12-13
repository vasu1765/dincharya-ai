# FS-20 Runtime startup, supervision and shutdown

Purpose: specify how the daily runtime is started, what it does each cycle, how polling continuity is kept, and how it stops, with an exact statement of what is manual and what is not automated.

Sources: `docs/M2_ATTENDED_RELEASE.md`, `docs/M2_OPERATIONAL_RELEASE.md`, `docs/DAILY_RELEASE.md`, `docs/SUPERVISED_DAILY.md`, `docs/M2_PLANNED_CUTOVER.md`, `docs/OPS003_LOCAL_CHECKPOINTS.md`, `docs/M2_COMPLETION_READINESS.md`, `docs/M2_REMAINING_GATES.md`; code `dincharya/daily_live.py` (`run`, `dispatch`, `main`), `dincharya/daily_launcher.py`, `dincharya/attended_operator.py`, `dincharya/beta_observer.py`; scripts `scripts/daily-host.sh`, `scripts/daily-login.ps1`, `scripts/daily-health.sh`, `scripts/operations/start.sh`, `scripts/operations/stop.sh`; `ops/daily-compose.yaml`, `ops/daily-custody.yaml`, `ops/daily-bounded.yaml`, `compose.yaml`.

Highest evidence level: **E3 Synthetic native** with recorded or mocked Telegram transport (supervised daily accepted at `624327f684e41dbd52da5c48076ca88c58474821`: restart recovery, paired receipt, six-attempt exhaustion, STOP, quarantine; `docs/DAILY_RELEASE.md`). **Unattended operation, automatic daily maintenance, reboot recovery and seven-day observed operation (OPS-03 to OPS-07) are not accepted**; the personal host is under STOP at the base commit and the earlier live activation expired on 11 December 2026 at 00:35 IST and is not extended.

Related: [FS-13](FS-13-reminders.md), [FS-17](FS-17-authority-lifecycle.md), [FS-18](FS-18-journal-integrity.md), [FS-19](FS-19-backup-recovery.md), [FS-01](FS-01-telegram-interface.md).

Register mapping: OPS-03 (attended 03:30 maintenance, M), OPS-04 (backup continuity, M), OPS-05 (availability and recovery, M), OPS-06 (expiry, M), OPS-07 (seven-day observation, M), REM-08 and OPS-01 (delivery, M).

## What is automatic and what is not

| Behaviour | Actual state at the base commit |
| --- | --- |
| Start | **Manual and attended**: `bash scripts/daily-host.sh <revision> <env file> daily <custody sha256>` run by a non-root owner after the owner removes STOP. The `.ps1` launcher (`scripts/daily-login.ps1`) waits up to 60 seconds for Docker and then calls the same script, but registration as a login task is explicitly "separate" and is not performed by the repository. |
| Service restart | All compose services use `restart: "no"` in the daily overlay. The root `compose.yaml` (`postgres`, `n8n`) uses `restart: unless-stopped` and belongs to the early development stack, not the daily release. `daily-host.sh` only starts previously provisioned `db` and `relay` containers. |
| Reboot recovery | Not automatic. After a host reboot nothing starts the runtime; it needs a fresh attended start inside an approved window and a still-valid approval. Not accepted (OPS-05). |
| Daily maintenance (03:30) | Not scheduled by any file in the repository. `daily_checkpoint.capture` takes a configured IST time argument; it is not invoked by the runtime. OPS-03 (the actual attended 03:30 run) is M. |
| Backups, checkpoints, scrub | Manual (see [FS-19](FS-19-backup-recovery.md), [FS-18](FS-18-journal-integrity.md)). Writes fence when the last full journal scrub is older than 24 hours, so unattended running cannot last beyond that without an attended scrub. |
| Expiry | Automatic and fail-closed: the loop stops at the end of the approval window (`stopped()`), the database gate refuses after `closes`, launch custody expires with the approval. |
| Health and outage monitoring | Read-only: `scripts/daily-health.sh` (`beta.health()` as `personal_observer`) and `dincharya/beta_observer.py` (bounded SSH-alias observation). Nothing pages the owner automatically. |

## FS-20.1 Startup and supervision

| Field | Content |
| --- | --- |
| Requirement identifier | FS-20.1 |
| Purpose | Start the daily runtime only under an exact, finite, owner-approved release with verified source, host, services and custody. |
| Supported commands and natural-language inputs | `scripts/daily-host.sh`; mode `daily` (finite window, no command list) or `bounded` (three-command allowlist, at most one hour, tmpfs database); `scripts/operations/start.sh` and `stop.sh` for the attended session helper; `python3 -m dincharya.daily_live --authorized-root ... --revision ... --host ... [--custody-root ... --custody-sha256 ...]`. |
| Preconditions | Non-root user; clean checkout whose `HEAD` equals the 40-hex revision; `docs/daily-release.sha256` verified; env file absolute, owner-only mode 600 and not a symlink; exported tree identical to `git archive` of the revision; Docker host ID equals `approval.json` host; `STOP` absent; operator directory owner-only 0700; provisioned `db` and `relay` containers match pinned image digests, have no published ports and use the expected volume. With custody: five mounts (`/run/daily`, `-custody`, `-journal`, `-tip`, `-receipts`) bind-mounted, separate, correct modes, and `launch.json` matches the digest. |
| Business rules | Only previously provisioned containers are started (`compose start db relay`); no volume creation, registration or restart loop. Readiness: db healthy and relay `/healthz/readiness` OK within 60 seconds. Dependencies pinned (`httpx 0.28.1`, `httpcore 1.0.9`, `psycopg 3.2.13`). Roles log in as `personal_gateway` and `personal_worker`, each calling `beta.acquire()` for exclusive ownership; Telegram identity verified by `getMe` against the approved bot username; ephemeris kernel hash verified. Optional model provider only in the daily profile and budgeted. |
| Step-by-step process flow | host script checks, `compose run --rm operator`, `daily_launcher.provision` (custody and journal tip), `daily_live.run`: connect roles, `bind_runtime` (journal), `assert_daily_binding`, `recording_ready`, `gate("start")`, `getMe`, then the loop. |
| Relevant state transitions | See diagram. |
| Approval requirements | Owner-approved `approval.json` and `launch.json` digests and finite window; STOP removed by the owner ([FS-16.3](FS-16-owner-approval.md#fs-163-exact-authorization-gates-for-real-operations)). |
| Expected outcomes | One operator process holds ownership; Telegram polling and delivery run until stop. |
| Error handling | Any check failure exits non-zero before services get credentials, or raises `RuntimeError` such as "Release stopped", "Release ownership unavailable", "Release requires inspection"; `main` reduces errors to "Daily release stopped: <class>". |
| Edge cases | A second operator is refused by ownership locks; bounded sessions cannot be restarted once consumed. |
| Database impact | `beta.acquire`, `beta.recording_ready`, `beta.journal_live_gate` (0026, 0030), `cutover_progress`. |
| Implementation paths | as Sources. |
| Associated automated tests | `tests/test_daily_live_release.py` (14), `tests/test_attended_operator.py` (12), `tests/test_attended_connect.py`, `tests/test_attended_gateway.py`, `tests/test_attended_diagnostics.py`, `tests/test_supervised_bootstrap.py`, `tests/test_session_operations.py`, `tests/test_integration_config.py`; native `tests/run_supervised_daily.sh`, `tests/daily_gate_delta.sh`, `tests/attended_*`. |
| Manual acceptance examples | Attended, not yet done: with a deliberately wrong revision the script must refuse before starting anything; with a correct one and a one-hour window the runtime starts and `/status` answers. |
| Known limitations | No service supervisor, no automatic restart, no boot integration; one process; start is interactive. |
| Evidence level | E3 (supervised daily with recorded SDK, accepted `624327f`); E5 not reached. |

## FS-20.2 Polling loop and continuity

| Field | Content |
| --- | --- |
| Requirement identifier | FS-20.2 |
| Purpose | Process Telegram updates exactly once in order and keep delivering reminders and projecting rules while the window is open. |
| Supported commands and natural-language inputs | Every command and text in [FS-01](FS-01-telegram-interface.md); long polling with `getUpdates`, limit 1, timeout 1 second, only `message` and `callback_query`. |
| Preconditions | Running runtime. |
| Business rules | Each iteration: `gate("check")` returns the persisted offset (negative means stop), `beta.recording_ready()`, `beta.roll_forward()` at most once per hour, one reminder delivery, one review notice, gate again, then poll. Only one update per batch (more is an error). Update ids must be positive and not below the offset. An update is acknowledged (`gate("ack", id+1)`) only after dispatch completes; the cursor is stored in `cutover_progress.cursor_id` (journaled runtime) and cannot move backward. Each cutover starts a separate cursor from the previous runtime cursor (0030). Updates from other users or chats, messages older than 60 seconds or before the approval start are dropped. A model-interpretation job pending is awaited up to 22 seconds before the update is acknowledged. A crash before acknowledgement redelivers the same update; decisions are idempotent (FS-14). |
| Step-by-step process flow | See `dincharya/daily_live.py: run` and `dispatch`. |
| Relevant state transitions | cursor n to n+1 only after processing. |
| Approval requirements | None per update beyond FS-16. |
| Expected outcomes | In-order processing with no skipped or duplicate effect. |
| Error handling | Invalid batch or sequence raises and stops; an uncertain reminder send raises and fences the worker; every outbound call re-checks STOP and the window. |
| Edge cases | A restart between preview and decision still resolves (durable receipts, FS-11). A missed polling period delivers backlog updates older than 60 seconds as ignored. Projection ticks hourly, not on every poll. |
| Database impact | `beta.journal_live_gate`, `cutover_progress`, `beta.roll_forward`, slot tables. |
| Implementation paths | `dincharya/daily_live.py`. |
| Associated automated tests | `tests/test_daily_live_release.py`, `tests/test_daily_feedback.py`, `tests/test_daily_review.py`; native `tests/supervised_daily_delta.py`, `tests/run_supervised_daily.sh`. |
| Manual acceptance examples | Send a command, stop the runtime mid-processing, restart under the same window: expect exactly one reply. |
| Known limitations | Polling stalls during a slow send (single-threaded loop). Downtime means missed reminders are cancelled after the 5-minute lookback and never sent late. |
| Evidence level | E3. |

## FS-20.3 Shutdown and emergency STOP

| Field | Content |
| --- | --- |
| Requirement identifier | FS-20.3 |
| Purpose | Stop cleanly and immediately on owner request or expiry. |
| Supported commands and natural-language inputs | Create `STOP`; SIGINT or SIGTERM; `scripts/operations/stop.sh`. Details in [FS-17.3](FS-17-authority-lifecycle.md#fs-173-emergency-stop-and-observer-only-monitoring). |
| Preconditions | None. |
| Business rules | The loop re-checks STOP and the window at every gate and before every outbound call; the container uses `--rm` and `restart: "no"`; databases and relay are not stopped by the runtime exit (stopping them is a separate operator action). After STOP, check the observer and both advisory locks, preserve ledgers, never replay an uncertain attempt. |
| Step-by-step process flow | STOP or expiry, loop returns, ExitStack closes connections and clients. |
| Relevant state transitions | running to stopped. |
| Approval requirements | None to stop. |
| Expected outcomes | No further outbound traffic. |
| Error handling | In-flight send ends as `uncertain`. |
| Edge cases | Expiry while a callback is pending denies it (`ExpiredCallback`). |
| Database impact | None on shutdown beyond lock release. |
| Implementation paths | `dincharya/daily_live.py`, `scripts/operations/session.py`. |
| Associated automated tests | `tests/test_daily_live_release.py`, `tests/test_session_operations.py`. |
| Manual acceptance examples | Create STOP; confirm exit within a polling cycle. |
| Known limitations | No orderly drain of an in-flight request. |
| Evidence level | E3. |

```mermaid
stateDiagram-v2
    [*] --> Parked: STOP present
    Parked --> Preflight: owner removes STOP, runs daily-host.sh
    Preflight --> Refused: any digest, mode, host or window mismatch
    Preflight --> Running: services started, ownership acquired, getMe verified
    Running --> Running: check, project hourly, deliver, notice, poll, ack
    Running --> Parked: STOP, SIGTERM, window expiry or gate refusal
    Refused --> Parked
    Parked --> [*]
```

## Verification classes

| Class | What exists |
| --- | --- |
| Mocked | Recorded SDK and HTTP mock transport in a networkless container. |
| Deterministic | Approval parsing, window and STOP logic. |
| Synthetic native | Supervised daily and release rehearsal (`rehearse` only against PostgreSQL, synthetic data). |
| Actual-data rehearsal | Not recorded. |
| Live acceptance | None. OPS-03 to OPS-07 (seven-day observation, defect-only fixes) are Phase C after attended activation. |

## Open inconsistencies

1. The coordinator notes `checkpoint_pg.daily` is called only from tests; `docs/OPS003_LOCAL_CHECKPOINTS.md` describes the checkpoint as "attended, local" but readiness lists "03:30 maintenance" as an acceptance item with no scheduler to run it.
2. `compose.yaml` (restart `unless-stopped`) conflicts with the "all services `restart: no`" statement unless limited to the daily overlay; the root file is a historical development stack and was not checked for current use.
3. Laptop-era docs (`docs/LAPTOP_*`, `scripts/laptop_beta.sh`) describe earlier staged runtimes; only the daily path above is treated as current.

## Later operational evidence (11 December)

Live activation and first attended maintenance/restart reported passed. Automatic maintenance and persistent runtime candidate PR #46 rejected and not deployed. Signed expiry 18 December 10:05 IST. Full observation and owner acceptance remain pending. See [operational evidence](../../governance/M2_OPERATIONAL_EVIDENCE.md).
