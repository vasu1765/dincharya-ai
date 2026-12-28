# L2 Telegram functional testing (personal-use policy D26)

One command runs the real worker (`python -m dincharya.daily_live`, full journal/cutover startup) against a
disposable PostgreSQL 17 container and a scripted synthetic Telegram user.

    PYTHONDONTWRITEBYTECODE=1 $HOME/venvs/m2-context-safe/bin/python -B scripts/l2test.py [--case ID ...] [--keep-on-failure]

Add `--suite study` for the Adhyayan journeys, `--suite lunar` for the lunar warning and continuation, `--suite companion` for the reminder buttons and the morning message, `--suite arogya` for routines, or `--suite ux` for answer buttons, lists, confirmations and sunrise and sunset.

Needs Docker with the local `postgres:17` image (never pulled), `openssl`, and the public astronomy assets in
`/home/vasu1765/dincharya-public-astro-assets` (override with `DINCHARYA_ASTRO_ASSETS`). Everything else is generated
per run in a temp directory: synthetic ids, role keys, relay key, bot token, test CA. Cleanup removes exactly the
`dincharya-l2test-*` container the run created (`docker rm -f` by name), verifies it is gone and that no volume was
created (data is tmpfs only). A cleanup failure is reported as `CLEANUP-FAILED` with the container name and the Docker
error, and the run exits 1. PostgreSQL readiness authenticates with the generated administrator credential over the
mapped TCP port (the in-container loopback entries of `pg_hba.conf` are `trust`, so an in-container probe proves
nothing). Worker readiness is real communication: the worker's own `getMe` and `getUpdates` reaching the local API after
the start (live mode: a bot reply to a `/help` probe). With `--keep-on-failure` a failed run keeps its directory
(worker logs, `diagnostics/bot_api_traffic.json`, `tables.json`).

## What is real and what stands in
- Real: the worker process, PostgreSQL 17 with the repository's 56 migrations, the planned cutover and journal
  custody that the daily gate requires, the astronomy child, certificate and hostname verification (test CA).
- Stand-ins: a local HTTPS Bot API (`tools/l2test/botapi.py`) and a tiny relay that echoes the signed body back to the
  worker (the n8n webhook). The model provider stays off (mock/offline, `DINCHARYA_MODEL_MODE` unset).
- The worker is started through a three-line launcher that calls the unchanged `dincharya.daily_live.main` and prints
  the chained exception as a `CAUSE` line, because the product reduces every stop to `Daily release stopped: <class>`.
  Acceptance of the fault cases asserts that cause, not the generic line.
- Test-only settings (unset means production behaviour): `DINCHARYA_TELEGRAM_API_BASE`, `DINCHARYA_TELEGRAM_CA_FILE`,
  `DINCHARYA_PG_HOST/PORT/DBNAME`, `DINCHARYA_RELAY_URL`, `DINCHARYA_RELAY_ECHO`, `DINCHARYA_ASTRO_SITE`.
- The worker has no injectable clock: reminders run in real time (about 1.5 to 2 minutes each, scheduled to the next
  whole minute). Lunar delivery therefore cannot be timed; lunar rules are checked up to scheduling, inspection and
  cancellation.
- Lunar scheduling (`L2-LUNAR-SCHEDULE`) publishes the reviewed `incident/purnimanta-11` fixture (digest-verified by
  `lunar_fixture.load`, bytes unchanged) into its own disposable database through the journaled grant and publication
  path before the worker starts. It runs against the real clock: the expected dates are the reviewed selected days whose
  06:00 IST start is still ahead. The 2026-12-21..2027-01-03 window belongs to the native harness's injected clock, not to
  this worker. The only bound is data: when fewer than two selected days remain ahead (after 2027-02-17 06:00 IST) the
  case reports `NOT-RUN` with the exact reason, never PASS, and the run exits 3.

## Cases (ids follow `tools/uat/isolated/telegram-e2e-manifest.json`)
BIND, LOOKUP-CIVIL, LOOKUP-PANCHANG, CIVIL-DAILY/YEARLY/MONTHLY-APPROVE, CIVIL-WEEKLY-REJECT, PREFERENCE-OFFSETS,
CLARIFY, PAUSE-RESUME, MODIFY-CANCEL (modify, cancel), DUPLICATE-CALLBACK, STALE-CALLBACK, FOREIGN-ACTOR (unauthorized
user ignored), LUNAR-WITHHELD, REMINDER-DELIVERY, CRASH-BEFORE-SEND-RESTART, FAULT-KILL-AFTER-SEND,
FAULT-UNKNOWN-OUTCOME, and the added CONFLICT-OVERRIDE (disclosure, decline, single explicit override, replay),
SLOW-DUPLICATES (slow edits with repeated confirm presses: one operation), DISCONNECT-RESTORE (Bot API unreachable at the
due minute, then restored) and LUNAR-SCHEDULE (qualified lunar schedule, approve, inspect, cancel). The fault cases,
DISCONNECT-RESTORE and LUNAR-SCHEDULE each run in a fresh environment.

Product behaviour the fault cases pin down:
- Kill after send: restart stops fail-closed with `InvalidTransition: Unresolved journal operations require inspection`;
  the slot stays `sending`, attempts, reservations and journal rows are unchanged, and no Bot API request is made.
- Unknown outcome: the worker stops itself with `InvalidTransition: Journaled delivery requires inspection`; the slot is
  `uncertain`; restart stops with `RuntimeError: Release requires inspection`; nothing is resent.
- Disconnect: there is no in-process retry or backoff. `httpx.ConnectError` stops the worker (`Daily release stopped:
  ConnectError`), the slot stays `pending` with no reservation, and a restart after the endpoint is back delivers exactly
  once (late).

Exit codes: 0 all passed, 1 any FAIL or CLEANUP-FAILED, 3 nothing failed but a case was NOT-RUN (incomplete).

## Bounded full suite
`PYTHONDONTWRITEBYTECODE=1 $HOME/venvs/m2-context-safe/bin/python -B scripts/run-tests.py [--timeout 3600] [-p PATTERN]`
runs the whole offline discovery in one child with an overall timeout. A timeout kills the child group, prints the test
and module that were running and exits 2 (a visible FAIL). `tests/test_lunar_application.py` is excluded from the
in-process discovery and runs only through `tests/test_lunar_application_bounded.py`.

## Live mode (owner-run, one qualification procedure)
1. Create a test bot with BotFather (not the production bot) and a separate test Telegram account. Start a chat from
   the account to the bot once.
2. `pip install telethon` in the venv. Create a Telethon string session for the test account.
3. Create a directory, for example `~/.config/dincharya-l2/`, mode 0700, with two files, mode 0600 each:
   `bot.key` (the bot token) and `telethon.json`
   `{"api_id": 0, "api_hash": "...", "string_session": "...", "bot_username": "YourTestBot"}`.
4. Run: `scripts/l2test.py --mode live --credentials ~/.config/dincharya-l2`. The same worker connects to
   `api.telegram.org` with normal verification; the owner id is the test account's, the temp database is still a
   disposable container. 18 of the 24 cases run live (the list is in `docs/QUALIFICATION.md`). The 6 local-only cases
   (foreign actor, both fault cases, slow duplicates, disconnect) need the local endpoint, and L2-LUNAR-PAN15 is checked by the owner on the installed release. L2-LUNAR-SCHEDULE gets the
   accepted lunar fixture in its own disposable database, and a missing or expired fixture is NOT-RUN (exit 3).
   A cleanup failure exits 1.
5. Revoke afterwards: `/revoke` in BotFather and terminate the Telethon session in the test account. Delete the directory.

`tools/l2test/live.py` has not been run against real Telegram.
