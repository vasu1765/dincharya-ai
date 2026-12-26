# Dincharya AI — handoff

[FINAL-05](engineering/FINAL-05.md) retires nested KVM and holds the accepted PAN-07 result and the lunar publication deferral (D27).
Run `scripts/adhika-future-date.py` for future-date regression.
[FINAL-04 closure record](engineering/FINAL-04.md) is the current status and the owner's next actions. Use revision
`4193236` and the [upgrade session](engineering/M2-UPGRADE-SESSION.md) for the personal database and Level 3. Draft PR #54 is at `0678ef6`.

[FINAL-03 release and acceptance](engineering/FINAL-03.md) (26 December, earlier) supersedes older status entries.
R `85a3a2c` carries the confirmed seven source rows and the attended corrections. Reuse 7/7 synthetic
cases including daily restore. The [clock probe](engineering/FINAL-03-VM.md) is owner-operated and single-use.
PAN-07 and attended L3 remain open. Keep production under STOP and M3 implementation held.

[FINAL-01 acceptance ledger](engineering/FINAL-01.md) supersedes the historical pending lists below.
FINAL-02 (25 Dec 2026): the VM path is automated in [FINAL-02-VM](engineering/FINAL-02-VM.md) and waits on the owner's two host commands (host password, guest credentials, exact digests).
Use the [consumption record](engineering/FINAL-01-GRANTS.md) before selecting any native task.
Civil 22/22, lunar 13/13, restart 4/4, amended expiry 3/3 and focused Telegram 4/4 local and 3/3 live passed. OD-27 reconciled. KVM guest acceptance and Level 3 remain open. Keep personal operation under STOP.

M2 closeout and M3 preparation docs (Claude, 25 Dec 2026), documentation only. The [requirements reconciliation](engineering/M2-REQUIREMENTS-RECONCILIATION.md) gives the status and evidence of every M2 row: 37 accepted, 1 OPEN-VM (PAN-07), 5 publication-gated, 8 OPEN-L3 and 19 deferred. It records 12 discrepancies. The [functional backlog](engineering/M2-FUNCTIONAL-BACKLOG.md) orders the exit blockers and the owner questions (C-4, worker recorder exceptions, publication scope). The [M3 Adhyayan specification](M3_ADHYAYAN_SPEC.md) is a draft, and implementation stays HELD under OD-22.

M2 L3 automation (Claude, 25 Dec 2026): `scripts/l3test.py` rehearses laptop deployment, reboot recovery, persistent database, missed reminders, duplicate-worker prevention and backup/restore on disposable Docker with the real worker. It passed 6/6 at `af34b57` with an empty scoped inventory. Attended mode refuses without the exact plan digest and has not been run. `scripts/daily-restore.sh` is repaired (BL-16, owner decision: retain and repair): it uses the reviewed role list and the e0034 validated fence, and `L3-DAILY-RESTORE` restores a current-schema archive with it (`9ec8ce5`; Codex ACCEPT). FINAL-02 VM candidate `07f717d` (Codex ACCEPT after attempt-2 corrections) awaits the owner re-run of `scripts/vm-final02.py prepare`; full offline suite 2,501 OK, 10 skipped. FINAL-02 attempt 3 sealed the guest (`e60c0717…`) and stopped at `vm plans` (service checkout lost its executable bits); `scripts/vm-final02.py resume-plans` (Codex ACCEPT at `ca5d674`) renders the two digests from the sealed attempt. Release manifest reconciled at `d8287df` (six entries, Codex ACCEPT; L3 rehearsal 7/7). The archived scanner is restored to its package bytes, and `.sha256` manifests are scanned by `scripts/check-safe-manifest.py` (`d878f6d`). The four-row re-adoption record (7 rows in all, closeout PASS) awaits owner confirmation on local branch `proposal/m2-final-readoption`; see [M2-RELEASE-ADOPTION-PACKET](engineering/M2-RELEASE-ADOPTION-PACKET.md) §4 and the [L3 attended approval packet](engineering/M2-L3-ATTENDED-APPROVAL-PACKET.md). FINAL-02 attempt-3 `execute` consumed the clock grant `bd4fbedd…` and stopped `Unqualified`; the launcher had discarded the reason. The diagnosing launcher and `renew-clock` (`259c6a5`, `a415651`) reuse the sealed image with a fresh run root (predicted clock `ef8503a1…`, Adhika `071c5d84…`); see [FINAL-02-VM](engineering/FINAL-02-VM.md). See [L3-OPERATIONAL-ACCEPTANCE](engineering/L3-OPERATIONAL-ACCEPTANCE.md).

PERSONAL-L2R live qualification (Claude, 24 Dec 2026): the Telethon adapter now runs every client call on its own loop (the `start()` TypeError and a latent `disconnect()` defect), handles Telegram's refusal of presses on removed controls and the per-side message ids, and passes 18/18 real Telegram journeys plus 23/23 local. Awaiting one targeted Codex review. See [PERSONAL-L2R-LIVE-QUALIFICATION](engineering/PERSONAL-L2R-LIVE-QUALIFICATION.md).

PERSONAL-L2R live closure (Claude, 19 Dec 2026): Codex accepted `544b4d5`. Three live-dispatch defects are corrected: 18 live cases, lunar fixture provisioning, cleanup exit. See [REVIEW-BUDGETS](engineering/REVIEW-BUDGETS.md#personal-l2r-live-integration-closure-codex-acceptance-of-544b4d5-19-december-2026).

PERSONAL-L2R final (Claude, 19 Dec 2026): Codex accepted the D26 architecture, T-05, VM-03-01, worker recovery, the lunar successor and the asyncio diagnostic. L2-01 to L2-05 are corrected; the harness passes 23/23 with the real worker. See [REVIEW-BUDGETS](engineering/REVIEW-BUDGETS.md#personal-l2r-review-codex-19-december-2026-under-d26) and [QUALIFICATION](QUALIFICATION.md).

D26 personal-use line (Claude, 19 Dec 2026): branch `development/m2-personal-l2r` integrates every TC-03 candidate, the T-05 product settings, the Docker Telegram harness `scripts/l2test.py` (real worker), VM-03-01, WORKER-RECOVERY-04 and the lunar acceptance record. Owner procedure: [QUALIFICATION](QUALIFICATION.md); active-requirement revision: [D26-SIMPLIFICATION](engineering/D26-SIMPLIFICATION.md).

TC-03 targeted corrections (Claude, 19 Dec 2026): round-2 Codex review persisted verbatim ([record](engineering/reviews/TEST-INFRA-COMPLETION-02-CODEX-REVIEW-ROUND2.md)); budgets in [REVIEW-BUDGETS](engineering/REVIEW-BUDGETS.md). Candidates for Director disposition (no automatic review): lunar successor-03 `bcad599` (approval digest `efe3a600…`, priority, NOT adopted), Telegram `development/m2-l2r-tc03` @ `1dfa8b7` (T-01..T-09 corrected; **NOT source-complete: T-05 product blocker**), G-1 contract corrected (not adopted), VM `development/m2-vm-corr2` @ `2efbfc5`, worker `development/m2-worker-recovery-03` @ `a6cfbce`. See the [candidates brief](engineering/TEST-INFRA-COMPLETION-02-REVIEW.md) and the refreshed [owner procedure](engineering/TEST-INFRA-COMPLETION-02-OWNER-PROCEDURE.md).

TEST-INFRA-COMPLETION-02 round 2 (Claude, 19 Dec 2026): Telegram L2R native source is complete and fenced (exit 65) on `development/m2-tic02-l2r-final` @ `70ec901`; the G-1 evidence contract is proposed, not adopted. Unattended orchestration is parked ([DEFERRED-ORCHESTRATION](engineering/DEFERRED-ORCHESTRATION.md)). The VM corrections, lunar successor-02 (candidate `6d70b1c`, approval digest `90aa0c4e…`, NOT adopted) and worker-recovery-02 are on their own branches. Use the refreshed [owner procedure](engineering/TEST-INFRA-COMPLETION-02-OWNER-PROCEDURE.md) and the [round-2 review package](engineering/TEST-INFRA-COMPLETION-02-REVIEW.md). Source-complete only; nothing has been reviewed in round 2, qualified or run natively.

TEST-INFRA-COMPLETION-02 (Claude, 19 Dec 2026): HYBRID-03 findings remediated in [HYBRID-04](engineering/HYBRID-04.md) (autonomous dispatch stays blocked; see the H03-01 limitation), VM findings H03-06..09 in [TEST-INFRA-02-VM](engineering/TEST-INFRA-02-VM.md), L2R on branch `development/m2-tic02-l2r-integration`, lunar successor and worker readiness on their own branches. Use the single [owner procedure](engineering/TEST-INFRA-COMPLETION-02-OWNER-PROCEDURE.md) and the [consolidated review brief](engineering/TEST-INFRA-COMPLETION-02-REVIEW.md). Source-complete only; the frozen lunar plan expired at 2026-12-19 18:30 UTC and must not be run.

HYBRID-03 (Claude, 19 Dec 2026): independent review of the Codex handoff (custody commit `47e31ec`), owner bubblewrap launchers, coordinator/guest fixes, clock qualification tool and the single owner procedure are in [HYBRID-03](engineering/HYBRID-03.md). Real-boundary offline evidence includes two full coordinator runs; Codex consolidated review, launcher install and native steps remain owner-gated. The lunar plan window closes 2026-12-19 18:30 UTC.

## Standing owner decision — personal-use engineering policy (19 December 2026)

Dincharya AI is a strictly personal, single-user application; the owner is and
will remain its sole user. This decision supersedes stricter requirements in
older sections wherever they conflict. Historical records stay as written.

- Prioritize functional correctness, reliability, simplicity, maintainability,
  development speed and subscription cost over enterprise-grade security. Do not
  apply SaaS, multi-tenant, zero-trust or adversarial standards without a
  specific practical requirement.
- Prefer the simplest working implementation. Avoid unnecessary security layers,
  cryptographic evidence chains, dependency inventories, executable/config
  hashing, custom process and storage attestation, repeated approval layers and
  repeated comprehensive reviews. Minor hardening concerns never block
  functional work.
- Trust ordinary Claude and Codex engineering. Use normal Git history, focused
  tests and independent review. Prefer practical Docker, VM and temporary
  database isolation for tests.
- Test credentials: dedicated, revocable test identities in ordinary secure
  storage; terminating and disposing of the credential-bearing environment plus
  reasonable cleanup is sufficient. No adversarial proof of removal.
- Retain normal TLS verification, ordinary credential protection, backup and
  restore, safeguards against accidental destructive operations and personal
  data loss, subscription-only inference with no unexpected paid usage.
- Production deployment, destructive personal-data operations, secret
  disclosure and paid API use still need explicit owner approval.

## HYBRID-02 source checkpoint — 19 December 2026

The Director separated owner-launched coordination from sandboxed agents.
`tools/hybrid/dincharya_hybrid.py` is the executable candidate and
the HYBRID and VM source-focused suites contain 99 passing tests in total. The
[consolidated qualification procedure](engineering/HYBRID-02.md) defines the
external launcher contracts and synthetic owner-run qualification. Initial
Claude authentication passed but its one actual inspection probe timed out;
local DNS resolution checks failed within this coding-agent sandbox. No further
inference probe, native run, production credential access, push or merge was
performed. TEST-INFRA-01 source is implemented; owner qualification, review and native provisioning remain open.

## M2-L1-L2-COMPLETION-01

The [package ledger](M2_L1_L2_COMPLETION_LEDGER.md) is the resumption point for
packages A–E and L2R. OD-26 transfers coordination to Codex. G4 consumed its
sole grant and stopped at PostgreSQL startup, with no worker case evidence.
G5 and G6 remain unused. Review the [cleanup record](evidence/l1l2/native/README.md#od-26-worker-batch)
and [final regression checkpoint](evidence/l1l2/OD26-REGRESSION.md).

### Integration item I-1

The [I-1 handoff](evidence/l1l2/I1-handoff.md) gives the shared 56-file
migration digest, template pins and offline checks for civil, lunar,
worker source and worker restore. Independent review and integrated native
acceptance remain pending.

### Package A worker candidate

Package A Cycle 2 adds review SQL to the separately granted archive source,
checks for unexpected migration rows and corrects worker tick timing. Its
[handoff](evidence/l1l2/A-handoff.md#cycle-2) records the offline results and
the remaining independent review, archive adoption and native grants.

### Package C corrections

Start with the [Package C handoff](evidence/l1l2/C-handoff.md) and the
[requirements matrix](M2_L1_L2_REQUIREMENTS_MATRIX.md). They bind the signed
civil parser corrections, appended civil acceptance cases and lunar lifecycle
limits to the historical OD-23 scopes and pending integrated evidence.
Cycle 1 adds the pending owner re-adoption delta for the reviewed artifacts
that differ in the working tree. Owner re-adoption is required before release.

## Panchang functional closure

Start from the [closure engineering record](M2_PANCHANG_CLOSURE_ENGINEERING.md).
It records the elapsed annual Tithi correction, typed joint coverage selection,
independent review, and a distinct 13-case native lunar manifest. The public assets were
provisioned and the fixture pack is independently reviewed and adopted.
OD-23 met all 20 civil expectations and passed nine lunar cases before the
conflict-override failure. The final OD-20 cycle corrects the civil partner
fixture and carries count-only lunar SQL diagnostics. Both prior authorizations
are consumed. Exact lunar authorization, the PAN-07 owner decision and the
remaining OD-22 gates are open.

## Gregorian recurrence extension

OD-20 and OD-21 define the [Gregorian recurrence package](M2_RECURRENCE_EXTENSION_01.md).
The [engineering record](M2_RECURRENCE_EXTENSION_ENGINEERING.md) tracks the
feature, candidate migrations, independent review and native manifest. Existing
civil and lunar evidence retains its original source binding. The
[native batch authorization proposal](M2_NATIVE_BATCH_AUTHORIZATION_DESIGN.md)
is a separate design for future review. Acer remains gated by exact owner authorization.

## Draft PR #47 isolated UAT

The second attended Gate A run at `ec61172` passed the limited civil smoke in 13.883 seconds with 66 host checks, seven child assertions, 53 migrations and verified cleanup. The owner waived the remaining observation period under OD-19 and directed development and testing to continue. The [first functional batch](../tools/uat/isolated/NATIVE-FUNCTIONAL.md) records the exact mandatory scope and a separate worker profile. Native execution requires new exact owner authorization. Gate B remains parked.

Draft PR #48 records the scoped remediation after independent review. The civil report retains verified SQL and journal evidence for a silent conflict approval while failing the user journey. The worker requires verified restore evidence and a finalized cutover before acquiring runtime sessions. See the [functional runbook](../tools/uat/isolated/NATIVE-FUNCTIONAL.md).

The first attended civil functional invocation at `96519b4` exited 1 in 17.767 seconds. Six cases passed, two met their expected outcomes and five remained unrun after the CIV-MODIFY-CANCEL count assertion. Isolation and cleanup passed. UAT-FUNCTIONAL-02 corrects the replacement-preview preference expectation based on the application and migration contract and adds count-only diagnostics. [Invocation evidence and diagnosis](../tools/uat/isolated/NATIVE-FUNCTIONAL.md#invocation-1-and-targeted-diagnosis)

The Project Director accepted the second diagnostic at `f7e74b4`. All 14 cases ran in 18.147 seconds, with 11 passes, two expected outcomes, and one verified product failure. CIV-MODIFY-CANCEL passed and CIV-CONFLICT-APPROVAL left its edit reserved after a committed decision. Cleanup passed. M2-CONFLICT-ACK-01 repairs the callback result handling and adds receipt and replay coverage in a separate draft. [Invocation #2 and fresh verification scope](../tools/uat/isolated/NATIVE-FUNCTIONAL.md#invocation-2-and-acknowledgement-fix)

## Experimental M2 Stage 1

See the [engineering record](M2_STAGE1_ENGINEERING_RECORD.md) for Codex
ownership, draft PR #38, the current experimental checkpoint and native
execution prerequisites. The accepted schema-0032 and prototype results
remain historical evidence. The owner has authorized offline engineering.
Stage 1 acceptance and native execution remain separate gates.

## Milestone 2 engineering closeout

PR #23 records [engineering complete under the revised owner scope](M2_CLOSEOUT_RESULTS.md).
The 72-entry source decision and 29 migrations verified. The exact inactive
relay render, isolated n8n 2.47.3 restart, signed journal journey, replay and
bounded retention passed. The owner-approved religious observance and Kshaya
deferrals stay outside M2. Continue only through the [attended personal
release checklist](M2_ATTENDED_RELEASE.md) after separate authorization.

## Previous Milestone 2 engineering checkpoint

Draft PR #23 has the exact [final engineering results](M2_FINAL_ENGINEERING.md).
Release source `64b4c89e0fada345556ed38774e9f0fa600bdbd4`, migrations 0001–0029
and 225 checksums. The restored old grant failed at the exact renewed epoch
boundary. The native algorithm and local encrypted checkpoint paths passed
with unchanged Docker inventory. The owner policy qualifies algorithms using
reviewed historical and structural evidence, with future publisher comparisons
optional. Keep direct receipts and real publication authority separate.
The [exit matrix](M2_REMAINING_GATES.md) and [attended checklist](OPS003_LOCAL_CHECKPOINTS.md#attended-provisioning-before-personal-beta)
identify pending source, exceptional calendar, custody and activation decisions.

## Historical integrated Milestone 2 checkpoint

Draft PR #23 contains recovery integration, segmented authority history, wider
offline calendar evidence, signed daily functional acceptance and attended
local checkpoint support. The exact tested release source is
`ca1005801fea0e19949346d24c35fb16f44d95a1`. All 204 hashes matched and the
journey, populated upgrade and functional native modes exited 0 with unchanged
Docker inventory. Offline discovery plus scoped reruns resolved 660 test cases.
The [integrated report](M2_COMPLETION_RESULTS.md) records exact evidence, the
finite 2027 calendar bounds and the [remaining gates](M2_REMAINING_GATES.md).
Milestone 2 remains open. Use the [attended checklist](OPS003_LOCAL_CHECKPOINTS.md)
only after the applicable scientific and operational gates close. Earlier
checkpoints below are retained at their original scope.

## Historical recovery checkpoint

INT-005 adds migration 0026 and explicit journal custody for daily and
recorded startup. The scoped startup and recovery journey passed at
`40cc2e6` and the populated upgrade passed at `1bbf262`. The recovery journey
made one fake transport call across both databases. Both runs left Docker
inventory unchanged. See [the INT-005 review](INT005_RECOVERY_READINESS.md)
for the exact tests, journal scaling proposal and unresolved production
custody, fresh-cluster restore and integration gates.

Before INT-005, draft PR #27 included migrations 0019–0025. At `8157c2e`, the full native
synthetic journey used one transport invocation across pre-send restoration
and receipt reconciliation. Two activation SIGKILL checks and a populated
upgrade also passed. Earlier worker exclusion and backend termination checks
carry forward from `ed8a141`. Production custody and integration require
separate review. See [the completion report](REC_OVERNIGHT_COMPLETION.md) and
[the prior checkpoint](REC_OVERNIGHT_CHECKPOINT.md).


## SEC-002B and CAL-003B

CAL-003B passed disposable PG17 at `8f120ad88c4152cc87eb1eed685012353d0c705e`.
The SEC-002A candidate from draft PR #25 (`8a16f1c4f9df8e33d4bc38f64e0a6057e9f359f1`)
was reviewed and integrated with corrections for worker claim permissions and
lock order, and for authorization expiry during lock contention.

At `bfac54ad6f8dcc620ba9a53536bd88c708faacd9`, the `lunar`, `lunar-members`
and `lunar-qualification` PG17 modes all exited 0 through migration 0018.
Each fixture was removed and its Docker inventory comparison matched. Grant
UPDATE, DELETE and TRUNCATE were rejected. Two queued authorization sessions
produced one new grant and one stale result. Two queued publication sessions
produced one profile and one replay rejection. Post-race SQL independently
counted grant history, profile and forecast rows, and absence of scheduling
bindings for the race profile. The existing single-member and paired scheduling
fixtures passed reminder and history checks. Eighty focused offline tests passed.

The broader legacy offline baseline remains environment dependent. The system
interpreter lacks HTTPX, NumPy and Telegram SDK dependencies. The available
venv runs the focused suite, but the six legacy Telegram SDK fixture cases
require a separate compatible environment. Its 22.5 SDK makes
`BaseRequest.read_timeout` abstract, and the legacy fixture targets the
`21.11.1` gateway pin. No dependency installation was needed for this run.

Independent scientific qualification and distinct publication and owner
approvals remain required. Restoration of qualified authority remains blocked
pending separately accepted recovery controls and an external ledger.
See [SEC-002A](SEC002A_CAL003A_HARDENING.md) for the restore barrier and
[CAL-003A](CAL003A_CONTROLLED_ADMISSION.md) for the admission contract.

## LUN-002B

Migration 0015 binds both Pakshas to one owner proposal and preserves the
existing occurrence and reminder ledger. Fifty focused offline tests passed.
Native acceptance remains pending separately scoped execution.
[Contract and disposable PG17 command](M2_MULTI_PAKSHA_CHECKPOINT.md)

## PREF-001B

Settings persistence and authenticated review are implemented in migration 0013.
50 focused offline tests passed. Scoped PG17 acceptance remains pending.
[Contract, acceptance command and limits](M2_PREFERENCES_ACCEPTANCE.md)

## LUN-001

Generic lunar profiles, forecasts and scheduling are implemented for synthetic review.
43 focused offline tests passed. Scoped native PG17 acceptance remains pending.
[Contract, verification and release gates](M2_LUNAR_PERSISTENCE_ACCEPTANCE.md)

## INTEGRATE-001

Candidate source revisions and focused test evidence are recorded in
[M2 integration results](M2_INTEGRATION_RESULTS.md). Calendar evidence is
partial calculation evidence. No new scheduling profile is authorized.

## DUR-001 offline checkpoint

Duration approval, occurrence snapshots and conflict handling are ready for the
scoped synthetic PG17 run. [Evidence and command](M2_DURATION_ACCEPTANCE.md)

## CX-001 local intent draft

See [the bounded corpus and remaining scope](CX001_LOCAL_INTENT.md).
The 113-case safety corpus and focused dispatcher checks pass. Wider multilingual
grammar, duration persistence and qualified lunar integration remain open.
## PREF-001A

Pure typed preference snapshots and proposal resolution are ready for review.
[Contract and focused checks](M2_PREFERENCES_CONTRACT.md)
## OC-001 independent calendar qualification — 2 December 2026

The isolated `development/opencode-m2` workstream adds a reusable digest-pinned extractor and independent PAC 1947/1948 plus continuous Drik Delhi 2026–2027 fixtures. It preserves the 2023 PAC discrepancy and records a second, 8 December 2026 PAC month-label discrepancy with direct Delhi Amanta/Purnimanta resolution. The result is a calculation-qualification candidate only: 2028–2030, complete direct annual-name coverage, festival exceptions, persistent integration and release approval remain gated. Final evidence: 727 Delhi matches/three guarded/no disagreement; 2026 monthly 682 selected matches with 18 repeated, 34 skipped, four boundary and four sunrise-model withholding; 2027 monthly 680 selected matches with 22 repeated, 34 skipped and four boundary withholding. PAC 1947 passed 362/three guarded; PAC 1948 passed 359/five guarded with the documented source discrepancy. All 32 guarded direct-month comparisons and 60 ordinal/convention selected-coverage pairs passed. Eight extraction/source tests passed (seven plus one declared skip without public inputs), two policy tests and the prior generic/four festival regressions passed. Full result validation also passed under `python -O`, with negative leakage/mismatch/coverage checks. See [the qualification report](OC001_CALENDAR_QUALIFICATION.md) for source hashes, coverage, dispositions and exact offline commands. No database, messaging, Docker, application model or live service was used. Coding-agent execution is `opencode-go/kimi-k3.1-pro`; reasoning effort and remaining allowance are not exposed by this harness, Read-only public-research and independent-review subagents were used; no paid/provider fallback was initiated.


## Current roadmap decision — 30 November 2026

Read [commercial MVP roadmap](COMMERCIAL_MVP_ROADMAP.md) before planning new work. The pending M2 final calendar qualification/integration task remains next; no deployment or paid inference authorized. After M2 acceptance specify general-purpose Adhyayan for adult students, professionals and optional spiritual learners. Dincharya + Adhyayan form the proposed first commercial product, gated on intelligence qualification and multi-user security. Later domains do not block the MVP. All existing acceptance evidence and live release boundaries remain unchanged.

## Milestone 2 calendar completion checkpoint

The isolated branch adds one parameterized Delhi lunar projector and a
separate tradition-aware festival evaluator. The public grid covers 731 PAC
rows and 365 independent Drik Delhi sunrise rows. The PAC discrepancy on
27 December 2023 remains recorded. General recurring calendar writes and
festival scheduling stay gated. Migration 0010 and existing scoped schedules
retain their accepted evidence. [Results and exit matrix](M2_CALENDAR_COMPLETION.md)

## API-efficient Milestone 2

The isolated runtime `d5ab17c` passed 26 changed-path tests and migration 0010.
Deterministic routing now precedes model fallback, and CI and mock mode
disable model networking. Paid and local model qualification are deferred.
Shukla Dashami research and read-only Janmashtami comparisons extend the
evidence. Wider lunar and festival writes remain gated.
[Scope, evidence and remaining work](M2_API_EFFICIENT.md)

## Release 2B cloud and monthly candidate

Runtime `ad074d9` passed 20 focused tests and the networkless PG17 monthly
fixture, plus the 2027–2028 Delhi Krishna Dashami whole-window comparison.
Monthly ordinary Dashami can be owner-approved in that finite scope.
Sarvam and OpenAI are ready for an explicitly approved paid synthetic smoke
using existing credits. Anthropic is optional. Actual cost and model selection
remain pending. [Benchmark, calendar scope and upgrade](DAILY_FEEDBACK_2B_CLOUD.md)

## Feedback Release 2B candidate

The isolated candidate `8644e9b` passed 45 focused tests, 50 release checksums,
networkless PG17 migration 0008 and the 30-ordinal Delhi sunrise comparison.
It adds civil date, agenda and Panchang dispatch parity for the reported phrases,
grouped agenda, and revision-bound rule actions. Acer fell below the model
benchmark start guard, so local model selection is pending. The existing
four-date annual projection registry is the only scheduling scope; broader
lunar and monthly cases remain withheld. [2B evidence and upgrade/rollback](DAILY_FEEDBACK_2B.md)

## Feedback Release 2 completion

The scoped completion delta adds three independently sourced Purnimanta
years and a staged prompt/schema benchmark with categorized failures.
The historical Windows event log shows both lid-related sleeps followed
the switch to battery. Keep AC-only attended operation and the existing
battery policy. See [completion gates and upgrade order](DAILY_FEEDBACK_2_COMPLETION.md).

## Daily-use Feedback Release 2

The isolated feedback branch adds sanitized read-only recovery, scoped
Panchang context, reference-gated lunar previews and series projection,
and the model provider boundary. Acer 3B measurements do not qualify its
NLU. The independent loopback benchmark was stopped before 7B inference
because of RAM pressure on the live host. Provider activation and attended
closed-lid verification remain gated. See the [consolidated report and
upgrade plan](DAILY_FEEDBACK_RELEASE_2.md).

## Persistent Acer preparation

The owner authorized the fresh personal PG17 and n8n volumes at `9e4cbe6`.
The exact five migrations, private native signed relay, forged denial,
SCRAM role boundaries, AC policy, local outage detection, and local
encrypted empty-source restore passed. Four prior acceptance ledgers
remain fenced. STOP is present with no operator, live release or token.
See the [qualification and Drive procedure](DAILY_ACTIVATION_REVIEW.md).
One owner checkpoint remains for restricted Drive OAuth, off-device
certificate and recovery, and an independent observer. Live activation
requires a separate approved seven-day manifest after qualification.

## Bounded live daily acceptance and activation readiness

The owner accepted the bounded live session at `dc7335d` and the final
read-only audit exited 0. Six paired outbound operations, two appointments,
one at-start reminder, no silent or duplicate delivery, zero uncertain or
unsettled records, consumed approval, STOP and released ownership locks
passed. All four ledgers are preserved. The bounded authority row remains
enabled with a consumed and expired one-use release. No operator is running.

Use the [persistent activation review](DAILY_ACTIVATION_REVIEW.md) for the
remaining Acer, observer and exact off-device recovery qualification.
The backup and restore scripts now keep plaintext scratch on tmpfs; restore
hashes the private ciphertext copy it decrypts. Focused shell checks used
real OpenSSL CMS with synthetic input and a stubbed Docker boundary.
The accepted live runtime and migrations are unchanged. Keep the daily
volume, startup, live operation and calendar approval gates closed.

## Daily release delta correction and bounded preparation

The original Acer run at `c1e3d45` exited 1 in the retention unit test because
the read-only fixture had no writable temporary directory. The corrected
daily delta passed in the isolated development checkout at `cc59ad7`. It uses
a bounded tmpfs, retains the read-only root and source and stays networkless.
It verifies the second-reminder denial before the total cap, effective role
boundaries and cursor durability across connections. The prior three ledgers
and Docker inventories matched.

A separate networkless probe confirmed the default capability-dropped app
user could not read an owner-only mount. The host launcher now selects the
owner's numeric non-root UID and GID. The same probe succeeded with that
identity and unchanged file permissions. The named bounded Compose project
uses disposable tmpfs database and relay data. A reviewed private manifest,
scoped role setup and separate explicit live authorization are required
before launch. Do not mount a bot token or enable release authority while
staging. Keep the calendar, persistent adoption and operation gates open.

## Daily Telegram release candidate

Acer accepted the supervised run at `624327f` (exit 0, 28 checksums, four SDK tests and the supervised journey). The real transport, separate bounded/daily policies, observer-only role and inert operations package require changed-path validation and owner review. See [the release package](DAILY_RELEASE.md). Keep the attended runtime, all three ledgers and calendar release gates intact.

## Supervised recording bootstrap correction

Acer stopped with exit 3 at `9be9ba0` after verifying 26 checksums. Cleanup and inventory passed. SDK and service scenarios did not run. Migration 0004 had two invalid function delimiters. The correction also confines worker claims to the quarantine-aware entry point and distinguishes STOP during a health check from an outage. Work ran five focused offline checks, shell syntax checks and both manifests (28 entries). Native acceptance remains pending. Run only `tests/run_supervised_daily.sh` on the exact corrected revision in the PR handoff. Its failure record gives the migration basename, exit code, psql input line, statement-relative line and SQLSTATE when available. [Original evidence](https://github.com/vasu1765/dincharya-ai/pull/18#issuecomment-7175797158)

## Supervised daily candidate

The personal PostgreSQL 17 and encrypted restore result at `2f9502f` is accepted. Run only the new recorded SDK and supervised process paths. See the [single Acer task and release decision table](SUPERVISED_DAILY.md). Daily activation and calendar release remain open.

## Current personal candidate

The owner accepted the previous 14 Python checks and PG17 concurrency result. The fresh personal schema, signed recorded dispatcher and encrypted restore runner are ready for changed-path review. See [evidence, Acer task and consolidated decision package](PERSONAL_CANDIDATE.md). Persistent operation remains gated.

## Daily-use candidate and Milestone 2 exit

The bounded live Telegram audit passed at `77fe4c729511c21f27389eaf43ae7bffb445a8e6`. The owner observed all nine checks; the final audit found six paired receipts and no duplicate or uncertain deliveries. The daily-use candidate and reusable prepare/approve/start/stop tools are separate from the accepted runtime. Work passed 14 new offline tests. Native verification of the optional UI decision schema is pending. Review [the exit checklist, 2B register and consolidated owner decisions](M2_EXIT.md).

## Operation diagnostics checkpoint

The separately authorized getMe diagnostic returned HTTP 200 in 533 ms with an exact bot match and unchanged ledger. PR #18 adds sanitized operation, elapsed milliseconds and exception class for Telegram and the signed relay. Six offline diagnostic tests passed. Keep the previous consumed session parked with STOP and preserve its evidence. Follow [the single fresh Acer task](ATTENDED_CANDIDATE.md#single-acer-task-for-fresh-staging-and-private-approval) before seeking new exact-session live approval.

## Docker Desktop laptop candidate

Owner decision 7164321931 allows standard Docker outbound for the attended Acer profile. The manifest and CLI must agree on laptop-beta. Work passed six changed-path tests and twelve existing operator tests. Acer unarmed staging remains pending. Use the [single acceptance task](ATTENDED_CANDIDATE.md#one-acer-acceptance-and-unarmed-staging-task) and the private authorization template before live operation.

## CONNECT gateway delta

PR #18 retains the accepted e3518726 runtime. The candidate binds username and upstream IP to the manifest, uses explicit CONNECT with end-to-end TLS and verifies namespace output rules and a four-container topology. Work passed 26 focused tests. The [single isolated Acer test](ATTENDED_CANDIDATE.md#one-acer-task-for-this-delta) remains pending. Obtain separate live approval after review.

Acer verified all nine source hashes and passed eight focused CONNECT tests at
`0d74512f6a56d6d14ccc3a27b5d088ab3c07eb1a`. After nftables installation the native
runner exited 255 before loading any policy. A separate isolated probe reproduced
the exact error from `ip link set up netns PID`: iproute2 read `up` as the state
flag and reported a missing device. The harness now names the interface
`uplink0`, supplies explicit `dev` arguments and records the stage and original
status on failure. A targeted replay moved and activated both veth ends and
reaped the child namespaces. No CONNECT runner or gateway process remained
visible after the reported failure. The original scratch directory was not
retained for independent inspection.

The run at `3234ef93e1354f1ddc8114bf07e0c3caa4f09275` passed veth setup and
the alternate-port positive control. App nftables load succeeded. Readback
exited 1 and cleanup passed. With `nft -nn`, the installed nftables prints
`ct direction 1` for the rendered `ct direction reply`. The verifier now uses
`nft -s -y` to preserve the symbolic conntrack direction and numeric hook
priority. The exact comparison and rules remain unchanged. The focused
regression passed. A synthetic namespace test verified real readback for all
four roles and confirmed the verifier rejects an added accept rule for each.

The corrected full namespace run is pending a clean committed revision and
interactive sudo. Require both policy readbacks, TLS through CONNECT,
destination denials, cleanup and exit 0 before staging daemon-host topology.
All earlier accepted suites carry forward.

## Final runtime candidate

The corrected operator working tree passed on Acer with exit 0, six receipt pairs and unchanged inventory. The current source isolates astronomy from Telegram TLS and adds image, CA, host and environment checks. Work passed 18 focused tests. The clean committed CLI journey is pending. Use the [single Acer task and owner authorization template](ATTENDED_CANDIDATE.md#final-attended-runtime-candidate).

## PR #18 operator runtime diagnosis

The operator run at `75d0155a2607665a47fe88315a4988be0f000b4f` exited 1.
A focused disposable diagnostic verified n8n activation, webhook readiness,
one-use approval consumption and the first signed echo. The calculator then
rejected the image's certifi 2026.10.23 because the astronomy lock requires
2025.10.5. The older relay forwards a signed request to its dispatcher.
The operator relay verifies a single matching signed echo before local
dispatch. Both use the same webhook installation and denial probe.

The recording fixture now verifies the public certifi wheel against the
existing astronomy artifact hash and stages it on the disposable Python
import path. Diagnostics report fixed stages, error class, HTTP status when
available and allowlisted source locations. The live launcher does not use
this overlay. Before live review, pin a runtime that satisfies the
astronomy dependency lock and has reviewed Telegram TLS trust.

The corrected working-tree diagnostic exited 0 on Acer with the pinned
PG17, application and n8n images. It verified a historical reply, two previews,
two confirmations and one reminder, with all six receipt pairs in order.
A second startup with the consumed approval was rejected without sending.
Cleanup and the container, network, volume and image inventory comparison
passed. All 12 focused operator tests and six source checksums passed.
The source scanner still flags identical pre-existing credential patterns
in the two harness files.

The six adapter cases passed earlier at
`86d4a69b77c6c429a9408658243ff9de3d28209c`. Retain that result and the earlier
astronomy and synthetic native evidence at their accepted revisions.
See [the operator runbook](ATTENDED_CANDIDATE.md#operator-acceptance).
Keep PR #18 draft and obtain separate authorization for a live session.

## PR #18 attended appointments timing failure diagnosed; focused correction passes

At candidate `c8b981d46d7933c042a8bd77a40d049f7c6ed730`, the six source
checksums passed and the native task first failed in `appointments_journey`.
The failure was isolated in fresh disposable PG17 diagnostics:

- The origin-ID, token and preview-message bot-identity negative checks were
  correct and passed; the bot/owner callback checks are unchanged.
- The final delivery assertion saw four sent preview/decision messages and no
  reminder attempt. PostgreSQL showed one confirmed reminder appointment was
  still two seconds in the future when the worker tick ran. The fixture had
  waited using the application container clock plus 300 ms. It now waits on
  PostgreSQL `clock_timestamp()` with a bounded timeout and a 55-second lateness
  guard within the unchanged one-minute due window.

Added fixed-label, secret-safe journey diagnostics and focused tests. Results:
4 timing tests, 11 gateway tests and 2 preview tests passed; syntax checks
passed. The appointments-only isolated scenario passed with 5 attempts, 5
paired sends, 1 reminder, 2 confirmed appointments and 0 uncertain deliveries;
cleanup and the complete Docker inventory comparison passed. No business SQL,
gateway authorization, advisory locks, lease/receipt settlement or delivery
policy changed. The updated eight-entry source manifest verifies. The other
five native scenarios remain pending.

The explicit source scanner rejected both the baseline and modified
`attended_delta.py` and `attended_delta.sh` inputs. These are the same existing
generated-password environment/SQL-transfer patterns; no credential values
are embedded or printed. The new timing helper, its tests, and both gateway
modules passed the scanner. The scanner was not modified or bypassed.

This correction is in the detached worktree only. Git metadata is read-only;
no commit SHA exists yet. After the owner commits and pushes the explicit safe
files listed below, prepare one fresh clean detached six-mode acceptance at
that exact SHA. PR #18 remains draft. No Telegram, retained database, persistent
storage, deployment or merge was used.

## Attended adapter checkpoint

The PR now has a signed PTB update adapter, bounded one-off approvals and a separately owned worker in a disposable PG17 schema. Work ran 13 focused offline tests with zero skips, checked the shell runner syntax and verified six source digests. Native tests of the new schema, role locks and crash fencing await Acer. The existing synthetic and astronomy evidence retains its original scope. The recorded transport is the only runnable integration. Use the [single scoped Acer task](ATTENDED_CANDIDATE.md#disposable-adapter-acceptance). Gate 1 remains blocked.

## Accepted synthetic rehearsal and attended candidate

At `5bcda101bba4f10c1d87113da27e8f6ffc7b97b1`, Acer completed the native synthetic rehearsal with exit 0, all 15 checksums, signed relay and receipt checks, nine-table restore and unchanged inventory. The accepted four recurrence and nine historical tests carry forward. [Artifact decisions and attended candidate](ATTENDED_CANDIDATE.md) describe the offline preview renderer, remaining adapter work and separate owner gates. Earlier pending entries below document the historical sequence.

## PR 18 webhook registration race — focused fix, native validation pending

One browser-independent native rerun at `3409afad` reproduced forged-denial HTTP 404,
exit 1; cleanup/inventory passed. A separate disposable n8n-only diagnostic proved
activation may return 200/active before its webhook is registered; browser cookies are
not involved. Added a non-writing invalid-envelope readiness probe with bounded 404
retry and strict exact denial checks. Actual forged/foreign-owner and approval/lifecycle
assertions remain unchanged. No business SQL/workflow/staging-installer changes. Focused
offline tests and refreshed source checksums pass; no full native rerun after the fix.
Manual review resolved both unchanged scanner matches as pre-existing false positives
(SQL placeholder and synthetic password environment lookup); no scanner bypass or
weakening. Manifest checked with its designated checksum tool. Seven-file patch remains
uncommitted only because shared Git metadata is read-only.
See [rehearsal investigation](BETA_SCHEMA_REHEARSAL.md). Keep PR #18 draft; next native
acceptance requires a clean committed reviewed revision. No messaging or deployment.

## Personal schema rehearsal

[PR 18 rehearsal and consolidated Acer task](BETA_SCHEMA_REHEARSAL.md) records the new repository-owned synthetic schema, 19 offline tests and pending native gates. Review-only scope continues.

## Integrated personal beta cycle 1

[Implementation and Acer verification](BETA_CYCLE1.md) records 16 passing offline tests, source verification, the civil preview, isolated storage renderer, observer and encrypted synthetic archive. Personal schema adoption, image review and native journeys remain open before Gate 1.

## Current engineering checkpoint — offline beta runtime guard

New source-only development files:
[beta plan](beta-runtime-plan.json),
[preflight](../dincharya/beta_preflight.py),
[preflight tests](../tests/test_beta_preflight.py), and
[consolidated verification task](BETA_IMPLEMENTATION_CHECKPOINT.md).
All five conceptual runtime services, WhatsApp and Telegram egress,
startup, and promotion are disabled by default. The database is an
uncreated, isolated prospective personal-beta name; all image digests
remain pending. Nothing has been deployed or activated.

The new tests and previous source-pin tests require a clean Python-only
execution by Acer Codex; **no new test PASS is claimed yet**. Native
runtime, owner source adoption, independent alerting, encrypted routine
backup/restore and live-message owner approval remain future gates.
Do not reuse prior synthetic databases, change the synthetic-only
migration 0015 guard or start the existing mutable-tag Compose.


## Integrated Personal Beta — first implementation checkpoint (22 November 2026)

Source-review groundwork is committed on the development branch:

- [Pinned inventory](BETA_RUNTIME_SOURCE_INVENTORY.md): exact reviewed
  gateway, n8n, PostgreSQL 0015, reminder and staging artifact blobs at
  reference `894f32392185c26e7a59c390d337a62b564b9b8c`.
- [Inert manifest](beta-source-pins.json): 16 explicit reviewed file blobs,
  with `launch_authorized=false`, `telegram_egress_authorized=false`,
  `whatsapp_enabled=false`.
- [Offline verifier](../scripts/check-beta-source-pins.py) rejects changed
  files, duplicate/traversal/symlink paths and non-inert manifest flags.
  Five [focused regression cases](../tests/test_beta_source_pins.py)
  were added. **These tests have not yet been executed in Acer WSL**; run
  `python3 -B -m unittest discover -s tests -p test_beta_source_pins.py -v`
  and `python3 -B scripts/check-beta-source-pins.py` from a clean checkout
  before using this as acceptance evidence.

The current existing Compose file is **not** the approved personal-beta
launcher; migration 0015 is synthetic-DB guarded and must not be adapted to
a real persistent database by simply removing safeguards. Next development
task is a fresh disabled-by-default beta configuration and source-disposition
review, then a single consolidated isolated Acer Codex acceptance.
Do not touch prior tests/volumes, use private credentials, enable real
Telegram, start services or infer deployment authority from the manifest.


## Active owner decision — Integrated Personal Beta (22 November 2026)

The owner combined former Stage A (usable attended beta) and Stage B
(reliable operation) into one **Integrated Personal Beta** workstream with
**separate attended and unattended acceptance gates**. Implement both sets
of capabilities in one cohesive development candidate where feasible; do
not claim unattended readiness until independent monitoring/alerts, encrypted
off-device routine backup and verified restoration, single-host fencing and
separate owner authorization are complete.

**Telegram is the sole active messaging interface.** A conceptual future
WhatsApp transport adapter may be designed, but must not be implemented or
activated until separate eligibility/policy, business onboarding, template
constraints and cost review. No unofficial WhatsApp automation.

Use [the new implementation plan](INTEGRATED_PERSONAL_BETA.md) and the
[roadmap](ROADMAP.md) as the current work queue. Complete M2B revision-pinned
artifact disposition before beta source promotion; no fresh live messages,
credentials, ongoing personal scheduling, startup automation, production,
VPS or `main` merge is authorized by this planning decision. All prior
Stage 1/2 and PR #17 evidence remains preserved.


## Current checkpoint — development PR consolidation complete (22 November 2026)

PR #17 merged into the development branch by merge commit
`62421931de6dad60d389c7d8951cecf2fef1b68e` (first parent
`7fc20d6c05e037b0ac3f01d11c5868b715476bd3`; second parent
`4674c5d9ea3751272b8b1492849a324b2479f738`).
On Acer WSL, both gateway preflights passed without skips and the fresh,
networkless PostgreSQL 17 migration 0015 receipt gate passed (exit 0);
disposable cleanup preserved prior environments.

All original historical PR heads were independently verified as ancestors
of that integrated development history. PR #4 was automatically marked
merged; #5 and #7–#16 were subsequently closed **as superseded**, not merged
individually. Their remote branches, histories and comments are retained.

Next: artifact-level Milestone 2B owner dispositions and a new, explicitly
approved attended personal-beta scope. The prior Telegram acceptance was
one-use. No authoritative source promotion, persistent personal scheduling,
unattended operation, production, VPS deployment or `main` merge is authorized.
Preserve the Stage 1/2 evidence, aborted recovery, observer-tail qualification,
owner-accepted USB warning and deferred SMB.


The [consolidated integration review](PR_STACK_INTEGRATION_REVIEW.md) records all twelve PRs, receipt-safety migration 0015 and one fresh PG17 validation gate before the proposed development-only merge. Attended Telegram use requires a separate scoped approval.

## Final scoped cleanup complete

Acer cleanup was verified locally: original SSH service restored Manual/Stopped;
temporary monitoring account/two rules removed; no test listener and unrelated rule
inventory unchanged. Owner-returned ThinkPad cleanup confirms the saved-SID receiver
account, exact share and two backup rules removed, original directory permissions
restored and unrelated rules unchanged. All databases, journals, evidence, keys,
encrypted archives and restore records retained; retired monitoring configuration is
inactive evidence. No Docker/WSL uninstall, power change or automatic startup.

Stage 2's approved recovery-only acceptance and scoped cleanup are complete with the
observer-tail limitation and owner-accepted USB filesystem warning retained. SMB
transport remains NOT TESTED / DEFERRED, replaced by verified USB transfer. No repeat
physical test is required by this closeout. PR #16 remains draft; GitHub currently
reports it not mergeable, so stack/base review is needed before any merge approval.
Next: commit the explicit closeout docs, review the PR stack and approve a bounded
attended personal beta at a named revision. Manual startup only; no live scheduling,
Telegram or deployment is enabled. Unattended beta needs separately approved independent
monitoring/alerts and scheduled backup/recovery. Broader Milestone 2/source/calendar
release gates are not closed by this acceptance. See [results](LAPTOP_STAGE2_RESULTS.md).

## Recovery-only acceptance passed — documented limitations retained

At `b89a2bc`, recovery-only functional checks and 435.014-second startup passed: four
paired receipts, zero silent/duplicate attempts, one quarantined uncertain without
resend, durable history and single-worker enforcement. CMS export/source task exit 0.
Owner-returned ThinkPad execution verified USB/destination hashes and independent
networkless PG17 restore: exit 0, migrations plus all six histories equal, 5 slots/4
sent/1 uncertain, no app/worker. Final Acer inventory comparison passed; prior Stage 1
projects and aborted physical session remain unchanged. No repeated lid test.

Limitations retained: observer trace passed outage/recovery criteria but ends before
final fixtures; later outcomes were verified by SQL/recorder/restart, not external
monitoring. Possible ThinkPad Docker crash is unconfirmed. Owner explicitly accepted
USB volume Warning/Full Repair Needed; filesystem health is not passed. SMB testing
remains deferred. See [complete evidence](LAPTOP_STAGE2_RESULTS.md).

All source application services and the attended Acer bridge/Stage 2 SSH listener are
stopped. Backups/logs/journals retained. Acer monitoring cleanup is verified: original SSH service restored Manual/Stopped,
temporary monitor account/two firewall rules removed, unrelated rule inventory unchanged.
ThinkPad receiver cleanup is now owner-confirmed complete; see final checkpoint above.
Commit the explicit four closeout documents listed in the final report to the existing PR branch.
No further arming, reboot, resend, production, permanent deployment or merge authorized.


## Historical Stage 2 checkpoint — aborted after missed recovery window

The 22 November attended run at approved `fb023f1` passed initial arm/open and two paired receipts, then stopped for the supervised reboot. The bounded recovery guard rejected timing; no recovery phase was reserved. Documented abort/stop exited 0 and prior Stage 1 inventories remained unchanged. Final counts, observer continuity, USB export and independent restore are not accepted. Preserve all state; do not replay phases. See [actual results](LAPTOP_STAGE2_RESULTS.md). Another physical attempt/reboot needs fresh authorization. Temporary monitoring/SMB cleanup and collection of the complete ThinkPad observer log remain pending.

The original [Stage 2 task](LAPTOP_STAGE2_PHYSICAL.md) and approved recovery-only continuation are recorded separately in the results. Original aborted phases must never be replayed.

## Latest WSL checkpoint — combined Stage 1 passed

The [combined Stage 1 acceptance](LAPTOP_STAGE1_COMPLETE.md#verified-wsl-run--19-november-2026)
executed once at approved `da6d08e2b583266af7615f9a5b86de9f6bd66131` on
`development/stage1-confirmation-recheck`. **All six checks passed: journey 0,
stop 0, overall script 0.** Existing verified runtime/kernel, pinned daemon and
accepted images were reused. No previously accepted suite was repeated.

Actual timed evidence: four approved schedules/controls/audits; three slots;
zero legacy delivery rows; two paired accepted receipts; one uncertain attempt
with no receipt or replay; zero silent attempts. Competing worker exited 75.
Controlled outage/recovery retained recorder and SQL history, caught up once,
rejected a stale review and exposed the expected quarantine health. Quiesced
local CMS-encrypted synthetic dump restored networklessly with checksums and
all six tracked histories equal (3 slots, 2 sent, 1 uncertain).

All five complete-project services exited 0; its four volumes and stopped
containers are preserved. Both earlier projects' exact stopped states and volumes
and unrelated inventories are unchanged. No historical approval was replayed,
no source correction was required, and the original Stage 1 failure is not
retroactively erased or explained. No real Telegram, private baseline, Windows
change/reboot/task registration, deployment, promotion or merge. Physical and
off-host acceptance remain separate gates. Preserve all three stopped projects
until their disposable cleanup scope is reviewed.

Only this handoff and the combined acceptance report changed after stopping.
Git metadata remains read-only. Normal WSL safe-file commands:

```bash
git branch --show-current
git diff --check
git add -- docs/HANDOFF.md docs/LAPTOP_STAGE1_COMPLETE.md
git diff --cached --check
git diff --cached
git commit -m "docs: record successful combined Stage 1 WSL acceptance"
git push origin development/stage1-confirmation-recheck
```

The earlier targeted confirmation recheck and Work's eleven focused staging
tests remain accepted at their original scope; neither was rerun here.

## Latest checkpoint — PR #15 targeted WSL recheck passed

The [single fresh confirmation recheck](LAPTOP_STAGE1_RECHECK.md#verified-targeted-wsl-re-acceptance)
passed at approved `7ec5d0b5fc969e9f4dc275b661b5c891453deacf` on
`development/stage1-confirmation-recheck`: **journey exit 0; stop exit 0**.
Three focused confirmation tests passed. The real offline SDK, signed native
n8n relay and PostgreSQL independently agreed on the first confirmation and,
only afterward, the duplicate callback. Both produced one approved reply,
no fallback, no keyboard and a true committed-control match. Persistence stayed
at one event/control/audit with zero slots, legacy deliveries, delivery attempts
or recorder attempts. No first mismatch or source correction.

The original Stage 1 failure was not reproduced or explained. Its five stopped
containers, four volumes and container state remain unchanged. The separate
recheck's five containers all stopped with exit 0 and its four volumes are
preserved. Unrelated container/volume inventories and accepted base image are
unchanged. No original approval was replayed. Do not reuse or clean either
project without reviewed scope. Broader timed-delivery/restart/quarantine and
physical acceptance remain pending. No real Telegram or production operations.

Only this handoff and the recheck evidence changed after stopping. Git metadata
is read-only; reviewed safe-file commands for normal WSL:

```bash
git branch --show-current
git diff --check
git add -- docs/HANDOFF.md docs/LAPTOP_STAGE1_RECHECK.md
git diff --cached --check
git diff --cached
git commit -m "docs: record passing targeted Stage 1 confirmation recheck"
git push origin development/stage1-confirmation-recheck
```

Stage 1 originally stopped after the silent approval committed and its response
check failed. Preserve that original evidence and project separately.

## Latest WSL checkpoint — laptop Stage 1 partially passed

[Verified Stage 1 results](LAPTOP_STAGE1_RESULTS.md) record the exact approved
`37db544a872676ae75e2cacfa32b92f5775f2d46` on the owner's PR-head branch alias.
The owner separately approved official Python 3.12 base selection. Its immutable
linux/amd64 digest, Python 3.12.16, libraries, timezone and build evidence are in
the report. The image, invented schema and five-service isolated startup passed.

The synthetic gateway approval-response assertion failed after one silent event,
one recurring control and one audit record persisted; zero slots/attempts were
observed. No reminder/receipt, runtime quarantine, concurrent-worker or restart
acceptance is claimed. Five focused repository tests and the networkless SDK
response reproduction passed independently. The failure cause is not yet
established; the report proposes bounded diagnostics for review, not a speculative
application fix. Approved application source and migrations are unchanged.

All five staging containers stopped with exit 0. Four staging volumes and stopped
containers are preserved; unrelated inventories are unchanged. Do not reuse or
delete the partially initialized project without reviewed cleanup scope. No private
baseline, real bot, Windows changes, reboot, persistent installation or deployment.
Physical and off-host restore acceptance remains untested. Earlier Cycle 7
acceptance is preserved separately.

Only documentation changes follow the run. Git metadata remains read-only.
Normal WSL, review and commit these exact safe files on the current PR branch:

```bash
git branch --show-current
git diff --check
git add -- docs/HANDOFF.md docs/LAPTOP_STAGING.md docs/LAPTOP_STAGE1_RESULTS.md
git diff --cached --check
git diff --cached
git commit -m "docs: record partial laptop Stage 1 acceptance and verified base"
```

The local branch is `development/pr14-laptop-staging`; PR #14's remote head is
`development/laptop-staging-infrastructure`. After reviewing the documentation
commit, publish without force:

```bash
git push origin HEAD:development/laptop-staging-infrastructure
```


The [laptop staging implementation and consolidated WSL task](LAPTOP_STAGING.md) cover synthetic startup, supervision, recovery and cold transfer. Five focused checks passed in Work. Full Compose and physical acceptance remain pending.

Prioritize the [laptop-hosted personal beta](LAPTOP_BETA.md) before India VPS handover. Physical lid, reboot and host-fencing acceptance remain pending.

Read root [AGENTS.md](../AGENTS.md), [policy](DEVELOPMENT_POLICY.md),
[roadmap](ROADMAP.md), [architecture](ARCHITECTURE.md) and [decisions](DECISIONS.md).

## Current checkpoint — Cycle 7 final acceptance handoff

The owner-authorized private test on 18 November 2026, 12:15–12:26 IST,
**PASSED, exit 0**, using the exact approved revision
`72286479d8b52aa0e5b34c3c2db19f14883281eb`. Both explicit appointment approvals
completed before the deadline. Six chat attempts and six acknowledgements;
one real reminder attempt and one paired database receipt; zero silent sends
and no duplicates through the final two worker checks. Owner confirmed the same
counts on their device. Original schema bytes unchanged, disposable teardown
verified and unrelated running-container IDs unchanged. No application correction,
retry, resend or history reset was required. See the
[completed private evidence](M2H_CYCLE7_PRIVATE_ACCEPTANCE.md#completed-authorized-private-session--18-november-2026).

This one-use authority is consumed. Preserve the reservation and keep the
protected approval and credential outside Git under owner custody. No more
Telegram operations, production promotion, deployment, merge or general lunar
scheduling is authorized. Sanitized results are recorded in issue #6.

Only this handoff and the private acceptance report changed after the run.
Git metadata remains read-only; normal WSL commit commands:

```bash
git branch --show-current
git diff --check
git add -- docs/HANDOFF.md docs/M2H_CYCLE7_PRIVATE_ACCEPTANCE.md
git diff --cached --check
git diff --cached
git commit -m "docs: record bounded Cycle 7 private Telegram acceptance"
git push origin development/m2h-private-telegram-acceptance
```


[Cycle 7 WSL acceptance](https://github.com/vasu1765/dincharya-ai/issues/6#issuecomment-6970326525) passed with exit 0 at the verified PR #11
revision. Its exact-schema check used the same disposable database. The
[cross-cluster synthetic rehearsal](M2H_CYCLE7_RELEASE.md#end-to-end-acceptance-matrix)
provides separate recovery evidence. Use the
[private Telegram runbook](M2H_CYCLE7_PRIVATE_ACCEPTANCE.md) after revision-bound
owner authorization. The [source decisions](M2B_CYCLE7_DECISIONS.md) remain for
review before any promotion.

## Prior checkpoint — M2H Cycle 7 release readiness

The [end-to-end matrix and release checklist](M2H_CYCLE7_RELEASE.md) document
synthetic acceptance and the restore fence. The prior exact Cycle 6 result and the later 0014 compatibility result are preserved.
[Source dispositions](M2B_CYCLE7_DECISIONS.md) and
[private test scope](M2H_CYCLE7_PRIVATE_ACCEPTANCE.md) are ready for separate review.

## Prior checkpoint — M2H Cycle 6 historical Panchang and source review

[Cycle 6](M2H_CYCLE6_HISTORICAL.md) records the historical query and anniversary
flow, public comparisons, isolated operations and the single WSL exact-schema
follow-up. The [2B review package](M2B_SOURCE_ADOPTION.md) is the owner-approved
alternative process. Artifact adoption requires a separate reviewed decision.
Current/published workflow lineage and original schema acceptance are preserved.

## Prior checkpoint — M2H Cycle 5 recurrence and notifications

Review [Cycle 5 behavior, test commands and the completion matrix](M2H_CYCLE5_RECURRENCE.md).
The branch adds isolated controls and notification slots on top of PR #8.
Existing manual rules and legacy delivery history are preserved. Restore coverage
uses a separate database in one disposable cluster. Before promotion, repeat
compatibility on the authorized schema with the new migrations, complete the
cross-cluster restore and supervised recovery exercises, resolve 2B provenance
and broaden the lunar calendar evidence. Live activation needs owner approval.

## Prior checkpoint — M2H Cycle 4 application and operations

Exact authorized schema acceptance now **PASSED (exit 0)** in the original WSL
checkout on `development/m2h-operational-acceptance`, following a diagnostic
failure and smallest launcher correction: convert the Unix socket `Path` to a
string. Fixed stage labels expose no exception/SQL/credential/private-path
contents. Schema bytes and migration assertions remain unchanged.

Actual evidence: migration ledger/reapplication, scoped calculator permissions,
native n8n relay, real SDK with simulated Telegram, owner approvals/foreign and
duplicate rejection, annual restart/stale/expiry/cancellation/identity checks,
one reminder row, teardown and unchanged unrelated container inventory passed.
See [scope and results](M2H_CYCLE4_OPERATIONS.md#actual-focused-rerun-result).
No broader restore/delivery matrix was rerun or newly credited on this baseline.

Offline: 2 new launcher tests + 39 existing runner tests passed; AST/diff checks
passed. A supplementary annual/application unit run stalled at sandbox executor
shutdown and was stopped (143), not credited. Source scan passes for changed
launcher/diagnostic test/M2G runner; the shared runner has a pre-existing scanner
rejection in both HEAD and working tree; its fixed diagnostic additions were
manually reviewed. No scanner policy was weakened. Production, real Telegram,
2B source adoption, advance slots and scheduling enablement remain gated.

Git metadata remains read-only. Exact safe-file commit in normal WSL:

```bash
git branch --show-current
git diff --check
git add -- tests/integration/runner.py tests/integration/m2g_runner.py tests/integration/m2h_baseline_acceptance.py tests/test_m2h_baseline_diagnostics.py docs/M2H_CYCLE4_OPERATIONS.md docs/HANDOFF.md
git diff --cached --check
git diff --cached
git commit -m "fix: diagnose Cycle 4 stages and correct Unix socket startup"
git push origin development/m2h-operational-acceptance
```


[Cycle 4](M2H_CYCLE4_OPERATIONS.md) verifies native n8n 2.47.3 with disposable
PostgreSQL 17.12, the repository schema fixture and simulated Telegram. The
report records restart, reminder recovery and same-cluster restore evidence.
The exact previously authorized schema command now passes in WSL. The
2B original provenance manifest remains unresolved. Live lunar scheduling
stays disabled.

## Prior checkpoint — M2H Cycle 3 annual development review

[Cycle 3](M2H_CYCLE3_ANNUAL.md) adds durable annual rules, per-year owner
approval, restart and expiry recovery, and reviewed cancellation. Reuse the
standalone disposable acceptance harness with the pinned public ephemeris.
For the next acceptance stage, use an exact separately authorized schema-only
baseline and the real isolated n8n relay with Telegram simulated. The original
2B provenance manifest path remains unknown. Production and real Telegram
remain outside this checkpoint.

## Prior checkpoint — M2H Cycle 2 development review

[Cycle 2](M2H_CYCLE2_TELEGRAM.md) adds bounded English, Hindi and Hinglish lunar
proposals and two explicit owner approvals. The integration harness uses the
real Telegram SDK and a disposable PostgreSQL 17 cluster, with Telegram and
the signed n8n relay simulated. Preview expiry, stale review and duplicate
approval protections are covered. No WSL handoff or real Telegram run is needed
for this checkpoint. Production scheduling and reminder delivery stay disabled.

## M2H Cycle 1 owner policy

[The Cycle 1 report](M2H_CYCLE1_ACCURACY.md) records the owner-approved Drik Delhi
primary and IMD PAC secondary profiles, the 90-second publisher diagnostic
and the 300-second sunrise guard. Himalayan Academy remains historical
evidence outside the primary denominator. The guarded selector withholds
model disagreements, conflicting comparable Delhi labels and uncertain dates.
Production lunar scheduling remains disabled.

## Prior checkpoint — M2G private Telegram acceptance PASSED

Clean entry at pushed `6848d4f2b7a1bbbb6d61c0bbf162bf6f05bebd4d` on
`development/m2g-telegram-integration`. Owner explicitly authorized ONE real
synthetic birthday reminder to the owner's private chat via the dedicated test
bot, fresh disposable PostgreSQL/n8n and separate Telegram rule/occurrence approvals.
The earlier29-file implementation is committed; those commands are obsolete.

- Existing tested launcher/application reused exactly; no rebuild or synthetic
  suite rerun. Hidden local credential input; file/owner/600 and parent700 checks
  passed without printing/committing values. Dedicated bot identity verified.
- Approved daemon44c1ef83-c50e-4ecc-8f19-4b112bc40f29, pinned fresh three-service
  isolation and named schema-only baseline verified. No other backup/private2B
  input or production service/credential accessed.
- Owner confirmed BOTH explicit approvals. Read-only observations verified one
  rule/occurrence/projection/series; no attempt before the approved fixture time.
- **One real reminder delivered, attempts1, one paired acknowledgement receipt.**
  Owner explicitly confirmed exactly one reminder received. More than two extra
  polling intervals (at least77 seconds) retained one delivery/attempt/receipt;
  no failures or uncertain outcomes, no duplicate or replacement request.
- Gateway exited0 gracefully before launcher STOP. Launcher final checks passed
  exactly one acknowledged delivery/series; exited0 and confirmed full disposable
  teardown plus unchanged unrelated running-container IDs.
- No code fix, reset, blind resend, production, deployment, merge or astronomy
  enablement. [Sanitized actual evidence](M2G_TELEGRAM_RESULTS.md) and GitHub issue2
  updated. No raw IDs/messages/credentials/runtime paths stored in repository.

This one-reminder authorization is consumed/completed; another real test/send
requires new explicit approval. General calendar/astronomical adoption, advance
slots,2B provenance and broader operational/VPS acceptance remain pending. No
other orchestrator. Restricted original credentials remain outside Git; temporary
runtime configuration/roles/sockets were removed with the disposable environment.

Git metadata remains read-only; only these two documentation files are modified.
Source-safety/link/diff and application-source immutability checks pass. Normal WSL:

```bash
git branch --show-current
git status --short
git diff --check
git add -- docs/M2G_TELEGRAM_RESULTS.md docs/HANDOFF.md
git diff --cached --check
git diff --cached
git commit -m "docs: record successful M2G private Telegram acceptance"
git push origin development/m2g-telegram-integration
```

## Prior integration evidence (historical)

- Last full offline suite: **196 tests passed**. Final focused checkpoint: four
  migration-renderer tests and six reminder-worker tests passed; application
  runner, migration renderer and worker Python AST checks passed.
- **2C passed**, including final runner revision: verified pinned local Linux
  Docker Desktop identity; three healthy services; exact runtime isolation;
  synthetic application initialization; owner/bootstrap; non-Code imports;
  manual synthetic-pass; at least five successful scheduled outputs; n8n-only
  restart with PostgreSQL unchanged; at least three successful outputs started
  after restart readiness; no duplicate observed cadence slots; persistent durable
  job/occurrence identities and non-regressing clocks; retained legacy arrays.
- **2D/2E initial database integration passed** on the exact operator-authorized
  PostgreSQL schema: unchanged baseline bytes loaded into dincharya_app_test;
  both checksummed migrations applied; repeat migration application was a no-op;
  gregorian.sql and reminders.sql assertions passed. Baseline was not copied into
  Git and is not a production migration. Existing baseline functions are not
  collectively certified by these tests.
- Both successful runs verified teardown of test containers/network and unchanged
  original running container IDs. No production resources/data, real bot, Code
  workflow, production scheduler state or credentials were used.
- The last request to run expanded application checks was interrupted before any
  execution result/session was returned. Do not claim that rerun passed or started.
  No Docker was run during the final usage-preservation checkpoint.

## Runtime findings and scope

The exact image is n8n 2.47.3 with nodes-base 2.47.2. Default durable scheduling
intercepts Schedule Trigger rules and uses scheduled_job/scheduled_task state.
Legacy recurrenceRules/recurrenceRuleSignatures are preserved, but successful
retention does not prove they control the default runtime or historical engines.
The synthetic seven-minute rule is provisioned as a durable 420-second interval;
its full interval was not waited out. Fast emissions/restart were tested directly.

The create API drops supplied staticData (confirmed in API and test DB). Native
CLI import preserves it. CLI operations need a separate internal task-broker port
5680 beside server port 5679. Test n8n needs a bounded UID-1000 cache tmpfs; its
root filesystem remains read-only. API sessions are reused in private tmpfs to
avoid login rate limits and refreshed after restart when necessary.

Use only tests/integration/compose.json, project dincharya-m2c-synthetic,
--env-file /dev/null and integration profile. The runner pins local image IDs,
uses empty temporary Docker config/HOME and a fixed local socket, rejects remote
context/host overrides, and verifies the separately pinned daemon ID. Existing
test resources cause refusal. No published ports, persistent volumes, production
mounts or privileged containers. Cleanup is project-specific; forced termination
or daemon failure can still leave disposable resources.

## Implementation and unverified additions

- 0001_gregorian_occurrences.sql: strict proposal validation, daily/ISO-week/month/
  year matching, inclusive until dates, skipped invalid calendar dates, stable
  occurrence-date overrides/cancellations, series changes, stale proposal snapshots,
  authorized/idempotent decisions and explicit conflict override. Conflict review
  defaults to 730 days and is bounded to 3660; it is not proof of no conflicts for
  an infinite series. Overnight events remain unsupported.
- 0002_occurrence_reminders.sql: retain legacy ledger rows and event/date identity;
  materialize due work; claims/worker tokens/leases; definitive rejection retries
  with bounded backoff and five-attempt cap; uncertain outcomes/expired leases
  quarantined without automatic resend; bounded outage lookback (default six hours);
  preserve sent history; guard edits while a send is in flight.
- dincharya/reminders.py is an adapter-injected single-batch worker, tested offline.
  It opens no connections and performs no real Telegram I/O itself. Database and
  transport adapters and one-time gateway wiring now passed isolated acceptance.
  Operator resolution of uncertain sends and deployment remain future work.
  A batch abort can leave
  remaining claims to expire into quarantine; external exactly-once is not claimed.
- Parallel duplicate decisions, competing reminder claims and concurrent
  acknowledgement now passed multi-session acceptance. Checksum-corruption
  rejection remains source-reviewed/syntax-checked only; it was not rerun here.
- Five-attempt exhaustion and one-time gateway transport wiring now passed. Broad
  outage/recovery permutations, adversarial API cases, legacy API interaction and
  uncertain-send reconciliation still need coverage before closing all of 2D/2E.

## Source/provenance boundaries

Only the exact application-schema.sql path authorized in the conversation was
opened, read-only. No backup directory, n8n.dump, credential table or other backup
artifact was scanned. The three named repository docs identify **no exact original
review/provenance manifest path**. Manifest location remains missing; do not guess
or search private directories. The user's source authorization does not certify
all schema functions or authorize production application/source promotion.

Historical foundation checkpoint was `ceeba98`; the foundation commit
`b80a91d8` subsequently landed on main. 2C is complete for its synthetic scope.
2D and 2E remain partially complete.

Historical 2B evidence remains: four
current workflows, 94 history versions, two structural candidates; current and
published bodies remain separate; seven Code bodies were neither executed nor
cleared. No complete production workflow/schema baseline has been adopted in Git.

## Planned personal cutover

The legacy release row occupies its scheduling epoch. The isolated correction adds a journal-bound release history and separate cursor continuity without an epoch reset. Personal deployment is gated on exact review of migration 0030, relay replacement and the post-migration recovery point. [Attended cutover and renewal](M2_PLANNED_CUTOVER.md).

For parked migration 0031 with the failed Purnimanta grant, follow the [calendar publication correction and renewal procedure](M2_CALENDAR_PUBLICATION_FIX.md) after exact corrective-delta approval.
