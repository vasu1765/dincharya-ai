# L2 Telegram functional testing (personal-use policy D26)

One command runs the real worker (`python -m dincharya.daily_live`, full journal/cutover startup) against a
disposable PostgreSQL 17 container and a scripted synthetic Telegram user.

    PYTHONDONTWRITEBYTECODE=1 $HOME/venvs/m2-context-safe/bin/python -B scripts/l2test.py [--case ID ...] [--keep-on-failure]

Needs Docker with the local `postgres:17` image (never pulled), `openssl`, and the public astronomy assets in
`/home/vasu1765/dincharya-public-astro-assets` (override with `DINCHARYA_ASTRO_ASSETS`). Everything else is generated
per run in a temp directory: synthetic ids, role keys, relay key, bot token, test CA and cleanup always removes
the `dincharya-l2test-*` container it created. With `--keep-on-failure` a failed run keeps its directory
(worker logs, `diagnostics/bot_api_traffic.json`, `tables.json`).

## What is real and what stands in
- Real: the worker process, PostgreSQL 17 with the repository's 56 migrations, the planned cutover and journal
  custody that the daily gate requires, the astronomy child, certificate and hostname verification (test CA).
- Stand-ins: a local HTTPS Bot API (`tools/l2test/botapi.py`) and a tiny relay that echoes the signed body back to the
  worker (the n8n webhook). The model provider stays off (mock/offline, `DINCHARYA_MODEL_MODE` unset).
- Test-only settings (unset means production behaviour): `DINCHARYA_TELEGRAM_API_BASE`, `DINCHARYA_TELEGRAM_CA_FILE`,
  `DINCHARYA_PG_HOST/PORT/DBNAME`, `DINCHARYA_RELAY_URL`, `DINCHARYA_RELAY_ECHO`, `DINCHARYA_ASTRO_SITE`.
- The worker has no injectable clock: reminders run in real time (about 1.5 to 2 minutes each, scheduled to the next
  whole minute). Lunar delivery therefore cannot be timed; lunar rules are checked as preview/withhold only.

## Cases (ids follow `tools/uat/isolated/telegram-e2e-manifest.json`)
BIND, LOOKUP-CIVIL, LOOKUP-PANCHANG, CIVIL-DAILY/YEARLY/MONTHLY-APPROVE, CIVIL-WEEKLY-REJECT, PREFERENCE-OFFSETS,
CLARIFY, PAUSE-RESUME, MODIFY-CANCEL (modify, cancel), DUPLICATE-CALLBACK, STALE-CALLBACK, FOREIGN-ACTOR (unauthorized
user ignored), LUNAR-WITHHELD, REMINDER-DELIVERY, CRASH-BEFORE-SEND-RESTART, FAULT-KILL-AFTER-SEND,
FAULT-UNKNOWN-OUTCOME. The last two leave the database fenced by design and each run in a fresh environment.

## Live mode (owner-run, one qualification procedure)
1. Create a test bot with BotFather (not the production bot) and a separate test Telegram account. Start a chat from
   the account to the bot once.
2. `pip install telethon` in the venv. Create a Telethon string session for the test account.
3. Create a directory, for example `~/.config/dincharya-l2/`, mode 0700, with two files, mode 0600 each:
   `bot.key` (the bot token) and `telethon.json`
   `{"api_id": 0, "api_hash": "...", "string_session": "...", "bot_username": "YourTestBot"}`.
4. Run: `scripts/l2test.py --mode live --credentials ~/.config/dincharya-l2`. The same worker connects to
   `api.telegram.org` with normal verification; the owner id is the test account's, the temp database is still a
   disposable container. Fault injection and the foreign-user case need the local endpoint and are skipped.
5. Revoke afterwards: `/revoke` in BotFather and terminate the Telethon session in the test account. Delete the directory.

`tools/l2test/live.py` has not been run against real Telegram.
