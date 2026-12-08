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
- Python implements counted conflict retrieval and verifies complete frozen SQL disclosure against the database digest. SQL and Python share golden vectors. The existing Python paging, callback and restart suite still uses its fake repository. Persisting native page receipts and running a simulated Telegram journey through a PostgreSQL-backed repository remain open.
- The native runner pins PostgreSQL 17.11 and applies the original migration files to an isolated authoritative-name candidate. The archive harness also has an exact migration mode and records the mode used. The dump and fingerprints import one exported snapshot. The compatibility name-substitution path remains available for separate diagnostics.
- Focused offline gates passed 30 disclosure tests, 25 gateway tests, eight journal-operation tests and 52 lunar regression tests. The lunar suite emitted an executor-shutdown warning and took about ten minutes. The full kernel-pinned offline run started and reported errors before completion. The full gate needs diagnosis and a clean result.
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
| D-07 | Driver observes both pending sessions before releasing the holder, checks exact outcomes and cleans scratch | Native execution of the two decision/projection interleavings |
| D-08 | Withheld ordinary confirmation uses the existing expired response and does not request an edit without a ticket | Native receipt and lost-response regression |
| D-09 | Native effective-role, direct-write, owner and READ COMMITTED assertions prepared | Compare installed results with the intended grants |
| D-10 | SQL/Python count adapter, frozen disclosure and golden vectors | Native PostgreSQL-backed simulated Telegram, receipt persistence and restart |
| D-11 | Draft execution design and current experimental contract documented | Final candidate revision, full inventory and exact packet after offline verification |
| D-12 | Historical 0017 claim and 0020 fence both take the advisory lock before authority and slot locks in the pinned lineage | Native claim-versus-recovery contention and independent review |

Use the ten ordered files under `database/experimental/stage1/migration/` as
the candidate migration source. The separate planner, journal and restore
streams and prototype folders preserve earlier design and evidence. The
consolidated native runner uses current contract and archive tests, plus
the lunar regressions. Older fixture groups should be retired only after
their mandatory assertions have current equivalents.
