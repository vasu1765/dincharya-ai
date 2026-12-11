# OPS-MAINTENANCE-01: automatic daily maintenance and persistent runtime

Status: engineering complete offline, NOT registered, NOT natively exercised. Nothing here changes approval, authority,
journal semantics or the database schema, and no adopted runtime file was edited.

## Design

One host configuration file (`ops/maintenance/maintenance.conf.example`, KEY=VALUE, absolute paths, digests only, no secrets)
drives everything. Logic lives in `dincharya/ops_maintenance.py`; entry points are thin:

| Entry point | Purpose |
| --- | --- |
| `scripts/daily-maintenance.sh --config F [--dry-run] [--force] [--clear-failure]` | one maintenance run |
| `scripts/daily-supervisor.sh --config F` | persistent runtime supervisor around `scripts/daily-host.sh` |
| `scripts/daily-checkpoint.py --config F` | OPS-03/OPS-04: `checkpoint_pg.daily` through `ParkedPostgres` and `PgDump17` |
| `scripts/report-power-settings.ps1` | read-only `powercfg /q` report |

The tooling may run from a different checkout than the release. `CHECKOUT` is the reviewed release checkout that
`daily-host.sh` and `daily-backup.sh` require (clean, HEAD equal to `REVISION`); the tooling is never placed inside it.

### Maintenance sequence (each step fails closed)

1. `precheck`: release checkout at `REVISION`, clean, `docs/daily-release.sha256` verified, Docker daemon id pinned, operator root private (0700).
2. `park`: create `STOP` exclusively (O_EXCL, 0600). The run remembers whether it created it, with its identity.
3. `wait_exit`: bounded (`EXIT_WAIT_SECONDS`) wait until the `worker.lock` is free and no `operator` container of project `dincharya-personal` runs.
   The lock is then held for the rest of the run, so the supervisor cannot start a worker meanwhile.
4. `checkpoint`: `daily-checkpoint.py` (journal-bound daily checkpoint, idempotent per IST day, 03:30 IST clock gate).
5. `backup`: `daily-backup.sh --spool` (pg_dump to `dincharya.beta_archive` CMS encryption, plaintext only in /dev/shm).
6. `scrub`: `rehearse-release-migration.py scrub`; the returned `scrubbed_ns` must be fresh (under 1 h old), else the step fails.
7. `health`: `daily-health.sh` through `docker exec -i <db> sh -s` (`beta.health()`); requires `enabled`, no uncertain slot, no unsettled UI call.
8. `record`: `status.json` and `scrub-log.txt` with scrub time, expiry (+24 h) and **next latest start (+22 h, IST shown)**.
9. `restart`: remove `STOP` only if this run created it, every step passed, `RESTART_MODE=supervisor`, the `STOP` is still the identical file, and a live supervisor holds `supervisor.lock`. Otherwise `STOP` stays and the log says why.

Idempotence and guards: a catch-up trigger within `MIN_INTERVAL_HOURS` (12) of the last scrub exits 0 without parking ("not due").
A second concurrent run exits 75. After any failure the next unattended run refuses (exit 3) until the owner investigates and runs
`--clear-failure`; there are no unattended retry loops. A run that starts after the latest-start deadline logs a warning and proceeds.
`--dry-run` prints the plan and argv, reads and writes nothing, and never touches `STOP`.

Secrets: argv carries only paths and digests (container id, certificate path and SHA-256, as in `maint.sh`). The subprocess
environment is a fixed whitelist (no PG*, no tokens). The journal key, DB passfile and bot token are read only by the reviewed
code that already reads them, from their existing custody paths. Command output goes to files in the private state directory.

### Supervisor (persistent runtime)

Loop: read the approval window from `OPERATOR_ROOT/approval.json`; do nothing while `STOP` exists, before `start`, or when the
approval is unreadable (fail closed). At `end` it installs `STOP`, raises an alert and exits (renewal needs owner authorization).
It waits (bounded, not counted as a failure) for the pinned Docker daemon, takes `worker.lock` (non-blocking), then runs the
reviewed launcher with `PG*` unset and `DINCHARYA_MODEL_MODE=mock`, as `activate.sh` does. When `STOP` appears the operator exits
on its own; the supervisor terminates it only after `STOP_GRACE_SECONDS`. An unexpected exit is restarted with backoff
(10 s doubling to 300 s); more than `MAX_RESTARTS` within `RESTART_WINDOW_SECONDS` installs `STOP`, alerts and ends. Single active
worker: one `supervisor.lock` for the supervisor, one `worker.lock` per worker run, plus the launcher's existing database advisory
locks and approval checks.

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
approval's owner chat using the existing bot token file named by `TELEGRAM_TOKEN_FILE` (0600; the token's bot id must match `approval.json`;
one request, no retry, fixed text with the step name only). No new credential is created. If unset, notification is local only. A notice
failure is logged and never masks the maintenance failure. The same channel reports supervisor window end and restart-limit stops.

### Scheduling and persistence

`ops/maintenance/windows/*.task.xml` (Task Scheduler) and `ops/maintenance/systemd/*` (user units and timer) are templates only.
Daytime slot 14:00 IST (owner may change it): `StartWhenAvailable` / `Persistent=true` give catch-up after sleep or downtime.
A run at the slot leaves the next latest start 22 h later, which is exactly the 2 h margin before the 24 h scrub age limit, so a missed
slot is caught up on wake with up to 2 h of grace. The supervisor starts at logon (Windows, with Docker Desktop) or via a lingering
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

# Windows (owner terminal; fill @TOKENS@ first)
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
the launcher's database locks refuse a second one regardless). Also owner-gated: setting `RESTART_MODE=supervisor`, setting
`TELEGRAM_TOKEN_FILE`, the first native run of `daily-checkpoint.py`, and replacing `maint.sh`-style attended maintenance.

## Open questions

1. Checkpoint runtime: `daily-checkpoint.py` runs host-side with a libpq passfile and a socket or `db` host that `PgDump17` accepts. The
   runbook says the reviewed adapter should run in the app image. A compose service for that (new `ops/` file) and the first native run
   need owner authorization. Until then `CHECKPOINT=skip` keeps backup and scrub working and is reported as skipped. OPS-03/04 are
   closed only after a native run.
2. Telegram from the host adds outbound HTTPS outside the operator container's network policy. Enable, or keep local log plus ALERT only?
3. Reminders missed for more than 5 minutes are skipped (documented, tested). Does the owner want a longer late-send window? That needs a
   reviewed change to `beta.authority.lookback` and the cutover gate, so it is not done here.
4. Deployment of this tooling: it is not in the adopted `b7bc839` tree. Run it from a separate checkout, or adopt it into the next
   reviewed revision (new byte pins and release manifest). `daily-host.sh` also needs a clean tree equal to `REVISION`.
5. Slot time (14:00 IST here) and whether `WakeToRun` should wake the laptop (default off).
6. Retention (`daily-retention.py`) only lists surplus ciphertext for owner review; deletion stays manual.
7. Approval window renewal still requires owner action; at window end the supervisor installs `STOP` and stops.
