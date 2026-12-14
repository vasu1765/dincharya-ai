# Civil worker Level 1 acceptance

Package A uses the networkless PG17 and application images, verified source
export and owned cleanup from the [native smoke launcher](NATIVE-SMOKE.md).
The archive source and all three restores apply the same 56 pinned migrations
as the civil and lunar functional profiles. Each invocation has a 900-second
deadline with 60 seconds reserved for cleanup. A worker child has 300 seconds.
[I-1 template pins and historical evidence](../../../docs/evidence/l1l2/I1-handoff.md)

## Produce the synthetic archive

The separately granted `worker-source` plan starts only the owned PostgreSQL
container and applies the final 56-migration chain.
It verifies the migrated cluster identity and checks actual rows in every
`beta` table in dump scope before seeding. Any rows outside the five reviewed
exclusions stop the run, including rows created by migration triggers. It applies the plan-pinned
[synthetic seed](fixtures/worker-source.sql), and leaves the gateway and worker
roles parked with no login or session. It captures `beta.cutover_baseline()`
through a direct `personal_backup` login, then uses `pg_dump` to write a custom
data-only archive of the `beta` schema. The dump excludes table data for
`beta.lunar_reference`, `beta.monthly_dashami_calendar`, `beta.lunar_rule_member`,
`beta.lunar_profile_scope` and `beta.pre_activation_key_fence`. The last three
are conditional migration backfills. The target migrations supply those rows.
The e0036 and e0037 migration statements add no exclusions. The dump includes
the empty `beta.gregorian_occurrence_edit` table-data entry.
The launcher runs `pg_restore --list` and `pg_restore --data-only --no-owner
--no-privileges --file=-` against the same raw bytes inside the owned container.
The latter writes SQL to stdout for review. The launcher publishes the archive,
source baseline JSON, TOC and `archive-review.sql` after verified cleanup and
reports a SHA-256 for each file. Review SQL output is limited to 4 MiB.

Use the [civil launcher bootstrap](NATIVE-FUNCTIONAL.md#plan-and-attended-command)
to set `rev`, `repo` and `launcher` from the independently reviewed candidate.
Render the source plan offline, compare the seed and template pins, and obtain
its own exact owner grant. Set `review_dir` to an empty absolute mode-0700
directory outside every Git checkout and all personal state.

```bash
python3 -I -B -c "$launcher" plan --plan-mode worker-source --candidate "$rev" --repo "$repo"
```

```bash
UAT_ISOLATED_ALLOW=disposable-only UAT_ISOLATED_PLAN_SHA256="$source_approved_sha" \
  python3 -I -B -c "$launcher" native-worker-source --candidate "$rev" --repo "$repo" \
  --worker-source-out "$review_dir"
```

## Independent archive review

Require source exit 0, the owned PostgreSQL ID removed, empty scoped inventory
and successful removal of the private run root. Review and record the following
before asking the owner to adopt the SQL-seeded fixture.

- **TOC** — Check `archive-toc.txt` from the source invocation. Review `beta`
  table-data and sequence-set entries, including `beta.gregorian_occurrence_edit`
  and the five exclusions above. The validator allows the archive session metadata
  entries `ENCODING`, `STDSTRINGS` and `SEARCHPATH` when listed.
- **Rows** — Inspect the published `archive-review.sql` as text without replaying
  it. Require exactly one ordinary enabled synthetic authority
  with owner `900000000101`, bot `900000000102` and a five-minute lookback.
  Require its one legacy daily release with cursor zero, and the single active
  revision-one at-start rule `UAT Archived Missed` at 09:00 IST on 1 January
  2026. Confirm request ID 1, one enabled generation-one occurrence, and one
  pending slot due at the occurrence with zero attempts and empty lease,
  retry and receipt fields. Compare every seeded value to the seed SQL.
  All other table-data entries should be empty.
- **Sequences** — Match the occurrence and slot IDs and sequence values to
  the fresh seed. Each has value 1 with `is_called=true`. Check the untouched
  sequences, including cutover generation at 1 with `is_called=false`.
- **Baseline** — Inspect `cutover-baseline.json` from the direct backup login.
  Match the disposable database and source system identifier, synthetic
  epoch, owner, bot, cursor and prior daily digest to the source evidence.
  Record its `history_sha256` for the restore plans. The target has its own
  system identifier and independently recomputes the beta history hash.
- **Digests and storage** — Record the immutable source candidate, ordered
  migrations, seed, source plan, raw dump, TOC, baseline-file, review SQL and
  history SHA-256 values. Keep `civil-worker.pgcustom` (at most 1 MiB), the TOC,
  the baseline and the review SQL in the owned mode-0700 directory
  outside Git with mode-0600 files. The owner adopts the reviewed raw archive
  and history pair before granting any restore profile.

## Restore and worker cases

The launcher requires `/usr/bin/openssl` with OpenSSL 3.0 or newer. It checks
the version, creates a temporary CMS recipient, encrypts with AES-256-GCM,
and decrypts and compares the result against the approved raw dump pin. It
removes the ephemeral private key after decryption and feeds the verified
bytes to `pg_restore --list`. The launcher checks the required table-data
entries and the five exclusions before a single-transaction `pg_restore` on
the verified bytes. The child receives the matching CMS artifact. `WORKER-BIND`
reports the reviewed raw dump pin separately from the CMS digest used by the
actual cutover.

Use the raw archive and history digests produced on the 56-file chain. The
target backup session checks the restored history and synthetic identities.
A separate administrator observes the archived rows, closed runtime sessions,
parked commit and final SQL rows, and checks that the Gregorian occurrence-edit
table starts empty. The harness runs `PlannedCutover` before
opening runtime sessions, then checks `assert_daily_binding`, binds the real
runtime and starts the approved daily gate.

| ID | Evidence required |
| --- | --- |
| `WORKER-BIND` | Verified raw and CMS digests, restored history, parked cutover, final journal record and matching epoch, release and progress rows. |
| `WORKER-MISSED` | The archived slot is beyond the real five-minute lookback. The claim policy cancels it without a lease, send or receipt. |
| `WORKER-DUE` | Early no-send, then a due claim, two-minute lease and durable reservation before the synthetic request. The positive receipt, journal outcome and SQL finish bind to the same attempt. The later slot stays pending. |
| `WORKER-DUPLICATE` | Repeat sends nothing and changes no rows. During the original lease a competing worker cannot acquire the advisory lock. |
| `WORKER-CANCELLED-STALE` | Signed dispatcher cancellation and replacement leave the original, now-due slots canceled at the exact old occurrence and revision. |
| `WORKER-INTERRUPTED` | A bounded interruption stops before SQL finish after durable sent evidence. After reopening the worker, a tick sends nothing. The harness verifies the exact lease deadline is still in the future and explicitly finishes that lease with the authenticated receipt. |
| `WORKER-PRE-SEND` | A recorder passed to the real `RuntimeCustody.worker` raises before issuing a request. SQL and journal record `uncertain` with the reservation retained, `recording_ready=false` and no positive receipt. The reopened worker is fenced. |
| `WORKER-UNKNOWN` | The recorder issues one synthetic request and raises before returning a response. SQL and journal record `uncertain` with the reservation retained, `recording_ready=false` and no positive receipt. The reopened worker is fenced. |

The reviewed receipt path refuses the two fenced outcomes because neither
has authenticated positive evidence. The released runtime has no
authenticated pre-send rejection for a recorder exception. That is a
product limitation. Lease expiry, transition to uncertain, and reviewed
receipt-permit reconciliation with authenticated sent evidence are outside
the still-live lease finish case. See the
[separate recovery receipt rehearsal](../../../tests/native_recovery_receipt.py).

The [civil-worker manifest](worker-functional-manifest.json) covers the normal
worker and interrupted finish. The two fencing cases each need a fresh
cluster because an uncertain result fences further claims. Their manifests
are [civil-worker-pre-send](civil-worker-pre-send-manifest.json) and
[civil-worker-unknown](civil-worker-unknown-manifest.json). Every invocation
repeats the independently observed bind and missed-slot cases.

The fixture anchors its due minute to PostgreSQL time at the start of
`prepare()`. The normal profile puts early, due, duplicate, canceled and stale
checks around the first due minute and interruption in the next minute.
Each fencing profile needs just one due minute. The first wait is bounded to
130 seconds, the adjacent wait to 65 seconds and the committed gate wait to
25 seconds. Admission reserves 30 seconds beyond the last due boundary and
keeps five seconds inside the outer child limit for startup. Ticks that should
send must start within 30 seconds of the relevant due time. The no-send ticks
check the 15-second margin before the next relevant slot or lease boundary.
The fenced restart checks the inspection refusal within the remaining child
budget. The harness fails closed on expired margins or a crossed IST date.
The oracles check exact SQL row
deltas, unrelated rows, journal and tip authentication, and receipt inventory.

## Exact restore plans and attended commands

Set `raw_sha` and `history_sha` to the separately reviewed pins. In the same
reviewed bootstrap, set `profile` to each of `civil-worker`,
`civil-worker-pre-send` and `civil-worker-unknown` in turn. Render and review
each plan and obtain a separate exact owner grant for each digest.

```bash
python3 -I -B -c "$launcher" plan --plan-mode "$profile" --candidate "$rev" --repo "$repo" \
  --worker-archive-sha256 "$raw_sha" --worker-history-sha256 "$history_sha"
```

```bash
UAT_ISOLATED_ALLOW=disposable-only UAT_ISOLATED_PLAN_SHA256="$approved_sha" \
  python3 -I -B -c "$launcher" "native-$profile" --candidate "$rev" --repo "$repo" \
  --worker-archive-sha256 "$raw_sha" --worker-history-sha256 "$history_sha" \
  --worker-archive "$review_dir/civil-worker.pgcustom"
```

Require every result in each manifest to pass, both owned container IDs to
be removed and the private run root to be removed. The evidence covers
PostgreSQL and the released worker with synthetic transport. Telegram
acceptance has its own profile.
