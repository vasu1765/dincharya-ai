# Package D — audit of the rejected PR42/PR44 runner and known Gate B findings

Scope: `tools/uat/runner.py`, `tools/uat/transport.py` (rejected PR42/44 live runner), the PR44 review findings and
Gate B finding 7 recorded in `tools/uat/isolated/LIVE-PLAN.md`, against the new Level 2 code in
`tools/uat/isolated/telegram/{credentials,botapi,userclient,e2e,live}.py` and the `SerialCorrelator` added to
`tools/uat/isolated/telegram/logic.py`. Offline engineering only; nothing below was executed against Telegram.

Test file abbreviations: **E2E** = `tests/test_uat_isolated_telegram_e2e.py`, **T01** =
`tests/test_uat_isolated_telegram.py`, **G02** = `tests/test_uat_isolated_02.py`.

## Key new fact found during the audit

The application never threads replies: `daily_review.Review.reply` and `daily_live` send plain `sendMessage`
without `reply_to_message_id`. Bot-side and user-side message ids also live in different Telegram message boxes.
The existing `logic.Correlator` requires `reply_to == sent id`, so on the real path it would leave every reply
unresolved. That fails safely, but it can never produce evidence. The new `logic.SerialCorrelator` keeps one open
turn and requires every bot message to be strictly newer than the turn's own id, the pinned bot and chat, a finite
timestamp inside the window, and an unused id and nonce. A turn closes only when the number of observed bot messages
equals the newly settled `beta.ui_call` rows (`sendMessage` received), or the newly `sent` slots for a reminder, as
reported by the independent oracle. Edits are matched against settled `editMessageText` rows. Any unknown message
leaves every later close `uncertain`.

## Rejected runner and transport code

| Item (file) | Decision | Reason / replacement | Tests |
|---|---|---|---|
| `transport.request_login_code` (automates `send_code_request` and DC migration) | **Rejected** | Login, OTP and 2FA are never automated. `TelethonUserClient.connect` refuses an unauthorized session (`is_user_authorized()` false) and asks for a one-time owner login. | E2E `RealPortsFailClosed.test_telethon_adapter_is_lazy_and_refuses_unprovisioned_session` |
| `transport.telethon_client` (`StringSession` from a state dict that carries api_hash/session) | **Rejected** | Session material in a JSON state dict can leak into reports. It is replaced by the owner-provisioned file session (exact path, 0600, 0700 parent, outside Git, stat-checked) and `MTProtoCredentials` with `api_hash` held as a `Secret`. | E2E `CredentialBoundary.test_mtproto_session_and_deny_files` |
| `transport.RestrictedTelegram.connect` (exact `ResolveUsername`, access_hash, `InputPeerUser`, owner `get_me`) | **Reused (pattern)** | The same exact-peer resolution is in `TelethonUserClient.resolve_bot`. `Driver.open` adds the deny-list and numeric-pin checks for both user and bot. Telethon options are kept: zero request and connection retries, `flood_sleep_threshold=0`, `receive_updates=False`. | E2E `DriverRules.test_open_refuses_wrong_identities` |
| `transport.RestrictedTelegram.receive` (accepts `reply_to in (None, anchor)`, silently skips reminder-shaped text, keeps polling until quiet) | **Rejected** | Skipping reminder-shaped text hides real deliveries, and an unthreaded earlier reply could qualify. Every bot message is now attributed exactly once or the run stops. Reminders are their own `await` turn, settled by `slots_sent`. | E2E `SerialCorrelation.test_unthreaded_serial_attribution_is_exact`, `ExecutorWithFakes.test_unknown_extra_bot_message_stops_instead_of_guessing` |
| `transport.RestrictedTelegram.check_idle` / fixed `limit=13` heuristic | **Rejected** | A `RetrievalPlan` is declared before any fetch, with `request_limit = max_rows + 1` and an overflow refusal. A foreign outgoing message stops the run. | E2E `DriverRules.test_foreign_activity_unknown_sender_media_overflow_stop`; T01 `test_bounded_retrieval_declared_before_fetch` |
| `transport.RestrictedTelegram.buttons` (hides callback data) | **Replaced** | Actual presses need the exact data. Presses are limited to an exact Confirm/Cancel pair (`logic.exact_pair`) or a unique rule-list control tied to the run tag. | E2E `DriverRules.test_click_rules` |
| `transport.MockTelegram` | **Not reused** | Fakes now live only in tests (`FakeWorld`, `live=False`), so a fake can never be selected at runtime. | E2E `ExecutorWithFakes.test_live_flag_alone_cannot_create_level2_evidence` |
| `runner.Runner` (one run-wide `pending`, label-set `associated_controls`, loose `SHAPES`, multipart "synthetic threaded" acceptance, `run_id`/`rule_id` receipt fields that real messages lack, mutations only through `MockTelegram`) | **Rejected** | Replaced by `e2e.Executor`. Each case has its own budget and captures. Every step classifies the actual reply or edit, and every case checks the oracle deltas and the tagged rule's identity. Fake runs are labelled `FAKE-PASS` and never count as Level 2. | E2E `ExecutorWithFakes.*` |
| `runner.Runner.act` spacing / STOP / expiry checks | **Reused (concept)** | `Driver.guard()` checks the STOP file and the run deadline before every send, press, poll and wait. The window is enforced by `RunAuthority` and `e2e.gate`. | E2E `DriverRules.test_stop_file_deadline_and_timeout` |
| `runner` exception handling (summary hides exception text) | **Reused (concept), strengthened** | `credentials.safe_error` and `redact` remove Bot API token paths, token-shaped values and api_hash-shaped values. `RedactingFilter` covers the httpx/httpcore/telethon/urllib3 loggers. | E2E `SecretAndRedaction.*`, `BotSide.test_transport_errors_are_redacted_and_methods_allowlisted` |

## PR44 findings (codex-review-3) and read-only flaws

| Finding | Status in Level 2 code | Tests |
|---|---|---|
| 1 Preview attribution through a run-wide marker; an unthreaded earlier preview qualifies | **Fixed.** `SerialCorrelator`: one open turn, ids strictly newer than the high-water mark, oracle-settled count. A preview is captured only from the current turn's attributed rows. | E2E `test_unthreaded_serial_attribution_is_exact`; T01 `test_fresh_per_turn_correlation_and_no_unknown_reply_resolution` |
| 2 Idle audit accepts every id of an unknown batch | **Fixed.** Unknown messages go to `unresolved`, close is refused (`uncertain`) and the driver raises `DriverRefused`. | E2E `test_unknown_extra_bot_message_stops_instead_of_guessing` |
| 3 Exact cancellation receipts (lunar / Keep rule time) | **Fixed for previews** (`datetime` step uses `logic.check_exact_datetime`). Receipts are class-checked and the rule identity is checked by the oracle (`rule` block). | T01 `test_exact_dates_and_times`; E2E executor tests |
| 4 Late-proposal flag cleared by an `unknown` late reply | **Fixed.** A late reply never resolves a closed or uncertain turn. `L2-FAULT-LATE-REPLY` proves this through a reviewed pause fault. | E2E `test_full_fake_journey_is_never_a_level2_pass` (M-LATE), `test_unthreaded_serial_attribution_is_exact` |
| High A Buried deletion of a known message not detected | **Fixed.** Watched messages are re-fetched by id and `Ledger.reconcile` flags missing ids; a deletion stops the run. | E2E `DriverRules.test_deleted_watched_message_invalidates_evidence`; T01 `test_ledger_tracks_edits_and_deletions` |
| High B Lunar receipt time absent from preview accepted | **Fixed** as finding 3. | T01 `test_exact_dates_and_times` |
| High C Full rescan exceeds the history bound before the check | **Fixed.** `RetrievalPlan.request_limit()` is passed to every fetch and overflow is refused. | E2E `test_foreign_activity_unknown_sender_media_overflow_stop` (overflow) |
| Read-only: abort on unthreaded clarification | **Unchanged and kept.** The Level 2 executor never sends `/abort`; clarification is a declared case (`L2-CLARIFY`). | T01 `test_no_automatic_abort_of_unrelated_context` |
| Read-only: buttoned previews exempted by label | **Fixed.** `classify` makes any button set a preview only through the exact pair, otherwise `malformed-controls`. | T01 `test_reply_classes` |
| Read-only: an alternate catalogue introduces write text | **Fixed.** One fixed manifest; its SHA-256 is in the plan template and the approval digest; `load_manifest` validates every case. | E2E `ManifestAndPlan.test_manifest_refusals`, `test_plan_template_digest_bindings_and_gate` |
| Read-only: re-fetch zip truncation | **Fixed** (`Ledger.reconcile` plus a short-fetch refusal in `Driver.collect`). | E2E `test_deleted_watched_message_invalidates_evidence` |
| Read-only: rescan limit after an unlimited fetch | **Fixed** as High C. | as High C |
| Gate B finding 7: exact fresh Confirm/Cancel pair with the same UUID plus the turn's date and time | **Reused.** `capture_row` requires `logic.exact_pair` and, when declared, `check_exact_datetime`. Wrong-origin presses must use another attributed message's control. | G02 `Finding7TelegramPair.*`; E2E `test_click_rules` |
| No uncertain retry | **Fixed.** `SendPolicy` plus `UncertainOutcome`: a failed send or press is never repeated. A repeated identical press is refused unless declared `duplicate`. | E2E `test_send_collect_close_budget_and_no_retry`, `test_click_rules`; T01 `test_no_uncertain_retry` |
| Finite timestamp validation | **New.** `logic.finite_timestamp` rejects bool, str, NaN, inf and out-of-range values on sends and rows. | E2E `test_finite_timestamps` |

## Residual risks found by the audit

* The existing `config.validate` refuses any token path under `~/.local/state`, which is where the owner put the
  token (`$HOME/.local/state/dincharya-acceptance/bot.token`). It also refuses the token path from ever being read. The
  Level 2 boundary is therefore the new `credentials.py`, which accepts only that exact path. `config.py` was left
  unchanged (its tests still pass) and is not used by the Level 2 path.
* After an edit removes the inline keyboard, Telegram may refuse a duplicate or stale press with `DATA_INVALID`. The
  executor then records `answer_level=platform-refused` and requires the update cursor to stay unchanged. In that case
  the application's own duplicate and stale handling is covered only by L1 (`CIV-CALLBACKS`, `CIV-STALE-APPROVAL`).
