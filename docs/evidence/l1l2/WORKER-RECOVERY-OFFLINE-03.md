# WORKER-RECOVERY-OFFLINE-03 (TC03-E)

Base `8cd683f`, branch `development/m2-worker-recovery-03`. Offline only: no `dincharya/` or `database/` change, no
native, Docker, PostgreSQL, Telegram, credential or network use, no new settlement authority. Quarantine and no-resend
are asserted after every refused recovery step. W-01 (accepted) is preserved unchanged.

Method for W-02 and W-03: the model (`RecoveryPersistence` in `tests/test_uat_native_worker.py`) was re-read line by line
against `database/personal/*.sql`. Unique keys, hex64 CHECK columns, BETWEEN ranges and FKs are now parsed from the
migration text at import (`table_ddl`, `DDL`) and the model enforces what was parsed; `SourcePinTests` asserts the parse
is non-empty and pins the hand-modelled guards. Raw baseline outputs, run with the new tests against the 8cd683f model:
`worker-recovery-03/baseline-8cd683f-new-tests.txt` (14 failures, 2 errors) and
`baseline-8cd683f-reserve-invalid-hash.txt` (6 failures).

## W-02 (High) fenced epoch and readiness

| Divergence at 8cd683f | SQL | Correction | Regression (fails at 8cd683f) |
| --- | --- | --- | --- |
| Reviewer: a DISABLED authority with no uncertain slot still returned `ready()=True` and the claim returned no error. | `0004:22-23` `recording_ready()` needs `h.enabled`; `0003:15-17` `health().enabled` is `authority.enabled`; `0020:36` fence sets `enabled=false`. Claim raises `recording requires inspection` (`0004:27`). | `RecoveryPersistence.ready()` = `authority_enabled and base`. | `test_w02_claim_after_fence_is_refused_even_when_no_slot_is_uncertain` ("FakeSqlError not raised") |
| `journal_test_attest_outcome` accepted an outcome after a fence or for an unknown reservation (base used `assert epoch == h.epoch`). | `0021:77-80` needs `reservation JOIN authority ON a.epoch=r.epoch WHERE a.enabled AND r.epoch=ep`, else `42501`. After `fence_restore` neither the reservation epoch (superseded) nor the renewed epoch (no reservation, disabled) qualifies. | `attest_outcome` handler. | `test_w02_outcome_attestation_requires_the_enabled_reservation_epoch` |
| Sweep and fence closed a `sending` slot without the attempt row. Existing test asserted `len(attempt)==1`, which contradicts the trigger. | `0001:191-198` `log_closed_attempt` fires on `OLD.state='sending' AND NEW.state<>'sending'` (sweep `0004:30`, fence `0020:38`, quarantine, finish) with `token=OLD.lease`. | `close_sending()` logs it (PK on token); the old assertion now expects the sweep's `uncertain` row. Apply (uncertain/cancelled to sent) logs nothing. | `test_w01_w02_expiry_sweep_logs_one_uncertain_attempt_for_the_expired_lease`, `test_w02_fence_disables_future_occurrences_and_logs_the_closed_attempt` |
| Fence left future occurrences enabled. | `0020:40` disables `enabled AND starts>clock_timestamp()`. | In `fence_restore`. | same fence test |
| `journal_test_quarantine` unmodelled. | `0021:105-116`: exact live lease, `EXISTS(authority WHERE epoch=ep)`, returns `FOUND`. | `quarantine` handler. | `test_w02_quarantine_marks_only_the_exact_live_lease_and_logs_the_attempt` |

Epoch rules, confirmed and kept: attest `0023:55-56` requires `authority JOIN recovery_epoch_fence USING(epoch)`,
`a.epoch=ep`, `NOT a.enabled`, `a.recipient=chat`; review and apply (`0023:75`, `91`) require the evidence epoch to equal the
current disabled authority epoch. The reviewed Python passes the journal head epoch (`journal_delivery_pg.py:84-105`), the
renewed epoch. A second fence supersedes the first epoch's evidence.

## W-03 (Medium) constraints and canonical values

| Divergence at 8cd683f | SQL | Correction | Regression |
| --- | --- | --- | --- |
| Reviewer: `intent_sha256="invalid-hash"` accepted by reserve. Reservation CHECKs were not modelled at all. | `0021:15-17`: `minutes BETWEEN 0 AND 10080`, `attempt BETWEEN 1 AND 5`, `intent_sha256~'^[0-9a-f]{64}$'`. CHECKs run after the live-lease EXISTS (`0021:64`) and before conflict arbitration. | `check()` from parsed DDL. | `test_w03_reserve_refuses_invalid_intent_hash_and_every_other_0021_check` (invalid-hash, uppercase, 63, 65, empty, attempt 6, non-live lease still returns false first) |
| Every other 0021/0023 CHECK. Outcome table: verdict enum, receipt hex, `sent` iff chat and `message>0`, chat FK to `authority(recipient)` (23503), conflict raises plain `P0001` (the model raised a Python `AssertionError`). | `0021:20-30`, `0021:82-86`. Evidence hex x3, `minutes` range, `message>0`; permit hex columns (`0023:8-26`). | `attest_outcome`, `check()`. | `test_w03_outcome_checks_foreign_key_and_conflict_are_sql_errors_not_python_asserts`, `test_w03_outcome_and_evidence_hex_columns_and_ranges_follow_the_migration_text` |
| Finish settled a slot at or after its deadline; `rejected` stored an invalid slot state. | `0021:96-101` calls `0001:199-209`: UPDATE needs `state='sending' AND deadline>clock_timestamp()` (returns false, no change); `rejected` maps to `not_accepted`, so `pending` with `retry_after=now+30*2^(attempts-1)s`, or `dead` at attempts 5; STRICT lookup needs `a.enabled` and the exact lease (`P0002`). | `finish` handler. | `test_w03_finish_at_or_after_the_deadline_returns_false_and_settles_nothing`, `test_w03_rejected_outcome_returns_to_pending_with_backoff_then_dead_on_the_fifth_attempt` |
| uuid arguments compared as raw text; uppercase changed identity. | uuid parameters are parsed; `0023:44-46` hashes the lowercase text. | `canonical_uuid`. | `test_w03_uuid_arguments_are_canonical_so_case_does_not_change_binding_or_arbitration` |
| Unique keys hand-copied. | `0021`, `0023`, `0001:54` | Parsed from the SQL (`DDL`), generic `unique_conflict` (NULL components never conflict). | `SourcePinTests.test_w02_w03_pins_for_readiness_attempt_log_finish_deadline_outcome_checks_and_parsed_ddl` |

Timestamps (kept from OFFLINE-02): binding hashes UTC, six fractional digits, literal `Z`; all comparisons by instant.
Still unmodelled: `isfinite` checks (not representable), naive timestamp text (session TimeZone), `ui_call` fence effects.

Regression command: `PYTHONDONTWRITEBYTECODE=1 $HOME/venvs/m2-context-safe/bin/python -B -m unittest discover -s tests -p 'test_uat_native_worker.py'`
(49 tests OK; 14 failures and 2 errors at 8cd683f for the ones added here, listed in the baseline file).

## W-04 integrated with the standard OD-09 approval

`tools/uat/isolated/native_worker_restart.py` no longer has `DINCHARYA_WORKER_RESTART_GRANT`, `grant_digest` or `consume_grant`.
`build_plan(system_id, argv)` is the approved plan template; `consume_approval` runs `environment.gate` (the
`UAT_ISOLATED_ALLOW=disposable-only` and `UAT_ISOLATED_PLAN_SHA256 == environment.approval_digest(plan, candidate)`
two-factor gate used by `native_run`) and then creates `<approval digest>.consumed` O_EXCL before any side effect.
Honest boundary: in this repository `native_run` itself has no consumer (the launcher text says the external OD-09
launcher consumes), and the Telegram path consumes a credential grant file. The restart probe therefore uses the same gate
plus the same no-replace consumed-marker idea, and the actual launcher wiring and approval issuance remain with the OD-09 session.
Tests (`ApprovalTests`, 6): refused for absent, ALLOW-only, digest-only, garbage, other cluster, other command, other
candidate and malformed candidate with zero side effects; consumed before failure and on success, never reusable; the
module has no grant symbols, no entry point, is not imported by the launcher or `environment`, imports no process or
database API, and is not a `test_*` module so discovery never runs the native path.

## Test stability: `test_lunar_application.py`

Environment: Python 3.12.3, python-telegram-bot 21.11.1, WSL2, 24 CPUs. The module has 21 tests; the six
`GatewaySDKTests` (`IsolatedAsyncioTestCase`, PTB `Application.initialize/shutdown`) are the only asyncio users.
All runs used `timeout` (SIGABRT with `PYTHONFAULTHANDLER=1` so a hang would print stacks), `-X dev`; async-debug where noted.

| Run | Result |
| --- | --- |
| module alone x 48 (3 + 5 with `PYTHONASYNCIODEBUG=1` and `dump_traceback_later(60)`, 40 plain), max 482 ms | 48/48 OK, no hang |
| module alone, 15 runs with six busy-loop processes | 15/15 OK |
| full `discover` once with `PYTHONASYNCIODEBUG=1 -X dev` (1469 tests, 80 s) | OK |
| full suite, modules reversed (lunar at position 908), shuffled modules seed 1 (724), shuffled tests seed 3 (128) | OK each, 90 s |
| shuffled modules seed 2 (lunar 1113) | 2 errors, both `test_attended_diagnostics` `OSError 98 Address already in use` on the fixed `0.0.0.0:8080` bind in `dincharya/attended_operator.py:190`; caused by my four parallel suite runs. Not a hang; serial runs do not show it. |
| every other test module followed by lunar (116 pairs, 90 s cap each) | 116/116 OK, no hang |

**The reported hang was not reproduced** in any order, count or load above. I do not attribute it to load. No teardown
trace exists to cite: none of the runs stalled, so there is no minimal sequence and no fix was made (no code changed for it).
Scripts and sequences are in `docs/evidence/l1l2/worker-recovery-03/` (`order.py`, `pair.py`, `nosock.py`).

Socket-denied simulation (`nosock.py`, `socket.socket` and `socketpair` raise EPERM; this approximates, but is not, the
reviewer's sandbox): lunar alone gives 15 passes and six errors, all `GatewaySDKTests` failing cleanly in `asyncSetUp`
at `asyncio.new_event_loop -> _make_self_pipe -> socketpair` (no hang within 40 s; a `_UnixSelectorEventLoop ... _ssock`
AttributeError from `__del__` of the half-built loop is printed). Full suite under the same simulation: 20 errors and 1
failure (the six lunar tests; `test_AB_40/41/42/50`; `test_buttons_require_real_owner_update_and_opaque_review`;
`test_development_gateway_requires_separate_permission_before_bot_verification`; `test_direct_tls_ignores_ambient_proxy`;
`test_forged_and_valid_loopback`; `test_httpx_connect_carries_end_to_end_tls`; `test_service_peer_rejected_before_read_or_connect`;
`test_success_fields_only`; `test_timeout_localized_without_leaking_exception_or_retrying`; `test_tls_handshakes`;
`test_unverified_relay_reply`; and failure `test_unknown_exception_name_and_message_are_redacted`). The reviewer's seven
errors are a subset or different set that I cannot identify without their log; these are environmental (socket creation) and
distinct from the hang. A plausible, unproven hypothesis for the hang is that a sandbox which denies sockets only partway
leaves a half-built loop or an `Application` not shut down; I could not construct it. The original four intermittent VM-branch
errors have no traces here and remain unexplained; the only concrete flake mechanism found is the fixed port 8080 collision
under parallel suites, which is not shown to be their cause.

## OD-27

Unchanged: only G1 to G4 durable evidence exists (reviewer checked 28 refs; this branch adds none). G4-retry, G5 and G6 are
not durable, so no closure is claimed.
