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

1. Verify the exact reviewed release, accepted images and migration register.
   Stage an isolated target with STOP in place. Record daemon/host identity,
   the local storage location, health query and exclusive gateway/worker fences.
2. Agree custody for the journal key, independently placed monotonic tip,
   separately authenticated receipt evidence and the offline archive
   decryption key. Qualify the actual local filesystem's durability and
   power-loss handling. Keep all private keys outside Git and application logs.
3. Provision narrowly scoped reviewer/publisher and independently controlled
   attestor/operator roles. Never copy test memberships. Require the approved
   launcher to provide the real custody and maintenance ports explicitly.
   The unconfigured launcher remains fail closed.
4. Choose a daily local backup time and approved ciphertext destination.
   Capture while parked. Keep one verified archive and exact checkpoint
   lineage from before the change. Compare the restored migration and
   history evidence in a fresh cluster with disabled authority. Validate any
   future off-device mechanism separately before enabling transfer or deletion.
5. Recheck Acer AC power and closed-lid behavior in a separately attended
   window, or obtain an explicitly scoped temporary operational decision.
   Linux VPS operation needs fresh host/daemon pins, a private Linux volume
   and the same local role and custody contracts. No Windows startup tasks,
   file sharing or platform-dependent storage assumptions are required for
   the application contract.
6. Obtain the exact owner-approved activation and profile scopes before
   permitting the manual startup. Use STOP to stop new transport, allow the
   controlled process to settle or quarantine an in-flight operation, and
   verify the aggregate health and released locks before another approval.
   Restored future schedules require fresh authorization.

For rollback, preserve the upgraded database and complete authority history.
Restore a reviewed encrypted checkpoint into a fresh fenced candidate,
validate the trusted history, reconcile negative authority and receipts,
and renew the epoch. A binary downgrade or extra role grants would break the
recovery boundary. Production launcher and maintenance-adapter provisioning,
independent storage, physical testing and backup deletion remain outstanding.
