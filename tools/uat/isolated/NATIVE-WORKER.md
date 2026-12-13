# Civil worker Level 1 acceptance

The [worker manifest](worker-functional-manifest.json) is the mandatory result set for Package A. The profile uses the same networkless PG17 and application images, source export, 53 migration pins, resource limits and immutable-ID cleanup as the civil smoke. The launcher's overall deadline is 900 seconds, including 60 seconds reserved for cleanup. The application child has 300 seconds. [Native smoke launcher](NATIVE-SMOKE.md)

## Reviewed archive inputs

Provision one inventoried synthetic custom-format, data-only PostgreSQL dump named `civil-worker.pgcustom` under a dedicated absolute mode-0700 directory outside Git. The file must be owner-only, regular, at most 1 MiB, and must pass the reviewed SHA-256 pin. Use an actual `pg_dump -Fc --data-only` from a parked disposable source. Review the dump's table-data and sequence entries and the independently observed source history. Keep the dump out of Git. Package A supplies the restore path and archive contract. The worktree contains no reviewed dump that meets this contract.

The source must carry the ordinary enabled synthetic authority for owner `900000000101` and bot `900000000102`, five-minute lookback, and one legacy daily release with cursor zero. Include one active, revision-one, at-start one-off titled `UAT Archived Missed` with one enabled occurrence and its original pending, unattempted slot. Capture it after the due time has naturally passed by more than five minutes. Preserve the IDs and sequence positions. Use an archived approval request ID below 40,000 and a source whose cutover sequence has never been used. The archive contract excludes other scenarios, UI receipts, journal operations, cutover and recovery artifacts, and personal data. Independently capture `beta.cutover_baseline()` as `personal_backup` on the source with the matching ordered schema. Bind its `history_sha256` and the dump hash in the same archive review. Use the prior baseline and exact-archive review procedure as the authority reference. [Planned cutover runbook](../../../docs/M2_PLANNED_CUTOVER.md)

The launcher uses host OpenSSL to create an ephemeral synthetic CMS recipient in its private run directory, encrypts with AES-256-GCM, decrypts, checks the reviewed dump hash again, and feeds those verified bytes to a single-transaction `pg_restore` in the owned container. The same CMS bytes reach the application child for the cutover archive check. A direct backup session on the restored cluster verifies the history and synthetic identities. A separate administrator connection checks the exact archived rows, absence of gateway and worker connections at cutover, and the commit and finalization rows independently of the reviewer and executor. The child then opens runtime sessions, checks `assert_daily_binding`, calls `bind_runtime`, and starts the approved daily gate. The archive, restore, cutover and runtime stay in the disposable boundary.

## Mandatory results

| ID | Evidence required |
| --- | --- |
| `WORKER-BIND` | Reviewed archive metadata and actual restore, parked commit through `PlannedCutover`, matching journal final record and exact epoch, release and progress rows. Runtime binds after finalization. |
| `WORKER-MISSED` | Real PostgreSQL time exceeds the archived slot's five-minute lookback. The existing claim policy cancels it without a lease, send or receipt. |
| `WORKER-DUE` | Actual early no-send tick, then claim, two-minute lease and reservation before the synthetic request. Exact positive receipt, journal outcome and SQL finish. The later slot stays pending. |
| `WORKER-DUPLICATE` | The repeated tick changes no rows and makes no request. During the original lease, a second direct worker session fails to acquire the advisory lock. |
| `WORKER-CANCELLED-STALE` | Confirmed cancellation and replacement leave their original, now-due slots cancelled at the exact old occurrence and revision. The signed dispatcher performs both decisions. |
| `WORKER-PRE-SEND` | A synthetic transport raises `NotAccepted` before the recorder. The fixture adapter authenticates this bounded rejection using the existing `JournalDelivery` outcome. SQL clears the lease and makes the slot retryable after 30 seconds. The immutable reservation remains and the positive receipt vault is unchanged. |
| `WORKER-INTERRUPTED` | A bounded interruption stops at the final worker SQL call, after a positive receipt and durable journal and SQL outcome. Close and reopen the worker backend. The replacement worker makes no request and the existing exact finish settles the still-live lease from the authenticated receipt. |
| `WORKER-UNKNOWN` | The recorder sees one synthetic request and the injected timeout hides its response. SQL and journal quarantine the outcome. A reopened backend fails recording readiness and its claim is denied. The reviewed receipt API refuses this outcome and the slot remains uncertain. |

The fault cases are labeled in the report. The interruption covers a worker session restart while the exact lease remains live. The earlier disabled-epoch receipt rehearsal retains its separate evidence for the restored historical case. [Native recovery receipt rehearsal](../../../tests/native_recovery_receipt.py)

After the missed slot is checked, the live cases use two adjacent real due minutes. The first combines the early, due, duplicate, canceled and superseded checks. The second combines the three faults. The first wait is bounded to 130 seconds, the adjacent wait to 65 seconds, and the just-committed gate wait to 25 seconds. The actively delivered rule's second slot lies beyond both windows. Schedule setup and early ticks require at least 15 seconds before their relevant boundary. The later fault checks must begin while the rejection's 30-second backoff is still active. Insufficient time or a crossed IST date boundary fails the profile. Each case uses independent read-only SQL with exact row deltas or unrelated-table fingerprints, authenticated journal and tip checks, and positive-receipt inventory checks.

## Exact plan and attended command

Set `rev` to the reviewed immutable candidate. Set `raw_sha` and `history_sha` to the two reviewed fixture pins. Render from the reviewed bootstrap using the [civil launcher procedure](NATIVE-FUNCTIONAL.md#plan-and-attended-command), where `repo` is the local Git source and `launcher` selects the reviewed module.

```bash
python3 -I -B -c "$launcher" plan --plan-mode civil-worker --candidate "$rev" --repo "$repo" \
  --worker-archive-sha256 "$raw_sha" --worker-history-sha256 "$history_sha"
```

After independent Package A review and fresh exact owner authorization, use the returned approval digest and the exact reviewed archive. The plan command reads only the pins and the immutable Git source.

```bash
UAT_ISOLATED_ALLOW=disposable-only UAT_ISOLATED_PLAN_SHA256="$approved_sha" \
  python3 -I -B -c "$launcher" native-civil-worker --candidate "$rev" --repo "$repo" \
  --worker-archive-sha256 "$raw_sha" --worker-history-sha256 "$history_sha" \
  --worker-archive "$archive_path"
```

Accept only when all eight results pass and both owned container IDs and the private run root are verified removed. The result covers real database and worker behavior with synthetic in-memory transport. Telegram acceptance requires its dedicated profile.
