# M2 Level 3 operational acceptance: automated suite

[FINAL-03 release and acceptance](FINAL-03.md) supersedes older status entries.
R `85a3a2c` carries the confirmed seven source rows and the attended corrections. Reuse 7/7 synthetic
cases including daily restore. The [clock probe](FINAL-03-VM.md) is owner-operated and single-use.
PAN-07 and attended L3 remain open. Keep production under STOP and M3 implementation held.

**Status:** the rehearsal has been run and passes (results below). The attended mode is scripted but has **not been
run**: it needs the owner's plan-digest approval. Production stays under STOP. This suite does not change the release
decision (HOLD) in [FINAL-01](FINAL-01.md).

`scripts/l3test.py` automates seven operational scenarios. It covers the OPS and REM rows of the
[FINAL-01 Level 3 attended plan](FINAL-01.md#level-3-attended-plan).

| Mode | Target | Approval | Data |
| --- | --- | --- | --- |
| `rehearsal` (default) | Disposable Docker PostgreSQL 17 (`dincharya-l3test-*`, named volume, 127.0.0.1), the local HTTPS Bot API stand-in, the real `dincharya.daily_live` worker | None (D26: local disposable tests need no grant) | Synthetic only |
| `attended` | The owner's laptop deployment (`dincharya-personal` compose project, `scripts/daily-host.sh`) | The SHA-256 of the exact rendered plan file | Personal; evidence stays local and private |

The suite reuses existing code instead of building a second framework:

- **L2 harness:** `runner.Env`, stage provisioning, the Bot API stand-in and the real worker launcher. Two small
  refactors make them reusable: `Postgres.run_args()`/`migration_files()`, and `Env(pg=..., source=...)` with
  `spawn_worker()`. L2 behavior is unchanged.
- **Health readback:** `scripts/daily-health.sh` runs unchanged inside the database container.
- **Backup and restore:** the release tool's (`scripts/rehearse-release-migration.py`) `reader`, `inventory`, capture
  record shape and `verify_restore`.
- **Attended backup and start:** `scripts/daily-backup.sh` and `scripts/daily-host.sh`, both unchanged.

## Cases and what each proves

| Case | FINAL-01 rows | Scenario | Pass requires |
| --- | --- | --- | --- |
| `L3-LAPTOP-DEPLOY` | OPS-01, REM-08 | Fresh install from a clean checkout: `git archive <revision>` is exported, the 56 pinned migrations are applied from the export (every pin re-verified), and the worker runs from the export. | 56 files applied; the worker's cwd is the export; `daily-health.sh` reports enabled, poller and worker true, nothing uncertain; chain markers present; `/help` served; one reminder delivered exactly once with the slot `sent`, bound to the delivered message and a journal `sent` outcome. |
| `L3-REBOOT-RECOVERY` | OPS-05 | Host reboot: the worker is SIGKILLed and the database container restarted (`docker restart`, same volume) together, with a reminder pending that falls due after the reboot. | Rule, occurrence, slot, attempt, reservation, outcome and journal-operation rows and the catalog are unchanged. No advisory ownership survives (health: poller and worker false). Nothing is sent while down. The restarted worker delivers exactly once (slot `sent`, 1 attempt, journal `sent`). |
| `L3-PERSISTENT-DB` | OPS-05, OPS-04 | The database crashes under a running worker (`docker kill` and `docker start`), then restarts cleanly (`docker restart`). | The data is on the named volume. The worker stops fail-closed (non-zero exit) when the database disappears. The catalog digest of every beta function, the chain markers, every table's row count and digest, and every sequence position are identical across the clean restart. Both rules stay active with both slots. The restarted worker lists both rules on `/rules`. |
| `L3-MISSED-REMINDERS` | REM-08, OPS-01, OPS-05 | The worker is down across two due reminders of one rule (6 minutes before, and at start) and restarts 40 s after the start. | While down, `daily-health.sh` reports the overdue reminder (pending ≥ 1, `oldest_due_seconds` ≥ 20, worker false). After restart the slots are `[cancelled (0 attempts), sent (1 attempt)]`, there is exactly one Telegram delivery and a journal `sent` outcome. |
| `L3-DUPLICATE-WORKER` | OPS-02 | A second worker with identical configuration starts twice: once while idle, and once 3 s before a reminder is due. | Both duplicates exit non-zero without reaching the Bot API (no `getMe`). The first worker keeps running with poller and worker ownership, delivers exactly once (slot `sent`, 1 attempt, at most 1 attempt row) and still serves `/help`. |
| `L3-DAILY-RESTORE` | OPS-04 | Parked database with rules and a delivered reminder, sealed with the `daily-backup.sh --spool` payload to a throwaway recipient. The release `scripts/daily-restore.sh` restores it into a new networkless tmpfs PG17 target labelled `org.dincharya.restore=daily-isolated`. | The proposal and occurrence counts equal the source. Authority is disabled with exactly one new epoch fence and no future enabled occurrence. Pre- and post-fence validation for the archive digest have no violations. The target is removed. |
| `L3-BACKUP-RESTORE` | OPS-04 | Parked database (worker stopped, STOP present) with rules and a delivered reminder. It is backed up and sealed with the `daily-backup.sh --spool` payload, then restored by the release `verify_restore` into a networkless tmpfs scratch. | Capture (as `personal_backup`, REPEATABLE READ) is unchanged across the backup. The restored columns, every table's rows and sequences equal the capture, and the cutover baseline history is equal. The restore scratch is removed. |

### Product behavior these cases establish

- **Missed reminders:** `beta.claim()` cancels a pending slot that is more than `authority.lookback` overdue.
  The lookback is 5 minutes, and the planned cutover requires that value. A cancelled reminder is never sent. A slot
  within the lookback is sent late, exactly once. A missed reminder is not announced in Telegram. It is reported by
  `daily-health.sh` (`pending`, `oldest_due_seconds`) while overdue, and recorded as a `cancelled` slot.
- **Duplicate worker:** the second process is refused before any database ownership or Telegram call. Its cause is
  `dincharya.authority_journal.WriterLocked`, because the journal allows one writer. `beta.acquire()` advisory
  ownership is the second fence behind it.
- **Database loss under a running worker:** the worker stops fail-closed (non-zero exit). It does not reconnect by
  itself. A restart is the recovery path, as with `L2-DISCONNECT-RESTORE`.

### What the rehearsal does not prove

- **Production identity pins of `daily-backup.sh`:** the pinned image and compose labels of `dincharya-personal`.
  The rehearsal runs the script's last three commands (`BACKUP_PAYLOAD`) against the disposable container.
  `tests/test_l3test.py` fails if those lines drift. Attended mode runs the script itself.
- **Actual laptop and production state:** a real OS reboot, Docker Desktop or WSL restart behavior, the real Telegram
  API and the production compose stack. These belong to attended mode.
- **OPS-03 and OPS-06:** OPS-03 (attended 03:30 maintenance) is not automated here. OPS-06 (expiry fences
  delivery) is covered at L1 by the corrected expiry profile (3/3) and stays an attended observation. OPS-07 is the
  OD-19 waiver record.

## Rehearsal procedure

```bash
cd /home/vasu1765/dincharya-final02-l3          # any clean checkout of the branch
V=$HOME/venvs/m2-context-safe/bin/python; export PYTHONDONTWRITEBYTECODE=1
$V -B scripts/l3test.py rehearsal --keep-on-failure --report /tmp/l3-report.json   # seven cases
$V -B scripts/l3test.py rehearsal --case L3-BACKUP-RESTORE                        # one case
docker ps -a --filter name=dincharya-l3test- --format '{{.Names}}'               # must print nothing
docker volume ls -q --filter name=dincharya-l3test-                              # must print nothing
```

**Exit codes:** 0 all passed; 1 a FAIL or CLEANUP-FAILED; 3 nothing failed but a case was NOT-RUN (no Docker or no
local `postgres:17` image; nothing is pulled).

**Isolation and cleanup:**
- Each case runs in a fresh environment.
- Cleanup removes the worker processes (and any duplicates), the exact container and volume by name, the release
  restore scratch (`verify_restore` removes its own labelled container), and the temp run directory with every
  synthetic key.
- The run then re-reads the scoped inventory: `dincharya-l3test-*` containers and volumes, and containers labelled
  `org.dincharya.attended-maintenance-restore`. Anything left is a CLEANUP-FAILED result.
- No existing container, volume or credential directory is used.

The offline tests are `$V -B -m unittest tests.test_l3test`, with no Docker.

## Attended procedure (owner)

Attended mode acts on the personal deployment, so it is gated by one owner approval: the SHA-256 of the exact plan
file. `run` refuses with exit 3 and executes nothing if:
- the digest is missing or different;
- the time is outside the plan window (at most 6 hours);
- the checkout is not the configured clean revision;
- the Docker daemon id differs;
- the configuration file changed after rendering.

Rendering reads the configuration, `git rev-parse HEAD` and `docker info` only.

1. Write an owner-only configuration (`chmod 600`):

   ```json
   {"revision": "<40-hex release revision>", "env_file": "<private compose env file>",
    "custody_sha256": "<launch.json SHA-256>", "operator_root": "<host path mounted at /run/daily>",
    "db_container": "<64-hex personal database container id>",
    "recipient_pem": "<CMS recipient certificate>", "recipient_sha256": "<its SHA-256>",
    "recovery_key": "<CMS recovery key>", "recovery_key_sha256": "<its SHA-256>",
    "evidence": "<new private directory for evidence>", "probe_title": "L3 probe"}
   ```

2. Render the plan, review it and approve it:

   ```bash
   cd <personal checkout> && git checkout <revision>
   V=$HOME/venvs/m2-context-safe/bin/python; export PYTHONDONTWRITEBYTECODE=1
   $V -B scripts/l3test.py attended plan --config ~/l3-config.json --out ~/l3-plan.json --hours 4
   sha256sum ~/l3-plan.json            # equals the printed approval digest
   $V -B scripts/l3test.py attended run --plan ~/l3-plan.json --approve <digest>
   ```

3. When the run pauses at A3 (exit 3), reboot the laptop. After login, run the same `attended run` command. The run
   resumes at A4 only if `/proc/sys/kernel/random/boot_id` changed.

| Step | Rows | Who | Action and checks |
| --- | --- | --- | --- |
| A0 | (none) | runner | **Read only.** HEAD and clean tree; `sha256sum -c docs/daily-release.sha256`; `/dev/shm` is tmpfs; the pinned personal database container with no application container; STOP present; health shows poller and worker false. |
| A1 | OPS-04 | runner + owner | The owner types the CMS passphrase (hidden prompt). Capture as `personal_backup`, run the unchanged `daily-backup.sh --spool` into `<evidence>/backup/spool`, capture again (must be equal), then `verify_restore` into a networkless tmpfs scratch. Rows, sequences and baseline history must be equal and the scratch removed. |
| A2 | OPS-05 | runner | Read-only inventory hashes (catalog, chain markers, row digests, sequences), the data mounts and the boot id. |
| A3 | OPS-05 | owner | Reboot the laptop. |
| A4 | OPS-05 | runner | `docker start <db>` (the compose service has `restart: "no"`), then wait for it to be healthy. Same mounts, inventory equal to A2, no surviving ownership, STOP still present. |
| A5 | OPS-01 | owner + runner | The owner removes STOP. The runner starts `scripts/daily-host.sh <rev> <env> daily <custody>` in the background (log in the evidence directory). Enabled, poller and worker must be true within 180 s. |
| A6 | OPS-02 | runner | A second `daily-host.sh` must exit non-zero within 180 s while the first keeps ownership. |
| A7 | REM-08, OPS-01, OPS-05 | owner + runner | The owner sends the printed `Schedule L3 probe <tag> on <date> at <time>; 6 minutes before and at start` (about 13 minutes ahead) and confirms. The runner creates STOP before the first reminder and checks that health reports it overdue. After the start time the owner removes STOP and the runner restarts the runtime. Slots must end `[cancelled, sent]` with a journal `sent` outcome, and the owner confirms exactly one Telegram reminder. |
| A8 | (none) | runner | Create STOP, wait for the runtime to exit, health shows poller and worker false, no L3 or restore scratch container. Writes `<evidence>/l3-attended-report.json`. |

**Stop conditions:** any failed check. A failure recreates STOP, records the failure in `<evidence>/progress.json`
and exits 1. Steps after A5 need the runtime started in the same invocation, so a resumed run restarts at A5. It
never replays an uncertain delivery: an uncertain slot makes the worker refuse to start (`recording_ready`), and the
inspection path in [M2_ATTENDED_RELEASE](../M2_ATTENDED_RELEASE.md) applies.

**Evidence:** keep `<evidence>` private and local. It holds the runtime logs, the L3 archive and its capture.
`l3-attended-report.json` holds hashes, counts and step outcomes only.

**Remaining owner decisions:**
- **OPS-03:** record the 03:30 maintenance observation.
- **OPS-06:** record the expiry observation.
- **Disposition:** the Level 3 disposition and rollback state (FINAL-01 L3 step 4).
- **Later changes:** any cutover, publication or activation beyond this window needs its own authorization.

## Findings

1. **`scripts/daily-restore.sh` could not restore a current-schema archive (BL-16). Repaired.**
   - **Cause:** it created only 8 of the 12 archive roles, so `pg_restore -e -1` stopped at
     `role "personal_journal_attestor" does not exist`. Behind that, its bare `beta.fence_restore()` is refused by the
     e0034 guard (G7 / O-RESTORE-1 in `database/experimental/stage1/archive_lifecycle/CONTRACT_GAPS.md`).
   - **Owner decision:** retain and repair.
   - **Repair:** the script reads `ROLES` from the reviewed `scripts/restore-rem01-rollback.py`, the same list
     `verify-restore` uses, so it keeps no duplicate. It fences through `e0034_restore.fence_with_validation`, bound to
     the ciphertext digest and a fresh operation id. Pre- and post-fence validation must both be clean. The historical
     fence remains only for an archive without the validator. `tests/test_daily_restore.py` covers the role list, the
     sequence, the fallback, refusals and a tampered list. `L3-DAILY-RESTORE` runs the real script against a disposable
     target. The `docs/daily-release.sha256` entry is refreshed.
2. **The release tool needs umask 077, and its `main()` sets it.** A library caller must set it too. Otherwise
   `verify_restore` stages the recovery files group-readable, and the decrypt refuses them. `backup_and_verify` sets
   umask 077 around the call. This is not a product defect.
3. **Engineering observation (rehearsal):** a past once-only rule is no longer listed on `/rules` ("No active rules
   on this page"). This is product behavior, not a defect.

## Rehearsal results

**Recorded run:** 25 December 2026, from the committed tree at `af34b57`. `L3-LAPTOP-DEPLOY` exported that commit.

```bash
$V -B scripts/l3test.py rehearsal --keep-on-failure --report /tmp/l3final.json    # exit 0
```

| Case | Result | Seconds | Observed |
| --- | --- | --- | --- |
| L3-LAPTOP-DEPLOY | PASS | 103.1 | 56 migrations from the export; health enabled, poller and worker true, pending, uncertain and unsettled 0 after one delivery |
| L3-REBOOT-RECOVERY | PASS | 186.3 | State, catalog and journal unchanged across the reboot; delivered once after it |
| L3-PERSISTENT-DB | PASS | 30.1 | Worker exit 1 (`psycopg.OperationalError`) on the crash; 69 tables, 469 rows, 236 beta functions and chain markers identical across the restart |
| L3-MISSED-REMINDERS | PASS | 489.5 | While down, health showed worker false, pending 1, oldest due 25 s. The reminder 400 s overdue was cancelled; the one 40.5 s overdue was sent once |
| L3-DUPLICATE-WORKER | PASS | 141.0 | Both duplicates refused with `dincharya.authority_journal.WriterLocked` |
| L3-BACKUP-RESTORE | PASS | 118.7 | 69 tables and 871 rows restored; inventory equal and history equal |

The summary was `6/6 passed, 0 failed, 0 not run`. The scoped inventory afterwards was empty: no containers, no
volumes, no restore scratches. `docker ps -a --filter name=dincharya-l3test-`,
`docker volume ls -q --filter name=dincharya-l3test-` and the restore-label filter all printed nothing, and no
`/tmp/l3test-*` directory remained. An earlier full run on the pre-commit tree also passed 6/6.

**BL-16 run:** `L3-DAILY-RESTORE` passed from the committed tree at `479f7b2` in 105.8 s, on 25 December 2026.
After the review corrections at `9ec8ce5` it passed again in 104.7 s with an empty inventory.
2 proposals and 401 occurrences were restored by the release `daily-restore.sh`. Authority is disabled with one new
epoch fence. Validation for the archive digest recorded `pre_fence:0,post_fence:0`. The scoped inventory afterwards
was empty.

**Release revision run:** at `d8287df` (manifest reconciliation), all 7 cases passed with an empty scoped inventory.
See [M2-RELEASE-ADOPTION-PACKET](M2-RELEASE-ADOPTION-PACKET.md).

**Offline regression:** `scripts/run-tests.py --timeout 480 -q` ran 2,425 tests: OK, 10 skipped, exit 0. That count
includes the 18 tests in `tests/test_l3test.py`.

**Attended smoke check (synthetic configuration):**
- `attended plan` rendered the plan and printed its digest (exit 0).
- `attended run` with no approval and with a wrong digest each printed `REFUSED (not run)` and exited 3.
- No evidence directory was created and nothing was executed.
