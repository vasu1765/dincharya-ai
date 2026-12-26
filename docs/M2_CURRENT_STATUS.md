# M2 current status (engineering record)

Status: **M2 ENGINEERING IN PROGRESS — ACCEPTANCE PENDING.** This document records engineering state only. It grants no execution, activation, merge or release authority. Historical reports keep their original scope.

Integration branch: `development/m2-integration-01` (base `0c438414c09079b2c960d4948ff931f71d1ce56b`, the reviewed REM-01 lineage). Integrates PR #36 and PR #37 candidates by cherry-pick, with no file overlap:

| Source candidate | Source SHA | Integration SHA | Content |
| --- | --- | --- | --- |
| PR #36 `development/m2-context-safe-01` | `f9daa976f52885e33bd2f2bc287d02d176582a09` | `1956bc5` | Fail-closed clarification handling, `/abort`, clock-reply tightening, 23 fake-store tests |
| PR #37 `development/m2-reminder-02` | `b8d4a3d4831cc9a6f35823dc362f1f738e0a6484` | `796d8b3` | Duplicate reminder-offset message, 1 test |

Offline suite on the integrated tree: `PYTHONPATH=.:tests python -B -m unittest discover -s tests -p 'test_*.py'` → **715 run, OK (skipped=10)** (pinned venv, `telegram-gateway/requirements-m2g.txt` and `prototypes/panchang/requirements.txt`). The 10 skips are pre-existing.

## Unified conflict override integration (2026-12-10)

The PM accepted the unified conflict override at `ae68c7f12a45adb8ab131d7134556c89eabd4ad4` (972/972 native, 1,129
offline) and it is integrated here by fast-forward with no executable change. See
[acceptance](M2_UNIFIED_ACCEPTANCE.md) and [integration](M2_RELEASE_INTEGRATION.md).

Explicit conflict approval and disclosure are now implemented: approve, skip, dismiss, pause and resume. This supersedes the
"Conflict approval design (decision pending)" and "explicit conflict approval is missing" items below. The e0034 and e0035
migrations stay unpromoted until owner approval. The authoritative offline gate on this branch is now 871 + 86 + 172.

## Reference pins and reviewed revisions

| Item | Revision | Status |
| --- | --- | --- |
| Archived runtime reproduction pin | `101a861f22ff2a9623afc153b929567779efd3ee` | Historical; ancestor of the baseline |
| Reviewed REM-01 baseline | `0c438414c09079b2c960d4948ff931f71d1ce56b` | Integration base |
| PR #32 (REM-01 confirmation workstream, unrelated to beta REM-01) | see PR | Preserved scoped evidence |
| PR #33 reviewed | `9cb22bbdb77d42ced2605d18766063fd22a2d2a9` | Preserved operational and recovery controls |
| PR #34 reviewed | `eb0f3b9860f12d342ebb46ea47990bf36739fe5f` | Descends from `0c43841`; restore verification and signing safeguards; not integrated |
| PR #35 checkpoint | `df50f910ea6fbcf2678f4632baeb671a3756ffc8` | CHANGES REQUESTED (parked). Regression dataset preserved. Heuristic parser not integrated. DW-NLP-01 evidence |
| PR #36 | `f9daa976…` (integrated as `1956bc5`) | Engineering candidate; acceptance pending |
| PR #37 | `b8d4a3d4…` (integrated as `796d8b3`) | Engineering candidate; acceptance pending |

Retrieval: PRs #34 and #35 were retrieved by named ref from `https://github.com/vasu1765/dincharya-ai.git` and their SHAs verified. A bare SHA is refused by GitHub, so retrieve by ref and then verify. The earlier failures came from a local `origin` path, not from GitHub.

## Backlog disposition (from M2-BACKLOG-02)

Classification key: 1 accepted within documented scope · 2 implemented, awaiting integration or acceptance · 3 confirmed defect · 4 reported defect requiring reproduction · 5 optional · 6 deferred NLP (DW-NLP-01).

Full matrix: operator record `M2-BACKLOG-MATRIX-02.md` (local). Summary by category:

- **SCH:** SCH-01, SCH-02 class 5 (optional). SCH-03 class 4, reproduction pending. SCH-04 duration class 2 (native PG17 pending). SCH-05 lifecycle class 2 (modify and conflict partially tested). SCH-06 (= NLP-03) class 2, PR #36 candidate. SCH-07 class 4. SCH-08 class 2. SCH-09 class 4.
- **REM:** REM-01 class 4, reproduced at the pin as not a defect for multiple offsets; cross-recurrence consistency still to verify. REM-02 **fixed** (PR #37, class 3 corrected). REM-03 class 4, only the direct historical route reproduces; the dispatcher strips `ordinary`. REM-04 class 2. REM-05 class 4, natural advance and at-start wording not verified (mapping caveat: bot examples were tested instead). REM-06 class 5. REM-07 class 2. REM-08 class 2, **blocked** (no runtime delivery evidence).
- **PREF:** PREF-01, PREF-03, PREF-06, PREF-07 class 2 (PG17 pending). PREF-02 class 6. PREF-04, PREF-05 class 5.
- **NLP:** NLP-01, NLP-02 class 6. NLP-03 class 2. NLP-04, NLP-05 class 6 (partial Hindi/Hinglish in settings and buttons only). NLP-06, NLP-09 class 2. NLP-07, NLP-08, NLP-10 class 4.
- **PAN:** PAN-05 class 1 (historical scoped evidence). Most others class 2 (bounded algorithm and persistence evidence; real publication gated by exact approval). PAN-01, PAN-06 class 4.
- **UX, SEC, OPS:** class 2 or 4 as recorded in the matrix. OPS-01/02 (delivery, duplicate prevention) and OPS-03 to OPS-07 are NOT verified and need operational evidence.

## Known defects

| Item | Status |
| --- | --- |
| Duplicate reminder offset misreported | **Fixed** (PR #37) |
| Civil requests intercepted by stale lunar clarification (NLP-03/SCH-06) | Candidate PR #36 / integrated; acceptance pending |
| Hint trailing period rejected by `parse_followup` | In progress on this branch (regression first) |
| REM-03 `ordinary` reaching anniversary route | Reproduced only on direct route; not on supported dispatcher path |
| One-off offset failures collapse to generic reason | Accepted UX limitation; existing tests pin the reason |

## Release manifest (`docs/daily-release.sha256`)

Not regenerated on this branch. Mismatches on the integrated tree:

- `dincharya/daily_review.py`: **pre-existing.** The manifest hash equals the file at `101a861` and `a86503a`. The reviewed lineage changed it in `b7685c3` (REM-01 reminder reporting, PR #32), and the manifest was not regenerated. Provenance established; reconciliation pending.
- `dincharya/daily_live.py`, `dincharya/feedback_intent.py`, `dincharya/lunar_natural.py`: intended changes from PR #36.
- `dincharya/recurring_intent.py`: intended change from PR #37.

Regeneration is deferred until the final integrated source is fixed, since the trailing-period correction changes `feedback_intent.py` again. PR #34 also modifies the manifest, so it conflicts with any regeneration here and needs deliberate reconciliation.

## Outstanding native and operational requirements

- PostgreSQL 17 acceptance: scheduling create, modify and cancel; duration and conflicts; preferences (`preferences` runner); receipt handling; proposal reservation; stale and incorrect callbacks; replay; reminder state; restricted conversation safety (PR #36 `/abort` receipt path). **Not run.** Requires separate exact authorization; the host is protected (Acer under STOP).
- Reminder delivery and duplicate prevention (REM-08, OPS-01/02): **blocked** in the prior acceptance; needs owner-approved runtime evidence.
- Backup, restore, signing custody and operational cutover: separately protected; not authorized by this record.

## Security safeguards (static audit, HEAD `796d8b3`)

Static reading and grep only. **No tests were executed for this audit.** "Verified-offline" means the code and a named test exist. It does not mean the test ran.

- Verified-offline (code and named test located): owner authorization; private-chat constraint; unauthorized-user rejection; callback replay; single-worker lock (exercised only against real PostgreSQL); duplicate reminder prevention; STOP enforcement; backup and restore (documentation only); credential-exclusion patterns in `.gitignore`; redacted diagnostics.
- Partial: proposal expiry (the database expiry SQL was not read); approval binding to exact revision (needs PostgreSQL); restart and recovery (needs native acceptance).
- Gap to confirm: no test found for a callback from a different message being rejected. Follow-up read required.
- Signing custody and pinned keys: referenced in code (`authority_journal.py`) but nothing exercised.
- Concerns: none.
- PR #36 and PR #37 changes: no safeguard path altered. `/abort` clears only in-memory conversation state and never touches database-owned previews, rules or reminders. Non-answers fail closed with restart text.

## Scheduling lifecycle audit (read-only, HEAD `796d8b3`)

Offline suites run by the auditor, all `-s tests`: recurring 5 OK, duration 3 OK, m2_context_safe 23 OK, local_intent 9 OK, personal_recorded 9 OK, daily_review 9 OK, lunar_development 11 OK, lunar_qualification 7 OK.

Findings:
- **Preservation tests are tautological (correction to PR #36 evidence).** `tests/test_m2_context_safe.py` `make_review` uses a dict `store` that no code mutates. The tests `test_abort_clears_modify_replace_step_and_keeps_schedules` and `test_rejection_preserves_saved_schedules` therefore prove only that no `ui_decide` call happens. They do NOT prove that saved schedules are preserved. Real preservation requires PostgreSQL. Do not cite these tests as preservation evidence.
- **Explicit conflict approval is missing.** SQL `0011_duration.sql` marks a conflicting proposal "expired", so the user cannot approve over a conflict. Mandate Phase B requires explicit conflict approval. This is a scope and schema decision for the PM, not a silent fix.
- **Conflict detection is PG-only.** Constraints `beta_active_start` and `beta_active_duration`. Not verified offline.
- **Stale revision mismatch has no offline test.** SQL `ui_change_revision_v2` and `ui_decide_v2` are native-only.
- **Replay is acknowledged, not rejected.** A used callback returns "Already confirmed" with no new decision. Acceptable as fail-closed, but it is an acknowledgement, not a rejection.
- **Civil preview conflict display absent.** Only the lunar preview shows a conflict count.
- Partial or needs native: date and time validation (past one-off without `now`; civil 25:00 not directly tested), duration overlap, lunar qualification on real data (`tests/lunar_*.sql` not run), create, modify and cancel commit paths (SQL only).

Unconfirmed candidate defects (not reproduced, do not treat as confirmed):
1. `dincharya/recurring.py` `draft_spec`: a lunar rule may still produce an approvable preview when no year yields a safe occurrence. If confirmed, this breaches fail-closed qualification. Reproduce first.
2. `dincharya/recurring_intent.py` past-time check runs only when `now` is supplied.
3. `database/personal/0011_duration.sql` conflict branch expires the proposal (see above).
4. Dict-store preservation tests (see above).
5. Replace flow in `dincharya/daily_live.py` (~lines 461-487) lacks an offline test for a changed target revision.

## Panchang authority audit (read-only, HEAD `796d8b3`)

No concerns and no weakening found. Policy items verified by reading code and running offline tests in the pinned venv: Delhi-only admission (`dincharya/preferences.py`), primary/secondary source policy (`prototypes/panchang/reference_policy.py`), diagnostic and date-guard thresholds (90 s display only; 300 s date gate), sunrise guard, fail-closed qualification, convention and Adhika controls, annual recurrence qualification, duplicate identity suppression.

Kernel-gated gates, executed with the DE440s kernel at `/home/vasu1765/.local/state/dincharya-stage1-complete/de440s.bsp` (SHA-256 `c1c7feeab882263fc493a9d5a5b2ddd71b54826cdf65d8d17a76126b260a49f2`, matching the harness pin; the same file is also present in the other stage state directories):
- `tests/panchang/` `test_guarded_calendar` 6 OK, `test_recurrence` 12 OK, `test_coverage` 7 OK, `test_cycle1_sunrise` 4 OK (run with `-s tests/panchang`).
- `tests/test_historical*.py` 9 OK, 0 skipped.
- Total kernel-gated: 38 tests, OK.

Not executed:
- `tests/panchang/` has no `__init__.py`, so it is not reached by `-s tests` discovery. It must be run with `-s tests/panchang`. Treat the omission from the default suite as a discovery gap (ENG-01 family).
- PostgreSQL-dependent lunar SQL acceptance (`tests/lunar_*.sql`, `test_lunar_postgres.py`, 16 skipped) was not run.

## Lunar no-safe-occurrence defect (fixed on this branch, uncommitted at time of writing)

`dincharya/recurring.py` `draft_spec` issued an approvable `rule_preview` even when no year yielded a safe occurrence. Confirmed by reproduction through `LunarService.handle`. Fix: a lunar rule with no eligible occurrence returns `withheld` with no review handle. Regression: `tests/test_lunar_no_safe_occurrence.py` (3 tests, red before, green after). Full suite: 719 run, OK, skipped=10.

Audit of the other lunar preview flows (read-only): one-off draft, annual resume, one-off confirm and cancellation are fail-closed. The annual draft (`_annual_rule`, `dincharya/lunar_development.py`) was NOT: it issued an approvable handle without consulting the calendar. Fixed: a read-only calendar probe for the year window is made before any handle is issued, and an `Unsupported` result returns the failure with no handle. Regression: `AnnualNoSafeOccurrenceTests` in `tests/test_lunar_no_safe_occurrence.py` (red before, green after).

Contract change, disclosed for review: `tests/test_lunar_annual.py::test_year_draft_is_read_only_then_approval_has_no_projection` asserted `calendar.assert_not_called()`. That line encoded the defect. It now asserts `calendar.assert_called()`, with the read-only write-side assertions (owner, calculator, proposal) unchanged. Approval coverage is not reduced. Independent review should confirm this change.

SQL `lunar_api.approve_recurring` and the annual approval do not check for an eligible occurrence; defence-in-depth would need owner approval.

## Lunar replacement bypass (fixed on this branch, uncommitted at time of writing)

Read-only audit of lunar approval paths found one reachable application-layer bypass: `review_recurring_change` with `change="replace"` and a lunar spec issued an approvable handle without any eligibility probe. Confirm then reached `reviewed_recurring_change`. Fix: `Recurring.first_eligible` (shared with `draft_spec`) gates `change_preview`; a lunar replacement with no eligible occurrence returns `withheld` with no handle. Regression: `ReplaceNoSafeOccurrenceTests` in `tests/test_lunar_no_safe_occurrence.py`. Full suite: 736 run, OK, skipped=10.

Database-only gaps (defence-in-depth, NOT reachable through the application; any SQL change needs owner approval): `lunar_api.approve_annual_rule`, `approve_recurring`, `reviewed_recurring_change` and `propose_series` do not re-check calendar eligibility. Rule-level eligibility is enforced only in the application layer.

## PR #34 lineage integration

Reviewed PR #34 head `eb0f3b9860f12d342ebb46ea47990bf36739fe5f` merged into the integration branch with `--no-ff` (commit `48b9061`). Ancestry verified: the lineage is linear from `0c43841` through PR #33 head `689263d`, corrected `9cb22bb`, then PR #34 commits. Eight changed files, no migrations, no overlap with integration files. `docs/daily-release.sha256` is taken from the reviewed lineage and NOT regenerated; mismatches are reconciled later. Suite after merge: 734 run, OK, skipped=10.

## Authoritative offline gate (corrected)

Command: `cd <integration worktree> && DINCHARYA_PUBLIC_DE440S=<pinned kernel path> PYTHONPATH=.:tests /home/vasu1765/venvs/m2-context-safe/bin/python -B tests/run_offline_gates.py`

Runs `tests` and `tests/panchang` (which has no `__init__.py` and is otherwise omitted from discovery). Fails on zero tests in any set, on any failure or error, and on an unset kernel for kernel-gated sets.

Verified on `development/m2-integration-01`:
- Kernel set (`c1c7feea…` pin): `SET tests: Ran 736 (failures=0 errors=0 skipped=1)`; `SET tests/panchang: Ran 86 (failures=0 errors=0 skipped=0)`; `GATES: OK`.
- Kernel unset: `SET tests: Ran 736 (skipped=10)`; `SET tests/panchang: Ran 21 (errors=9 skipped=6)`; `GATES: FAILED`, exit 1. The gate fails closed rather than passing silently.
- Zero-test guard: verified against an empty directory.

The bare `unittest discover -s tests` command is no longer the authoritative gate. It omits `tests/panchang`.

## Conflict approval design (decision pending)

`docs/M2_CONFLICT_APPROVAL_DESIGN.md`. The full override needs migration-level SQL changes: a conflict lookup, an approval table, a new decision function, and a way for an approved overlap to coexist with the exclusion constraints. Tests depending on the current expire-on-conflict behaviour: `tests/duration_acceptance.sql`, `tests/lunar_verify.sql`. Not implemented. The no-migration first step (show the owner which appointment clashes) is pending.

## Trailing-period hint defect (fixed on this branch)

`dincharya/feedback_intent.py`: the printed example `... ; review.` is now `... ; review`. Regression: `tests/test_daily_feedback.py::test_printed_hint_example_parses` (red before, green after). The parser is unchanged, so option validation is preserved. Other copy of the example: `docs/DAILY_FEEDBACK_2B_CLOUD.md:128` parses.

## Independent review

Not yet requested. Claude self-review is not independent acceptance. Codex has not been invoked for M2-CONTEXT-SAFE-01, M2-REMINDER-02 or this integration. Codex usage is provisional per the policy in `CLAUDE.md`. A prior candidate (`07fdffa`) hit a subscription limit.

## Next resumable steps

1. Land the trailing-period fix with a red-then-green regression on this branch; rerun the suite (expected 716 with one new test).
2. Consolidate the read-only audits of scheduling lifecycle, Panchang authority and security safeguards into this record.
3. Verify cross-recurrence reminder consistency (REM-01) and the natural at-start wording gap (REM-05) at the pin.
4. Prepare the consolidated disposable PostgreSQL 17 acceptance plan for owner authorization.
5. Regenerate the manifest only after the final source revision is fixed and reconciled with PR #34.
6. Consolidated Claude adversarial self-review, then one Codex review cycle after offline gates pass, subject to subscription availability.

## Owner decisions outstanding

- Authorization for PostgreSQL 17 acceptance on the protected host or a separate environment.
- Choice between PR #35 and PR #36 for the restricted conversation-safety candidate: PM selected PR #36.
- Acceptance of optional items deferred here (SCH-01, SCH-02, REM-06, PREF-04, PREF-05, PAN-08).
- Operational authorizations (delivery acceptance, restore, STOP status): owner only.

## Conflict disclosure in civil preview (no migration)

Civil previews look up existing appointments for the same day through `beta.ui_agenda_v2` (read only) and name up to three clashes in the preview. If the lookup fails, the preview fails closed: no draft and no Confirm. Plain Confirm is unchanged, and the override remains a decision item (needs migration). Tests: `tests/test_conflict_disclosure.py` (3). Eight existing preview tests needed empty-agenda fixtures because their fake connection returned a bare Mock; assertions unchanged. The dispatcher fake matches the overlap lookup by its single-day parameter shape, which is fragile: a future single-day agenda call in a test would receive no rows. Full suite: 739 run, OK, skipped=10.

## Telegram journey audit (read-only findings, not yet fixed)

- `/help` omits `/abort`, `/details`, `/date`, `/settings` (all work). `feedback_intent.py` `HELP` text is stale and unreferenced.
- Unsupported Panchang/date requests get a generic reply; no offline test covers those messages.
- Stale callbacks are denied silently.
- Today/tomorrow/upcoming, `/rules`, and rejection-leaves-schedules-unchanged need native PostgreSQL 17.

## Engineering checkpoint: PM packet "Complete remaining M2 engineering"

- Conflict disclosure reviewed: half-open intervals, point events, adjacency, "N more" line for >3 clashes, advisory wording. Modification self-conflict NOT fixed (no source id in preview path). Midnight-crossing rows depend on what the database returns.
- Agenda fixture matcher replaced by exact SQL text and parameter tuple (tests/test_agenda_fixture_matcher.py).
- Settings surface tested (tests/test_preferences_settings_surface.py): change_value, en/hi/hinglish screen, four approval outcomes. Hinglish keeps Settings/Confirm/Reject in English (known limitation).
- Help surface: every routed command listed; dead HELP constant removed (no references); examples parse (tests/test_help_surface.py).
- Unsupported replies: curated Clarify/allowlisted Unsupported messages pass through; internal messages stay generic (tests/test_unsupported_replies.py).
- One existing assertion changed: tests/test_daily_review.py test_unsupported_message now asserts the exact curated guidance instead of the generic word "Please". Disclosed for review.
- Lunar defence-in-depth (SQL): deferred as hardening; conditions for independent review and native acceptance recorded in docs/M2_NATIVE_ACCEPTANCE_PLAN.md.
- Conflict approval override: decision packet in docs/M2_CONFLICT_APPROVAL_DECISION_PACKET.md; NOT authorized for implementation.
- Full suite: 766 run, OK, skipped=10.
