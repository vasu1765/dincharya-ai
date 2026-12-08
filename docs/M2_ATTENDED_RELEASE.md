# Attended Milestone 2 personal release

Use the clean `development/m2-integrated` commit containing this checklist and
record its full SHA as `REV`. The [checksum manifest](daily-release.sha256),
[owner exit decisions](M2_OWNER_EXIT_DECISIONS.md) and [closeout evidence](M2_CLOSEOUT_RESULTS.md)
bind the release scope. This is an attended owner procedure. Perform personal
inspection, provisioning, migration and activation only within a separately
authorized session on Acer. Keep sensitive values local. No credentials,
authentication keys, receipt bodies or private workflow exports belong in Git
or chat.

For a planned legacy upgrade or daily renewal, use the [planned cutover procedure](M2_PLANNED_CUTOVER.md). The corrected release and migration 0030 require exact owner approval before personal changes.

For parked migration 0031 with the failed Purnimanta grant, follow the [calendar publication correction and renewal procedure](M2_CALENDAR_PUBLICATION_FIX.md) after exact corrective-delta approval.

## Automated preparation and read-only handoff

From the exact clean checkout, with a local reviewed Python and a mode-0600
STOP file inside the mode-0700 operator directory, run the common host checks.
This verifies the source disposition, every release checksum, inactive workflow
render pin, pinned Acer Docker Desktop Linux daemon and local images. It does
not start or restart services or open a database. The output lists the checks
that still require the attended window.

```bash
REV=$(git rev-parse HEAD)
bash scripts/m2-personal-preflight.sh "$REV" "$OPERATOR_ROOT" "$REVIEWED_PYTHON"
```

## Single attended acceptance and activation checklist

1. Confirm the owner can attend, Acer is on AC and the effective lid and sleep
   configuration matches the reviewed operating policy. Inspect the active
   Windows scheme and AC/DC settings read-only. Reconcile the current host,
   daemon and storage with the preflight. Any required power-policy change needs
   separate authorization. Prior physical and synthetic results do not certify
   current Acer settings.
2. Park the existing service under `STOP`. Confirm both operator and worker
   locks have drained via the scoped, read-only observer. Resolve any in-flight
   or uncertain state before moving on. Inspect current migration history,
   approved schedules, occurrences, approvals, delivery receipts, watch state
   and polling cursor under separate personal read authority. Record exact
   counts and hashes locally and carry only a sanitized summary to the release
   record. A database without the expected observer role or schema stays parked
   pending review.
3. Apply the [exact owner authorization checkpoint](#sole-owner-live-rollout-decision)
   before taking the encrypted backup or performing the independent restore.
   Capture a protected encrypted snapshot while parked. Review the actual PG17
   backup executable and digest, backup-role passfile, snapshot database
   identity, encryption certificate and local ciphertext permissions. Keep the
   recovery private key separate from the running operator and routine storage.
   Record its ciphertext hash and binding to the exact verified journal head.
   Restore separately with authority disabled and compare histories. Use the
   [single-owner restore verification](#single-owner-restore-verification) to
   verify and sign the exact restore evidence.
   Protect all earlier ledgers and archives. Use the retained history to reconcile
   withdrawn profiles, consumed approvals and verified delivery receipts.
4. Provision the reviewed journal authentication key, separately witnessed exact
   journal tip, receipt-evidence vault, and separate backup and recovery custody.
   Confirm identity, permissions, expiry and independent failure domains. Open
   only the intended reviewed direct logins for `personal_gateway`,
   `personal_worker`, `personal_journal_attestor`, `personal_operator`,
   `personal_backup` and `personal_observer`. Keep reviewer and publisher
   identities separate. Scope the runtime-role grants to the four reviewed
   runtime logins. Test roles and old mutation grants stay out of the target.
5. Prepare the exact personal migration route and reconcile it against the
   adopted 0001–0029 sequence and the installed history. Apply only the reviewed
   missing migrations through the separately authorized operator. Record before
   and after history/receipt/cursor evidence. Apply the authorizations for any
   real algorithm scope separately. Keep finite forecast coverage, exact
   publication grants, both sunrise hypotheses, and independent owner schedule
   approval. Future refreshes may use the pinned algorithm; publisher
   comparisons are optional. Deferred observance and Kshaya requests stay
   withheld. No previous approval is recycled.
6. Review the repository-only relay promotion on an explicitly scoped n8n
   instance. Use the rendered inactive digest
   `a8eaa133fcfdafd2bea1c5e567f39fa230a822e5eabc7f6081539972f71600da`, the exact
   pinned n8n image, the private listener `http://dincharya-lunar:8080/lunar`, no
   host-published ports and the reviewed execution retention environment in
   `ops/daily-relay-executions.env`. Confirm inactive import, credential isolation,
   scoped activation, and ephemeral execution cleanup on the chosen target.
   Keep historical private exports and execution stores outside this promotion.
   A separately authorized owner must qualify actual target topology and retention
   before starting the operator. Check the actual relay container settings. A
   stopped container retains its original environment when started, so rendering
   Compose alone cannot establish that the retention policy is in force.
7. Agree a local daily IST checkpoint time and actual stop/drain and recovery
   cadence. Schedule the required full integrity scrub within 24 hours while the
   service is parked. Check the read-only health and outage monitor and
   retain only independently restore-verified ciphertext in the retention
   calculation. Retain seven daily and four weekly verified recovery points.
   Execution-log pruning for the dedicated relay is separate from database
   checkpoint retention. The backup planner performs no deletion. Qualify all
   later automatic scheduling, deletion, off-device transfer and custody changes
   separately.
8. Record the exact finite daily activation window in `approval.json`. Bind the
   exact approval SHA-256, release revision, host daemon, current enabled epoch,
   separate custody directories and same expiry into canonical `launch.json`.
   The [custody reference](OPS003_LOCAL_CHECKPOINTS.md#launch-custody-reference)
   lists the private mounts and fields. Record the exact custody SHA-256 and
   privately provision the approved bot, relay and role keys. Verify that the
   owner authorizes the exact activation window, approval and custody digests,
   and intended target. Release STOP only at that approval checkpoint, then
   run the reviewed launcher in the attended terminal.

```bash
bash scripts/daily-host.sh "$REV" "$ENVFILE" daily "$CUSTODY_SHA256"
```

Check the expected running state and exclusive ownership through the approved
observer. On operator fault, control mismatch, expired authorization or
unexpected delivery state, apply STOP and inspect the paired ledger before any
fresh decision. Never replay an uncertain attempt.

## Emergency STOP and fenced rollback

The owner can recreate STOP without sending Telegram data or changing the
schedule. Wait for the controlled operator to exit, then recheck the observer
and both locks.

```bash
install -m 600 /dev/null "$OPERATOR_ROOT/STOP"
```

Preserve both stores, all ledgers, ciphertext and current journal history.
An old binary cannot operate on the upgraded schema. If restoring is necessary,
use an independent target with authority disabled. Bind the exact archive and
current trusted tip, renew the epoch, reconcile negative authority and verified
receipts, quarantine uncertain work, and require fresh review for future work.
The isolated activation harness uses test-only authority. A real restored target
stays parked until a separate reviewed production recovery approval and permit
are in place. Keep the earlier target available for fenced inspection throughout
rollback. No automatic failover or removal of authority history is part of M2.

## Sole-owner live rollout decision

Vasu is the sole human authorized to sign off on the live rollout. Apply
this rule to the attended release and any REM-01 continuation that uses its
release authority. Where an active step calls for a second human rollout
signature, use Vasu's single decision and retain every required technical
attestation. For personal Acer recovery verification, use the separate
verification process below. Preserve independent engineering review,
separate technical roles and custody where specified. AI and automated
engineering reviews are engineering evidence only and never authorize live rollout.

Keep the release at the parked STOP boundary until the applicable prerequisites
are met and Vasu gives fresh, explicit authorization for the specific real
action. Applying emergency STOP never waits for fresh authorization. Before
each other real action, match the authorization to the exact source
revision, every digest required by that procedure, and the finite window and
scope approved for that action. Record Vasu's decision at the owner
authorization checkpoint separately from the technical attestations. If any
binding is missing, mismatched or expired, remain at STOP and obtain fresh exact
authorization before proceeding.
Review findings, recovery evidence and prior approvals retain their original
scope. Preserve their records as written and use the existing digest and
checksum procedures.

Before rollout, require the actual encrypted backup and the independent restore
of that backup in an isolated environment with authority disabled. Keep
independent custody, restore fencing, and the required epoch, watermark and
receipt checks in force. A missing or failed recovery check keeps the release
at STOP. Apply the exact owner authorization checkpoint before any real backup
or restore action as well as before live rollout, using the corresponding
approved scope and finite window for each action.

## Single-owner restore verification

For the personal Acer release and its REM-01 continuation, Vasu may accept
restore evidence after a separate verification run. A second person is not
required for this technical attestation. This provision applies to the
restore review only. Use the existing roles and authorization steps for
cutover, publication, recovery activation and live startup.

1. With STOP in place and exact restore-only authorization recorded, prepare a
   fresh, separately staged output directory and restore the pinned encrypted
   archive into a distinct PG17 scratch cluster with tmpfs data, no published
   ports and Docker network mode `none`. Use only synthetic bootstrap secrets
   and `NOLOGIN` application roles. Keep the container isolated throughout,
   including while the restored archive still shows the old enabled authority.
2. Have the staged restore runner invoke
   `scripts/rem01_rollback_verify.py before` in a separate process against that
   scratch ID and its unique label. The verifier reads the independently
   pinned capture and ciphertext and queries the scratch in read-only
   transactions. It compares the 0032 catalog markers, full table inventory
   and fingerprints, cluster identity, original epoch, checkpoint head, history
   and cursor against the retained capture. Reject a capture with an in-flight
   sending slot so fencing cannot append an attempt row. The capture binds
   the retained journal head. Neither phase consults the live database. Keep the cluster up
   for both checks within the same isolated run.
3. Apply `beta.fence_restore()` only on that scratch cluster. Then invoke
   `scripts/rem01_rollback_verify.py after` in a separate read-only process.
   Verify disabled authority, a new epoch bound to the original epoch, no
   remaining eligible or in-flight work, and unchanged fingerprints for tables
   the fence does not modify. Preserve both observations. The runner must clean
   up only its labeled scratch container and produce no signing payload if any
   check or cleanup fails. It never creates, mounts or reads a signing key.
4. For the pre-0033 rollback, only a successful handoff emits the existing
   canonical rollback payload and its verification receipt. Store both with the
   exact revision and the separate verification-record digests. The legacy
   signature binds the payload bytes. The fresh revision and verification
   records belong in the surrounding acceptance. Keep the earlier self-issued
   evidence untouched. Do not use the old self-signing runner for this handoff.
5. Vasu reviews the two observations and signs the exact rollback payload
   locally with an independently controlled Ed25519 key. If no eligible key is
   provisioned, create one in separate signing custody and communicate the
   public PEM SHA-256 independently. The restore, backup and runtime processes
   never receive that private key. Keep the legacy 64-byte detached signature,
   approved PEM pin and historical-key rejection. The parked REM-01 gate
   verifies the signature and its exact scope before any migration approval can
   be exercised.

The pre-0033 payload is distinct from the day/checkpoint payload accepted by
`RestoreReviews` after a new daily checkpoint. For that later path, use its
existing canonical schema and require `RestoreReviews` to accept the signed
record. The three-field cutover proof is a separate summary derived only after
the appropriate signed recovery verification. None of these attestations
authorizes migration, renewal, recovery activation or live startup.

### Restore-only tooling

Use `scripts/restore-rem01-rollback.py` from the exact clean checkout with the
pinned Python environment and the repository root on `PYTHONPATH`. The runner
accepts a separate canonical restore-only plan and its exact owner-approved
SHA-256. Pin the revision, Acer Docker daemon, finite start and expiry, STOP
directory, retained capture path and SHA-256, ciphertext directory and SHA-256,
recipient PEM and SHA-256, protected CMS recovery key path, and a new private
output path outside the checkout. Have the recovery custodian supply the
existing CMS passphrase through protected standard input. No signer key belongs
in the plan, process or command line.

Use the emitted `before.json`, `after.json`, `verified-recovery.json` and
archive-named JSON only after the runner passes. Recheck their hashes before
review and keep them local. Use the existing parked REM-01 gate to verify the
owner-held signature over the fresh archive-named JSON after restaging that
gate's approval packet for this evidence. Retain the earlier capture, receipt,
and historical-key exclusions. The restore-only plan does not satisfy the
parked migration approval gate.
