# M5: morning message and reminder buttons (P1, P2)

**Built, not approved for release.** Branch `development/m5-companion-01`.

**Changed from the text below:** no separate "did not confirm" message and no `check_started_at` column. An unconfirmed morning message or Later reminder is
never sent again and is counted in `/status`; the health message (P3) may name it.

## 0. As built (27 December 2026)

Files: `e0040_00_daily_companion.sql`, `dincharya/daily_notice.py`, `tests/test_daily_notice.py`, `tools/l2test/companion.py` (`--suite companion`).
The sections below are the design. These points differ:

- **Lookup:** a press finds the reminder by its Telegram message, also for a repeated reminder, which has the same three buttons.
- **"Another reminder comes first"** covers every reminder of the event up to 5 minutes after the chosen time. Later is still stored: it is sent if that other
  reminder is dropped.
- **Done** works on a message of any age, and also ends every Later of that event that waits. Only Later has the 24-hour limit, counted from when the
  message was sent (`beta.attempt.at` for ordinary reminders).
- **Later is replaced** when another reminder of the event was really sent after the press, even one that was due before it. A time that has passed is
  never shown: the answer then says `now`.
- **Other messages of the event:** when Done or a newer Later ends their waiting Later, they are edited once to `Done.` or `Replaced by a newer Later.`
- **Unknown message:** if Telegram delivered a repeated reminder but its answer was lost, its buttons say
  `I can’t match this message to a reminder. See /today.`
- **Morning message** is prepared in one pass of the loop and sent in the next, so ordinary reminders come in between. It waits while one is due within
  45 seconds. Its calendar lines get 10 seconds, counted by the clock on the wall, so a sleep ends them. A text older than 30 seconds is prepared again.
- **Midnight:** a morning message whose day is over never starts. That day is missed; the next one comes at its time.
- **Refused messages** wait a minute each and hold up no other. Later comes before the morning message.
- **`/status`** counts unconfirmed messages of the last 7 days, and shows the line only when there are any.
- **Setting:** `7:00 AM`, `7 am`, `07:00` or `off`. An open preview or question stays open when a reminder button is pressed.
- **An error in the new code** is logged and tried again after a minute. A failed press says `That did not work. Please press again.`
- **Not journaled (decision):** Later only repeats an approved reminder, and rows of another epoch never send. A restore therefore loses open Later presses.
- **Rehearsal:** the upgrade has one file, so the failure is a second, broken step after it has been committed. `L3-M5-UPGRADE` replaces `L3-M4-UPGRADE`.
- **Rollback:** to the M4 code only with the database snapshot, as `upgrade-session.py rollback` does. M4 code refuses a saved `morning_message`.

---

Design only: I changed nothing and ran no tests. M5 is "Not assigned" until M4 is accepted (`docs/M5_PLAN.md`).

## 1. Design
One table, one sender, using the reserve/start/finish pattern of `lunar_continuity.py:50` and `e0039_01:20,256,304,315`.

**`database/experimental/m5/e0040_00_daily_companion.sql`**
- **`beta.daily_notice`**: `id, epoch, kind(morning|later), day, slot→beta.slot, source_message, due, pressed_at, started_at, message, check_started_at, closed(done|covered|cancelled)`. UNIQUE(epoch,day), UNIQUE(source_message), and the `journal_force_sync` trigger.
- **Gateway functions**:
  - `reserve_daily_notice`
  - `start_daily_notice`
  - `finish_daily_notice`; NULL clears `started_at` and keeps the row
  - `press_reminder(actor,bot,message,choice)`
- **Setting**: extend `valid_preferences`, the version trigger and its CHECK (`e0038_01:49-67`).

**New `dincharya/daily_notice.py`**: `send_due`, `morning_text`, `callback`. It reuses `_not_sent` (`lunar_continuity.py:44`) and is called beside `send_lunar_notice` (`daily_live.py:1838`).

**P1**
- **Setting**: `morning_message` = `"HH:MM"`; absent means off. Add it to `STUDY_FIELDS` (`preferences.py:19`), `change_value` and `EXPLAIN` (`preference_review.py:63,16`). Its preview needs its own effect line, because "Applies to new schedules only" would be wrong.
- **Text**: the `/today` query, `agenda()` and `agenda_note` (`daily_live.py:730-739`, `adhyayan/gateway.py:551`), plus the sun and Tithi lines from `calendar_request` (`daily_live.py:347`). It is built before `start`.

**P2**
- **Buttons**: add them in `transport` (`journal_runtime.py:115`) when there is no study topic. Study reminders keep their report buttons.
- **Callback data**: only `rem/10`, `rem/60`, `rem/done`. The database finds the reminder from the pressed message through `beta.slot` UNIQUE(chat,message) (`0001_civil.sql:49`) or `daily_notice.message`. Claim and finish stay unchanged.
- **Routing**: in `callback_update` (`daily_live.py:1168`).

**Journal**
- The setting uses the existing journaled `preference_change`, which stores only a digest.
- Neither message is journaled, like lunar notices. D29 says everything that can cause a reminder is journaled, so record a short decision: Later repeats an already approved reminder, and rows of another epoch never send.

## 2. What the owner sees
Morning (example data):
```
Today, Sun, 27 Dec 2026 (IST)
6:30 AM · Walk
No appointments.            (only when empty)

Study
Maths: next topic Matrices
Revision due: 2 · /review

Sunrise: 7:12 AM · Sunset: 5:32 PM
Tithi at sunrise: Krishna Chaturthi
```
- **Calculation fails:** `Tithi and sunrise are not available now. Try /panchang.`
- **Reminder:** text unchanged, buttons `Later 10 min` `Later 1 hour` `Done`.
- **After Later:** line `Again at 7:10 PM.`, button `Done`.
- **Another reminder comes first:** `Your next reminder for this comes at 6:45 PM.`
- **After Done:** line `Done.`, no buttons.
- **Repeat press:** `Already set: again at 7:10 PM.` or `Already closed.`
- **Old or unknown:** `This reminder is too old. Please schedule it again.`
- **Schedule gone:** `This schedule was cancelled or changed. No later reminder.`
- **Unconfirmed:** `Telegram did not confirm the 7:10 PM reminder for Yoga. It may already be above.` / `Telegram did not confirm this morning's message. If it is not above, send /today.`

## 3. Behaviour

| Case | Result |
| --- | --- |
| STOP, no connection, refusal | Certainly not sent: row kept, retried |
| Unknown outcome, or crash after start | Never repeated. After 2 minutes, one "did not confirm" text, itself never repeated; `/status` counts it |
| Restart, renewal | Rows survive; renewal keeps the epoch (`0030:1`) |
| Restore | Old-epoch rows never send; settings are stored per epoch, so the morning message is off until set again |
| 03:30 maintenance | Due rows go out after the restart |
| Asleep at the chosen time | Morning message on waking, the same IST day. Later is sent however late |
| Off the whole day | No morning message for that day, and nothing says so |
| Set after that time today | Today's comes at once; the preview says so |
| Cancelled, replaced or paused after Later | Checked at sending (rule active, occurrence enabled, `lunar_rule_allowed`). Not sent; the old message is quietly edited to say why |
| One date moved after Later | Already refused once a reminder was attempted (`e0036_01:117`) |
| Pressed twice, or replayed after a crash | Same row, same answer |
| Old message | Accepted for 24 hours after its due time |
| Second reminder of the same event | If sent after the press, it closes Later as `covered`. If due within 5 minutes, Later waits. If that one is dropped, Later is sent |
| Later on two messages of one event | The newest press wins |

- **Existing limits, unchanged:** ordinary reminders overdue beyond `authority.lookback` are cancelled without a message (`0017:152`). An uncertain ordinary delivery still stops operation.
- **Edits and button notices** must catch transport errors and must not use `ui_call`: an unsettled one makes `recording_ready` false (`0004:20`).

## 4. Work order

| Step | Size |
| --- | --- |
| 1. e0040, manifest, `tools/l2test/pg.py`, rehearsal stage, `regenerate-release-manifest.py`, `upgrade-session.py` | M, ~200 lines |
| 2. Sender and unknown-outcome text | S, ~90 |
| 3. P2 buttons and callback | M, ~110 |
| 4. P1 setting and text | S, ~90 |
| 5. Offline and L2 tests, `/status` line, docs | M, ~300 |

- **No owner answer needed:** steps 1 to 3 and the P1 text. Question 3 only switches one text on or off.
- **Owner decisions:** assigning M5, merging, installing.
- **Rollback:** M4 code rejects a saved `morning_message` as an unknown setting, so rollback must also restore the database snapshot. Without e0040, hide the setting and the buttons.

## 5. Failing tests first
Offline, `tests/test_daily_notice.py` (copy the `Fake` in `tests/test_lunar_continuity.py`):
1. Start is stored before sending; an unknown outcome gives one check text and no repeat.
2. STOP, 429 and connection errors retry the same row.
3. Morning text: full, empty, learning off, calculation failed.
4. Study reminders keep their buttons; ordinary text is byte-identical.
5. `morning_message` accepts `07:00` and `off`, refuses `25:00`; old snapshots stay version 1.
6. A failed edit does not stop the service.

L2 with PostgreSQL:
1. Morning once across a kill and restart, and after a time change the same day.
2. Later sends exactly one; double press; crash before the acknowledgement.
3. Second reminder sent, imminent, or dropped by lookback.
4. Cancel, pause and replace after Later.
5. New epoch sends nothing old.
6. The e0040 rehearsal leaves existing rows unchanged.

## 6. Questions for the owner
1. **Which morning time, and all three parts?** Recommended: 7:00 AM, all three, no setting per part.
2. **If the laptop wakes late, send the morning message anyway?** Recommended: yes, any time that day.
3. **If Telegram does not confirm, send one "may already be above" text?** Recommended: yes. Without it, a loss shows only in `/status`.

I assume Done only closes the message, as M5_PLAN recommends.

## 7. Left out
- Free snooze times, and Later on study reminders
- A Done history
- Hindi texts, and choosing or ordering morning parts
- A note about a wholly missed day
- Changes to slots, claim, lookback, journal format or lunar notices
