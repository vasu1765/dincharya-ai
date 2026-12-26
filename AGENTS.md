# Dincharya AI — repository instructions

The personal database runs the `4193236` schema since 26 December 2026. The BL-17 correction is installed with the
[code-only session](docs/engineering/M2-UPGRADE-SESSION.md#code-only-session-bl-17), before Level 3. Do not run the Level 3 plan of `4193236`.

[FINAL-05](docs/engineering/FINAL-05.md) retires nested KVM and holds the accepted PAN-07 result and the lunar publication deferral (D27).
Run `scripts/adhika-future-date.py` for future-date regression.
[FINAL-04 closure record](docs/engineering/FINAL-04.md) is the current status and the owner's next actions. Use revision
`4193236` and the [upgrade session](docs/engineering/M2-UPGRADE-SESSION.md) for the personal database and Level 3. Draft PR #54 is at `0678ef6`.

[FINAL-03 release and acceptance](docs/engineering/FINAL-03.md) (26 December, earlier) supersedes older status entries.
R `85a3a2c` carries the confirmed seven source rows and the attended corrections. Reuse 7/7 synthetic
cases including daily restore. The [clock probe](docs/engineering/FINAL-03-VM.md) is owner-operated and single-use.
PAN-07 and attended L3 remain open. Keep production under STOP and M3 implementation held.

[FINAL-01 acceptance ledger](docs/engineering/FINAL-01.md) supersedes the historical pending lists below.
Use the [consumption record](docs/engineering/FINAL-01-GRANTS.md) before selecting any native task.
Civil 22/22, lunar 13/13, restart 4/4, amended expiry 3/3 and focused Telegram 4/4 local and 3/3 live passed. OD-27 reconciled. KVM guest acceptance and Level 3 remain open. Keep personal operation under STOP.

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

Current test qualification: [docs/QUALIFICATION.md](docs/QUALIFICATION.md) (D26).

## Compact onboarding

Start with [AGENT_CONTEXT](docs/AGENT_CONTEXT.md) and [ACTIVE_TASKS](docs/ACTIVE_TASKS.md). Read detailed acceptance reports and historical handoff sections only as needed for the assigned scope. These summaries never supersede security or acceptance gates. Keep them current at meaningful checkpoints.

Use the [Milestone 2 engineering closeout](docs/M2_CLOSEOUT_RESULTS.md) and
[single attended release procedure](docs/M2_ATTENDED_RELEASE.md) before selecting release work.
Earlier acceptance is valid within its recorded scope.
For the attended release and its REM-01 continuations, follow the
[sole-owner live rollout decision](docs/M2_ATTENDED_RELEASE.md#sole-owner-live-rollout-decision).
Vasu alone signs off on live rollout. Independent review, recovery verification,
technical role separation and custody remain release prerequisites.

The [Gregorian recurrence package](docs/M2_RECURRENCE_EXTENSION_01.md) follows
OD-20 and OD-21. Use its [engineering record](docs/M2_RECURRENCE_EXTENSION_ENGINEERING.md)
for changed-path evidence. Keep the accepted 53-migration prefix and historical
native receipts pinned. Acer remains behind the exact invocation gate.

The [Panchang closure engineering record](docs/M2_PANCHANG_CLOSURE_ENGINEERING.md)
tracks the OD-20 candidate and OD-22 acceptance levels. Use its distinct
lunar-functional manifest and provisioning checklist. Preserve the 55 accepted
Gregorian migration files and all 20 civil cases. Native execution and actual
publication retain their exact authorization gates.
The 13 lunar cases have scoped acceptance at `545f8e5`. The
[Package C handoff](docs/evidence/l1l2/C-handoff.md) and
[requirements matrix](docs/M2_L1_L2_REQUIREMENTS_MATRIX.md) track the civil
manifest v2 and pending integrated Level 1 and Level 2 evidence.

## Stage 1 implementation ownership

Codex is the primary implementation engineer for the experimental M2 Stage 1
candidate in draft PR #38. ChatGPT Chat is the Project Manager. Reserve Claude
for consolidated independent review of critical changes. See the
[engineering record](docs/M2_STAGE1_ENGINEERING_RECORD.md) for the current
checkpoint, contract findings and remaining work. Acer remains under STOP.
The transfer authorizes experimental source and offline tests. Native
PostgreSQL and Docker execution require one exact owner authorization.

## Multi-agent throughput and quota policy

Owner direction: accelerate delivery and avoid weekly/daily quota bottlenecks using ChatGPT, ChatGPT Work, Codex and OpenCode Go. Coordinator assigns independent work packages by critical path, dependencies, available tools and remaining allowance. Prefer ChatGPT/Work for research, remote repository analysis, design, documentation, review and implementation that does not require Acer; prefer local agents for native execution and environment-dependent fixes. Use separate branches/worktrees, explicit file ownership, and serialize shared Docker/native acceptance on the resource-constrained Acer. Do not duplicate implementations or accepted tests. Independent review is risk-based; use Work first where sufficient, another coding agent for critical findings or native reproduction. Each task specifies agent, model/provider, reasoning if available, economical alternative, estimated relative quota demand, escalation trigger, scope, test evidence and checkpoint. Use cheaper qualified models for routine work; reserve high-cost models and quota for complex blockers. Verify provider labels and actual available allowance; no automatic paid overage. Coding-agent inference is distinct from application LLM calls, which remain mock-only. Keep one consolidated handoff per task, use GitHub as shared truth, minimize owner relay. No automated agent dispatch or background execution is presumed; all existing security and release gates remain. Keep separate workstreams isolated. Reuse the accepted OC-001 partial evidence. Future tasks must respect M2 acceptance before M3 implementation.

## Current product roadmap

Follow [commercial MVP roadmap](docs/COMMERCIAL_MVP_ROADMAP.md) for future milestone order and scope. Finish existing M2 acceptance first; M3 is general-purpose Adhyayan, not spiritual-only. Design reusable local parsing, versioned preferences and tenant-aware/privacy-preserving interfaces now; do not activate multi-user operation or change live data without approval. M4 intelligence, M5 trust and M6 closed beta precede optional M7–M9 domains. Codex and other coding agents follow the same isolation, mock-only, review and approval rules. Older roadmap sequencing is historical.

## Generic lunar calendar

Follow the [owner's algorithm qualification policy](docs/M2_CALENDAR_ALGORITHM_POLICY.md).
Use pinned historic holdouts and structural tests to qualify each algorithm
family. Preserve earlier direct receipts and distinguish predicted dates in
previews. Future publisher comparisons are optional diagnostics. Keep the
Delhi sunrise guard, exceptional-date review, independent grant and owner
approval. Festival observance remains separate from ordinary lunar recurrence.

## API-efficient Milestone 2

Default model development and CI to mock mode. Keep real provider credentials
outside development and require separate exact authorization before model
network access. Authenticate first, resolve exact commands and local context,
then use at most one typed fallback. Complete and accept Milestone 2 before
building another orchestrator. [Current scope](docs/M2_API_EFFICIENT.md)

## Release 2B cloud and scoped monthly recurrence

Use the [cloud qualification and monthly gate](docs/DAILY_FEEDBACK_2B_CLOUD.md).
A benchmark approval is synthetic-only and separate from personal release
authority. Keep provider requests isolated, explicit and budgeted.
Monthly projection is confined to the reviewed Delhi profile in migration 0009.

## Feedback Release 2B

Use the [2B changed-path evidence and upgrade notes](docs/DAILY_FEEDBACK_2B.md).
Keep civil date, agenda and guarded Panchang as distinct typed read routes.
Rule-list actions must be owner-, origin- and revision-bound before the
existing confirmation. Keep model and broader lunar activation gated on
qualification and exact owner approval.

## Feedback Release 2

The owner-approved provider boundary and Acer benchmark are documented in
[Feedback Release 2](docs/DAILY_FEEDBACK_RELEASE_2.md). Natural-language
interpretation uses the typed provider route. Keep exact commands and
execution deterministic, local inference preferred when qualified, and
cloud use explicitly approved. Reuse the existing application, calendar,
approval and delivery controls. Keep the active release untouched.

## Daily Telegram release candidate

Acer accepted the supervised run at `624327f` (exit 0, 28 checksums, four SDK tests and the supervised journey). The real transport, separate bounded/daily policies, observer-only role and inert operations package require changed-path validation and owner review. See [the release package](docs/DAILY_RELEASE.md). Keep the attended runtime, all three ledgers and calendar release gates intact.

## Supervised daily candidate

The personal PostgreSQL 17 and encrypted restore result at `2f9502f` is accepted. Run only the new recorded SDK and supervised process paths. See the [single Acer task and release decision table](docs/SUPERVISED_DAILY.md). Daily activation and calendar release remain open.

## Daily development authorization

Use the [personal candidate review](docs/PERSONAL_CANDIDATE.md) for the approved register scope and fresh-schema work. Preserve the accepted attended implementation and all three ledgers. Test only new personal paths.

## Milestone 2 exit work

The attended test at `77fe4c729511c21f27389eaf43ae7bffb445a8e6` passed. Preserve all three ledgers and the six-attempt runtime. Use [the daily-use exit checklist](docs/M2_EXIT.md) for the isolated UX, sanitized operational tools, source decisions and persistent-release gates. Keep the next orchestrator gated on issue #2.

## Laptop beta profile

Owner authorization 7164321931 scopes standard Docker outbound to the Acer laptop-beta manifest and launcher. Use the [parked Docker Desktop procedure](docs/ATTENDED_CANDIDATE.md#acer-docker-desktop-laptop-beta). The hardened profile keeps its CONNECT gateway, upstream pin and namespace rules. Live execution requires fresh exact-session approval.

## Attended network boundary

Use the [restricted gateway procedure](docs/ATTENDED_CANDIDATE.md#restricted-gateway-candidate). Require a manifest-bound bot username, numeric bot/owner IDs, destination IPv4 and readback of the four disposable namespace policies. Preserve the accepted runtime and receipt evidence. Never give the operator an uplink.

## Attended runtime

Use the [isolated runtime and single Acer command](docs/ATTENDED_CANDIDATE.md#final-attended-runtime-candidate). Keep the astronomy wheel confined to its child interpreter. Pin the operator CA through the accepted application image and verified RECORD. Live authorization requires the filled session manifest after native acceptance.

## Attended operator

Preserve Acer’s six accepted adapter scenarios at `86d4a69b77c6c429a9408658243ff9de3d28209c`. Use the [single operator-path task](docs/ATTENDED_CANDIDATE.md#operator-acceptance) for the new code. A consumed manifest fences restart. Keep the poller, worker and historical reply under one disposable session budget.

## Attended gateway and worker

Use only the disposable PG17 adapter and scoped Acer task in [the candidate runbook](docs/ATTENDED_CANDIDATE.md#disposable-adapter-acceptance). Reserve every outbound attempt before transport. Preserve uncertain attempts and stop both roles on an unexpected result. Historical migrations and synthetic identity 101 belong to their original environments.

For integrated beta work, follow [the current attended candidate](docs/ATTENDED_CANDIDATE.md). Preserve the accepted synthetic evidence at `5bcda101`; native reruns require a changed boundary. Personal storage adoption, live messaging and unattended operation each require explicit authorization.

This root AGENTS.md applies to the entire repository unless more-specific
instructions apply. User instructions take precedence. Start a new session by
reading [HANDOFF](docs/HANDOFF.md), [policy](docs/DEVELOPMENT_POLICY.md),
[roadmap](docs/ROADMAP.md), [architecture](docs/ARCHITECTURE.md) and
[decisions](docs/DECISIONS.md), then inspect `git status --short`.

## Coordination and approvals

The Stage 1 ownership assignment above governs this workstream. GitHub is the shared source of truth. Read the active
issue, PR and latest evidence before choosing the next task. Preserve existing
work. If essential verification requires WSL, prepare one executable task and
return sanitized results to the same PR. Keep AGENTS.md and docs/HANDOFF.md current.

PR #1 is merged with the first owner-approved reminder accepted. Complete ALL
Milestone 2, including Hindu Panchang scheduling and operational acceptance, before
Adhyayan, Arogya, Atma-Chintan, Vittiya or other orchestrators. Follow
[Milestone 2 plan](docs/MILESTONE2_PLAN.md). Make routine decisions, fixes
and development-branch commits autonomously. Ask the owner before major
architecture changes, production access, deployments or merging to main.
Use only exact authorized private inputs and dedicated test credentials.
Never read production credentials or modify production services without
explicit approval. Preserve existing acceptance checks and security boundaries.

Migration 0005/operator reconciliation is approved only in fresh isolated
synthetic PostgreSQL with invented evidence. Production reconciliation and all
resend/reset operations remain disabled; see docs/RECONCILIATION_DESIGN.md.

## Source, state and validation rules

Never print secrets, commit credentials/raw backups/private records/personal data,
use the production Telegram bot in tests, weaken checks to pass tests, assume a
raw n8n snapshot importable, or claim untested runtime behavior. Preserve schema
bytes, original Code bodies and state. Code has not been executed or cleared.

Known scheduler fields are native class B for the exact reviewed image (n8n
2.47.3, packaged nodes-base 2.47.2). This does not authorize resetting state or
prove historical-runtime/import/persistence behavior. Keep current and published
versions separate; do not substitute absent historical settings/state.

2C must use only the standalone tests/integration/compose.json, explicit project
`dincharya-m2c-synthetic`, `--env-file /dev/null`, local verified image IDs and
synthetic session-only credentials. Never combine with production compose.yaml,
copy production volumes/data, or execute Code nodes. See the integration runbook.

For each development task: inspect source/tests; implement; test/fix; review security
and correctness; update docs/roadmap; scan explicit safe files and review diff.
Stage and commit explicit safe paths on the development branch.
Do not relocate .git, change Docker permissions or escalate to bypass sandbox
restrictions. Preserve pre-existing working-tree changes.

For Panchang validation, keep numerical cross-checks, publisher display
precision, and sunrise-date evidence separate. The Cycle 1 precision study
uses public coordinates and offline tests. Drik New Delhi is primary for
civil dates, IMD PAC is secondary, and the 90-second display diagnostic is
independent of the 300-second guard. See docs/M2H_CYCLE1_ACCURACY.md.
Use the isolated Cycle 2 harness documented in docs/M2H_CYCLE2_TELEGRAM.md
for astronomical approvals, including the Cycle 3 annual checks in
docs/M2H_CYCLE3_ANNUAL.md. See docs/M2H_CYCLE4_OPERATIONS.md for relay/recovery
evidence and the exact-baseline handoff. Real Telegram use requires fresh approval.

Offline suite (no services/packages needed):
`PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tests -v`.
Use scripts/check-safe-source.py on explicit non-secret source files, never a
recursive private-data scan. See HANDOFF.md for the latest validation checkpoint.

Review the explicit [2B adoption package](docs/M2B_SOURCE_ADOPTION.md) before
proposing a source promotion. Historical Panchang and the newest scoped
exact-schema acceptance command are documented in
[Cycle 6](docs/M2H_CYCLE6_HISTORICAL.md).

For Cycle 7 use the [release checklist and focused WSL task](docs/M2H_CYCLE7_RELEASE.md).
The original Cycle 6 exact-schema evidence remains accepted. Keep review of
source artifacts, private acceptance and production promotion separately scoped.

Cycle 7 exact-schema acceptance is complete. Use the
[bounded private acceptance runbook](docs/M2H_CYCLE7_PRIVATE_ACCEPTANCE.md)
only after fresh authorization of the exact wrapper revision and test window.
