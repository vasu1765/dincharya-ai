# Interfaces and contracts

Purpose: the contracts at each boundary of the release: Telegram, model provider, SQL functions, CLIs, environment and file formats.
Sources: `dincharya/daily_live.py`, `daily_review.py`, `intent_model.py`, `intent_cloud.py`, `model_mode.py`, `journal_runtime.py`, `database/personal/*.sql`, `ops/*.yaml`, `scripts/*`. Full script detail lives in [docs/operations/SCRIPT_REFERENCE.md](../operations/SCRIPT_REFERENCE.md). Evidence: contracts are E2 offline; SQL contracts E3 (synthetic native).

## 1. Telegram Bot API usage (release)

The release uses plain HTTPS calls (`DailyTelegram` in `daily_live.py`), base `https://api.telegram.org/bot<bot-token>/`. Token format must start with the approved numeric bot ID.

| Method | Use | Constraints in code |
| --- | --- | --- |
| `getMe` | Verify the bot matches approved ID and username before any other call | Retried (0, 0.5, 1, 2 s) only in `daily` profile |
| `getUpdates` | One update per poll: `limit=1`, `timeout=1`, `allowed_updates=["message","callback_query"]`, `offset` = durable cursor from the database gate | Batch longer than 1 aborts |
| `sendMessage` | Previews (with inline keyboard), replies, reminders | `chat_id` must equal the owner; replies with a keyboard must echo it exactly |
| `editMessageText` | Replace a preview with the decision result | Same destination rule |
| `answerCallbackQuery` | Acknowledge a tap | `callback_query_id` must match the callback being handled; HTTP 400 "query is too old" raises `ExpiredCallback` and is settled via `beta.expire_callback` |

Writes are never replayed; only `getMe`/`getUpdates` repeat. Every outbound call first calls the database gate (`beta.journal_live_gate` or `beta.live_gate`). Callback data format: `confirm/<uuid>` or `cancel/<uuid>`; conflict callbacks use `conflict_gateway_routing.make_callback` (`inspect|approve|cancel`, offer id, page). Inbound update accepted shapes: `{update_id, message}` or `{update_id, callback_query}` only.

The prototype `telegram-gateway/` (python-telegram-bot, `/remind`, `/approve_reminder`, n8n webhook) is a different, non-release interface and is not described further.

## 2. Internal typed contracts

| Contract | Definition | Notes |
| --- | --- | --- |
| Signed command envelope | `{"command":{"operation":"daily_review","bot_id","recipient","update"},"nonce":"<update_id>","timestamp":int}` plus HMAC-SHA256 `sign(key,"command",value)` (`lunar_service.py: envelope, sign`) | Verified in `Review.handle`: exact field sets, `abs(now - timestamp) <= 60`, nonce equals update_id. The relay returns it to `POST /lunar` with header `x-dincharya-signature`. |
| `Approval` (`approval.json`) | frozen dataclass: `owner, bot, bot_username, revision, host, profile ("bounded"/"daily"), start, end, commands` | `Approval.read` validates every field; `bounded` requires an exact three-command allowlist and a window of at most one hour; `daily` forbids a command list |
| Model `Intent` | fields `kind, title, day, clock, notification, convention, repeated, intercalation`; `kind` in `clarify, panchang, civil_once, civil_daily, civil_weekly, lunar_this_year, lunar_annual, lunar_monthly` plus the read commands | JSON schema `SCHEMA` in `intent_model.py`; strict parse (`parse`), `as_request` converts to ordinary command text |
| Model `Profile` | `provider, model, digest, endpoint, timeout, max_calls, max_micro_usd, per_call_micro_usd` | `ollama`: loopback or `host.docker.internal` endpoint, pinned model digest, zero budget; cloud providers (`sarvam, openai, anthropic, gemini, compatible`): fixed HTTPS origin, explicit budget cap, `max_calls <= 500`, total cost cap 10,000,000 micro-USD |
| `ModelUsage` | `intent, input_tokens, output_tokens, micro_usd` | Settled with `beta.record_model_usage`; unknown usage keeps the reservation |
| Mock provider | `Provider(client, profile)` with `httpx.MockTransport` sets `network=False`; no `DINCHARYA_MODEL_MODE` needed | Used by `tests/test_intent_model.py`, `tests/test_cloud_intent.py`. Without `DINCHARYA_MODEL_MODE=live` (or if `CI` is set) `configured()` returns no provider in the release at all. |
| Journal records | `authority_journal.py`: events `grant_authorization, profile_publication, planned_cutover, profile_withdrawal, approval_consumption, preference_change, occurrence_review, occurrence_dismissal, reminder, checkpoint, epoch_renewal, recovery_activation, reconciliation`; phases `intent/commit/abort`, `outcome`, etc.; canonical JSON, HMAC auth tag, hash chain | Writer roles per event in `_ROLES` |
| `RuntimeCustody` | `journal, tip, attestor, operator, receipts, approval_sha256` | Built only by `daily_launcher.provision` |
| Reminder `Claim`/`DeliveryReceipt` | `reminders.py` (legacy/synthetic) and `journal_delivery.py` (release journal path) | A transport returns a receipt only on confirmed acceptance; `NotAccepted` = safe retry; `DeliveryUncertain` = no automatic resend |

## 3. SQL function interfaces the application calls

All are `beta.*`, `SECURITY DEFINER`, first argument pair `(actor bigint, bot_id bigint)` = owner and bot IDs, validated by `beta.ui_owner`. Signatures are from the defining migration.

| Function | Returns | Called from | Defined |
| --- | --- | --- | --- |
| `acquire()` | boolean | startup, both sessions | 0001 |
| `journal_live_gate(actor,bot,pin,mode,op,next_id)` / `live_gate(...)` | bigint cursor (-1 = stop) | every cycle and outbound op; ops `start, check, ack, sendMessage, editMessageText, answerCallbackQuery, reminder` | 0030 / 0005 |
| `recording_ready()`, `recording_claim()`, `reserve_recording(actor,bot)`, `recorded_id()` | boolean / slot row / boolean / bigint | worker and UI reservation budget | 0003, 0004 |
| `ui_reply(actor,bot,req)`, `ui_finish(actor,bot,ticket,ok,msg)`, `expire_callback(actor,bot,ticket)` | ticket uuid / boolean | outbound reservation and settlement | 0002, 0005 |
| `ui_draft_v2(actor,bot,req,title,freq,day,tod,offs[],duration)` | `(proposal, ticket)` | civil preview | 0011 |
| `ui_change_draft_v2`, `ui_change_revision_v2` (expected revision) | `(proposal, ticket, label)` | modify / cancel / replace | replaced in e0034_06 |
| `ui_decide_v2(actor,bot,p,origin,accept)` | `(status, method, ticket, title, day, tod, duration_minutes)` | non-journal decision path | 0011 |
| `journal_approval_binding(...)`, `journal_decide(op,actor,bot,p,origin,accept)`, `journal_replay_decision(...)` | binding jsonb / same row shape as decide | journal-bound approval, replay after outcome | 0019, 0025, e0034_08 |
| `ui_agenda_v2(actor,bot,first_day,last_day,include_elapsed)` | `(title, starts, ends, duration_minutes)` | `/today`, `/upcoming`, clash lookup in previews | 0011, 0027 |
| `ui_availability_v2(actor,bot,window_start,window_end)` | `(starts, ends, unknown_duration)`, window at most 7 days | SCH-08 availability; granted to gateway, tested by `tests/duration_availability.sql`; no Python caller found at base | 0011 |
| `ui_rules`, `ui_rule_page_v2(actor,bot,page)`, `ui_upcoming`, `ui_status`, `ui_projection_conflicts` | rule lists, counts | `/rules`, `/status` | 0006..0015 |
| `ui_draft_generic_lunar`, `ui_draft_lunar_pair`, `ui_matching_lunar_profiles`, `ui_draft_monthly_dashami`, `ui_lunar_preview_source` | proposals and provenance | lunar flows | 0009..0028 |
| `ui_preferences`, `ui_draft_preference`, `ui_decide_preference`, `ui_bind_preferences`, `journal_decide_preference` | preference snapshot, change id | `/settings` and bound defaults | 0013, 0020 |
| `ui_decision_reminders(actor,bot,p)` | `(minutes, reminder_status)` | confirmation text (REM-01) | 0033 |
| `reserve_model_call(actor,bot,pin,call_limit,cost_limit,unit_cost)` / `record_model_usage(...)` | integer sequence / boolean | model budget | 0010 |
| `roll_forward()`, `claim()`, `finish(slot,token,result,chat,msg)` | projection and delivery | worker | 0001, 0011, 0017 |
| `offer_override`, `reoffer_override`, `journal_decide_override`, `ui_conflicts_v1`, `ui_override_disclosure`, `cancel_offer`, `record_inspection` | override offers | conflict router | e0034 |
| `reserve_occurrence_offer`, `journal_decide_occurrence`, `journal_dismiss_occurrence`, `preview_rule_transition`, `apply_rule_transition`, `ui_paused_conflict_rules`, `series_override_revision`, `occurrence_offer_lookup` | review inbox, approve/skip/dismiss, pause/resume | conflict router | e0035 |

Error contract: `42501` privilege/fence, `P0002` missing binding or row, `P2xxx` documented refusals (see [DATABASE.md](DATABASE.md#6-roles-and-what-each-may-do)).

## 4. CLI interfaces (summary)

| Command | Interface |
| --- | --- |
| `python -B -m dincharya.daily_live` | `--authorized-root <abs dir>` `--revision <40 hex>` `--host <docker daemon id>` and optionally `--custody-root <dir> --custody-sha256 <64 hex>` (both or neither). No root means a no-op. Exits `Daily release stopped: <ExceptionClass>`. Normally started by `daily-host.sh` inside the operator container. |
| `scripts/daily-host.sh <commit> <env-file> [daily|bounded] [custody-sha256]` | Host launcher; refuses unclean tree, bad modes, checksum mismatch |
| `python -B tests/run_offline_gates.py [dir ...]` | Default sets `tests`, `tests/panchang`; fails on zero tests or unset kernel |
| `python scripts/regenerate-release-manifest.py [--check]` | Rewrites or verifies `docs/daily-release.sha256` on a clean tree |
| `python scripts/rehearse-release-migration.py capture|verify-restore|migrate|custody|scrub|rehearse` | Plan-digest-gated release rehearsal and migration tool |
| `python scripts/daily-cutover.py baseline|genesis|plan|prepare|prepare-replacement|commit|finish|cancel` | Planned cutover |
| `python scripts/publish-lunar-inventory.py <plan> <owner-approved-plan-sha256>` | Forecast publication |
| `scripts/operations/session.py prepare|approve|start|stop <state>` | Attended session helper |

## 5. Environment variable contract (names only)

| Name | Where | Meaning |
| --- | --- | --- |
| `DINCHARYA_MODEL_MODE` | operator, tests | `mock` default; `live` enables model network when `CI` is unset |
| `CI` | operator, tests | Forces model network off |
| `PYTHONPATH` | operator, tests | `/repo` in the container; `.:tests` for tests |
| `DINCHARYA_PUBLIC_DE440S` | tests | Path to the public DE440s kernel (hash pinned) |
| `REVIEWED_SOURCE`, `OPERATOR_ROOT`, `PG_BOOTSTRAP_FILE`, `DAILY_CUSTODY_ROOT`, `DAILY_JOURNAL_ROOT`, `DAILY_TIP_ROOT`, `DAILY_RECEIPT_ROOT` | compose env file | Host mount sources (mode 0600 file, 0700 directories) |
| `POSTGRES_DB`, `POSTGRES_PASSWORD_FILE` | db container | Bootstrap only |
| `EXECUTIONS_DATA_*` | relay | n8n retention (`ops/daily-relay-executions.env`) |
| `PG*` | forbidden | `daily_launcher.provision` rejects any ambient `PG*` variable |
| `STAGE1_NATIVE_ALLOW`, `PGDATABASE`, `PGUSER`, `PGPORT`, `PGHOST` | native runners | Must equal exact disposable values |
| `M2C_RELEASE_CHAIN`, `M2C_UPGRADE`, `M2C_SHOW`, `M2R_DRY_RUN`, `REV` | native test runners | Select scenario |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_ALLOWED_USER_ID`, `N8N_WEBHOOK_URL`, `DINCHARYA_REMINDER_DSN`, `DINCHARYA_TEST_*` | prototype `telegram-gateway/` only | Not read by the release runtime |

The release runtime reads secrets from files in the authorized root, not from the environment.

## 6. File formats

| File | Format |
| --- | --- |
| `docs/daily-release.sha256` | `sha256sum` text: `<64 hex>  <repo path>` per line, 320 entries at base; verified by `sha256sum -c` |
| `MIGRATION_PINS.txt` | tab-separated `seq, kind (personal/experimental), sha256, file-name`; `#` comments |
| `database/experimental/unified/MANIFEST.sha256` | `sha256sum` format for e0035 |
| `approval.json` | JSON, exactly the `Approval` fields; digest is the release pin |
| `llm.json`, `cloud-live.json`, `compatible.origins` | provider profile; live-cloud consent bound to release and profile SHA; mode 0600 owner files |
| `launch.json` (custody) | canonical JSON, fields `version, revision, host, approval_sha256, epoch, expires_at, journal_root, tip_root, receipt_root`; at most 8192 bytes; digest passed on the command line |
| Authority journal | canonical JSON records, hash chained, segmented with `segments.json` and `replay.sqlite` |
| `tests/**/EXPECTED_LABELS.txt` | sorted PASS labels the native runners must reproduce |
| Evidence | private directories with a `SHA256SUMS` manifest (for example 175 files for `ae68c7f`), not in Git |

## Open inconsistencies

1. `ui_availability_v2` is granted and SQL-tested but no application caller was found; whether SCH-08 is user-visible is unverified.
2. Release code uses `beta.ui_decide_v2` only on the non-journal path; in the journal path `journal_decide` is used. Which path the live system takes depends on provisioned custody.
3. `docs/DAILY_FEEDBACK_RELEASE_2.md` and `docs/M2_API_EFFICIENT.md` describe a default local-Ollama model; the code makes "no provider" the default unless `live` mode.
4. Env var list for scripts under `scripts/` was not exhaustively enumerated; see SCRIPT_REFERENCE.
