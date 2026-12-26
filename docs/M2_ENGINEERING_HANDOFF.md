# M2 engineering handoff: Claude to Codex (primary implementation)

Status at transfer: experimental Stage 1 is NOT accepted. No native PostgreSQL, Docker, pg_dump, pg_restore or Telegram execution has occurred. The experimental migration, contract and harnesses are source checkpoints only.

## 1. Branch and HEAD
- Experimental branch: `development/m2-stage1-experimental`, HEAD `a9679d2155b6b5968790e6e37a23508cefcd6119`.
- Remote branch matches HEAD (pushed at transfer).
- Integration branch (base of the draft PR): `development/m2-integration-01` at `2a64ab1a90fa921d26ee70b716be951ba8e39366`. Its worktree is clean.

## 2. Worktrees
- Experimental: `/home/vasu1765/dincharya-stage1-exp` (clean at transfer).
- Integration: `/home/vasu1765/dincharya-m2-integration-01` (clean).
- Protected restore checkout, approved launcher, reviewed recovery helper (`scripts/daily-restore.sh`, sha256 `b85904a4ed3b10bb176179b50037e7e8929f0dfa149795da40ecb35f2fc9f1bc`), and frozen evidence under `~/.local/state` and `/tmp/dincharya-pr34-review.*`: do not modify.

## 3. Uncommitted and untracked changes
None at transfer. No partial source remains uncommitted. Ignored `__pycache__` directories exist and are not tracked.

## 4. Active or incomplete agent assignments
None. All delegated agents have reported or been terminated by rate limits; the rate-limited runs left no unsaved files. Their outputs are the committed checkpoints in section 5.

## 5. Database and journal contract (latest)
- Migration sequence: `database/experimental/stage1/migration/e0034_00..09` (10 files), `MANIFEST.txt` with per-file SHA-256, `check_overlaps.py`. Last check: 52 functions, 10 triggers, 10 CREATE OR REPLACE superseding historical definitions, 0 duplicate definitions. Manifest hashes verified.
- Lock order: `database/experimental/stage1/contract/LOCK_ORDER.md`. Intent: advisory lock 18890421 before proposal, change_review, occurrence and slot row locks in every mutating path. Reasoned from SQL text only.
- Journal recovery: `contract/JOURNAL_RECOVERY.md` (crash boundaries, orphaned intent closure via `recover_override_intent`).
- Contract signatures the gateway and harness rely on: `contract/CONTRACT.md`.
- Stage 1 vs Stage 3 separation: `contract/STAGE1_VS_STAGE3.md`.
- Superseded streams kept as checkpoints: `database/experimental/stage1/{planner,journal,restore,locks,recovery}/`. Candidates for archival under section 11.
- Architecture doc section I (`docs/M2_CONFLICT_OVERRIDE_ARCHITECTURE.md`) updated with implemented identities. Stage 1 packet (`docs/M2_CONFLICT_STAGE1_PACKET.md`) NOT rewritten.

## 6. Archive lifecycle harness
- `database/experimental/stage1/archive_lifecycle/`: `run_lifecycle.sh` (bash -n OK), 14 SQL stages `lc_00..lc_60`, `MIGRATION_PINS.txt` (43 pins), `CONTRACT_ENV.md`, `CONTRACT_GAPS.md` (G1 to G9), `MANIFEST.sha256` (verified).
- Labels: `tests/experimental_stage1/archive_lifecycle/EXPECTED_LABELS.txt` (64).
- Status: written and statically checked. NOT EXECUTED. Nothing parsed by PostgreSQL. Dump under concurrent writers, `pg_restore` TOC parsing, and psql `\gset`/`\if` usage are unproven.

## 7. Gateway integration status
- `dincharya/conflict_disclosure_receipt.py`, `dincharya/conflict_gateway_routing.py`.
- Offline, simulated transport only: `tests/experimental_stage1/disclosure` (30 OK), `tests/experimental_stage1/gateway` (22 OK).
- Covered: atomic offer consume (fake repo), page receipt binding, callback routing, restart and epoch refusal, ack ambiguity, complete retrieval with declared-count check, per-page inspection for shortened titles.
- Not covered: real Telegram acknowledgement, callback_data 64-byte limit, real `beta.ui_conflicts_v1`, real restart, `count_conflicts` Python method (D-10).

## 8. The 12 outstanding contract defects (`contract/CONTRACT_CHANGES.md`)
- D-01: nothing has run; SQL typos and column-name errors expected.
- D-02: lock order reasoned from text; direct owner/superuser DML and external sessions outside it.
- D-03: intent state is clock-dependent and derived; can change between view read and call.
- D-04: boundary B11 (earlier-epoch intent, state `fenced`) has no native test.
- D-05: legacy lunar rules (`lunar_schedule`, no member row) not covered by the new gate.
- D-06: fixtures assume `reoffer_override`, `ui_finish`, `cancel_offer` compose as written.
- D-07: two-session script timing and psql `\o`/`\!` usage not run.
- D-08: withhold returns `editMessageText` with possibly NULL ticket; gateway rendering of "expired" is an assumption.
- D-09: privileges self-check derived from reading grants, not running them.
- D-10: Python `count_conflicts` missing; DB vs gateway digest equivalence untested.
- D-11: Stage 1 packet not rewritten.
- D-12: `claim()`/`fence_restore` inversion (H6) not independently re-derived.

## 9. G4 fencing-validation blocker (must fix before native packet)
The fence can still execute after violating validation evidence. Only `activation_guard` refuses, so a violated archive can be fenced. The success marker prevents a false pass, but the PM requires that no unvalidated fencing path be mistakable for success.
Required fix: `fence_with_validation` must itself refuse when the latest validation run for the current epoch has violations, has a digest mismatch with the restored archive, or is missing. Add a labelled negative test in the archive harness and a SQL test in the contract. Bind validation evidence to the archive SHA-256 (gap G1).

## 10. Remaining regression and acceptance requirements
- Native execution of every contract, migration, planner, journal, restore and lunar SQL group. Currently: 122 lunar SQL labels, 287 planner labels, 107 journal labels, 62 restore labels (superseded fixture), 58 locks labels, 64 archive labels, contract tests (not counted). All unexecuted.
- Lunar non-regression: SQL-level tests in `tests/experimental_stage1/contract/lunar/` and `tests/experimental_stage1/lunar_regression/sql/`.
- Ordinary and override decision regressions (`contract/decisions/`).
- Concurrency: ordinary decide versus roll_forward; override decide versus roll_forward; no 40P01.
- Corrected prototype v2 (`prototypes/conflict_override_stage1_v2/`): unexecuted; original executed revision is frozen.
- Gateway native tests against real SQL and Telegram semantics.
- Full offline gate runs (section 12).

## 11. Recommended implementation sequence
1. Close G4 (section 9) in migration and contract; add negative tests.
2. Resolve D-08, D-10 and D-11 (gateway withhold rendering, `count_conflicts`, packet rewrite).
3. Re-derive D-02 and D-12 for lock order and document residual risk.
4. Simplify the PR (101 to 160 files): separate (a) release candidate sources, (b) required regression tests, (c) native harnesses, (d) frozen historical evidence (prototype, restore evidence references), (e) superseded experimental streams, (f) design and review records. Move superseded streams under `docs/` or delete only where git history preserves them, and keep all accepted evidence. Do not remove necessary tests.
5. Run offline gates (section 12) and fix only offline defects.
6. Draft the native execution packet only after steps 1 to 5. Do not execute until separately authorized.

## 12. Commands
- Authoritative offline gate: `cd /home/vasu1765/dincharya-m2-integration-01 && python3 tests/run_offline_gates.py` (discovers `tests/test_*.py` and `tests/panchang`; fails on zero tests).
- Experimental offline tests, one directory each:
  `cd /home/vasu1765/dincharya-stage1-exp && PYTHONPATH=.:tests /home/vasu1765/venvs/m2-context-safe/bin/python -B -m unittest discover -s tests/experimental_stage1/<dir> -t . -p 'test_*.py'`
  where `<dir>` is `disclosure`, `gateway` or `lunar_regression/py`.
- Migration overlap and manifest: `python3 -I database/experimental/stage1/migration/check_overlaps.py`; verify each `MANIFEST.txt` hash by comparing `sha256sum` of each listed file.
- Shell syntax: `bash -n <file>`. Python sanity: `python3 -I -c 'pass'`.
- Do NOT run `psql`, `pg_dump`, `pg_restore`, `docker` or any PostgreSQL execution until the native packet is separately authorized.

## 13. GitHub PR #38
- Draft, open, base `development/m2-integration-01`, head `development/m2-stage1-experimental` at `a9679d2`, 160 changed files as reported by GitHub at transfer. (PR #38 was created at `441a919` with 101 files and 11,366 additions; commits 06fd298, 82fbbbf and a9679d2 added the rest.)
- Publication authorized: experimental source and draft PR only. No main merge, no release integration.
- Update PR body before any further publication to reflect the new file groups.

## 14. Protected environment and authorization boundaries
- Acer remains under STOP (`~/.local/state/dincharya-personal/operator/STOP`, owner-private). Do not remove.
- No production access, live database or service changes, Telegram traffic, deployment, STOP removal, migration execution (0033 and later, experimental included), recovery signing, or live startup.
- Historical migrations are immutable; experimental definitions supersede only via CREATE OR REPLACE and must name what they supersede.
- Private recovery evidence, credentials, raw logs and personal database contents must never be published.
- Codex: primary implementer per the owner/PM transfer. Claude: reserve independent reviewer. A provider must not review its own diff. Claude weekly allowance is reserved for independent review of critical Codex-authored changes (restore, lock order, journal, fencing).
