# Compact agent context

**Primary development moved to Codex on 28 December 2026.** Start with the [handoff](engineering/CODEX-HANDOFF.md): state of M3 to M9, tests, commands, decisions and work packages. It replaces older status lines below.

**29 December 2026.** M2 accepted (D28). The owner accepted M3 and M4 including both Sanskrit checks, the natural-language request and maintenance (D35).
**31 December 2026.** M1 through M6 are personally accepted (D36). The installed release is M6 `95a539772795`.
M7 Arogya is next, followed by M8 and M9. Keep all three qualified pins and the native engineering records.
All seven [roadmap decisions](PERSONAL_ROADMAP.md) are accepted (D34). M5–M7 passed engineering qualification.
Follow the [personal checks and sequential upgrades](engineering/PERSONAL-UPGRADES.md). The owner controls installation, live operation and merge to main.
M8 and M9 passed disposable PG17 and worker qualification. See [handoff](engineering/CODEX-HANDOFF.md) and [remaining work](engineering/PERSONAL-PACKAGES.md).
Earlier status and commercial milestone sequencing below are historical.
[FINAL-05](engineering/FINAL-05.md) holds the accepted PAN-07 result. Run `scripts/adhika-future-date.py` for future-date regression.
Earlier records: [FINAL-04](engineering/FINAL-04.md), [FINAL-03](engineering/FINAL-03.md), [FINAL-01 ledger](engineering/FINAL-01.md) and its
[consumption record](engineering/FINAL-01-GRANTS.md). Read them as history.

D26 personal-use line (Claude, 19 Dec 2026): branch `development/m2-personal-l2r` integrates every TC-03 candidate, the T-05 product settings, the Docker Telegram harness `scripts/l2test.py` (real worker), VM-03-01, WORKER-RECOVERY-04 and the lunar acceptance record. Owner procedure: [QUALIFICATION](QUALIFICATION.md); active-requirement revision: [D26-SIMPLIFICATION](engineering/D26-SIMPLIFICATION.md).

TC-03 targeted corrections (Claude, 19 Dec 2026): round-2 Codex review persisted verbatim ([record](engineering/reviews/TEST-INFRA-COMPLETION-02-CODEX-REVIEW-ROUND2.md)); budgets in [REVIEW-BUDGETS](engineering/REVIEW-BUDGETS.md). Candidates for Director disposition (no automatic review): lunar successor-03 `bcad599` (approval digest `efe3a600…`, priority, NOT adopted), Telegram `development/m2-l2r-tc03` @ `1dfa8b7` (T-01..T-09 corrected; **NOT source-complete: T-05 product blocker**), G-1 contract corrected (not adopted), VM `development/m2-vm-corr2` @ `2efbfc5`, worker `development/m2-worker-recovery-03` @ `a6cfbce`. See the [candidates brief](engineering/TEST-INFRA-COMPLETION-02-REVIEW.md) and the refreshed [owner procedure](engineering/TEST-INFRA-COMPLETION-02-OWNER-PROCEDURE.md).

TEST-INFRA-COMPLETION-02 round 2 (Claude, 19 Dec 2026): Telegram L2R native source is complete and fenced (exit 65) on `development/m2-tic02-l2r-final` @ `70ec901`; the G-1 evidence contract is proposed, not adopted. Unattended orchestration is parked ([DEFERRED-ORCHESTRATION](engineering/DEFERRED-ORCHESTRATION.md)). The VM corrections, lunar successor-02 (candidate `6d70b1c`, approval digest `90aa0c4e…`, NOT adopted) and worker-recovery-02 are on their own branches. Use the refreshed [owner procedure](engineering/TEST-INFRA-COMPLETION-02-OWNER-PROCEDURE.md) and the [round-2 review package](engineering/TEST-INFRA-COMPLETION-02-REVIEW.md). Source-complete only; nothing has been reviewed in round 2, qualified or run natively.

TEST-INFRA-COMPLETION-02 (Claude, 19 Dec 2026): HYBRID-03 findings remediated in [HYBRID-04](engineering/HYBRID-04.md) (autonomous dispatch stays blocked; see the H03-01 limitation), VM findings H03-06..09 in [TEST-INFRA-02-VM](engineering/TEST-INFRA-02-VM.md), L2R on branch `development/m2-tic02-l2r-integration`, lunar successor and worker readiness on their own branches. Use the single [owner procedure](engineering/TEST-INFRA-COMPLETION-02-OWNER-PROCEDURE.md) and the [consolidated review brief](engineering/TEST-INFRA-COMPLETION-02-REVIEW.md). Source-complete only; the frozen lunar plan expired at 2026-12-19 18:30 UTC and must not be run.

HYBRID-03 (Claude, 19 Dec 2026): independent review of the Codex handoff (custody commit `47e31ec`), owner bubblewrap launchers, coordinator/guest fixes, clock qualification tool and the single owner procedure are in [HYBRID-03](engineering/HYBRID-03.md). Real-boundary offline evidence includes two full coordinator runs; Codex consolidated review, launcher install and native steps remain owner-gated. The lunar plan window closes 2026-12-19 18:30 UTC.

## HYBRID-02 coordinator checkpoint

[HYBRID-02](engineering/HYBRID-02.md) implements the Director's owner-launched
coordinator architecture with separate external agent and verification adapters.
The final handoff has 41 HYBRID mocked tests, five legacy self-tests, 32 VM
mocked tests and 21 timeshift tests passing. TEST-INFRA-01 source is complete
within the changed-path scope. Owner qualification, independent review and
actual VM provisioning remain pending. The Windows HYBRID-01 original is preserved.

## Integrated Level 1 and Level 2 engineering

[Package C](evidence/l1l2/C-handoff.md) records the deterministic civil parser
corrections and two cases appended in civil manifest v2. Cycle 1 pins the
working-tree delta against the owner-reviewed artifacts. Owner re-adoption is
required before release. The [requirements matrix](M2_L1_L2_REQUIREMENTS_MATRIX.md)
tracks the pending decision on festival-named yearly civil rules and the
integrated native, worker, Adhika and dedicated Telegram evidence.

[Integration item I-1](evidence/l1l2/I1-handoff.md) aligns the civil, lunar,
worker source and worker restore templates on the pinned 56-file schema.
Claude review and exact integrated native evidence remain pending.

## Panchang functional closure

The [OD-20 Panchang closure record](M2_PANCHANG_CLOSURE_ENGINEERING.md) tracks
PAN-14/15 and the distinct OD-22 lunar-functional acceptance profile. Preserve
the accepted Gregorian suite and all 55 migration files. The independently qualified
fixture pack is adopted. OD-23 met all 20 civil expectations and passed nine lunar
cases. The final remediation corrects the conflict partner fixture and preserves
count-only SQL diagnostics. The lunar plan needs fresh exact native authorization.

## Gregorian recurrence extension

The [OD-20 and OD-21 package](M2_RECURRENCE_EXTENSION_01.md) adds mandatory
Gregorian recurrence and a bounded native-authorization design. Use the
[engineering record](M2_RECURRENCE_EXTENSION_ENGINEERING.md) for the feature
candidate and changed-path evidence. Native execution still requires exact
owner authorization.

## Current isolated UAT

The owner accepted the limited civil smoke at `ec61172` in draft PR #47 and waived the remaining seven-day observation under OD-19. The [civil functional batch](../tools/uat/isolated/NATIVE-FUNCTIONAL.md) adds a separate native profile and worker scenario. Fresh exact owner authorization is required for each execution. Gate B remains parked.

Start with AGENTS.md and [the active register](ACTIVE_TASKS.md). Use the
[integrated engineering checkpoint](M2_COMPLETION_RESULTS.md) for the exact
release source and test dispositions. The [exit matrix](M2_REMAINING_GATES.md)
records the remaining scientific, operational and owner gates.

## Product and architecture

Dincharya AI is a Telegram-only productivity assistant. Python typed services,
signed n8n relay, PostgreSQL 17, exclusive worker, revision-bound approvals and
positive delivery receipts. Uncertain delivery stays quarantined. Deterministic
commands and structured context precede at most one authorized typed model
fallback. Development and CI use mocks. No passive tracking or web dashboard.
Delhi is the qualified location. Keep ordinary astronomical Tithi recurrence
separate from religious observance. Keep the 300-second sunrise guard and
90-second publisher diagnostic.

## Current state

- Milestone 2 engineering complete under the [owner exit decisions](M2_OWNER_EXIT_DECISIONS.md).
  Draft PR #23 records [isolated closeout](M2_CLOSEOUT_RESULTS.md) at the exact
  native source `da999f95829d5cf2ffb4696cf81a938e15e3dfcb`. Read the [single
  attended runbook](M2_ATTENDED_RELEASE.md) before any authorized personal work.
- The 72-entry source disposition and 29 ordered migrations are adopted in
  scope. The exact n8n workflow qualified in isolation with authenticated echo,
  exclusive ownership, replay protection, persistent activation and bounded
  execution retention. Target promotion and activation still need owner review.
- Ordinary Delhi algorithm recurrence, both calendar conventions and qualified
  Adhika cases retain the existing scope. Future publisher comparisons remain
  optional. Complete religious observance, festival, Mahadvadashi, Parana/Hari
  Vasara and unsupported Kshaya were deferred by the owner. Keep unsupported
  requests withheld and preserve all direct evidence.
- Last recorded personal deployment was Release 2A. Existing personal state
  stays outside this engineering checkpoint. Actual custody, host power,
  backup/recovery, role provisioning and signed activation remain attended.

## Roadmap

Use the revised Milestone 2 exit matrix. Milestone 3, general-purpose Adhyayan,
requires a separate owner-directed assignment. See the [commercial roadmap](COMMERCIAL_MVP_ROADMAP.md).

## Efficient work

Use only relevant handoff sections, exact source pins and disposable fixtures.
Run changed-path checks and record exact branch, commit, commands, results and
blockers. Verify actual quota when shown. Keep coding inference and application
inference separate. Reuse accepted evidence when its source and scope match.

Planned renewal keeps the scheduling epoch. The production cutover candidate
adds migration 0030 and requires exact corrective-delta approval before personal
changes. See [planned cutover](M2_PLANNED_CUTOVER.md).
