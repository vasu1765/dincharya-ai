# PERSONAL-L2R live Telegram qualification (Claude, 24 Dec 2026)

This task continued from `2e28170846a7b589d737839b48a2f841bbda157f`. The owner provisioned the dedicated test bot and
an authenticated Telethon test session under `~/.config/dincharya-l2`, with the directory at mode 0700 and both files
at 0600. Their contents were never read, printed or committed. Every run used that test bot, a disposable PostgreSQL 17
container per group and the real `dincharya.daily_live` worker. Production Dincharya, the personal bot and production
data were not touched, and STOP remains in place for production.

## Defects found and fixed

| # | Where | Live symptom | Cause | Fix |
|---|-------|--------------|-------|-----|
| LQ-1 | `tools/l2test/live.py` startup | `TypeError: A coroutine object is required` at `self.call(self.client.start())` | Telethon 1.46 binds to the loop running in the *calling* thread (`client.loop` → `get_running_loop()`); `start()` runs synchronously via `run_until_complete` when that thread has none, and returns the client rather than a coroutine. `start()` would also prompt on stdin. | The client is constructed and every Telethon awaitable is created and awaited inside the background loop through `run(factory)`. Startup is `connect()` plus `is_user_authorized()`; an unauthorized session stops with a setup instruction and never prompts. |
| LQ-2 | `live.py` shutdown | latent (same as LQ-1) | `disconnect()` has the same sync/async branching. | It runs on the loop. `close()` is idempotent, cancels pending presses, stops and joins the loop thread and closes the loop. A failed startup closes everything it opened. |
| LQ-3 | `live.py` startup error | the unauthorized path raised `SystemExit` inside the loop, which killed the loop thread instead of resolving the call | `SystemExit` is a `BaseException` that the loop does not deliver to the future. | An internal `SessionNotAuthorized` is raised in the loop and converted to `SystemExit` on the caller's thread. |
| LQ-4 | `live.py` callback presses | L2-DUPLICATE-CALLBACK, L2-STALE-CALLBACK and L2-CONFLICT-OVERRIDE failed with `MessageIdInvalidError` from `GetBotCallbackAnswerRequest` | Real Telegram refuses a press on a control the bot has already removed by editing the message, so the press never reaches the bot. The local endpoint delivers it anyway. Separately, the worker acknowledges a first press by editing the message rather than calling `answerCallbackQuery`, so every first press blocked until Telegram's callback timeout (about 10–15 s). | A platform refusal is recorded as `callbackRefused` only when the bot's latest recorded version of the message no longer carries that control. A refusal while the control is still shown, or for a message never seen from the bot, is raised. A press now waits at most `PRESS_WAIT` (2.5 s); the bot's answer or Telegram's timeout is recorded by the loop when it arrives. The duplicate and replay assertions are unchanged: a second press causes no new effect and produces nothing but an answer. |
| LQ-5 | `cases.reminder_delivery` | `slot row [('sent', <test user id>, 79)]` | In a private chat each side has its own message-id box. The worker stores the bot-side id (79); Telethon sees the user-side id. Locally the ids coincide. | Live adapters declare `same_message_ids = False`. In that mode the case requires the slot to be `sent` to the test user's chat, with a positive message id that matches exactly one journal `sent` outcome for the same chat and message. It already proves exactly one delivery. The local endpoint keeps the original exact-id assertion. |
| LQ-6 | `cases.settle` | timing (no failure observed) | Live edits arrive as a separate update after the network round trip; the 0.8 s quiet window is tuned for the local endpoint. | `settle()` uses the transport's `quiet` window: 3.0 s for `LiveApi`, unchanged 0.8 s locally. |

Scope note on LQ-4. Over real Telegram, the second press in DUPLICATE-CALLBACK, the confirm-after-cancel press in
STALE-CALLBACK and the CONFLICT-OVERRIDE replay were refused by Telegram (`callbackRefused`). They never reached the
worker. The live run therefore proves the user-visible outcome: no second effect in the database, and no new bot
message. The worker's own stale and duplicate settlement for a press that does arrive is proven by the same cases on
the local endpoint (23/23), and in L2-SLOW-DUPLICATES. `callbackRefused` is not one of the methods `since()` returns,
so in those cases `again` contains only answers or nothing.

The adapter was reviewed end to end for the same class of problem:

- Startup, send, press and shutdown now all run on the loop.
- Event handlers are real `async def` callbacks that Telethon awaits.
- Polling is done by the worker over the Bot API, not by Telethon.
- `prepare()` opens and closes a probe `LiveApi` through the same path.

## Regression tests

`tests/test_l2_live_telethon.py` (11 tests) uses the real `telethon.TelegramClient`, `StringSession`, event registration
and `disconnect()`. Only the network coroutines (`connect`, `is_user_authorized`, `get_me`, `get_entity`,
`send_message`, `_call`) are replaced, and each replacement records the thread and loop it ran on.

What they cover:

- Reproduction of the original `TypeError` with Telethon's own synchronous `disconnect()`.
- Every startup, send and request call runs on the `l2test-telethon` loop.
- Answer recording, and timeout recording without raising.
- Refusal recorded when the control is gone, and raised when it is still shown or unknown.
- A background press completes later, and `close()` cancels a waiting press.
- The real handlers record bot messages and edits.
- Idempotent close, and use after close is refused.
- An unauthorized session refuses without prompting and leaves no thread behind.

Against the old `live.py` these tests fail with `TypeError: A coroutine object is required`, the exact live error. The
module imports Telethon only while it runs and removes it from `sys.modules` afterwards. This keeps the suites that
assert Telethon is never imported in their process valid. The readiness stub in `tests/test_l2r_final.py` now models
`connect()`/`is_user_authorized()` and fails if `start()` is called.

## Results

Live, `PYTHONDONTWRITEBYTECODE=1 $HOME/venvs/m2-context-safe/bin/python -B scripts/l2test.py --mode live --credentials ~/.config/dincharya-l2 --keep-on-failure`:

| Run | Scope | Result |
|-----|-------|--------|
| 1 | 18 live cases, after LQ-1–LQ-3 | 14/18; LQ-4 (three callback cases) and LQ-5 (reminder delivery) |
| 2 | the four failed cases, after LQ-4–LQ-6 | 4/4, exit 0 |
| 3 | all 18 live cases | **18/18, exit 0** |

Run 3 per-case timings:

| Case | Time |
|------|------|
| BIND | 3.7 s |
| LOOKUP-CIVIL | 3.8 s |
| LOOKUP-PANCHANG | 4.6 s |
| CIVIL-DAILY-APPROVE | 7.5 s |
| CIVIL-WEEKLY-REJECT | 7.4 s |
| CIVIL-YEARLY-APPROVE | 7.5 s |
| CIVIL-MONTHLY-APPROVE | 7.4 s |
| PREFERENCE-OFFSETS | 7.4 s |
| CLARIFY | 11.3 s |
| PAUSE-RESUME | 60.1 s |
| MODIFY-CANCEL | 26.3 s |
| DUPLICATE-CALLBACK | 27.8 s |
| STALE-CALLBACK | 13.7 s |
| CONFLICT-OVERRIDE | 49.8 s |
| LUNAR-WITHHELD | 16.3 s |
| REMINDER-DELIVERY | 69.0 s |
| CRASH-BEFORE-SEND-RESTART | 122.7 s |
| LUNAR-SCHEDULE | 27.1 s |

After every run, no `l2test` container remained and run 3 kept no run directory. Run 1's kept diagnostics directory
was inspected and then removed.

These case assertions held over real Telegram:

| Area | Cases |
|------|-------|
| Database persistence (proposal state, occurrences, offer state, journal operations) | civil approve/reject, MODIFY-CANCEL, PAUSE-RESUME, CONFLICT-OVERRIDE |
| Reminder delivery (one message, slot `sent`, journal outcome) | REMINDER-DELIVERY |
| Duplicate prevention | DUPLICATE-CALLBACK, CONFLICT-OVERRIDE replay, CRASH-BEFORE-SEND-RESTART (one delivery after restart) |
| Civil scheduling | DAILY, WEEKLY, MONTHLY, YEARLY, PREFERENCE-OFFSETS |
| Lunar scheduling | LUNAR-SCHEDULE, LUNAR-WITHHELD |
| Callbacks | confirm/cancel/replace/approve/inspect presses, stale and duplicate presses |
| Cleanup | runner container removal, CLEANUP-FAILED gating |

The five local-only cases remain local-only by design: FOREIGN-ACTOR, the two fault-injection cases, SLOW-DUPLICATES
and DISCONNECT-RESTORE.

Local endpoint, `scripts/l2test.py`: **23/23 passed, exit 0**, no container or run directory left. Offline suite, `-m unittest discover -s tests`: 2417 tests, OK
(skipped 10).

Candidate revision: `0e120a6a3ea8f66c3299807d32fdd47cd67f0ad9` on `development/m2-personal-l2r` (local, not pushed). The commit that follows records only this revision and the review brief.
