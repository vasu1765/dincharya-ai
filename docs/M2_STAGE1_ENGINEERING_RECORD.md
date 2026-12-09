# M2 Stage 1 engineering record

Codex owns implementation and offline verification for draft PR #38. ChatGPT Chat coordinates the project. Claude is reserved for consolidated independent review of critical changes. The experimental branch and draft PR started at `3ebd6aa602d31edca83f7d6f35f6074093084d65`. The integration worktree was clean at `2a64ab1a90fa921d26ee70b716be951ba8e39366`. The transfer findings and prior evidence remain in [the engineering handoff](M2_ENGINEERING_HANDOFF.md).

| Order | Work owned by Codex in the experimental worktree | Completion checkpoint |
| --- | --- | --- |
| 1 | Experimental recovery validator, recovery copy, archive harness | Bind fencing to immutable evidence for the archive, destination, epoch and operation. Cover rejected calls and independent activation checks. |
| 2 | Experimental SQL, journal and gateway | Trace actual call signatures and writer entry points. Repair decision locking, identity, digest, disclosure, replay and crash recovery with regression coverage. |
| 3 | Experimental native runners | Cover historical migration lineage, effective roles, worker/recovery concurrency, civil decisions, real dump and restore, and lunar behavior. Identify compatibility-only runs. |
| 4 | Offline gates and draft PR | Run discovery with nonzero gates and pinned Panchang inputs. Reconcile findings against required native checks, review the diff, and publish the experimental candidate. |
| 5 | Consolidated authorization packet | Pin the published source and runner and specify the full disposable native run, evidence, cleanup and retry boundaries. |

The accepted schema-0032 restore and the `e645f85` synthetic prototype remain historical evidence. Acer remains under STOP. The current assignment authorizes isolated source changes, offline verification and draft PR publication. PostgreSQL, Docker, production access, live Telegram, recovery signing, deployment and release adoption require separate authority. Stage 2 and Stage 3 remain mandatory after Stage 1. M3 remains gated on M2 acceptance.

## Implementation checkpoint

- The experimental recovery contract requires immutable evidence for the archive SHA-256, target name and OID, authority epoch and recovery UUID. The strict fence checks for violations and current content before writing. Activation independently verifies the same chain. The archive suite includes wrong archive, target and operation, missing run, defective overlaps, and an administrator bypass control rolled back after the guard refuses. The historical recovery helper and acceptance evidence are preserved.
- Ordinary decision replay reads the journal marker without executing a decision or reserving a second edit. Explicit recovery reattests the original bytes, reads the exact marker and closes stranded intents. Explicit resume is separate from callback replay. Civil replacement offers exclude the reviewed target's future occurrences and bind its revision. The historical lunar projection code remains in the lineage.
- Python implements counted conflict retrieval and verifies complete frozen SQL disclosure against the database digest. SQL and Python share golden vectors. The PostgreSQL repository persists page receipts and rebuilds the gateway from a fresh session. The native runner includes a simulated Telegram journey for this path. Offline adapter tests use a fake connection.
- The native runner pins PostgreSQL 17.11 and applies the original migration files to an isolated authoritative-name candidate. The archive harness also has an exact migration mode and records the mode used. The dump and fingerprints import one exported snapshot. The compatibility name-substitution path remains available for separate diagnostics.
- Focused offline gates passed 30 disclosure tests, 27 gateway tests, eight journal-operation tests and 52 lunar regression tests. The lunar suite emitted an executor-shutdown warning and took about ten minutes. The separate pinned Panchang gate passed 86 tests. The managed sandbox denies the loopback and TLS socket tests required by the full kernel-pinned gate. Three focused reproductions confirmed socket creation or bind errors in unchanged tests. The consolidated runner puts the full gate in a loopback-only namespace before any Docker command.
- Local Git staging returned a read-only linked-worktree `index.lock` error. The source, manifests and resumable record remain in this worktree.

## Findings and remaining evidence

| Finding | Source disposition | Remaining check |
| --- | --- | --- |
| G1 / G4 | Archive and operation binding, strict pre-fence rejection, activation control | Execute the archive suite and review the negative evidence |
| G2 / G3 | Exact source mode uses the historical database name in a fresh cluster, renames the source after migration and keeps cluster-wide role creation single | Verify clone, restore TOC and role cleanup natively |
| G5 / G6 / G9 | Administrator-authored elapsed defect fixtures, actual backup role privileges, legacy archive lunar fixture | Run the archive suite and the independent generic/paired lunar groups |
| G7 | The experimental recovery copy uses the strict entry point | Exercise the reviewed experimental wrapper contract in synthetic native conditions before integration |
| G8 | The archived monthly Dashami fixture still depends on its published calendar window | Confirm the execution date falls within the fixture range |
| D-01 | Shell syntax, overlap and manifest checks available | PostgreSQL parsing and execution pending |
| D-02 | Advisory-first disclosure and writer call-chain inventory | Effective privileges, runtime contention and independent review |
| D-03 | Derived state uses the same offerability predicate as locked recovery | Check expiry boundary and explain the statement-time view in operator evidence |
| D-04 | LC-85/86 carries and fences an earlier-epoch authenticated intent | Native restore evidence |
| D-05 | Legacy, paired, generic and guard regressions included | Native lunar evidence |
| D-06 | Re-offer preserves civil replacement and fixtures cover fresh review, cancelled offer, expiry and exact replay | Native SQL execution |
| D-07 | Driver observes both pending sessions before releasing the holder, checks exact outcomes and cleans scratch | Native execution of both decision/projection interleavings and claim versus recovery |
| D-08 | Withheld ordinary confirmation uses the existing expired response and does not request an edit without a ticket | Native receipt and lost-response regression |
| D-09 | Native effective-role, direct-write, owner and READ COMMITTED assertions prepared | Compare installed results with the intended grants |
| D-10 | SQL/Python count adapter, frozen disclosure and golden vectors | The prepared PostgreSQL-backed simulated Telegram journey, receipt persistence and restart need native execution |
| D-11 | Draft execution design and current experimental contract documented | Final candidate revision, full inventory and exact packet after offline verification |
| D-12 | Historical 0017 claim and 0020 fence both take the advisory lock before authority and slot locks in the pinned lineage | The archive harness includes a claim-versus-recovery test. Native evidence and independent review remain pending. |

Use the ten ordered files under `database/experimental/stage1/migration/` as
the candidate migration source. The separate planner, journal and restore
streams and prototype folders preserve earlier design and evidence. The
consolidated native runner uses current contract and archive tests, plus
the lunar regressions. Older fixture groups should be retired only after
their mandatory assertions have current equivalents.

## Resume point

Draft PR #38 received an interim checkpoint at
`41d11c6b21789524516220b1f0c8b108433974e2` through GitHub because Git metadata
here is read-only. Subsequent source adds PostgreSQL paging and restart,
an archive claim/fence interleaving, and the isolated offline preflight.
Compare the PR head to the working files before further edits. The protected
operational checkout, historical migration files and accepted evidence were
outside the changed paths.

The candidate snapshot includes the native runner's fail-closed offline
preflight, 106 fixed contract scenarios plus installed-definition checks,
287 civil planner labels, 122 lunar labels, 17 lunar guard labels, 11
simulated gateway assertions and 77 archive labels. The two decision
contention cases also have mandatory completion markers. All native totals
are expectations. The native run and a critical independent review remain
release prerequisites.

## Attended verification on 2026-12-09

The authorized attempt used `998c6149b25dd7d5388b17da9b8b7f2bd9174c76`
from its clean detached checkout. It began at 03:38:26 UTC and stopped at
03:42:50 UTC, ahead of the 04:53:26 UTC deadline. The authoritative offline
gate passed all 871 application and 86 pinned Panchang tests without skips.
All 43 pinned migrations applied in order on the disposable PostgreSQL
17.11 contract cluster.

The installed-definition suite passed 36 preliminary checks, including
the 27 lock-first bodies and the occurrence guard, then halted on
`LC-DEF-22` with SQLSTATE `P0001` and runner exit 3. Its wildcard selection
matched eight entries after the addition of `beta.ui_save_override_delivery`,
but the assertion still expected seven. That function was installed and its
`LC-DEF-20` lock-first check passed. The correction compares exact signatures
and lock classes in both directions for all eight entries. It detects missing,
unexpected, and reclassified writers. The installed-definition suite did not
reach its later completeness and fingerprint checks.

The labelled Stage 1 scenarios did not run. Effective-role behavior, contention,
archive and gateway evidence remain open. The runner removed its disposable
cluster and scratch directory. Read-only afterchecks found no Stage 1 runner
containers, the protected snapshot matched the before snapshot, and STOP
remained present. The seven REM-01 database assertions remain under their
separate native integration gate and were outside this 620-check inventory.

The inventory correction was prepared in a separate worktree and checked
offline against the unchanged writer registration and 106 contract labels.
No repeat PostgreSQL execution has been authorized or performed. Obtain fresh
authorization for a new exact candidate and rerun the complete gate before
claiming native Stage 1 evidence.
