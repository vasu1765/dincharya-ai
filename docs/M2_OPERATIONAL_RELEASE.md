# M2 operational release: consolidated route and approvals

**Status:** Phase A prepared, awaiting owner authorization. Nothing here has restored, migrated, published, signed or
started anything. Acer remains under STOP.

The accepted executable revision is `10278209f6119ef4c1c02c834e89dd1d41a639c3`. The release tooling revision named in
the approval adds only release commands (`scripts/rehearse-release-migration.py`, `scripts/publish-lunar-inventory.py`),
their tests, manifest pins and this document. No runtime file differs from `1027820`
(`git diff --stat 1027820 <revision> -- dincharya database compose.yaml` is empty).

## Phase A: integrated rehearsal (one attended session, at most 120 minutes)

Preconditions, checked by the operator at the start: STOP present (0600 in a 0700 directory); no application
container; no backup job or timer running (capture cleans up only its own staging); the personal database container
`916beeb3…124d` running the pinned PG17 image `sha256:ff8713…3b4f`; daemon `44c1ef83-c50e-4ecc-8f19-4b112bc40f29`;
protected-container metadata and Docker inventory snapshots recorded.

`R=scripts/rehearse-release-migration.py`. Every plan is canonical, owner-only, finite (at most 120 minutes) and bound
by the owner to its exact SHA-256 in the same session. Passphrases arrive once on a pipe, never in argv, environment
or logs.

| Step | Action | Access | Binding |
| --- | --- | --- | --- |
| A0 | Synthetic dry run: `M2R_DRY_RUN=1 python3 -B -m unittest tests/integration/release_rehearsal_native.py`. Builds a populated disposable schema-0032 database, seals it to a throwaway key and runs `rehearse` exactly as A3. | Disposable Docker only | Revision |
| A1 | Capture: `python3 -B $R capture <db container ID> <new private spool> <recipient certificate> <recipient SHA-256> <operator root> --schema 0032 --journal <replacement journal> --tip <tip> --journal-custody <custody>`. In read-only UTC snapshots as `personal_backup`: inventory, cutover baseline, `beta` fingerprints, epoch and checkpoint head; refuses an in-flight `sending` slot; authenticates the journal manifest with the journal key (read only, nothing opened for writing) and requires its head to equal the tip. Runs the existing `daily-backup.sh --spool`, reads everything again and requires equality. Writes `<archive>.capture.json` and the legacy `<archive>.rollback-capture.json`. | Protected read; journal key read; new ciphertext and records only | Revision, container ID, recipient pin |
| A2 | Two plans: the rehearsal plan (`scope` `schema-0032 migration rehearsal`) and the unchanged legacy restore plan (`scope` `pre-0033 rollback restore only`) over the A1 records. | None | Owner approves both plan SHA-256 values |
| A3 | Rehearsal: `python3 -B $R rehearse <plan> <SHA-256>`. | Decrypt into a networkless tmpfs scratch only | Plan SHA-256 |
| A4 | Legacy rollback verification: `python3 -B scripts/restore-rem01-rollback.py <plan> <SHA-256>`, unchanged. Restores into a fenced scratch, verifies every binding of the legacy capture before and after the fence, and writes the unsigned payload `<archive>.json` and `verified-recovery.json`. | Decrypt into a networkless tmpfs scratch only | Plan SHA-256 |

**Pass criteria.** A3: the restored copy is PG17 schema 0032 with only NOLOGIN roles; its columns, row fingerprints
and sequence positions equal the A1 capture; 0033, `e0034_00..09` and `e0035_00..09` apply in pin order to the unfenced
restored state, each from the exact pinned bytes; every pre-existing `beta` table keeps its rows over its 0032
columns; `occurrence.generation = 1` and `override_offer` is null; no `beta` constraint is unvalidated; as
`personal_gateway` the five router functions exist and the four gateway entry points are executable; the scratch is
removed. A4: the legacy verifier's own PASS line and both outputs.

**Stop conditions:** any failed check; missing STOP; a running application container or backup; protected metadata or
inventory discrepancy; window expiry. A0 has at most two attempts. A3 and A4 have one attempt each, and one more only
after an offline correction and fresh plans. Nothing needs rolling back: the personal database is only read.

## Phase B: attended production release (prepared; separate final authorization)

Ordered stages, each gated on the previous one and on STOP until the owner releases it:

1. **Source and host preflight:** `scripts/m2-personal-preflight.sh <revision> <operator root> <reviewed Python>`
   (requires B1).
2. **Custody check:** `python3 -B $R custody --container <ID> --operator-root <root> --journal <j> --tip <t>
   --journal-custody <c> --passfile <each scoped passfile>`. Read only; passfiles are inspected with `lstat`, never
   opened. Requires the tip epoch to equal the live epoch and owner-only single-link passfiles; reports scrub age.
3. **Recovery evidence:** the owner reviews the A4 observations and signs the A4 payload with the independent
   Ed25519 rollback key. The parked REM-01 gate verifies that signature and its scope
   ([single-owner restore verification](M2_ATTENDED_RELEASE.md#single-owner-restore-verification)) before the
   migration plan is approved. The A1 archive is the rollback point.
4. **Production migration:** `python3 -B $R migrate <plan> <SHA-256>` (`scope` `personal release migration`).
   - Before the first write, it requires a passed A3 record for exactly this archive and chain, and requires the A1
     ciphertext to be present with its digest. The container and the live cutover baseline must match the capture,
     and the live inventory must still equal it.
   - It checks before every file, and once after the last, that there is no other client session (seen as superuser)
     and no checkpoint or authority advisory lock.
   - It applies the 21 pinned files in order. `migration-progress.json` names the file in flight before each dispatch
     and the confirmed files after each return.
   - It then checks fingerprints, defaults, constraints and the router, and writes `migration.json`.
5. **Post-migration restore evidence:** `capture --schema release --migration <migration.json>` takes a new archive.
   It accepts only a database holding the full 21-file chain and a passed `migration.json`.
   `verify-restore <plan> <SHA-256>` then restores that archive without migrating and requires equality with its
   capture and the same cutover-baseline history. It writes `restore-verification.json` and the three-field
   `restore-review.json`. The owner reviews the verification record before placing `restore-review.json` in cutover
   custody ([planned cutover renewal](M2_PLANNED_CUTOVER.md), step 3). The existing `scripts/daily-cutover.py`
   baseline, plan, approval and commit steps then renew the release authorization for the activation window.
6. **2027 forecast publication:** `python3 -B scripts/publish-lunar-inventory.py <plan> <SHA-256>`. It verifies the
   committed inventory and all 120 regenerated profile and qualification files. It requires the journal epoch to
   equal the live epoch, then authorizes and publishes each of the 60 rules through the reviewed journaled
   reviewer and publisher operations (authorization version 1). It resumes only from authenticated journal records.
7. **Relay promotion:** the reviewed inactive render `a8eaa133…00da`, scoped activation, and the relay container's
   actual retention environment (attended checklist step 6).
8. **Activation:** finite window in `approval.json`, canonical `launch.json` custody digest, owner removes STOP,
   `scripts/daily-host.sh <revision> <env file> daily <custody SHA-256>`.
9. **Live Telegram acceptance:** delivery, receipt and duplicate prevention (REM-08, OPS-01, OPS-02) and one owner
   journey per conflict-override path. Any fault: recreate STOP, inspect, never replay an uncertain attempt.

### Partial migration failure

The 21 files each commit their own transaction, so a failure can leave the parked database at a prefix of the chain.
`migrate` stops at the first failure and never retries. A file whose client timed out or lost its reply is recorded
as in flight, with an unknown outcome. Recovery uses only the existing procedures:

1. STOP stays. The application stays absent and nothing starts. Preserve the partially migrated volume, the progress
   record, the ciphertext and the current journal and tip ([emergency STOP and fenced
   rollback](M2_ATTENDED_RELEASE.md#emergency-stop-and-fenced-rollback)).
2. Inspect, read only, which chain objects exist, for example with the schema probes. Do not apply further files or
   edit the catalog by hand. `migrate` refuses to run again because the live database no longer equals the capture.
3. Restore the A1 archive. Its CMS decryption, fenced restore and every legacy binding were already proven by A4, and
   its signed payload is the approved pre-0033 rollback evidence. `scripts/daily-restore.sh` covers only networkless
   tmpfs verification. Reinstating a persistent personal database from the archive, with authority disabled and a
   renewed epoch (`beta.fence_restore()`), is the existing production recovery path. It requires a separate owner
   production recovery approval and permit, and the restored target stays parked until then. The partially migrated
   cluster stays available for fenced inspection throughout.
4. A fresh attempt needs an offline correction, a new A1–A4 cycle on the restored state and new owner plans.

If a later stage fails after a successful `migrate` (stages 5 to 9), the database is fully migrated and consistent.
STOP stays, and the failed stage is retried only under a fresh plan. Publication stops fail-closed in two cases: a
pending publication with no database marker, and an unpublished grant near or past expiry. Both need an
owner-reviewed recovery; the command never aborts or re-versions a grant by itself.

Phase C then starts the seven-day observation (OPS-03 to OPS-07) with defect-only fixes.

### Readiness items

| ID | Item | State |
| --- | --- | --- |
| B1 | The preflight pins the owner's 3 December source disposition. Four adopted runtime files changed in accepted M2 work (`historical_panchang.py`, `lunar_development.py`, `recurring.py`, `recurring_intent.py`), so the preflight fails on every M2 revision. | Prepared, not adopted. Commit `4de592a` on `development/m2-release-b1-proposal` adds a supplemental re-adoption record (SHA-256 `94854f482b6fbbbd39c666f4ab42ae0cb0cf306f7eb60713746a1b5c2e279eee`), pinned in `scripts/review-source-adoption.py`. The original package stays byte-identical. |
| B2 | Does capture plus rehearsal satisfy the signed rollback verification? | Not alone: it lacks the journal-tip, baseline, checkpoint-head, fence and sending-slot bindings. A1 now also emits the legacy capture, and A4 runs the unchanged legacy verifier. Nothing is weakened. |
| B3 | Production migration route. | `migrate` (stage 4) reuses the rehearsed chain, pins and checks. `verify-restore` (stage 5) feeds the existing planned-cutover renewal. |
| B4 | Current-epoch custody. | `custody` (stage 2), read only. |
| B5 | Forecast publication command. | `scripts/publish-lunar-inventory.py` (stage 6) uses the reviewed journaled library. |

## Owner approval package

The approvals below are collected in as few attended sessions as the custody rules allow. Each one binds its exact
revision, digests, window and scope. Engineering reviews are evidence only and never authorize an action.

| # | Approval | When | Binds |
| --- | --- | --- | --- |
| 1 | **A0 synthetic dry run.** Disposable Docker only: no protected data, keys or database. At most two attempts in one 60-minute window. | Any time; independent of the rest | Tooling revision |
| 2 | **B1 source re-adoption.** The operator cherry-picks `4de592a` onto the release branch and refreshes the manifest. This produces the release revision R. Source only; nothing protected is touched. | Before Phase A: `migrate` requires the rehearsal revision to equal its own | Record digest `94854f48…9eee` |
| 3 | **Phase A session on R:** encrypted capture (A1), rehearsal and legacy restore plans (A2), restored-copy migration rehearsal (A3) and legacy rollback verification (A4). The owner supplies the CMS recovery passphrase. | One attended session, at most 120 minutes | R, container ID, recipient certificate pin; each plan SHA-256 approved in the session |
| 4 | **Phase B session on R:** stages 1–9 in order. Within the session the owner: signs the A4 payload with the Ed25519 rollback key; approves the `migrate`, `verify-restore`, cutover and publication plan digests; reviews `restore-verification.json`; approves the activation `approval.json` and `launch.json` custody digests; removes STOP. | One attended session, after Phase A passes | R plus every digest named by stages 1–9 |

Owner custody needed in Phase B, all of it existing material that is never read by the tooling beyond metadata:

- the CMS recovery key passphrase;
- the independent Ed25519 rollback signing key, and the location of the parked REM-01 gate that verifies it (not in
  this repository);
- one cutover custody directory holding `journal.key` and the reviewer and executor passfiles;
- one publication custody directory holding `journal.key` and the attestor, lunar reviewer and lunar publisher
  passfiles (`custody` refuses an incomplete set);
- the regenerated 2027 bundle, as owner-only files;
- the relay render and activation custody named in stages 7–8.

### Verification status and technical debt

- Offline gate at the tooling revision: 998 + 86 panchang + 172 unified = 1,256 tests pass. Native evidence for the
  runtime is the accepted `1027820` verification.
- Independent review: Claude (Opus) reviewed the Sonnet-authored commands. One focused Codex review (gpt-6.2-sol,
  medium) returned REJECT with 7 findings. Findings 1–5 and 7 were fixed and re-verified by Claude; finding 6 was
  partly fixed and its remainder is listed below. Codex was not re-run.
- Only `rehearse` has run against real PostgreSQL, and only on synthetic data (A0 covers it). `capture`, A4,
  `migrate`, `verify-restore`, `custody` and publication first meet real PostgreSQL in the attended sessions. Every
  probe they run before a write is read only and refuses on any mismatch. A defect there costs an attempt, not data.
  A1 and A4 exercise the capture path on the real database before Phase B.
- Technical debt, accepted fail-closed:
  - There is no automated recovery for a pending publication with no database marker, or for an unpublished grant
    that expired (that would need authorization version 2). Each needs owner-reviewed recovery.
  - The session check and the dispatch of each file are separate connections. The gap is covered by STOP, the absent
    application, the check after the last file and the post-migration fingerprint comparison.
  - The capture's live reads are separate read-only snapshots. They are compared before and after the backup.

Automatic forecast refresh is not part of M2.
