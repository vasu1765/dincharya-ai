# REC-001C standalone journal checkpoint

On `f61b52f`, an unresolved send accepted another lease and attempt for the
same delivery, activation rejected ABORT, old intents could not be settled
safely, and an exact head comparison rejected a valid checkpoint suffix.

The delivery identity is rule UUID, UTC occurrence start, and slot offset.
One intent holds that identity until an outcome. Only definite rejection in the
same epoch permits the next consecutive attempt, with a globally fresh lease
and a maximum of five attempts. Sent, uncertain and unresolved delivery keys
stay fenced across epochs. An earlier epoch can never append a new positive
outcome or clear a negative hold. During recovery an exact earlier intent UUID
and record digest can be recorded as quarantined with a review digest. The
inspection retains that intent and any withdrawal or delivery blocker.

Renewal binds an authenticated checkpoint record to its ciphertext digest.
Ordinary operations remain fenced until the renewed epoch has one matching
activation. A pending activation may be aborted. Activated epochs cannot be
activated again. Activation requires all earlier unfinished intents to be
accounted for conservatively. The journal phase is evidence for a later
database activation review.

An exact independent tip detects truncation to a valid prefix and divergent
history. An authenticated checkpoint proves that the journal contains that
checkpoint. Authentic following records can be reported as a suffix, but
neither the suffix nor a checkpoint-only view proves latest history.
Inspection marks both cases `tip_not_independently_proven`.

Record fields and legal phases are validated on reopen. The writer rejects
hard-linked and nonregular files and serializes calls within one process.
Returned records are detached from writer state. An ambiguous I/O failure
poisons the writer until close and explicit inspection. No log frames are
silently dropped.

## Evidence and capacity

```bash
PYTHONPATH=.:tests python3 -B -m unittest test_authority_journal
PYTHONPATH=. python3 -B tests/benchmark_authority_journal.py 100 1000 10000
```

22 focused tests passed, including the original four process SIGKILL tests
and new fault and lifecycle checks. The synthetic benchmark used three
samples at each size in the isolated development environment.

| Existing records | Reopen median | Append median |
| --- | ---: | ---: |
| 100 | 4.2 ms | 11.1 ms |
| 1,000 | 41.6 ms | 79.3 ms |
| 10,000 | 412.7 ms | 713.9 ms |

Append and reopen still validate linear history. The hard bounds are 100,000
records, 128 MiB, and 32 KiB per record. Establish an operational threshold
well below the observed latency limit before deployment. A future version
should use immutable authenticated segments, an independently pinned segment
manifest, and a verified replay index. It needs crash and fork acceptance
before changing the current full-history checks. Retention and compaction are
outside this checkpoint. Existing synthetic streams that violate the hardened
rules fail closed and require inspection.

This evidence covers standalone filesystem and process failure. It does not
qualify power loss, database or fake-transport recovery, off-device history
or complete host loss.
