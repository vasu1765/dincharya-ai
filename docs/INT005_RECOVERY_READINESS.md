# INT-005 recovery integration review

Draft PR #27 is based on the integrated calendar revision
`c0c1f5dcdd02a83b8845612623167688fe0167ec`. Both the reviewed
`5c0a6d7d836c5aa4708954eb8fd0f8247de5df5f` and the previous native revision
`8157c2ef528a0b5b4dadaee6d5d1c7b7a16d3f6b` are ancestors. The checkout
uses `development/recovery-overnight`. Calendar calculation, the independent
qualification artifacts and migrations 0001–0018 match the integrated baseline.

## Findings and corrections

| Finding | Correction and evidence |
| --- | --- |
| Activation relied on a persisted PostgreSQL transaction ID as the temporary enable permit. A restored cluster does not preserve transaction ID uniqueness across cluster histories. | Migration 0026 permits enabling recovered authority only while an executor-owned transaction-local lifecycle row exists. The activation record remains immutable history. The fixture found zero permit rows before and after activation commit, including both process terminations, and refused direct re-enable after disabling authority. |
| Acknowledged database writes could use asynchronous WAL commit. | Migration 0026 forces transaction-local synchronous commit on the authority, operation, lease, receipt, recovery and release/cursor writes. Runtime sessions also explicitly select synchronous commit. The populated test confirmed an affected statement changed a transaction started with synchronous commit off to on. This is a configuration assertion and does not qualify storage or hardware power-loss durability. |
| The local head was verified on open but could advance through an effect without an independently retained new tip. | Explicit runtime custody implements read and durable compare-and-swap for the exact authenticated head. Local journal bytes and head reach disk first. The writer stays poisoned after an unconfirmed independent update, and the old pin refuses the new journal on reopen. The native fake transport saw its exact intent both on disk and as the current independent fixture pin. |
| The activation adapter could stage an exact tip and later consume the token without confirming that tip again. | Review-bound activation append uses explicit tip preconditions. Attestation and token consumption each hold the exact journal tip while issuing their database call. An advanced-tip activation attempt is rejected before SQL in the offline test. PostgreSQL still independently checks scope, expiry, reconciliation and one-use consumption. |
| Older startup and recovery paths retained execution grants that did not enforce the new contract. | Revoke the old daily release gate and the pre-journal operator receipt reconciliation entry point on the upgraded schema. The journal release gate checks scoped membership and preserves the original release window and cursor semantics. The reviewed receipt permit remains the recovery path. |

The review traced attested intent to an immutable operation marker written with
the mutation and retained the existing advisory-lock order. A crash between
database commit and journal finalization leaves an inspectable operation, so
the application does not repeat that mutation. Receipt recovery matches the
restored epoch, stable rule/start/offset, exact journal tip and receipt digest
before one-use settlement. Gateway, worker, operator and attestor identities
remain separate SQL sessions. Permanent withdrawal tombstones, old-epoch
approval fencing, restored-future-work disabling and unresolved delivery
quarantine retain their previous contracts. The daily feedback test fixture
was repaired to model the already-required authenticated preference read and
to assert that a withheld lunar preview makes no mutation or send.

## Runtime integration

- `dincharya.daily_live.run(..., recovery=...)` and
  `dincharya.personal_service.main(recovery=...)` check the installed schema
  before building a transport. On the recovery schema, they require explicit
  `RuntimeCustody` with the journal, an independent tip port, separate
  attestor and operator role sessions, and a receipt custody port. Role,
  database, PostgreSQL instance and enabled epoch must match. Pre-recovery
  startup continues through its existing path.
- Both use `JournalGateway` for approval and settings decisions. The worker
  claims the existing restricted lease, persists and pins its intent, reserves
  that exact lease, then validates the destination and the paired positive
  receipt before settlement. An ambiguous or unverifiable result is
  quarantined. Receipt recovery never goes through this transport path.
- `JournalLunarAdministration` retains its separate reviewer/publisher
  sessions and journal-bound operations. No alternate publication path or
  role grant was seeded. A fixture-only recorded adapter remains for
  compatibility with earlier tests.
- The native harness used fake transport through the wired custody, gateway
  and worker ports and proved one allowed startup through the scoped SQL
  gate. It did not start the complete foreground process against a real
  relay or Telegram. The existing CLI/supervisor without explicit custody
  deliberately stops on the recovery schema. This review did not provision
  a production custody launcher, independent storage, or recovery activation
  authority. The fixtures kept their credentials and artifacts disposable.

## Verification

- 134 focused Python tests passed with the existing pinned interpreter.
  Recovery journal, operation, delivery, activation and custody regressions
  ran alongside affected gateway, worker, receipt, duration, preference and
  lunar compatibility tests. All 184 release manifest entries matched.
- Fresh disposable PG17 journey at
  `40cc2e61d08c3f9dbfd9c5cbafd63581ce415d28` exited 0 through migration
  0026. Observed one scoped release startup, denial of both legacy and
  unscoped startup, one original send and one exact recovered receipt, one
  consumed permit, one uncertain slot retained, one committed activation
  and zero retained temporary authorization rows. Total fake transport
  invocations across the original and restored databases were one.
- Populated PG17 upgrade at `1bbf2623e2b72ef258ca22824597c48c58e2893e`
  exited 0 through migration 0026. The before/after historical digest
  matched. It retained 114 pending slots, one sent slot, one uncertain slot
  and two grants without a valid epoch. Four legacy operation paths were
  denied and one reviewed new decision succeeded. Later changes exercise
  activation and startup in the journey fixture and leave the populated
  upgrade path and migrations unchanged.
- Both modes used the pinned daemon and images. Cleanup passed with unchanged
  container, volume, network and image inventory. Do not infer cross-host
  restore from this evidence. The recovery fixture restored into a second
  isolated database on its disposable cluster, which already had the roles.
- Explicit source scanning flagged an unchanged credential-file reference
  in `personal_service.py` at both baseline and candidate. The source
  reads a protected runtime file and has no credential literal. Other
  changed source passed the scanner. The checksum manifest was validated
  by its checksum tool.

## Long-term journal design

REC-001C measured medians of 412.7 ms to reopen and 713.9 ms to append at
10,000 records. The current writer verifies the full history and retains
the 100,000-record, 128 MiB and 32 KiB per record limits.

- Seal immutable segments at 4,096 records or 8 MiB. Each authenticated
  segment header and trailer bind the stream, format, sequence/epoch
  ranges, predecessor terminal digest and segment content hash. The
  append-only segment manifest commits the ordered segment digests and
  the current tail. Retain every segment.
- Build an authenticated replay index during sequential verification.
  Commit its root to a particular segment boundary. The index preserves
  stable delivery keys, outcome and lease history, consumed approval
  identities, withdrawal tombstones and unresolved operations. Both
  membership and absence need verified index evidence. Missing or
  incompatible index state requires rebuilding from the preserved
  verified prefix before granting authority.
- Append and fsync the tail, then fsync and atomically publish an updated
  head/manifest and its directory. Advance the independent head with a
  compare-and-swap against the full old pin before the next authority or
  send boundary. At restart an exact independent head proves the current
  chain. A checkpoint ancestor establishes ancestry and leaves current
  history unproven. A crash between local persistence and independent
  advancement requires manual inspection with no automatic pin repair.
- Verify the active tail and authenticated index root on normal reopen.
  Check sealed segment content on access and run a full integrity scrub
  before recovery activation and on a bounded schedule during operation.
  A normal fast reopen cannot detect unread old-segment corruption. Lost
  segments, scrub failures or overdue scrubs fence positive authority.
- Proposed acceptance targets on Acer at 100,000 and 1,000,000 synthetic
  records are p95 local append under 50 ms, p95 append plus independent pin
  under 250 ms on the agreed custody mechanism and p95 healthy reopen
  under two seconds. Measure cold reopen, worst-case sealed-segment
  rollover, full scrub throughput, peak RSS and transport-delay impact.
  Fault-inject crashes at every fsync, segment publication, index update
  and head advancement boundary before adopting the format. No retention
  deletion, compaction or archival is implemented here.

## Remaining gates

Separate review is required to integrate the candidate into
`development/m2-integrated`. Before production, qualify actual journal
key and independent tip/receipt custody, scoped account provisioning, an
attended launcher and real storage durability. Exercise a fresh cluster
restore with reviewed roles and no carried-over login grants. The older
`scripts/daily-restore.sh` role bootstrap predates the journal roles and
is not the recovery candidate's fresh-cluster restore path. Production
activation remains fenced behind the synthetic activation membership
boundary until an independently reviewed owner ceremony and host-loss
procedure are qualified. Rollback uses a separately fenced archive and
reconciliation rather than downgrading the binary or restoring old grants.

Calendar authorization remains separate. CAL-005A qualified 30 ordinary
Delhi monthly rules offline for 1 January through 7 March 2027. Broader
annual, intercalary and festival coverage and any real profile publication
remain gated. No production data, live Telegram, model providers, off-device
storage or permanent deployment was exercised.
