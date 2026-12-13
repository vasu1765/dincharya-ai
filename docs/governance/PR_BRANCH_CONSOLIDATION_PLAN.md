# PR and branch consolidation plan (proposal for owner approval)

Purpose: one plan for turning the accepted M2 release into the clean `main` baseline, then retiring historical PRs and branches without losing accepted work, owner decisions or evidence.

Status: **PROPOSAL. Nothing in it has been executed.** No PR has been closed, no branch deleted, no tag created and nothing merged into `main` as part of DOC-CONSOLIDATION-01. Every action in the [promotion sequence](#recommended-promotion-sequence) needs owner approval, and must wait until live M2 acceptance is complete.

Sources: GitHub PR metadata and every `refs/heads/*` and `refs/pull/*` ref of `vasu1765/dincharya-ai` as of 11 Dec 2026, the local repository's branches, ancestry computed against the release base `b7bc8394036b60a03441ea30d2e8b8239851a824` (`development/m2-release-01`, PR #41), [M2_CURRENT_STATUS](../M2_CURRENT_STATUS.md), [M2_OPERATIONAL_RELEASE](../M2_OPERATIONAL_RELEASE.md), and the owner decision records in `docs/*owner-decisions*.json` and `docs/m2-release-readoption.json`.

## Key facts

| Fact | Consequence |
| --- | --- |
| `main` (`f3db2ff`, 13 Nov 2026) is an **ancestor** of the release base. The base is 413 commits ahead. | `main` can be **fast-forwarded** to the accepted release revision. No merge commit, no rebase, no new SHAs: exact provenance is preserved. |
| The release stack is linear: `m2-integration-01` (`c3b2dbe`) → PR #40 `m2-complete-01` (`2c88261`) → PR #41 `m2-release-01` (`b7bc839`). | Promote the tip that passes live acceptance. Do not merge the PRs one by one. |
| 29 of 38 PRs have heads that are already ancestors of the base. Two more (#36, #37) are present as patch-identical cherry-picks. | These carry no unique work. They can be closed as incorporated. |
| Nine PRs and one GitHub branch carry commits that are **not** in the base. Most of them are owner approval records or parked research. | **Tag before closing.** A closed PR keeps its ref and comments, but a deleted branch can be garbage-collected. |
| `docs/m2-exit-owner-decisions.json` and `docs/m2b-owner-decisions.json` cite a review comment on PR #18. `docs/m2-integrated-owner-decisions.json` cites PR #23. `docs/m2-release-readoption.json` cites PR #40. | Those PRs must stay readable. Closing is fine because GitHub keeps closed PRs and their comments. Never delete their branches without an archive tag. |
| The local repository's `origin` is another local folder, not GitHub. Bare-SHA fetches from GitHub are refused. | Retrieve by named ref and then verify the SHA (see [M2_CURRENT_STATUS](../M2_CURRENT_STATUS.md)). After the release session ends, repoint the local remote to GitHub (owner decision). |

## PR inventory and proposed disposition

Legend for disposition: **Incorporated** = head is an ancestor of the base (or patch-identical) · **Active** = keep open until promotion · **Archive** = create `archive/*` tag, then close with explanation · **Owner** = owner decision required before any action.

| PR | State | Head → base | Head | Unique vs base | Proposed disposition | Reason |
| --- | --- | --- | --- | --- | --- | --- |
| #1 | merged | telegram-reminder → main | `1c60fe1` | none | No action | Already on `main`. |
| #4 | merged | m2h-panchang-accuracy → m2g-telegram-integration | `ac0dbb0` | none | No action | In base. |
| #5, #7–#16 | closed | M2H cycles 2–7, laptop beta, staging, stage 1/2 rechecks | various | none | No action; branches deletable after promotion | Every head is an ancestor of the base. Evidence is preserved in `docs/M2H_*`, `docs/LAPTOP_*`. |
| #17 | merged | pr-stack-receipt-safety → m2g-telegram-integration | `4674c5d` | none | No action | In base. |
| #18 | open, draft | integrated-beta-cycle1 → m2g-telegram-integration | `4acc337` | 1 commit, 2 docs (`DAILY_ACTIVATION_REVIEW.md`, `HANDOFF.md`: Acer-only qualification and deferred ThinkPad gates) | **Archive** | Historical record. Its review comment is cited by two owner decision records, and closing keeps that comment. |
| #19 | open, draft | m2-local-intent → api-efficient-m2 | `a51e023` | 2 commits, rebased into the base as `15bd92a` and `165de9d`, and evolved since (`5488efe`) | **Archive** (incorporated) | Same change landed by rebase, so it is not patch-identical. A tag keeps the original form. |
| #20 | open, draft | m2-duration → api-efficient-m2 | `d3e1e8f` | none | **Incorporated**: close | DUR-001 in base. |
| #21 | open, draft | m2-preferences → api-efficient-m2 | `a460c38` | none | **Incorporated**: close | PREF-001A in base. |
| #22 | open, draft | opencode-m2 → api-efficient-m2 | `5ad627c` | none | **Incorporated**: close | OC-001 in base. |
| #23 | open, draft | m2-integrated → api-efficient-m2 | `cb30988` | 2 commits: `M2_FINAL_CLOSURE_STAGE1_APPROVAL.md`, `M2_PERSONAL_PROVISIONING_APPROVAL.md` | **Owner**: Archive, and decide whether to import the two approval records | Owner approval records exist only here. The PR is cited by `m2-integrated-owner-decisions.json`. |
| #24 | open, draft | festival-evidence → api-efficient-m2 | `36ef69a` | 5 commits, 10 files: FEST-001A/B/C and FEST-002B docs, Ekadashi 2027 evidence and benchmark, `scripts/benchmark-ekadashi-2027.py`, 2 tests | **Owner**: Archive, or keep as future-observance input | Festival observance automation is owner-deferred outside M2 ([M2_OWNER_EXIT_DECISIONS](../M2_OWNER_EXIT_DECISIONS.md)). Research must not be lost. |
| #25, #26, #27 | merged | SEC-002A, REC-001B, recovery overnight → m2-integrated | various | none | No action | In base. |
| #28 | open, draft | m2-planned-cutover → m2-integrated | `c0d1ddf` | 1 commit: `M2_CUTOVER_OWNER_APPROVAL.md` | **Owner**: Archive, decide on import | Owner approval record only. |
| #29 | open, draft | m2-journal-replacement → m2-planned-cutover | `03ca29d` | 2 commits: journal-replacement and replacement-plan owner approvals | **Owner**: Archive, decide on import | Owner approval records only. |
| #30 | open, draft | m2-calendar-publication-fix → m2-journal-replacement | `5076ef6` | 4 commits: calendar publication, grant reconciliation, renewed cutover, final live activation approvals | **Owner**: Archive, decide on import | Owner approval records only, December 4 parked sequence. |
| #31 | open, draft | docs/m2-beta-parked-handoff → m2-calendar-publication-fix | `a86503a` | 13 commits, 14 files, including **`docs/M2_BETA_FEEDBACK.md` (the canonical 67-item register)**, `REPOSITORY_INDEX.md`, `MULTI_AGENT_HANDOFF.md`, `M2_DIRECTOR_BASELINE.md`, `CLAUDE.md`, and the #28–#30 approvals | **Owner**: Archive. The register is consolidated in [M2_FEEDBACK_REGISTER](M2_FEEDBACK_REGISTER.md); decide whether to import the original verbatim | The only copy of the authoritative register is off the release line. |
| #32 | open, draft | rem01-reviewed → docs/m2-beta-parked-handoff | `689263d` | none | **Incorporated**: close | REM-01 lineage in base. |
| #33 | open, draft | rem01-sole-owner-orkestra → rem01-sole-owner-run-base | `689263d` | none | **Incorporated**: close | Same head as #32. |
| #34 | open, draft | single-owner-restore-verification → sole-owner-release-correction-9cb22bb | `eb0f3b9` | none | **Incorporated**: close | Head is an ancestor of the base. This contradicts M2_CURRENT_STATUS ("not integrated"); see [SOURCE_PRECEDENCE](SOURCE_PRECEDENCE.md#open-inconsistencies). |
| #35 | open, draft (changes requested) | m2-context-01 → docs/m2-beta-parked-handoff | `df50f91` | 21 commits incl. #31's; unique code: heuristic clarification parser, `tests/test_m2_context.py` (1,059 lines, regression dataset), `M2_CONTEXT_01_ACCEPTANCE.md` | **Archive** | Parked by review. The safe variant landed as #36. The regression dataset is DW-NLP-01 evidence and input for M4 intelligence. |
| #36 | open, draft | m2-context-safe-01 → rem01-sole-owner-run-base | `f9daa97` | patch-identical in base as `1956bc5` | **Incorporated**: close | Integrated by cherry-pick. |
| #37 | open, draft | m2-reminder-02 → rem01-sole-owner-run-base | `b8d4a3d` | patch-identical in base as `796d8b3` | **Incorporated**: close | Integrated by cherry-pick. |
| #38 | merged | m2-stage1-experimental → m2-integration-01 | `5010766` | none | No action | In base. |
| #39 | merged | m2-conflict-override-unified → m2-integration-01 | `e8364fe` | none | No action | In base. |
| #40 | open, draft | m2-complete-01 → m2-integration-01 | `2c88261` | none | **Active** until promotion, then close as promoted | Release stack. Cited by `m2-release-readoption.json`. |
| #41 | open, draft | m2-release-01 → m2-complete-01 | `b7bc839` | none | **Active** until promotion, then close as promoted | Release stack. This is the documentation base. |

Historical inventory (before PRs #42–46): 38 PRs: 8 merged, 11 closed, 19 open. Of the open PRs, 8 need only closing as incorporated, 2 are the active release stack, 3 are archive-and-close, and 6 need an owner decision.

## Subsequent draft PRs (verified 11 December)

| PR | Disposition |
| --- | --- |
| #42 | Preserve UAT framework and accepted limited evidence |
| #43 | Documentation candidate; merge only after authorized promotion |
| #44 | Preserve 289-case catalogue, reports and rejected runner; do not deploy |
| #45 | Preserve narrowed parser candidate pending acceptance |
| #46 | Preserve rejected maintenance candidate pending architecture reassessment |

Owner-confirmed policy: archive unique content before closure; selectively import sanitized records, including the feedback register if privacy review passes; preserve FEST research and regression datasets without merging parked executable code. Final M2 release tag `v0.2.0` is approved as the name only, after acceptance. Protect main against force pushes before or during promotion using an authorized fast-forward path. Verify fresh ancestry and archive tag targets; do not assume the historical inventory still matches. Preserve original pinned bytes and do not refresh manifests just to redact historical paths. If historical content contains actual credentials, handle separately as an incident; redaction alone does not revoke exposure.

## Branches without a PR

| Branch | Tip | In base | Proposed disposition |
| --- | --- | --- | --- |
| `development/m2-release-b1-proposal` | `4de592a` | no (1 commit) | **Incorporated** in substance. The base contains the adopted re-adoption record (`05fbb93`, `docs/m2-release-readoption.json`) and `tests/test_release_readoption.py`. Archive-tag, then delete after promotion. |
| `design/qualified-authority-recovery`, `development/api-efficient-m2`, `daily-feedback-2`, `daily-feedback-2b`, `m2-recovery-acceptance`, `m2-segmented-journal`, `m2f-*` (4), `m2g-telegram-integration`, `rem01-sole-owner-run-base`, `sole-owner-release-correction-9cb22bb`, `review/cal003a-security`, `stage1/execution-candidate-e645f85` | various | yes | Deletable after `main` is fast-forwarded. Every tip will then be reachable from `main`. Keep `rem01-sole-owner-run-base` and `sole-owner-release-correction-9cb22bb` until #33, #34, #36 and #37 are closed, because those PRs target them. |
| `development/m2-integration-01` | `c3b2dbe` | yes | Keep until #40 is closed. Then delete or tag `archive/m2-integration-01`. |

## Local-only branches (not on GitHub)

These belong to the operator's local repository and partly to the live release session. **Do not touch them while the release session is active.**

| Branch | Tip | Finding | Proposed disposition |
| --- | --- | --- | --- |
| `development/m2-release-01-b234` | `19a3416` | 2 commits: one patch-identical in base, plus a manifest refresh redone in base (`952b83b`) | Superseded. Delete after the release session ends. |
| `development/m2-release-01-b5` | `7272630` | 4 commits: the publication command and manifest pins, redone in base (`ad3077c`, `bbc25de`, `7be6503`) | Superseded. Delete after the release session ends. |
| `audit/m2-audit-01` | `dabf76f` | 2 commits of audit assignment configuration | Owner decision: push as an archive tag or discard. |
| Other local branches | — | Tips are on GitHub or in base | Covered above. |

The many local worktrees under the operator's home folder (review, rehearsal and release worktrees) are operational state, not repository content. Remove them only after the release session ends, using `git worktree remove` and never `rm -rf`, and only after confirming that no uncommitted evidence remains (`git -C <worktree> status --short`).

## Safety verification before any closure or deletion

For every PR or branch proposed for closing or deletion, the executor must show:

1. `git merge-base --is-ancestor <tip> <accepted revision R>` succeeds; **or**
2. an `archive/<name>` tag exists on GitHub at exactly `<tip>` (`git ls-remote --tags origin archive/<name>`); **and**
3. for owner-approval records and the feedback register, the owner has decided to import or to archive (Owner rows above).

No closure may happen while an owner decision record still cites a PR or branch that is neither reachable from `main` nor tagged.

## Recommended promotion sequence

All steps happen **after** live M2 acceptance (Phase B stage 9, [RELEASE_PROCEDURE](../operations/RELEASE_PROCEDURE.md)), and each needs owner approval. The order minimises the risk of losing evidence.

```mermaid
flowchart TD
  A[Live acceptance passes on revision R] --> B[Record R and its evidence in PROJECT_STATUS]
  B --> C[Annotated tag v0.2.0 on R]
  C --> D[Archive tags for every unique-content PR/branch]
  D --> E[Owner decides imports: approval records, M2_BETA_FEEDBACK original]
  E --> F[Fast-forward main to R: verify ancestry, push R:main]
  F --> G[Rebase this documentation PR onto main; record R; merge]
  G --> H[Close incorporated and archived PRs with explanation and tag links]
  H --> I[Delete branches reachable from main; keep archive tags]
  I --> J[Protect main; M3 branches start from main]
```

1. **Freeze R.** R is the exact revision that passed live acceptance. It may be `b7bc839` or a later release commit. Record R, the manifest digest and the acceptance evidence in [PROJECT_STATUS](PROJECT_STATUS.md) and [MILESTONE_ACCEPTANCE](MILESTONE_ACCEPTANCE.md).
2. **Tag R.** Create annotated tag `v0.2.0` on R only after explicit promotion authorization; signing choice remains open.
3. **Archive tags.** Create `archive/pr-18`, `archive/pr-19`, `archive/pr-23`, `archive/pr-24`, `archive/pr-28`, `archive/pr-29`, `archive/pr-30`, `archive/pr-31`, `archive/pr-35` and `archive/m2-release-b1-proposal` at the heads listed above, and push them. Re-verify every SHA after pushing.
4. **Owner imports (optional).** Selectively copy privacy-reviewed sanitized summaries of approval records from #23 and #28–#31, and the feedback register if eligible, into `docs/history/` with source tag and SHA. Preserve pinned originals and archive exact source bytes; do not blindly import private records.
5. **Fast-forward main.** `git merge-base --is-ancestor main R` must succeed. Then `git push origin R:main`, without `--force`; a non-fast-forward must be refused. Check that `main` equals R.
6. **Documentation.** Rebase `docs/doc-consolidation-01` onto `main`. Conflicts are expected only in `AGENTS.md`, and only if R changed it. Update the revision references, re-run the documentation validation, and merge after review.
7. **Close PRs** with a comment naming the disposition, the commit or tag that contains the work, and this plan. Use the order: incorporated → archived → release stack (#40, #41 last).
8. **Delete branches** only once the safety verification passes for each. Keep all `archive/*` tags permanently.
9. **Baseline.** Enable branch protection on `main` (PR review required, no force-push). M3 work starts from `main` on `development/m3-*` branches.

**Not recommended:** merging historical PRs into `main` one by one; squash-merging the release stack (it destroys the exact accepted SHAs that the manifests and owner records bind); rebasing the release line; deleting any branch before its archive tag is verified.

## Owner decisions and execution gates

Approved policy: `v0.2.0`; archive and selectively import sanitized records; preserve pinned originals. See [decision log](DECISION_LOG.md#owner-confirmed-decisions-11-december-2026).

Still requires separate authorization: final accepted revision, exact archive/import inventory and privacy review, signing choice, remote changes, promotion, PR closures, branch deletion and protection changes. The owner explicitly withheld immediate promotion authorization. No operation has been executed.
