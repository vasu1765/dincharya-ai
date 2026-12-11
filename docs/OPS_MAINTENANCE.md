# OPS-MAINTENANCE-01: automatic daily maintenance and persistent runtime

Status: engineering complete offline (review cycle 1 remediation applied), NOT registered, NOT natively exercised. Tests: `python3 -B -m unittest tests.test_ops_maintenance` (use `TMPDIR=/dev/shm` if the default temporary directory is unusable). Nothing here changes approval, authority,
journal semantics or the database schema, and no adopted runtime file was edited.

## Design

One host configuration file (`ops/maintenance/maintenance.conf.example`, KEY=VALUE, absolute paths, digests only, no secrets)
drives everything. Logic lives in `dincharya/ops_maintenance.py`; entry points are thin:

| Entry point | Purpose |
| --- | --- |
| `scripts/daily-maintenance.sh --config F [--dry-run] [--force] [--clear-failure] [--acknowledge-interrupted]` | one maintenance run |
| `scripts/daily-supervisor.sh --config F [--clear-latch]` | persistent runtime supervisor around `scripts/daily-host.sh` |
| `scripts/daily-checkpoint.py` | OPS-03/04: `checkpoint_pg.daily` via `ParkedPostgres` and `PgDump17`; release code only (no tooling imports) |
| `scripts/daily-scrub-age.py` | read-only authenticated scrub time from the journal manifest (release code) |
| `scripts/report-power-settings.ps1` | read-only `powercfg /q` report |

The tooling may run from a different checkout than the release. `CHECKOUT` is the reviewed release checkout that
`daily-host.sh` and `daily-backup.sh` require (clean, HEAD equal to `REVISION`). `scrub`, `checkpoint` and `scrub-age` run with
`cwd` and `PYTHONPATH` set to that checkout, and the checkpoint and scrub-age scripts import only `dincharya.*` from it.

### STOP and the maintenance pause

STOP is an owner-only latch: automation creates it only to fail closed (window end, restart limit, stuck worker, or maintenance
with no supervisor) and **never removes it**. The adopted runtime reads only `STOP`, and no adopted file was edited, so maintenance
parks a supervised runtime with its own pause file `STATE_DIR/MAINTENANCE` (exclusive create, random nonce, inode and nonce checked).
The supervisor does not launch while it exists and, if a worker is running, stops it (`docker stop` of the operator container,
then the launcher, then verification that no operator container remains). Only the run that created the pause clears it, as its
last action after the result is durably recorded. If no supervisor is alive (attended `activate.sh` use), maintenance creates STOP
if absent, leaves it in place, and the owner restarts as today.

### Maintenance sequence (each step fails closed)

0. Eligibility (hourly trigger, see below), then a bounded wait for the pinned Docker daemon. If Docker is not ready the run is
   deferred (exit 4) without latching a failure; it alerts only if the latest start has already passed.
1. `precheck`: release checkout at `REVISION`, clean, `docs/daily-release.sha256` verified, Docker daemon id and database container id pinned, operator root private.
2. `park`: pause (supervised) or STOP (unsupervised), as above.
3. `wait_exit`: bounded wait for `worker.lock` and for no `operator` container (project and service labels) on the pinned daemon.
4. `scrub`: full parked journal scrub **first**, so a stale journal is recovered before anything binds it. The reported `scrubbed_ns`
   must be an exact integer, no earlier than this invocation's start, and newer than the last accepted receipt.
5. `checkpoint`: `daily-checkpoint.py` (idempotent per IST day, 03:30 IST gate). `sealed` is recorded as completed; `deferred`
   (before the gate) is recorded distinctly, sets no completion date and makes the next due run perform it; `skipped` is by configuration.
6. `backup`: `daily-backup.sh --spool` in its own process group. On timeout the group gets SIGTERM then SIGKILL and any new
   `/dev/shm/dincharya-daily.*` staging directory is removed (same guard as `rehearse-release-migration.backup`).
7. `health`: `daily-health.sh` through `docker exec -i <db> bash -s`; requires `enabled`, `poller` and `worker` exactly false (parked), no uncertain slot, no unsettled UI call.
8. `record`: `status.json` and `scrub-log.txt` with scrub time, expiry (+24 h) and next latest start (+22 h, IST shown).
   **A pass means** a fresh scrub from this run, an encrypted backup that exited 0, and a clean parked health result. The checkpoint
   field separately says sealed, deferred or skipped.
9. `restart`: supervised only: clear the pause this run created, last, after all fallible work. The supervisor then revalidates
   everything before relaunching. STOP, if present, is untouched.

Failure and interruption: the status is `running` during a run and `failed` after a failure. Both are durable launch fences for the
supervisor and make the next unattended run refuse (exit 3) until the owner investigates and acknowledges with `--clear-failure` or
`--acknowledge-interrupted`, which also clears the pause (never STOP). Failure notices state whether STOP and the pause are present.
Overlapping runs exit 75. `--dry-run` reads only the configuration file and prints the plan; it runs no command and touches no state, lock, pause or STOP.

Time limits: step timeouts are in `STEP_TIMEOUTS`; the config loader refuses waits whose worst case (steps, bounded waits and
termination grace) reaches the 3 hour scheduler limit (`PT3H` in the Windows XML, `TimeoutStartSec=3h`).

Secrets: argv carries only paths and digests. The subprocess environment is a fixed whitelist (no PG*, no tokens). The journal key,
DB passfile and bot token are read only by the reviewed code that already reads them, from existing custody paths.

### Eligibility and schedule

The trigger is hourly (`OnCalendar=hourly`, Windows repetition `PT1H`, both with catch-up). The script decides, using the
authenticated scrub time (`daily-scrub-age.py`; the recorded status is only a fallback):
a run is **always** eligible once within `LEAD_HOURS` (4) of the latest start (scrub + 22 h) or past it; no interval rule can suppress it.
Otherwise it runs inside the IST daytime window (`DAY_START_IST`..`DAY_END_IST`, 10:00 to 18:00) once `MIN_INTERVAL_HOURS` (12) have
passed, or when a required checkpoint for today is outstanding. A typical day therefore scrubs once in the daytime and never
drifts into the night unless the deadline requires it.

### Supervisor (persistent runtime)

Before every launch, under the worker lock, it revalidates: the exact `approval.json` bytes against `APPROVAL_SHA256`, the time inside
the window, STOP, the pause, the maintenance status fence, and that no operator container exists on the pinned daemon (it never
touches a container it did not start). While the worker runs it re-checks the window every poll: at expiry, on a pause, or on
an approval mismatch it parks the worker and verifies exit; on STOP it waits `STOP_GRACE_SECONDS` for the operator to exit by itself.
At window end it installs STOP and exits 0. An unexpected exit is restarted with backoff against a **persisted per-approval budget**
(`restart-budget.json`); a worker that ran at least `HEALTHY_SECONDS` resets it. Over `MAX_RESTARTS` the latch is set, STOP installed,
an alert sent and the supervisor exits 78 (excluded from scheduler restarts); the owner clears it with `daily-supervisor.sh --config F --clear-latch`
after removing the cause and STOP. An unconfirmable worker exits 79 with STOP. The launcher model mode is pinned to `mock` in code and
is not configurable. Single active worker: `supervisor.lock`, per-run `worker.lock`, the container check, and the launcher's database locks.

### Missed-reminder policy (existing behaviour; no code added)

Verified in `database/personal/0001_civil.sql` (`beta.claim`), `0017` and the cutover gate in `0031`:

- A pending slot whose `due` is older than the authority `lookback` is set to `cancelled` at the next claim. The cutover gate pins
  the lookback to **5 minutes**. So a reminder missed by more than 5 minutes (downtime, sleep, maintenance) is **skipped**, not sent late.
- A reminder within the 5 minute window after the runtime returns is sent normally.
- A slot in `sending` whose lease expires becomes `uncertain`; it is never resent automatically (`reminders.process_batch` also
  blocks resend after an uncertain transport result). Delivered slots are not selected again.

Consequence for maintenance: downtime longer than 5 minutes silently skips reminders that fall inside it. The `health` step records the
count of reminders due at the end of the window and logs a note when any are overdue; pick a slot with no reminders. Adding a longer
late-send window would change `beta.authority.lookback` (approval/schema semantics) and is out of scope: open question 3.

### Failure notification

Always: a line in `STATE_DIR/maintenance.log` and an `ALERT` file. Optionally an owner Telegram notice: the Bot API `sendMessage` to the
owner chat of the approval whose exact bytes match `APPROVAL_SHA256`, using the existing bot token file named by `TELEGRAM_TOKEN_FILE` (0600; the
token's bot id must match that approval; one request, no retry, fixed templates with the step name and STOP/pause state only). No new credential is created. If unset, notification is local only. A notice
failure is logged and never masks the maintenance failure. The same channel reports supervisor window end and restart-limit stops.

### Scheduling and persistence

`ops/maintenance/windows/*.task.xml` (Task Scheduler) and `ops/maintenance/systemd/*` (user units and timer) are templates only.
Hourly eligibility trigger (see above) with `StartWhenAvailable` / `Persistent=true` catch-up after sleep or downtime. The next latest
start is 22 h after the scrub, the 2 h margin before the 24 h limit. Both Windows tasks run `wsl.exe -d <distro> -u <user>` so the
intended Linux user is explicit. On Linux a user manager cannot be ordered after the system `docker.service`, so no `After=` is claimed;
both jobs wait, bounded, for the pinned daemon by identity instead. The supervisor starts at logon (Windows, with Docker Desktop) or via a lingering
user service (Linux).

### Laptop lid-closed operation (Windows)

Run `powershell -File scripts\report-power-settings.ps1` (reports only; it never calls `/change`, `/setactive` or similar).
Owner-applied settings, outside this repository, so that the host runs with the lid closed:
Control Panel > Power Options > "Choose what closing the lid does" > Do nothing (on battery and plugged in); never sleep or hibernate
while plugged in; disable Docker Desktop and WSL idle shutdown for the session. If the laptop sleeps, the supervisor and the
maintenance slot catch up on wake, and reminders missed while asleep follow the skip policy above. Windows must stay logged in for
WSL and Docker Desktop; a reboot needs a logon (autologon is an owner security decision).

### VPS mapping

| Windows laptop | VPS (Linux) |
| --- | --- |
| Task `Dincharya\Supervisor` (logon trigger, wsl.exe) | `dincharya-supervisor.service` (user unit, `loginctl enable-linger`) |
| Task `Dincharya\Maintenance` (daily, StartWhenAvailable) | `dincharya-maintenance.timer` + `.service` (`Persistent=true`) |
| `report-power-settings.ps1` | not needed (no lid) |
| `maintenance.conf` paths under `/home/...` | change paths and pins in the same file only |

## Owner enable and disable (each REQUIRES explicit owner authorization; the operator and engineers must not run them)

```
# Prepare config (private, 0600) from ops/maintenance/maintenance.conf.example, then rehearse without side effects:
bash scripts/daily-maintenance.sh --config ~/.config/dincharya/maintenance.conf --dry-run

# Windows (owner terminal; fill @DISTRO@ @WSL_USER@ @WINDOWS_USER@ @TOOLS@ @CONFIG@ first)
schtasks /Create /TN "Dincharya\Supervisor"  /XML ops\maintenance\windows\dincharya-supervisor.task.xml
schtasks /Create /TN "Dincharya\Maintenance" /XML ops\maintenance\windows\dincharya-maintenance.task.xml
# Disable / roll back
schtasks /Change /TN "Dincharya\Maintenance" /DISABLE
schtasks /Delete /TN "Dincharya\Maintenance" /F
schtasks /Delete /TN "Dincharya\Supervisor" /F

# VPS or WSL with systemd
install -m 644 ops/maintenance/systemd/dincharya-* ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user enable --now dincharya-supervisor.service dincharya-maintenance.timer
# Disable / roll back
systemctl --user disable --now dincharya-maintenance.timer dincharya-supervisor.service
```

Rollback is complete after disabling: `STOP` stays in place, the attended `activate.sh` and `maint.sh` flow still works unchanged,
and nothing was installed into the release tree. Stop the supervisor before an attended `activate.sh` session (one worker only;
the launcher's database locks refuse a second one regardless). Also owner-gated: setting `APPROVAL_SHA256`, setting
`TELEGRAM_TOKEN_FILE`, `CHECKPOINT=required` (first native run of `daily-checkpoint.py`), and clearing failure, interruption or latch states.

## Open questions

1. Checkpoint runtime and endpoint binding (finding 11, not resolvable offline): `daily-checkpoint.py` runs host-side with a libpq passfile and a socket or `db` host that `PgDump17` accepts. The
   runbook says the reviewed adapter should run in the app image. A compose service for that (new `ops/` file) and the first native run
   need owner authorization. The adapter now runs from the verified release checkout, but its libpq connection and `pg_dump` host are not cryptographically bound to `DB_CONTAINER` (the precheck pins the container id only); the only safe option is a reviewed compose service in the app image. Until then `CHECKPOINT=skip` (the default) keeps scrub, backup and health working and is reported as skipped. OPS-03/04 are
   closed only after a native run.
2. Telegram from the host adds outbound HTTPS outside the operator container's network policy. Enable, or keep local log plus ALERT only?
3. Reminders missed for more than 5 minutes are skipped (documented, tested). Does the owner want a longer late-send window? That needs a
   reviewed change to `beta.authority.lookback` and the cutover gate, so it is not done here.
4. Deployment of this tooling: it is not in the adopted `b7bc839` tree. Run it from a separate checkout, or adopt it into the next
   reviewed revision (new byte pins and release manifest). `daily-host.sh` also needs a clean tree equal to `REVISION`.
5. Daytime window (10:00 to 18:00 IST here) and whether `WakeToRun` should wake the laptop (default off).
6. Retention (`daily-retention.py`) only lists surplus ciphertext for owner review; deletion stays manual.
7. Approval window renewal still requires owner action; at window end the supervisor installs `STOP` and stops.
