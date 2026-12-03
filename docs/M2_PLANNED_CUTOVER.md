# Planned personal cutover and release renewal

Migration 0030 adds a release authorization history alongside the original
authority epoch. The scheduling epoch, legacy release row, preferences,
approved proposals, occurrences, slots and delivery history retain their
identities. Each cutover creates a new immutable release binding and starts a
separate polling cursor from the previous runtime cursor. The journal-aware
daily gate accepts only the newest finalized authorization for the current
epoch. The approved expiry still fences the runtime.

The reviewer binds the actual cluster identifier, database OID, prior
authorization, existing epoch, aggregate history fingerprint, verified archive,
restore proof, new release revision and exact seven-day manifest. The executor
takes the gateway, worker and authority advisory locks, rejects runtime
connections and unfinished sends, and rechecks the plan under those locks.
Both identities use direct scoped logins. The runtime roles cannot grant, commit
or finalize cutovers. Publication keeps its own grants, journal records and epoch
checks. Recovery still renews the epoch and disables restored future schedules.
Planned cutover requires an ordinary enabled epoch with the five-minute
catch-up setting. Uncertain history stays in place and existing startup checks
continue to fence unresolved work.

## Attended preparation

1. Obtain explicit approval for the exact corrective delta and continuation of
   Stage 1. Check all release checksums, the approved Acer daemon and image
   pins, STOP, both ownership locks, database identity and the verified backup
   against the last inspection. Preserve the existing encrypted archive and
   its restore evidence. Apply only the ordered missing migrations 0008–0030.
   Compare existing schedule, occurrence, approval, delivery and cursor
   fingerprints around the migration.
2. Provision protected, separate custody directories and the scoped logins in
   [the custody reference](OPS003_LOCAL_CHECKPOINTS.md#launch-custody-reference).
   Provision direct LOGIN credentials for `personal_cutover_reviewer` and
   `personal_cutover_executor` with no added memberships. Use protected password
   entry with the reviewed database administrator and retain the two credential
   files separately with mode 0600. Supply the active step with its scoped libpq
   passfile under `/custody`, named `personal_cutover_reviewer.pgpass` or
   `personal_cutover_executor.pgpass`, with the exact host, port, database and
   role. The helper leaves credential handling to libpq.
   Grant `personal_journal_runtime` to the reviewed gateway, worker, attestor
   and operator logins only. Synthetic and recovery test memberships stay
   outside the target.
3. With STOP present, collect the upgraded `baseline` into a mode-0600 local
   file. Compare it against the prior private inspection and restore record.
   For the first transition, the reviewer binds the verified pre-journal archive
   and migrated baseline after reconciling the preserved tables and migration
   evidence. For renewals, capture and verify a new encrypted archive of the
   parked database. Record a canonical, reviewed `restore-review.json` in the
   custody directory with exactly `archive_sha256`, `history_sha256` from the
   observed baseline and `restored: true`. Retain the underlying restore evidence
   locally. The helper verifies the proof's binding and exact ciphertext hash.
   The reviewer establishes that the restore and comparisons actually passed.
4. On the initial transition, initialize the segmented journal and separate tip
   once against the exact inspected epoch. The first cutover intent binds the
   archive and baseline. Preserve pre-journal activity as historical records.
   For renewal, reopen and scrub the existing journal against the separate
   retained tip. Journal and tip directories on Acer share the accepted
   host-loss and whole-host rollback risk.
5. Prepare the private `next-approval.json` for an exact proposed seven-day
   window with sufficient review time. Select a transition expiry at or before
   the proposed start. Review the exact plan and operation together, then
   execute the reviewer, executor and reviewer steps in order. The committed
   authorization starts parked and requires the separately approved live
   activation and custody digests.

The executable commands below use only the reviewed pinned application image
on the existing private database network, without an uplink mount or a live
transport. Set the private path variables locally. Use the protected review
record for `BASELINE_EPOCH` and `ARCHIVE_SHA`.

```bash
umask 077
HOST=44c1ef83-c50e-4ecc-8f19-4b112bc40f29
APP=sha256:fff0b1b58321339ad0de04804548cb8ff14c9a929e6eead08ce3cd96535493ca
test "$(docker info --format '{{.ID}}')" = "$HOST"
test "$(docker network inspect -f '{{.Internal}}' dincharya-personal_private)" = true
test "$(git rev-parse HEAD)" = "$REV"
test -z "$(git status --porcelain)"
sha256sum --quiet -c docs/daily-release.sha256
cutover() {
  docker run --rm --pull never --network dincharya-personal_private --read-only \
    --user "$(id -u):$(id -g)" --cap-drop ALL --security-opt no-new-privileges \
    --mount "type=bind,src=$PWD,dst=/repo,readonly" \
    --mount "type=bind,src=$OPERATOR_ROOT,dst=/state,readonly" \
    --mount "type=bind,src=$DAILY_CUSTODY_ROOT,dst=/custody,readonly" \
    --mount "type=bind,src=$JOURNAL_PARENT,dst=/journal" \
    --mount "type=bind,src=$DAILY_TIP_ROOT,dst=/tip" \
    --mount "type=bind,src=$ARCHIVE_ROOT,dst=/archive,readonly" \
    --workdir /repo -e PYTHONPATH=/repo --entrypoint python "$APP" \
    -B scripts/daily-cutover.py "$@" --state /state --custody /custody \
    --journal /journal/authority --tip /tip --archive /archive --socket db \
    --revision "$REV" --host "$HOST"
}
cutover baseline > "$DAILY_CUSTODY_ROOT/baseline.json"
# Initial setup only. The authority path must be unused, and the tip root empty.
cutover genesis --epoch "$BASELINE_EPOCH"
# After local proof and next-approval.json review.
cutover plan --archive-sha "$ARCHIVE_SHA" --expires "$REVIEW_EXPIRES" \
  > "$DAILY_CUSTODY_ROOT/cutover-plan.json"
# Use the reviewed SHA-256 of cutover-plan.json and the reviewed operation UUID.
cutover prepare --plan-sha "$PLAN_SHA" --operation "$OPERATION"
cutover commit  --plan-sha "$PLAN_SHA" --operation "$OPERATION"
cutover finish  --plan-sha "$PLAN_SHA" --operation "$OPERATION"
```

Set `JOURNAL_PARENT` to the owner-only parent of `authority`. Set the
launcher variable `DAILY_JOURNAL_ROOT` to the `authority` child for invocation via `scripts/daily-host.sh`. Use
`/run/daily-journal` in the custody manifest. Keep the original STOP in place
through post-migration backup, scrub and relay verification. Transfer the
exact approved next-manifest bytes into the operator root only during the
reviewed activation preparation.

## Interruptions

The journal intent and retained tip must be durable before the reviewer can
attest. PostgreSQL commits the immutable cutover marker synchronously before
the journal final. Both must match before the reviewer finalizes the gate. An
uncertain result keeps STOP in force. `finish` reconciles only an exact committed
operation on the same database. If inspection proves cancellation is required,
`cancel` records a permanent denial in PostgreSQL before appending the authenticated
abort. A committed operation cannot be cancelled. An unconfirmed tip requires
manual custody inspection. Expiry prevents new commits. A resolved but expired
activation requires a new release review and a fresh verified recovery point.

## Personal relay promotion

The previous readback matched three of seven retention settings. Container
restart retains its old environment. During the approved promotion, identify
the old relay by its project, image and mount, and confirm its original
`dincharya_personal_n8n` volume stays private and preserved. Create the new
external volume `dincharya_personal_n8n_m2` and use the custody overlay when
recreating the relay service alone. The reviewed environment comes from
`ops/daily-relay-executions.env`. Apply it exclusively to the fresh store.

```bash
relay=(docker compose --env-file "$ENVFILE" -f ops/daily-compose.yaml
       -f ops/daily-custody.yaml --profile personal)
if docker volume inspect dincharya_personal_n8n_m2 >/dev/null 2>&1; then
  printf "%s\n" "Review existing replacement volume before proceeding" >&2
  exit 1
fi
docker volume create dincharya_personal_n8n_m2
"${relay[@]}" up --no-deps --no-start --force-recreate relay
```

Compare all seven environment values, the exact local image and mount and the
internal no-published-port topology before starting the replacement. Render
the workflow with `scripts/daily-release-config.py workflow` and verify
`a8eaa133fcfdafd2bea1c5e567f39fa230a822e5eabc7f6081539972f71600da`.
Import only that artifact inactive. Verify its identity and one signed synthetic
exchange, invalid signature rejection, replay protection and retention under
the approved relay-only procedure. Keep earlier private workflow and execution
data in the original volume. Use the dedicated volume when the journal-aware
launcher starts the personal operator.
