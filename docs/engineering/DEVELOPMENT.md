# Development guide

Purpose: set up a clean development environment and work without touching protected resources.
Sources: `AGENTS.md`, `docs/DEVELOPMENT_POLICY.md`, `tests/README.md`, `telegram-gateway/requirements-m2g.txt`, `prototypes/panchang/requirements.txt`, `docs/M2_CURRENT_STATUS.md`, PR metadata of the repository.

## 1. Environment

| Item | Setting |
| --- | --- |
| OS | Linux or WSL2 Ubuntu |
| Python | CPython 3.12 (`telegram-gateway/README.md`, native execution requests, Panchang requirements tested on 3.12.3 Linux x86_64) |
| Virtualenv | Create one per purpose and install pinned requirements; the status record used a venv named `m2-context-safe` outside the repository |
| Requirements | `telegram-gateway/requirements-m2g.txt` (exact pins: httpx 0.28.1, httpcore 1.0.9, psycopg 3.2.13, python-telegram-bot 21.11.1, certifi, anyio, APScheduler ...) and `prototypes/panchang/requirements.txt` (hash-pinned numpy, skyfield, jplephem, sgp4, pyerfa, certifi; CPython 3.12 Linux x86_64 wheels). `telegram-gateway/requirements.txt` is the looser prototype list. |
| Import path | Run from the repository root with `PYTHONPATH=.:tests` (tests import `dincharya`, `prototypes`, and helpers in `tests/`) |
| Kernel | Kernel-gated tests need the public DE440s file; set `DINCHARYA_PUBLIC_DE440S` to its path (SHA-256 `c1c7feeab882263fc493a9d5a5b2ddd71b54826cdf65d8d17a76126b260a49f2`). Unset, those tests skip and the gate fails closed. |
| Byte-code | `PYTHONDONTWRITEBYTECODE=1` and `python -B` |
| Model | Leave `DINCHARYA_MODEL_MODE` unset (mock/none). Never set provider keys |

The release runtime itself pins `httpx 0.28.1`, `httpcore 1.0.9`, `psycopg 3.2.13` and checks them at startup (`daily_live.run`), so develop against those versions.

## 2. Repository layout (pointer)

`dincharya/` application and release runtime; `database/personal` and `database/experimental/*` release SQL; `prototypes/panchang` astronomy; `scripts/`, `ops/` host tooling; `tests/` ([TESTING.md](TESTING.md)); `docs/` records; `telegram-gateway/`, `m2a/`, `workflows/`, `staging/` legacy or prototype. A full inventory is in [docs/governance/REPOSITORY_INVENTORY.md](../governance/REPOSITORY_INVENTORY.md). Architecture: [ARCHITECTURE.md](ARCHITECTURE.md).

## 3. Branches, worktrees and PRs as practised

- Work is done in stacked branches. Names: `development/<topic>` for code (`development/m2-integration-01`, `development/m2-complete-01`, `development/m2-release-01`), `docs/<topic>` for documentation (`docs/m2-beta-parked-handoff`, `docs/doc-consolidation-01`). Each PR targets its parent branch, not `main` (for example PR 41 `development/m2-release-01` into `development/m2-complete-01`); `main` has received only PR 1.
- One git worktree per branch or review task, as sibling directories of the main clone; do not switch branches inside a worktree used by someone else. Release worktrees are live and must not be opened for development.
- Make routine development commits autonomously on the development branch; commit only explicit safe paths (no `git add -A`). Never merge to `main`, deploy, or push remotes without owner approval (`docs/DEVELOPMENT_POLICY.md`).
- PRs are opened as drafts with an "engineering candidate, independent review pending" framing; Claude self-review is not independent acceptance; independent review is by Codex or the owner. Include changed-path evidence, test counts with revision, and disclose any changed assertion.
- When changing a release file: regenerate `docs/daily-release.sha256` only on a clean tree at the final commit (`python scripts/regenerate-release-manifest.py`, verify with `--check`). Do not edit `database/personal/0001..0033` or the pinned e0034/e0035 bytes; add a new migration through owner review.
- Tests first for defects (red then green), and never weaken a check to pass.

## 4. Working without touching protected resources

Do: read code; run the offline suite; use fake stores and mock providers; use temporary directories.
Do not (without exact owner authorization): open `.env`, key, approval or custody files; touch release worktrees, backups or evidence directories; run Docker, PostgreSQL or systemd; use the production bot; call any model network; run scripts under `scripts/` that inspect hosts. Use `scripts/check-safe-source.py` on explicit non-secret files, never a recursive private-data scan. Placeholders in docs: `<owner-telegram-id>`, `<bot-token>`, `<repo-root>`, `<host>`.

## Open inconsistencies

1. `AGENTS.md` asks new sessions to read `docs/HANDOFF.md`, `docs/ARCHITECTURE.md` and `docs/ROADMAP.md`, which are historical or stale.
2. `CONTRIBUTING.md` and `CLAUDE.md` do not exist at the base commit (`git ls-files`), although `docs/M2_CURRENT_STATUS.md` cites a policy in `CLAUDE.md`.
3. The status record names a venv path under a home directory; the setup above is generic.
