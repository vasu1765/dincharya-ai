# Release procedure

Purpose: the currently approved route for releasing the M2 build to the owner's personal production database, condensed into operator steps with approval checkpoints, required evidence and abort criteria.

Sources: `docs/M2_OPERATIONAL_RELEASE.md` (Phase A rehearsal, Phase B attended release), `docs/M2_ATTENDED_RELEASE.md` (checklist, STOP, rollback, sole-owner decision, restore verification), `docs/m2-release-readoption.json`, `docs/M2_PLANNED_CUTOVER.md`, `docs/M2_CALENDAR_PUBLICATION_FIX.md`, and the release runner `scripts/rehearse-release-migration.py` plus `scripts/publish-lunar-inventory.py`, `scripts/daily-cutover.py`, `scripts/m2-personal-preflight.sh`, `scripts/daily-host.sh`. Git history at the base commit `b7bc839`: runner added `3866abb`; corrected `c59b60e`, `991fdb9`; rollback capture, `migrate`, `custody` `c9fa8e3`; release capture and `verify-restore` `68d9c5d`; lunar publication command `ad3077c`; review remediation `ed41967`, `bbc25de`; re-adoption adopted `05fbb93` (pins `551035b`); publication bound to manifest `5943212`; `scrub` subcommand `a950e38`; parked-container label fix `e193428`. Script details: [SCRIPT_REFERENCE.md](SCRIPT_REFERENCE.md). Failures: [TROUBLESHOOTING.md](TROUBLESHOOTING.md). Maintenance: [MAINTENANCE_AND_RECOVERY.md](MAINTENANCE_AND_RECOVERY.md).

## 0. Status and evidence

| Item | State | Level |
| --- | --- | --- |
| Executable runtime (accepted revision recorded as `1027820`, PR #40) | Natively verified on synthetic data; unified conflict override 972/972 (native attempt 3, `8cdd161`) | E3 |
| `rehearse` | Ran on real PostgreSQL only with synthetic data (A0, `tests/integration/release_rehearsal_native.py`) | E3 |
| `capture`, A4 legacy restore, `migrate`, `verify-restore`, `custody`, `scrub`, `publish-lunar-inventory.py` | Offline tests with fakes (`tests/test_release_rehearsal.py`, `tests/test_publish_lunar_inventory.py`); first contact with real PostgreSQL is in the attended sessions | E1/E2 |
| Phase A on the owner's actual data | `docs/M2_OPERATIONAL_RELEASE.md` records "prepared, awaiting owner authorization". Whether it has run is **not recorded in the repository** | unverified (E4 not evidenced) |
| Phase B, live Telegram acceptance, seven-day observation | Not recorded | none (E5 not reached) |

The release is attended, finite and owner-authorized at every real action. Nothing in this document authorizes any action.

## 1. Who authorizes what

| Authority | Scope |
| --- | --- |
| The owner (sole human approver of the live rollout; `docs/M2_ATTENDED_RELEASE.md`, "Sole-owner live rollout decision") | Every real action: A0, Phase A session, each plan SHA-256, rollback signature, migration, restore verification, cutover, publication, relay promotion, activation window and digests, removal of `STOP`. Authorization is fresh, exact (revision, digests, finite window, scope) and expires. A missing, mismatched or expired binding means stay at `STOP` and obtain new authorization |
| Emergency `STOP` | Anyone with the operator directory may recreate it at any time; it never waits for authorization |
| AI and automated engineering review | Engineering evidence only; never authorizes a live action |
| Recovery custodian (owner role) | Supplies the CMS recovery passphrase on a pipe, once per run; never in argv, environment or logs |
| Single-owner restore verification | The owner alone reviews and signs the restore evidence (no second person). Applies to the restore review only; cutover, publication, recovery activation and startup keep their own steps |
| Technical attestations (journal attestor, lunar reviewer, lunar publisher, cutover reviewer and executor) | Separate scoped database identities and passfiles, kept separate from the owner's decision |

Owner-specific approval material (approval packets, digests, keys, passphrases) stays outside Git and is not described here.

## 2. Preconditions (before any session)

1. A clean checkout at the release revision `R` (40-hex). Regenerate `docs/daily-release.sha256` with `scripts/regenerate-release-manifest.py` if any pinned file changed, and commit it.
2. Source disposition: the four re-adopted runtime files are recorded in `docs/m2-release-readoption.json` (version 1: `historical_panchang.py`, `lunar_development.py`, `recurring.py`, `recurring_intent.py`; review PR #40) and adopted at `05fbb93`. `scripts/m2-personal-preflight.sh` runs `scripts/review-source-adoption.py --verify-m2-closeout` and fails on any drift.
3. `STOP` present (mode 0600, inside a 0700 operator directory); no application container; no backup job running; the personal database container is the pinned PG17 image in project `dincharya-personal`; the Docker daemon ID equals the pin; protected-container metadata and Docker inventory snapshots recorded.
4. Host power and storage reviewed read-only (AC, lid, sleep); any change needs separate authorization.

Run: `bash scripts/m2-personal-preflight.sh "$R" "$OPERATOR_ROOT" "$REVIEWED_PYTHON"` (read-only; starts nothing; prints PASS for source, relay render digest `a8eaa133...00da`, daemon, images and `STOP`, and lists what remains attended).

## 3. Route overview

```mermaid
flowchart TD
  P[Preflight] --> A0[A0 synthetic dry run]
  A0 --> A1[A1 capture]
  A1 --> A2[A2 two plans approved]
  A2 --> A3[A3 rehearse]
  A3 --> A4[A4 legacy restore verify]
  A4 --> B1[B1 preflight and custody]
  B1 --> B3[Sign A4 payload]
  B3 --> B4[B4 migrate]
  B4 --> B5[B5 capture release + verify-restore]
  B5 --> B6[B6 cutover renewal]
  B6 --> B7[B7 forecast publication]
  B7 --> B8[B8 relay promotion]
  B8 --> B9[B9 activation and live acceptance]
```

All runner plans are canonical JSON, owner-only (0600 in a 0700 directory), finite (at most 120 minutes), and bound by the owner to their exact SHA-256 in the same session. The output directory must be new, outside the checkout.

## 4. Phase A: rehearsal (one attended session, at most 120 minutes)

The personal database is only read. Nothing needs rolling back.

| Step | Command (runner = `scripts/rehearse-release-migration.py`) | Owner checkpoint | Required evidence |
| --- | --- | --- | --- |
| A0 | `M2R_DRY_RUN=1 python3 -B -m unittest tests/integration/release_rehearsal_native.py` | Approve a disposable-Docker-only run (at most two attempts, one 60-minute window) | Pass on a synthetic populated schema-0032 database sealed to a throwaway key |
| A1 | `capture <db-id> <new-spool> <recipient.pem> <pem-sha256> <operator-root> --schema 0032 --journal <j> --tip <t> --journal-custody <c>` | Revision, container ID, recipient pin | `<archive>.capture.json` and `<archive>.rollback-capture.json`; refuses an in-flight `sending` slot; journal head equals tip |
| A2 | Prepare two plans: `schema-0032 migration rehearsal` and `pre-0033 rollback restore only` over the A1 records | Owner approves **both** plan SHA-256 values | Plan files and digests |
| A3 | `rehearse <plan> <sha256>` (passphrase on stdin) | Plan digest | PASS line; restored copy is PG17 schema 0032 with only `NOLOGIN` roles; fingerprints and sequences equal A1; 0033, `e0034_00..09`, `e0035_00..09` apply in pin order from the exact pinned bytes; every `beta` row preserved; `occurrence.generation = 1`, `override_offer` null; no unvalidated constraint; five router functions exist, four gateway entry points executable; scratch removed |
| A4 | `python3 -B scripts/restore-rem01-rollback.py <plan> <sha256>` | Plan digest | The legacy verifier's PASS line, `before.json`, `after.json`, `verified-recovery.json` and the archive-named unsigned payload |

Abort and stop conditions: any failed check; missing `STOP`; a running application container or backup; protected metadata or inventory discrepancy; window expiry. A0 has at most two attempts; A3 and A4 one each, and a further attempt only after an offline correction and fresh plans.

## 5. Phase B: attended production release (separate final authorization)

One attended session on `R` after Phase A passes. Each stage is gated on the previous one and on `STOP`.

| # | Stage and command | Owner decision | Evidence to keep | Abort if |
| --- | --- | --- | --- | --- |
| 1 | Source and host preflight (`m2-personal-preflight.sh`) | Session authorization | PASS output | any mismatch |
| 2 | `custody --container <id> --operator-root <r> --journal <j> --tip <t> --journal-custody <c> --passfile <each scoped passfile>` (read only; passfiles `lstat` only) | none | JSON summary `ok: true`: tip epoch equals live epoch, passfiles private and complete (journal attestor, lunar reviewer, lunar publisher), scrub current | `ok: false`. If only the scrub is stale, run the journal `scrub` subcommand under `STOP` first (authorized; see MAINTENANCE_AND_RECOVERY section 4) and repeat. Ordering here is an inference from `custody` and `scrub` code, not a documented step |
| 3 | Recovery evidence: owner reviews A4 observations and signs the A4 payload with the independent Ed25519 rollback key. The parked REM-01 gate (outside this repository) verifies signature and scope | Owner signs; signature and key location are owner custody | Signed payload bound to the A1 archive | no eligible key or signature mismatch |
| 4 | `migrate <plan> <sha256>` (scope `personal release migration`) | Plan digest | `migration.json`, `migration-progress.json`. Preconditions enforced: passed A3 record for this archive and chain; A1 ciphertext present with its digest; live container and baseline equal capture; no other client session and no checkpoint or authority advisory lock before each file and once after the last | any refusal. **Never retry**; see section 7 |
| 5 | `capture --schema release --migration <migration.json>`, then `verify-restore <plan> <sha256>`; owner reviews `restore-verification.json` and places the three-field `restore-review.json` in cutover custody | Plan digest; review decision | New archive digest; equality with capture and same cutover-baseline history | any difference |
| 6 | Cutover renewal with `scripts/daily-cutover.py` (`baseline`, `plan`, `prepare`, `commit`, `finish`; optional `cancel`) per `docs/M2_PLANNED_CUTOVER.md` | Reviewed `cutover-plan.json` digest and operation UUID | Committed release authorization (parked), cursor/schedule identities unchanged | uncertain result keeps `STOP`; expiry requires fresh review |
| 7 | `publish-lunar-inventory.py <plan> <sha256>` (inside the pinned app image on the internal network, checkout read-only) | Plan digest | Result record `lunar forecast publication result`: 60 rules, 120 regenerated files, authorization version 1, journal epoch equals live epoch | pending publication without database marker; unpublished grant near or past expiry (see section 7) |
| 8 | Relay promotion: inactive render digest `a8eaa133...00da`, scoped activation, actual retention environment of the running relay container (`ops/daily-relay-executions.env`) | Target and promotion approval | Inspected container settings (compose render alone is not evidence) | settings differ |
| 9 | Activation: finite window in `approval.json`, canonical `launch.json` custody digest; owner removes `STOP`; `bash scripts/daily-host.sh "$R" "$ENVFILE" daily "$CUSTODY_SHA256"` | Exact window, approval digest, custody digest, target | Observer shows exclusive ownership | operator fault, control mismatch, expired authorization, unexpected delivery state: recreate `STOP`, inspect, never replay an uncertain attempt |

Then live Telegram acceptance: delivery, receipt and duplicate prevention (REM-08, OPS-01, OPS-02), and one owner journey per conflict-override path (notice, approve, skip, `/held` dismissal, pause, resume). Phase C is the seven-day observation (OPS-03 to OPS-07) with defect-only fixes (`docs/M2_COMPLETION_READINESS.md`).

Custody the owner must hold for Phase B (never read by tooling beyond metadata): CMS recovery passphrase; independent Ed25519 rollback key; cutover custody directory (`journal.key`, reviewer and executor passfiles); publication custody directory (`journal.key`, attestor, lunar reviewer, lunar publisher passfiles); the regenerated 2027 bundle as owner-only files; relay render and activation custody.

## 6. Plan scopes

| Scope string | Command | Source constant |
| --- | --- | --- |
| `schema-0032 migration rehearsal` | `rehearse` | `SCOPE` in `scripts/rehearse-release-migration.py` |
| `pre-0033 rollback restore only` | `restore-rem01-rollback.py` | `scripts/restore-rem01-rollback.py` |
| `personal release migration` | `migrate` | `MIGRATE_SCOPE` |
| `release restore verification` | `verify-restore` | `VERIFY_SCOPE` |
| `lunar forecast publication` | `publish-lunar-inventory.py` | `SCOPE` in that script |

Capture scopes (`parked schema-0032 capture`, `parked release capture`) are records, not plans.

## 7. Failure handling and rollback (summary)

- Emergency `STOP`: recreate the file, wait for the operator to exit, confirm both locks gone, preserve every store (`docs/M2_ATTENDED_RELEASE.md`).
- Failure before `migrate` writes: nothing to roll back.
- Partial migration: `migrate` stops at the first failure and never retries; keep `STOP`, preserve volume, progress record, ciphertext, journal and tip; inspect read-only; restore the A1 archive only under a separate owner-approved production recovery permit; new attempt needs new A1 to A4 and new plans. Full text in [MAINTENANCE_AND_RECOVERY.md](MAINTENANCE_AND_RECOVERY.md) section 7.5.
- Failure at stages 5 to 9: the database is fully migrated and consistent; keep `STOP`; retry the failed stage only under a fresh plan.
- Publication fails closed on a pending publication with no database marker and on an unpublished grant near or past expiry. Both need owner-reviewed recovery. The command never aborts or re-versions a grant by itself; authorization version 2 is not implemented (`docs/M2_OPERATIONAL_RELEASE.md`, technical debt). The separate `scripts/reviewed-grant-abort.py` handles a failed `grant_authorization` under an owner-approved review record (`docs/M2_CALENDAR_PUBLICATION_FIX.md`).

Known accepted debt in this route (`docs/M2_OPERATIONAL_RELEASE.md`): the session check and each file's dispatch are separate connections (covered by `STOP`, absent application, post-last-file check, fingerprint comparison); the capture's live reads are separate read-only snapshots compared before and after the backup.

## Open inconsistencies

| # | Sources | Inconsistency |
| --- | --- | --- |
| 1 | `docs/M2_OPERATIONAL_RELEASE.md` readiness item B1 ("Prepared, not adopted") vs git `05fbb93`/`551035b` and `docs/m2-release-readoption.json` | The status record predates adoption. The re-adoption is adopted in code and manifest. The document's `4de592a` cherry-pick instruction is superseded. |
| 2 | `docs/M2_OPERATIONAL_RELEASE.md` (21 pinned files: 0033 + e0034_00..09 + e0035_00..09) vs `docs/M2_ATTENDED_RELEASE.md` step 5 ("adopted 0001-0029 sequence" and links to the 0030 and 0031 procedures) and `scripts/regenerate-release-manifest.py` ("53 ordered release migrations") | Different counting scopes: 53 is the whole pinned chain, 21 is the schema-0032 to release delta, and the attended checklist text predates the 0033 route. Not reconciled in the sources. |
| 3 | `docs/M2_ATTENDED_RELEASE.md` ("clean `development/m2-integrated` commit") vs actual release branch `development/m2-release-01` | Branch naming in the checklist is stale. |
| 4 | `docs/M2_OPERATIONAL_RELEASE.md` status ("Phase A prepared ... Acer remains under STOP") vs the live production session | Current execution state is not in the repository; this document does not claim any step has run. |
| 5 | `scripts/publish-lunar-inventory.py` docstring (host-side clean-checkout precondition via git) vs `5943212` (binds to the pinned manifest instead of git) | The docstring still describes the git precondition for the host operator; the command itself relies only on file bytes and the manifest digest. |
| 6 | Verification counts in `docs/M2_OPERATIONAL_RELEASE.md` (998 + 86 + 172 = 1,256 offline) vs `docs/M2_CURRENT_STATUS.md` (871 + 86 + 172) | Different revisions; the later release document is newer. Counts were not re-run by this documentation task. |
| 7 | Stage-2 `custody` scrub check vs `scrub` subcommand | The documented route lists no explicit scrub step; the ordering above is inferred. |
