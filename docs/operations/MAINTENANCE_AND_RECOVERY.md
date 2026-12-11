# Maintenance and recovery

Purpose: what routine maintenance, backup and recovery exist at the base commit, how each is run, and exactly what is manual, scheduled or not implemented.

Sources: `docs/OPS003_LOCAL_CHECKPOINTS.md`, `docs/M2_ATTENDED_RELEASE.md`, `docs/M2_OPERATIONAL_RELEASE.md`, `docs/M2_PLANNED_CUTOVER.md`, `docs/M2_CALENDAR_PUBLICATION_FIX.md`, `docs/DAILY_ACTIVATION_REVIEW.md`, `docs/REC006_FRESH_CLUSTER.md`, `docs/PERF001_SEGMENTED_JOURNAL.md`; code `dincharya/daily_checkpoint.py`, `dincharya/checkpoint_pg.py`, `dincharya/segmented_journal.py`, `scripts/daily-backup.sh`, `scripts/daily-restore.sh`, `scripts/daily-retention.py`, `scripts/daily-drive-upload.py`, `scripts/rehearse-release-migration.py`, `scripts/restore-rem01-rollback.py`, `scripts/rem01_rollback_verify.py`, `scripts/regenerate-release-manifest.py`. Base commit `b7bc839`. Script details: [SCRIPT_REFERENCE.md](SCRIPT_REFERENCE.md). Product view: [FS-19](../product/functional/FS-19-backup-recovery.md).

Evidence ceiling: **E3 (synthetic native)** for checkpoint, encrypted restore, fenced restore, fresh-cluster recovery and the release rehearsal (`docs/M2_REMAINING_GATES.md` P6 row; `docs/REC006_FRESH_CLUSTER.md` at `e798d90`/`0b8f702`; `docs/M2_OPERATIONAL_RELEASE.md` for `rehearse`). Nothing here has reached E4 or E5: the actual personal 03:30 maintenance, backup continuity and recovery are the pending observation items OPS-03 to OPS-07 (`docs/M2_COMPLETION_READINESS.md`).

## 1. At a glance

| Activity | Mechanism in the repo | Trigger today | Status |
| --- | --- | --- | --- |
| Daily maintenance (park, snapshot, encrypt, journal checkpoint) | `dincharya/checkpoint_pg.py: daily` over `dincharya/daily_checkpoint.py: capture` | **None.** No script, CLI, timer or scheduler calls it; callers are tests only (`tests/native_operational_checkpoint.py`, `tests/native_calendar_publication.py`) | Library, E3. Automatic daily maintenance **not implemented** |
| Local checkpoint retention | `daily_checkpoint.py: retention` (journal-based) | Called by API only | Plans, deletes nothing |
| Encrypted backup of the parked database | `scripts/daily-backup.sh` (also driven by release runner `capture`) | Manual | Manual only |
| Off-device upload | `scripts/daily-drive-upload.py` (rclone to Drive) | Manual | Offline tests with mock Drive (E1/E2); real remote qualification pending (`docs/DAILY_ACTIVATION_REVIEW.md`) |
| Retention listing | `scripts/daily-retention.py` | Manual, report-only | Lists candidates, never deletes |
| Restore verification (scratch) | `scripts/daily-restore.sh`; release runner `rehearse`, `verify-restore`; `scripts/restore-rem01-rollback.py` | Manual, attended, owner-approved plan | E3 |
| Journal integrity scrub | `rehearse-release-migration.py scrub`; `checkpoint_pg.py: scrub_parked` | **Manual.** Mandatory at least every 24 h while operating | See section 4 |
| Health monitoring | `scripts/daily-health.sh`; `checkpoint_pg.py: health` | On demand; no scheduled probe | Read-only |
| Release manifest regeneration | `scripts/regenerate-release-manifest.py` | Manual, on a clean final commit | Offline |
| Forecast renewal | Regenerate bundle + `scripts/publish-lunar-inventory.py` | Manual, attended, owner-approved plan | Not automatic |
| Backup / checkpoint / scrub scheduling | none | n/a | **Not implemented.** Scheduling, deletion, off-device transfer and custody changes are "qualified separately" (`docs/M2_ATTENDED_RELEASE.md` step 7) |

Repository search found no cron, systemd, Task Scheduler or timer definition for any of these (`grep` for `crontab`, `systemd`, `schtasks`, `Register-ScheduledTask` returns documentation only).

## Current attended maintenance status

First owner-attended maintenance reported PASS: park, digest check, encrypted backup, scrub, restart and serving preflight. Use the authorized local helper only with verified digest and preconditions; never clear owner STOP on failure. Start at least two hours before the previous scrub reaches 24 hours. Exact next deadline must come from the local receipt. Signed activation expires 18 December 10:05 IST. PR #46 automation is rejected and not enabled; independent maintenance hold is a proposed design, not a deployed control. Checkpoint and off-device continuity remain separately unverified. See [operational evidence](../governance/M2_OPERATIONAL_EVIDENCE.md).

## 2. Daily maintenance and local checkpoints

Specified by `docs/OPS003_LOCAL_CHECKPOINTS.md`; implemented in `dincharya/daily_checkpoint.py` and `dincharya/checkpoint_pg.py`.

What `capture`/`daily` does, for one IST calendar day, only when the configured IST clock time has passed:

1. Requires the protected `STOP` file, the exact epoch, and **no poller or worker** (`_parked`; `ParkedPostgres.park` takes the three advisory locks `(943821,1)`, `(943821,2)`, `(18890421)` and refuses if they are held).
2. Takes a `REPEATABLE READ READ ONLY` exported snapshot and a PG17 `pg_dump` as `personal_backup` (`PgDump17`: pinned binary digest, 0600 passfile, `--schema=beta`). The WSL host has no PG17 dump executable; use the container's pinned `pg_dump` (`docs/M2_CALENDAR_PUBLICATION_FIX.md`).
3. Observes the database head before and after; any change aborts.
4. Seals a CMS AES-256-GCM ciphertext named `<sha256>.cms`, verifies the digest, then appends one journal checkpoint for that day. A repeat the same day returns the existing verified ciphertext (idempotent).
5. A changed or unconfirmed snapshot can leave a local ciphertext but earns no checkpoint record.

Retention (`retention`): seven newest verified dates and four newest verified ISO-week representatives, chosen from the **journal**, not file times; returns surplus ciphertext names for review; deletes nothing. Restore-qualified eligibility additionally needs a signed `RestoreReviews` record (`dincharya/checkpoint_review.py`).

Limitations:

- Nothing invokes `daily()`. The M2 text speaks of "attended 03:30 IST maintenance"; no code or scheduler encodes 03:30 (OPS-03 pending).
- `scripts/daily-retention.py` ranks files by **modification time** and a hash-named `.cms` pattern. It does not use the journal and is not equivalent to the journal-based plan above (see Open inconsistencies).
- Evidence: 27 focused offline tests (`tests/test_daily_checkpoint.py`, `tests/test_operational_adapters.py`) and native synthetic runs (`tests/native_operational_checkpoint.py`) per `docs/OPS003_LOCAL_CHECKPOINTS.md` and `docs/M2_REMAINING_GATES.md`. E3.

## 3. Backup (manual)

`scripts/daily-backup.sh --spool <db-container-id> <spool-dir> <recipient.pem> <pem-sha256>` (or the mounted off-device form with a pinned `findmnt` source):

- Verifies the container is the pinned personal `db` image in project `dincharya-personal`.
- Requires `/dev/shm` to be tmpfs; the plaintext dump lives only there and is removed on exit.
- `pg_dump -Fc` as `personal_backup`, `pg_restore -l` check, then `dincharya.beta_archive` seals CMS ciphertext to the recipient certificate and prints its digest.

Rules (from `docs/M2_ATTENDED_RELEASE.md` steps 3 and 7, `docs/DAILY_ACTIVATION_REVIEW.md`):

- Take the backup while parked under `STOP`; the owner authorizes the exact backup and restore actions first.
- Keep the recovery private key separate from the running operator and routine storage; record the ciphertext hash independently.
- Retain seven daily and four weekly **independently restore-verified** recovery points. Execution-log pruning for the relay is separate from database retention.
- Off-device copy: `scripts/daily-drive-upload.py <spool>/<digest>.cms` (immutable copy, read-back SHA-256 compare). The remote, folder pin and key custodian were still pending owner selection at `docs/DAILY_ACTIVATION_REVIEW.md`; no real transfer is recorded.

Not implemented: scheduled backup, automatic deletion, automatic off-device transfer, a monitor that alerts on a missed backup.

## 4. Journal integrity scrub

The authority journal is a segmented, authenticated log with an independent tip. A "full scrub" re-authenticates every record and refreshes `scrubbed_ns` in the manifest.

- Fence: a writable journal refuses when the last scrub is older than 24 h (`SCRUB_MAX_AGE_NS`; `dincharya/segmented_journal.py: require_authority_tip`, `bind_tip_custodian`). The running operator calls this on every gate, so **an unscrubbed journal stops the operator within 24 h** of the last scrub. `checkpoint_pg.health` reports `journal_scrub_required`; the release runner `custody` check reports `scrub_age_ns` and fails when it is stale.
- Command (added in `a950e38`): `python3 -B scripts/rehearse-release-migration.py scrub --container <db id> --operator-root <root> --journal <dir> --tip <dir> --journal-custody <dir>`. It requires `STOP`, the pinned parked container with no application container, no other client session (read as `postgres`), no checkpoint or authority advisory lock (checked before and after), a retained tip for the live epoch, and an unchanged tip afterwards. It scrubs with `rebuild=False` and never advances the tip. Output: epoch, `scrubbed_ns`, head digest. Tests: `tests/test_release_rehearsal.py` (scrub cases).
- Authorization: the command takes no owner-approved plan digest, but it writes the journal manifest, so run it only in an attended, authorized session (`docs/M2_ATTENDED_RELEASE.md` step 7: "schedule the required full integrity scrub within 24 hours while the service is parked"). Scheduling is not implemented.
- Practical consequence: a seven-day activation window cannot run unattended past 24 h unless the operator is stopped, scrubbed and restarted. Persistent unattended operation is therefore not possible with the current code. Evidence: code only (E2 offline tests); first attended real-data scrub reported passed; see current status.

## 5. Manifest regeneration

`scripts/regenerate-release-manifest.py` rewrites `docs/daily-release.sha256` deterministically (existing entries keep position; adds the runtime import closure, the ordered release migrations with both pin files, and M2 regression and forecast evidence). `--check` verifies without writing. Run only on a clean tree at the final commit. Every release command and `daily-host.sh` verify the file with `sha256sum -c`, so any edit to a pinned file needs a regeneration commit (recent history: `819161e`, `ba8590f`, `b7bc839`). The adoption of the four re-adopted runtime files is recorded in `docs/m2-release-readoption.json` (`05fbb93`, pins refreshed in `551035b`).

## 6. Forecast renewal

The 2027 Delhi inventory is a fixed, finite window (`docs/evidence/forecast-2027/inventory.json`, 120 files for 60 rules). Publication is manual through `scripts/publish-lunar-inventory.py` (see [RELEASE_PROCEDURE.md](RELEASE_PROCEDURE.md) stage 6): it resumes only from authenticated journal records and always uses authorization version 1, because a new window produces new profile digests. **Automatic forecast refresh is not part of M2** (`docs/M2_OPERATIONAL_RELEASE.md`). A new window needs a regenerated bundle, a new inventory, a manifest regeneration and a new owner-approved plan.

## 7. Recovery

### 7.1 Restore verification (scratch only)

| Tool | What it proves | Plan |
| --- | --- | --- |
| `scripts/daily-restore.sh <id> <archive> <digest> <cert> <key>` | Decrypts into a networkless, tmpfs, labelled (`org.dincharya.restore=daily-isolated`) empty PG17 container, recreates `NOLOGIN` roles, runs `beta.fence_restore()`, requires zero enabled authority. Refuses any other target | none; attended |
| `scripts/restore-rem01-rollback.py <plan> <sha256>` with `rem01_rollback_verify.py before/after` | Pre-0033 rollback restore: before-fence comparison to the capture, `fence_restore()`, after-fence checks; emits the unsigned payload for the owner's signature. Never reads a signing key | owner-approved canonical plan, scope `pre-0033 rollback restore only` |
| Release runner `rehearse` | Restore plus apply the pinned migration chain to the restored copy | scope `schema-0032 migration rehearsal` |
| Release runner `verify-restore` | Restore of the post-migration archive without migrating; writes `restore-verification.json` and the three-field `restore-review.json` | scope `release restore verification` |

All restores run with `STOP` in place, passphrase on stdin only, scratch removed afterwards. Single-owner verification and the signed rollback payload are defined in `docs/M2_ATTENDED_RELEASE.md` ("Single-owner restore verification").

### 7.2 Rollback capture

`rehearse-release-migration.py capture ... --schema 0032` writes `<archive>.capture.json` and the legacy `<archive>.rollback-capture.json` (baseline, table fingerprints, retained journal tip, epoch, database head). It refuses an in-flight `sending` slot, compares all reads before and after the archive, and changes nothing in the database. After migration, `capture --schema release --migration <migration.json>` records the new baseline for `verify-restore`.

### 7.3 Fenced rollback and emergency STOP

Procedure (`docs/M2_ATTENDED_RELEASE.md`, "Emergency STOP and fenced rollback"): recreate `STOP`; wait for the operator to exit; preserve both stores, all ledgers, ciphertext and journal history; restore only into an independent target with authority disabled; bind the exact archive and trusted tip; renew the epoch (`beta.fence_restore()`); reconcile negative authority and verified receipts; quarantine uncertain work; require fresh review for future work. A real restored target stays parked until a separate owner-approved production recovery permit; there is **no automatic failover** and an old binary cannot operate on the upgraded schema. Reinstating a persistent personal database from an archive is the existing production recovery path and is not automated by any script (`docs/M2_OPERATIONAL_RELEASE.md`, partial migration step 3).

### 7.4 Fresh cluster recovery

Restoring onto a different PostgreSQL cluster recreates roles and credentials independently, applies the epoch fence in the same transaction, keeps old request origins burned and future schedules disabled, and needs a reviewed one-use recovery activation. Verified at E3 with mocked, local custody separation (`docs/REC006_FRESH_CLUSTER.md`, `tests/native_fresh_recovery.sh`). A real independent custodian, operator provisioning and a host-loss runbook remain open there.

### 7.5 Partial migration failure

The release migration is 21 pinned files, each in its own transaction, so a failure can leave a prefix applied. `migrate` stops at the first failure and never retries; `migration-progress.json` names the file in flight (outcome unknown if a reply was lost). Recovery per `docs/M2_OPERATIONAL_RELEASE.md`:

1. Keep `STOP`; start nothing. Preserve the partially migrated volume, progress record, ciphertext, journal and tip.
2. Inspect read-only which chain objects exist. Do not apply more files or edit the catalog by hand; `migrate` refuses to run again because the live database no longer equals the capture.
3. Restore the Phase A archive through the owner-approved production recovery path (separate approval and permit); the partial cluster stays available for fenced inspection.
4. A fresh attempt needs an offline correction, a new capture/rehearsal cycle and new plans.

A failure after a successful `migrate` leaves a consistent fully migrated database; retry only under a fresh plan. Evidence: unit tests only (`tests/test_release_rehearsal.py`: mid-chain failure and mid-chain session cases); later actual-data rehearsal and production migration are reported passed; see operational evidence.

## 8. What is manual, scheduled, not implemented

| Manual (owner-attended) | Scheduled | Not implemented |
| --- | --- | --- |
| STOP, start, window renewal, backup, upload, restore verification, scrub, health probe, manifest regeneration, forecast publication, migration | **Nothing** | Scheduler for maintenance, checkpoint, backup, scrub or health; automatic deletion by retention; automatic off-device transfer; missed-backup alert; automatic failover; automatic production restore; automatic recovery of a pending publication with no database marker; automatic forecast refresh; automatic reboot recovery |

## Open inconsistencies

| # | Sources | Inconsistency |
| --- | --- | --- |
| 1 | `scripts/daily-retention.py` (file mtime, `<64hex>.cms`) vs `dincharya/daily_checkpoint.py: retention` and `docs/OPS003_LOCAL_CHECKPOINTS.md` (journal dates, "not mutable filesystem modification times") | Two retention planners with different rules; the script is the older helper and does not use the journal. Not reconciled. |
| 2 | `docs/M2_CALENDAR_PUBLICATION_FIX.md` ("attended 03:30 IST maintenance") vs absence of any invoking code | 03:30 is a stated intent only. |
| 3 | `docs/M2_ATTENDED_RELEASE.md` step 7 ("schedule the full integrity scrub within 24 hours") vs repository | Only a manual subcommand exists; "schedule" means agree a time, not register a task. |
| 4 | `docs/M2_OPERATIONAL_RELEASE.md` (written at `d7df525`) vs later commits | That document's sequence does not mention the `scrub` subcommand (`a950e38`), and it lists readiness item B1 as "Prepared, not adopted" although `05fbb93` later adopted the re-adoption record. |
| 5 | `docs/DAILY_ACTIVATION_REVIEW.md` (Drive daily, rclone) vs `docs/LAPTOP_STAGING.md` (SMB/USB/NFS) | Several off-device destination designs; only the Drive uploader and the mount form of `daily-backup.sh` exist in scripts; no destination is recorded as qualified. |
