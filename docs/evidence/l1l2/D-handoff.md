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
