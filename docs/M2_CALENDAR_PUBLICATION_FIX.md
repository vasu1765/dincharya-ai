# Complete the parked lunar publication inventory

The accepted algorithm artifact hashes its forecast rows as
`candidate_sha256`. Fifteen ordinary Delhi monthly pairs produce identical
forecast rows in Amanta and Purnimanta for the reviewed finite window. Their
profile digests still differ because the profile binds convention, rule, dates,
astronomical inputs and provenance. Migration 0032 preserves the published
artifacts and treats candidate digests as shared algorithm evidence. The
qualification/version and profile/version uniqueness rules, epoch checks, expiry,
withdrawal, and exact publisher checks remain. Direct-evidence grants still
enforce unique candidate/version pairs.

## Exact owner-reviewed continuation

1. With STOP present, verify the approved candidate, checksum manifest,
   daemon/image pins, custody, parked database and latest verified ciphertext.
   Preserve all three prior verified recovery points. Compare the database to
   the private recovery record before applying only migration 0032.
2. Inspect the existing failed `grant_authorization` using its exact operation
   UUID, epoch, authenticated intent digest and retained tip. Compare the
   durable attestation and operation outcome. Prepare an owner-only canonical
   `grant-abort-review.json` containing only `operation`, `intent_sha256`,
   `expected_tip_sha256`, `epoch` and `stream`. Obtain approval of its exact
   digest as part of the corrective-delta review.
3. Use the pinned application image on the internal DB network with the
   reviewed code mounted read-only. Mount the operator STOP directory,
   replacement journal, retained tip, and a private custody directory
   containing the journal key, reviewed record and narrowly scoped attestor
   and operator libpq passfiles. Run `scripts/reviewed-grant-abort.py` with
   `--state`, `--custody`, `--journal`, `--tip` and `--review-sha`. It
   reconciles a matching committed operation when present. Otherwise it
   serializes against grant execution and commits an immutable denial before
   appending the abort. The same approval can finish the exact interrupted
   step. If any evidence disagrees, keep STOP and inspect the history.
4. Verify the original 30 Amanta profiles against their exact existing grants.
   Publish the remaining reviewed Purnimanta artifacts through new journaled
   reviewer and publisher operations. Verify the full 30-by-two inventory and
   the explicit date window. Keep each profile's exceptional dispositions and
   qualification limits. Record zero unresolved attestations after excluding
   exact committed operations and durable aborts. Startup also checks the
   authenticated journal for unresolved operations before opening transport.
5. Create a fresh, restore-verified encrypted archive and use the existing
   planned cutover procedure for a fresh proposed seven-day authorization.
   Verify the cursor, schedule and slot identities across renewal. The former
   seven-day proposal remains historical. Use the exact replacement journal
   and tip directories. Verify the new custody and activation digests for
   separate approval before releasing STOP.

## Host and maintenance checks

The launcher compares the mounted release with `git archive`, so use a
reviewed source export without Git worktree metadata. Update the active private
Compose values to reference the **replacement** journal and tip. The former
paths remain quarantined. Preserve the dedicated n8n store and all seven
retention settings. Verify the model provider stays disabled.

The Acer inspection found the pinned PG17 dump tool in the PostgreSQL
container. The WSL host did not expose a PG17 dump executable. For attended
03:30 IST maintenance use the reviewed parked adapter and the container's
pinned `pg_dump` with the backup role and the adapter's exported snapshot.
The populated disposable runner exercises the internal observer, matching
snapshot and dump stream, local encryption, exact checkpoint and abort-history
binding, full integrity scrub, separate fenced restore and signed retention
eligibility. Use the actual protected read-only observer on the dedicated
Docker network. A plain ciphertext restore without a checkpoint binding does
not qualify the maintenance run. Automated maintenance and deletion remain
separately authorized. Actual first maintenance and elapsed service
availability are part of the personal operating period.

The offline bundle inventory is deliberately fixed to the finite incident
window of 4 December 2026 through 15 March 2027 IST inclusive. It uses the
approved astronomy interpreter, public kernel, pinned wheels and reviewed
evidence matrix. Later production coverage needs its own bounded, reviewed
forecast inventory.
