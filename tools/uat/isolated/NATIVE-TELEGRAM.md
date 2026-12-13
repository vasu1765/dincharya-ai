# Level 2 dedicated Telegram end-to-end (`telegram-e2e`) — runbook

Status: **NOT EXECUTED.** This was built under offline engineering authority only. No bot token was read, no Bot
API or MTProto request was made, no Docker container was started and no Telegram message was sent. The tests use
fakes, and a fake run is labelled `fake-transport`; it is never Level 2 evidence. Executing anything in this runbook
needs a separate, exact owner grant of the approval digest below.

## Components

| Part | File | Role |
|---|---|---|
| Manifest | `tools/uat/isolated/telegram-e2e-manifest.json` | 24 exact case ids in four runs (`main`, `fault-presend`, `fault-unknown`, `offline`), each mapped to L1 case ids, with per-case message, callback, reply and timeout limits, and oracle deltas for every live case |
| Credential boundary | `tools/uat/isolated/telegram/credentials.py` | Exact paths; lstat-only checks (regular file, one link, owner, mode 0600, parent 0700, size, outside Git); O_NOFOLLOW read only inside `RunAuthority`; `Secret`; redaction; deny pins |
| Bot side | `tools/uat/isolated/telegram/botapi.py` | Preflight and postflight (`getMe`, `getWebhookInfo`, non-consuming `getUpdates` probes); method allowlist; recipient allowlist |
| User client | `tools/uat/isolated/telegram/userclient.py` | `UserClientAdapter`, `TelethonUserClient` (lazy import, never logs in) and `Driver` (identity pins, budgets, declared retrieval, serial correlation, nonces, ledger, STOP, no retry) |
| Plan and executor | `tools/uat/isolated/telegram/e2e.py` | Manifest validation, plan template and digest, two-factor gate, executor over injected ports, independent oracle SQL |
| Real ports | `tools/uat/isolated/telegram/live.py` | Docker stack, `psql` oracle, reviewed faults and `run_live`. Two stack steps are still **blocked** (see Blockers) |

## Owner provisioning (consolidated, no secret values; the owner does all of this, never an agent)

1. **Rotate** the bot token of `dincharya_acceptance_test_bot` in BotFather (`/revoke`), because the earlier token was
   shared in conversation. Rotation also invalidates every previously configured consumer (layer 1 of the
   no-other-consumer design).
2. Write the new token as a single line to `$HOME/.local/state/dincharya-acceptance/bot.token`. Set the directory to
   0700 and the file to 0600, owned by the WSL user, with no symlink or hard link. Do not paste it anywhere else.
3. Record the bot's numeric id, verified independently in BotFather or a Telegram client, not taken from the token
   prefix alone. It is approved as `--bot-id`.
4. Create a **dedicated, non-personal Telegram test account** with its own phone number. Record its numeric user id,
   approved as `--test-user-id`. Never use the personal account or its session.
5. On my.telegram.org, for the test account, create API credentials. Write them to
   `$HOME/.local/state/dincharya-acceptance/mtproto.json` (0600) as `{"api_id": <int>, "api_hash": "<32 hex>"}`.
6. Complete a **one-time owner login** of the test account into the Telethon SQLite session
   `$HOME/.local/state/dincharya-acceptance/test-user.session` (0600), entering the code and any 2FA personally. The
   runtime never requests codes. This needs Telethon 1.45.0 (pinned in `tools/uat/requirements.txt`), installed by
   the owner in a dedicated virtual environment, plus an owner-run interactive login command from that environment.
   The command is not supplied here, to avoid automating the login.
7. In the test account, open a private chat with `@dincharya_acceptance_test_bot` and send `/start` once. Leave the
   chat otherwise empty during runs.
8. Write the deny pins (personal bot id(s) and personal user id(s)) to
   `$HOME/.config/dincharya-acceptance/deny-pins.json` (0600, directory 0700) as
   `{"user_ids": [...], "bot_ids": [...]}`.
9. Fence every other process that could hold the bot (there should be none after rotation). The personal bot, DB and
   n8n are not touched by this run.

## Offline commands (allowed now)

```bash
cd <worktree> && export PYTHONDONTWRITEBYTECODE=1
~/venvs/m2-context-safe/bin/python -B -m unittest tests.test_uat_isolated_telegram_e2e tests.test_uat_isolated_telegram -v
~/venvs/m2-context-safe/bin/python -B -m tools.uat.isolated plan --plan-mode telegram-e2e > /tmp/l2-plan.json
# with every binding, also prints approval_digest:
~/venvs/m2-context-safe/bin/python -B -m tools.uat.isolated plan --plan-mode telegram-e2e \
  --candidate <40-hex> --run main --bot-id <bot id> --test-user-id <user id> \
  --window-start <unix s> --window-end <unix s>
```

Template digest at this revision: see `docs/evidence/l1l2/D-handoff.md`. The approval digest is
`sha256(canonical({template, candidate, bot_id, test_user_id, window_start, window_end, run}))`. The window can be at
most 7200 s. Each run (`main`, `fault-presend`, `fault-unknown`) needs its own digest and a fresh stack; a terminal
fault always ends its run.

## Exact network execution (NOT authorized; plan step only)

```bash
set -euo pipefail
test "$(git rev-parse HEAD)" = "$CANDIDATE" && test -z "$(git status --porcelain)"
export UAT_TELEGRAM_ROOT="$(mktemp -d /tmp/uat-telegram-XXXXXXXX)"   # empty, 0700
export UAT_TELEGRAM_ALLOW=dedicated-bot-network
export UAT_TELEGRAM_PLAN_SHA256=<approved digest>
python -B -m tools.uat.isolated telegram-e2e --candidate "$CANDIDATE" --run main \
  --bot-id <bot id> --test-user-id <user id> --window-start <s> --window-end <s>
```

Exit 2: bindings incomplete. Exit 64: refused (gate, window, identity, credential checks). Exit 65: blocked stack step.
Exit 1: a case did not pass. Exit 0 only when every case in the run passed with live evidence and cleanup was clean.
For an immediate fence, `touch "$UAT_TELEGRAM_ROOT/session/STOP"`. The driver stops before its next action, and
the application stops on its own STOP check.

## Correlation and evidence rules

* The test user sends real text and presses real inline buttons (`messages.getBotCallbackAnswer`). There is no
  synthetic injection.
* One open turn at a time. A reply counts only if it comes from the pinned bot, is strictly newer, has a finite
  timestamp inside the reply window, and has an unused id. Each turn has a unique nonce, and case texts carry a
  run-unique tag (`L2` + 6 hex).
* A turn closes only when the observed bot messages and edits equal the newly settled `beta.ui_call` rows (or the
  `sent` slots for reminders) from the independent oracle. Anything else is `uncertain` and stops the run.
* Each live case also asserts its declared oracle deltas (`cursor` = exact inbound update count) and, where declared,
  the tagged rule identity (state, frequency, time, offsets).
* If Telegram refuses a press (`DATA_INVALID`), it is recorded as `platform-refused` and must leave the update cursor
  unchanged.
* Foreign actor: there is no second authorized synthetic Telegram identity, so `L2-FOREIGN-ACTOR` cites L1 offline
  negative evidence and is never counted as a Level 2 pass.
* Faults (`pause-application`, `disconnect-egress`, `kill-application`) are reviewed infrastructure faults on this
  run's own application container. Results are labelled `reviewed-fault-injection` and reported separately from
  real network observations.

## Network allowlist

`api.telegram.org:443`, application only. MTProto DCs 1–5 on 443, test-user client only. The Telegram CIDRs in the
plan must be re-read from `core.telegram.org/resources/cidr.txt` during the network preflight. Everything else is
denied. Egress filtering on the host is a trusted host control; this code does not enforce it.

## Cleanup

Stop the application and worker: STOP, `docker stop`, unlink `bot.key`. The bot postflight must show no webhook and no
polling consumer. The oracle lists owned rules (all must carry the run tag) before the disposable DB is destroyed.
Then label-scoped removal of this run's containers and networks only, followed by an empty label inventory. No chat
history is ever deleted, and no other user or chat is contacted.

## Blockers (exact)

1. **Test-user identity:** no dedicated test account, MTProto credentials or session exist (owner provisioning items
   4–7).
2. **Stack arm `synthetic-authority`:** the application's authority and epoch for the test user and bot must come
   from Package A's adopted planned-cutover path. `DockerStack` raises `Blocked` there. It never inserts authority
   rows directly.
3. **Stack `start-relay`:** the dedicated synthetic relay install (the `laptop_beta.sh` pattern) is still to be ported
   to the telegram label.
4. **Lunar cases:** `L2-LUNAR-SCHEDULE-APPROVE` and `L2-LUNAR-LIFECYCLE` need the lunar fixture pack published in the
   synthetic DB, inside the fixture clock window (expires 20 Dec 2026 00:00 IST), or a refreshed, reviewed window.
5. **Network grant:** separate exact owner authorization of the approval digest and window.
