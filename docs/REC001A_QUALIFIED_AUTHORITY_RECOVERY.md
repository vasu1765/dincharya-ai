# REC-001A — qualified-authority and durable recovery design

Base revision: `89310eba940d0951449a131224ab3de48228fa3f`.
Status: design only. No migration, runtime change, backup access or recovery
execution is authorized.

## 1. Current boundary and threat model

The present encrypted dump authenticates ciphertext bytes, not recency. The
Drive adapter verifies an immutable upload and read-back, but remains
unqualified and provides no journal ordering or compare-and-swap authority.
`beta.fence_restore()` disables authority, creates a fresh epoch, expires pending
proposals, cancels pending slots and quarantines `sending` work. Those are useful
first steps, but the dump still restores one consistent historical view of all
tables. A later withdrawal, grant version, approval or delivery can disappear
with that view.

Protect against:

- operator selection of an older but authentic encrypted dump;
- PostgreSQL crash or rollback after an external side effect;
- interruption between PostgreSQL and journal writes;
- deletion, truncation, reordering or forking of a local journal;
- complete Acer loss with only the last off-device checkpoint available;
- accidental concurrent recovery on two hosts.

The trusted writer is the reviewed host process and its journal key. A hash chain
alone does not stop an attacker restoring an older valid journal prefix. A host
attacker with the journal signing key can forge until that key is revoked. Full
rollback detection therefore needs an independently retained monotonic head;
complete-host-loss recovery also needs off-device evidence or mandatory manual
review. This design does not claim Byzantine consensus, Telegram idempotency or
atomicity across PostgreSQL, a filesystem and Telegram.

### Required invariants

1. A journal withdrawal or revocation always wins over an older profile row.
2. Restored grants and approvals never authorize side effects automatically.
3. A finally delivered reminder key is never sent again, across recovery epochs.
4. A send without a verified final receipt remains quarantined, never retried as
   though it had definitely failed.
5. Missing, stale, invalid or divergent history disables recovery activation.
6. No process becomes active merely because a dump restores `enabled=true`.

## 2. Minimum durable authority history

Use one deployment `stream_id` and a canonical append-only record format. Each
record needs only:

- format version, `stream_id`, monotonic `sequence`, `recovery_generation`,
  previous-record hash and an authentication tag;
- operation UUID, event type and `INTENT`, `COMMIT`, `ABORT`, `OUTCOME`,
  `CHECKPOINT`, `EPOCH` or `ACTIVATE` phase;
- writer epoch/role, event time for display only, and the matching PostgreSQL
  operation UUID stored in the same transaction as the mutation;
- typed object identity and exact digests needed to compare with restored rows;
- a superseded operation/generation reference where applicable.

Do not store tokens, schedule text, qualification artifacts or plaintext receipt
payloads. Keep necessary receipt identifiers only in encrypted history, or their
keyed digests plus a reference to separately retained evidence.

Minimum typed events are:

| Event | Stable identity and payload digest |
| --- | --- |
| Grant authorized | profile, qualification and candidate digests, authorization version, exact expiry |
| Profile published | profile digest and consumed qualification/version |
| Profile withdrawn | profile digest and permanent withdrawal operation; no later positive event may override it |
| Approval consumed | authority epoch, proposal/change UUID, request and revision, accept/reject outcome, preview/receipt digest |
| Reminder claim/intent | deployment stream, rule UUID, occurrence start and offset, attempt lease and number |
| Reminder outcome | the same attempt identity plus sent/rejected/uncertain outcome and receipt evidence digest |
| Checkpoint | database operation head, journal sequence/hash, dump ciphertext digest and previous checkpoint |
| Epoch/activation | old and new epochs, recovery generation, archive/checkpoint identity, reconciliation result and owner authorization digest |

Publication dedupe uses qualification digest plus version. Approval dedupe uses
epoch, proposal/change and revision. Reminder final-delivery dedupe uses
`stream_id/rule UUID/occurrence start/offset`, not a reassignable bigint or lease.
An intentionally new owner-created rule UUID is new work; epoch renewal alone
does not make an old occurrence eligible again.

### Independent monotonic checkpoint

Every backup and every remote journal segment needs a small authenticated head:
`stream_id`, recovery generation, sequence, head hash, prior checkpoint hash and
ciphertext digest. The owner retains the latest expected head independently of
the Acer and the storage folder. Sequence equality alone is insufficient: hash,
generation and predecessor must also match. A missing, older or divergent head
is a recovery stop, not a prompt to choose the newest-looking file.

## 3. Architecture options

| Option | Guarantees with an intact, verified head | Cannot guarantee |
| --- | --- | --- |
| Separate authenticated append-only local journal on Acer | Detects PostgreSQL rollback; reconciles withdrawals, grants and consumed approvals; suppresses recorded deliveries; identifies interrupted operations | Survival of Acer loss, or rollback of both database and journal without an independent head |
| Encrypted off-device journal, synchronously uploaded and read back | Can retain the same history through complete host loss up to the acknowledged remote record | Atomic Telegram/DB outcomes, remote ordering/deletion protection without a monotonic anchor, or safe use of the unqualified Drive adapter |
| Existing encrypted backups plus independent monotonic checkpoints | Proves which checkpoint is expected; detects stale/mismatched restore; supports bounded manual recovery to that checkpoint | Any event after the checkpoint; automatic duplicate prevention or automatic reactivation after complete host loss |
| Another table in the same PostgreSQL dump | Useful as an operation-UUID mirror for reconciliation | Any history surviving restoration of that same dump |
| A second PostgreSQL replica/WAL receiver | Can reduce recovery lag when independently hosted and fenced | Current availability: ThinkPad is unavailable; local replicas do not survive host loss; no automatic Telegram reconciliation |
| Telegram receipts or owner memory as the sole journal | Can supply positive evidence for individual uncertain deliveries | Complete grant/withdrawal/approval history or proof that no other message was sent |

The existing CMS archive, digest-addressed filename and upload read-back are
useful checkpoint building blocks. They do not establish that the copy is the
latest. Neither a Drive folder listing nor file timestamp should become an
authority ordering mechanism.

## 4. Recommended minimal architecture

Adopt a **local write-ahead authority journal plus independently headed encrypted
checkpoints, with fail-closed manual recovery as the default**.

1. Keep the local journal outside the PostgreSQL data directory and outside its
   backup/rollback boundary. Authenticate records and fsync each write. Retain
   journal key custody separately from the database credentials.
2. Mirror only operation UUIDs and object digests in PostgreSQL transactions so
   restored rows can be matched to journal events.
3. During a fenced backup, stop new authority/delivery work, record the database
   and journal heads, create and verify the encrypted dump, then authenticate and
   independently retain the checkpoint head. Resume only after the checkpoint is
   complete; an interrupted backup does not advance the durable head.
4. Replicate encrypted journal segments off-device when a destination is
   separately approved and qualified. Until then, an off-device checkpoint is a
   rollback detector and manual recovery anchor, not a synchronous journal.
5. On every startup and restore, compare deployment stream, recovery generation,
   database epoch, database operation head and independent journal checkpoint.
   Any mismatch enters recovery with gateway, worker, reviewer and publisher
   disabled.

This is the smallest design using current infrastructure without claiming
continuous off-device durability. If unattended recovery after complete Acer
loss is required, a synchronous qualified off-device journal is mandatory;
current ingredients cannot honestly provide that guarantee. No new paid service
is required for the recommended manual mode.

### What complete host loss means

- **Intact off-device journal and head:** reconcile through the last verified
  remote record; later local-only records are an unknown window and remain
  fenced. Send intents without final outcomes are uncertain.
- **Checkpoint only:** restore that exact dump, renew the epoch, invalidate all
  restored grants and approvals, fence all profiles and schedules, and quarantine
  the entire post-checkpoint window. The owner must reauthorize desired future
  work. There is no automatic reminder replay.
- **No verified checkpoint or journal:** do not activate the restored database.
  Preserve it read-only for inspection and rebuild authority through fresh
  reviewer and owner decisions.

## 5. Transaction and crash consistency

### Authority mutations and approvals

Under the existing operation-specific PostgreSQL lock:

1. Append and fsync the journal `INTENT` before committing the mutation.
2. In one PostgreSQL transaction, write the mutation and its operation UUID.
3. Commit PostgreSQL, then append and fsync `COMMIT`; commit `ABORT` on known
   failure. Strict remote mode acknowledges the required remote phase before
   reporting success or permitting a dependent external side effect.

An intent without a final record is never assumed successful. Positive events
(grant, publication, activation) remain fenced. Negative events (withdrawal,
revocation) cause the affected object to remain fenced pending explicit
reconciliation. A journal `COMMIT` without the restored database mutation does
not recreate positive authority; it requires fresh review. A database mutation
ahead of the journal is likewise fenced rather than silently repairing history.

### Outbound reminders

1. Commit the claim/lease in PostgreSQL, then durably record `SEND_INTENT` with
   the stable delivery key before calling Telegram. Strict remote mode needs the
   remote intent acknowledged before the call.
2. Call Telegram at most once for that lease.
3. For a definite sent response, durably journal the final delivery and receipt
   evidence **before** marking the database slot sent. Thus a crash between those
   steps leaves a database uncertain slot but a durable duplicate-suppression
   record. If the final journal write fails, record database uncertainty and do
   not resend.
4. Journal uncertain or definitely rejected outcomes before their database
   finish. Only positive receipt evidence may resolve an uncertain outcome as
   sent. Definite rejection follows the existing bounded retry policy; uncertain
   outcomes never enter that retry path.
5. A restored pending/sending slot with a final journal delivery is marked
   reconciled-sent without transport. An intent-only or missing-history slot is
   quarantined. No restored slot is sent merely because its due time is past.

Checkpoints and journal segments require atomic rename/link publication after
fsync, including the containing directory where supported. Truncated records,
bad authentication, sequence gaps or competing valid heads invalidate the whole
candidate history; never silently drop a suffix.

## 6. Fail-closed reconciliation and owner reauthorization

1. **Isolate.** Stop both runtime roles and keep publication roles disabled;
   preserve the source volume, selected archive, journal and checkpoint evidence.
   Never run Acer and VPS against independent active copies.
2. **Authenticate and align.** Verify exact archive bytes, stream, recovery
   generation, epoch and monotonic heads. Select no fork automatically.
3. **Renew authority.** Keep `enabled=false`, create a new random database epoch,
   increment the journal recovery generation and link it to the prior epoch and
   archive. Existing restore fencing expires pending proposals and quarantines
   sending work; new approvals must use the new epoch.
4. **Apply only conservative facts.** Reapply withdrawals/revocations as
   tombstones; fence consumed or superseded grants; consume restored approval
   origins; install final delivery dedupe markers; quarantine unresolved sends.
5. **Do not recreate positive authority.** A restored publication grant is stale
   after recovery even if its wall-clock expiry remains valid. Publication needs
   fresh reviewer authorization for the exact reviewed bytes. A publication
   missing from the dump also needs fresh review, not journal-only insertion.
   Consumed accept or reject decisions never become a fresh approval.
6. **Review future schedules.** Keep restored future slots disabled. Present the
   owner with exact profiles, rules and occurrences retained, fenced or missing.
   Desired appointments receive fresh epoch-bound previews and decisions.
7. **Resolve uncertainty separately.** An uncertain reminder requires verified
   receipt evidence and the existing operator reconciliation contract. Owner
   reauthorization of schedules is not evidence of delivery.
8. **Activate once.** Record the completed reconciliation and explicit owner
   activation in both the database and journal. Startup rechecks their equality;
   interruption before a matching activation leaves the deployment disabled.

## 7. Isolated acceptance matrix

All cases use synthetic identities, invented receipts, an isolated PG17 cluster
and local encrypted storage. No live Telegram or Drive access is needed.

| Case | Fault/injection | Required result |
| --- | --- | --- |
| Pre-withdrawal restore | Backup before withdrawal; journal contains later withdrawal | Profile is tombstoned before lookup/projection; no reauthorization or publication replay |
| Post-grant restore | Backup between grant and publication; versions before/after expiry | Every restored grant is stale; old publisher call fails; exact fresh reviewer version is required |
| Publication after rollback | Journal has publication commit missing from older dump | No journal-only profile insertion; exact artifacts and fresh review are required |
| Consumed approval | Restore pending accept and reject previews plus later consumed decisions | Old origins cannot decide again; no restored proposal auto-activates; fresh epoch preview is required |
| Delivered reminder | Restore pre-send or `sending` slot with later final journal receipt | Zero transport calls; delivery evidence and dedupe key survive subsequent epoch renewal |
| Uncertain delivery | Crash after Telegram and before final journal/DB finish | Slot remains quarantined; no retry until positive receipt reconciliation; no false sent claim |
| Interrupted authority writes | Crash before/after intent, DB commit and commit record | Positive objects stay fenced, negative objects conservative, gaps/forks stop startup |
| Interrupted delivery writes | Crash before intent, after intent, after response and after final journal write | No automatic duplicate; states reconcile exactly as uncertainty/evidence permits |
| Missing journal | Delete journal while retaining dump and head | Activation refused; only read-only inspection and explicit recovery are possible |
| Stale journal | DB operation head ahead of journal, or remote behind local tip | Affected objects remain fenced; DB cannot self-certify missing journal events |
| Journal rollback/fork | Present valid older prefix or two valid heads | Independent checkpoint mismatch stops recovery; no longest/newest-file election |
| Checkpoint interruption | Crash during dump, encryption, upload or head write | Previous checkpoint remains authoritative; partial checkpoint is never activated |
| Complete host loss | Recover with journal/head, then checkpoint only, then neither | Automatic reconciliation only with verified history; otherwise full manual fence and reauthorization |
| Two-host activation | Attempt activation on Acer and VPS with same stream | Only the newest owner-authorized recovery generation can activate; the other remains disabled |

Run crash points repeatedly with immediate process termination, not clean SQL
rollback alone. Verify transport call counts, journal/fsync order, role denial,
profile/grant/proposal state and receipt ledgers after every restart.

## 8. Acer-to-VPS path

Keep the same deployment stream and journal format. Export the final fenced Acer
checkpoint and journal, verify their independent heads on VPS, and activate only
through a new owner-authorized recovery generation. Transfer journal and recovery
keys through the separately approved custodian path, not inside the database
dump. Acer remains disabled and becomes a backup source only. VPS storage,
network admission, power/reboot behavior and any paid hosting require separate
owner approval; provider locks are not assumed to be a fencing consensus.

## 9. Owner decisions required before implementation

1. Accept manual fail-closed recovery as the initial guarantee, or require the
   stronger synchronous off-device journal needed for unattended host-loss
   recovery.
2. Define the threat boundary: accidental rollback only, or a malicious host and
   journal key compromise as well.
3. Select the approved off-device destination, checkpoint cadence/retention,
   independent head custody, certificate fingerprint and recovery-key custodian.
   Google Drive journal use requires separate adapter qualification.
4. Approve journal location, authentication/key rollover, retention and the
   privacy treatment of stable rule/receipt identifiers.
5. Approve the default all-fenced policy for post-checkpoint profiles, grants,
   approvals and schedules, plus the exact owner reauthorization presentation.
6. Define acceptable receipt evidence and manual resolution for uncertain sends;
   no uncertain delivery may be auto-replayed.
7. Approve the isolated crash/restore acceptance run, VPS migration fencing and
   any hosting expenditure separately.

Until these decisions and acceptance evidence exist, restoring qualified lunar
authority remains inspection-only. This document grants no recovery,
publication or deployment authority.
