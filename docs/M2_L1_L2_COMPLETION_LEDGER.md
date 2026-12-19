# M2-L1-L2-COMPLETION-01 — package ledger and checkpoints

Nonsecret, persistent coordination ledger for the [assignment](M2_L1_L2_COMPLETION_01.md).
It records packages, dependencies, owners, review independence, remediation
cycles and evidence so that work can resume after a provider quota interruption.
It grants no native, Docker, PostgreSQL or Telegram execution authority.

## Coordination

| Item | Value |
| --- | --- |
| Base | `004fd0a` (assignment) on `545f8e5` |
| Integration branch | `development/m2-l1-l2-completion-01` |
| Draft PR base | `development/m2-panchang-closure-01` |
| Coordinator | Claude Opus 5.5 (Claude Code subscription session) |
| Delegated providers | Codex CLI `codex exec` (ChatGPT subscription, sandboxed workspace-write, no network); Claude Code subagents (Claude subscription) |
| Orkestra | Installed, not used: its runtime was not demonstrated to enforce the two-agent, disjoint-ownership, no-network and no-credential boundaries required here. Direct CLI coordination is used. |
| Concurrency | At most two delegated agents, separate worktrees, disjoint file ownership, serial integration by the coordinator |
| Paid API fallback | None |
| Offline interpreter | `~/venvs/m2-context-safe` (Python 3.12.3, pinned httpx/numpy/telegram); system Python lacks these modules |

## Packages

| ID | Scope | Implementer | Independent reviewer | Worktree / branch | Status | Cycles used (max 3) |
| --- | --- | --- | --- | --- | --- | --- |
| A | Worker authority, delivery, duplicate suppression, recovery | Codex | Claude | `dincharya-l1l2-a` / `development/m2-l1l2-a-worker` | Claude review at `c34f336`: offline PASS-WITH-FINDINGS, native CHANGES-REQUIRED (2 High); cycle 1 at `8409523` reviewed PASS-WITH-FINDINGS (offline and native plan); cycle 2 at `b861b72` (1,263 tests OK); final changed-path review pending; native needs reviewed synthetic archive pins and exact grant | 1 |
| B | Time-shifted positive in-horizon Adhika boundary | Claude (coordinator design) | Codex | integration | Offline boundary, plan and guest cases done; Codex review CHANGES-REQUIRED (3 Blocker, 4 High) ([record](evidence/l1l2/B-review-codex-cycle0.md)); cycle 1 by Codex at `1c710cf` (1,265 tests OK; blocked plan `2533e17a…75be1`); Claude changed-path review pending; native blocked on QEMU/KVM/guest image provisioning | 1 |
| C | Mandatory M2 corrections and integrated L1 regression | Codex | Claude | `dincharya-l1l2-c` / `development/m2-l1l2-c-corrections` | Claude review at `dbaa2af`: CHANGES-REQUIRED (C-1 High, C-2/3/5/8 Medium); cycle 1 at `cbb37af` (1,275 tests OK; pinned re-adoption delta guard; C-4 owner decision); changed-path review pending | 1 |
| D | Dedicated Telegram L2 automation | Claude subagent | Codex | `dincharya-l1l2-d` / `development/m2-l1l2-d-telegram` | Final at `7caeea3`; final Codex review CHANGES-REQUIRED / BLOCKED ([record](evidence/l1l2/D-review-codex-cycle3-final.md)); merged at `f19b737` as an explicitly blocked offline draft; PD direction needed | 3 |
| E | Authorization consolidation and bounded broker assessment | Claude (coordinator) | Codex | integration | Queued | 0 |

## Checkpoints

| When | Event |
| --- | --- |
| 2026-12-13 | Ledger opened. Baseline with system Python: 68 import errors (httpx, numpy, telegram) are environmental. Pinned-venv baseline recorded below. |
| 2026-12-13 | Pinned-venv baseline at `004fd0a`: `~/venvs/m2-context-safe/bin/python -B -m unittest discover -s tests` ran 1,244 tests, OK, 10 skipped (27.6 s), identical to the recorded checkpoint. |
| 2026-12-13 | D implemented by Claude subagent at `6a60fdd`: 24-case manifest, template digest `2d09597c…f3b1`, manifest `5bec3afb…34f0`. Codex independent review dispatched (read-only). |
| 2026-12-13 | A implemented by Codex at `c34f336`: 8-case worker manifest `0ad5d464…f8a5`; template without archive pins refused. Claude independent review dispatched. C queued until an agent slot frees. |
| 2026-12-13 | Codex review of D at `6a60fdd`: CHANGES-REQUIRED, 4 Blocker / 8 High ([record](evidence/l1l2/D-review-codex-cycle0.md)). C dispatched to Codex in `dincharya-l1l2-c`. |
| 2026-12-13 | Claude review of A ([record](evidence/l1l2/A-review-claude-cycle0.md)). D remediation cycle 1 dispatched to its Claude implementer. |
| 2026-12-13 | C implemented by Codex at `dbaa2af`: civil manifest v2 (22 cases, `0ea17d26…2e27`), requirements matrix. Coordinator finding: `tests/test_release_readoption.py` rewritten to check the accepted Git snapshot; the original guard fails on the changed owner-reviewed dispatcher bytes, so this weakens a check. Required: restore the guard and accept only an exact pinned candidate re-adoption delta. A remediation cycle 1 dispatched to Codex. |
| 2026-12-13 | A cycle 1 committed at `8409523`. Claude reviewer resumed for A cycle-1 delta and C initial review. |
| 2026-12-13 | D cycle 1 committed at `fcac9ac` (template `261c00ea…0073`, manifest v2 `cd0eb697…76eb`). Codex dispatched for D cycle-1 delta and B initial review. |
| 2026-12-13 | Claude review of A cycle 1 and C ([record](evidence/l1l2/AC-review-claude-cycle1.md)). Coordinator ruling on C-1: keep the accepted-snapshot check, add a strict pinned working-tree re-adoption delta guard; owner re-adoption of the delta is a release prerequisite. A cycle 2 and C cycle 1 dispatched to Codex serially. |
| 2026-12-14 | **Quota checkpoint.** Claude subscription 5-hour limit reached (resets 20:00 UTC); D cycle-2 subagent stopped before changing source (resume it by message). A cycle 2 committed `b861b72`, C cycle 1 committed `cbb37af`. D cycle-1 and B reviews recorded. Resume order: B cycle 1 (coordinator), D cycle 2 (Claude), final changed-path reviews (A cycle 2 and C cycle 1 by Claude; B cycle 1 and D cycle 2 by Codex), then integration (resolve C-8), plans, readiness report, draft PR. |
| 2026-12-14 | Integrated A (cycle 2) and C (cycle 1) at `c29f8ca`; resolved C-8 by removing the legacy `civil-worker` entry from the v2 civil manifest. Full suite 1,294 tests OK, 10 skips. Offline plan templates at `c29f8ca`: civil-functional `f4571c3e…096a` (22 cases, 55 migrations + 2 upgrade inputs), lunar-functional `051501c4…bac0` (56), civil-worker `8946d025…8b73`, civil-worker-pre-send `a32781f0…50f8`, civil-worker-unknown `d3e20135…1b07` (all three blocked on archive pins), worker-source `45692cae…ea66`. Open integration item I-1: civil, lunar and worker profiles do not yet run on the same final schema (55 / 56 / 53 migrations); Package C requires one final schema. |
| 2026-12-14 | B cycle 1 (Codex, since Claude capacity was exhausted; Claude reviews next) committed `1c710cf` and integrated at `5c77a4b`; 1,302 tests OK. I-1 schema alignment dispatched to Codex in `dincharya-l1l2-i1`. |
| 2026-12-14 | Codex implemented I-1 offline on `5c77a4b`. Civil, lunar, worker-source and the three restore templates share the pinned 56-migration chain. The two civil upgrade inputs still bracket e0036. See the [I-1 handoff](evidence/l1l2/I1-handoff.md) for new pins and test results. Claude review and integrated native evidence remain open. |
| 2026-12-14 | I-1 integrated at `a5833f8` (1,303 tests OK, 10 skips). Integration branch and D branch pushed; draft PR #52 opened against `development/m2-panchang-closure-01`. **Resume order after the Claude reset:** (1) one Claude changed-path review of A cycle 2 (`8409523..b861b72`), C cycle 1 (`dbaa2af..cbb37af`), B cycle 1 (`7df8872..1c710cf`) and I-1 (`5c77a4b..a5833f8`); (2) Level 1 candidate freeze, plan digests and the consolidated grant request before the lunar window closes (20 Dec 2026 00:00 IST); (3) D cycle 2 (Claude), then Codex review, on its own Telegram track. |
| 2026-12-14 | Claude Sonnet changed-path review of A cycle 2, C cycle 1, B cycle 1 and I-1: **Level 1 READY-FOR-GRANT-REQUEST**, Low items only ([record](evidence/l1l2/L1-review-claude-cycle-final.md)). C cycle 2 (Codex) fixes the C-5 duration regression, plural tradition forms and stale wording. D cycle 2 restarted with a Claude Sonnet implementer (Opus limited until 20:00 UTC). |
| 2026-12-14 | C cycle 2 integrated; **Level 1 candidate frozen at `ed534b5`** (1,303 tests OK). Readiness report with G1–G3 approval digests written ([readiness](M2_L1_L2_READINESS.md)). G3 must start before 20 Dec 2026 00:00 IST. D cycle 2 (Claude Sonnet) still running. |
| 2026-12-14 | D cycle 2 committed `6dbdf1a`; Codex review CHANGES-REQUIRED; final automatic cycle 3 dispatched. Residual findings after cycle 3 go to the owner/PD; no further automatic cycles. |
| 2026-12-14 | D cycle 3 `f7d0960`; final Codex review CHANGES-REQUIRED / BLOCKED (1 new Blocker, 4 High, 9 open). Cycle budget exhausted. Handoff corrected and runbook marked blocked (`7caeea3`). Merged at `f19b737` (1,420 tests OK). Readiness report updated with remaining genuine blockers. |
| 2026-12-14 | **OD-25 native execution (governance `75bb886`).** From an exact export of `ed534b5`, serially, one invocation each, no retry: G3 lunar-functional 13/13 pass; G2 civil-functional 22/22 met (21 pass plus the declared clarification); G1 worker-source exit 0 with the archive pending review. All exit 0; launcher cleanup clean; host Docker inventory unchanged across all three. Evidence: [native](evidence/l1l2/native/README.md). |
| 2026-12-14 | **Part 2.** G1 archive independently qualified (Claude, cross-provider). Pins adopted: raw `f1ea9755…`, history `1df79f0c…`. G4–G6 rendered from the `ed534b5` export: civil-worker `5a7f7bf2…`, pre-send `b37208a0…`, unknown `d9cec286…`. Each awaits a fresh grant. [qualification](evidence/l1l2/worker/ARCHIVE-QUALIFICATION.md) |
| 2026-12-14 | **Part 3.** Shared VM assessment written. Codex review: VIABLE-WITH-CORRECTIONS (3 Blocker, 3 High), all adopted. The agent polkit grant is withdrawn; owner-only activation. [assessment](M2_L1_L2_VM_ASSESSMENT.md) |
| 2026-12-14 | **Part 5.** C-5: festival-named civil rules disclose their fixed Gregorian basis in previews and the rule list (commit `9f9d0ae`). Codex review running. |
| 2026-12-14 | **Part 4.** The L2R redesign contract is committed ([contract](M2_L2_REDESIGN.md)). Worktrees: `dincharya-l2r-oracle` (Claude Sonnet, running) and `dincharya-l2r-vm` (Codex, queued after the C-5 review). Cycle budget: 3 after the initial implementation. |
| 2026-12-14 | **C-5 closed (3/3 cycles).** Codex reviews: cycle 0 and cycles 1–2 CHANGES-REQUIRED. The cycle-3 final review closed both remaining items and raised two new Highs. One was a docstring overstatement, corrected at `6ec954a`. The other, the Level 2 conflict-page classifier, moves to L2R-ORACLE. The Gregorian basis is disclosed on every path, the observance fence holds, and the release manifest verifies. [final](evidence/l1l2/C5-review-codex-cycle3-final.md) |
| 2026-12-14 | **L2R initial implementations.** ORACLE `2466f21` (Claude Sonnet, 1,473 tests OK) and VM `f5ee269` (Codex, 1,444 tests OK) were merged with the integration head into `development/m2-l2r` at `88e0c9e` (1,501 tests OK, 10 skipped). Cross-provider reviews are running: Codex reviews ORACLE, Claude Sonnet reviews VM. |
| 2026-12-14 | **L2R cycle-0 reviews recorded.** Codex on ORACLE: CHANGES-REQUIRED (1 Blocker, 6 High). Claude on VM: CHANGES-REQUIRED (1 High integration, 3 Medium). Both name the same VM–oracle adapter gap. The adapter ruling is committed on `development/m2-l2r` (`f8ec994`). **Paused on owner instruction (Claude quota at 1%):** the ORACLE cycle-1 run was stopped early. Its partial changes are uncommitted and unreviewed in `/home/vasu1765/dincharya-l2r-oracle`. No further cycle was started. L2R remediation budget: 3 cycles, unused. To resume, rerun ORACLE cycle 1 from `f8ec994`, then the VM brief `brief-L2R-VM-c1`. |
