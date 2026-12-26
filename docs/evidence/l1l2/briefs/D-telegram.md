# Package D brief — dedicated Telegram Level 2 automation

Implementer: Claude subagent. Independent reviewer: Codex.
Worktree: /home/vasu1765/dincharya-l1l2-d (branch development/m2-l1l2-d-telegram). Edit files only there.
Offline engineering only: do NOT commit, push, run Docker/PostgreSQL, contact Telegram or any network, install packages,
or read/open/cat/hash/copy $HOME/.local/state/dincharya-acceptance/bot.token or any other credential, session or
personal file. A stat() of mode/owner in code is allowed; reading the token is only ever done by the reviewed runtime
code at execution time, never by you. Never put a token in argv, env dumps, logs, test fixtures (use obvious fakes).

## Read first
AGENTS.md; docs/M2_L1_L2_COMPLETION_01.md (section D is the requirement); tools/uat/isolated/LIVE-PLAN.md (PR44/42
findings and Gate B finding 7); tools/uat/isolated/telegram/{config.py,logic.py}; tests/test_uat_isolated_telegram.py;
tools/uat/transport.py and tools/uat/runner.py (REJECTED PR42/44 runner — audit before reusing any code);
telegram-gateway/*; tools/uat/isolated/{environment.py,native_functional.py,oracle.py,target.py,runner.py};
civil-functional-manifest.json and lunar-functional-manifest.json; docs/ATTENDED_CANDIDATE.md (restricted gateway,
operator, CONNECT gateway sections) and tests/test_attended_operator.py for the existing real-transport boundary.

## Facts
- Dedicated bot username: dincharya_acceptance_test_bot. Token file (owner-provisioned): $HOME/.local/state/dincharya-acceptance/bot.token, mode 0600, dir 0700.
- No dedicated Telegram USER-client session exists. Telethon is pinned in tools/uat/requirements.txt but not installed. A bot token cannot send user messages or press inline buttons, and bots cannot talk to bots, so actual L2 needs a dedicated test user account (MTProto api_id/api_hash from my.telegram.org plus a one-time owner login of a dedicated, non-personal phone number). Never automate around Telegram login/OTP/2FA.

## Deliverables (offline-complete, execution-ready)
1. Audit doc docs/evidence/l1l2/D-gateb-audit.md: each rejected PR42/44 and Gate B finding -> reuse/reject/fixed, with test names.
2. Runtime credential boundary module: path+mode+owner+size checks, read only inside the approved run, held in memory,
   never logged; redaction of Bot API URLs (token appears in the URL path) and exception text; refuses personal bot
   username/ids via deny-pins file (existing config concept).
3. Bot-side preflight (network step, NOT executed): getMe exact numeric id + username pin, getWebhookInfo (no webhook),
   no other polling consumer check design, recipient allowlist = the dedicated test user numeric id only.
4. Dedicated user-client driver behind an adapter interface (Telethon-based, session file outside Git, mode 0600,
   dedicated account only; refuse if session's user id != pinned test user id or matches deny-pins). Sends actual user
   messages and actual callback clicks; bounded history with declared RetrievalPlan; exact correlation via logic.py
   (origin/message/chat/bot/actor, unique nonce, deterministic timeouts, finite timestamp validation, no unsafe retry).
5. L2 manifest (JSON, exact case IDs) covering: civil and lunar scheduling, lookup, preference, clarification,
   proposal approve/reject, modification/cancellation, pause/resume, conflict disclosure/override, expiry, stale /
   duplicate / wrong-origin / foreign callback (foreign actor: offline negative evidence unless a second authorized
   synthetic identity exists — label explicitly), actual reminder delivery and receipt, transport failure / late reply /
   unknown-outcome reconciliation via REVIEWED fault injection clearly labelled as such. Per-case message/callback limits.
   Each case asserts independent DB/journal effects AND actual delivered Telegram messages. Map each case to its L1 case.
6. Plan rendering for a new `telegram-e2e` plan mode bound to candidate, manifest digest, bot username+numeric id,
   test-user numeric id, network allowlist (api.telegram.org + Telegram MTProto DCs only), time window, limits; produces
   a template digest. The isolated stack: dedicated synthetic DB, test bot gateway/SDK, signed relay, application,
   worker; no personal bot/DB/n8n. Cleanup: delete only owned synthetic schedules, stop worker, ensure no webhook/polling
   consumer remains; never delete chat history of others.
7. Offline tests with fakes for all of the above (no network), runbook tools/uat/isolated/NATIVE-TELEGRAM.md with exact
   commands and the consolidated owner provisioning list (no secret values).
8. Run `~/venvs/m2-context-safe/bin/python -B -m unittest discover -s tests` (baseline 1,244 tests, OK, 10 skips).
9. Write docs/evidence/l1l2/D-handoff.md: changed files, design, test counts, digests, blockers, open risks.
