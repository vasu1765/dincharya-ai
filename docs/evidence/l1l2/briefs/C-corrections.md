# Package C brief — mandatory M2 corrections and integrated Level 1 regression

Implementer: Codex. Independent reviewer: Claude (not the implementer).
Worktree: /home/vasu1765/dincharya-l1l2-c (branch development/m2-l1l2-c-corrections). Edit files only there.
Offline only: do NOT commit, push, run Docker/PostgreSQL, use the network, read credentials or anything under
$HOME/.local/state, or touch production/personal paths. Never change bytes of any existing database/migrations/*.sql file.

## Inventory already done by the coordinator (canonical register 539712a, docs/governance/M2_FEEDBACK_REGISTER.md)
67 items: 36 R, 18 D (deferred, out of scope), 5 I (PAN-04/07/09/10, SCH-07: publication-gated; L1 lunar native +
Package B), 8 M (REM-08, OPS-01/02 -> Package A worker + Package D Telegram; OPS-03..07 -> Level 3 / OD-19 waiver).
PAN-13 deferred non-blocking; PAN-14/15 implemented in PR #51 (lunar native pending).
Write this inventory as docs/M2_L1_L2_REQUIREMENTS_MATRIX.md: every item -> mandatory/historical/deferred, the L1 and/or L2
case IDs that cover it (civil-functional-manifest.json, lunar-functional-manifest.json, timeshift-adhika-manifest.json,
worker manifest from A (file may not exist yet: list as "A-worker manifest (pending integration)"), telegram manifest from D
(same)), and its evidence level. No silent expansion of scope and no invented pass.

## Mandatory corrections (deterministic only, within approved M2 scope; no broad NLP, no deferred observances)
1. Calendar-keyword title routing: a civil schedule whose TITLE contains a lunar/calendar keyword (e.g. "UAT Lunar Partner",
   "Ekadashi party at 7 PM for 15 minutes") must not be routed as a lunar request when the request is otherwise a complete
   civil request. Reproduce first with a signed-dispatcher offline test (see docs/M2_PANCHANG_CLOSURE_ENGINEERING.md
   "OD-23 and final OD-20 remediation"), then fix narrowly. Genuine lunar requests must keep routing (existing tests).
2. PR #45 (origin/development/m2-weekday-dates-01, based on old b7bc839): reuse SELECTIVELY — singular weekday = one
   appointment; every/each/weekly/plural keep weekly; this/next weekday (ISO weeks, IST; elapsed "this" -> clarification);
   day after tomorrow/parso; title residue (durations/date words) -> clarification. Port by hand onto the current
   recurring_intent.py / feedback_intent.py / local_intent.py / daily_live.py; do not blind cherry-pick. Check each against
   the Gregorian recurrence extension (docs/M2_RECURRENCE_EXTENSION_ENGINEERING.md) so interval recurrence is unchanged.
3. Safe ambiguity/clarification for the above: ambiguous input clarifies, never produces a misleading preview.
4. Add civil native cases for supported Gregorian skip-invalid dates (e.g. monthly on 31st) and ordinal weekdays
   (e.g. second Tuesday) to the civil native suite as NEW cases appended to a NEW manifest version (do not edit accepted
   case definitions; keep all 20 accepted civil cases byte-compatible in behaviour). Offline-test them with the existing fakes.
5. Verify lunar lifecycle limitations explicitly against approved scope (cancel/pause/resume fence/replacement as in
   LUN-LIFECYCLE): document which are supported vs. limited; no expansion.

## Regression and release bookkeeping
- If changed dispatcher/parser files are pinned by release checksum registers or readoption tests, follow the PR #51
  precedent: update the CANDIDATE checksum register entries for changed files only; never edit historical adopted records.
- Run the full suite with `~/venvs/m2-context-safe/bin/python -B -m unittest discover -s tests` from the worktree root
  (baseline 1,244 tests, OK, 10 skips) plus focused suites; all must pass with the same 10 skips.
- Render civil and lunar plans offline if the launcher allows (`python3 -B -m tools.uat.isolated plan --plan-mode ...`),
  note the lunar fixture clock window ends 20 Dec 2026 00:00 IST and state precisely what a refresh would require.
- Write docs/evidence/l1l2/C-handoff.md: changed files, each correction with its reproducing test, new case IDs, test counts,
  plan digests, open risks. Final message: same summary.
