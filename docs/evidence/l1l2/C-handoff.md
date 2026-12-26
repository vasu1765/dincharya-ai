# Package C handoff

The template pins in this handoff are historical Package C checkpoints.
[Integration item I-1](I1-handoff.md) records the current civil and lunar
template pins on the shared 56-migration chain.

Package C is prepared in `development/m2-l1l2-c-corrections` on base `7df887243a5ef98c865fdda379331f92b9084cf1`. The [requirements matrix](../../M2_L1_L2_REQUIREMENTS_MATRIX.md) maps the 67 canonical items and PAN-13 through PAN-15 to scoped evidence. Claude's independent review and the candidate's exact native and Telegram acceptance are pending.

## Corrections and tests

| Correction | Reproduction and candidate evidence |
| --- | --- |
| Calendar words in civil titles | Ran `SignedCivilCorrectionsTests.test_calendar_keywords_inside_complete_civil_titles` before editing the parser. The signed `UAT Lunar Partner` update returned a duration clarification, `Ekadashi party` reserved no civil draft, and the `Panchang workshop` request reached the lookup path. The corrected daily dispatcher reserves an unconfirmed civil draft with the exact title, date and duration. The strengthened Panchang case uses `Panchang lookup workshop` with the calendar handler installed. `test_explicit_lunar_route_and_observance_fence_remain`, `test_beta_review` and `test_observance_policy_gate` cover genuine lunar routing, bounded beta and observance restrictions. |
| Weekdays and relative dates | `test_singular_and_explicit_weekly_forms` covers a bare singular weekday, an elapsed weekday time rolling forward, this/next ISO week and explicit weekly wording. `test_day_after_tomorrow_uses_ist_for_start_and_range` covers the IST date boundary, variable spacing and a start/end range. `test_comprehension_offline` verifies DT-011, DT-013 and DT-014 against the corrected dispatcher. The existing `test_gregorian_recurrence` suite covers interval grammar and projections. |
| Ambiguous input | `test_ambiguity_clarifies_without_preview_or_model` checks elapsed `this`, conflicting dates and recurrence wording, missing/invalid clocks, ambiguous `parso` or `परसों`, and embedded durations. `test_quoted_residue_is_preserved` checks that title words stay literal when quoted. `parso` asks for an explicit date or the unambiguous English phrase because it can point backward or forward. |
| Gregorian native additions | `CIV-GREGORIAN-SKIP-INVALID` checks four actual 31sts across short months and two offsets per occurrence. `CIV-GREGORIAN-ORDINAL-WEEKDAY` checks four second Tuesdays across calendar months and two offsets per occurrence. `test_appended_cases_match_gregorian_parser_and_independent_dates` drives both case methods against a fake proposal store and checks the expected date lists. The native methods use the existing approval and materialization oracle. `test_manifest_v2_appends_cases_after_the_accepted_twenty` verifies the original 20 definitions and the legacy worker profile. Native execution for the two new IDs is pending. |
| Lunar lifecycle | `test_lunar_lifecycle_keeps_the_fences_and_uses_a_new_rule` exercises the native oracle sequence with fakes. `LUN-LIFECYCLE` was accepted at `545f8e5` on the original source and fixtures. Its supported operations are confirmation-bound cancellation, pause, and a separately reviewed and confirmed replacement with a new rule ID. Direct `/modify` refuses in-place lunar replacement, expired rule actions leave no state changes, and lunar resume stays fenced with `lunar_resume_fenced`. `/paused` exposes resumable civil rules. These checks cover the recorded lifecycle scope. |

## Changed files

- `dincharya/recurring_intent.py`, `feedback_intent.py` and `local_intent.py` apply the selected PR #45 weekday, relative-date and clarification rules on the current parser.
- `dincharya/daily_live.py`, `daily_review.py` and `beta_preview.py` carry the daily-only calendar-title decision through signed dispatch and shared preview. The legacy bounded beta retains its calendar guard. `docs/daily-release.sha256` updates those six candidate checksums.
- `tools/uat/isolated/environment.py`, `native_functional.py` and `civil-functional-manifest-v2.json` bind the appended civil cases. The runbooks `NATIVE-FUNCTIONAL.md` and `NATIVE-LUNAR.md` record the current manifest and clock requirements.
- `tests/test_l1l2_corrections.py`, `test_uat_civil_functional.py`, `test_uat_lunar_functional.py`, `test_comprehension_offline.py` and `test_release_readoption.py` cover the corrections and evidence boundaries. The historical readoption tests verify the accepted Git snapshot against the original pinned records. The production verifier retains its exact-byte requirement.
- `AGENTS.md`, `docs/AGENT_CONTEXT.md`, `docs/ACTIVE_TASKS.md`, `docs/HANDOFF.md`, `docs/ROADMAP.md`, the requirements matrix and this handoff record the checkpoint.

The 20-case civil manifest, 13-case lunar manifest, lunar fixture bytes, historical owner records and all existing migration files match the base. The native civil plan applies 55 schema migrations and two upgrade fixture SQL inputs. The native lunar plan applies the same 55 schema migrations followed by e0037. The integrated same-schema acceptance requirement remains open.

## Offline verification and plans

- 233 focused tests passed. Full discovery found 1,266 tests. The sandbox-compatible run executed 1,247 tests with 1,237 passes and the original 10 public-input skips. A further 11 mocked SDK tests passed separately. Seven local TCP/TLS tests could not run here, and `test_lunar_application.GatewaySDKTests.test_separate_commands_not_freeform_identity_text` timed out when exercised separately. The exact full command stalled during asyncio cleanup. The sandbox returned `EPERM` on local socket operations, and the execution tool rejected the loopback-only rerun approval request. The full 1,266-test result with exactly 10 skips remains open. The brief's 1,244 baseline pre-dates the 13 Package B tests on this worktree. Package C adds nine tests.
- All 327 candidate checksums matched, including the six changed entries. The accepted snapshot still passed the 72-artifact and 29-adopted-migration verification.

| Profile | Cases | Offline template SHA-256 | Case manifest SHA-256 |
| --- | ---: | --- | --- |
| `civil-functional` | 22 | `778d94ef723d04de72e4c123e3c2b6bb4fe4753a2edb1cd38dce15a4fcd3fb78` | `0ea17d266e32350a3686800d631a07e4462a00c5d8593096f70805b0e7114e27` |
| `lunar-functional` | 13 | `051501c48877879f94c74eb62b8d27874315f0622deee4decaa77f317a14bac0` | `1012b789332ec0311c841e815302dd1aab635efdf6adecc92636a5dba9ab2c55` |

Both templates rendered with `python3 -B -m tools.uat.isolated plan --plan-mode <profile>`. The lunar fixture index is `4626fefc80bb54136dd4f5c08ea29f3b68268e1b47f20029f636c9a5ad63f3a7`, and its independent review-pins digest is `46f647f5ad67c9f2b1e5bc3524bc31fbe8c0f1db2c98a14c251d519c93d19173`. The worktree is uncommitted, so approval digests for the integrated commit are pending.

## Remaining gates

- The lunar fixture allows disposable PostgreSQL clock dates from **12 December 2026 00:00 IST through 20 December 2026 00:00 IST, exclusive**. At expiry, select a successor window in which the required positive dates are still future at their scheduled times. Regenerate or qualify any changed incident, forecast, annual and negative profiles from the pinned public inputs. Reconcile expected selected, repeated, skipped and guarded dates, pair/common coverage, replay cutoffs, and future conflict-partner and lifecycle dates in `lunar_fixture.py` and `native_lunar.py`. Re-run fixture preparation and all affected offline checks. Independently review the replacement expectations and any changed inventory, guard and overlap qualification pins. Adopt the reviewed index and pins, then render the plans at the new exact revision and obtain fresh OD-09 authorization. Preserve the original 27-file fixture and its receipts as historical evidence. [Lunar runbook](../../../tools/uat/isolated/NATIVE-LUNAR.md)
- The Package A and D case IDs await integration. Package B has an offline time-shift design and manifest. Positive in-horizon Adhika, worker recovery/delivery, actual publication/CP6, Level 2 dedicated Telegram and Level 3 remain independently gated. This package contains offline engineering evidence.

## Cycle 1

| Review item | Correction and regression evidence |
| --- | --- |
| C-1 | The accepted-snapshot tests still verify the historical adoption and its 29 migrations. The [pending candidate delta](candidate-readoption-delta.json) pins the exact working-tree differences across all 72 reviewed artifacts. Two of the six original Package C source changes are in that inventory, `dincharya/beta_preview.py` and `dincharya/recurring_intent.py`. `test_working_tree_matches_the_pinned_delta` compares both hashes for every changed path. `test_unlisted_change_or_listed_hash_mismatch_fails` mutates an unlisted artifact and a listed artifact in a disposable copy and proves both changes fail verification. **Owner re-adoption of this delta is required before release.** |
| C-2 | Ambiguous interval wording asks for clarification. The signed tests `test_ambiguous_intervals_do_not_become_one_offs` and `test_supported_gregorian_intervals_still_reach_the_extension` verify both the guard and the supported fortnightly and explicit two-week rules. |
| C-3 | Tradition-specific observance requests remain fenced even with a literal civil date. `test_tradition_specific_observance_is_fenced_for_literal_dates` verifies Smarta and Vaishnava requests, including diacritic, Hindi and quoted forms, issue no draft. |
| C-4 | The [requirements matrix](../../M2_L1_L2_REQUIREMENTS_MATRIX.md#owner-decision-pending) records the owner decision on festival-named yearly civil rules. `test_festival_named_gregorian_yearly_rule_preserves_existing_behavior` verifies the current fixed Gregorian date behavior. |
| C-5 | Duration residue requires a number or number word. `test_duration_residue_requires_a_quantity` accepts “Office hours” and “Board minutes review” and checks clarification for embedded quantities. |
| C-6 | Relative ranges consume the date introducer. `test_relative_range_keeps_the_title_and_rejects_an_extra_on` verifies the expected title and duration, clarification for an extra unquoted “on,” and preservation of quoted titles. |
| C-7 | SCH-05 now marks `CIV-GREGORIAN-SKIP-INVALID` and `CIV-GREGORIAN-ORDINAL-WEEKDAY` as candidate E2. `test_sch05_distinguishes_candidate_cases_from_historical_evidence` verifies that annotation and the historical E3 grade. |

Changed source is `dincharya/feedback_intent.py`, `dincharya/lunar_natural.py`
and `dincharya/recurring_intent.py`. The cycle updated their candidate checksums,
added the delta and its test, expanded the signed regressions, and updated the
requirements matrix and handoff notes.

All 150 focused tests and all 327 candidate checksum entries passed. The full
suite with `~/venvs/m2-context-safe/bin/python -B -m unittest discover -s tests`
discovered 1,275 tests. The run stalled in async SDK cleanup and hit the timeout.
Running the 1,263 tests outside the SDK classes produced 1,246 passes, 10
public-input skips and seven sandbox socket errors. All 12 mocked SDK tests
passed in separate runs with retries for intermittent teardown stalls.
Automatic approval rejected the full rerun in a disposable loopback-only
network namespace. The full-suite gate remains open.

The offline plans reproduced both sets of digests.

| Profile | Cases | Template SHA-256 | Manifest SHA-256 |
| --- | ---: | --- | --- |
| Civil | 22 | `778d94ef723d04de72e4c123e3c2b6bb4fe4753a2edb1cd38dce15a4fcd3fb78` | `0ea17d266e32350a3686800d631a07e4462a00c5d8593096f70805b0e7114e27` |
| Lunar | 13 | `051501c48877879f94c74eb62b8d27874315f0622deee4decaa77f317a14bac0` | `1012b789332ec0311c841e815302dd1aab635efdf6adecc92636a5dba9ab2c55` |

The lunar fixture window ends 20 December 2026 at 00:00 IST. A successor
window requires requalifying affected fixture
expectations, independent review of changed pins, and fresh OD-09 authorization
for the exact revision as detailed under [Remaining gates](#remaining-gates).
C-8 remains open for integration.

## Cycle 2

- **C-5.** The signed civil parser asks for duration clarification when an unquoted title contains phrases such as “an hour,” “half hour,” “an hour long,” “quarter hour,” or “a couple of hours.” The signed regression also verifies that “Office hours” and “Board minutes review” are accepted as titles.
- **C-3.** The shared observance fence recognizes Vaishnavas, Vaishnavism, Smartas and Smarthas. Signed requests with a literal civil date issue a clarification and reserve neither a civil nor a lunar draft. The same test accepts “smartphone” and “smartwatch” in civil titles.
- **Package A.** The Cycle 2 handoff now records the commit at `b861b72`.
- **Candidate pins.** The 327-entry checksum list pins both changed parsers. The strict 72-artifact re-adoption delta still contains `beta_preview.py` and `recurring_intent.py`. This cycle updates only the `recurring_intent.py` row and the delta’s pinned digest. The grant request should identify `feedback_intent.py`, `lunar_natural.py`, `daily_live.py` and `daily_review.py` as covered by the 327-entry checksum list, with `docs/daily-release.sha256` binding that list. Owner re-adoption remains pending.

All 23 focused tests and 327 candidate checksums passed on integrated head
`31a89b7` with the working-tree fixes. Full discovery with
`~/venvs/m2-context-safe/bin/python` stalled in asyncio teardown. A diagnostic
rerun bounded the asyncio selector wait and reached all 1,303 tests, with
1,286 passes, 10 public-input skips and seven local socket errors from the
sandbox. A clean full-suite result remains pending. The batch is in the working
tree.
