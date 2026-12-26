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

Use the [single attended personal release procedure](M2_ATTENDED_RELEASE.md)
for host, authority, archive, observer, startup, STOP and rollback. The steps
below describe the custody manifest and mount interface for that procedure.

### Launch custody reference

Use the `ops/daily-custody.yaml` overlay with independent protected mount roots.
The private Compose environment names `DAILY_CUSTODY_ROOT`, `DAILY_JOURNAL_ROOT`,
`DAILY_TIP_ROOT` and `DAILY_RECEIPT_ROOT`. The reviewed launcher sees these at
`/run/daily-custody` (read-only), `/run/daily-journal`, `/run/daily-tip` and
`/run/daily-receipts`. Actual independent custody and storage durability require
separate target review.

Mode-0600 canonical `launch.json` contains `version`, `revision`, `host`,
`approval_sha256`, `epoch`, `expires_at`, `journal_root`, `tip_root` and
`receipt_root`. It expires with the exact daily approval. Place the 32-byte
`journal.key` and separate scoped attestor/operator role files in the read-only
config directory. The receipt directory contains its separately provisioned
`receipt.key`. Keep the independent `head.json` and `custody.lock` in the tip
root. All roots are owner-only. Keys and any credential values remain local.
The activation command and emergency STOP are in the attended procedure.
