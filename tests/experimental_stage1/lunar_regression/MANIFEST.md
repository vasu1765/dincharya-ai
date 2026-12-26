# Stage 1 lunar regression manifest

EXPERIMENTAL. Native SQL is NOT EXECUTED (needs explicit authorization, a disposable PG17 candidate with migrations
0001..0033 plus `database/experimental/stage1/planner/e0034_shared_enumerator.sql`). Python tests are offline and are run.

Run the Python half (no database, no network):

    cd /home/vasu1765/dincharya-stage1-exp && PYTHONPATH=.:tests /home/vasu1765/venvs/m2-context-safe/bin/python -B -m unittest discover -s tests/experimental_stage1/lunar_regression/py -t . -p 'test_*.py'

Run the SQL half (only when authorized): `psql -X -v ON_ERROR_STOP=1 -f run_lunar_regression.sql` from this directory
(one transaction, always ROLLBACK; labels in `sql/EXPECTED_LABELS.txt`, 121 scenario labels plus the final S99 label).
`py/test_sql_manifest.py` checks the SQL files for internal consistency only (labels, headers, include order, balance);
there is no SQL parser available, so syntax and behaviour of the SQL are unproven until it is run on PostgreSQL.
Regenerate headers and `EXPECTED_LABELS.txt` after editing SQL: `PYTHONPATH=.:tests python -B -m tests.experimental_stage1.lunar_regression.py.sql_labels --write`.

## Regression summary

| # | Regression | Layer | Files | Native-only | MISSING |
|---|------------|-------|-------|-------------|---------|
| 1 | Calendar qualification gate (P2001, `lunar_rule_allowed`) | SQL | `sql/10_qualification_gate.sql` | yes | gateway lookup/draft behaviour (see below) |
| 2 | Sunrise guard | Python computes it; SQL only stores it | `py/test_sunrise_guard.py`, `sql/20_sunrise_guard.sql` | SQL part yes | none for the guard; no DB test of the astronomy by design |
| 3 | Generic re-enable fencing | SQL | `sql/30_generic_reenable_fence.sql` | yes | stamp/grant model (none exists for lunar), real withdrawal function |
| 4 | Batch-atomic paired rollback (0015) | SQL | `sql/40_paired_atomicity.sql` | yes | none |
| 5 | Legacy monthly/annual recurrence unchanged | SQL | `sql/50_legacy_recurrence.sql` | yes | calendar-window dependence (see below) |
| 6 | Fail-closed withholding | Python (service) | `py/test_fail_closed.py` | no | SQL layer by design: PostgreSQL never sees a withheld request |
| 7 | Duplicate suppression | SQL | `sql/60_duplicate_suppression.sql` | yes | concurrent sessions (existing native tests) |
| 8 | Authority boundaries | Python (gateway) | `py/test_authority_boundaries.py` | no | SQL owner pin of `ui_*` (gateway-only, existing native tests) |

## MISSING rows

| Regression | Missing item | Reason |
|------------|--------------|--------|
| 1 | Behavioural test of `ui_matching_lunar_profiles`, `ui_draft_generic_lunar`, `ui_draft_lunar_pair` filtering | These need a gateway session with the advisory-lock handshake (`personal_gateway`); asserted structurally on the installed function text (QG-28..QG-30). Existing `tests/lunar_acceptance.sql` / `lunar_qualification_acceptance.sql` cover the drafts. |
| 1 | Earning the `qualified` scope (reviewer grant, publisher, journal intent) | Out of scope; existing `tests/lunar_qualification_acceptance.sql` and `tests/test_lunar_qualification.py`. Fixtures set the scope through the real 0017 trigger. |
| 1 | Behavioural worker `claim()` and journal reminder body filtering | Need the `personal_worker` runtime identity and a due slot; asserted structurally (QG-26, QG-27). |
| 3 | Stamp/grant model for generic lunar re-enable | None exists: the journal override stream refuses lunar proposals (P2105) and only covers civil occurrences. The 0012 fence is the control and is tested. |
| 3 | Real withdrawal (`journal_withdraw_lunar` -> `withdraw_lunar_unbound`) | Needs an attested journal intent; its effects are fixture-simulated (RF-13..RF-19, PA-18..PA-21). |
| 5 | Monthly Dashami calendar data is fixed to 2027-01-01..2028-12-31 | LR-01 fails with a clear label when the run date leaves no future calendar day inside the 400-day horizon; that is a fixture-window failure, not a regression. |
| 6 | SQL test | Fail-closed withholding is a service decision; an SQL test would exercise only a mock. Storage counterparts: SG-05, SG-08, PA-16, PA-17. |
| 7 | Two-session concurrent projection | Existing `tests/lunar_verify.sql` and `tests/lunar_members_concurrent.sql`. |
| 8 | SQL-level owner pin of `ui_*` functions | Gateway-only (`personal_gateway` role, actor check); not duplicated; Python asserts the gateway and runtime owner pin. |

Safeguards judged calendar-only: the sunrise computation and 300 s date guard (Python). Gateway-only: owner/bot
approval boundaries (Python, real python-telegram-bot SDK over a simulated wire). Application-only: fail-closed
withholding (Python). None of these has an artificial database test.

## Python tests (run now)

| Regression | Layer | File | Test | Native-only |
|---|---|---|---|---|
| 2 Sunrise guard | Python (calendar) | `py/test_sunrise_guard.py` | `test_SG_PY_10_control_unmodified_bundle_is_accepted` | no |
| 2 Sunrise guard | Python (calendar) | `py/test_sunrise_guard.py` | `test_SG_PY_11_margin_equal_to_guard_is_rejected` | no |
| 2 Sunrise guard | Python (calendar) | `py/test_sunrise_guard.py` | `test_SG_PY_12_margin_one_second_above_guard_is_accepted` | no |
| 2 Sunrise guard | Python (calendar) | `py/test_sunrise_guard.py` | `test_SG_PY_13_margin_upper_bound_inclusive_and_one_above_rejected` | no |
| 2 Sunrise guard | Python (calendar) | `py/test_sunrise_guard.py` | `test_SG_PY_14_non_integer_or_missing_margin_on_selected_date_is_rejected` | no |
| 2 Sunrise guard | Python (calendar) | `py/test_sunrise_guard.py` | `test_SG_PY_15_withheld_disposition_cannot_carry_a_selected_date_or_margin` | no |
| 2 Sunrise guard | Python (calendar) | `py/test_sunrise_guard.py` | `test_SG_PY_16_guard_seconds_pin_is_exactly_300_in_python_and_in_the_sql_admission_text` | no |
| 2 Sunrise guard | Python (calendar) | `py/test_sunrise_guard.py` | `test_SG_PY_20_boundary_300_seconds_before_sunrise_withholds_the_date` | no |
| 2 Sunrise guard | Python (calendar) | `py/test_sunrise_guard.py` | `test_SG_PY_21_boundary_301_seconds_before_sunrise_selects_the_sunrise_date` | no |
| 2 Sunrise guard | Python (calendar) | `py/test_sunrise_guard.py` | `test_SG_PY_22_boundary_300_seconds_after_sunrise_withholds_the_date` | no |
| 2 Sunrise guard | Python (calendar) | `py/test_sunrise_guard.py` | `test_SG_PY_23_boundary_301_seconds_after_sunrise_selects_the_sunrise_date` | no |
| 2 Sunrise guard | Python (calendar) | `py/test_sunrise_guard.py` | `test_SG_PY_24_uncertain_boundary_never_substitutes_another_sunrise_date` | no |
| 2 Sunrise guard | Python (calendar) | `py/test_sunrise_guard.py` | `test_SG_PY_25_guard_constant_is_the_value_the_sql_layer_pins` | no |
| 6 Fail-closed withholding | Python (service) | `py/test_fail_closed.py` | `test_FC_01_positive_control_available_calendar_issues_a_preview` | no |
| 6 Fail-closed withholding | Python (service) | `py/test_fail_closed.py` | `test_FC_02_unavailable_calendar_withholds_preview_and_nothing_can_be_approved` | no |
| 6 Fail-closed withholding | Python (service) | `py/test_fail_closed.py` | `test_FC_03_missing_sunrise_value_is_never_approved` | no |
| 6 Fail-closed withholding | Python (service) | `py/test_fail_closed.py` | `test_FC_04_unstable_sunrise_between_two_evaluations_is_withheld` | no |
| 6 Fail-closed withholding | Python (service) | `py/test_fail_closed.py` | `test_FC_05_calendar_lost_between_preview_and_approval_withholds_the_approval` | no |
| 6 Fail-closed withholding | Python (service) | `py/test_fail_closed.py` | `test_FC_06_changed_sunrise_margin_between_preview_and_approval_withholds` | no |
| 6 Fail-closed withholding | Python (service) | `py/test_fail_closed.py` | `test_FC_07_selected_date_already_past_is_withheld` | no |
| 6 Fail-closed withholding | Python (service) | `py/test_fail_closed.py` | `test_FC_08_annual_rule_without_a_qualified_calendar_candidate_is_withheld` | no |
| 6 Fail-closed withholding | Python (service) | `py/test_fail_closed.py` | `test_FC_09_disabled_service_never_reaches_storage_or_calendar` | no |
| 6 Fail-closed withholding | Python (service) | `py/test_fail_closed.py` | `test_FC_10_withheld_request_stays_withheld_after_the_calendar_recovers` | no |
| 8 Authority boundaries | Python (gateway) | `py/test_authority_boundaries.py` | `test_AB_10_worker_tick_key_cannot_approve_any_decision_operation` | no |
| 8 Authority boundaries | Python (gateway) | `py/test_authority_boundaries.py` | `test_AB_11_unsigned_forged_and_stale_envelopes_cannot_approve` | no |
| 8 Authority boundaries | Python (gateway) | `py/test_authority_boundaries.py` | `test_AB_12_body_identity_fields_never_become_authority` | no |
| 8 Authority boundaries | Python (gateway) | `py/test_authority_boundaries.py` | `test_AB_13_review_token_from_another_key_or_tampered_is_unreadable` | no |
| 8 Authority boundaries | Python (gateway) | `py/test_authority_boundaries.py` | `test_AB_14_distinct_strong_keys_are_required` | no |
| 8 Authority boundaries | Python (gateway) | `py/test_authority_boundaries.py` | `test_AB_20_unknown_foreign_or_malformed_handle_cannot_approve` | no |
| 8 Authority boundaries | Python (gateway) | `py/test_authority_boundaries.py` | `test_AB_21_approve_after_cancel_is_refused_and_cancel_after_approve_is_refused` | no |
| 8 Authority boundaries | Python (gateway) | `py/test_authority_boundaries.py` | `test_AB_22_extra_fields_in_an_approval_command_are_refused` | no |
| 8 Authority boundaries | Python (gateway) | `py/test_authority_boundaries.py` | `test_AB_23_development_mode_refuses_the_acceptance_only_operations` | no |
| 8 Authority boundaries | Python (gateway) | `py/test_authority_boundaries.py` | `test_AB_30_gateway_owner_differing_from_database_owner_is_rejected` | no |
| 8 Authority boundaries | Python (gateway) | `py/test_authority_boundaries.py` | `test_AB_31_malformed_owner_or_shared_database_login_is_rejected_before_connecting` | no |
| 8 Authority boundaries | Python (gateway) | `py/test_authority_boundaries.py` | `test_AB_32_test_bot_pin_rejects_wrong_owner_wrong_token_and_bad_types` | no |
| 8 Authority boundaries | Python (gateway) | `py/test_authority_boundaries.py` | `test_AB_33_live_delivery_needs_explicit_approval_even_for_the_owner` | no |
| 8 Authority boundaries | Python (gateway) | `py/test_authority_boundaries.py` | `test_AB_40_only_the_owner_in_the_owner_private_chat_can_press_confirm` | no |
| 8 Authority boundaries | Python (gateway) | `py/test_authority_boundaries.py` | `test_AB_41_malformed_callback_data_never_reaches_the_service` | no |
| 8 Authority boundaries | Python (gateway) | `py/test_authority_boundaries.py` | `test_AB_42_non_owner_preview_commands_never_reach_the_service` | no |
| 8 Authority boundaries | Python (gateway) | `py/test_authority_boundaries.py` | `test_AB_50_non_owner_bot_group_and_edited_approvals_are_ignored` | no |

## SQL labels (native, NOT EXECUTED)

| Regression | Layer | File | Label | Expected SQLSTATE | Native-only |
|---|---|---|---|---|---|
| 1 Calendar qualification gate | SQL | `sql/10_qualification_gate.sql` | `QG-01-scope-is-bound-by-the-0017-trigger-from-the-artifact` | - | yes |
| 1 Calendar qualification gate | SQL | `sql/10_qualification_gate.sql` | `QG-02-throwaway-actor-has-no-test-authority-membership` | - | yes |
| 1 Calendar qualification gate | SQL | `sql/10_qualification_gate.sql` | `QG-03-actor-is-not-a-test-authority` | - | yes |
| 1 Calendar qualification gate | SQL | `sql/10_qualification_gate.sql` | `QG-04-non-authority-synthetic-profile-not-allowed` | - | yes |
| 1 Calendar qualification gate | SQL | `sql/10_qualification_gate.sql` | `QG-05-non-authority-qualified-profile-allowed` | - | yes |
| 1 Calendar qualification gate | SQL | `sql/10_qualification_gate.sql` | `QG-06-rule-allowed-false-for-a-synthetic-rule` | - | yes |
| 1 Calendar qualification gate | SQL | `sql/10_qualification_gate.sql` | `QG-07-rule-allowed-true-for-a-qualified-rule` | - | yes |
| 1 Calendar qualification gate | SQL | `sql/10_qualification_gate.sql` | `QG-08-rule-allowed-false-when-one-pair-member-is-synthetic` | - | yes |
| 1 Calendar qualification gate | SQL | `sql/10_qualification_gate.sql` | `QG-09-rule-allowed-true-when-both-pair-members-are-qualified` | - | yes |
| 1 Calendar qualification gate | SQL | `sql/10_qualification_gate.sql` | `QG-10-strict-synthetic-rule-without-authority-rejected-P2001` | P2001 | yes |
| 1 Calendar qualification gate | SQL | `sql/10_qualification_gate.sql` | `QG-11-strict-rejection-wrote-no-occurrence-slot-or-binding` | - | yes |
| 1 Calendar qualification gate | SQL | `sql/10_qualification_gate.sql` | `QG-12-strict-mixed-pair-without-authority-rejected-P2001` | P2001 | yes |
| 1 Calendar qualification gate | SQL | `sql/10_qualification_gate.sql` | `QG-13-mixed-pair-rejection-wrote-nothing-for-either-member` | - | yes |
| 1 Calendar qualification gate | SQL | `sql/10_qualification_gate.sql` | `QG-14-strict-qualified-rule-without-authority-accepted` | - | yes |
| 1 Calendar qualification gate | SQL | `sql/10_qualification_gate.sql` | `QG-15-qualified-rule-wrote-its-first-occurrence-and-both-reminders` | - | yes |
| 1 Calendar qualification gate | SQL | `sql/10_qualification_gate.sql` | `QG-16-strict-fully-qualified-pair-without-authority-accepted` | - | yes |
| 1 Calendar qualification gate | SQL | `sql/10_qualification_gate.sql` | `QG-17-qualified-pair-wrote-one-occurrence-per-member` | - | yes |
| 1 Calendar qualification gate | SQL | `sql/10_qualification_gate.sql` | `QG-18-explicit-test-authority-session-is-recognised` | - | yes |
| 1 Calendar qualification gate | SQL | `sql/10_qualification_gate.sql` | `QG-19-rule-allowed-true-for-synthetic-rule-under-test-authority` | - | yes |
| 1 Calendar qualification gate | SQL | `sql/10_qualification_gate.sql` | `QG-20-strict-synthetic-rule-under-test-authority-accepted` | - | yes |
| 1 Calendar qualification gate | SQL | `sql/10_qualification_gate.sql` | `QG-21-synthetic-rule-wrote-first-occurrence-and-pending-reminders-under-test-authority` | - | yes |
| 1 Calendar qualification gate | SQL | `sql/10_qualification_gate.sql` | `QG-22-rolling-synthetic-rule-without-authority-does-not-raise` | - | yes |
| 1 Calendar qualification gate | SQL | `sql/10_qualification_gate.sql` | `QG-23-rolling-without-authority-cancelled-pending-reminders-and-disabled-future-occurrence` | - | yes |
| 1 Calendar qualification gate | SQL | `sql/10_qualification_gate.sql` | `QG-24-rolling-without-authority-created-no-new-occurrence` | - | yes |
| 1 Calendar qualification gate | SQL | `sql/10_qualification_gate.sql` | `QG-25-disabled-synthetic-occurrence-cannot-be-re-enabled-P0001` | P0001 | yes |
| 1 Calendar qualification gate | SQL | `sql/10_qualification_gate.sql` | `QG-26-worker-claim-filters-slots-by-lunar-rule-allowed` | - | yes |
| 1 Calendar qualification gate | SQL | `sql/10_qualification_gate.sql` | `QG-27-journal-reminder-body-filters-by-lunar-rule-allowed` | - | yes |
| 1 Calendar qualification gate | SQL | `sql/10_qualification_gate.sql` | `QG-28-profile-lookup-filters-by-lunar-profile-allowed` | - | yes |
| 1 Calendar qualification gate | SQL | `sql/10_qualification_gate.sql` | `QG-29-generic-draft-refuses-disallowed-profile-and-rule-members` | - | yes |
| 1 Calendar qualification gate | SQL | `sql/10_qualification_gate.sql` | `QG-30-pair-draft-refuses-disallowed-rule-members` | - | yes |
| 2 Sunrise guard (storage side) | SQL | `sql/20_sunrise_guard.sql` | `SG-01-selected-margin-equal-to-guard-300-rejected-23514` | 23514 | yes |
| 2 Sunrise guard (storage side) | SQL | `sql/20_sunrise_guard.sql` | `SG-02-selected-margin-301-accepted` | - | yes |
| 2 Sunrise guard (storage side) | SQL | `sql/20_sunrise_guard.sql` | `SG-03-selected-margin-172800-accepted` | - | yes |
| 2 Sunrise guard (storage side) | SQL | `sql/20_sunrise_guard.sql` | `SG-04-selected-margin-172801-rejected-23514` | 23514 | yes |
| 2 Sunrise guard (storage side) | SQL | `sql/20_sunrise_guard.sql` | `SG-05-selected-without-margin-rejected-23514` | 23514 | yes |
| 2 Sunrise guard (storage side) | SQL | `sql/20_sunrise_guard.sql` | `SG-06-guarded-disposition-cannot-carry-a-selected-day-23514` | 23514 | yes |
| 2 Sunrise guard (storage side) | SQL | `sql/20_sunrise_guard.sql` | `SG-07-guarded-disposition-cannot-carry-a-margin-23514` | 23514 | yes |
| 2 Sunrise guard (storage side) | SQL | `sql/20_sunrise_guard.sql` | `SG-08-guarded-disposition-without-day-or-margin-accepted` | - | yes |
| 2 Sunrise guard (storage side) | SQL | `sql/20_sunrise_guard.sql` | `SG-09-selected-day-must-equal-the-anchor-23514` | 23514 | yes |
| 2 Sunrise guard (storage side) | SQL | `sql/20_sunrise_guard.sql` | `SG-10-unknown-disposition-rejected-23514` | 23514 | yes |
| 2 Sunrise guard (storage side) | SQL | `sql/20_sunrise_guard.sql` | `SG-11-only-the-three-valid-rows-were-stored` | - | yes |
| 2 Sunrise guard (storage side) | SQL | `sql/20_sunrise_guard.sql` | `SG-12-admission-accepts-the-reviewed-guard-pins` | - | yes |
| 2 Sunrise guard (storage side) | SQL | `sql/20_sunrise_guard.sql` | `SG-13-admitted-profile-keeps-its-selected-margin-and-synthetic-scope` | - | yes |
| 2 Sunrise guard (storage side) | SQL | `sql/20_sunrise_guard.sql` | `SG-14-admission-rejects-guard-seconds-299-P0001` | P0001 | yes |
| 2 Sunrise guard (storage side) | SQL | `sql/20_sunrise_guard.sql` | `SG-15-admission-rejects-margin-equal-to-guard-300-23514` | 23514 | yes |
| 2 Sunrise guard (storage side) | SQL | `sql/20_sunrise_guard.sql` | `SG-16-admission-rejects-margin-172801-23514` | 23514 | yes |
| 2 Sunrise guard (storage side) | SQL | `sql/20_sunrise_guard.sql` | `SG-17-rejected-admissions-left-no-profile-and-no-forecast` | - | yes |
| 3 Generic re-enable fencing | SQL | `sql/30_generic_reenable_fence.sql` | `RF-01-fence-trigger-installed-enabled-before-update-of-enabled` | - | yes |
| 3 Generic re-enable fencing | SQL | `sql/30_generic_reenable_fence.sql` | `RF-02-generic-projection-created-two-enabled-occurrences` | - | yes |
| 3 Generic re-enable fencing | SQL | `sql/30_generic_reenable_fence.sql` | `RF-03-disabling-a-generic-occurrence-is-allowed` | - | yes |
| 3 Generic re-enable fencing | SQL | `sql/30_generic_reenable_fence.sql` | `RF-04-re-enabling-a-generic-occurrence-is-rejected-P0001` | P0001 | yes |
| 3 Generic re-enable fencing | SQL | `sql/30_generic_reenable_fence.sql` | `RF-05-rejected-re-enable-left-the-row-disabled` | - | yes |
| 3 Generic re-enable fencing | SQL | `sql/30_generic_reenable_fence.sql` | `RF-06-bulk-re-enable-of-the-rule-is-rejected-P0001` | P0001 | yes |
| 3 Generic re-enable fencing | SQL | `sql/30_generic_reenable_fence.sql` | `RF-07-enabled-to-enabled-update-is-not-a-transition-and-is-allowed` | - | yes |
| 3 Generic re-enable fencing | SQL | `sql/30_generic_reenable_fence.sql` | `RF-08-rolling-projection-neither-recreates-nor-re-enables-the-disabled-identity` | - | yes |
| 3 Generic re-enable fencing | SQL | `sql/30_generic_reenable_fence.sql` | `RF-09-paired-projection-created-one-enabled-occurrence-per-member` | - | yes |
| 3 Generic re-enable fencing | SQL | `sql/30_generic_reenable_fence.sql` | `RF-10-re-enabling-a-paired-member-occurrence-is-rejected-P0001` | P0001 | yes |
| 3 Generic re-enable fencing | SQL | `sql/30_generic_reenable_fence.sql` | `RF-11-control-civil-occurrence-re-enable-is-not-fenced` | - | yes |
| 3 Generic re-enable fencing | SQL | `sql/30_generic_reenable_fence.sql` | `RF-12-control-civil-occurrence-is-enabled-again` | - | yes |
| 3 Generic re-enable fencing | SQL | `sql/30_generic_reenable_fence.sql` | `RF-13-before-withdrawal-two-enabled-occurrences-and-four-pending-reminders` | - | yes |
| 3 Generic re-enable fencing | SQL | `sql/30_generic_reenable_fence.sql` | `RF-14-withdrawal-effects-disabled-every-future-occurrence-and-cancelled-its-reminders` | - | yes |
| 3 Generic re-enable fencing | SQL | `sql/30_generic_reenable_fence.sql` | `RF-15-re-enabling-after-withdrawal-is-rejected-P0001` | P0001 | yes |
| 3 Generic re-enable fencing | SQL | `sql/30_generic_reenable_fence.sql` | `RF-16-rolling-projection-after-withdrawal-writes-and-enables-nothing` | - | yes |
| 3 Generic re-enable fencing | SQL | `sql/30_generic_reenable_fence.sql` | `RF-17-strict-projection-after-withdrawal-is-rejected-P2001` | P2001 | yes |
| 3 Generic re-enable fencing | SQL | `sql/30_generic_reenable_fence.sql` | `RF-18-withdrawal-marker-cannot-be-deleted-P0001` | P0001 | yes |
| 3 Generic re-enable fencing | SQL | `sql/30_generic_reenable_fence.sql` | `RF-19-withdrawal-marker-survived-the-attempt` | - | yes |
| 4 Batch-atomic paired rollback | SQL | `sql/40_paired_atomicity.sql` | `PA-01-control-strict-pair-writes-both-members-with-their-reminders` | - | yes |
| 4 Batch-atomic paired rollback | SQL | `sql/40_paired_atomicity.sql` | `PA-02-control-each-member-profile-is-bound-to-exactly-one-occurrence` | - | yes |
| 4 Batch-atomic paired rollback | SQL | `sql/40_paired_atomicity.sql` | `PA-03-strict-pair-with-second-member-start-taken-is-rejected-23505` | 23505 | yes |
| 4 Batch-atomic paired rollback | SQL | `sql/40_paired_atomicity.sql` | `PA-04-neither-member-occurrence-was-written` | - | yes |
| 4 Batch-atomic paired rollback | SQL | `sql/40_paired_atomicity.sql` | `PA-05-no-member-binding-and-no-reminder-slot-was-written` | - | yes |
| 4 Batch-atomic paired rollback | SQL | `sql/40_paired_atomicity.sql` | `PA-06-partner-schedule-and-reminders-unchanged` | - | yes |
| 4 Batch-atomic paired rollback | SQL | `sql/40_paired_atomicity.sql` | `PA-07-whole-schema-state-byte-identical-after-the-failure` | - | yes |
| 4 Batch-atomic paired rollback | SQL | `sql/40_paired_atomicity.sql` | `PA-08-strict-pair-with-second-member-duration-overlap-is-rejected-23P01` | 23P01 | yes |
| 4 Batch-atomic paired rollback | SQL | `sql/40_paired_atomicity.sql` | `PA-09-neither-member-written-after-the-duration-overlap` | - | yes |
| 4 Batch-atomic paired rollback | SQL | `sql/40_paired_atomicity.sql` | `PA-10-rolling-pair-conflict-does-not-raise` | - | yes |
| 4 Batch-atomic paired rollback | SQL | `sql/40_paired_atomicity.sql` | `PA-11-rolling-conflict-withheld-the-whole-batch-neither-member-written` | - | yes |
| 4 Batch-atomic paired rollback | SQL | `sql/40_paired_atomicity.sql` | `PA-12-sticky-conflict-marker-recorded-exactly-once` | - | yes |
| 4 Batch-atomic paired rollback | SQL | `sql/40_paired_atomicity.sql` | `PA-13-rolling-rerun-stays-withheld-by-the-marker` | - | yes |
| 4 Batch-atomic paired rollback | SQL | `sql/40_paired_atomicity.sql` | `PA-14-rolling-rerun-wrote-nothing-and-kept-the-marker` | - | yes |
| 4 Batch-atomic paired rollback | SQL | `sql/40_paired_atomicity.sql` | `PA-15-strict-projection-after-the-marker-is-rejected-P2001` | P2001 | yes |
| 4 Batch-atomic paired rollback | SQL | `sql/40_paired_atomicity.sql` | `PA-16-strict-pair-with-an-expired-member-is-rejected-P2001` | P2001 | yes |
| 4 Batch-atomic paired rollback | SQL | `sql/40_paired_atomicity.sql` | `PA-17-first-member-is-not-written-when-the-second-member-has-expired` | - | yes |
| 4 Batch-atomic paired rollback | SQL | `sql/40_paired_atomicity.sql` | `PA-18-strict-pair-with-a-withdrawn-member-is-rejected-P2001` | P2001 | yes |
| 4 Batch-atomic paired rollback | SQL | `sql/40_paired_atomicity.sql` | `PA-19-nothing-written-for-either-member-when-one-is-withdrawn` | - | yes |
| 4 Batch-atomic paired rollback | SQL | `sql/40_paired_atomicity.sql` | `PA-20-rolling-pair-with-a-withdrawn-member-returns-silently` | - | yes |
| 4 Batch-atomic paired rollback | SQL | `sql/40_paired_atomicity.sql` | `PA-21-rolling-with-a-withdrawn-member-wrote-nothing` | - | yes |
| 5 Legacy monthly/annual recurrence | SQL | `sql/50_legacy_recurrence.sql` | `LR-01-monthly-fixture-window-has-at-least-one-future-calendar-day` | - | yes |
| 5 Legacy monthly/annual recurrence | SQL | `sql/50_legacy_recurrence.sql` | `LR-02-monthly-legacy-oracle-output-has-the-reference-count-and-is-rolled-back` | - | yes |
| 5 Legacy monthly/annual recurrence | SQL | `sql/50_legacy_recurrence.sql` | `LR-03-monthly-installed-projector-equals-the-legacy-oracle-occurrences-and-reminders` | - | yes |
| 5 Legacy monthly/annual recurrence | SQL | `sql/50_legacy_recurrence.sql` | `LR-04-monthly-days-equal-the-independent-calendar-reference` | - | yes |
| 5 Legacy monthly/annual recurrence | SQL | `sql/50_legacy_recurrence.sql` | `LR-05-monthly-reminder-count-is-offsets-times-occurrences-when-all-are-future` | - | yes |
| 5 Legacy monthly/annual recurrence | SQL | `sql/50_legacy_recurrence.sql` | `LR-06-monthly-second-run-adds-nothing` | - | yes |
| 5 Legacy monthly/annual recurrence | SQL | `sql/50_legacy_recurrence.sql` | `LR-07-annual-lunar-fixture-window-has-at-least-one-future-reference-day` | - | yes |
| 5 Legacy monthly/annual recurrence | SQL | `sql/50_legacy_recurrence.sql` | `LR-08-annual-lunar-legacy-oracle-output-has-the-reference-count-and-is-rolled-back` | - | yes |
| 5 Legacy monthly/annual recurrence | SQL | `sql/50_legacy_recurrence.sql` | `LR-09-annual-lunar-installed-projector-equals-the-legacy-oracle` | - | yes |
| 5 Legacy monthly/annual recurrence | SQL | `sql/50_legacy_recurrence.sql` | `LR-10-annual-lunar-days-equal-the-independent-reference-table` | - | yes |
| 5 Legacy monthly/annual recurrence | SQL | `sql/50_legacy_recurrence.sql` | `LR-11-annual-lunar-second-run-adds-nothing` | - | yes |
| 5 Legacy monthly/annual recurrence | SQL | `sql/50_legacy_recurrence.sql` | `LR-12-yearly-reference-has-at-least-one-anniversary` | - | yes |
| 5 Legacy monthly/annual recurrence | SQL | `sql/50_legacy_recurrence.sql` | `LR-13-yearly-strict-installed-equals-the-legacy-oracle` | - | yes |
| 5 Legacy monthly/annual recurrence | SQL | `sql/50_legacy_recurrence.sql` | `LR-14-yearly-strict-days-equal-the-independent-reference` | - | yes |
| 5 Legacy monthly/annual recurrence | SQL | `sql/50_legacy_recurrence.sql` | `LR-15-yearly-strict-second-run-adds-nothing` | - | yes |
| 5 Legacy monthly/annual recurrence | SQL | `sql/50_legacy_recurrence.sql` | `LR-16-yearly-rolling-installed-equals-the-legacy-oracle` | - | yes |
| 5 Legacy monthly/annual recurrence | SQL | `sql/50_legacy_recurrence.sql` | `LR-17-yearly-rolling-days-equal-the-independent-reference` | - | yes |
| 5 Legacy monthly/annual recurrence | SQL | `sql/50_legacy_recurrence.sql` | `LR-18-weekly-strict-start-collision-legacy-oracle-rejects-23505` | 23505 | yes |
| 5 Legacy monthly/annual recurrence | SQL | `sql/50_legacy_recurrence.sql` | `LR-19-weekly-strict-start-collision-installed-rejects-23505` | 23505 | yes |
| 5 Legacy monthly/annual recurrence | SQL | `sql/50_legacy_recurrence.sql` | `LR-20-weekly-strict-failure-installed-wrote-nothing` | - | yes |
| 5 Legacy monthly/annual recurrence | SQL | `sql/50_legacy_recurrence.sql` | `LR-21-weekly-rolling-installed-equals-the-legacy-oracle-including-the-conflict-marker` | - | yes |
| 5 Legacy monthly/annual recurrence | SQL | `sql/50_legacy_recurrence.sql` | `LR-22-weekly-rolling-conflict-candidate-has-no-occurrence` | - | yes |
| 7 Duplicate suppression | SQL | `sql/60_duplicate_suppression.sql` | `DS-01-first-run-wrote-one-occurrence-per-forecast-with-its-reminders-and-bindings` | - | yes |
| 7 Duplicate suppression | SQL | `sql/60_duplicate_suppression.sql` | `DS-02-second-strict-run-changed-nothing` | - | yes |
| 7 Duplicate suppression | SQL | `sql/60_duplicate_suppression.sql` | `DS-03-repeated-rolling-runs-changed-nothing` | - | yes |
| 7 Duplicate suppression | SQL | `sql/60_duplicate_suppression.sql` | `DS-04-disabled-occurrence-is-not-recreated-by-a-rolling-rerun` | - | yes |
| 7 Duplicate suppression | SQL | `sql/60_duplicate_suppression.sql` | `DS-05-duplicate-identity-binding-rejected-23505` | 23505 | yes |
| 7 Duplicate suppression | SQL | `sql/60_duplicate_suppression.sql` | `DS-06-duplicate-rule-and-start-occurrence-rejected-23505` | 23505 | yes |
| 7 Duplicate suppression | SQL | `sql/60_duplicate_suppression.sql` | `DS-07-duplicate-reminder-slot-rejected-23505` | 23505 | yes |
| 7 Duplicate suppression | SQL | `sql/60_duplicate_suppression.sql` | `DS-08-rejected-duplicates-changed-nothing` | - | yes |
| 7 Duplicate suppression | SQL | `sql/60_duplicate_suppression.sql` | `DS-09-paired-first-run-wrote-every-forecast-of-both-members-once` | - | yes |
| 7 Duplicate suppression | SQL | `sql/60_duplicate_suppression.sql` | `DS-10-paired-second-strict-run-changed-nothing` | - | yes |
| 7 Duplicate suppression | SQL | `sql/60_duplicate_suppression.sql` | `DS-11-paired-repeated-rolling-runs-changed-nothing` | - | yes |
| 7 Duplicate suppression | SQL | `sql/60_duplicate_suppression.sql` | `DS-12-materializing-the-same-candidate-three-times-writes-one-occurrence-and-two-reminders` | - | yes |
| - | SQL | `run_lunar_regression.sql` | `S99-all-scenarios-completed` | - | yes |
