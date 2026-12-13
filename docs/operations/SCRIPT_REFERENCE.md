# Script reference

Purpose: one place that says what every executable or supporting script in the repository does, who may run it, what it needs and touches, and which scripts are obsolete.

Sources: the scripts themselves at base commit `b7bc8394036b60a03441ea30d2e8b8239851a824` (argparse/usage and code read, nothing executed); `docs/daily-release.sha256`; `scripts/regenerate-release-manifest.py`; `docs/M2_OPERATIONAL_RELEASE.md`, `docs/M2_ATTENDED_RELEASE.md`, `docs/M2_PLANNED_CUTOVER.md`, `docs/M2_JOURNAL_REPLACEMENT.md`. Repository layout: [REPOSITORY_INVENTORY](../governance/REPOSITORY_INVENTORY.md). Proposed new helpers: [RELEASE_HELPER_PROPOSALS](RELEASE_HELPER_PROPOSALS.md).

Evidence: all entries describe implemented behaviour (E2 at best, from offline tests where they exist). `rehearse` has run on synthetic native PostgreSQL (E3, `tests/integration/release_rehearsal_native.py`, per `docs/M2_OPERATIONAL_RELEASE.md`). Nothing here has run against real personal data in a verified record (E4 and E5 unverified).

## How to read this file

- Placeholders: `<repo-root>`, `<db-container-id>` (full 64-hex container ID), `<operator-root>` (owner-only 0700 directory containing `STOP`), `<custody-root>`, `<plan.json>`, `<plan-sha256>` (owner-approved digest), `<recipient.pem>`, `<recipient-sha256>`, `<revision>` (40-hex commit), `<env-file>`.
- Category: routine (used in normal operation), release-specific (used only in the M2 release procedure), test-only, obsolete (see the last section).
- Risk: Low (read-only or disposable only), Medium (writes private files or starts disposable containers), High (touches the personal database, custody keys, the journal or live delivery).
- "Pinned" in the table means listed in `docs/daily-release.sha256`; a few unpinned scripts are listed in the attended or laptop-beta manifests (noted in their sections). Pinned scripts must not be edited, renamed or removed before the release is accepted.
- Hard-coded constants (the approved Docker daemon identity, image digests, database name `dincharya_personal_candidate`) appear in several scripts; they are intentionally not repeated here. If the host changes, these scripts refuse to run (fail closed).

## Summary table

| Path | Purpose | Category | Risk | Pinned |
| --- | --- | --- | --- | --- |
| `scripts/daily-host.sh` | Verified launch of the personal db, relay and operator | routine | High | yes |
| `scripts/daily-login.ps1` | Windows login task wrapper that waits for Docker/WSL then runs `daily-host.sh` | routine | High | yes |
| `scripts/daily-backup.sh` | Encrypted `pg_dump` into a spool or mounted off-device folder | routine | High | yes |
| `scripts/daily-drive-upload.py` | Upload and read back one CMS archive to a pinned Drive folder | routine | High | yes |
| `scripts/daily-retention.py` | List ciphertext candidates outside 7 daily + 4 weekly retention (never deletes) | routine | Low | yes |
| `scripts/daily-restore.sh` | Restore rehearsal of an archive into an isolated tmpfs PG17 container | routine | Medium | yes |
| `scripts/daily-health.sh` | Read-only `beta.health()` JSON | routine | Low | yes |
| `scripts/daily-role-setup.py` | Render first-provisioning SQL for four scoped role logins | release-specific | High | yes |
| `scripts/daily-release-config.py` | Render live-release SQL or the inactive relay workflow | release-specific | Medium | yes |
| `scripts/daily-cutover.py` | Planned cutover and journal replacement (baseline, genesis, plan, prepare, commit, finish, cancel) | release-specific | High | yes |
| `scripts/daily-feedback-compat.sql` | Compatibility SQL used by the feedback delta runner | test-only | Low | yes |
| `scripts/m2-personal-preflight.sh` | Read-only source and host preflight before attended release | release-specific | Low | yes |
| `scripts/rehearse-release-migration.py` | capture, rehearse, migrate, verify-restore, scrub, custody | release-specific | High | yes |
| `scripts/restore-rem01-rollback.py` | Restore-only pre-0033 rollback evidence run in a scratch cluster | release-specific | Medium | yes |
| `scripts/rem01_rollback_verify.py` | Read-only before/after verifier on a labelled scratch cluster | release-specific | Medium | yes |
| `scripts/publish-lunar-inventory.py` | Journaled authorize-and-publish of 60 forecast rules | release-specific | High | yes |
| `scripts/reviewed-grant-abort.py` | Resolve one reviewed failed lunar grant while parked | release-specific | High | yes |
| `scripts/m2-cms-decrypt.py` | Stream-decrypt a CMS archive (passphrase on stdin) | release-specific | High | yes |
| `scripts/review-source-adoption.py` | Create or verify source adoption / M2 closeout records | release-specific | Low | yes |
| `scripts/regenerate-release-manifest.py` | Regenerate or `--check` `docs/daily-release.sha256` | release-specific | Medium | no |
| `scripts/extract-calendar-evidence.py` | Extract fixtures from pinned public Panchang PDFs | release-specific | Low | yes |
| `scripts/extract-independent-calendar.py` | Reproduce independent calendar fixtures | release-specific | Low | yes |
| `scripts/verify-personal-register.py` | Verify owner-reviewed source bytes and decisions | release-specific | Low | no |
| `scripts/personal-archive.sh` | seal/restore of a networkless fixture container | test-only | Medium | no |
| `scripts/supervise-personal-recording.sh` | Foreground supervisor for a recorded synthetic fixture | test-only | Medium | no |
| `scripts/laptop_beta.sh` | Stage/check/start/stop/cleanup of the attended laptop-beta fixture | obsolete candidate | Medium | no (laptop-beta manifest) |
| `scripts/attended_operator_host.py`, `scripts/attended_net_policy.py` | Attended host preflight and nft egress rules | obsolete candidate | Medium | no (laptop-beta / attended manifests) |
| `scripts/operations/{prepare,approve}.py`, `start.sh`, `stop.sh`, `session.py` | Owner-local wrappers around `laptop_beta.sh` | obsolete candidate | Medium | no |
| `scripts/check-beta-source-pins.py` | Verify Git-blob pins in `docs/beta-source-pins.json` | routine (review) | Low | no |
| `scripts/check-safe-source.py` | Scan named non-secret source files for secrets | routine (review) | Low | no |
| `scripts/capture-baseline.sh`, `export-scheduler-source.sh`, `plan-version-extraction.py`, `analyze-extracted-workflows.py`, `prepare-workflows.py`, `review-scheduler-source.py`, `review-workflow-security.py`, `validate-source.py` (+ libraries `source_sync.py`, `extracted_workflows.py`, `scheduler_source_evidence.py`, `version_evidence.py`, `workflow_security.py`) | Source-synchronization / administrator extraction cycle | obsolete candidate | Medium | no |
| `scripts/prepare-acceptance-secrets.py` | Interactive capture of test credentials to a temp file | obsolete candidate | Medium | no |
| `database/migrate.py` | Render checksummed migration script for the isolated test DB | test-only | Low | no |
| `database/experimental/stage1/archive_lifecycle/run_lifecycle.sh` | Archive lifecycle harness on disposable PG17 | test-only | Medium | no |
| `database/experimental/stage1/recovery/daily-restore.experimental.sh` | Experimental restore copy (disposable only) | obsolete candidate | Medium | no |
| `database/experimental/stage1/migration/check_overlaps.py` | Static duplicate-object check of e0034 files | test-only | Low | no |
| `prototypes/conflict_override_stage1/run_prototype.sh`, `tests_runner/*.sh` | Conflict-override prototype runner | obsolete candidate | Medium | no |
| `telegram-gateway/gateway.py` (+ `acceptance.py`, `lunar_acceptance.py`, `lunar_handlers.py`, `reminder_handlers.py`) | Original owner-only Telegram gateway and gated acceptance modes | obsolete candidate | High if run live | no |
| `staging/laptop/*` (host.ps1, control.py, physical.py, recovery_only.py, run_*.sh, others) | Closed laptop staging harness | obsolete candidate | Medium | no |
| `tests/run_offline_gates.py` | Authoritative offline test gate | routine | Low | no |
| `tests/*.sh`, `tests/native_*.py`, `tests/integration/*` runners | Native/disposable test runners | test-only | Medium | some |
| `tests/experimental_stage1/**`, `tests/experimental_unified/**` shell runners | Native conflict-override suites | test-only | Medium | no |

## Common conventions

- Shell scripts use `set -euo pipefail`; the first failed check ends the script with a non-zero status and usually no message. Bash scripts that must not leak secrets avoid `set -x` and `xtrace`.
- Python release scripts print one sanitized line on failure (`STOP: ...` or `... stopped <ExceptionName>`) to standard error and exit 1. They never print secret values, SQL values or tracebacks.
- "Owner-only private file" means a regular, non-symlink file owned by the running user, mode 0600 (directory 0700), opened with `O_NOFOLLOW`.
- Passphrases are read once from a protected standard input pipe and never from arguments or environment. Refuse a terminal where the code says so.
- No script here should be run by an automated agent. Scripts marked High need an attended session and the owner's exact-digest authorization.

## Release and operations scripts

### `scripts/daily-host.sh`
- Purpose: start the existing personal database and relay containers and run the one-shot operator container for an approved, finite window.
- Intended user: the owner, in an attended terminal (or the login task).
- Dependencies: bash, git, docker compose, python3, sha256sum, `ops/daily-compose.yaml`, optional `ops/daily-bounded.yaml`, `ops/daily-custody.yaml`.
- Environment: clean checkout at the approved revision; non-root user; private compose env file (owner-owned, 0600, not a symlink); Docker daemon identity must match the approval.
- Example: `bash scripts/daily-host.sh <revision> <env-file> [daily|bounded] [<custody-sha256>]`
- Arguments: `rev` (40-hex), `envfile`, `mode` (`daily` default or `bounded`), optional 64-hex custody digest (daily mode only; selects the custody overlay and the replacement relay volume).
- Inputs: `docs/daily-release.sha256`, `<operator-root>/approval.json` (revision, host, profile), `launch.json` in custody (mode 0600, size at most 8192 bytes, digest equal to the argument).
- Outputs: running `db` and `relay` containers; operator container logs. No files written except a temp tree-compare directory (removed on exit).
- Exit: 0 only after the operator container exits 0; 1 if services are not healthy within about 60 seconds; any failed check exits non-zero immediately.
- Authorization: owner-approved window and custody digests; STOP must be absent (owner removes it at the approval checkpoint).
- Side effects: starts (never creates) provisioned containers; runs the operator, which can send live Telegram messages inside the approved window.
- Failure handling: re-create STOP, inspect the paired ledger, never replay an uncertain attempt (`docs/M2_ATTENDED_RELEASE.md`).
- Safety: verifies the whole exported tree equals `git archive` of the revision (rejects extra modules or symlinks), the container image digests, no published ports, mount types, custody mount modes and ownership.
- Category: routine (release-critical). Pinned.

### `scripts/daily-login.ps1`
- Purpose: PowerShell wrapper for an approved interactive-login task: waits up to 60 seconds for Docker/WSL, then runs `daily-host.sh` inside the named WSL distribution.
- User: the owner on the Windows host; registration of the task is a separate approval (`ops/personal-release-proposal.json` shows `registered: false`).
- Dependencies: `wsl.exe`, the checkout inside the distribution.
- Example: `powershell -File scripts/daily-login.ps1 -Distribution <distro> -Checkout <abs-path> -Revision <revision> -ReleaseEnvironment <abs-env-file>`
- Arguments: four mandatory parameters; revision must be 40-hex, paths absolute.
- Exit: the exit code of `daily-host.sh`; throws `Docker Desktop or WSL unavailable` after 30 failed probes.
- Authorization: login-task registration and the activation window. Side effects: as `daily-host.sh`. It passes no custody digest, so it launches the non-custody `daily` profile only (see Open inconsistencies).
- Category: routine. Pinned.

### `scripts/daily-backup.sh`
- Purpose: encrypted logical backup of the personal database.
- User: the owner during parked checkpoints.
- Dependencies: docker, `pg_dump`/`pg_restore` inside the container, openssl, python3, `dincharya/beta_archive.py`, `findmnt`.
- Environment: `/dev/shm` must be tmpfs; run from the checkout root (sets `PYTHONPATH=.`).
- Example (spool): `bash scripts/daily-backup.sh --spool <db-container-id> <abs-spool-dir> <recipient.pem> <recipient-sha256>`; (mount): `bash scripts/daily-backup.sh <db-container-id> <mount> <expected-findmnt-source> <recipient.pem> <recipient-sha256>`
- Inputs: the live database as the `personal_backup` login; recipient certificate pinned by SHA-256.
- Outputs: a digest-named CMS ciphertext under `<spool>` or `<mount>/dincharya-encrypted`. Plaintext dump exists only in a tmpfs directory removed on exit.
- Exit: 0 on success; non-zero on any check or pipe failure.
- Authorization: owner-approved backup window and recipient pin.
- Side effects: reads the database; writes only the ciphertext. Failure handling: discard partial output; re-run only after STOP/parked confirmation. Safety: container image/project/service labels must match; destination must be a real non-symlink directory.
- Category: routine. Pinned.

### `scripts/daily-drive-upload.py`
- Purpose: copy one CMS archive to a pinned Google Drive folder and read it back.
- User: the owner. Dependencies: Python 3.11+ (uses `hashlib.file_digest`), openssl, an absolute-path `rclone` binary, a dedicated rclone config.
- Example: `python3 -B scripts/daily-drive-upload.py <archive.cms> --config <rclone.conf> --folder <drive-folder-id> --rclone <abs-rclone>`
- Inputs: archive named `<64hex>.cms` (0600), rclone config with exactly one remote and `drive.file` scope bound to the folder. Output: prints the SHA-256 on success.
- Exit: 0 success; 1 with `Drive upload or read-back stopped: <ExceptionName>`.
- Authorization: off-device transfer is a separate owner approval (`docs/M2_ATTENDED_RELEASE.md` step 7). Side effects: network upload with `--immutable`; a temporary snapshot beside the archive (removed). Safety: rejects non-CMS or non-GCM ciphertext, strips `RCLONE_*` environment variables, verifies remote digest.
- Category: routine. Pinned.

### `scripts/daily-retention.py`
- Purpose: print file names that fall outside seven daily and four ISO-weekly retention points.
- User: the owner. Example: `python3 -B scripts/daily-retention.py <ciphertext-dir>`. Input: files named `<64hex>.cms`. Output: candidate names on stdout. Exit: 0. It never deletes. Risk Low. Category routine. Pinned.

### `scripts/daily-restore.sh`
- Purpose: restore an encrypted archive into an isolated, networkless, tmpfs PG17 container and verify the fence.
- Dependencies: docker, openssl, python3. Environment: `/dev/shm` tmpfs; target container must carry label `org.dincharya.restore=daily-isolated`, network mode none, tmpfs data only.
- Example: `bash scripts/daily-restore.sh <scratch-container-id> <archive.cms> <archive-sha256> <recipient.pem> <recovery-key-path>`
- Inputs: ciphertext, independently retained SHA-256, recovery key file. Outputs: none beyond exit status. Exit: 0 only if `beta.fence_restore()` leaves zero enabled authority rows.
- Authorization: restore-only owner approval and the CMS recovery passphrase handling per `docs/M2_ATTENDED_RELEASE.md`. Side effects: writes into the scratch container only. Safety: refuses any non-empty or connected target. Category: routine. Pinned. Note: covers only tmpfs verification, not persistent recovery (`docs/M2_OPERATIONAL_RELEASE.md`).

### `scripts/daily-health.sh`
- Purpose: print `beta.health()` as one JSON line. Run inside the database container as `personal_observer` over the local socket. No arguments. Exit non-zero on any psql error. Read-only. Category routine. Pinned.

### `scripts/daily-role-setup.py`
- Purpose: render first-provisioning SQL that gives four scoped roles (`personal_gateway`, `personal_worker`, `personal_observer`, `personal_backup`) login passwords from private key files.
- User: the owner/administrator. Example: `python3 -B scripts/daily-role-setup.py --private-key-directory <abs-dir> | <approved psql pipe>`
- Inputs: four `<role>.key` files (regular, owner-owned, no group/other bits, at most 66 bytes, 64 hex). Output: SQL on a FIFO standard output only (refuses a file or terminal). The SQL checks database name, PG 17, no existing authority or live release, and exactly four fresh NOLOGIN roles.
- Exit: 0 on render; `SystemExit` messages otherwise. Authorization: owner approval of first provisioning. Side effects: none until the SQL is piped. Safety: key values appear only in the pipe. Category release-specific. Pinned.

### `scripts/daily-release-config.py`
- Purpose: `workflow` prints the reviewed inactive relay workflow JSON (digest check `a8eaa133...00da` is made by the preflight); `release` prints SQL inserting a `beta.live_release` row from an owner-approved manifest.
- Example: `PYTHONPATH=. python3 -B scripts/daily-release-config.py workflow` or `... release --manifest <approval.json> --revision <revision> --host <daemon-id>`
- Dependencies: `dincharya.daily_live.Approval`, `workflows/m2g-lunar-acceptance.json`. Exit non-zero on validation error. Side effects: none (stdout only). Authorization: the rendered SQL needs owner approval before being applied. Category release-specific. Pinned.

### `scripts/daily-cutover.py`
- Purpose: planned personal cutover (release authorization renewal) and pre-activation journal replacement.
- User: the reviewing operator inside the pinned application container, over the private DB network (`docs/M2_PLANNED_CUTOVER.md`, `docs/M2_JOURNAL_REPLACEMENT.md`).
- Example: `python3 -B scripts/daily-cutover.py <action> --state <dir> --custody <dir> --journal <abs> --tip <dir> --archive <dir> --socket db --revision <revision> --host <daemon-id> [--epoch <uuid>] [--archive-sha <sha>] [--expires <unix>] [--plan-sha <sha>] [--operation <uuid>] [--replacement-sha <sha>] [--stream <uuid>]`
- Actions: `baseline` (prints cutover baseline), `genesis` (creates the segmented journal and tip once; needs `--epoch`), `plan` (needs `--archive-sha`, `--expires`), `prepare`, `prepare-replacement`, `commit`, `finish`, `cancel` (need `--plan-sha`, `--operation`).
- Inputs in custody (names only): `journal.key`, `next-approval.json`, `restore-review.json`, `cutover-plan.json`, `replacement-review.json`, `personal_cutover_reviewer.pgpass`, `personal_cutover_executor.pgpass`. The `--host` must equal a hard-coded approved daemon identity; `PG*` environment variables are refused.
- Outputs: baseline/plan JSON on stdout (redirect to an owner-only file); journal and tip files.
- Exit: 0; on any exception prints `Cutover stopped <ExceptionName> <sqlstate>` and exits 1.
- Authorization: exact plan SHA-256 and operation UUID approved by the owner; STOP must be present (`_stopped`). Side effects: journal and PostgreSQL cutover records (`commit` renews the release authorization). A committed operation cannot be cancelled. Failure handling: STOP stays; `finish` reconciles only an exact committed operation; unconfirmed tip needs manual custody inspection. Category release-specific. Pinned.

### `scripts/m2-personal-preflight.sh`
- Purpose: read-only checks before the attended release: exact clean revision, owner-only operator root with a STOP file, pinned manifest, source-adoption closeout, relay render digest, approved daemon, local images.
- Example: `bash scripts/m2-personal-preflight.sh <revision> <operator-root> <abs-reviewed-python>`
- Exit 0 prints two lines (PASS and PENDING items); any failure non-zero. Starts no containers. Known gap: fails on every M2 revision until the B1 re-adoption record is adopted (`docs/M2_OPERATIONAL_RELEASE.md`, item B1). Category release-specific. Pinned.

### `scripts/rehearse-release-migration.py`
- Purpose: capture, rehearse and apply the 21-file release migration chain (0033, e0034_00..09, e0035_00..09) and produce restore evidence. Subcommands:
  - `capture <db-container-id> <spool-dir> <recipient.pem> <recipient-sha256> <operator-root> [--schema 0032|release] [--migration <migration.json>] [--journal ... --tip ... --journal-custody ...]`: read-only fingerprints, seals an archive with `daily-backup.sh --spool`, writes `<archive>.capture.json` and the legacy `<archive>.rollback-capture.json`.
  - `rehearse <plan.json> <plan-sha256>`: decrypt into a networkless tmpfs PG17 scratch and apply the pinned chain.
  - `migrate <plan.json> <plan-sha256>`: production apply to the parked personal database.
  - `verify-restore <plan.json> <plan-sha256>`: restore the post-migration archive without migrating; writes `restore-verification.json` and `restore-review.json`.
  - `scrub --container <id> --operator-root <dir> --journal <dir> --tip <dir> --journal-custody <dir>`: full journal integrity scrub.
  - `custody ... [--passfile <p>]...`: read-only current-epoch custody verification.
- Inputs: canonical owner-only plan JSON bound to its exact SHA-256 (finite, at most 120 minutes); CMS recovery passphrase on a protected stdin pipe (not a terminal).
- Outputs: private output directory outside the checkout (`migration-progress.json`, `migration.json`, verification records).
- Exit: 0 with a `PASS ...` line; any failure `STOP: ... (<ExceptionName>: <message>)`. SIGTERM/SIGHUP/SIGINT trigger guarded scratch cleanup.
- Authorization: owner-approved plan digest per step; STOP present; no other DB session. Side effects: `migrate` writes the personal database with each file in its own transaction and never retries; others touch only scratch or private files. Failure handling: partial migration procedure in `docs/M2_OPERATIONAL_RELEASE.md`.
- Evidence: `rehearse` E3 (synthetic native); `capture`, `migrate`, `verify-restore`, `custody` first meet real PostgreSQL in the attended sessions (unverified, E4/E5 pending). Category release-specific. Pinned.

### `scripts/restore-rem01-rollback.py`
- Purpose: restore-only run of the pre-0033 rollback evidence into one disposable labelled cluster, calling `rem01_rollback_verify.py` before and after the fence.
- Example: `python3 -B scripts/restore-rem01-rollback.py <plan.json> <plan-sha256>` with passphrase on stdin.
- Outputs: `before.json`, `after.json`, `verified-recovery.json` and an archive-named JSON payload (unsigned); never creates or reads a signing key. Exit 0 on PASS, otherwise `STOP`. Authorization: separate restore-only owner approval. Cleans up only its labelled scratch container. Category release-specific. Pinned.

### `scripts/rem01_rollback_verify.py`
- Purpose: library-and-CLI verifier. Example: `python3 -B scripts/rem01_rollback_verify.py before|after <scratch-container-id> <nonce> <state-dir> <capture.json> <capture-sha256> <archive-root> <archive-sha256> [--before <before.json>]`.
- Reads a labelled scratch cluster in read-only transactions; `--before` is required exactly for `after`. Prints canonical JSON observation. Exit 0 or `STOP: rollback verification failed (<ExceptionName>)`. Never consults the live database. Category release-specific. Pinned.

### `scripts/publish-lunar-inventory.py`
- Purpose: attended publication of the qualified 2027 lunar forecast inventory (60 rules) through the reviewed journaled administration library.
- Example: `python3 -B scripts/publish-lunar-inventory.py <plan.json> <plan-sha256>`; run inside the pinned application image on the internal network with the checkout mounted read-only, `--socket db`.
- Preconditions: host verifies clean checkout and `sha256sum -c docs/daily-release.sha256`; script verifies the manifest digest and every listed file again. Inputs: plan, custody directory (`journal.key`, attestor, lunar reviewer and publisher passfiles), regenerated 2027 bundle.
- Exit: 0 on success; stops fail-closed on a pending publication without marker or an expired unpublished grant (needs owner-reviewed recovery, `scripts/reviewed-grant-abort.py`). Side effects: journal records and database writes (authorization version 1). Category release-specific. Pinned.

### `scripts/reviewed-grant-abort.py`
- Purpose: resolve one owner-reviewed failed lunar grant while parked.
- Example: `python3 -B scripts/reviewed-grant-abort.py --state <dir> --custody <dir> --journal <dir> --tip <dir> --review-sha <sha256>`
- Inputs: canonical `grant-abort-review.json` (exactly fields operation, intent_sha256, expected_tip_sha256, epoch, stream) whose digest equals `--review-sha`; scoped attestor and operator passfiles; refuses `PG*` environment. Output: `PASS exact lunar grant outcome: ...`. Exit 1 with `Grant resolution stopped <ExceptionName>`. Authorization: exact owner review digest; STOP present. Side effects: journal abort record and database `abandon` call. Category release-specific. Pinned.

### `scripts/m2-cms-decrypt.py`
- Purpose: stream-decrypt a CMS recovery archive to stdout. Example: `python3 -B scripts/m2-cms-decrypt.py <ciphertext> <recipient.pem> <key-file> < <passphrase-line>`; output piped to the next stage, never to disk unprotected. Exit `CMS restore refused` on failure. Passphrase: one line on stdin of at most 1024 bytes. Category release-specific. Pinned. Risk High (handles recovery key material).

### `scripts/review-source-adoption.py`
- Purpose: create or verify owner-reviewed source adoption packages. Mutually exclusive modes: `--propose-at <commit>`, `--verify`, `--verify-decisions`, `--verify-m2-closeout`. Reads repository files and `docs/*owner-decisions*.json`; pins the supplemental re-adoption record digest in code. No side effects except stdout. Exit non-zero on mismatch. Category release-specific. Pinned.

### `scripts/regenerate-release-manifest.py`
- Purpose: rebuild `docs/daily-release.sha256`: keeps existing entries in order, recomputes hashes, appends the import closure of the existing Python entries plus `dincharya/daily_live.py` and `dincharya/daily_launcher.py`, the 53 ordered migrations (each verified against its pin) and the M2 completion evidence list.
- Example: `python3 -B scripts/regenerate-release-manifest.py [--check]`. Requires a clean working tree (exits with `working tree is not clean`). Writes `docs/daily-release.sha256` unless `--check`. Exit 0 or a message. Authorization: run only at the final release commit; changing the manifest changes what the launcher accepts. Category release-specific. Not itself pinned (inconsistency noted below).

### `scripts/extract-calendar-evidence.py` and `scripts/extract-independent-calendar.py`
- Purpose: extract or reproduce compact calendar fixtures from separately acquired pinned public PDFs (pypdf pinned at 6.1.1 for the second; the first checks input hashes). Examples: `python3 -B scripts/extract-calendar-evidence.py <public-dir> <output>`; `python3 -B scripts/extract-independent-calendar.py <manifest> <public-dir> <output>`. Inputs are public documents supplied locally; outputs are JSON fixtures. Exit non-zero on a digest or version mismatch. Offline, risk Low. Category release-specific (evidence generation). Pinned.

### `scripts/verify-personal-register.py`
- Purpose: confirm that the bytes of every artifact in `docs/m2b-repository-review.json` and `docs/m2-exit-sources.json` match the owner decisions. No arguments. Exit 0 prints `<register>: N matched`; otherwise a message. Used by `tests/personal_changed_paths.sh`. Read-only. Category release-specific.

### `scripts/check-beta-source-pins.py` and `scripts/check-safe-source.py`
- `check-beta-source-pins.py [--root .] [--manifest docs/beta-source-pins.json]`: offline Git-blob verification of an inert inventory (requires `launch_authorized: false`). Read-only. Not a deployment gate.
- `check-safe-source.py <file>...`: scans only named text source files for secret-like content, rejects paths outside the project or on a block list, prints only the input index on failure. Exit 1 if any rejected. Both low risk, review-time routine tools, not pinned.

## Disposable and test scripts (current)

Common conventions for the runners below: they require the exact clean revision (`REV`) and local immutable images by ID, use `docker run --pull never --network none --tmpfs` labelled fixtures, generate random throwaway secrets, snapshot and compare the Docker inventory before and after, remove only their own labelled containers, and exit non-zero on any difference. Docker use requires separate owner authorization; they never touch the personal database or custody.

### `tests/run_offline_gates.py`
- Purpose: authoritative offline gate; runs `unittest` discovery over `tests` and `tests/panchang` and fails on zero tests. Example: `python3 -B tests/run_offline_gates.py [set_dir ...]`. Optional `DINCHARYA_PUBLIC_DE440S` enables kernel-gated tests. Exit 0 only if all sets pass. No services. Category routine, Risk Low.

### `tests/daily_feedback_delta.sh`, `tests/daily_gate_delta.sh`, `tests/daily_sql_delta.sh`
- Focused delta runners for the daily release (feedback candidate, release gate with a fresh fixture epoch, SQL-only). Inputs: `REV` (required), local PG and application image IDs, pinned manifests. Pinned: first two. Category test-only. `tests/daily_sdk_delta.py` and `tests/supervised_daily_delta.py` are their in-container companions.

### `tests/personal_changed_paths.sh`, `tests/run_supervised_daily.sh`, `tests/personal_migration_diagnostic.sh`
- Verify `docs/personal-candidate.sha256` / `docs/supervised-daily.sha256`, run `scripts/verify-personal-register.py`, then run migration and supervised-process checks on fresh fixtures. `personal_migration_diagnostic.sh` is sourced (not run) and reports only SQLSTATE and line numbers. Category test-only.

### `tests/native_fresh_recovery.sh`, `tests/native_recovery_receipt.sh` (pinned) and `tests/native_*.py`
- Two networkless PG17 clusters for fresh-recovery and restored-receipt acceptance; Python runners for planned cutover, journal replacement, calendar publication, operational checkpoint and daily relay (`tests/native_planned_cutover.py`, `native_journal_replacement.py`, `native_calendar_publication.py`, `native_operational_checkpoint.py`, `native_daily_relay.py`, `native_recovery_receipt.py`). Synthetic data only; E3 when their native reports exist. Category test-only; all of these are pinned.

### `tests/integration/release_rehearsal_native.py`, `m2_completion_native.py`, `rem01_confirmation_native.py`
- Pinned native runners. `release_rehearsal_native.py` needs `M2R_DRY_RUN=1` and Docker authorization (it is step A0 of the release plan) and runs `rehearse` on a synthetic schema-0032 database. `m2_completion_native.py` uses `M2C_RELEASE_CHAIN=1` / `M2C_UPGRADE=1`. `rem01_confirmation_native.py` uses `REM01_SCHEMA`, `REM01_BASELINE_SOURCE`. Category test-only (release-evidence).

### `tests/integration/attended_delta.sh`, `beta_native.sh`, `operator_path.sh`, `receipt_candidate.sh`, `connect_boundary.sh`
- Disposable PG17/app/n8n fixtures for attended-delta, beta native, operator path, receipt candidate and namespace connect-boundary checks (the last runs in ephemeral Linux network namespaces and checks `docs/attended-connect.sha256`). Inputs `REV`, `PG`, `APP` (and `N8N`). Category test-only.

### `tests/integration/*.py` runners (programs, not `test_*.py`)
- `runner.py`, `application_runner.py`, `focused_application_runner.py`: approval-gated migration/SQL-case runners for the isolated test DB (`database/migrations/**`, `tests/sql/**`); helpers `adversarial_checks.py`, `legacy_boundary_checks.py`, `lunar_checks.py`, `reconciliation_checks.py`, `recovery_checks.py` are imported, not run.
- `m2g_*` (`m2g_runner.py`, `m2g_server.py`, `m2g_bot.py`, `m2g_relay.py`, `m2g_live_prepare.py`, `m2g_live_server.py`): simulated-Telegram acceptance; the `live_*` pair needs two approval flags.
- `m2h_*` (cycles 4 to 7, baselines, private acceptance, operations): milestone cycle harnesses.
- `beta_focused.py`, `beta_relay_journey.py`, `synthetic_e2e_runner.py`, `e2e_worker.py`, `attended_delta.py`, `attended_delta_timing.py`, `operator_path.py`: disposable-stack runners.
- `*.js` files are mock services and API client tests for the 2C stack (`compose.json`).
All test-only. Pinned: the three runners above (daily-release), and `attended_delta.py/.sh`, `attended_delta_timing.py`, `operator_path.py/.sh`, `connect_boundary.sh` (attended manifests `docs/attended-*.sha256`, which no launcher reads; still do not edit them). Anything labelled "private Telegram" (`m2h_private_telegram.py`) is owner-only and would send live messages: never run without the owner.

### `tests/experimental_stage1/**` and `tests/experimental_unified/**` shell runners
- `native/run_stage1.sh` (Stage 1 synthetic runner, owner must authorize exact revision and digests), `contract/concurrency/run_two_session.sh`, `experimental_unified/run_native.sh`, `run_paired_race.sh`, `archive_roundtrip.sh`, `attended_launch.sh` (`--preflight`, `--rem01-only`, default bounded native attempt). Disposable PG17 only; E3 evidence is the unified 972/972 and native attempt 3 at `8cdd161`. Category test-only. Unpinned (their inputs are pinned).

### Benchmarks, inventories and rehearsals (`tests/*.py`)
`tests/benchmark_*.py`, `cloud_benchmark.py`, `cloud_lunar_qualification.py`, `cal004a_rehearsal.py`, `cal004b_inventory.py`, `cal005a_*.py`, `cal006_inventory.py`, `cal007_anniversary.py`, `calendar_publication_inventory.py`, `ekadashi_policy_rehearsal.py`, `lunar_*rehearsal.py`, `m2_*calendar*.py`, `release_2b_astronomy.py`, `acer_lid_observe.py`: generate or check evidence JSON and timing; most are pinned. The `cloud_*` ones call a model provider and need owner approval and synthetic-only inputs. Category test-only (evidence).

### `database/migrate.py`
Library with no CLI: `render_migrations(paths)` renders a checksummed transactional psql script; supports only the isolated test DB; never connects. Test-only, Low.

### `database/experimental/stage1/archive_lifecycle/run_lifecycle.sh`
Header: "EXPERIMENTAL / NOT EXECUTED / NON-AUTHORITATIVE; bash -n only". Provisions `rh_disposable_*` PG17 databases, applies pins 0001..0033 and e0034 to the source, dumps, restores by section, validates before and after the fence and removes everything. Environment per `CONTRACT_ENV.md`. Test-only, Medium.

### `database/experimental/stage1/migration/check_overlaps.py`
`python3 -I check_overlaps.py [directory]`: text-only check for duplicate object definitions across e0034 files. Exit 0 only with zero duplicates and a matching manifest. Test-only, Low.

## Superseded or closed-cycle scripts (retained for now, see removal section)

### `scripts/laptop_beta.sh`
- Purpose: attended laptop-beta fixture: `stage | check | start | stop | cleanup <abs-state-dir>`. Requires `REV`, clean checkout, approved daemon, owner-only state directory; staging leaves STOP present and no bot key. Pinned only by `docs/laptop-beta.sha256`. Uses images from `dincharya.attended_runtime`. Risk Medium. Category obsolete candidate.

### `scripts/operations/prepare.py`, `approve.py`, `start.sh`, `stop.sh`, `session.py`
- Owner-local wrappers: `prepare` writes the owner manifest into a synthetic stage and prints its SHA-256; `approve --owner-approved-digest <sha>` exclusively creates the approval record; `start`/`stop` hand over to `laptop_beta.sh`. Run as modules from the checkout: `python3 -B -m scripts.operations.prepare <state> --input <private-json>`. Require profile `laptop-beta`. All errors collapse to `Private session check failed (<ExceptionName>)`. Tests: `tests/test_session_operations.py`.

### `scripts/attended_operator_host.py`, `scripts/attended_net_policy.py`
- `attended_operator_host.py <manifest> <digest> <container>... [--profile hardened|laptop-beta]`: preflight of a parked attended topology (bridges, peers, images, wheel). `attended_net_policy.py <app|db|relay|gateway> <pin>`: renders or verifies namespace-local nft egress rules (uses `nsenter`, needs root privileges). Pinned by `docs/attended-connect.sha256` and `docs/attended-operator.sha256` (`attended_operator_host.py` also by `docs/laptop-beta.sha256`); not in `daily-release.sha256`.

### `scripts/personal-archive.sh` and `scripts/supervise-personal-recording.sh`
- `personal-archive.sh seal <id> <nonce> <dest> <cert> <pin>` or `restore <id> <nonce> <archive> <digest> <cert> <key>`: networkless fixture containers only (label nonce must match). `supervise-personal-recording.sh --recorded-root <abs-dir>`: reads a recorded transcript from a pipe and supervises `dincharya.personal_service --recorded` until `STOP`. Used by the personal-candidate test runners. Test-only.

### Source-synchronization scripts
`scripts/capture-baseline.sh` (needs `BASELINE_BACKUP_ROOT`, optional `BASELINE_APP_DB`, `BASELINE_MIN_FREE_GB`; captures a baseline of an application database), `export-scheduler-source.sh` (administrator only; needs `SCHEDULER_SOURCE_ROOT`; disposable offline container copy of the n8n scheduler source), `plan-version-extraction.py` (`plan`, `check`, `check-archive` subcommands), `analyze-extracted-workflows.py`, `prepare-workflows.py`, `review-scheduler-source.py`, `review-workflow-security.py`, `validate-source.py` (argparse options `--bundle --private-metadata --private-root`, etc.). They read or write only explicitly named private directories and never execute SQL or workflow code; shared library `scripts/source_sync.py`. Documented in `docs/source-synchronization.md`, `docs/administrator-extraction.md`, `docs/baseline-capture.md`, `docs/extracted-workflow-analysis.md`, `docs/workflow-adapters.md`. Category obsolete candidate.

### `scripts/prepare-acceptance-secrets.py`
Interactive: prompts (no echo) for a test bot token and numeric owner ID and writes `credentials.json` into a new temp directory. No arguments. Refuses non-TTY. Risk Medium because it stores credentials in a temporary directory.

### `telegram-gateway/gateway.py`
`python gateway.py` (no arguments): reads `.env` via `dotenv`, needs `TELEGRAM_BOT_TOKEN` and `TELEGRAM_ALLOWED_USER_ID`, optional `N8N_WEBHOOK_URL`, `DINCHARYA_REMINDER_DSN`; owner-only private-chat polling. Gated modes: `--acceptance` (reads explicit config, clears `PG*` env), `--lunar-acceptance CONFIG --live-approved`, `--lunar-development CONFIG --telegram-approved`. Network: Telegram. Not the release operator. Category obsolete candidate (High if run live).

### `staging/laptop/*`
Harness for Stage 1 and Stage 2 laptop staging (all synthetic and disposable). Entry points:
- `host.ps1 -Mode Power|Supervise|Observe|Ollama [-Distro -Checkout -Python -Revision -Daemon]`: Windows-side power diagnostics (`powercfg`), supervision, observation, local Ollama latency probe.
- `control.py prepare|initialize|start|status|stop|fence|backup --daemon <id> --revision <sha>`: disposable Linux staging controller.
- `physical.py <phase|inspect|stop|status|open>`: attended Stage 2 phase driver (never reboots Windows). `physical_restore.py`, `recovery_only.py run|status|inspect|stop`, `run_recovery_only.sh`, `run_complete.sh`, `complete.py`, `recheck.py`, `journey.py`, `observer.py <ssh-alias> [--samples N]`, `restore.py` (ephemeral networkless PG17 verification), `service.py` (internal synthetic services), plus libraries `project.py`, `confirmation.py`, `recovery_checks.py`, `Imagefile`.
Runners require `REV`, `PY`, `KERNEL` and refuse conflicting `DOCKER_*`/`COMPOSE_*` environment. None are pinned. Results are recorded in `docs/LAPTOP_STAGE1_*`, `docs/LAPTOP_STAGE2_*`.

### `database/experimental/stage1/recovery/daily-restore.experimental.sh`
Experimental copy of `scripts/daily-restore.sh` at base `8e12b24` with an e0034 validator hook. Needs `RESTORE_EXPERIMENTAL_ALLOW=disposable-only` and `EXP_TARGET_DB` matching `rh_disposable_*`; refuses names that look real. Changes listed in `DIFF_FROM_ORIGINAL.md` with `original.diff`.

### `prototypes/conflict_override_stage1/run_prototype.sh`
Starts one disposable networkless PG17, loads `schema.sql`, runs `tests/*.sql` and removes only what it created. Refuses (exit 64) unless `ALLOW_EXECUTE=1`; also needs `EVIDENCE_DIR`, `EXPECT_REV`, `EXPECT_RUNNER_SHA`, `EXPECT_TREE_SHA`; hard 600 second limit; exit 65 on any refusal. Helpers `tests_runner/inspect_lib.sh` and `check_inspection.sh` (stubbed `docker`).

## Obsolete, superseded and duplicate candidates

Nothing is recommended for removal while the release is unaccepted if it is pinned in `docs/daily-release.sha256` or another manifest. Every script in the first half of the summary table (everything marked "yes" under Pinned) is retained. The candidates below are unpinned; all recommendations take effect only after owner acceptance of the M2 release and a separate approved cleanup PR.

| Candidate | Evidence | Recommendation |
| --- | --- | --- |
| `scripts/laptop_beta.sh`, `scripts/operations/*`, `scripts/attended_operator_host.py`, `scripts/attended_net_policy.py` | Serve the "laptop-beta" attended profile (synthetic stage, `profile == laptop-beta` check in `session.py`); the release launches through `scripts/daily-host.sh` instead. `scripts/laptop_beta.sh`, `attended_operator_host.py` (laptop-beta) and `attended_net_policy.py` (attended-connect, attended-operator) are pinned by those non-release manifests, so those three stay until the owner retires them. `scripts/operations/approve.py` is referenced by no other file. | Keep `laptop_beta.sh`, `attended_operator_host.py` and `attended_net_policy.py` while their manifests exist. Move `scripts/operations/*` to history after owner confirms the laptop-beta profile is closed. |
| `scripts/prepare-acceptance-secrets.py` | Referenced only by `docs/WSL2_REMINDER_ACCEPTANCE.md`; writes credentials into a temp directory; belongs to the closed WSL2 reminder acceptance (`docs/WSL2_REMINDER_ACCEPTANCE_RESULTS.md`). | Remove after acceptance; the safer pattern is custody-directory key files. |
| Source-synchronization scripts (`capture-baseline.sh`, `export-scheduler-source.sh`, `plan-version-extraction.py`, `analyze-extracted-workflows.py`, `prepare-workflows.py`, `review-scheduler-source.py`, `review-workflow-security.py`, `validate-source.py`, libraries) | One closed cycle documented by `docs/source-synchronization.md` and related files; not referenced by any manifest or release script; `database/baseline/README.md` says no baseline is stored. Covered by `tests/test_source_sync.py`, `test_extraction_plan.py` and others. | Archive to history after acceptance; remove tests together. `check-safe-source.py` is general-purpose and should stay. |
| `staging/laptop/*` | Closed Stage 1 and Stage 2 laptop results (`docs/LAPTOP_STAGE1_RESULTS.md`, `docs/LAPTOP_STAGE2_RESULTS.md`); no manifest pins it; only tests and docs reference it. `staging/laptop/Imagefile` copies release code only for synthetic staging. | Archive after acceptance. |
| `prototypes/conflict_override_stage1/` | Prototype header says unexecuted; superseded by pinned `e0034`/`e0035` migrations and `tests/experimental_*` suites. | Archive after acceptance. |
| `database/experimental/stage1/recovery/daily-restore.experimental.sh` (+ `original.diff`) | Experimental copy of `scripts/daily-restore.sh`, "NOT EXECUTED"; the validator it relies on (`e0034_00`) is pinned but the script is not. | Keep until e0034 is accepted, then remove. Do not edit `scripts/daily-restore.sh` (pinned). |
| `tests/integration/m2h_*`, `m2g_*`, `runner.py`, `application_runner.py`, `focused_application_runner.py` | Per-cycle harnesses of closed milestone cycles (`docs/M2H_CYCLE*.md`, `docs/M2G_TELEGRAM_*`); target the legacy `database/migrations` stack; none pinned. | Archive with their cycle reports after acceptance. |
| `telegram-gateway/` | Original gateway; the release operator is `dincharya/daily_launcher.py`. Not in any manifest. | Decide with FS-01 documentation; keep until then. |
| `tests/compose.test.yaml`, `tests/gateway/README.md`, `tests/workflows/README.md` | `tests/README.md` calls the Compose file "future scaffolding, not executed" and the others are stubs. | Remove with the 2C scaffold. |
| `scripts/daily-login.ps1` vs `staging/laptop/host.ps1` | Different jobs; no duplicate. | Keep both until retirement above. |
| Duplicates | `scripts/daily-restore.sh` and `scripts/personal-archive.sh restore` share restore logic (the latter has a smaller role list and no `personal_backup` role). | Not safe to merge before acceptance; record only. |

## Open inconsistencies

1. `docs/M2_OPERATIONAL_RELEASE.md` item B1: `scripts/m2-personal-preflight.sh` fails on every M2 revision until the supplemental re-adoption record is adopted.
2. `scripts/regenerate-release-manifest.py` is not itself listed in `docs/daily-release.sha256`, although the manifest pins the other release commands and the tool defines the manifest.
3. `scripts/daily-login.ps1` calls `daily-host.sh` with revision and env file only (no mode or custody digest), while the attended procedure (`docs/M2_ATTENDED_RELEASE.md` step 8) uses the custody form. How login-start and custody interact is not stated.
4. `scripts/daily-restore.sh` covers tmpfs verification only; persistent recovery is described as "the existing production recovery path" in `docs/M2_OPERATIONAL_RELEASE.md` without naming a script.
5. Several test runners are pinned although they are test-only (for example `tests/acer_lid_observe.py`); the reason is that they are listed explicitly in the manifest and are evidence artifacts. Their removal would break `sha256sum -c`.
6. Argument shapes for the unpinned experimental/test runners (`run_stage1.sh`, `attended_launch.sh`, the `m2h_*` harnesses) were read from headers only, not in full; details marked above as "environment per documentation" are unverified.
7. The `daily-release.sha256` manifest of 320 entries includes tests; "pinned" for tests therefore means "must not change before release acceptance", not "runs at launch".
