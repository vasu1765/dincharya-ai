# REC-OVERNIGHT-001 recovery checkpoint

Recovery branch `development/recovery-overnight` was created in a separate
worktree from PR #26 at `f61b52f0394f1df4056cc1efb11a1f8d02f6fbe3` and
incorporates the accepted integrated revision
`c0c1f5dcdd02a83b8845612623167688fe0167ec`. The accepted calendar code and
evidence are identical to that revision.

## Stage evidence

| Stage | Evidence | Remaining |
| --- | --- | --- |
| 1, standalone journal | `25bb8032e69cdf166fd331d3d956298936cecf1e`; 22 tests including four standalone SIGKILL cases. Independent-tip and checkpoint-ancestry APIs. | Local journal capacity and filesystem power-loss qualification remain deployment prerequisites. |
| 2, operation binding | `0019_journal_operations.sql` and `journal_operations.py`. A separate attestor reserves an immutable digest-bound intent after fsync. The reviewer, publisher or gateway mutation commits with the marker in the same PG transaction. Rollback, denied replay and lookup by exact intent digest passed. | End-to-end process/connection testing after DB commit and before final journal append remains. This boundary is covered by injected Python tests. |
| 3, epoch fence | `0020_authority_restore_fence.sql`. Fresh grants bind to the active epoch. Legacy grant rows cannot publish. Recovery disables authority, expires pending approval and preference previews, disables future occurrences, and quarantines active leases. Preferences use the same journal mutation protocol. | Rollout qualification against an upgraded populated schema remains. |
| 4, reminder durability | `journal_delivery.py`, `journal_delivery_pg.py`, `0021_synthetic_journal_delivery.sql`. Repeat attempts require a fresh lease after a signed definite rejection. The offline fixture verifies one send total across simulated database rollback and no replay after process termination. Native SQL verifies one reservation and paired receipt. | Drive the Python transport coordinator through the real PG adapter in one fixture. The PG adapter's restored receipt reconciliation is deliberately refused until an exact reviewed-receipt permit path exists. |
| 5, manual recovery | `recovery_inspection.py` and `0022_recovery_withdrawal_tombstones.sql`. A verified archive checkpoint and exact renewed journal tip permit negative withdrawal reconciliation in a disabled epoch. A tombstone fences publication even when a dump lacks the original profile. The inspection classifies missing journals, checkpoint-only recovery and authentic suffixes as blocked for activation. | Implement a reviewed activation path that proves negative reconciliation complete, retains uncertain holds and validates fresh owner authority. Recovery cannot enable the database in this checkpoint. |
| 6, disposable PG17 | Exact run `ed8a1410b72e22d270b575386ba39f7c3fe98719`, exit 0 for migrations 0001–0022 and three archive restores. An interrupted backend exited client status 2 with SQLSTATE 57P01. Only the previously committed intent survived. A competing worker could not acquire the lease-owner lock. Cleanup and unchanged Docker inventory passed. | Finish the required consolidated matrix, especially native fake transport across a rollback, positive receipt permit reconciliation, activated recovery replay, and populated upgrade baseline. |
| 7, integration readiness | Candidate is available for draft review. Focused compatibility checks passed. | Integration sign-off remains gated on Stage 4–6 gaps and a separate integrated-branch decision. |

A fresh application must use the journal-aware APIs if migrations 0019 onward
are installed. The migrations revoke the legacy direct mutation entry points
and legacy worker claims. The normal daily application has not been switched
to the new adapters. The synthetic worker requires explicitly granted test
membership. Restore fencing must be applied before a restored database is made
available to application connections. All database restores here remained in
one network-isolated synthetic container with NOLOGIN application roles.

## Crash and acceptance boundaries

- Actual SIGKILL covered journal truncation, post-record fsync, post-head
  replacement and checkpoint replacement. A fifth SIGKILL terminated the fake
  transport process after its one invocation. Restart retained the unresolved
  intent and required a trusted tip before it could even claim work.
- Actual PG backend termination proved that a mutation and its marker roll
  back together. An injected post-commit journal failure proved that a matching
  marker can finalize the same current-epoch operation without rerunning it.
- Restored disposable archives were taken before grant consumption, before
  withdrawal, and after approval and delivery activity. Exact counts covered
  disabled restored authority, historical sent receipt retention, sending
  quarantine, pending cancellation and withdrawal tombstones. The SQL harness
  uses invented attestations. It does not launch the Python fake transport
  through a PostgreSQL connection.
- Valid-prefix, divergent-history, checkpoint-only and missing-journal
  behavior was verified offline. Partial history conveys no activation
  authority. Owner-reviewed reactivation after complete host loss remains
  a manual release gate.
- This package did not schedule checkpoints, delete retention history or
  qualify independent custody. The test dumps contain invented data and
  are discarded with the isolated fixture. They do not qualify encryption,
  Google Drive, production keys or off-device recovery.

## Reproduce and continue

```bash
PYTHONPATH=.:tests python3 -B -m unittest test_authority_journal \
  test_journal_operations test_journal_delivery test_recovery_inspection
sha256sum --quiet -c docs/daily-release.sha256
REV=ed8a1410b72e22d270b575386ba39f7c3fe98719 bash tests/daily_feedback_delta.sh journal
```

Run the native command from the exact clean tested checkout with the existing
scoped Docker approval mechanism. The focused recovery, calendar, duration,
preference, worker and receipt suite passed 92 tests in the existing pinned
development environment. The release manifest has 171 checked entries. The
standalone benchmark is recorded in
[REC-001C](REC001C_JOURNAL_HARDENING.md).

Next, implement the native synthetic adapter journey and exact receipt permit
binding so recovery can reconcile a durable sent outcome without transport,
including a rollback to a state before the send. Then implement exact
owner-approved activation bound to the reviewed recovery epoch, complete
the native acceptance matrix and review the actual application call sites.
Keep the restore-enable trigger in force until those checks pass.
