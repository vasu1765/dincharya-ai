# Level 2 dedicated Telegram end-to-end (`telegram-e2e`) — runbook

> **BLOCKED — DO NOT INSTALL OR EXECUTE.** The final independent review (docs/evidence/l1l2/D-review-codex-cycle3-final.md) found the privileged helper bootstrap and sudoers rule unusable, and Level 2 oracle defects remain open. This runbook describes an unaccepted offline draft. No Telegram grant may be requested for it.

Status: **NOT EXECUTED.** This was built under offline engineering authority only. No bot token was read, no Bot
API or MTProto request was made, no Docker container was started and no Telegram message was sent. The tests use
fakes; a fake run has `fake-transport` provenance and is never Level 2 evidence. Executing anything in the network
sections needs a separate, exact owner grant of the approval digest and a single-use grant file (below).

Revision: remediation cycle 3, final (Codex re-review of cycle 2: findings 1–11 and the partial items). See `docs/evidence/l1l2/D-handoff.md`.

## Components

| Part | File | Role |
|---|---|---|
| Manifest | `tools/uat/isolated/telegram-e2e-manifest.json` | 24 case ids in four runs (`main`, `fault-presend`, `fault-unknown`, `offline`), each mapped to L1 ids; every preview declares its exact time (and date where it has one); faults name the captured rule they act on |
| Credential boundary | `tools/uat/isolated/telegram/credentials.py` | Open-time checks through directory descriptors (parent 0700/owner, file O_NOFOLLOW, regular, owner, 0600, one link, size); token, MTProto, session (deserialized into memory), deny pins and the single-use grant; `Secret`; redacting log handler |
| Egress boundary | `tools/uat/isolated/telegram/boundary.py` | Verifies fresh, challenge-bound, time-bound `nft -j list ruleset` readbacks: one `inet` output chain, policy drop, only loopback and `ip daddr <approved> tcp dport <port>` pairs (no `ct state` exception) (app: Bot API 443, its own PostgreSQL 5432, its own relay 5678; post: Bot API only; client: MTProto 443) |
| Privileged helper | `tools/uat/isolated/telegram/netns_helper.py` | The ONLY privileged entry point (standard library only; installed root-owned as `/usr/local/libexec/dincharya-l2-netns`). Fixed policy, no caller-supplied rule text, PID or path; verifies daemon id, container id, run label, image and namespace itself; enters the namespace only through an open descriptor; manages only its own nft table `inet l2` (never `flush ruleset`); needs the owner's per-run authorization record; pins each role's container, PID, start time and namespace on first use |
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
10. Install the **privileged helper**: copy `tools/uat/isolated/telegram/netns_helper.py` of the approved candidate to
    `/usr/local/libexec/dincharya-l2-netns` as `root:root`, mode 0755 (not writable by anyone else, parent directory
    root-owned; its shebang is `#!/usr/bin/python3 -IB`, one interpreter argument). Its sha256 is part of the approval
    digest (`privileged_helper.sha256`) and the host re-checks owner, mode and bytes before use. Install exactly one
    sudoers line (replace `<run-user>`; also printed in the plan as `privileged_helper.sudoers`): five vectors, each
    argument position restricted to hex or dotted-digit globs, never a bare `*`. sudoers globs cannot bound length or
    forbid spaces, so the helper re-validates every argument and refuses without the authorization record below.
    No `nsenter`, `nft` or shell rule is granted.
11. Write the **per-run authorization record** as root: `/etc/dincharya-l2-netns/<nonce>.auth` (`root:root`, mode 0600 or
    0644, single link, directory root-owned and not writable by others) holding exactly
    `{"nonce", "daemon", "approval_digest", "bot_api_ipv4", "not_after", "client_netns_inode"}`: the run nonce (it also
    names the run's labelled networks), the pinned daemon id, the approved digest, the approved Bot API address, an
    expiry at most 3 h away, and the inode of the dedicated client network namespace. The helper refuses every call whose
    nonce, daemon, address or (for `readback client`) caller namespace differs from the record. Prepare the **client
    network namespace** (a dedicated netns whose output chain is the plan's ruleset for the MTProto data centres, TCP 443
    only) and launch the run shell inside it. There is no saved readback file: the host asks for a fresh
    `readback client <nonce> <challenge>` before every run.
12. Prepare the **run root**: `mkdir -m 0700` on a tmpfs (for example under `/tmp` when `/tmp` is tmpfs, or a dedicated
    `mount -t tmpfs -o size=64m,mode=0700`), initially empty (the launcher exports the candidate into `source`). Also
    create the **owner recovery directory** `$HOME/.config/dincharya-acceptance/recovery` (0700); the run writes
    `recovery/<approval digest>.json` (ids and run label only) after every creation and at teardown.
13. Issue the **single-use grant** `$HOME/.config/dincharya-acceptance/grants/<approval digest>.grant` (0600; `grants/`
    and `grants/consumed/` 0700) with exactly
    `{"approval_digest", "run", "not_after", "token_rotated_at", "consumer_custody": "exclusive-after-rotation",
    "drain_start", "issued_by": "owner"}`. It is hard-linked (no replace) into `grants/consumed/<digest>` on the validated
    bytes before any credential or network use and never restored; a consumed digest can never run again, also after an uncertain attempt.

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
bot_api_ipv4, drain_start, tree}))`, where `tree` is the git tree id of the candidate commit (the export is authenticated against it by the host). The template binds the manifest digest, the 56 pinned migrations, the MTProto data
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

The launcher resolves `<candidate>^{tree}`, exports the verified commit tree into `<root>/source` and replaces itself with
`python3 -I -B <root>/source/tools/uat/isolated/telegram/host.py ...` under a minimal environment. The host driver
reads the manifest once, builds the plan from those bytes and that export, and then follows `live.run_live`:
gate → prerequisite fence → run root (opened descriptor checked with `fstatfs` for tmpfs) → helper check → fresh client readback → recovery record → grant consumption → credentials → stack. The host also recomputes the git tree id of the export and refuses (exit 64) if it differs from the approved `--tree`.

Exit 2: bindings incomplete. Exit 64: refused (gate, window, lunar clock, checkout, root, boundary, grant, identity,
credential checks). **Exit 65: blocked** — while any prerequisite below is open the run stops here, before the grant is
consumed or any credential is opened. Exit 1: the run is INCOMPLETE. Exit 0: the run is COMPLETE (every case PASS or
PLATFORM-NEGATIVE, clean cleanup); this is still **not** a Level 2 verdict (see Evidence).
The startup fence is a host-only `<root>/HOLD` file that the stack removes at `start-application`; it is NOT the operator's
emergency stop. For an immediate fence, `touch "$UAT_TELEGRAM_ROOT/session/STOP"` (never pre-created; the driver and the
application both stop on it). A recovery record that already exists for a digest is never replaced.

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

Three confined principals, all default-deny, each read back **freshly** (random challenge, 30 s age limit, bound to the
open namespace handle, never from saved JSON) before any credential opens: the application container (TCP 443 to the
single approved `api.telegram.org` IPv4, TCP 5432 to its own PostgreSQL and TCP 5678 to its own relay, both addresses
derived by the helper from this run's labelled containers; the effective policy is read back again after the egress
bridge attaches), the separate postflight container (Bot API only) and the host driver's network namespace (TCP 443 to
the approved MTProto data centres only). The host never opens a Bot API connection.

## Cleanup

STOP, wait for the application to exit and stop it, then the bot postflight in a **separate** confined `-post`
container (started with NO network and an EMPTY key mount; the Bot API-only policy is applied and read back, the egress bridge is attached and read back again, and only then `bot.key` is written; a killed application never blocks it), so it needs neither the stopped
application nor its worker (`resolved` or `unresolved`, reported as is); the daemon id is rechecked before teardown; `bot.key`, role keys and the PostgreSQL password file are unlinked in a `finally` block regardless of
any stop failure. Only the recorded container and network ids whose run label reads back as this run's nonce are
removed; counts and a fixed status are reported, never titles or message text. The run root is tmpfs. No chat history
is ever deleted, and no other user or chat is contacted.

## Blockers (exact)

0. **Not executed in cycle 2:** the helper, `nft`, namespace entry, `fstatfs`, sudoers, the `-post` container, the
   recovery directory and every fresh readback are implemented fail-closed and tested offline with fakes only; none ran.
1. **Prerequisite fence (exit 65):** `lunar-fixture` (publication of the pinned fixture pack into the telegram stack),
   `start-relay` (synthetic relay install for the telegram label), `synthetic-authority` and `custody` (Package A
   planned-cutover authority and custody root/digest). `live.PREREQUISITES_OPEN` lists them; the run stops before the
   grant while any is open.
2. **Test-user identity:** no dedicated test account, MTProto credentials or session exist (provisioning 4–6).
3. **Owner host controls:** client netns, root-installed helper and its sudoers line, tmpfs run root, recovery directory (provisioning 9–12).
4. **Lunar clock:** the successor fixture clock window is the IST dates 2026-12-21 through 2027-01-02 (half open `[2026-12-21, 2027-01-03)`); `main` is refused outside it. It applies only after independent review and owner adoption of the successor package.
5. **Network grant:** separate exact owner authorization of the approval digest, window and grant file.
6. **Native verification of plan assumptions:** PostgreSQL 17 under `--user UID:GID` with a `POSTGRES_PASSWORD_FILE`,
   the conflict/pause/resume dispatcher routes against PostgreSQL, and Telegram message-id equality are verified only
   at runtime (the last one fail-closed to INCONCLUSIVE).
