# Dincharya AI — instructions for AI agents

This file applies to the whole repository unless more specific instructions apply. The user's and owner's instructions take precedence. The previous, longer version of this file is preserved in Git at `b7bc8394036b60a03441ea30d2e8b8239851a824:AGENTS.md`. It is historical: where it differs from this file, this file and the canonical docs win.

## Read first (in order)

1. [Project status](docs/governance/PROJECT_STATUS.md): current milestone, release state, what is next
2. [AI agent guide](docs/engineering/AI_AGENT_GUIDE.md): roles, work packages, review, documentation duties
3. [Architecture](docs/engineering/ARCHITECTURE.md), [Development](docs/engineering/DEVELOPMENT.md), [Testing](docs/engineering/TESTING.md)
4. The [functional spec](docs/product/FUNCTIONAL_SPECIFICATION.md) files for your scope, and [Traceability](docs/governance/TRACEABILITY.md)

Then run `git status --short` in your own worktree. Read historical reports only as your task needs them ([Archive index](docs/history/ARCHIVE_INDEX.md)). They keep their original scope and never override these rules.

## Hard rules

1. **Owner authority.** Only the owner authorizes: native runs on protected resources, real model calls, live Telegram, publication, migration, activation, deployment, merges into `main`, PR closure, branch deletion and history rewrites. The owner alone signs off on live rollout. Reviews, tests and AI verdicts are evidence, never authorization. Authorization is exact: revision, digests, finite window, scope. On any mismatch, stop.
2. **Protected environment.** Never touch the release worktree, the active runtime, the personal database, personal Docker resources, the authority journal, custody directories, approval files or local recovery evidence. Creating STOP for an emergency needs no authorization; removing STOP does.
3. **Mock-only models.** Development and CI use the mock provider. No provider credentials in development and no network model calls. Deterministic-first: authenticate, exact commands and context, local parsing, then at most one typed fallback.
4. **Isolation.** One branch and one worktree per workstream, with exclusive file ownership. Native PostgreSQL and Docker work uses disposable, explicitly named resources, never the production `compose.yaml` or volumes, and runs serialized on the shared laptop.
5. **Byte preservation.** Never edit an existing migration, a pinned file or a manifest by hand. Files pinned by `docs/daily-release.sha256` and the other manifests change only in an approved release change, followed by manifest regeneration.
6. **No secrets or personal data.** Never print or commit tokens, keys, passfiles, Telegram IDs, bot names, hostnames, personal names, personal schedules, raw backups or records. Use placeholders. Check explicit files with `scripts/check-safe-source.py`; never run a recursive scan of private data.
7. **Honest evidence.** Never claim untested runtime behaviour. State the evidence level (E0–E5, [definitions](docs/governance/SOURCE_PRECEDENCE.md#evidence-levels)). Passing tests do not mean operational. Never weaken a check to make a test pass.
8. **Calendar policy.** Follow the [algorithm qualification policy](docs/M2_CALENDAR_ALGORITHM_POLICY.md). Keep the 300-second sunrise guard and the 90-second publisher diagnostic separate. Unsupported cases are withheld. Festival observance is separate from ordinary lunar recurrence and is deferred.
9. **Scope.** Finish M2 acceptance before M3. Follow the [roadmap](docs/product/ROADMAP.md); M3 is general-purpose Adhyayan. Ask the owner before architecture changes or scope changes.
10. **Documentation.** Behaviour changes update the canonical docs in the same PR ([AI agent guide § documentation](docs/engineering/AI_AGENT_GUIDE.md#documentation-update-requirements)). Keep [Project status](docs/governance/PROJECT_STATUS.md) current at meaningful checkpoints.

## Default workflow

Inspect the source and tests → write a failing test for a defect → implement → run the offline gate ([Testing](docs/engineering/TESTING.md)) → review security and correctness → update the docs → stage explicit safe paths only → commit on your development branch → open a **draft** PR with base and head SHAs, commands and exit codes, evidence level, risks and needed authorizations. One consolidated handoff per task.
