# Deployment and runtime

Purpose: how the personal Dincharya runtime is deployed, started, stopped and supervised today, what is attended and what is not, and what would have to change to move it off the laptop.

Sources: `ops/daily-compose.yaml`, `ops/daily-bounded.yaml`, `ops/daily-custody.yaml`, `compose.yaml`, `scripts/daily-host.sh`, `scripts/daily-login.ps1`, `scripts/m2-personal-preflight.sh`, `dincharya/daily_live.py`, `dincharya/daily_launcher.py`, `dincharya/segmented_journal.py`, `docs/M2_ATTENDED_RELEASE.md`, `docs/OPS003_LOCAL_CHECKPOINTS.md`, `docs/DAILY_RELEASE.md`, `docs/DAILY_ACTIVATION_REVIEW.md`, `docs/LAPTOP_BETA.md`. Base commit `b7bc839` (tip of `development/m2-release-01`). Script details: [SCRIPT_REFERENCE.md](SCRIPT_REFERENCE.md). Release order: [RELEASE_PROCEDURE.md](RELEASE_PROCEDURE.md).

Evidence levels use the project scale (E0 design ... E5 live acceptance). Highest level reached by this area: **E5 for the bounded one-use profile only** (disposable live session at `dc7335d`, `docs/DAILY_ACTIVATION_REVIEW.md`); **E3** for restart, outage and recovery on synthetic data (`docs/LAPTOP_STAGE2_RESULTS.md` recovery-only continuation; `docs/M2_RESTART_RECOVERY_RESULTS.md`); ordinary `daily` profile with journal custody on real data is **not accepted** at the base commit (seven-day observation OPS-03 to OPS-07 is still pending, `docs/M2_COMPLETION_READINESS.md`).

## 1. Deployment model

The only deployment that exists is a single owner on one laptop.

| Layer | What is used | Evidence |
| --- | --- | --- |
| Host | Windows laptop on AC power; owner logs in interactively | `docs/LAPTOP_BETA.md`, `docs/DAILY_ACTIVATION_REVIEW.md` |
| Linux | WSL2 distribution; scripts are bash and run inside it | `scripts/daily-login.ps1` calls `wsl.exe -d <distribution> --exec ...` |
| Containers | Docker Desktop engine integrated with WSL2. `docker info` must report the daemon ID the approval names | `scripts/daily-host.sh` (`host=$(docker info --format '{{.ID}}')`), `scripts/m2-personal-preflight.sh` |
| Database | PostgreSQL 17 image pinned by local image ID, external named volume `dincharya_personal_pg17`, database `dincharya_personal_candidate` | `ops/daily-compose.yaml` |
| Relay | n8n image pinned by local image ID, external volume `dincharya_personal_n8n` (or `dincharya_personal_n8n_m2` with the custody overlay) | `ops/daily-compose.yaml`, `ops/daily-custody.yaml` |
| Operator | The Python runtime `python -B -m dincharya.daily_live` in a pinned app image, source mounted read-only | `ops/daily-compose.yaml` (`operator` service) |
| Time | Schedules in `Asia/Kolkata`; receipts and database reads in UTC | `compose.yaml`, `dincharya/daily_live.py`, `scripts/rehearse-release-migration.py` (`SETTINGS`) |

```mermaid
flowchart LR
  Owner[Owner terminal] -->|daily-host.sh| Host[WSL2 + Docker Desktop]
  Host --> DB[(db: PG17, volume)]
  Host --> Relay[relay: n8n, internal only]
  Host --> Op[operator: daily_live]
  Op -->|private bridge| DB
  Op -->|private bridge, signed echo| Relay
  Op -->|uplink network, outbound only| TG[Telegram Bot API]
```

Network: `db` and `relay` sit on an internal-only bridge (`private`) with no published ports. Only `operator` also joins `uplink` (outbound). The operator holds the alias `dincharya-lunar` that the relay workflow calls (`ops/daily-compose.yaml`). `daily-host.sh` refuses any db/relay container that has `PortBindings`.

Operator hardening in the compose file: non-root UID/GID of the launching owner, `read_only: true`, `cap_drop: [ALL]`, `no-new-privileges`, source and credentials mounted `:ro`.

### Compose files

| File | Role | Use |
| --- | --- | --- |
| `compose.yaml` | Early development stack: `postgres:17` and `n8n:latest` on a loopback port, `restart: unless-stopped`, secrets from `.env`. Not the personal release path. Never combine with test fixtures (`AGENTS.md`). | Historical / development only |
| `ops/daily-compose.yaml` | The personal release stack (project `dincharya-personal`, profile `personal`): `db`, `relay`, `operator`. All images by `sha256:` ID with `pull_policy: never`; every service `restart: "no"`. | Daily profile, started by `scripts/daily-host.sh` |
| `ops/daily-bounded.yaml` | Overlay for the separate project `dincharya-daily-bounded`: replaces both data mounts with tmpfs and relaxes the relay cookie to HTTP on the unpublished bridge. | Disposable bounded live rehearsal only; `daily-host.sh <rev> <env> bounded` |
| `ops/daily-custody.yaml` | Overlay that adds four private mounts to the operator (`/run/daily-custody` read-only, `/run/daily-journal`, `/run/daily-tip`, `/run/daily-receipts`) and switches the relay to the replacement volume `dincharya_personal_n8n_m2`. | Journal-backed daily profile; `daily-host.sh <rev> <env> daily <custody-sha256>` |
| `ops/daily-relay-executions.env` | The seven n8n execution-retention settings the relay must run with | Relay recreation (see below) |

The Compose environment file (mode 0600, owner-only) must define `REVIEWED_SOURCE` (clean `git archive` export of the approved revision), `OPERATOR_ROOT`, `PG_BOOTSTRAP_FILE`, and with custody `DAILY_CUSTODY_ROOT`, `DAILY_JOURNAL_ROOT`, `DAILY_TIP_ROOT`, `DAILY_RECEIPT_ROOT` (`ops/daily-compose.yaml`, `ops/daily-custody.yaml`, `docs/OPS003_LOCAL_CHECKPOINTS.md`). Values are never recorded in the repository.

A stopped container keeps its original environment when restarted, so rendering Compose cannot prove the relay retention policy is in force; check the running container (`docs/M2_ATTENDED_RELEASE.md` step 6, `docs/M2_PLANNED_CUTOVER.md` relay promotion).

## 2. The daily host launcher

`scripts/daily-host.sh <revision> <env-file> [daily|bounded] [custody-sha256]` starts only already-provisioned containers. It creates no volumes, registers nothing and has no restart loop. In order:

1. Refuse to run as root; require a 40-hex revision equal to `git rev-parse HEAD` and a clean tree.
2. Require the env file to be absolute, not a symlink, owned by the caller, mode 0600.
3. `sha256sum -c docs/daily-release.sha256` (release manifest; regenerated by `scripts/regenerate-release-manifest.py`).
4. Resolve the Compose config; with a custody digest, require five distinct absolute, owner-only (0700) mount roots, correct read-only flags, and a `launch.json` (0600, single link, at most 8192 bytes) whose SHA-256 equals the supplied digest.
5. Require the operator root to be owned, 0700, and **without `STOP`**.
6. Compare the mounted source with `git archive <revision>` (`diff --no-dereference -qr`).
7. Require `approval.json` to carry the same revision, daemon ID and profile.
8. For `db` and `relay`: the container must already exist, use the pinned image, publish no ports, and mount the expected volume (daily) or tmpfs (bounded).
9. `compose start db relay`; wait up to 30 times 2 s for db health and the relay readiness endpoint; fail with "Personal services unavailable".
10. `compose run --rm --no-deps --use-aliases operator --authorized-root /run/daily --revision ... --host ...` in the **foreground**. Closing the terminal ends the operator.

`dincharya/daily_live.py: main` then validates the approval (`Approval.read`: exact fields, owner/bot, profile, finite start/end), and, with custody, `dincharya/daily_launcher.py: provision` verifies `launch.json` (exact fields, digest, approval digest, same expiry, epoch equals the independent tip, three distinct keys, no ambient `PG*` variables, separate custody roots) and opens the segmented journal against the independent tip.

`scripts/m2-personal-preflight.sh <rev> <operator-root> <reviewed-python>` is the read-only host check that precedes an attended session. It requires `STOP` present and starts nothing.

## 3. Runtime behaviour (`dincharya/daily_live.py: run`)

| Aspect | Behaviour |
| --- | --- |
| Startup gates | Pinned dependency versions; both database logins (`personal_gateway`, `personal_worker`) acquire `beta.acquire()` ownership; `beta.recording_ready()`; journal binding; wheel and ephemeris digest checks; Telegram `getMe` identity; `gate("start")` |
| Main loop | `gate("check")` (also verifies the journal tip) -> worker `recording_ready` -> hourly `beta.roll_forward()` -> deliver due reminders -> unified notice -> poll one Telegram update -> dispatch -> `gate("ack", update_id + 1)` |
| Cursor | Polling cursor is durable in PostgreSQL; advanced only after dispatch returns |
| Stop conditions | `STOP` file in the operator root, SIGINT/SIGTERM, approval window `[start, end)` elapsed, gate offset < 0. Any failure raises and the process exits (`SystemExit("Daily release stopped: <class>")`) |
| Failure policy | Fail closed. No internal retry loop beyond one HTTP call; Telegram client timeout 4 s, zero connection retries, no redirects |
| Journal scrub fence | With journal custody, every `gate()` calls `require_authority_tip()`, which raises `TrustedHeadRequired("Full authority history scrub is due")` when the last full scrub is older than 24 h (`dincharya/segmented_journal.py`: `SCRUB_MAX_AGE_NS`, `require_authority_tip`). The running operator does not scrub; see below |
| Uncertain sends | A send with unknown outcome is recorded `uncertain` and never retried (`dincharya/reminders.py`, `dincharya/personal_service.py`) |
| Missed reminders | Materialized `pending` slots older than the authority `lookback` are cancelled when the projection runs (`database/personal/0001_civil.sql`, `0011_duration.sql`, `0017_lunar_scope_hardening.sql`); migrations 0030/0031 require the lookback to be 5 minutes for a cutover. Slots missed by more than five minutes are skipped, not replayed. Past offsets are not back-filled (`docs/DAILY_RELEASE.md`) |

## 4. Startup and shutdown procedures

### Start (attended)

Only inside a separately authorized, finite owner session; the owner removes `STOP` at the approval checkpoint ([RELEASE_PROCEDURE.md](RELEASE_PROCEDURE.md), step 8).

1. Owner is present, laptop on AC, Docker Desktop running and integrated with the WSL distribution.
2. Run `scripts/m2-personal-preflight.sh` (read-only) from the exact clean checkout.
3. Confirm `approval.json` window, `launch.json` digest and the independent tip epoch are current.
4. Remove `STOP` (owner decision).
5. In the attended terminal: `bash scripts/daily-host.sh "$REV" "$ENVFILE" daily "$CUSTODY_SHA256"`.
6. Check exclusive ownership through the read-only observer (`scripts/daily-health.sh` inside the db container: `beta.health()` as `personal_observer`).

### Stop (any time, never waits for approval)

1. Recreate `STOP`: `install -m 600 /dev/null "$OPERATOR_ROOT/STOP"` (`docs/M2_ATTENDED_RELEASE.md`). No Telegram traffic and no schedule change is needed.
2. Wait for the operator to exit (it checks `STOP` every loop and before each gate), then confirm both advisory locks and the runtime connections have gone.
3. Preserve all stores, ledgers, ciphertext and journal history. Inspect the paired ledger before any fresh decision. Never replay an uncertain attempt.

`daily-host.sh` does not stop `db` or `relay` when the operator exits, and the repository has no scripted "park and stop containers" command. Stopping them is a manual Docker Compose action under owner authorization (not implemented as a script).

### Bounded rehearsal

`daily-host.sh <rev> <env> bounded` against `ops/daily-bounded.yaml` is a one-use, at most one-hour disposable session with exactly three allowed inputs (`Approval.read`). A consumed bounded release is never restarted (`docs/DAILY_RELEASE.md`).

## 5. Supervision

| Item | State at the base commit |
| --- | --- |
| Process supervisor | None. All services use `restart: "no"`; `daily-host.sh` has "no blind crash loop" by design. The owner's terminal is the supervisor |
| Windows login task | `scripts/daily-login.ps1` exists (retries `docker info` inside WSL 30 times at 2 s, then runs `daily-host.sh`). It is a proposed interactive-login action; **registration is a separate decision and no registration exists in the repository** (`docs/DAILY_RELEASE.md`, `docs/DAILY_ACTIVATION_REVIEW.md`) |
| Health probe | `scripts/daily-health.sh` and `dincharya/checkpoint_pg.py: health` (read-only `beta.health()`, reports `available`, `maintenance`, `database_unavailable`, `journal_unconfirmed`, `journal_scrub_required`, `observer_denied`). Run on demand; not scheduled |
| External outage monitor | Required by `docs/LAPTOP_BETA.md` ("a laptop cannot report its own complete outage"); only synthetic observers exist (`staging/laptop/observer.py`, `tests/acer_lid_observe.py`). No production monitor is in the repository |
| Foreground synthetic supervisor | `scripts/supervise-personal-recording.sh` supervises the recorded-only synthetic fixture; not the daily release |

## 6. Attended versus unattended today

| Capability | Today | Basis |
| --- | --- | --- |
| Start the stack | Attended: owner runs the launcher in a terminal after login | `docs/M2_ATTENDED_RELEASE.md` step 8 |
| Run during the approved window | Runs unattended while the foreground process lives, the window is open, `STOP` absent, Docker/WSL up and the journal scrub is under 24 h old | `daily_live.py: run` |
| Journal integrity scrub | Manual (`rehearse-release-migration.py scrub`, parked). The operator will fence itself at 24 h without it | `dincharya/checkpoint_pg.py: scrub_parked`, release runner `scrub` |
| Daily maintenance / checkpoint | Not automatic. Library exists, no entry point or scheduler ([MAINTENANCE_AND_RECOVERY.md](MAINTENANCE_AND_RECOVERY.md)) | `dincharya/checkpoint_pg.py: daily` has callers only in tests |
| Backups | Manual invocation; no scheduler | `docs/DAILY_ACTIVATION_REVIEW.md` ("manual backup invocation") |
| Restart after crash | None automatic. Operator exit ends the session; owner inspects, then restarts once | `docs/SUPERVISED_DAILY.md` |
| Restart after reboot | Manual (see section 7) | `restart: "no"` |
| Forecast renewal | Manual attended command; no automatic refresh | `docs/M2_OPERATIONAL_RELEASE.md` ("Automatic forecast refresh is not part of M2") |
| Window renewal | Manual: new approval, cutover renewal, new custody digest | `docs/M2_PLANNED_CUTOVER.md` |

Persistent unattended operation is **not implemented**: it needs a login task or service, an off-device monitor, scheduled scrub/backup, and separate owner activation decisions (`docs/DAILY_ACTIVATION_REVIEW.md`, `docs/LAPTOP_BETA.md`).

## 7. Reboot and outage behaviour as implemented

- Nothing restarts by itself: `db`, `relay` and `operator` are `restart: "no"` in `ops/daily-compose.yaml`; a reboot before the owner logs in is a documented outage (`docs/LAPTOP_BETA.md`).
- Data survives: the personal database and relay state live in external named Docker volumes; the journal, tip and receipt vault live in separate owner-only host directories.
- Recovery is manual: log in, wait for Docker Desktop, then run the launcher again (or the unregistered `daily-login.ps1`). The new run re-acquires ownership, rechecks the journal against the independent tip and continues from the stored polling cursor.
- `daily-login.ps1` passes no custody digest. It therefore starts the non-custody path only, not the journal-backed launch; **it cannot restart the custody configuration** (see Open inconsistencies).
- On restart, sends of unknown outcome stay quarantined, due slots inside the 5-minute lookback are delivered once, older ones are skipped.
- A restart after the approved `end` is refused ("Release stopped"); a window renewal is a new owner approval.
- Evidence: supervised synthetic reboot and recovery passed (stop-to-ready 435 s, two paired catch-up reminders, one uncertain attempt unresent) in the recovery-only continuation of `docs/LAPTOP_STAGE2_RESULTS.md`; the first physical attempt was recorded as not accepted (missed bounded login window). Level E3. No real-data reboot test is recorded.

## 8. Future VPS portability

Status: **proposal and constraint list only (E0).** The owner has not approved any VPS deployment; `docs/LAPTOP_BETA.md` and `docs/M2_EXIT.md` state a VPS handover is later and separately approved, uses cold handover with manual fencing and has no automatic failover.

### What is host-specific today

| Item | Where | Why it is host-specific |
| --- | --- | --- |
| Windows login launch | `scripts/daily-login.ps1` | PowerShell and `wsl.exe` |
| WSL2 plus Docker Desktop | `daily-host.sh`, preflight | Daemon ID pinned in approval and in `scripts/m2-personal-preflight.sh`; images pinned by local `sha256:` image ID with `pull_policy: never`, so they must exist in the local Docker store |
| Linux tooling assumptions | `scripts/daily-backup.sh`, `scripts/daily-restore.sh` | Require `/dev/shm` as tmpfs for plaintext scratch (size and WSL swap review in `docs/DAILY_RELEASE.md`), `findmnt`, GNU `stat -c`, `realpath` |
| Absolute paths and mounts | env file, `OPERATOR_ROOT`, custody roots | Host paths supplied through the private env file; `daily-host.sh` requires absolute, owner-only, non-overlapping directories |
| Secrets | files in the operator root (`*.key`, `approval.json`) and custody dirs, mode 0600/0700 | **DPAPI or any Windows credential store is not used**: no reference exists in `scripts/`, `dincharya/` or `ops/`. Protection is filesystem permission plus owner-only directories |
| Power and lid policy | `docs/LAPTOP_BETA.md` | Laptop-only concern (AC, lid, sleep) |
| Failure domain | journal, tip, receipts, archive on one host | Accepted host-loss risk (`docs/M2_PLANNED_CUTOVER.md` step 4); independent custody is still unqualified |
| Timezone | `Asia/Kolkata` in compose and checkpoint clock | Portable, but must be set on the new host |

### What would need to change (proposal, not approved)

1. Replace the Windows launch path with an OS service using the same readiness gate, bounded restarts and a stop timeout (`docs/LAPTOP_BETA.md` host contract).
2. Re-pin images and daemon: rebuild or load images, regenerate `docs/daily-release.sha256` and the pins in `ops/daily-compose.yaml`, `scripts/daily-host.sh` and the preflight, and bind a new `approval.json` and `launch.json` to the new daemon.
3. Create fresh volumes and restore from encrypted archive. Never copy a running data directory (`docs/LAPTOP_BETA.md`).
4. Provide independent custody for the journal key, tip, receipts and recovery key on separate failure domains.
5. Fence the old host first: stop poller, relay and worker, disable restart and egress, rotate the bot credential, revoke old database and signing access, renew the authority epoch (`fence_restore`), then start the new host. Never use Telegram polling conflicts as leader election.
6. Add what laptops need not: off-host monitoring, scheduled backup and scrub, log retention.
7. Re-run native acceptance on the new filesystem (`docs/REC001B_AUTHORITY_JOURNAL.md` asks for crash tests on the later VPS filesystem).

A synthetic cold-transfer rehearsal exists in `staging/laptop/` and `docs/LAPTOP_STAGING.md` (signed ticket, irreversible source fence); it admits a synthetic project only and is not a production procedure.

## Open inconsistencies

| # | Sources | Inconsistency |
| --- | --- | --- |
| 1 | `scripts/daily-login.ps1` vs `docs/M2_ATTENDED_RELEASE.md` | The login script calls `daily-host.sh` with two arguments and no custody digest, but the M2 release uses the custody overlay and a digest. The script cannot start the current journal-backed configuration. |
| 2 | `docs/DAILY_RELEASE.md` / `docs/SUPERVISED_DAILY.md` vs `docs/M2_ATTENDED_RELEASE.md` | Older text proposes interactive-login registration and a seven-day window; the M2 checklist uses attended manual startup and says registration is a separate later decision. No registration is recorded. |
| 3 | `docs/M2_COMPLETION_READINESS.md` (the earlier live activation, pin `101a861`, "expires 11 December 2026 00:35 IST, not extended") vs the current date | Whether any live window is open at the base commit is unverifiable from the repository. Treat the system as parked under `STOP`. |
| 4 | `docs/M2_CALENDAR_PUBLICATION_FIX.md` ("attended 03:30 IST maintenance") vs `docs/OPS003_LOCAL_CHECKPOINTS.md` ("agree a local daily IST checkpoint time") | Maintenance time is stated once as 03:30 IST and elsewhere left to agree; no code encodes 03:30. |
| 5 | `docs/ARCHITECTURE.md` line 63 vs `ops/daily-compose.yaml` | The architecture doc points at `compose.yaml` as the service definition; the personal release stack is `ops/daily-compose.yaml`. Not reconciled. |
