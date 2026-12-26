# L2R-ORACLE handoff (offline; nothing executed)

**Scope:** the oracle side of the OD-25 Part 4 redesign ([contract](../../M2_L2_REDESIGN.md)). Offline logic and tests only. Mocked transport does not satisfy Level 2: no fake run carries live provenance, and no test here contacts Telegram, a VM, Docker or PostgreSQL. The exit-65 fence and the `NATIVE-TELEGRAM.md` notice are untouched. Not committed.

## What changed

| File | Change |
| --- | --- |
| `telegram/l2r_protocol.py` (new) | Typed requests, facts, results and the response envelope for the app-guest (`status`, `snapshot-sql`, `arm-fault`, `kill-worker`, `recover`, `clock`) and client-guest (`send`, `press`, `fetch`, `clock`) commands. Exact keys and types, bounded sizes, no credential-shaped text, fixed error codes only, no raw SQL. Pure data. |
| `telegram/correlate.py` (new) | Pure serial correlator: user send to bot update; press to callback update; journal receipt to user-observed message (text digest, skew-bounded date, one-to-one); callback token to offer and message; late reply to its original update. Verdicts PASS, FAIL or INCONCLUSIVE. |
| `telegram/agent_client.py` (new) | Thin client-guest agent over an injected `UserClientAdapter`. Returns raw facts, no oracle logic, no retry (a call id is never replayed), fixed error codes (never exception text). `TelethonUserClient` and `Driver` stay in `userclient.py`, still valid; the host-side `Driver` can run over a proxy adapter built from `fact_to_row`. |
| `telegram/receipts.py` | Journal oracle rewritten per turn. Snapshot joins each `journal_operation` to its `journal_intent` (event, subject, decision). New fault expectations: pre-send reserved attempt, quarantine, no resend through the window. |
| `telegram/logic.py`, `telegram/userclient.py` | The reply window is judged on the host monotonic elapsed time plus the message's own date. A closing-fetch grace is added. |
| `telegram/e2e.py` | Case window and deadline, kill-instant observation, grant-bound recovery, post-recovery proof, cross-API correlation, per-case proof block, strict aggregate, lunar expectation wiring. |
| `lunar_fixture.py` | `expected_inputs()`: independent first-date producer. |
| `telegram-e2e-manifest.json` | Same 24 cases and ids. Tightened: pre-send and unknown-outcome cases drop the later-delivery expectation and gain a post-recovery quiet window; db expects `slots_sent 0, slots_uncertain 1`. |
| `tests/test_uat_l2r_oracle.py` (new) | 51 adversarial tests. |
| `tests/test_uat_isolated_telegram_e2e.py` | Updated fakes and expectations (see below). |

## Findings

| Finding | Status | Closing tests (`tests/test_uat_l2r_oracle.py` unless noted) |
| --- | --- | --- |
| **F6** and new High: journal oracle rejects legitimate approvals | CLOSED (offline logic) | `JournalOracle.test_a_legitimate_approval_and_a_legitimate_rejection_pass_with_their_exact_operation`, `test_the_exact_operation_set_of_each_turn_is_enforced`, `test_a_repeated_press_on_a_decided_preview_writes_no_operation_and_a_stray_one_fails`, `test_a_declared_wrong_origin_press_consumes_nothing`, `test_message_quiet_and_delivery_turns_expect_no_operation_at_all`, `test_an_existing_operation_is_immutable`, `test_a_conflict_offer_press_allows_at_most_one_operation_bound_to_its_own_offer`, `test_the_snapshot_joins_each_operation_to_its_attested_intent_read_only`. RESIDUAL: the new snapshot SQL (join with `journal_intent`, JSON subject) is not executed against PG17 here; a wrong column fails closed (shape check, or an operation with no event/subject fails). Conflict-offer operation events (`occurrence_review`) come from the experimental migration; any other event fails. |
| **F7** and new High: incompatible clocks, closing fetch, lease wait | CLOSED offline | `WaitsAndClocks.test_an_in_window_message_first_seen_by_the_closing_fetch_is_accepted` (verified to fail against the old wall-clock rule), `test_a_message_dated_outside_the_window_is_still_refused_at_the_closing_fetch`, `test_the_correlator_judges_the_window_on_the_host_monotonic_elapsed_time_plus_the_message_date`, `test_nothing_reads_a_hidden_clock_every_wait_uses_the_injected_host_clocks` (ambient `time.*` patched to raise), `test_the_lease_wait_cannot_outlive_its_case_window`, `test_the_case_window_covers_every_declared_wait_and_the_lease_wait`. RESIDUAL: the VM `faults.apply` implementation must honour `context["deadline"]`; the executor passes it and also rejects any return after it (INCONCLUSIVE). |
| **F8** and new High: no lunar producer | CLOSED | `LunarExpectation.test_the_producer_derives_the_first_date_from_the_reviewed_fixture_alone`, `test_a_tampered_or_inconsistent_review_source_refuses_instead_of_producing_a_date`, `test_the_plan_carries_the_expectation_and_a_missing_fixture_carries_none`, `test_a_lunar_case_has_a_real_expectation_or_it_is_inconclusive`. The date (`2026-12-20`) comes from the digest-verified `incident/purnimanta-11` profile, cross-checked against the Amanta twin and the pinned Delhi expectation; the module imports no application code. Absent or invalid expectation is INCONCLUSIVE. |
| **F9** unknown outcome and pre-send expectations | CLOSED offline; native kill and recovery mechanics are VM's | `FaultFlows.test_the_unknown_outcome_observation_starts_at_the_verified_kill`, `test_zero_or_one_delivery_is_allowed_two_is_not`, `test_the_kill_instant_must_lie_inside_the_fault_call`, `test_recovery_leaves_the_slot_uncertain_and_any_resend_through_the_post_recovery_window_fails`, `test_a_message_through_the_post_recovery_window_fails`, `test_presend_proves_the_reserved_attempt_and_stays_quarantined_never_retryable`, `test_a_presend_fault_that_never_reached_a_reserved_attempt_is_inconclusive`, `test_a_delivered_presend_slot_after_recovery_is_a_failure_not_a_pass`, `test_the_manifest_expects_no_later_delivery_of_a_faulted_slot`. Pre-send is never claimed retryable (OD-25). |
| **F10** and new High: aggregate accepts missing evidence | CLOSED | `Aggregate.test_every_missing_piece_of_evidence_blocks_the_pass` (32 mutations), `test_a_complete_evidence_set_passes_and_labels_the_offline_case_apart`, `test_the_expected_per_profile_approval_digest_is_required_and_exclusive`, `test_a_case_outside_every_mandatory_run_or_an_offline_pass_in_a_live_run_cannot_pass`, `test_the_executor_emits_the_proof_the_aggregate_demands`. PASS needs every mandatory live case in state PASS with the complete proof set. A `PLATFORM-NEGATIVE` state and any platform-refused step make the run invalid. The offline foreign-actor case is only reported under `offline_cases`. |
| **Item 6** inbound and callback correlation | CLOSED for the logic; live use needs VM-supplied facts | `Correlator.*` (7 tests), `ExecutorCorrelation.*` (5 tests), `FaultFlows.test_the_late_reply_is_correlated_with_its_original_update_by_the_closing_fetch`, `test_a_late_reply_that_is_not_the_original_updates_receipt_fails`. Without facts a live-provenance run is INCONCLUSIVE, never a pass. RESIDUAL: edit receipts are still compared by id set only (not by text digest); text-digest matching assumes the bot sends plain text that the user client reads back unchanged, and a difference fails closed as INCONCLUSIVE. |

## `l2r_protocol` fields the VM side must supply

- **Request envelope:** `v`, `role`, `command`, `args`, `timeout_s` (a duration derived from the host monotonic deadline, 0 to 1000 s), `call` (unique positive int). Response: `{"v","call","ok","result"|"error"}`; errors are one of `refused`, `uncertain`, `timeout`, `schema`, `unavailable`.
- **App `status` result:** `app`, `worker`, `cursor`, and **`updates`**: `{update_id, kind message|callback, from_id, chat_id, message_id, text, date, data}` for every inbound update the poller processed; **`sent`**: `{message_id, chat_id, text_sha256, date, method}` for every bot send and edit. The executor reads these through the new `Ports.facts` callable. Live runs fail INCONCLUSIVE without them.
- **App `snapshot-sql`:** `statement` is `snapshot` or `routes` only. The pinned statements are `receipts.SNAPSHOT_SQL` and `receipts.ROUTE_SQL`; no SQL text crosses the channel.
- **App `arm-fault`** (`pause-application`, `disconnect-egress`) and **`kill-worker`**: return `lease` with `slot`, `attempts`, `state`, `attempt_rows`, `attempt_tokens`, `operations`, `reservations` (optionally `reservation_ops`), as `receipts.lease_of` produces. A verified kill must carry the lease and `killed_wall`; the executor's `faults.apply` result should expose it as **`kill_wall`** (guest wall instant, host-skew bounded) so observation starts at the verified kill.
- **`recover`:** takes `grant_sha256`. The executor passes the approval digest in the `fault` mapping; the VM echoes it.
- **Fault port context:** `faults.apply(kind, case_id, {"rule", "deadline"})`. `deadline` is the host-monotonic case deadline the lease wait must not outlive.
- **Provenance:** `e2e.provenance` still recognises the D live port classes. The VM orchestrator must either supply equivalent classes or update that function; this package did not touch the VM path.
- **Client `fetch`:** by `min_id` or by `ids`. Missing ids come back as `null`, never dropped. Dates must be finite floats. Rows are raw (no classification).

## Changes to existing tests (each deliberate)

1. `FakeWorld._worker` no longer writes a delivery into `journal_operation` (that table holds approval and preference operations, never deliveries); `FakeWorld.click` now writes one attested `approval_consumption` operation per decided preview (0019 `journal_decide`). Reason: F6.
2. The fake egress-down worker now reserves the attempt and quarantines the slot as `uncertain` instead of retrying. Reason: OD-25 and F9.
3. `mini_manifest` M-PRESEND and M-UNKNOWN: no later delivery, a post-recovery quiet wait, and updated db expectations. Reason: F9.
4. `ReceiptBinding` tests: callback fixtures add the attested operation; delivery fixtures drop the delivery-as-journal-operation row; the pre-send proof test adds the missing-reservation INCONCLUSIVE case and the reservation. Reason: F6 and F9.
5. The aggregate test's good-summary builder emits complete step and proof evidence. Reason: F10.
6. `FakeWorld` records bot-side `updates` and `sent` facts (`facts()`), additive, used by the correlation tests.

## Validation

Full offline suite with the pinned venv: 1473 tests OK (10 skipped, as before); the new module has 51 tests. `scripts/check-safe-source.py` passes on every changed and new file.
