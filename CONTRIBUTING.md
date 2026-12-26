# Contributing

How to propose a change to Dincharya AI. The same rules apply to human contributors and AI agents. AI agents also follow [AGENTS.md](AGENTS.md) and the [AI agent guide](docs/engineering/AI_AGENT_GUIDE.md).

## Before you start

1. Read [Project status](docs/governance/PROJECT_STATUS.md) and confirm the change is in an approved scope ([Vision and scope](docs/product/VISION_AND_SCOPE.md), [Roadmap](docs/product/ROADMAP.md)). M3 work is not authorized until M2 exit.
2. Find the functional area (`docs/product/functional/FS-NN-*.md`) and its row in [Traceability](docs/governance/TRACEABILITY.md).
3. Set up the environment in [Development](docs/engineering/DEVELOPMENT.md).

## Branches and worktrees

- One branch and one worktree per workstream, created from an explicit base SHA:
  `git worktree add -b <prefix>/<topic> ../dincharya-<topic> <base-sha>`
- Prefixes in use: `development/` (code), `docs/` (documentation), `review/` (review-only), `design/` (design-only), `stage1/` (pinned execution candidates).
- Never work in, or touch, the release worktree or any operator worktree.
- Never rewrite published history. Never force-push a shared branch.

## Making the change

- Keep application, migration and documentation changes in separate commits. Use separate PRs when the scopes differ.
- **Migrations** are byte-pinned. Never edit an existing migration. Add a new one and update the pins and manifests only in an approved release change.
- **Manifests** (`docs/daily-release.sha256`, `database/**/MANIFEST.sha256`, migration pins): regenerate them with the provided scripts and never hand-edit them. Files they pin, including some documents, must not change outside an approved release change ([Archive index](docs/history/ARCHIVE_INDEX.md) lists them).
- **Defect fixes** start with a regression test that fails before the fix.
- **Models:** mock provider only. No credentials, no network model calls.
- **Secrets and personal data:** never commit tokens, keys, Telegram IDs, bot names, hostnames, personal names, personal schedules or raw records. Use placeholders.

## Testing

Run the authoritative offline gate before opening a PR ([Testing](docs/engineering/TESTING.md)). Native PostgreSQL and Docker runs need exact owner authorization and are serialized on the shared laptop. For documentation-only changes, run the documentation validation instead of the native suite.

## Documentation

Every behaviour change updates, in the same PR: the FS requirement and its evidence level, traceability, the feedback register if affected, limitations and technical debt, the script reference for script changes, and [CHANGELOG](CHANGELOG.md). Do not add new top-level report files for routine tasks; put evidence in the PR description or `docs/evidence/`.

## Pull requests

- Open as **draft**. The title has an identifier and a summary, e.g. `REM-02: report duplicate reminder offsets accurately`.
- The description covers base and head SHAs, scope, changed paths, commands run with exit codes, evidence level reached, residual risks, and what needs owner authorization.
- Critical changes (authority, approval, journal, migration, recovery, delivery, calendar qualification) need an independent review by a different agent or person than the author.
- Only the owner merges into `main`, closes PRs or deletes branches.
- End commits and PR descriptions with any attribution lines your tooling requires.

## Reporting problems

Record a reproducible case (invented data only), the revision, the expected and actual behaviour, and the functional area. Feedback items use the register's prefixes (SCH, REM, PREF, NLP, PAN, UX, SEC, OPS; see the [Glossary](docs/product/GLOSSARY.md)).
