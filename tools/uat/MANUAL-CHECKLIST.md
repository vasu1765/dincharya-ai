# Attended manual Telegram checklist (live functional requirements)

One owner-attended session, about 50 minutes, in the owner's own Telegram client. It replaces the runner's Stage A
and covers the functions the read-only runner cannot touch. Facts below are quoted from the release source in this
checkout (paths relative to the repository root); nothing is invented. Where a source string depends on live
data it is shown with `<...>`.

## Before you start

- Operator preflight (outside this checklist): the bot runs release `b7bc839` with `DINCHARYA_MODEL_MODE=mock`.
- No runner, other client or other person uses the chat. No other UAT run is active.
- Choose one 4-hex session code, e.g. `a1b2`. Every title below is `UAT-M <code> <Purpose>`. Titles accept letters,
  digits, spaces, `'` and `-` (`dincharya/local_intent.py:23`). Write the code here: `____`.
- Record `/settings` first (step 9 restores it).

**Authorisation.** Every Confirm in steps 1-8 and the settings approval in step 9 changes the LIVE schedule or
preferences, and the cleanup Confirms in the last section cancel those schedules. Cancel presses and read commands
change nothing. By starting you authorise exactly these confirmations for synthetic `UAT-M` items only. Never Confirm
anything else, and never approve a conflict override.

Dates: use `tomorrow` (valid words: `today|tomorrow|on YYYY-MM-DD|every day|daily|every <weekday>`,
`local_intent.py:22`). Clock like `7 AM` or `4:30 PM`. Tail after `;` sets reminders (`none`, `at start`,
`15 minutes before`, combined with `and`). A duration is written `for 45 minutes` (or `from 9 AM to 9:45 AM`)
before the `;` (`recurring_intent.py:69-74`). Do not use the words Daily, Weekly, every or a weekday inside a title:
the parser rejects them as recurrence words. Every input below was checked on the offline dispatcher of this release.

## Part 0: live reads (about 5 minutes, changes nothing)

These replace the automated read-only run, which was not independently verified as safe and is not used for M2.
Send each line exactly. Pass: the reply is a factual answer from live data with no Confirm, Cancel or Keep rule
button (only `Next`/`Previous` paging is allowed), and nothing is drafted.

| # | Send | Expected |
| --- | --- | --- |
| R1 | `/help` | Command and syntax help |
| R2 | `/status` | Operator status, no error |
| R3 | `/date` | Today's civil date in IST |
| R4 | `/panchang` | Today's Delhi Panchang/Tithi |
| R5 | `Delhi tithi on 2027-08-15` | The Tithi for that date |
| R6 | `/details What was the Tithi on 6 December 2023?` | The Tithi with calculation details |
| R7 | `/observance janmashtami 2025` | The observance date with its qualification |
| R8 | `When is the next Ekadashi?` | A date, or an honest "not supported" reply. Never a guess |
| R9 | `What was the Tithi on 1 January 1850?` | Withheld: outside the supported range. No guessed Tithi |
| R10 | `/unknowncommand` | Unsupported command, points to /help |

## Steps

Common expected facts:
- Preview message (`daily_review.py:248`): `<title>\n<Once|Daily|Every <Weekday>> · <DD Mon YYYY · hh:mm AM IST>\nReminders: <list|none>`
  with buttons Confirm and Cancel. Nothing is saved before Confirm.
- After Confirm the same message is edited to `Confirmed · <title>\n<DD Mon YYYY · hh:mm AM IST>` (`daily_review.py:13,317`).
- After Cancel it is edited to `Cancelled · <title>\n<time line>` (`daily_review.py:13,317`).
- A time with a duration reads `<start> to <DD Mon YYYY, HH:MM> IST · <N> min` (`daily_review.py:101-106`).

| # | Step (send exactly) | Expected | Pass | Mutates |
| --- | --- | --- | --- | --- |
| 1 | `Schedule UAT-M ____ Once tomorrow at 7 AM; 15 minutes before` | Preview as above: `Once · <tomorrow> · 07:00 AM IST`, `Reminders: 15 min before`. Press **Cancel**. | Edit reads `Cancelled · UAT-M ____ Once`; `/upcoming` shows nothing for it. | no |
| 2 | Resend step 1, press **Confirm**. | Edit `Confirmed · UAT-M ____ Once\n<tomorrow> · 07:00 AM IST`. | `/upcoming` lists `07:00 · Duration unspecified · UAT-M ____ Once` (`daily_queries.py:57-82`). | yes |
| 3 | `Schedule UAT-M ____ Stretch every day at 6:30 AM; none` | Preview `Daily · <date> · 06:30 AM IST`, `Reminders: none`. Confirm. | Edit `Confirmed · UAT-M ____ Stretch`; `/rules` lists `UAT-M ____ Stretch · Daily at 06:30` (`daily_live.py:609-619`). | yes |
| 4 | `Schedule UAT-M ____ Review every Friday at 4:30 PM; 15 minutes before and at start` | Preview `Every Friday · <next Friday> · 04:30 PM IST`, `Reminders: at start, 15 min before`. Confirm. | Edit `Confirmed`; `/rules` shows `Every Friday at 16:30`. | yes |
| 5 | `Schedule UAT-M ____ Span tomorrow at 9 AM for 45 minutes; none` | Preview time line `<start> to <end> IST · 45 min`. Confirm. | `Confirmed` edit carries the same line; `/upcoming` shows `09:00–09:45 · 45 min`. | yes |
| 6 | Conflict: `Schedule UAT-M ____ Overlap tomorrow at 9:15 AM for 30 minutes; none` | Preview contains `Conflict: overlaps 'UAT-M ____ Span' at 09:00 (45 min).` and `This appointment cannot be confirmed as drafted. Change the time or cancel.` / `This check is advisory; confirmation is final.` (`daily_review.py:237-246`). Press **Cancel** only. | Conflict disclosed; cancelled; no override offered or approved. | no |
| 7 | Approval enforcement: send `Schedule UAT-M ____ Gate tomorrow at 11 AM; none`, wait 60 s, then `/upcoming`. | Preview only. | `Gate` absent from `/upcoming` and `/rules`. Press **Cancel**. After the edit the buttons are gone, so a stale second press cannot be made from the UI; the source notice for it is `Already confirmed. To change it, request a new review.` / `Already cancelled.` (`daily_review.py:15`). | no |
| 8 | Modify: `/rules`, press `Modify <n>` on the Review row. | Text `Send the complete replacement starting with Replace with Schedule. ...` (`daily_live.py:833`). Send `Replace with Schedule UAT-M ____ Review every Friday at 5 PM; none`. | A replacement preview appears (Confirm plus Cancel or Keep rule). Confirm. Edit reads `Replacement confirmed · ...` (`daily_review.py:13`); `/rules` shows 17:00. | yes |
| 9 | Preferences: `/settings` (record it), then `/settings set default_duration 20` | `/settings` lists `Settings · r<N>`, `Delhi · Asia/Kolkata`, one `<field> · <value>` line per field (`preference_review.py:54-60`). The set command shows `Settings · r<N>\ndefault_duration · <old> → 20\nApplies to new proposals.` with Confirm and Reject. Confirm: `Settings approved for new proposals.` (`:106`). Restore: `/settings set default_duration <original>` (or `unset` if it showed `Unset`), Confirm. | `/settings` equals the first recording; revision numbers differ. | yes |
| 10 | Lunar: send `Schedule UAT-M ____ Lunar every Ekadashi at 6 AM`. The bot first asks `Approve the first occurrence in each Paksha only, or automatic future occurrences?`; reply `automatic`. If it then asks `Choose Amanta or Purnimanta and ordinary or Adhika.` (`daily_live.py:927`, shown when `/settings` has no `lunar_convention`/`intercalation`), reply `Amanta ordinary`. | Either a preview whose first line is `UAT-M ____ Lunar · <freq> lunar recurrence · both Pakshas` with `Shukla:` / `Krishna:` lines and `Common coverage ...` (`daily_live.py:969-975`), or `No unique compatible coverage for both Pakshas. No schedule was proposed.` (`:961`). | Preview: press **Cancel**, edit `Cancelled · UAT-M ____ Lunar\n<time>`. Withheld text: record as qualification withheld (acceptable). Do not Confirm. | no |
| 11 | Pause and resume: `/rules`. | Pause exists only if the conflict router is attached (`daily_live.py:660-696`, button `Pause <n>` at `:620-623`). If there is no `Pause <n>` button: record NOT AVAILABLE, not a defect. If present: press `Pause <n>` on the Stretch row; the bot sends `Confirm pause of this schedule` with a `Pause` button (`conflict_action_routing.py:210`); press it. `/paused` lists `Paused civil schedules` with `Resume <title>` (`daily_live.py:654`; `/paused` also needs the router, `:481`); press it, then the `Resume` button on `Confirm resume of this schedule`. | Pause and resume complete without error; the outcome text is not fixed in source, so record exactly what the bot shows. | yes (optional) |
| 12 | Reminder delivery: at least 8 minutes before a minute `HH:MM` (IST, later than now, same day), send `Schedule UAT-M ____ Ring today at HH:MM; 5 minutes before`. Confirm. Wait. | At `HH:MM` minus 5 the bot sends `UAT-M ____ Ring · <DD Mon YYYY>, <hh:mm> AM/PM IST` showing the start time (`journal_runtime.py:120`, `personal_service.py:28`). The older operator sender instead sends `Reminder: <title>\n<date> <time> (<tz>)` plus `Scheduled in advance (5 min before start).` (`reminder_adapters.py:122-124`). | Message arrives within 2 minutes of due time. Record which form. If nothing arrives, record FAIL with the time. | yes |
| 13 | Cancellation: `/rules`, press `Cancel <n>` for each `UAT-M` row (Once, Stretch, Review, Span, Ring). | `Cancel future occurrences of <title>?` with Confirm and Keep rule (`daily_live.py:850`). Press **Keep rule** once on one row: edit `Change declined · original kept · <title>` and `/rules` still lists it. Then Confirm for each row. | Edit reads `Future schedule cancelled · <title>\n<time line>` (`daily_review.py:13`); the row leaves `/rules`. | yes |

If a `Once` appointment is not listed by `/rules` (only rules appear there), record it and cancel it from the
preview step instead; do not leave any `UAT-M` item active.

## Cleanup verification

Run `/rules` (all pages), `/upcoming`, `/today`, `/tomorrow` and `/paused` (if the router exists). Pass: no `UAT-M`
text appears (`No active rules on this page.` / `No appointments in this window.` are the empty forms, `daily_live.py:607`,
`daily_queries.py:57-82`), and `/settings` equals the value recorded at the start.

## Results

| Step | Pass / Fail / N-A | Observed text (copy exact) | Notes |
| --- | --- | --- | --- |
| R1–R10 | | | |
| 1 | | | |
| 2 | | | |
| 3 | | | |
| 4 | | | |
| 5 | | | |
| 6 | | | |
| 7 | | | |
| 8 | | | |
| 9 | | | |
| 10 | | | |
| 11 | | | |
| 12 | | | |
| 13 | | | |
| Cleanup | | | |

Session code ____ · Date ____ · Start ____ · End ____ · Signature ____
