# Pre-activation journal key replacement

This procedure applies to a parked personal database with exactly one finalized
cutover, zero starts under that cutover, an unchanged cursor and zero journaled
authority mutations, reservations or profiles. It keeps the existing scheduling
epoch and both verified encrypted recovery points. A journal that has already
authorized operational work requires a different recovery review.

## Incident boundary

A backup wrapper reused a variable that originally held the recovery private-key
path for the journal authentication key bytes. OpenSSL received the bytes as a
filename argument and failed. Local process inspection or command telemetry
could have captured that argument. The tool output reported only sanitized
failure categories. The recovery passphrase was supplied on stdin, and the
only credential passed in an environment during the old restore workflow was
for its disposable PostgreSQL instance. The review used wrapper source and
the protected continuation record. It did not inspect process telemetry or
search private logs for secret values.

## Continuation after exact owner approval

1. Keep STOP and confirm the pinned Acer daemon, exact corrected source,
   released ownership locks and zero runtime connections. Compare the current
   database with the verified 50-table post-migration restore record. Retain
   that ciphertext and the pre-migration ciphertext. Confirm the old cutover
   final digest from the verified database evidence. Take the old stream
   identity from the protected restore record. Quarantine the original
   journal, key and local tip outside runtime mounts. Preserve their bytes
   for review. Treat signatures under the original key as historical material.
2. Apply only migration 0031. It fences the prior release at the database gate
   for this pre-activation state. The migration acquires both ownership locks
   and refuses active connections or an existing cutover outside this scope. Verify that schedules, reminder identities,
   cursor, historic declarations and delivery evidence still match. Use the
   existing scoped cutover reviewer and executor roles.
3. Provision a fresh journal key, journal directory and separate local tip
   directory. Use a separate private mount from the original journal. Run
   the reviewed `daily-cutover.py baseline` and `genesis` commands from the
   [attended cutover procedure](M2_PLANNED_CUTOVER.md), with the same database
   epoch and a newly recorded UUID supplied as `--stream`. Review the new
   baseline against the verified ciphertext and applied migration, then create
   the canonical restore review and a fresh `next-approval.json` with a
   proposed seven-day window. Build the new cutover plan using the verified
   **post-migration** archive. Both ciphertext files must be present in the
   protected archive root.
4. Review exact canonical `replacement-review.json` with fields `old_final`,
   `old_stream`, `pre_archive`, `post_archive`, `new_stream`, `plan_sha256` and
   `operation`. Use the same new operation UUID for the cutover plan. Bind the
   two archive hashes, exact database and approved technical revision. Approve
   the exact replacement review digest and proposed plan while STOP remains.
   The first journal operation on the new stream must be this cutover intent.
   Run the following commands using the separate scoped passfiles and mounted
   custody paths described in the existing cutover procedure.

```bash
cutover prepare-replacement --plan-sha "$PLAN_SHA" --operation "$OPERATION" \
  --replacement-sha "$REPLACEMENT_SHA"
cutover commit --plan-sha "$PLAN_SHA" --operation "$OPERATION"
cutover finish --plan-sha "$PLAN_SHA" --operation "$OPERATION"
```

5. If interrupted, keep STOP. A confirmed database commit can be reconciled by
   `finish` against the exact durable intent. A cancelled or expired intent
   with no committed transition may be resolved with the reviewed cancellation
   path. A database commit or unconfirmed tip requires inspection before
   selecting a response. Never reopen the original stream for authority.
6. Verify the new stream against the retained tip and database cutover marker.
   The old release and cursor remain historical, while the new cursor starts
   from the same value. The new authorization is finalized and parked.
   Qualify the actual relay, calendar publication and maintenance, then verify
   a fresh encrypted recovery point. Live activation requires separate
   approval of the exact new seven-day manifest and custody digests.

For recovery verification use `scripts/m2-cms-decrypt.py` with three protected
file paths and a passphrase supplied by the existing recovery mechanism on
stdin. Send stdout only into an isolated restore pipeline or protected tmpfs.
The helper gives OpenSSL inherited file descriptors and an allowlisted
environment. Recovery key bytes and the passphrase stay out of process
arguments, environment variables and surfaced exception text.

The replacement leaves the existing restore-activation fence in place.
A restored target remains disabled pending the separately reviewed recovery
procedure. Both local tip stores still share Acer's host-loss and whole-host
rollback exposure.
