# OPS-003 local checkpoints and attended operations

The checkpoint service is an attended, local implementation. It takes an
explicit IST clock and a database adapter that owns the maintenance fence
throughout a read-only, exact dump. It requires a protected STOP marker,
the exact database epoch, no poller or worker, and the same independently
observed database operation head before and after encryption. A deterministic
stream/date identity allows one committed journal checkpoint for the day.
At the configured time it durably writes a CMS AES-256-GCM ciphertext,
verifies its SHA-256, and appends and pins the matching journal checkpoint.
A repeat returns the already verified ciphertext. A changed or unconfirmed
database snapshot can leave a local ciphertext for inspection and earns no
checkpoint record.

Retention plans seven newest *verified dates* and four newest *verified ISO
week representatives* using the journal, not mutable filesystem modification
times. One ciphertext can serve both policies. A corrupt or missing verified
ciphertext stops planning. The API returns candidate ciphertext names for
review and performs no deletion. Authority history and unrelated files are
outside this contract. A read-only replica port verifies ciphertext bytes
against their digest. Its acceptance adapter uses local synthetic files.

27 focused tests passed. They include an actual ephemeral CMS round-trip,
wrong certificate and missing STOP refusal, live or changed snapshot
rejection, same-day idempotence, ciphertext-only retention and journal
integrity. Derived evidence remains journal-bound. Native REC-006 separately
verified PostgreSQL restore, two interruption cases and receipt continuity.
The historical supervised acceptance covers restart, overdue and quarantine
behavior on its accepted revision. It supplies no physical test verdict for
the new release.

## Attended provisioning before personal beta

1. Record the exact release SHA and checksum register, Docker daemon, PG17,
   application and n8n images, approved local network topology and inactive
   relay digest. Record the final source-disposition decision. Use an isolated
   target with `STOP` present. Confirm current authority and history through
   the approved operator process before editing or retiring an older target.
2. Provision separate direct logins for the gateway, worker, attestor, operator,
   backup and observer. Keep the publisher and reviewer separately controlled.
   Grant the runtime role only to the reviewed gateway, worker, attestor and
   operator. Never copy test memberships. Use owner-only role files, the exact
   host and revision, and the previously approved signed relay and TLS pins.
3. Provision owner-only custody mount roots separate from the operator root.
   The Compose overlay maps the read-only config to `/run/daily-custody` and
   the writable journal, independent tip and receipt storage to `/run/daily-journal`,
   `/run/daily-tip` and `/run/daily-receipts`. Configure `DAILY_CUSTODY_ROOT`,
   `DAILY_JOURNAL_ROOT`, `DAILY_TIP_ROOT` and `DAILY_RECEIPT_ROOT` in the reviewed
   private Compose environment. Qualify the actual separate media and failure
   domains. Two directory names on one disk do not provide host-loss custody.
   Use the reviewed segmented journal, a separately witnessed exact `head.json`
   and private `custody.lock`. Keep the journal and receipt authentication keys
   distinct, the independently controlled restore signing key separate from the
   backup destination, and the backup decryption key outside routine operation.
4. Before selecting a backup window, qualify the exact local PG17 backup client
   and separate `personal_backup` passfile. Configure the pinned certificate
   and private ciphertext spool. The `ParkedPostgres` and `PgDump17` ports use
   the same endpoint and an exported read-only snapshot. Establish a real
   attended maintenance cadence and run the required full scrub at least every
   24 hours while parked. Use `daily` at the reviewed IST time. Use `health`
   through `personal_observer` and independently observe outages. Verify each
   archive in a fresh disabled cluster before signing its restore review.
   Give the retention planner the trusted reviewer public key and authenticated
   evidence. The planner retains seven approved dates and four ISO-week
   representatives and performs no deletion. Qualify any later scheduler,
   deletion or off-device storage separately.
5. Recheck the selected host's power/lid, storage and physical recovery. Compare
   all histories and scoped roles on the isolated candidate through migration
   0029. Verify `STOP`, dropped owner locks, unconfirmed/overdue journal fences
   and rollback limits. For real algorithm dates, record isolated scientific
   review and separate publication authorization for the exact scope and
   provenance. Future publisher inventories are optional diagnostics.
6. Ask the owner to approve the exact release window, revision, approval digest
   and custody manifest. `launch.json` is canonical JSON with `version`,
   `revision`, `host`, `approval_sha256`, `epoch`, `expires_at`, `journal_root`,
   `tip_root` and `receipt_root`. It is mode 0600 and expires with the daily
   approval. The operator supplies the SHA-256 of the exact bytes. Place the
   32-byte `journal.key` and the scoped attestor/operator role files in the
   read-only config directory. The separate receipt directory contains its
   independently provisioned `receipt.key`. All three state roots are private.

Only after the scoped owner decision and readiness checks, release STOP for that
exact attended activation. The existing launcher command takes the additional
reviewed custody digest. Keeping STOP or an invalid custody input prevents
activation. Recreate the owner-only STOP file to stop newly initiated transport,
then verify process exit and released ownership locks. Inspect any uncertain
lease and retain its ledger. Do not start a replacement from an uncertain state.

```bash
bash scripts/daily-host.sh "$REV" "$ENVFILE" daily "$CUSTODY_SHA256"
install -m 600 /dev/null "$OPERATOR_ROOT/STOP"
```

For rollback, preserve the upgraded database and complete authority history.
Restore a reviewed encrypted checkpoint into a fresh fenced candidate, validate
the trusted journal, reconcile negative authority and exact receipts, and renew
the epoch. An old binary against the migrated schema, extra role grants or
journal truncation would bypass the reviewed recovery boundary. Future restored
schedules require fresh owner authorization. Actual production custody, host
qualification and scheduled operation remain distinct approval decisions.
