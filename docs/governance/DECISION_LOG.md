# Architectural and owner decision log

Purpose: one index of the decisions that still shape the system, with links to their authoritative records. The full historical text of D01–D25 stays in [DECISIONS](../DECISIONS.md); this log adds the later owner decisions and marks what is current.

Sources: [DECISIONS](../DECISIONS.md), the owner decision records (`docs/*owner-decisions*.json`, `docs/m2-release-readoption.json`), [M2_OWNER_EXIT_DECISIONS](../M2_OWNER_EXIT_DECISIONS.md), [M2_CALENDAR_ALGORITHM_POLICY](../M2_CALENDAR_ALGORITHM_POLICY.md), [M2_ATTENDED_RELEASE](../M2_ATTENDED_RELEASE.md), [COMMERCIAL_MVP_ROADMAP](../COMMERCIAL_MVP_ROADMAP.md), [M2_API_EFFICIENT](../M2_API_EFFICIENT.md), base `AGENTS.md`.

Status key: **Current** (in force) · **Superseded** (replaced, see link) · **Historical** (completed scope, kept for rationale).

## Standing decisions (current)

| ID | Date | Decision | Record |
| --- | --- | --- | --- |
| OD-01 | 13 Nov 2026 (reconfirmed later) | Finish all of Milestone 2 before expanding to other domains or building another orchestrator. | [D01](../DECISIONS.md), [M2_OWNER_EXIT_DECISIONS](../M2_OWNER_EXIT_DECISIONS.md) |
| OD-02 | Nov 2026 | **API-efficient, mock-first.** Development and CI use the mock model provider. Real provider credentials stay outside development. Model network access needs separate exact authorization. Authenticate first, resolve exact commands and local context, then use at most one typed fallback. | [M2_API_EFFICIENT](../M2_API_EFFICIENT.md), base `AGENTS.md` |
| OD-03 | Nov 2026 | **Deterministic-first interpretation.** Exact commands, buttons and pending typed context come before local intent and slot extraction. Keyword matching alone never authorizes a write. | [COMMERCIAL_MVP_ROADMAP](../COMMERCIAL_MVP_ROADMAP.md) shared constraints |
| OD-04 | 30 Nov 2026 | **Commercial MVP roadmap** established the original milestone order; sequencing superseded by the feature-first decision below. M6 remains mandatory. Design for tenant awareness and privacy now; do not activate multi-user operation. | [COMMERCIAL_MVP_ROADMAP](../COMMERCIAL_MVP_ROADMAP.md) (see the conflict in [SOURCE_PRECEDENCE #2](SOURCE_PRECEDENCE.md#open-inconsistencies)) |
| OD-05 | 3 Dec 2026 | **Calendar algorithm qualification.** Future lunar dates use historically validated algorithms with pinned holdouts and structural tests. Per-window publisher evidence is not required. Keep the 300 s sunrise guard, exceptional-date review, independent grant and owner approval. Unsupported cases are explicitly withheld. | [M2_CALENDAR_ALGORITHM_POLICY](../M2_CALENDAR_ALGORITHM_POLICY.md) |
| OD-06 | 3 Dec 2026 | **M2 exit scope.** Adopt the 18 repository-owned runtime dependencies and ordered personal migrations. Keep ordinary monthly and annual Tithi, both Pakshas, Amanta/Purnimanta and supported Adhika. **Defer** religious observance automation, Mahadvadashi, Parana/Hari Vasara, other festivals and unsupported Kshaya. | [M2_OWNER_EXIT_DECISIONS](../M2_OWNER_EXIT_DECISIONS.md), `docs/m2-exit-owner-decisions.json` |
| OD-07 | 3 Dec 2026 | **Festival observance is separate** from ordinary lunar recurrence. Ordinary Ekadashi predicates remain review-only. | [M2_OWNER_EXIT_DECISIONS](../M2_OWNER_EXIT_DECISIONS.md) |
| OD-08 | 7 Dec 2026 | **Sole-owner live rollout.** The owner alone signs off on live rollout. Independent engineering review, recovery verification, technical role separation and custody remain prerequisites. AI reviews are evidence only. Emergency STOP never waits for authorization. | [M2_ATTENDED_RELEASE § sole-owner decision](../M2_ATTENDED_RELEASE.md#sole-owner-live-rollout-decision) |
| OD-09 | Dec 2026 | **Exact authorization binding.** Each real action is bound to an exact revision, the digests its procedure requires, a finite window and a scope. Any mismatch or expiry means staying at STOP. | [M2_ATTENDED_RELEASE](../M2_ATTENDED_RELEASE.md), [M2_OPERATIONAL_RELEASE](../M2_OPERATIONAL_RELEASE.md) |
| OD-10 | 10–11 Dec 2026 | **Release re-adoption.** Four changed runtime files are re-adopted for the M2 release against the accepted revision `1027820`. | `docs/m2-release-readoption.json` (review: PR #40) |
| OD-11 | 2B release | A cloud benchmark approval is synthetic-only and separate from personal release authority. Monthly projection is confined to the reviewed Delhi profile in migration 0009. | [DAILY_FEEDBACK_2B_CLOUD](../DAILY_FEEDBACK_2B_CLOUD.md) |
| OD-12 | Nov 2026 | **Personal and commercial authority are separate.** They share domain engines, but acceptance and deployment authority are separate. Real model processing, billing, production, `main` merges and deployments need explicit approvals. | [COMMERCIAL_MVP_ROADMAP](../COMMERCIAL_MVP_ROADMAP.md) |

## Owner-confirmed decisions (11 December 2026)

Source: explicit owner confirmation in the project conversation, following the documentation decision form. These are policy decisions, not authorization to execute repository promotion.

| ID | Decision |
| --- | --- |
| OD-13 | Final M2 release tag: `v0.2.0`, on the exact executable revision that achieves final acceptance. |
| OD-14 | Archive and selectively import sanitized historical records. Preserve provenance; review individual imports before execution. |
| OD-15 | Commercial beta (M6) remains in the mandatory roadmap. Commercial rollout remains separately gated; no present launch authorization. |
| OD-16 | Flexible, ChatGPT-directed agent allocation; select implementers and reviewers by risk, scope and available quota. |
| OD-17 | Preserve pinned historical originals; sanitize canonical documentation. |
| OD-18 | Feature-first development; defer broad intelligence. Preserve deterministic validation and essential privacy/security throughout. |

The owner explicitly states: "These decisions do not authorize immediate repository promotion." No tag creation, imports, merges, closures, deletion or rollout is authorized by this record. Retain Telegram for the current phase. The separate maintenance hold is an architecture proposal, not deployed. See [roadmap](../product/ROADMAP.md) and [operational evidence](M2_OPERATIONAL_EVIDENCE.md).

## Owner decision OD-19 — close attended observation (13 December 2026)

Owner explicitly requests discontinuing the seven-day exercise and continuing development and testing. The observation checkpoint is owner-accepted with the unobserved remainder waived, not a claim of seven days of uninterrupted operation. Preserve the observed activation, attended maintenance, restart and fail-closed STOP evidence. The operator exited on 12 Dec at 22:47:54 IST (rc=1); owner reports closing the lid on battery as the trigger, exact exception unconfirmed. This waiver removes elapsed observation duration as an M2 exit requirement, not the remaining functional or operational correctness requirements, signed authority expiry, maintenance or STOP guards. No restart, live execution, promotion or final M2 exit is authorized by this decision. Continue isolated automated functional UAT and persistent-runtime engineering. See [operational evidence](M2_OPERATIONAL_EVIDENCE.md).

## Owner decisions OD-20 and OD-21 — autonomous engineering and Gregorian recurrence (13 December 2026)

Source: explicit owner approval in the project conversation: "3 automatic remediation cycles per feature package; develop bounded batch native authorization; risk-based changed-path review" and approval of the proposed M2 Gregorian recurrence extension scope.

- **OD-20 (current):** package-level engineering authority covers scoped implementation, offline tests, subscription-authenticated cross-provider independent review, up to three automatic remediation cycles after the initial implementation, risk-based changed-path review, commits and draft PR updates. Preserve exact evidence and report once per package unless a stop condition is reached. No paid API fallback, production access, live Telegram, merge or release promotion. Design and independently qualify bounded disposable-native batch authorization as a separate safety workstream; approval to develop it is NOT approval to execute it. OD-09 and existing exact per-invocation approval requirements remain in force until an independently reviewed replacement is explicitly adopted by the owner. No native authority inherited from consumed invocations. All functional interactions automated; owner does not operate synthetic rules.
- **OD-21 (current):** generic Gregorian recurrence is mandatory M2 scope: every N days/weeks/months/years, fortnightly, monthly, bimonthly (clarify ambiguity), quarterly, half-yearly, multiple weekdays and monthly dates, ordinal weekdays including last, month-end and leap-year policies, end dates/count limits, individual occurrence cancellation/rescheduling. Include conflict detection, reminders, revision-bound approval, modification/cancellation, backwards compatibility and automated regression acceptance. No broad intelligence expansion or unrelated domain work. Existing lunar semantics and guardrails remain intact.

Implementation assignment: branch `development/m2-recurrence-extension-01`, based on accepted civil candidate `dbea057295de103d4c4997e18ef696e1ca2f6371` (PR #49). Package authority is engineering-only; native execution and final acceptance remain distinct.

## Owner decision OD-22 — mandatory three-level testing closure (13 December 2026)

Owner directs that the original three-level testing strategy be documented and that completion of Levels 2 and 3 be included in M2 exit scope. All three levels are mandatory: isolated application and database testing, dedicated automated Telegram end-to-end acceptance, and targeted real personal deployment/operational verification. See [three-level testing strategy](../engineering/THREE_LEVEL_TESTING.md) for acceptance requirements, cadence, current status and boundaries. OD-19 seven-day observation waiver remains in effect; it does not waive operational reliability. OD-20 engineering autonomy and OD-09 exact execution authority remain unchanged. No new live or native execution, credential access, production change, promotion or final acceptance is authorized. M2 cannot close or M3 begin until all three levels satisfy their mandatory scope and the owner accepts the integrated release.

## Owner decision OD-23 — PAN-07 controlled future-date testing and exact native grants (13 December 2026)

Owner selects option B: develop separately reviewed time-shifted disposable testing for a positive in-horizon Adhika scheduling journey, without altering production clocks or the 400-day horizon policy. This authorizes engineering preparation only, not clock changes on Acer, native execution of the future-date profile, deployment or qualification relaxation. Preserve OD-05/06/09/20/22. Positive PAN-07 evidence remains pending.

Owner also explicitly authorizes two separate one-use native invocations at exact PR #51 revision `2d971b65a6ae9cda2efb610902e4aeb76ff435b9` (remote draft head verified):
- civil-functional, all 20 mandatory cases, SHA-256 `490c77ddb480019e8e6ae89609bd76721b70cbba751630bfd00c67dcf8ed0198`;
- lunar-functional, all 13 mandatory cases, SHA-256 `9722c1946aac698df4f99d3c735717617d0ce2c2d7d2c25234799fd9aac42354`, start before 20 December 2026 00:00 IST and remain within reviewed fixture validity.

Execute sequentially, exact reviewed plans, independent preflight and complete cleanup between invocations, existing 900s overall/300s child/60s cleanup reserve per plan. No automatic retry, worker execution, production access, live Telegram or manual rule interaction. Stop on safety, integrity, authority or cleanup failure; unused second grant does not justify bypass. Grants recorded unused at this checkpoint; consumption requires actual invocation evidence. Civil schema has 55 migrations plus two upgrade inputs; lunar schema has 56 migrations including e0037. Final integrated regression remains required. No merge, promotion or M2 exit authorized.

## Owner direction OD-24 — integrated autonomous Level 1 and Level 2 programme (13 December 2026)

Owner requests the next assignment cover complete L1 and L2 without routine interference, using Claude and Codex, and identifies the dedicated Telegram acceptance bot. PD creates development/m2-l1-l2-completion-01 at accepted PR #51 source 545f8e5cd5740e0336252915cd73002fcdda08b4; assignment commit 004fd0aecbf6b2540479518d5c564c0ba29f0d9e. Scope includes worker/recovery, isolated future-date PAN-07, integrated mandatory M2 corrections/regression, dedicated Telegram end-to-end and reduced authorization handoffs. Apply OD-20 package-specific remediation caps and cross-provider review; no routine owner interactions. Keep all credentials local and out of Git, prompts and reports; rotate disclosed test credential before use. Bot identification is not a user-client session or exact candidate execution grant. Consolidate essential provisioning and exact native/Telegram execution approvals; OD-09 remains unless separately reviewed replacement explicitly adopted. No personal bot/session/data, production access, paid model API, Level 3 operation, merge or deployment authorized. All three OD-22 levels remain mandatory before M2 exit.

## Owner direction OD-25 — consolidated L1 execution and L2 architecture continuation (14 December 2026)

Owner responds "alright lets do this all" to PD's immediately preceding consolidated proposal specifying G1–G3, archive qualification, worker follow-on, shared disposable VM assessment, and full L2 scope. PD interprets this as approval of the presented exact G1–G3 grants and engineering directions, not unspecified future execution. Frozen candidate ed534b5e9bf195b4b9b6c5ad29a94a437f390a0d; draft PR #52 integrated head 5aca5a06025748d24cc4f317c8715f64fef50b5d. One networkless invocation each, serial order:
- G3 lunar-functional 13 cases, 7215eb71b9fa95530a30b9196c1db610cb5ba2dc2d0bbed3e3d6e3d99f27a01c, before 20 Dec 2026 00:00 IST and within fixture validity.
- G2 civil-functional 22 cases, fd4fdec3cf872392dfdc03ea564369535a3ffd62777bd6db51f09e01f823c109.
- G1 worker-source, 67bfe10959df14ea88708358dfb74c6bf52a08a377d35b8bb03e09b6df4f53af, synthetic archive only, independent qualification before adoption.
Exact reviewed runbooks, plan limits, isolated targets and complete owned cleanup between profiles; no automatic retry, production, personal identity, live Telegram or unapproved worker execution. Grants unused at record time. Stop on authority, integrity, safety or cleanup failure. G4–G7 and G8–G11 require later exact grants. No source re-adoption or release authority yet.

PD directions: retain conservative uncertain delivery quarantine for pre-send/unknown failures, with recovery and no unsafe resend evidence; no claim of retryable pre-send. Permit explicit literal Gregorian festival-named schedules with unambiguous Gregorian preview; preserve observance fence. Re-adoption at final release approval. D's 3 cycles exhausted and final review blocked; do not install its privileged helper/sudoers or remove execution fence. Authorize a distinct architecture assessment of shared disposable VM infrastructure for separate networkless time-shift and restricted-network Telegram guests, using Claude/Codex, with up to three review/remediation cycles for the new bounded redesign package if independently assessed viable. Preserve full L2 acceptance scope and all outstanding findings. No privileged installation, VM execution, network contact or new credential use under engineering authority. Consolidate prerequisites and future exact grants. OD-09/20/22/23/24 remain. No main merge, personal deployment or Level 3 execution.

## Owner decision OD-26 — worker native grants and temporary Codex-only coordination (14 December 2026)

Owner explicitly authorizes one invocation each, sequential G4–G6, at frozen candidate ed534b5e9bf195b4b9b6c5ad29a94a437f390a0d:
- G4 civil-worker: 5a7f7bf28df25328c2a7a272d51acefbdfb5e96111f3328408fb62dc9fc9f3c4
- G5 civil-worker-pre-send: b37208a08360f56a14164e25f1dbccb462bbc25668bf2426588414c215267868
- G6 civil-worker-unknown: d9cec2862ee7e2bca14da1903a566a7b6d16317c6d690bfe0a9035a1132bbe23

Use independently qualified synthetic archive SHA-256 f1ea975527902754173addf712c5dd128cf741b0f663bd9c3c7c5cf5fbab7f4b and history SHA-256 1df79f0c4e55d12b82023a17eae50b8a8ef66d2a37aee57b12f6e0bb93c94c7f. Exact reviewed plans, limits, local archive verification, actual restore/cutover/runtime authority, networkless disposable isolation and complete cleanup between profiles; no automatic retry, production or live Telegram. Stop on safety, authority, integrity or cleanup failure. Grants unused at record time. Conservative uncertain quarantine remains expected for both fault profiles; do not claim retryable presend or broader recovery than demonstrated.

Owner explicitly directs continuing L2 redesign and remaining offline engineering with Codex alone while Claude capacity is exhausted. Preserve existing independent reviews; fresh cross-provider review remains a pending mandatory gate for critical changed paths. Separate Codex review context may support provisional defect discovery only, not substitute for cross-provider acceptance. Resume existing L2R contract and cycle-0 findings (reported branch f8ec994), preserve worktrees, start remaining cycle 1 with shared VM/oracle adapter integration, maintain three-cycle total redesign budget and checkpoints. Evaluate single normal-clock Telegram VM with separately confined app/client versus reviewed two-guest design without weakening boundaries; material architecture change requires independent review. Keep separate networkless future-date guest. No privileged install, VM/native probes outside named grants, Telegram contacts, credential access, production, promotion or deployment. Existing OD-09/20/22/23/24/25 remain.

OD-25 results recorded from owner-session evidence in PR52: G3 13/13, G2 21 pass + declared clarification (22/22), G1 archive generated and independently qualified by Claude; all exit 0, exact ed534b5, all grants consumed, same 56 migrations and clean inventory. Subsequent C-5 product changes need fresh scoped final regression. L2R initial cross-reviews CHANGES-REQUIRED; no L2 acceptance.

## Owner decision OD-27 — single controlled G4 retry and conditional continuation (14 December 2026)

Owner explicitly authorizes one fresh G4 civil-worker invocation at exact revision ed534b5e9bf195b4b9b6c5ad29a94a437f390a0d, approval SHA-256 5a7f7bf28df25328c2a7a272d51acefbdfb5e96111f3328408fb62dc9fc9f3c4. Original OD-26 G4 consumed: exit 1, 122.191 seconds, grouped PostgreSQL startup status 124, no worker cases reached; owned container removed, scratch cleanup initially failed. Subsequent readback reports original scratch absent, no matching visible process/mount/socket or Docker resource; descriptor inspection incomplete (41 inaccessible processes). Exact startup subcommand/root cause unknown. No privileged deletion needed or authorized.

Retain unchanged qualified synthetic archive f1ea975527902754173addf712c5dd128cf741b0f663bd9c3c7c5cf5fbab7f4b and history 1df79f0c4e55d12b82023a17eae50b8a8ef66d2a37aee57b12f6e0bb93c94c7f. Owner confirms continuation of existing unused OD-26 G5 (b37208a08360f56a14164e25f1dbccb462bbc25668bf2426588414c215267868) and G6 (d9cec2862ee7e2bca14da1903a566a7b6d16317c6d690bfe0a9035a1132bbe23) in that order, only following successful preceding invocation and verified complete cleanup. Attended preflight mandatory, exact immutable export, re-render digests, verify archive, daemon/images, residue absence, reviewed limits and cleanup. No configuration changes, automatic retry, privileged deletion, production access or live Telegram. Stop on failed invocation or uncertain cleanup/authority/integrity. No third G4 attempt under this decision. New grants unused at record time; G5/G6 not duplicated. If startup recurs prepare targeted diagnostic correction for independent review and fresh exact authority; do not automatically implement or execute. L2R remains suspended; conserve subscription allowance. Existing asyncio teardown stall reproduced on unchanged code, cause open. Preserve all prior evidence.

## Architectural decisions D01–D25

The full text is in [DECISIONS](../DECISIONS.md). D01, D02, D03, D06, D07, D08 and D10 are durable engineering principles and remain current. The research-authorization decisions are historical.

| ID | Decision (short) | Status |
| --- | --- | --- |
| D01 | Finish Milestone 2 before expanding domains | Current (see OD-01) |
| D02 | Keep private preparation (backups, identities, personal data) separate from Git adoption | Current |
| D03 | Byte-preserve SQL and code bodies; compare JSON structurally | Current |
| D04 | Keep current, publication-reference and historical bodies distinct | Current |
| D05 | n8n scheduler fields are significant state (pinned image) | Current for the relay |
| D06 | Static review does not equal executable safety | Current |
| D07 | Isolate integration by construction | Current |
| D08 | Keep application and n8n migrations separate | Current |
| D09 | Preserve working-tree work and task-specific holds | Current (worktree policy) |
| D10 | Managed series require v2 mutations | Current |
| D11 | Lease-checked receipts and read-only reconciliation | Current; implemented |
| D12 | Synthetic audited confirmed-delivered reconciliation | Historical (implemented in isolated scope) |
| D13–D18 | Panchang design, astronomy feasibility, lunar research boundaries, pre-integration assessment | Historical (superseded by the implementation and OD-05) |
| D19–D22 | In-memory recurrence integration; lunar PostgreSQL design, implementation and acceptance | Historical (completed) |
| D23 | Synthetic end-to-end journey | Historical (completed) |
| D24 | Fixture-only Telegram integration | Historical (completed) |
| D25 | Combined personal beta; future WhatsApp design (22 Nov 2026) | Beta part historical; WhatsApp is design-only future work |

## Decision records retained off the release line

The owner approval records on PRs #23 and #28–#31 are not on the release line. They cover provisioning, Stage 1 closure, planned cutover, journal replacement, calendar publication, grant reconciliation, renewed cutover and the seven-day live activation of 4 Dec 2026. Their disposition is in the [consolidation plan](PR_BRANCH_CONSOLIDATION_PLAN.md). They were bound to their own revisions and windows; none of them authorizes any current action.

## Adding a decision

Add a row with the next `OD-NN` ID, its date, a one-sentence decision and a link to the authoritative record (owner message summary, JSON record or PR comment). Never paraphrase an owner decision more strongly than its record.
