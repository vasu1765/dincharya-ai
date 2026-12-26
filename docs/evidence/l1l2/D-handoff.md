# Package D handoff — dedicated Telegram Level 2 automation (offline engineering)

Worktree `/home/vasu1765/dincharya-l1l2-d`, branch `development/m2-l1l2-d-telegram`, base `004fd0a`. Nothing was
committed or pushed. No network, Docker, PostgreSQL, credential, session or personal file was used; no token was read.
**No Level 2 coverage is claimed.** Every Telegram path below is either a fake in tests or a plan step that was not
executed.

## Changed files

New:
- `tools/uat/isolated/telegram/credentials.py`: runtime credential boundary (exact paths, lstat checks, read under
  `RunAuthority` only, `Secret`, redaction, log filter, pins and deny list).
- `tools/uat/isolated/telegram/botapi.py`: bot preflight and postflight (getMe id+username pin, getWebhookInfo with
  no webhook and zero pending updates, non-consuming getUpdates probes, HTTP 409 refusal), method allowlist, redacted
  errors, recipient allowlist.
- `tools/uat/isolated/telegram/userclient.py`: `UserClientAdapter`, lazy `TelethonUserClient` (refuses unauthorized
  sessions, never logs in), and `Driver` (budgets, retrieval plan, serial correlation, nonces, ledger, STOP and
  deadline, no retry, declared duplicate/stale/wrong-origin presses, platform refusal kept distinct from uncertain).
- `tools/uat/isolated/telegram/e2e.py`: manifest validation, `telegram-e2e` plan template and approval digest,
  two-factor gate, `Executor` over injected ports, independent oracle SQL.
- `tools/uat/isolated/telegram/live.py`: real ports (`DockerStack`, `PsqlOracle`, `DockerFaults`, `run_live`). Not
  executed; two steps are blocked (see Blockers).
- `tools/uat/isolated/telegram-e2e-manifest.json`: the Level 2 manifest (24 cases, 4 runs).
- `tools/uat/isolated/NATIVE-TELEGRAM.md`: runbook, exact commands, consolidated owner provisioning list.
- `tests/test_uat_isolated_telegram_e2e.py`: 34 offline tests, all with fakes.
- `docs/evidence/l1l2/D-gateb-audit.md`: PR42/44 runner and Gate B audit (reuse/reject/fixed, with test names).
- `docs/evidence/l1l2/D-handoff.md`: this file.

Modified:
- `tools/uat/isolated/telegram/logic.py`: additive only. Adds `finite_timestamp`, `SerialTurn` and
  `SerialCorrelator`; the existing classes are unchanged.
- `tools/uat/isolated/__main__.py`: adds `plan --plan-mode telegram-e2e` and binding arguments. `telegram-e2e` still
  exits 2 without bindings, 64 on gate refusal and 65 on a blocked step.
- `tools/uat/isolated/LIVE-PLAN.md`: a pointer section was appended.

No migration SQL, accepted manifest, fixture or evidence file was changed.

## Design

* **Credentials:** token at `$HOME/.local/state/dincharya-acceptance/bot.token`. MTProto credentials
  (`mtproto.json`) and the test-user session (`test-user.session`) are in the same 0700 directory; deny pins are at
  `$HOME/.config/dincharya-acceptance/deny-pins.json`. Each file needs mode 0600, one link, owner uid, bounded size
  and must be outside Git. Files are read with O_NOFOLLOW plus an inode re-check, and only while the approval digest,
  candidate and window (at most 2 h) are active. The token prefix must equal the numeric bot pin. Values live in
  `Secret` objects that cannot be printed, pickled or copied. `redact` removes `/bot<token>` path segments,
  token-shaped values and api_hash-shaped values, and a logging filter covers httpx, httpcore, telethon and urllib3.
  The token reaches the application only as `session/bot.key` (0600, created exclusively, unlinked at stop). It
  never appears in argv, environment variables or logs.
* **No other consumer:** three layers. The owner rotates the token; `getWebhookInfo` must show `url==""` and
  `pending_update_count==0`; then three non-consuming `getUpdates` probes, where HTTP 409 means refuse. The postflight
  repeats these checks after the application stops.
* **Correlation:** the application never threads replies, and the bot and user see different message ids. A turn is
  therefore serial and anchored to the database: one open turn; each message must be strictly newer, from the pinned
  bot and chat, with a finite timestamp inside the window and an unused id and nonce. Observed messages and edits
  must equal the newly settled `beta.ui_call` rows (reminders: `slots_sent`). Any unknown message makes the turn
  `uncertain` and stops the run. Late replies are detected and never resolve a turn.
* **Evidence:** every live case asserts oracle deltas, including the exact `cursor` (inbound update count), plus the
  tagged rule identity where declared, plus the classified delivered Telegram replies and edits. Fake ports produce
  `FAKE-PASS`, and `level2_pass` needs every port to be live.
* **Manifest coverage:** civil daily, weekly, yearly and monthly; lunar withheld, schedule approve and lifecycle;
  civil and Panchang lookups; preference offsets; clarification; approve and reject; modify and cancel; pause and
  resume; conflict disclosure and override; expiry; stale, duplicate and wrong-origin callbacks; foreign actor
  (`offline-negative-evidence`, never counted); actual reminder delivery and receipt with duplicate suppression; late
  reply (pause fault); pre-send transport failure (egress disconnect); unknown outcome (kill while the slot is
  `sending`). Every case maps to existing L1 ids.
* **Plan:** the template binds the manifest SHA-256, the 56 pinned migrations reused from the native lunar plan,
  identities as placeholders, the recipient allowlist (test user only), the network allowlist (api.telegram.org plus
  Telegram MTProto DCs and CIDRs only), the window, budgets (run maximum 40 messages and 30 callbacks), stack phases,
  oracle SQL, fault rules and cleanup. The approval digest also binds the candidate, bot id, test-user id, window and
  run.

## Tests

`PYTHONDONTWRITEBYTECODE=1 ~/venvs/m2-context-safe/bin/python -B -m unittest discover -s tests`:
**1278 total, 1268 pass, 10 skipped, 0 failures, 0 errors.** The baseline was 1244 tests with 10 skips; this package
adds 34 new tests. `scripts/check-safe-source.py` passed on every new or changed code and JSON file.

## Digests (this working tree, uncommitted)

* Manifest `tools/uat/isolated/telegram-e2e-manifest.json`: `5bec3afb79ac4b732b23885f8050a9e9e0880f07514bd52435a268ebdb9134f0`
* `telegram-e2e` plan template digest: `2d09597c99330d427959a019d2f9f8917e38fec065bb408cf3d8fefea777f3b1`. This is
  taken from `python -m tools.uat.isolated plan --plan-mode telegram-e2e`. It changes if the lunar fixture blocker
  appears after the fixture window, or if any pinned input changes.
* The approval digest is computed per run from the committed candidate and the owner's bindings; none was issued.

## Blockers

1. **No dedicated Telegram test-user identity.** There is no test account, my.telegram.org api_id/api_hash or
   owner-logged-in session. This is the single precise Level 2 blocker; owner items are in `NATIVE-TELEGRAM.md`.
2. **Bot token rotation and provisioning** at the exact path, plus independent verification of the numeric bot id
   (owner).
3. **Stack arm `synthetic-authority`** depends on Package A's adopted planned-cutover authority path. It is never
   replaced by direct authority inserts.
4. **Stack `start-relay`:** the dedicated synthetic relay install is not yet ported to the telegram label. It is
   refused with `Blocked`.
5. **Lunar Level 2 cases** need the lunar fixture pack published inside its clock window (expires 20 Dec 2026
   00:00 IST) or a refreshed, reviewed window.
6. **Separate exact network grant** for each run digest and window.

## Open risks

* Several case texts and receipt patterns are inferred, not replayed on the real dispatcher. This covers: modify
  phrasing (`Move my review … to 8 AM`), `Pause/Resume my daily call …`, the conflict-preview class, the rule-list
  `Cancel N` labels and numbering, the `/paused` reply, and lunar "first occurrence" text. The texts are confirmed only
  against `daily_review.py` literals. They should be checked by an offline dispatcher replay or the L1 harness before
  any grant.
* Oracle SQL is written from the migration schema but has not been executed against PostgreSQL. This includes the
  `beta.lunar_generic_rule.proposal` join and `beta.live_release.cursor_id`.
* Telegram may refuse duplicate or stale presses after an edit removes the keyboard (`DATA_INVALID`). The press is
  then recorded as platform-refused, and application-level handling stays covered only by L1.
* Host egress filtering (Telegram-only), docker `--env-file /dev/stdin` behaviour, and the host user-client process
  are trusted host controls that need native verification.
* The fault cases (`presend`, `unknown`) end the application process. Each needs its own fresh stack and digest, and
  reconciliation after `unknown` remains owner-gated.
* The existing `config.validate` refuses `~/.local/state` token paths. Level 2 uses `credentials.py` instead, and
  `config.py` was left unchanged.

## Remediation cycle 1 (Codex review of `6a60fdd`, CHANGES-REQUIRED: 4 Blocker, 8 High)

One consolidated correction batch, offline only (no commit, no network, Docker, PostgreSQL, credential, session or
token file; no migration SQL or accepted evidence touched). The review is in `D-review-codex-cycle0.md`.
Statements earlier in this file that conflict with this section are superseded by it (in particular the 34-test
count, the old digests, the `/start` provisioning step, the descriptive network allowlist and `level2_pass`).

New files: `tools/uat/isolated/telegram/boundary.py` (egress readback verifier), `receipts.py` (row-level oracle and
per-turn receipt binding), `host.py` (export-only host driver). Changed: `credentials.py`, `botapi.py`,
`userclient.py`, `e2e.py`, `live.py`, `logic.py` (additive section only), `__main__.py`, the L2 manifest,
`NATIVE-TELEGRAM.md` and `tests/test_uat_isolated_telegram_e2e.py`.

| # | Sev | Fix | Tests (`tests/test_uat_isolated_telegram_e2e.py`) |
|---|---|---|---|
| 1 | Blocker | The launcher refuses unless the checkout is clean (tracked and untracked) at exactly the candidate. It requires an owner-prepared tmpfs run root, exports the verified commit tree into `<root>/source`, and `execve`s `python3 -I -B <root>/source/.../host.py` with a minimal environment. `host.py` refuses unless it runs isolated from that export. It reads the manifest bytes once, and `e2e.build_plan(source, raw)` returns plan and manifest from those bytes. The migration chain and rehearsal come from the export. `credentials.consume_grant` atomically renames the owner's single-use `grants/<digest>.grant` into `grants/consumed/<digest>` before any credential or network use. The grant is never restored, and an existing consumed marker refuses the digest, also after an uncertain attempt. | `LauncherAndHost.test_launcher_requires_clean_candidate_checkout_and_tmpfs_root`, `.test_launcher_exports_the_candidate_and_execs_the_isolated_host`, `.test_host_refuses_to_run_outside_the_isolated_export`; `ManifestAndPlan.test_plan_is_built_once_from_the_given_bytes`; `CredentialBoundary.test_grant_is_consumed_atomically_once_and_never_restored` |
| 2 | Blocker | Live execution stays fenced. `live.prerequisites` (lunar-fixture, start-relay, synthetic-authority, custody, plan blockers) raises `Blocked` (exit 65) after the gate and BEFORE the grant or any credential. Fixes: the runner contract `(rc, out)` with non-zero refused; `render` treats only `{UPPER}` template placeholders, so `{{.ID}}` passes; an `approval-file` step writes and re-reads `approval.json` against the pins; the release helper's SQL is piped into psql; custody is an explicit fenced step. A command-recording test runs the real `DockerStack` provision sequence up to the fence. | `LivePathFence.test_run_live_refuses_without_gate_and_blocks_before_the_grant`; `RealPortsWithRecordedCommands.test_provision_records_the_exact_rendered_sequence_until_the_fence`; `ManifestAndPlan.test_docker_format_strings_render_and_template_placeholders_refuse`; `BotSide.test_approval_file_binds_the_granted_pins` |
| 3 | Blocker | `boundary.verify_ruleset/verify_readback` accept only one `inet` output chain with policy drop, loopback, established/related and `ip daddr <approved> tcp dport 443`, with the destination set equal to the approved set. For the client (driver netns), the readback inode must equal `/proc/self/ns/net`, verified before the grant. For the application, the ruleset is applied and read back via the plan's `nsenter`/`nft` steps, and its PID namespace must differ from the driver's. The Bot API preflight and postflight run inside the confined application container (`--add-host` pin, `--dns 127.0.0.1`); the host opens no Bot API connection. The plan binds the MTProto DCs, CIDRs, ruleset template, lunar fixture pins and fixture clock. The approval digest binds `bot_api_ipv4` and `drain_start`. `main` is refused outside the fixture clock. Telethon refuses a session whose DC endpoint is not approved. Applying the boundaries needs owner host controls (runbook 10–12): **plan step, not executed**. | `NetworkBoundary.*` (4 tests); `ManifestAndPlan.test_plan_template_digest_bindings_and_gate` |
| 4 | High | `credentials.open_private` validates at open time via a directory fd (`O_DIRECTORY\|O_NOFOLLOW`, owner, 0700) and `openat` with `O_NOFOLLOW` plus fstat (regular, owner, 0600, nlink 1, size). It reads exactly that inode, for the token, MTProto, deny pins, session and grant. The session is deserialized into memory (`read_session`) and given to Telethon as a `MemorySession`; it is never reopened by path. `RedactingHandler` is the only handler on the transport loggers (`propagate=False`). Child loggers reach it, and it never formats tracebacks or stack info. The PostgreSQL secret is a tmpfs file (`POSTGRES_PASSWORD_FILE`, `--user UID:GID`), not env. Bot API errors are fixed codes (`fixed_error`); the token appears only in the request URL inside `BotApi.call`. | `CredentialBoundary.test_open_time_checks_fail_closed`, `.test_open_time_check_catches_a_swap_after_the_stat`, `.test_deny_pins_use_the_open_time_boundary`, `.test_mtproto_and_session_are_read_once_into_memory`; `SecretAndRedaction.test_redacting_handler_covers_child_loggers_and_never_prints_tracebacks`; `BotSide.test_transport_errors_are_fixed_codes_and_methods_allowlisted`; `RealPortsWithRecordedCommands.test_provision_records...` (no `POSTGRES_PASSWORD=`) |
| 5 | High | Preflight uses three 25 s non-consuming long-poll probes. A 409, transport error or returned update makes exclusivity UNRESOLVED, and the run is refused. Exclusivity also requires the grant's rotation (at most 7 days) and custody attestation. Postflight reports `resolved`/`unresolved`, never "none" by assumption. `/start` was removed from provisioning; an owner-granted, digest-bound `drain_start` consumes only the test user's exact `/start`, then requires an empty queue. `approval.json` and `beta.authority` are checked against the pins before arming. | `BotSide.test_preflight_requires_long_poll_probes_and_exact_identity`, `.test_preflight_refusals_and_unresolved_consumers`, `.test_start_drain_consumes_only_the_test_users_start`, `.test_postflight_reports_resolved_or_unresolved`, `.test_approval_file_binds_the_granted_pins` |
| 6 | Blocker | `Driver.reconcile()` before every send, press and await: any unattributed row above the high-water mark stops the run. Rows carry the actual peer (`PeerUser`) and sender, both checked. `receipts.bind_message/bind_callback/bind_delivery/bind_quiet` bind each turn to exactly one processed update (`cursor_after == U+1`, or exactly one increment for callbacks). New `ui_call` rows must be `received` for the recipient and tied to the pressed proposal, rule or offer. `SerialCorrelator.close` closes only when the observed ids equal the receipt ids. The nonce, anchor, update and receipt ids go into the executor ledger. **Runtime equality check:** the first reply-bearing turn must show observed ids equal to `ui_call.message` ids; otherwise the run stops INCONCLUSIVE (`check_domain`), with no count fallback. | `DriverRules.test_reconcile_before_each_action_stops_on_unattributed_messages`, `.test_actual_chat_and_sender_are_checked`; `SerialCorrelation.test_unthreaded_serial_attribution_is_exact_and_receipt_bound`; `ReceiptBinding.test_message_turn_binds_exactly_one_update_and_its_receipts`, `.test_callback_turns_and_platform_refusals`; `ExecutorWithFakes.test_unequal_message_id_domains_stop_the_run_inconclusive`, `.test_extra_unjournaled_message_after_proof_fails` |
| 7 | High | Each turn has one `TurnRecord` with a hard deadline, poll count and interval fixed at open; repeated `collect` calls continue it. Await turns use a declared `AwaitPlan` (at most 60 polls, at most 1000 s, interval at least 15 s). Every RPC timeout is bounded by the remaining time, and a result returned after the deadline is discarded (turn uncertain). A turn closes only after a full quiet period; otherwise it is uncertain. The correlator has 0 s future skew. Edit dates must be between the original date and now. `verify_evidence` rechecks every evidence id (chunked) at run end. | `DriverRules.test_one_cumulative_budget_hard_deadline_and_full_quiet_period`, `.test_fetch_returning_after_the_deadline_is_discarded`, `.test_future_dates_and_invalid_edit_dates_stop`, `.test_evidence_recheck_detects_later_edits`, `.test_evidence_recheck_is_chunked_and_covers_every_id` |
| 8 | High | A preview proposal must be created by that exact update and appear among the receipt ids. It must not have been seen earlier in the run. It is checked against the declared `at` (and `date`) in both the text and the DB row; every manifest preview declares them. Structural classes: `rules-page`, `paused-page` and `conflict-preview` (exact label, data and last-page Approve shape, bound to exactly one new `override_offer`). The conflict case presses `conflict-approve`. **Real dispatcher replay:** `LiveReview.rule_page`/`paused_rule_page` and `render_pages` + `make_callback` are run offline and classified. | `DispatcherReplay.test_real_rule_page_and_paused_page_classify_structurally`, `.test_real_conflict_disclosure_page_classifies_structurally`; `ExecutorWithFakes.test_reused_preview_and_wrong_datetime_fail`; `ManifestAndPlan.test_manifest_maps_every_case_and_covers_every_category` |
| 9 | High | `receipts.SNAPSHOT_SQL` is one read-only `SELECT json_build_object` of row-level tables. The lunar join is `ON p.id=r.rule`; also included are the cursor, `ui_call`, proposal, `ui_change`, occurrence, slot, `beta.attempt`, journal reservation/outcome, offers and authority. It provides exact processed-update identity, unchanged unrelated proposals, receipts and slots, and binds a reminder to the captured rule's slot (chat, message == observed id), its `beta.attempt` and, where present, the journal outcome. Counts are derived from the snapshot. | `ReceiptBinding.test_snapshot_sql_uses_the_rule_key_and_is_read_only`, `.test_delivery_is_bound_to_slot_attempt_and_journal`, `.test_message_turn_binds...` |
| 10 | High | Faults return verified read-backs: `State.Paused`, network membership, and `State.Running=false` with the slot still not sent. Presend is applied only while the slot is pending at least 30 s before due, and requires `attempts >= 1`, nothing sent, a quarantined state, and no sent journal outcome. Unknown-outcome kills only while the captured slot is `sending`, then records 0 or 1 observed deliveries (no quiet-wait rejection). Late reply requires a verified pause and unpause, and the late message equals the settled receipt of that same update. Otherwise the case is `INCONCLUSIVE-FAULT`, reported separately from FAIL. | `ReceiptBinding.test_fault_outcomes_distinguish_inconclusive`; `ExecutorWithFakes.test_faults_that_do_not_take_effect_are_inconclusive`, `.test_full_fake_journeys_bind_every_turn_and_are_never_level2` |
| 11 | High | `e2e.provenance` decides once, from exact runtime types (`type() is`) and `live.RUNTIME_TOKEN`, which only `run_live` passes. There are no mutable `live` flags, and fakes and subclasses are `fake-transport` (`FAKE-*` states). `PLATFORM-NEGATIVE` and `OFFLINE-NEGATIVE` are distinct outcomes. Per-run summaries have only `run_verdict`. `e2e.level2_verdict` is the sole Level 2 verdict: it needs all three mandatory profiles, live provenance, COMPLETE, and an application PASS in every required category except offline-only `foreign-actor`. | `ExecutorWithFakes.test_provenance_requires_exact_runtime_types_and_the_runtime_token`, `.test_level2_verdict_is_aggregate_only`, `.test_platform_refusals_are_platform_negative_not_pass`, `.test_offline_negative_case_is_labelled_and_never_counted` |
| 12 | High | Secrets (`bot.key`, role keys, PG password file) live only in the tmpfs run root (mountinfo-verified) and are unlinked in a `finally` block regardless of stop failures. Teardown removes only recorded container/network ids whose run label reads back as this nonce, after the pre-run label inventory was empty. It reports counts and a fixed status (`clean`, `label-mismatch`, `missing-object`, `remove-failed`, `residual`). The rules cleanup reports owned/foreign counts, never titles. | `RealPortsWithRecordedCommands.test_stop_unlinks_secrets_even_when_the_container_stop_fails`, `.test_teardown_removes_only_recorded_ids_with_this_runs_label`; `LivePathFence.test_root_must_be_owner_only_tmpfs_with_exact_contents`; `ExecutorWithFakes.test_cleanup_reports_counts_never_titles` |

Open after cycle 1 (with reason):
* Every finding is fixed in code and tests. The parts needing real network, host privileges or PostgreSQL are fail-closed checks plus **not-executed plan steps**:
  * the client and application `nft` boundaries, which need owner host controls (finding 3);
  * PostgreSQL 17 under `--user UID:GID` with `POSTGRES_PASSWORD_FILE` (finding 4);
  * the dispatcher's DB-backed pause, resume and conflict flows (finding 8; only the renderers were replayed offline);
  * the snapshot SQL against PostgreSQL (finding 9);
  * Telegram message-id domain equality (finding 6), which stops INCONCLUSIVE if false.
* The live path remains fenced (exit 65) by the four prerequisites until Package A authority/custody, the relay port and fixture publication land.
* Provenance is a code-review boundary (exact types plus the runtime token object), not a defence against malicious code in the same interpreter.
* Telegram may refuse stale or wrong-origin presses at platform level. Those categories then remain `platform_only`, and the aggregate verdict stays NOT-PASSED until an owner decision.

Cycle-1 results:
* Full suite (`~/venvs/m2-context-safe/bin/python -B -m unittest discover -s tests`): 1314 run, 1304 pass, 10 skipped, 0 fail. This file has 70 tests (was 34); the earlier baseline was 1278.
* `scripts/check-safe-source.py` passed on all 13 changed or new source and doc files.
* Template digest: `261c00ea1b0f15cd036ffdd56e9501b9a313b7d6a8cb9e7393f38e22b6160073` (plan v2, 56 migrations).
* Manifest sha256: `cd0eb6976a71d1cfe94daf4f947f185847f4aecbfa275db62aa273137b7e76eb` (version 2, 24 cases).

## Cycle 2

Implementer: Claude, remediation cycle 2 of 3, on top of `fcac9ac`. Nothing was committed or pushed, and no Docker, PostgreSQL, network, credential or session file was touched. Everything that needs host privilege, real network or PostgreSQL is a fail-closed check plus a **not-executed** plan step. No live coverage is claimed.

| Item | Fix | Test(s) or status |
|---|---|---|
| D1 (Blocker) | The generic `sudo nsenter ... nft -f -` is gone from the plan, runbook and sudoers. New `telegram/netns_helper.py` (standard library only; installed root-owned as `/usr/local/libexec/dincharya-l2-netns`; sha256 bound into the template digest and re-checked by `live.check_helper`). Exactly three argument vectors, each exiting 64 otherwise: `apply app\|post CID NONCE BOT_IPV4 CHALLENGE`, `readback app\|post CID NONCE CHALLENGE`, `readback client CHALLENGE`. Fixed policy, no caller-supplied rule text, PID or path. The helper independently checks daemon id, container id, run label, image, name, cgroup and PID stability. It opens `/proc/<pid>/ns/net` once and enters nft only via `nsenter --net=/proc/self/fd/N`, so nothing is flushed outside the verified namespace. The init and driver namespaces are refused. Owner sudoers line (also printed as `privileged_helper.sudoers`): `<run-user> ALL=(root) NOPASSWD: /usr/local/libexec/dincharya-l2-netns apply app *, ... apply post *, ... readback app *, ... readback post *, ... readback client *` | `PrivilegedHelper.test_apply_verifies_everything_then_applies_only_the_pinned_policy_through_the_open_handle`, `.test_every_independent_check_refuses_before_anything_is_applied`, `.test_only_three_exact_argument_vectors_run_anything`, `.test_client_readback_is_of_the_callers_own_dedicated_namespace`, `.test_helper_constants_are_the_single_pinned_values_and_the_plan_binds_the_helper`, `.test_installed_helper_must_be_root_owned_unwritable_and_byte_identical`. Execution of the helper, nft and sudo: not executed |
| D2 (Blocker) | Fresh privileged readback bound to the open namespace handle, never saved JSON (`client-boundary.json` was removed). `boundary.verify_fresh_readback` requires an exact field set, an equal random challenge, an age of at most 30 s, container, nonce and PID equal to the host's own expectation, the helper's own namespace equal to the driver's, and a target namespace different from it. The app policy pins Bot API:443, its own PostgreSQL:5432 and its own relay:5678, with addresses derived by the helper from this run's labelled containers and independently by the host (`pg-ip`/`relay-ip` steps). The effective policy is read back again after `connect-egress` and the attach check (`app-boundary-readback`). | `NetworkBoundary.test_default_deny_readback_is_verified_exactly`, `.test_readbacks_are_fresh_challenge_bound_and_namespace_bound_never_saved_json`, `.test_destinations_must_be_public_telegram_ipv4_or_private_unicast`, `.test_rendered_ruleset_matches_the_verifier_shape`; `PrivilegedHelper.*` (plan order apply, attach, attach check, readback). Real nft readback: not executed |
| D3 (High) | `receipts.UpdateLedger`: unique claims, first claim any id at or above the starting cursor, each later claim exactly previous + 1, `cursor_after == claim + 1`. It replaces case-level cursor subtraction. `check_unrelated` now covers inserted as well as changed rows (slot, attempt, delivery_reservation, delivery_outcome, lunar_rule, ui_change, offer, offer_delivery, sent-outside-delivery). `delivered_slot` joins the delivery to the exact occurrence instant, offset minutes and attempt, with a single sent outcome and no other. | `ReceiptBinding.test_processed_updates_form_an_exact_ledger_not_a_cursor_difference`, `.test_inserted_unrelated_rows_fail_exactly_like_changed_ones`, `.test_delivery_is_joined_to_the_exact_occurrence_offset_and_attempt`; `ExecutorWithFakes.test_a_skipped_update_breaks_the_exact_ledger_and_stops_the_run` |
| D4 (High) | Neutral lunar title `L2 Orbit {tag}` (the withheld case keeps `L2 Moon {tag}`; lifecycle match `Orbit {tag}`); the parser refuses `Vrat`/`Fast`/`Festival`. Every replayable manifest send text is replayed through the real `LiveReview.message` offline, asserting the reply class and the exact frequency, date and time that reach `reserve_preview`. A table lists every non-replayable step with its reason. Real mismatches found and fixed in the manifest: the yearly text is now `every year on 07-15`; the bare-time clarify step was dropped (messages 2, cursor 3); modify is now the real flow (`/rules`, `Modify n`, `Replace with Schedule ...; none`, preview, confirm). The lunar chain is replayed through the real lunar parser. | `DispatcherReplayOfManifest.test_every_replayable_manifest_request_gets_the_declared_reply_class_date_and_time`, `.test_the_clarification_is_answered_by_one_complete_request_not_a_bare_time`, `.test_yearly_request_uses_the_numeric_spelling_the_application_accepts`, `.test_lunar_requests_use_a_neutral_title_and_replay_through_the_real_lunar_parser`, `.test_lunar_date_spec_is_structural_never_a_festival_word`. Open: the replay of `/rules`, `/paused`, the replacement step, Panchang lookup and conflict disclosure needs PostgreSQL or the calendar service (excused in the table) |
| D5 (High) | `Driver.establish_baseline`: one bounded read-only fetch at `open()`; the rows must be in the pinned chat, with the user or bot as sender, finite and non-future, and no bot row dated inside this run's window. It sets the high-water mark, so earlier history is neither attributed nor reused. Each turn has its own `floor`. | `PreflightBaselineAndWindows.test_baseline_is_a_bounded_read_only_high_water_that_older_history_stays_below` |
| D6 (High) | The postflight runs after the application stops, in its own `-post` container (egress bridge only, only `bot.key`, helper-applied Bot API-only policy, fresh readback). It is independent of the stopped application and its worker. Failures are `unresolved`, and every secret including `post/bot.key` is unlinked in `finally`. | `PostflightIsolationAndFaultHandles.test_postflight_runs_in_its_own_bot_only_container_after_the_application_stops`, `.test_stop_with_a_failing_postflight_is_unresolved_and_still_unlinks_every_secret`. The container itself: not executed |
| 1 (partial) | `host.git_tree_id` recomputes the git tree id of the export. `host.py --tree` (resolved by the launcher from `<candidate>^{tree}`, bound into the approval digest) refuses with exit 64 if it differs. `consume_grant` is a no-replace `link`, followed by a re-read of the marker through the directory fd. It requires the validated inode and identical bytes, then unlinks the source. A swap leaves the digest consumed and refuses. | `ExportTreeGrantAndRecovery.test_git_tree_id_matches_git_for_files_modes_and_nested_directories`, `.test_grant_consume_never_replaces_and_detects_a_swap_after_validation`; `LauncherAndHost.test_launcher_exports_the_candidate_and_execs_the_isolated_host`; `StepGrammarAndPlanRefusals.test_the_plan_digest_and_the_approval_digest_cover_the_helper_the_manifest_and_the_tree` |
| 5 (partial) | `botapi.preflight_report` validates identity then webhook first. A mismatch is `halted` before any drain or probe. The drain happens only if granted and re-reads the webhook. The whole preflight has one budget (`PREFLIGHT_BUDGET_S = 150`, also the step timeout), and a probe that cannot fit is skipped (`halted: budget`). `evaluate_preflight` refuses a halted report. | `PreflightBaselineAndWindows.test_identity_and_webhook_are_validated_before_any_drain_or_probe`, `.test_the_whole_preflight_has_one_full_budget_and_a_step_timeout_that_covers_it` |
| 6 (partial) | Each send reconciles and then takes `floor = high_water`, so the post-send fetch starts exactly there (a message arriving across the send is seen). Binding to the gateway's durable inbound identity is the processed update id, because the schema has no inbound message-id table: ledger entries carry turn, nonce, anchor id and update. A new proposal's title must also contain this run's tag. | `PreflightBaselineAndWindows.test_baseline_...`; `ExecutorWithFakes.test_full_fake_journeys_bind_every_turn_and_are_never_level2`. Open: the inbound identity cannot be stronger than the update id until the schema offers it |
| 7 (partial) | `wait` steps use `collect(full_window=True)`: they never return early, and a change inside the final quiet period leaves the turn uncertain. Before a passing verdict, `user.reconcile()` and `user.verify_evidence(...)` run over every evidence id. Late messages recorded by `drain_unattributed` are known ids, so they no longer trip the final reconcile. | `PreflightBaselineAndWindows.test_a_declared_wait_observes_its_whole_window_and_a_late_message_is_known_not_a_surprise` |
| 8 (partial) | Every manifest preview declares `at` and a `date` spec (`DATE_SPEC`, resolved by `expected_date` to the first future date). Cancel and transition previews are bound to their `ui_change` target with no own date. A proposal is bound to its message exactly: created by this update, a single `ui_call` sendMessage row naming it, with `message == observed id`; for conflicts also `offer.preview_call` equals that call. | `StepGrammarAndPlanRefusals.test_preview_without_a_date_or_with_a_free_form_date_is_refused`, `.test_date_specs_resolve_exactly_and_are_the_first_future_occurrence`; `ManifestAndPlan.test_manifest_maps_every_case_and_covers_every_category`; `ExecutorWithFakes.test_reused_preview_and_wrong_datetime_fail` |
| 10 (partial) | A fault returns a lease (`receipts.lease_of`: slot, attempt counter, attempt rows, reservation operations). Presend is proven only by exact new attempt rows without chat, message or sent outcome on that slot. Unknown outcome needs the lease taken while `sending`, then the `recover` action calls `faults.recover`. `recovered_presend` requires a later attempt to deliver the same slot once; `recovered_terminal` requires `uncertain`, no resend and at most one observed delivery. The manifest has the `recover` action in both fault cases. | `ReceiptBinding.test_fault_outcomes_bind_to_the_exact_lease_and_distinguish_inconclusive`; `ExecutorWithFakes.test_recovery_that_is_not_verified_or_not_terminal_is_inconclusive_never_a_pass`, `.test_a_fault_without_a_lease_is_inconclusive`; `PostflightIsolationAndFaultHandles.test_fault_handles_bind_the_lease_and_recover_only_what_is_verifiable`. **Open:** `kill-application` recovery needs a re-confined restart and an owner-gated worker reconciliation. `DockerFaults.recover("kill-application")` therefore returns unverified, so that case ends INCONCLUSIVE-FAULT (never a pass) until an owner step exists |
| 11 (partial) | `level2_verdict(summaries, manifest, *, binding)` checks, per mandatory run: result ids equal the manifest run order and declared `case_order`; passing states only; category and evidence equal the manifest; live provenance; cleanup recomputed from the report (foreign rules 0, postflight resolved, secrets removed, teardown clean) rather than a verdict field; candidate, manifest sha, run and a unique approval digest; a consecutive update ledger. A zero-case summary fails. | `ExecutorWithFakes.test_level2_verdict_is_aggregate_only_and_validates_exact_cases_cleanup_and_bindings` (23 mutations) |
| 12 (partial) | `live.check_root` checks the opened directory descriptor (`O_NOFOLLOW`, owner, mode, `fstatfs` tmpfs, expected listing) in addition to the lexical mountinfo. The daemon id is rechecked before the postflight and before teardown (`daemon-mismatch` removes nothing). `credentials.RecoveryRecord` writes the owner recovery record `recovery/<digest>.json` (ids and label only, 0600, written through dir fds) after every creation and at teardown. | `LivePathFence.test_root_must_be_owner_only_tmpfs_with_exact_contents`; `ExportTreeGrantAndRecovery.test_recovery_record_is_owner_only_written_through_descriptors_and_current`, `.test_teardown_checks_the_daemon_again_and_records_the_residue`. Open: an automated recovery tool is not written (the owner removes the recorded label-checked ids by hand) |

Still open or not executed, with reasons:
* Not executed (host privilege, real network, PostgreSQL): helper install and sudoers, nft application and readback, namespace entry, `fstatfs` on a real tmpfs, the `-post` container, the recovery directory, `docker network connect/disconnect`, the snapshot SQL, PostgreSQL 17 flows, and the DB-backed dispatcher routes.
* The relay port 5678 is pinned in the app policy, but `start-relay` stays an open prerequisite, so the live path is still fenced at exit 65 (`PREREQUISITES_OPEN`).
* Provenance is still a code-review boundary, not a defence against malicious code in the same interpreter.
* Stale and wrong-origin presses Telegram refuses at platform level stay `platform_only`, so the verdict stays NOT-PASSED until an owner decision.

Results:
* Full suite (`PYTHONDONTWRITEBYTECODE=1 ~/venvs/m2-context-safe/bin/python -B -m unittest discover -s tests`): 1345 run, OK, 10 skipped, 0 failures (baseline 1314). `tests/test_uat_isolated_telegram_e2e.py` has 101 tests (was 70).
* `scripts/check-safe-source.py` passed on every changed or new file: the 11 modified Python and manifest files, `netns_helper.py`, `NATIVE-TELEGRAM.md` and the test file.
* New template digest: `33bb62735a47372f918e954c02fbf959d4d19fefa4653f32f69ff0c5ab9f7d0d` (was `261c00ea...6160073`).
* New manifest sha256: `dd6ab4f53fbf7b34217b80cc47d67bb46bb2259fd4ecbf753951d96129ec07bd` (version 3, 24 cases; was `cd0eb697...e76eb`).
* Helper sha256: `6ce9147b4d34ba9463b1939e8492ef2c085a8459f0b78d90db82fefb3d03af9c`.
* Runbook updated: `tools/uat/isolated/NATIVE-TELEGRAM.md` (helper install and sudoers, no `client-boundary.json`, recovery directory, `--tree`, `-post` container).

## Cycle 3 (final)

Offline only; nothing committed, pushed, executed natively or networked. Full suite 1361 tests OK (10 skipped); e2e test file 117 tests (101 at cycle 2). check-safe-source passed on all 11 changed files.

Digests: template `10260169ad010924cd9f3b416a2d9f990b704cdf7ac86b25207285f5ec0bd078`; manifest (v4) sha256 `938ce7b9eb2bed31b9530c162ddf4fc6c00aa22890e33e8c308c023dc56abcde`; helper sha256 `a13bf07fdaf697da7a8db28aa5eb935b336ecf67dd5477b7bf7a1b87a61280b0`.

| Finding | Status | Evidence (tests in tests/test_uat_isolated_telegram_e2e.py) |
|---|---|---|
| F1 shebang | CLOSED offline | `#!/usr/bin/python3 -IB`; `PrivilegedHelper.test_the_installed_entry_point_really_starts_with_its_single_interpreter_argument` executes the file as a subprocess (exit 64, "refused") |
| F4 startup STOP | CLOSED offline | host-only `root/HOLD` removed at `start-application`; `session/STOP` is only the operator stop; `StartupFenceAndOperatorStop.*` (real Driver + real stack step) |
| F2 helper authority | CLOSED offline, native residual | root-owned per-run `/etc/dincharya-l2-netns/<nonce>.auth` (nonce, daemon, digest, bot ip, expiry<=3h, client netns inode); pinned container/PID/starttime/netns state file; dedicated `table inet l2` (no flush ruleset); narrowed sudoers; client readback takes nonce. `PrivilegedHelper.test_every_independent_check_refuses_before_anything_is_applied`, `test_a_role_is_pinned_to_its_first_container_and_namespace`, `test_client_readback_is_of_the_runs_dedicated_namespace_named_by_the_authorization`, `test_only_five_exact_argument_vectors_run_anything`, `test_the_run_is_authorized_by_the_owners_record_documented_in_the_runbook` |
| F3 flows/reconnect | CLOSED offline, residual below | ct established/related removed and now forbidden by the verifier; later readbacks must keep the first netns inode; recovery = pause, connect, `reverify_app`, unpause (stays paused on failure). `CycleThreeResidualGuards.test_no_connection_state_exception_exists_and_a_later_readback_must_keep_its_namespace`, `PostflightIsolationAndFaultHandles.test_fault_handles_bind_the_lease_and_recover_only_what_is_verifiable` |
| F5 postflight | CLOSED offline | `test_a_killed_application_does_not_stop_the_postflight_and_the_key_comes_last`, `test_a_running_application_is_waited_for_and_stopped_first`, `test_a_failed_post_policy_leaves_the_key_unexposed_and_the_postflight_unresolved`, `test_post_key_refuses_before_a_verified_post_boundary`, `test_postflight_plan_order_starts_without_network_or_key_and_exposes_the_key_last` |
| F6 journal | CLOSED | quiet/delivery journal delta, fresh attempt plus exact new reservation and outcome: `ReceiptBinding.test_delivery_is_joined_to_the_exact_occurrence_offset_and_attempt`, `test_a_stale_delivery_is_not_accepted_as_this_observations_delivery`, `test_unrelated_journal_operations_fail_on_quiet_turns_and_deliveries` |
| F7 closing sample, late receipt | CLOSED in code; test depth partial | `Driver._closing_sample` (one bounded fetch at the end of the wait), late receipt ids in `evidence_ids`; only structurally asserted (`CycleThreeResidualGuards.test_observation_floor_..._closing_sample_covers_the_wait`) plus the existing full-journey fakes |
| F8 expected date, transition, conflict page | CLOSED in code; test depth partial | lunar date from `plan.lunar_fixture.expected_first_dates` else INCONCLUSIVE; exact transition action and single target; conflict page bound to its offer. Covered by the manifest validation tests and full-journey fakes with the new `ui_change` rows; the fixture dates are NOT published (residual) |
| F9 observation floor | CLOSED in code; test depth partial | `observation_point` before `faults.apply`/`faults.recover`, `floor=`/`since=` into the driver, rule text bound to the delivery, token-identity attempts. Unknown-outcome kill recovery stays owner-gated (INCONCLUSIVE-FAULT) |
| F10 Level 2 | CLOSED | expected per-profile digest, positive update ids matching required actions, empty-updates rejected: `ExecutorWithFakes.test_level2_verdict_is_aggregate_only_and_validates_exact_cases_cleanup_and_bindings` |
| F11 recovery record | CLOSED offline, residual below | O_EXCL `initialize()`, flock-serialized `save`, fd-relative writes bound to root identity: `ExportTreeGrantAndRecovery.test_recovery_record_is_owner_only_written_through_descriptors_and_current`, `CycleThreeResidualGuards.test_a_replaced_run_root_is_refused_before_any_later_private_write` |
| Item 1 export | residual (fail-closed) | export frozen read-only and fingerprinted; `source_guard()` before every container creation: `CycleThreeResidualGuards.test_the_exported_tree_fingerprint_detects_any_change_after_authentication` |
| Item 6 inbound binding | residual | the update id is the strongest binding because the schema has no inbound message-id table |

Residuals (each fails closed): kill-application recovery is owner-gated and yields INCONCLUSIVE-FAULT; lunar expected first-occurrence dates are absent until a fixture is published (lunar-first then INCONCLUSIVE); helper, nft, sudo, netns, fstatfs, `docker network connect` on a `--network none` container and the post container were never executed natively; there is no "before delivery" guarantee for reconnect without the pause; item 1 same-UID TOCTOU between fingerprint checks (no kernel immutability without root); docker mount sources are path-based (root is tmpfs 0700, identity re-verified before writes); relay, fixture, authority and custody prerequisites keep the run at exit 65; Telegram platform-refused presses stay PLATFORM-NEGATIVE. Test depth for F7-F9 is structural plus full-journey fakes, not dedicated adversarial tests for each probe.

## Final disposition (coordinator, after the Codex cycle-3 review)

The three automatic remediation cycles are exhausted. The [final Codex review](D-review-codex-cycle3-final.md) supersedes the closure claims in the Cycle 3 section above. Where the two disagree, the review's statuses apply:

- **CLOSED:** F1, F4.
- **Acceptable residuals (fail closed, native proof pending):** F3, F5.
- **OPEN:** F2, F6–F11 and items 1 and 6.
- **New defects:** one Blocker (the helper nonce/authorization bootstrap and the sudoers IPv4 glob) and four High (the journal oracle rejects valid approvals; incompatible wait clocks; no producer for the expected lunar date; the aggregate accepts missing evidence).

Package D is an **explicitly blocked offline draft**. Its live path stays fenced at exit 65. The privileged setup in `NATIVE-TELEGRAM.md` must not be installed or used. No Telegram execution grant can be requested for this revision. Further remediation needs Project Director direction and a new cycle budget.
