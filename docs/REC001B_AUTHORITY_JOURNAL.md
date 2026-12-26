# REC-001B — authenticated local authority journal

Implementation base: `89ad8a5a36688031493a467e4381f8e5d5d53c18`.
Scope: standalone local library and synthetic filesystem tests only. It does not
connect to PostgreSQL, runtime services, backups, Telegram or external storage.

## Files and cryptographic format

`dincharya.authority_journal` uses an owner-only directory containing:

- `journal.log`: canonical JSON Lines records, each at most 32 KiB;
- `head.json`: the authenticated current history head;
- `checkpoint.json`: the last completed checkpoint head, when one exists;
- `writer.lock`: an `flock` exclusive-writer/shared-reader lock;
- short-lived temporary files used only for atomic replacement.

Directories must be owner-only `0700`; files must be owner-only regular `0600`
files and are opened without following symlinks. A nonempty directory is never
initialized as a new journal.

Records contain exactly the version, stream UUID, recovery generation, sequence,
previous-record digest, operation UUID, authority epoch, writer role, typed event
and phase, fixed object identity, fixed evidence fields and authentication tag.
Payloads accept only canonical UUIDs, bounded integers, UTC timestamps, approved
enum values and SHA-256 digests. There are no free-text schedule, credential,
token or raw-message fields.

Serialization is sorted, ASCII JSON with no whitespace or nonfinite numbers.
Duplicate JSON keys, extra fields and noncanonical bytes are rejected. HMAC-SHA256
with a required 32-byte key authenticates each body using separate record and
head domains. The chain link is SHA-256 of the complete canonical record,
including its authentication tag. These are standard primitives; no new
cryptographic construction is claimed.

## Typed lifecycle contracts

| Event | Allowed phases and writer | Stable identity and evidence |
| --- | --- | --- |
| Grant authorization | `intent`/`commit`/`abort`, reviewer | profile, qualification and candidate digests, version, expiry |
| Profile publication | `intent`/`commit`/`abort`, publisher | profile, qualification and version |
| Profile withdrawal | `intent`/`commit`/`abort`, publisher | profile and reason digest |
| Approval consumption | `intent`/`commit`/`abort`, gateway | epoch, proposal, revision, decision, request and receipt digest |
| Reminder | `intent` then `outcome`, worker | rule, occurrence, offset, lease, attempt, outcome and receipt digest |
| Checkpoint | `checkpoint`, operator | unique checkpoint UUID, previous checkpoint, database-head and ciphertext digests |
| Epoch renewal | `epoch`, recovery | unique old/new epochs, recovery generation, archive and checkpoint digests |
| Recovery activation | `intent`/`activate`/`abort`, recovery | current epoch, reconciliation, owner-authorization and checkpoint digests |

`begin`, `finish`, `reminder_outcome`, `checkpoint` and `renew_epoch` expose these
contracts without calling a service. Operation UUIDs, grant versions,
publications, consumed approvals, checkpoint UUIDs, attempt identities and
authority epochs cannot be reused. A final record must match its original intent
and generation. A committed or unresolved withdrawal blocks later positive
profile authority; an aborted withdrawal clears that reservation. Sent and
uncertain delivery keys cannot be resent by a later intent. Definite rejection
does not create delivery evidence.

A recovery-activation record is only data. It does not verify reconciliation or
activate anything.

## Durability and ambiguous append results

A writer holds the exclusive lock for its session and revalidates the complete
bounded history before every append. Readers use a shared lock. The writer:

1. validates the next record, lifecycle transition and candidate head;
2. appends the complete record and fsyncs the journal file;
3. writes and fsyncs a temporary head, atomically replaces `head.json`, and
   fsyncs the directory;
4. for a checkpoint, atomically publishes `checkpoint.json` in the same way.

A partial write, a full record with an older head, an invalid tag, a gap, or a
head/history divergence fails subsequent verification. It is never silently
truncated, discarded or accepted as new authority. Temporary files are not
history. An exception or process exit around an append has an **ambiguous caller
result**: close the writer and inspect before retrying. In particular, a crash
after atomic head replacement can leave a valid record even though the caller
received no return value.

The implementation intentionally performs no automatic repair, retention
deletion, backup scheduling, off-device upload or journal compaction.

## Independent trusted-head verification

`AuthorityJournal.read` verifies local authentication, canonical bytes, sequence,
hash links, lifecycle transitions and head consistency. Supplying `trusted_head`
additionally compares exact stream, generation, sequence, record digest and
authority epoch with separately retained authenticated head bytes. A lower local
sequence indicates valid-prefix rollback; a higher one indicates a stale trusted
head; equal positions with different digests indicate a fork. Missing heads and
missing history fail closed.

`checkpoint_head` reads the locally published checkpoint and applies the same
comparison. It is not a substitute for independently retained checkpoint
custody. Local authentication proves who wrote the bytes, not that they are the
latest bytes. **Rollback of both the journal and the trusted head remains
undetectable by this library alone.** Production key custody and independent
head custody are separate owner gates.

## Read-only recovery inspection

`AuthorityJournal.inspect(path, key, trusted_head=...)` requires an independent
head and returns:

- completed verified operations;
- unresolved intents and uncertain reminders;
- conservative withdrawal events;
- final delivery keys and receipt-evidence digests;
- stable recovery-blocker codes.

A structurally valid inspection can still have blockers. An invalid or missing
history returns no operations or delivery evidence. Inspection never recreates
publication, scheduling, approval or delivery authority, and a journal
publication or activation record alone never justifies those actions.

## Focused evidence

`tests/test_authority_journal.py` uses temporary directories, invented UUIDs and
an ephemeral fixed test key. Fourteen tests pass, covering normal append/reopen,
canonical bytes, permissions, writer exclusion, wrong keys, tampering,
truncation, reordering, valid-prefix rollback, forks, duplicate and invalid
transitions, missing heads, unresolved reminders, negative events, epoch renewal
and activation.

Actual subprocess `SIGKILL` tests established:

- partial append: the next read rejects truncation;
- post-record-fsync/pre-head termination: the valid extra record and old head
  produce a head/history mismatch, not silent authority;
- post-atomic-head-replacement termination: the complete record and head reopen
  successfully and remain subject to unresolved-intent/checkpoint blockers;
- pre-checkpoint-replacement termination: the journal and current head advance,
  the previous checkpoint remains intact, and checkpoint comparison fails stale.

These are filesystem/process crash tests, not power-loss, PostgreSQL, Telegram
or host-loss acceptance. A repository-wide offline run reached 499 tests with
24 unrelated missing-dependency errors (`httpx`, `numpy` and `telegram`) and 20
skips; no dependencies were installed and no unrelated files were changed.

## Remaining integration gates

- Provision production journal keys and independent checkpoint heads under
  separately reviewed custody and rotation procedures.
- Add a separately reviewed PostgreSQL operation-UUID/outbox integration; this
  package supplies no database transaction or recovery activation.
- Implement daily encrypted checkpoint orchestration and seven-daily/four-weekly
  retention separately; no retention deletion is included here.
- Keep uncertain reminders quarantined pending verified receipt reconciliation.
  This package does not resolve an uncertain outcome or contact Telegram.
- Qualify Google Drive and any off-device journal/checkpoint protocol separately.
  Complete host loss always requires fresh owner authorization.
- Repeat crash tests on the approved Acer filesystem and later VPS filesystem,
  including real power-loss and backup/restore acceptance before deployment.
