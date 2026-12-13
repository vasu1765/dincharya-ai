# Level 2 dedicated Telegram end-to-end (`telegram-e2e`) — runbook

Status: **NOT EXECUTED.** This was built under offline engineering authority only. No bot token was read, no Bot
API or MTProto request was made, no Docker container was started and no Telegram message was sent. The tests use
fakes; a fake run has `fake-transport` provenance and is never Level 2 evidence. Executing anything in the network
sections needs a separate, exact owner grant of the approval digest and a single-use grant file (below).

Revision: remediation cycle 1 (Codex review of `6a60fdd`, findings 1–12). See `docs/evidence/l1l2/D-handoff.md`.

## Components

| Part | File | Role |
|---|---|---|
| Manifest | `tools/uat/isolated/telegram-e2e-manifest.json` | 24 case ids in four runs (`main`, `fault-presend`, `fault-unknown`, `offline`), each mapped to L1 ids; every preview declares its exact time (and date where it has one); faults name the captured rule they act on |
| Credential boundary | `tools/uat/isolated/telegram/credentials.py` | Open-time checks through directory descriptors (parent 0700/owner, file O_NOFOLLOW, regular, owner, 0600, one link, size); token, MTProto, session (deserialized into memory), deny pins and the single-use grant; `Secret`; redacting log handler |
| Egress boundary | `tools/uat/isolated/telegram/boundary.py` | Verifies `nft -j list ruleset` readbacks: one `inet` output chain, policy drop, only loopback, established/related and `ip daddr <approved> tcp dport 443` |
| Bot side | `tools/uat/isolated/telegram/botapi.py` | Runs **inside the confined application container**: preflight (identity, webhook, pending, three 25 s long-poll probes), owner-granted `/start` drain, postflight; host-side evaluation; `approval.json` writer and verifier |
| User client | `tools/uat/isolated/telegram/userclient.py` | `TelethonUserClient` (MemorySession from the boundary-read session, approved data centre only, lazy import, never logs in) and `Driver` (pins, actual chat/sender, reconcile before every action, cumulative per-turn budget, hard deadline, full quiet period, edit/deletion ledger, final evidence recheck) |
| Oracle and binding | `tools/uat/isolated/telegram/receipts.py` | Row-level read-only snapshot; per-turn binding to the processed update, `ui_call`/slot/attempt/journal receipts and unchanged unrelated rows; fault outcome proofs |
| Plan and executor | `tools/uat/isolated/telegram/e2e.py` | Manifest validation; plan template from one read of the manifest bytes; approval digest; gate; executor; provenance; aggregate `level2_verdict` |
| Real ports | `tools/uat/isolated/telegram/live.py` | Docker stack, `psql` oracle, verified faults, prerequisite fence, `run_live` |
| Host driver | `tools/uat/isolated/telegram/host.py` | The only live entry point: runs with `python -I` from the verified commit export |

## Owner provisioning (consolidated, no secret values; the owner does all of this, never an agent)

1. **Rotate** the bot token of `dincharya_acceptance_test_bot` in BotFather (`/revoke`). Rotation invalidates every
   previously configured consumer. Record the rotation time (unix seconds) for the grant.
2. Write the new token as one line to `$HOME/.local/state/dincharya-acceptance/bot.token` (directory 0700, file 0600,
   owned by the WSL user, no symlink or hard link). Do not paste it anywhere else.
3. Record the bot's numeric id, verified independently (BotFather or a Telegram client). It is approved as `--bot-id`.
4. Create a **dedicated, non-personal Telegram test account** with its own phone number. Record its numeric user id
   (`--test-user-id`). Never use the personal account or its session.
5. On my.telegram.org, for the test account, create API credentials and write them to
   `$HOME/.local/state/dincharya-acceptance/mtproto.json` (0600) as `{"api_id": <int>, "api_hash": "<32 hex>"}`.
6. Complete a **one-time owner login** of the test account into the Telethon SQLite session
   `$HOME/.local/state/dincharya-acceptance/test-user.session` (0600), on an IPv4 data centre listed in the plan's
   `network_boundary.mtproto_dcs`. The runtime never requests codes and never writes the session file. The interactive
   login command is not supplied here, to avoid automating it.
7. Do **not** send `/start` before a run. If the Telegram client forces a `/start`, record `drain_start: true` in the
   grant and bind `--drain-start` into the approval digest: the in-container preflight then consumes exactly that one
   `/start` from the test user and nothing else, and refuses if anything else is pending.
8. Write the deny pins (personal bot id(s) and personal user id(s)) to
   `$HOME/.config/dincharya-acceptance/deny-pins.json` (0600, directory 0700) as `{"user_ids": [...], "bot_ids": [...]}`.
9. Resolve `api.telegram.org` independently and verify the IPv4 is inside the plan's `telegram_cidrs`. It is approved
   as `--bot-api-ipv4` and pinned into the application container with `--add-host` (no DNS).
10. Install a sudoers rule permitting exactly `/usr/bin/nsenter --target <pid> --net /usr/sbin/nft -f -` and
    `... /usr/sbin/nft -j list ruleset` for the run user (application boundary apply/readback).
11. Prepare the **client network namespace**: a dedicated netns whose output chain is the plan's ruleset for the MTProto
    data centres, launch the run shell inside it, and write the readback
    `{"role": "client", "netns_inode": <inode of that netns>, "ruleset": <nft -j list ruleset>}` to
    `<root>/client-boundary.json`.
12. Prepare the **run root**: `mkdir -m 0700` on a tmpfs (for example under `/tmp` when `/tmp` is tmpfs, or a dedicated
    `mount -t tmpfs -o size=64m,mode=0700`), containing only `client-boundary.json`.
13. Issue the **single-use grant** `$HOME/.config/dincharya-acceptance/grants/<approval digest>.grant` (0600; `grants/`
    and `grants/consumed/` 0700) with exactly
    `{"approval_digest", "run", "not_after", "token_rotated_at", "consumer_custody": "exclusive-after-rotation",
    "drain_start", "issued_by": "owner"}`. It is renamed into `grants/consumed/<digest>` before any credential or
    network use and never restored; a consumed digest can never run again, also after an uncertain attempt.

## Offline commands (allowed now)

```bash
cd <worktree> && export PYTHONDONTWRITEBYTECODE=1
~/venvs/m2-context-safe/bin/python -B -m unittest tests.test_uat_isolated_telegram_e2e -v
~/venvs/m2-context-safe/bin/python -B -m tools.uat.isolated plan --plan-mode telegram-e2e > /tmp/l2-plan.json
# from the verified export of a candidate commit, with every binding: also prints approval_digest
~/venvs/m2-context-safe/bin/python -B -m tools.uat.isolated plan --plan-mode telegram-e2e \
  --candidate <40-hex> --run main --bot-id <bot id> --test-user-id <user id> \
  --window-start <unix s> --window-end <unix s> --bot-api-ipv4 <ipv4> [--drain-start]
```

The approval digest is `sha256(canonical({template, candidate, bot_id, test_user_id, window_start, window_end, run,
bot_api_ipv4, drain_start}))`. The template binds the manifest digest, the 56 pinned migrations, the MTProto data
centres, the Telegram CIDRs, the boundary ruleset template, the lunar fixture pins and fixture clock, and every stack
step. The window is at most 7200 s. Runs with lunar cases (`main`) are refused unless the whole window lies inside the
fixture clock. Each run needs its own digest, grant and fresh stack; a terminal fault always ends its run.

## Exact network execution (NOT authorized; plan step only)

```bash
set -euo pipefail
cd <clean checkout of the candidate>      # the launcher refuses a different HEAD or any change, tracked or not
export UAT_TELEGRAM_ROOT=<owner-prepared tmpfs run root>
export UAT_TELEGRAM_ALLOW=dedicated-bot-network
export UAT_TELEGRAM_PLAN_SHA256=<approved digest>
python3 -B -m tools.uat.isolated telegram-e2e --candidate "$CANDIDATE" --run main --bot-id <id> \
  --test-user-id <id> --window-start <s> --window-end <s> --bot-api-ipv4 <ipv4> [--drain-start]
```

The launcher exports the verified commit tree into `<root>/source` and replaces itself with
`python3 -I -B <root>/source/tools/uat/isolated/telegram/host.py ...` under a minimal environment. The host driver
reads the manifest once, builds the plan from those bytes and that export, and then follows `live.run_live`:
gate → prerequisite fence → run root → client boundary → grant consumption → credentials → stack.

Exit 2: bindings incomplete. Exit 64: refused (gate, window, lunar clock, checkout, root, boundary, grant, identity,
credential checks). **Exit 65: blocked** — while any prerequisite below is open the run stops here, before the grant is
consumed or any credential is opened. Exit 1: the run is INCOMPLETE. Exit 0: the run is COMPLETE (every case PASS or
PLATFORM-NEGATIVE, clean cleanup); this is still **not** a Level 2 verdict (see Evidence).
For an immediate fence, `touch "$UAT_TELEGRAM_ROOT/session/STOP"`.

## Correlation and evidence rules

* The test user sends real text and presses real inline buttons. There is no synthetic injection.
* Before every action the driver re-reads the conversation above its high-water mark; any unattributed message stops
  the run. Every row's actual chat and sender are checked; no message may be dated in the future, edits must be dated
  between the original and the observation.
* One open turn, one cumulative retrieval budget and hard deadline per turn (each request bounded by the remaining time,
  a late return discarded), and a full quiet period before the turn may close.
* Every turn is bound by the oracle to **exactly one processed update** (`cursor_after == U + 1`; for callbacks exactly
  one increment) and closes only when the observed bot message ids equal the durable receipt ids of that update
  (`ui_call.message`, conflict disclosure pages, or for a reminder the sent slot of the captured rule with its matching
  `beta.attempt` and journal outcome). Unrelated proposals, receipts and slots must be unchanged.
* **Message-id domain equality** (bot-side receipt ids == user-side observed ids) is proven on the first reply-bearing
  turn. If it does not hold, the run stops `INCONCLUSIVE`; there is no count-based fallback.
* Previews are bound to a proposal created by that exact update, never reused in the run, and checked for the declared
  time (and date) in both the text and the database row. Rule pages, the paused page and conflict disclosure pages are
  recognised only in the exact control shapes the application renders (replayed offline from the real renderers).
* A press Telegram itself refuses (`DATA_INVALID`) must change nothing (cursor included); such a case is reported
  `PLATFORM-NEGATIVE`, never `PASS`.
* Faults are applied only at the declared step and must take **verified** effect (pause state, network membership,
  container exit), and the database must prove the fault's consequence (attempt without delivery and quarantine; slot
  leased and never sent; the late reply is the settled receipt of that same update). Otherwise `INCONCLUSIVE-FAULT`.
* Evidence provenance is decided once from the exact runtime port types and the runtime token held only by `run_live`.
* **Level 2 is an aggregate verdict only** (`e2e.level2_verdict`): `main`, `fault-presend` and `fault-unknown` each ran
  once with live provenance and COMPLETE, and every required category except `foreign-actor` (offline-only) has an
  application-level PASS. Platform-only and inconclusive categories are listed and keep the verdict `NOT-PASSED`.

## Network boundary

Two principals, both default-deny and read back before any credential opens: the application container (TCP 443 to
the single approved `api.telegram.org` IPv4 only; the bot preflight and postflight run inside it) and the host driver's
network namespace (TCP 443 to the approved MTProto data centres only). The host never opens a Bot API connection.

## Cleanup

STOP, wait for the application to exit, in-container bot postflight (`resolved` or `unresolved`, reported as is),
container stop; `bot.key`, role keys and the PostgreSQL password file are unlinked in a `finally` block regardless of
any stop failure. Only the recorded container and network ids whose run label reads back as this run's nonce are
removed; counts and a fixed status are reported, never titles or message text. The run root is tmpfs. No chat history
is ever deleted, and no other user or chat is contacted.

## Blockers (exact)

1. **Prerequisite fence (exit 65):** `lunar-fixture` (publication of the pinned fixture pack into the telegram stack),
   `start-relay` (synthetic relay install for the telegram label), `synthetic-authority` and `custody` (Package A
   planned-cutover authority and custody root/digest). `live.PREREQUISITES_OPEN` lists them; the run stops before the
   grant while any is open.
2. **Test-user identity:** no dedicated test account, MTProto credentials or session exist (provisioning 4–6).
3. **Owner host controls:** client netns, sudoers rule for the application boundary, tmpfs run root (provisioning 9–12).
4. **Lunar clock:** the fixture clock window ends 20 Dec 2026 00:00 IST; `main` is refused outside it.
5. **Network grant:** separate exact owner authorization of the approval digest, window and grant file.
6. **Native verification of plan assumptions:** PostgreSQL 17 under `--user UID:GID` with a `POSTGRES_PASSWORD_FILE`,
   the conflict/pause/resume dispatcher routes against PostgreSQL, and Telegram message-id equality are verified only
   at runtime (the last one fail-closed to INCONCLUSIVE).
