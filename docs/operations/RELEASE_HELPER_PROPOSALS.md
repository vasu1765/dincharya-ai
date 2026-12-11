# Release helper proposals

Purpose: identify reusable local release-session helpers implied by the approved operational procedure and propose sanitized, repository-safe versions. Design only: no code is proposed for commit by this document (E0 Design).

Sources: `docs/M2_OPERATIONAL_RELEASE.md`, `docs/M2_ATTENDED_RELEASE.md`, `docs/M2_PLANNED_CUTOVER.md`, `docs/M2_JOURNAL_REPLACEMENT.md`; scripts listed in [SCRIPT_REFERENCE](SCRIPT_REFERENCE.md); layout in [REPOSITORY_INVENTORY](../governance/REPOSITORY_INVENTORY.md).

## Scope and ground rules

- The repository docs describe the procedure but not the operator's local helper scripts. What lives "only in the local operator session" below is inferred from what the docs require the operator to do by hand (for example "inspect", "record", "owner reviews", "places in custody"); no local file was inspected.
- DPAPI (Windows Data Protection API) appears nowhere in the repository (`git grep -i dpapi` is empty). DPAPI-based recovery therefore exists only in the local session. It is proposed here as a host-specific design, not a portable feature.
- Every proposal inherits these constraints: fail closed; no secret values in arguments, environment, logs or output; owner-only (0700 directory, 0600 file, non-symlink) custody; exact-digest owner approval for anything that writes; STOP stays until the owner removes it at the activation checkpoint; helpers never sign, approve or authorize on the owner's behalf.
- Adoption of any helper that is pinned in `docs/daily-release.sha256` changes the manifest. Adding files before release acceptance requires owner approval and a regenerated manifest (`scripts/regenerate-release-manifest.py`).
- Proposed names use a `scripts/release/` prefix. Exit codes shared by all proposals: 0 pass, 1 check failed (fail closed), 2 usage or malformed input, 3 refused by a safety constraint (for example STOP absent, wrong host), 4 interrupted with scratch cleanup done.

## Summary

| # | Helper | Exists in repo now | Local-only now | Evidence |
| --- | --- | --- | --- | --- |
| 1 | Fail-closed environment check | partly | host/power/daemon snapshots | E0 |
| 2 | Canonical plan generation | partly | plan authoring | E0 |
| 3 | Credential verification | metadata checks only | passfile and key provisioning checks | E0 |
| 4 | DPAPI-based recovery | no | all of it | E0 |
| 5 | Restore verification orchestration | mostly | sequencing and evidence packaging | E0 |
| 6 | Release approval checkpoints | partly | the checklist itself | E0 |
| 7 | Cold-volume backup verification | partly | volume inspection | E0 |
| 8 | Activation | yes | pre-launch assembly | E0 |

## 1. Fail-closed environment check

- Exists now: `scripts/m2-personal-preflight.sh` (clean revision, 0700 operator root with STOP, manifest check, relay render digest, daemon and image checks); the checks embedded at the top of `scripts/daily-host.sh`, `scripts/daily-backup.sh`, `scripts/laptop_beta.sh`; `scripts/rehearse-release-migration.py custody`.
- Local only: snapshot of container metadata and Docker inventory; no-backup-job and no-application-container checks; Windows power scheme and lid/sleep inspection (docs `M2_ATTENDED_RELEASE.md` step 1; `staging/laptop/host.ps1 -Mode Power` is a closed-cycle analogue).
- Interface: `scripts/release/check-environment.sh --revision <rev> --operator-root <dir> --phase preflight|parked|activation [--snapshot-out <private-file>]`. Read-only. Exit codes as shared; prints one PASS/FAIL line per check, never paths of secrets.
- Safety: refuses to start any container; compares inventory before/after only when asked; hard-coded host identity stays in one reviewed constant, never on the command line.
- Never commit: host identity values of a real deployment other than the already pinned constants, snapshots, inventory dumps.
- Authorization: owner approval of the new file and its manifest entry; running it needs none beyond the attended session.

## 2. Canonical plan generation

- Exists now: `plan_bytes` in `dincharya/planned_cutover.py` (cutover plan); canonical JSON in `dincharya/authority_journal.py: canonical`; the plan readers in `scripts/rehearse-release-migration.py`, `scripts/restore-rem01-rollback.py`, `scripts/publish-lunar-inventory.py` that only consume plans.
- Local only: authoring of the rehearsal, migrate, verify-restore, restore-only and publication plans (fields such as revision, host, container ID, window, scope, output path) and computing each SHA-256 for owner approval.
- Interface: `scripts/release/make-plan.py <scope> --revision <rev> --window-minutes <n> --field name=value ... --out <private-file>` printing only the SHA-256. Scopes are the literal ones used by the consumers (for example `schema-0032 migration rehearsal`, `personal release migration`). Refuses windows over 120 minutes, outputs inside the checkout, existing files; output 0600 canonical bytes.
- Safety: unknown fields rejected; schema per scope is imported from the consumers, not duplicated; the plan never contains keys or passphrases.
- Never commit: generated plans, container IDs of the real deployment, approved digests.
- Authorization: owner review of plan schemas; each generated plan still needs exact-digest owner approval in the session.

## 3. Credential verification

- Exists now: metadata-only checks: `custody` subcommand of `scripts/rehearse-release-migration.py` (passfiles inspected with `lstat`, owner-only, single link), `private_bytes` in `dincharya/operational_custody.py`, `scripts/daily-role-setup.py` key-file checks, `scripts/daily-host.sh` custody mount checks.
- Local only: confirming that each scoped login (gateway, worker, attestor, operator, backup, observer, reviewer, executor, lunar reviewer and publisher) exists with the right memberships and can connect; checking recipient certificate pins.
- Interface: `scripts/release/verify-credentials.py --custody <dir> --manifest <role-manifest.json> [--connect]`. Default mode is metadata only (type, owner, mode, size, link count, SHA-256 of a public certificate). `--connect` opens one scoped read-only connection per role through libpq passfiles and runs `SELECT current_user`; refuses when any `PG*` environment variable is set.
- Safety: never prints, hashes or logs passfile or key contents; the role manifest lists role names and expected memberships only.
- Never commit: passfiles, key files, role passwords, any output naming real hosts or users.
- Authorization: owner approval for `--connect` use against the personal database (it opens sessions on a parked database).

## 4. DPAPI-based recovery (host-specific, design only)

- Exists now: nothing. Recovery in the repo is CMS (recipient certificate and recovery private key with passphrase on stdin): `scripts/daily-restore.sh`, `scripts/m2-cms-decrypt.py`, `dincharya/cms_restore.py`.
- Local only: a Windows-host mechanism, described only by the coordinator, that uses DPAPI to protect recovery material at rest for the operator account.
- Proposal: a Windows-only helper pair `scripts/release/windows/dpapi-seal.ps1` and `dpapi-unseal.ps1`, host-specific and optional, never required by Linux scripts. `seal` reads a secret from a secure prompt (never an argument) and writes a user-scope-protected blob to an owner-only path outside the repository; `unseal` writes the secret to a named pipe or standard input of the consumer (for example `m2-cms-decrypt.py`), never to a file or the console. Exit codes: 0, 1 (cannot unprotect, wrong account or machine), 2, 3.
- Safety: DPAPI blobs are tied to the Windows user (and machine for machine scope), so they do not survive profile loss or host replacement; they must not be the only recovery path. The CMS recovery key and passphrase custody in `docs/M2_ATTENDED_RELEASE.md` remains authoritative; keep the Ed25519 rollback signing key out of DPAPI-unsealed processes ("restore, backup and runtime processes never receive that private key").
- Never commit: sealed blobs, entropy values, account names, machine names, any plaintext of the secret.
- Authorization: a separate owner decision (security design review) before any adoption; not covered by existing approvals.

## 5. Restore verification orchestration

- Exists now: `scripts/rehearse-release-migration.py capture|rehearse|verify-restore`, `scripts/restore-rem01-rollback.py`, `scripts/rem01_rollback_verify.py`, `scripts/daily-restore.sh`, `tests/integration/release_rehearsal_native.py` (synthetic dry run A0).
- Local only: ordering of A0 to A4 and B-stages, hash re-checks of `before.json`, `after.json`, `verified-recovery.json`, hand-off to the owner for signing and the review of `restore-verification.json`.
- Interface: `scripts/release/run-restore-verification.sh --phase A|B5 --plans-dir <private-dir>`: executes only the existing commands in the documented order, each with its own owner-approved plan digest read from a checklist file, passphrase passed through stdin once per step; stops at the first non-zero exit; prints the artifact SHA-256 list.
- Safety: no signing; no persistent database writes (migrate is not part of it); an attempt counter enforces the "A0 at most two, A3/A4 one" limits recorded in the docs.
- Never commit: capture files, ciphertext, restore outputs, signed payloads.
- Authorization: owner approval per step exactly as today; new orchestration file needs adoption approval.

## 6. Release approval checkpoints

- Exists now: owner-approved plan SHA-256 binding in every consumer; `approval.json` and `launch.json` checks in `scripts/daily-host.sh`; `scripts/operations/session.py` (laptop-beta, closed profile) shows an approve-by-digest pattern with exclusive record creation.
- Local only: the running checklist (approval package items 1 to 4), recording which digest was approved when, STOP removal timing.
- Interface: `scripts/release/checkpoint.py record|verify --checklist <private-file> --step <id> --digest <sha256>`: `record` appends an owner-typed approval (digest plus UTC time) exclusively; `verify` exits 0 only if the step's digest matches the artifact now on disk and the step order was respected.
- Safety: it records, never decides; approval text must be typed by the owner; no network; append-only file 0600.
- Never commit: checklist files and approval records (they bind real revision, host and digests).
- Authorization: owner approval of the format; each recorded approval is the owner's own act.

## 7. Cold-volume backup verification

- Exists now: `scripts/daily-backup.sh`, `scripts/daily-restore.sh`, `scripts/daily-retention.py`, `scripts/daily-drive-upload.py` (read-back), `scripts/rehearse-release-migration.py` (archive digest bound to capture). The docs refer to preserving the original relay volume and the persistent database volume; no script inspects volumes at rest.
- Local only: inspecting the stopped ("cold") database and relay volumes and mounts, confirming the preserved original volume is untouched, confirming the encrypted archive digest against an independently retained value.
- Interface: `scripts/release/verify-cold-volumes.sh --db-container <id> --relay-container <id> --expect-volumes <names-file> --archive <file.cms> --archive-sha256 <hex>`. Uses `docker inspect` only; requires both containers stopped; confirms volume names and mount targets, no published ports, and recomputes the archive digest.
- Safety: no `docker volume` mutation; no container start; reads no volume contents.
- Never commit: real volume or container identifiers, archive digests of the deployment.
- Authorization: owner approval to adopt; none to run (read-only metadata).

## 8. Activation

- Exists now: `scripts/daily-host.sh` (pinned; verified launch with custody digest), `scripts/daily-login.ps1`, `scripts/daily-release-config.py release`, `ops/daily-custody.yaml`, `dincharya/daily_live.py` gate.
- Local only: assembling `approval.json` and canonical `launch.json`, computing the custody SHA-256, relay promotion steps (replacement volume and recreate), STOP removal.
- Interface: `scripts/release/prepare-activation.py --operator-root <dir> --custody <dir> --revision <rev> --window <start>,<end>` writes canonical `launch.json` (0600) and prints its SHA-256; it never removes STOP and never starts a container.
- Safety: refuses an expired or over-long window; requires the checkpoint helper to report all prior steps verified; launch itself stays `scripts/daily-host.sh`.
- Never commit: `approval.json`, `launch.json`, relay environment of a real deployment, bot tokens.
- Authorization: the activation window, approval and custody digests are owner-authorized per release; adoption of the helper is a separate approval.

## What must never be committed (all helpers)

Passphrases, recovery and journal keys, passfiles, bot tokens, DPAPI blobs, Telegram IDs, real host, daemon or container identifiers, generated plans and approvals, capture and ciphertext files, evidence outputs, local paths.

## Open inconsistencies

1. The local-only contents are inferred from procedure text, not from inspected files; actual local helpers may differ.
2. The brief names a "cold-volume" check and "credential verification"; the repo docs describe the underlying checks but use neither term.
3. The documented custody directory fields differ between `docs/M2_OPERATIONAL_RELEASE.md` (publication custody set) and `docs/OPS003_LOCAL_CHECKPOINTS.md` (launch custody reference); a role manifest would need one reconciled list.
4. `docs/M2_ATTENDED_RELEASE.md` allows the owner alone to attest restore evidence; it does not say whether a helper may format the evidence for signing.
