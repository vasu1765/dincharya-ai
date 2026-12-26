# PERF-001 segmented authority journal

Implementation revision `9c48ba32c02d4b186648a28555bf6560d356fa84`.
Legacy journals retain their current format and verifier. Offline migration
requires the exact independently held tip and a fresh destination. It copies
every canonical record with the same authenticated digest, sequence, epoch and
stream. The source stays available for fenced inspection. A legacy or
segmented prefix cannot replace a newer independent tip.

An authenticated manifest binds the ordered segments, their boundary digests
and the replay Merkle root. Segments seal at 4,096 records or 8 MiB. The
journal retains delivery identities and leases, approval origins, withdrawals
and unresolved operations through one shared replay transition implementation.
Every replay-index lookup proves either the whole relevant bucket's membership
or its absence. The cache rebuild authenticates every record, validates
sequence and semantics, and reproduces exactly the same root before replacing
the derived cache. Authority history is retained.

The append order is segment fsync, durable index transaction, atomic manifest
publication with directory fsync, then independent compare-and-swap and
readback. An interruption can leave a recoverable indeterminate state, but
the writer fails closed and never repairs or advances an independent pin on
its own. Before recovery activation the adapter verifies the complete log and
index root. Healthy reopen checks the active segment and file identities.
A bit error in an unread historical block may surface only on scrub.
Writes fence when the last full scrub is older than 24 hours. For offline
rebuild after moving an exact archive, use the independently pinned head and
full scrub before accepting new filesystem metadata.

After a WSL restart the disk can have a new device number. When that one number is the only difference from the
authenticated stamps, `open` with the independent head and `scrub` replay and authenticate the complete history, audit
the index and record the new number (BL-17). Any other difference still fails closed. Entries, head and pin do not change.

## Focused verification

55 recovery and journal tests passed, including three real SIGKILL boundaries
around manifest and independent pin publication. Additional assertions covered
missing and altered segments, valid-prefix rollback, index deletion and
absence proofs, rebuild, migration and inherited delivery and withdrawal
fencing. The native fresh-cluster rehearsal in REC-006 also exercised a
migrated segmented journal through delivery and exact restored activation.

Times in the table are milliseconds, recorded on Acer WSL using 25 normal
samples per size. Pinned append includes a durable synthetic file-backed
compare-and-swap in a separate test directory.

| Records | Reopen median / p95 | Local append median / p95 | Pinned append median / p95 | Full scrub / rebuild, seconds | Peak RSS, KiB | Disk bytes |
| --- | --- | --- | --- | --- | --- | --- |
| 1,000 | 2.66 / 3.77 | 28.75 / 33.90 | 39.55 / 45.06 | 0.95 / 0.78 | 45,040 | 14,087,033 |
| 10,000 | 2.20 / 4.26 | 25.75 / 29.16 | 34.89 / 38.94 | 2.03 / 1.80 | 57,696 | 34,456,458 |
| 100,000 | 2.85 / 5.99 | 25.84 / 30.68 | 34.82 / 41.46 | 18.41 / 16.79 | 149,128 | 350,077,401 |
| 1,000,000 exploratory | 8.79 / 13.06 | 35.32 / 40.96 | 45.02 / 50.64 | 741.01 / 223.75 | 166,688 | 3,532,283,200 |

The first three rows are from the committed implementation. The exploratory
million-record run used the same format and I/O path before final defensive
validation refinements. Rollover at the nearest full segment in the 1,000-row
fixture took 41.15 ms. Rollover, scrub and rebuild timings are single
observations, so they do not establish distributions. The 1,000-row storage
and scrub results include the additional rows up to the rollover. The normal
operation p95s met the three targets at the exact tested sizes. A large full
scrub affects attended recovery and must be planned separately from healthy
reopen. Real independent storage and physical power-loss durability remain
unqualified.

```bash
PYTHONPATH=.:tests python3 -B -m unittest test_segmented_journal test_authority_journal \
  test_journal_runtime test_journal_delivery test_journal_operations test_recovery_inspection test_recovery_activation
PYTHONPATH=.:tests python3 -B tests/benchmark_segmented_journal.py 100000
```

The benchmark works volume-by-volume in disposable local test directories.
No authority history deletion or compaction is implemented. Production
migration and an off-device independent custody decision remain separate.
