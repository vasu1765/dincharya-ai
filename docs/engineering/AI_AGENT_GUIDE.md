# AI agent collaboration guide

Purpose: how AI coding agents (Claude, Codex, ChatGPT, OpenCode and future agents) work on this repository safely and without re-reading the project's history.

Sources: base `AGENTS.md` at `b7bc839` (multi-agent throughput policy, mock-only policy, roadmap rule), [COMMERCIAL_MVP_ROADMAP](../COMMERCIAL_MVP_ROADMAP.md) shared constraints, [M2_ATTENDED_RELEASE](../M2_ATTENDED_RELEASE.md) (sole-owner rule), the DOC-CONSOLIDATION-01 assignment (agent allocation), [SECURITY_AND_AUTHORITY](SECURITY_AND_AUTHORITY.md).

## Start here: the reading order

A new agent should read these, in order, before doing anything:

1. [`AGENTS.md`](../../AGENTS.md): hard rules (2 minutes)
2. [PROJECT_STATUS](../governance/PROJECT_STATUS.md): where the project is now
3. [VISION_AND_SCOPE](../product/VISION_AND_SCOPE.md): what is in and out of scope
4. [ARCHITECTURE](ARCHITECTURE.md): components and flows
5. This guide, plus [DEVELOPMENT](DEVELOPMENT.md) and [TESTING](TESTING.md)
6. The [functional spec](../product/FUNCTIONAL_SPECIFICATION.md) area files for the scope you are assigned, and their rows in [TRACEABILITY](../governance/TRACEABILITY.md)

Read historical reports only when your task needs their evidence. Use [ARCHIVE_INDEX](../history/ARCHIVE_INDEX.md) to find them. Historical reports keep their original scope and never override the canonical docs or the owner's decisions.

## Roles

| Role | Who | Responsibilities |
| --- | --- | --- |
| Owner | The project owner (one human) | All authorization: native runs on protected resources, real model access, publication, migration, activation, live rollout, merges into `main`, PR closure and branch deletion. The owner alone signs off on live rollout. |
| Coordinator / PM | Assigned per task. Historically ChatGPT; Claude Opus for DOC-CONSOLIDATION-01 | Splits work into bounded packages with exclusive file ownership, reconciles sources, writes one consolidated handoff, asks the owner only about substantive conflicts |
| Implementer | Assigned per task. Codex was primary for the Stage 1 candidate; Claude Sonnet for routine documentation | Implements within the assigned files on its own branch and worktree, with focused tests |
| Independent reviewer | A different agent or model from the implementer | Risk-based review of critical changes; reproduces findings natively when needed |

**Historical allocation used for DOC-CONSOLIDATION-01**: Claude Opus (medium reasoning) for coordination, documentation architecture, source reconciliation, PR disposition and final quality review. Claude Sonnet (medium) for inventory, functional, technical and operational writing, glossary, traceability and validation. Codex is not used for routine documentation.

Owner-confirmed project policy (11 Dec): ChatGPT Chat leads product decisions, source assessment, architecture and documentation; coding agents implement and execute bounded local assignments only when needed. No standing Claude/Codex split. Reserve independent review for critical changes; no automatic repeated cycles or paid overage. Current agent dispatch is paused pending PM reassessment. Choose models and providers by critical path and remaining quota. Use cheaper qualified models for routine work and reserve high-cost models for complex blockers. Verify actual allowance first. Paid overage is never automatic. Coding-agent inference is separate from application LLM calls, which stay mock-only.

## Work packages

Each task names: agent, model and reasoning level, scope, owned files, test evidence expected, escalation trigger, and the checkpoint at which it reports. Rules:

- **Exclusive file ownership.** Two agents never edit the same file or worktree at the same time.
- **One branch and worktree per workstream.** `git worktree add -b <branch> <path> <base-sha>`. Never reuse the release worktree.
- **One consolidated handoff per task.** It covers base and head SHAs, changed paths, commands with exit codes, reviewer verdict, residual risks and the next item. No execution transcripts in permanent docs.
- **GitHub is the shared source of truth.** Retrieve PR content by named ref, then verify the SHA. A bare-SHA fetch from GitHub is refused, and the local `origin` may not be GitHub.
- **Do not duplicate** accepted implementations or tests. Reuse accepted evidence within its recorded scope.

## Independent review policy

- Review is risk-based. Critical changes to authority, approval, journal, migration, recovery, delivery and calendar qualification need an independent reviewer, meaning a different agent or model from the implementer.
- Findings are fixed and re-verified, or recorded as accepted technical debt with a reason ([TECHNICAL_DEBT](../governance/TECHNICAL_DEBT.md)).
- Reviews are **evidence, never authorization**.
- Avoid unnecessary review cycles. One focused review plus verification of fixes is the norm.

## Hard boundaries (never without exact owner authorization)

- Running anything against the protected personal database, the personal Docker resources, the authority journal, custody directories or approval files.
- Native PostgreSQL or Docker execution on the shared laptop. Even disposable runs must be serialized, because the laptop is resource-constrained and only one native acceptance can run at a time.
- Real model provider network calls or credentials in development.
- Live Telegram traffic, publication, migration, activation, deployment.
- Merging into `main`, closing PRs, deleting branches, rewriting history.
- Removing STOP. Creating STOP for an emergency never needs authorization.

Authorization is exact: it names the revision, the digests, a finite window and the scope. If anything mismatches, stop and ask.

## Documentation update requirements

Every change that alters behaviour must, in the same PR:

1. Update the affected `docs/product/functional/FS-*.md` requirement(s), including the evidence level.
2. Update [TRACEABILITY](../governance/TRACEABILITY.md), and [M2_FEEDBACK_REGISTER](../governance/M2_FEEDBACK_REGISTER.md) if a register item changes.
3. Update [LIMITATIONS](../product/LIMITATIONS.md) and [TECHNICAL_DEBT](../governance/TECHNICAL_DEBT.md) when a limitation is removed or added.
4. Update [SCRIPT_REFERENCE](../operations/SCRIPT_REFERENCE.md) for any new or changed script.
5. Add a line to [CHANGELOG](../../CHANGELOG.md).
6. Update [PROJECT_STATUS](../governance/PROJECT_STATUS.md) at meaningful checkpoints.

Do not create a new top-level report for each task. Put evidence in the PR description or under `docs/evidence/` when it must be preserved, and link to it from the canonical docs.

Never edit files pinned by a release manifest (`docs/daily-release.sha256` and others; see [ARCHIVE_INDEX](../history/ARCHIVE_INDEX.md)) without regenerating the manifest as part of an approved release change.

## Milestone acceptance

See [MILESTONE_ACCEPTANCE](../governance/MILESTONE_ACCEPTANCE.md). M3 work must not start before M2 exit or an explicit owner scope change.
