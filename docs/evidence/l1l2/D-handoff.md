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
