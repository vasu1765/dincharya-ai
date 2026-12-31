# Active task register

**Primary development moved to Codex on 28 December 2026.** Start with the [handoff](engineering/CODEX-HANDOFF.md): state of M3 to M9, tests, commands, decisions and work packages. It replaces older status lines below.

**29 December 2026.** M2 accepted (D28). The owner accepted M3 and M4 including both Sanskrit checks, the natural-language request and maintenance (D35).
**31 December 2026.** M1 through M6 are personally accepted (D36). The installed release is M6 `95a539772795`.
M7 Arogya is next, followed by M8 and M9. Keep all three qualified pins and the native engineering records.
All seven [roadmap decisions](PERSONAL_ROADMAP.md) are accepted (D34). M5–M7 passed engineering qualification.
Follow the [personal checks and sequential upgrades](engineering/PERSONAL-UPGRADES.md). The owner controls installation, live operation and merge to main.
M8 and M9 passed disposable PG17 qualification and upgrade rehearsals. The next owner step is M7. See [handoff](engineering/CODEX-HANDOFF.md) and [remaining work](engineering/PERSONAL-PACKAGES.md).
Earlier status and commercial milestone sequencing below are historical.
[FINAL-05](engineering/FINAL-05.md) holds the accepted PAN-07 result. Run `scripts/adhika-future-date.py` for future-date regression.
Earlier records: [FINAL-04](engineering/FINAL-04.md), [FINAL-03](engineering/FINAL-03.md), [FINAL-01 ledger](engineering/FINAL-01.md) and its
[consumption record](engineering/FINAL-01-GRANTS.md). Read them as history.

## HYBRID-02 and TEST-INFRA-01

D26 personal-use line (Claude, 19 Dec 2026): branch `development/m2-personal-l2r` integrates every TC-03 candidate, the T-05 product settings, the Docker Telegram harness `scripts/l2test.py` (real worker), VM-03-01, WORKER-RECOVERY-04 and the lunar acceptance record. Owner procedure: [QUALIFICATION](QUALIFICATION.md); active-requirement revision: [D26-SIMPLIFICATION](engineering/D26-SIMPLIFICATION.md).

TC-03 targeted corrections (Claude, 19 Dec 2026): round-2 Codex review persisted verbatim ([record](engineering/reviews/TEST-INFRA-COMPLETION-02-CODEX-REVIEW-ROUND2.md)); budgets in [REVIEW-BUDGETS](engineering/REVIEW-BUDGETS.md). Candidates for Director disposition (no automatic review): lunar successor-03 `bcad599` (approval digest `efe3a600…`, priority, NOT adopted), Telegram `development/m2-l2r-tc03` @ `1dfa8b7` (T-01..T-09 corrected; **NOT source-complete: T-05 product blocker**), G-1 contract corrected (not adopted), VM `development/m2-vm-corr2` @ `2efbfc5`, worker `development/m2-worker-recovery-03` @ `a6cfbce`. See the [candidates brief](engineering/TEST-INFRA-COMPLETION-02-REVIEW.md) and the refreshed [owner procedure](engineering/TEST-INFRA-COMPLETION-02-OWNER-PROCEDURE.md).

TEST-INFRA-COMPLETION-02 round 2 (Claude, 19 Dec 2026): Telegram L2R native source is complete and fenced (exit 65) on `development/m2-tic02-l2r-final` @ `70ec901`; the G-1 evidence contract is proposed, not adopted. Unattended orchestration is parked ([DEFERRED-ORCHESTRATION](engineering/DEFERRED-ORCHESTRATION.md)). The VM corrections, lunar successor-02 (candidate `6d70b1c`, approval digest `90aa0c4e…`, NOT adopted) and worker-recovery-02 are on their own branches. Use the refreshed [owner procedure](engineering/TEST-INFRA-COMPLETION-02-OWNER-PROCEDURE.md) and the [round-2 review package](engineering/TEST-INFRA-COMPLETION-02-REVIEW.md). Source-complete only; nothing has been reviewed in round 2, qualified or run natively.

TEST-INFRA-COMPLETION-02 (Claude, 19 Dec 2026): HYBRID-03 findings remediated in [HYBRID-04](engineering/HYBRID-04.md) (autonomous dispatch stays blocked; see the H03-01 limitation), VM findings H03-06..09 in [TEST-INFRA-02-VM](engineering/TEST-INFRA-02-VM.md), L2R on branch `development/m2-tic02-l2r-integration`, lunar successor and worker readiness on their own branches. Use the single [owner procedure](engineering/TEST-INFRA-COMPLETION-02-OWNER-PROCEDURE.md) and the [consolidated review brief](engineering/TEST-INFRA-COMPLETION-02-REVIEW.md). Source-complete only; the frozen lunar plan expired at 2026-12-19 18:30 UTC and must not be run.

HYBRID-03 (Claude, 19 Dec 2026): independent review of the Codex handoff (custody commit `47e31ec`), owner bubblewrap launchers, coordinator/guest fixes, clock qualification tool and the single owner procedure are in [HYBRID-03](engineering/HYBRID-03.md). Real-boundary offline evidence includes two full coordinator runs; Codex consolidated review, launcher install and native steps remain owner-gated. The lunar plan window closes 2026-12-19 18:30 UTC.

The [HYBRID-02 qualification procedure](engineering/HYBRID-02.md) accompanies the
executable source under `tools/hybrid/`, deterministic boundary probe payload
and exact owner-operated qualification/commit driver. All 99 focused tests pass. The
owner-launched coordinator prepares isolated worktrees, scopes commits, verifies
external test receipts and requires commit-bound independent Claude review.
External containment and actual inspection qualification remain pending. The
[VM bootstrap package](engineering/M2-VM-BOOTSTRAP-01.md) now has guest, host
and installer source. The prepared runtime is preserved and native execution
remains separately gated.

## M2-L1-L2 integration item I-1

The [I-1 handoff](evidence/l1l2/I1-handoff.md) records offline implementation
of the shared 56-migration schema and the new template pins. Claude review,
the independently reviewed final-schema worker archive, and exact native
authorization and execution remain open.

## M2-L1-L2 Package C

The [Package C handoff](evidence/l1l2/C-handoff.md) records the offline parser
evidence, the Cycle 1 review fixes and the renderable 22-case civil and 13-case
lunar plans. The full offline run in a loopback-capable environment, exact
integrated native acceptance and owner re-adoption before release remain open.
See the [requirements matrix](M2_L1_L2_REQUIREMENTS_MATRIX.md) for the pending
owner decision on festival-named yearly civil rules.

## M2-PANCHANG-CLOSURE-01

The [engineering record](M2_PANCHANG_CLOSURE_ENGINEERING.md) binds the lunar
candidate, independent review, and acceptance manifest to the accepted
20-case Gregorian baseline. OD-23 verified all civil expectations and nine
lunar cases before the conflict-override failure. The final cycle corrects the
partner fixture and report diagnostics. Both OD-23 authorizations were consumed.
The lunar plan needs exact authorization before 20 Dec 2026 IST. In-horizon
Adhika evidence, production CP6 and OD-22 Levels 2 and 3 retain their separate gates.

## M2-RECURRENCE-EXTENSION-01

OD-20 and OD-21 add mandatory Gregorian interval recurrence to M2. The
[engineering record](M2_RECURRENCE_EXTENSION_ENGINEERING.md) ties changes to the
accepted civil base, records offline and independent evidence, and identifies
the new native manifest. Worker delivery and native execution retain their
separate authorization gates.

## Draft PR #47

The owner accepted the second Gate A civil smoke at `ec61172`. It exited 0 after 66 host checks, seven child assertions and verified cleanup. The [first functional expansion](../tools/uat/isolated/NATIVE-FUNCTIONAL.md) is a separate draft with native execution pending exact owner authorization. The remaining seven-day observation was waived under OD-19. Gate B remains parked.

Draft PR #48 tracks the targeted remediation. Civil acceptance records the silent conflict approval as a product failure and adds a superseded approval regression. The worker profile is blocked pending a reviewed restore and finalized daily cutover before runtime binding.

Civil Invocation #1 at `96519b4` preserved six passes and two expected outcomes. CIV-MODIFY-CANCEL stopped at a SQL insert-count assertion and five cases remained unrun. Its authorization was consumed. [The targeted diagnosis](../tools/uat/isolated/NATIVE-FUNCTIONAL.md#invocation-1-and-targeted-diagnosis) records the source-backed replacement preference expectation and the new count-only failure evidence.

The Project Director accepted Invocation #2 at `f7e74b4`. All 14 cases ran. Eleven passed, two met expected outcomes and CIV-CONFLICT-APPROVAL committed with a silent, reserved edit. Cleanup passed. M2-CONFLICT-ACK-01 repairs the acknowledgement in a separate draft and requires fresh owner authorization for native verification. [Invocation #2 and candidate scope](../tools/uat/isolated/NATIVE-FUNCTIONAL.md#invocation-2-and-acknowledgement-fix)

The [integrated engineering checkpoint](M2_COMPLETION_RESULTS.md) records
precise evidence. The [exit matrix](M2_REMAINING_GATES.md) tracks the active
release gates. This register grants no execution or activation authority.

| ID | Scope | Status and evidence |
| --- | --- | --- |
| OC-001 / REVIEW-001 | Independent Delhi calculation evidence | Integrated at `5ad627c` from draft #22 as partial evidence. Retain the exact limitations in [the OC-001 report](OC001_CALENDAR_QUALIFICATION.md). |
| CX-001 / CX-001B / INTENT-002 | Deterministic local intent, typed parameters and lunar routing | Draft #19 lineage included in #20 and #23. Focused adversarial and signed dispatcher evidence accepted within scope. |
| DESIGN-002 / DUR-001 / DUR-001A | Duration and generic persistence contracts | Duration from draft #20 and later generic persistence integrated. Concurrent approval, conflict rollback and reminder offsets scoped native acceptance carry forward. |
| PREF-001 | Typed and persistent preferences | Draft #21 resolver integrated. Reviewed settings, persistence and unchanged history covered by prior PG17 and the integrated functional acceptance. |
| INTEGRATE-001 / INTEGRATE-002 / LUN-001 / LUN-002 | Generic lunar profiles and atomic complementary members | Synthetic persistence and both-Paksha approval accepted in draft #23. No real publication. |
| CAL-002 to CAL-005 / SEC-002 | Pinned projector, controlled admission and initial independent evidence | Native authority acceptance and hardening integrated. CAL-005A offline scope and historical evidence retained. |
| REC-OVERNIGHT / INT-005 / INT-006 | Recovery custody, epoch, delivery and integration | Draft #27 accepted at `27920b09d93b77dcd417a403af5a0049da4c3deb` and adopted in draft #23. Real custody and operating configuration require review. |
| PERF-001 / REC-006 | Segmented journal and fresh-cluster recovery | Integrated at `9c48ba3` and `e798d90`. End-to-end encrypted restore and one fake transport passed. Real independent custody remains open. |
| CAL-006 / CAL-007 | Wider ordinary and named anniversary qualification | 30 monthly profiles, 15 compatible pairs and eight named annual profiles qualified offline within the exact January–March 2027 Delhi scope. Need wider direct observation and future intercalary evidence. |
| FEST-003 | Tradition-specific observance and exception evidence | Research from draft #24 reviewed and unqualified routing fenced. Need independently verified tradition-specific rules and complete exception coverage. |
| Functional / OPS-003 | Signed Telegram journeys and daily local checkpoints | Functional and synthetic operating checks passed through migration 0027. Real parked snapshot, health, custody, storage and physical qualification remain open. |
| M2-FINAL-ENGINEERING | Exact source handoff, algorithm capability and operational adapters | Engineering source `64b4c89e0fada345556ed38774e9f0fa600bdbd4`. Source proposal, restored unexpired grant denial, algorithm provenance and parked native backup/restore accepted in the tested scope. See M2_FINAL_ENGINEERING.md. |
| M2-CLOSEOUT | Source adoption, signed n8n lifecycle and revised milestone exit | Engineering complete. Draft #23 includes exact 72-entry adoption, native n8n restart and retention evidence, and owner-approved observance/Kshaya deferrals. See M2_CLOSEOUT_RESULTS.md. |
| M2-PERSONAL | Attended operational readiness and activation | Pending scope-specific owner authorization and current host, custody, backup, recovery, relay promotion and migration checks. Use M2_ATTENDED_RELEASE.md. |
| M2-STAGE1-REAL-SCHEMA | Experimental civil conflict override, journal and recovery | Formally accepted at `50107669df58f705823d3c666eef80bf37734afd` in draft PR #38. Follow the [unified workstream](M2_UNIFIED_CONFLICT_OVERRIDE.md) for combined recurring civil and lunar development. Native execution requires separate exact authorization. |
| M2-UNIFIED | Unified civil and lunar conflict override | Accepted at `ae68c7f12a45adb8ab131d7134556c89eabd4ad4` (972/972 native, 1,129 offline). Development closed. See [acceptance](M2_UNIFIED_ACCEPTANCE.md). Migration promotion and activation are separate. |

Keep worktrees isolated and serialize native runs on Acer. Preserve exact
historical results. Verify actual allowance when shown and checkpoint coherent
work before exhaustion. Reuse the current release evidence when its exact
scope applies.

## Planned personal cutover

The M2 cutover correction uses migration 0030 on the isolated development branch. Personal deployment and seven-day operational acceptance await exact corrective-delta approval and separate activation of the reviewed manifest. [Planned cutover](M2_PLANNED_CUTOVER.md).
