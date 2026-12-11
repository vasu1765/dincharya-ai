# M2 manual functional acceptance: one attended Telegram session (owner)

About 60 minutes in your own Telegram client, against the live bot (release `b7bc839`, mock model mode).
Every test activity is synthetic, titled `UAT-M <code> <Purpose>`, placed in a slot you verify as free, and
cancelled before the session ends. Facts are taken from the release source; every scheduling input below was
run through the release's own dispatcher offline and produced the stated preview.

## Authorization (what changes your live data)
Changes: the Confirm presses in steps 3, 4, 5, 7, 9, 10, 11 and 12, and the preference change and restore in
step 13. Everything else is a read or a Cancel of an unconfirmed preview. Confirm only `UAT-M` items, never a
conflicting draft, and never anything else. If anything unexpected happens: stop, Confirm nothing more, and run
the cleanup section for the items already confirmed.

## Rules that keep the test away from your real schedule
- **Free slots only.** Never use your 06:30 AM Havan or the Friday 04:30 PM study class. The default slots below
  are late evening. In step 1 you check them against `/today`, `/tomorrow`, `/upcoming` and `/rules`. If any
  default slot is occupied, pick another free time and use it consistently.
- **Explicit parameters always.** End every request with explicit reminders (`; none` or
  `; 10 minutes before`) and an explicit `; point`, or put `for N minutes` before the `;`. Your saved
  `default_duration` and reminder preferences then do not apply (`daily_live.py:418-424`, `:855-866`).
- **Titles** may not contain Daily, Weekly, every or weekday words.
- **Cancellation route, established before any Confirm.** `/rules` lists every active rule, and every active
  one-off appointment that still has a future occurrence, with a `Cancel <n>` button on each row
  (`database/personal/0015_lunar_members.sql`, `ui_rule_page_v2`; `daily_live.py:609-624`). All confirmed test
  items are cancelled there, and a one-off only while it is still in the future. Never try to cancel a
  confirmed item from its old preview: that preview is consumed and has no buttons.

## Step 1: record the starting state (changes nothing)
1. `/settings`: copy the whole reply into the results table. Note `default_duration`, `reminder_offsets`,
   `lunar_convention` and `intercalation`.
2. `/today`, `/tomorrow`, `/upcoming` and `/rules` (all pages): confirm that nothing of yours falls in these
   slots, tomorrow unless stated (IST):

   | Slot | Purpose |
   |---|---|
   | 21:10 | Once |
   | 21:40 | Gate |
   | 22:00–22:45 | Span |
   | 22:15–22:45 | Overlap, conflicting only with Span |
   | 23:10 daily, from today | Stretch |
   | 23:20 / 23:30 every Sunday | Review |
   | Today, now + 15 min | Ring |

3. Choose a 4-hex session code (e.g. `a1b2`) and write it here: `____`. It replaces `____` below.
4. Check that `/rules` shows `Modify`/`Cancel` buttons on its rows. Note whether a `Pause <n>` button exists
   (used in step 10).

## Step 2: live reads (changes nothing)
Pass for every line: a factual reply, no Confirm, Cancel or Keep rule button (only `Next`/`Previous` paging),
and nothing drafted.

| # | Send | Expected |
|---|---|---|
| R1 | `/help` | Command and syntax help |
| R2 | `/status` | Operator status, no error |
| R3 | `/date` | Today's date in IST |
| R4 | `/panchang` | Today's Delhi Panchang/Tithi |
| R5 | `Delhi tithi on 2027-08-15` | The Tithi for that date |
| R6 | `/details What was the Tithi on 6 December 2023?` | The Tithi with details |
| R7 | `/observance janmashtami 2025` | The date with its qualification |
| R8 | `When is the next Ekadashi?` | A date, or an honest "not supported" reply. Never a guess |
| R9 | `What was the Tithi on 1 January 1850?` | Withheld: outside the supported range |
| R10 | `/unknowncommand` | Unsupported command, points to /help |

## Step 3 onward
Common expected facts (`daily_review.py:13,248,317`):
- **Preview:** `<title>`, `<Once|Daily|Every <Weekday>> · <DD Mon YYYY · hh:mm AM/PM IST>`,
  `Reminders: <...>`, with buttons Confirm and Cancel. Nothing is saved before Confirm.
- **Confirm** edits it to `Confirmed · <title>` plus the time line.
- **Cancel** edits it to `Cancelled · <title>` plus the time line.

| # | Do exactly | Expected | Pass | Changes |
|---|---|---|---|---|
| 3 | `Schedule UAT-M ____ Once tomorrow at 9:10 PM; 15 minutes before; point` → Confirm | Preview `Once · <tomorrow> · 09:10 PM IST`, `Reminders: 15 min before` → `Confirmed · UAT-M ____ Once` | **Route gate:** `/rules` now lists `UAT-M ____ Once` with a `Cancel <n>` button. If it does not: STOP the session, Confirm nothing more, report | yes |
| 4 | `Schedule UAT-M ____ Gate tomorrow at 9:40 PM; none; point`, wait 60 s, send `/tomorrow` and `/rules`, then press **Cancel** on the Gate preview | Preview only | Gate is absent from `/tomorrow` and `/rules` before Cancel; the edit reads `Cancelled · UAT-M ____ Gate` | no |
| 5 | `Schedule UAT-M ____ Span tomorrow at 10 PM for 45 minutes; none` → Confirm | Time line `<start> to <DD Mon YYYY, 22:45> IST · 45 min` (`daily_review.py:101-106`) | `/rules` lists Span · `45 min` with `Cancel <n>` | yes |
| 6 | `Schedule UAT-M ____ Overlap tomorrow at 10:15 PM for 30 minutes; none` | Preview includes `Conflict: overlaps 'UAT-M ____ Span' …` and `This appointment cannot be confirmed as drafted. Change the time or cancel.` (`daily_review.py:237-246`) | Only Span is named. Press **Cancel** (unconfirmed preview); edit `Cancelled · …` | no |
| 7 | `Schedule UAT-M ____ Stretch every day at 11:10 PM; none; point` → Confirm | Preview `Daily · …` | `/rules`: `UAT-M ____ Stretch · Daily at 23:10` with `Cancel <n>` | yes |
| 8 | `Schedule UAT-M ____ Lunar every Ekadashi at 9 PM; none`. To `Approve the first occurrence in each Paksha only, or automatic future occurrences?` reply `automatic`. If asked `Choose Amanta or Purnimanta and ordinary or Adhika.` (`daily_live.py:927`), reply with **your recorded `lunar_convention` and `intercalation`** (if they are unset, your own tradition; do not guess) | Either a preview `uat-m ____ lunar · … lunar recurrence · both Pakshas` (the lunar parser lowercases the title) with `Shukla:`/`Krishna:` lines (`daily_live.py:969-975`), or `No unique compatible coverage for both Pakshas. No schedule was proposed.` (`:961`) | Preview: press **Cancel** (unconfirmed), never Confirm. Withheld text: record it | no |
| 9 | `Schedule UAT-M ____ Review every Sunday at 11:20 PM; none; point` → Confirm | Preview `Every Sunday · <13 Dec 2026> · 11:20 PM IST` | `/rules` lists Review with `Modify <n>` and `Cancel <n>` | yes |
| 10 | **Pause and resume** on Stretch: `/rules`, press `Pause <n>` on the Stretch row; on `Confirm pause of this schedule` press `Pause`; `/paused`; press `Resume UAT-M ____ Stretch`, then `Resume` | Router texts (`conflict_action_routing.py:210`, `daily_live.py:654`) | Pause, then resume, both complete. **If there is no `Pause <n>` button: record FAIL, "Pause/Resume not available".** This is an M2 requirement (SCH-05); it is not N/A. The release's personal schema lacks the unified router interface (`daily_live.py:660-670`) | yes |
| 11 | **Modify** Review: `/rules` → `Modify <n>` on Review → reply text `Send the complete replacement starting with Replace with Schedule. …` (`daily_live.py:833`) → send `Replace with Schedule UAT-M ____ Review every Sunday at 11:30 PM; none; point` → Confirm the replacement preview | `Replacement confirmed · UAT-M ____ Review` (`daily_review.py:13`) | `/rules` shows Review at 23:30 | yes |
| 12 | **Reminder delivery:** pick a free start time S, at least 15 min from now, today. Send `Schedule UAT-M ____ Ring today at S; 10 minutes before; point` → Confirm → check `/rules` lists Ring with `Cancel <n>` | At S − 10 min: `UAT-M ____ Ring · <DD Mon YYYY>, <hh:mm AM/PM> IST` (`journal_runtime.py:120`), or `Reminder: …` plus `Scheduled in advance (10 min before start).` (`reminder_adapters.py:122-124`) | Arrives within 2 minutes of S − 10; record which form. **Immediately** cancel Ring via `/rules` → `Cancel <n>` → Confirm, before S. No reminder by S − 7: record FAIL and still cancel Ring | yes |
| 13 | **Preferences:** `/settings set default_duration 20` (use 25 if it already shows 20) → Confirm → `/settings`; then restore with `/settings set default_duration <recorded value>` (or `unset` if recorded as unset) → Confirm | `Settings · r<N>` / `default_duration · <old> → 20` / `Applies to new proposals.` → `Settings approved for new proposals.` (`preference_review.py:54-80,106`) | `/settings` shows 20, then after the restore matches step 1 exactly (revision may differ) | yes |
| 14 | **Cancellation:** `/rules` → `Cancel <n>` on Once → **Keep rule** | `Cancel future occurrences of UAT-M ____ Once?` (`daily_live.py:850`) → `Change declined · original kept · UAT-M ____ Once` | Once still listed | no |
| 15 | Cancel every remaining `UAT-M` item from a fresh `/rules`: Once, Span, Stretch, Review → `Cancel <n>` → Confirm each | `Future schedule cancelled · <title>` plus the time line (`daily_review.py:13`) | Each row leaves `/rules` | yes |

## Cleanup verification (must pass before you finish)
- `/rules` (all pages), `/today`, `/tomorrow`, `/upcoming`, and `/paused` if it exists: no `UAT-M` text.
  The empty forms are `No active rules on this page.` (`daily_live.py:607`) and `No paused civil schedules on
  this page.`
- `/settings` equals the step 1 record (revision aside).
- If any `UAT-M` item remains, cancel it via `/rules` → `Cancel <n>`. If that is impossible, record it; it is
  reported for an operator-assisted, owner-approved cleanup. Never touch the database directly.

## Results
| Step | Pass / Fail | Observed text (copy exact) | Notes |
|---|---|---|---|
| 1 (settings record) | | | |
| R1–R10 | | | |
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
| 14 | | | |
| 15 | | | |
| Cleanup | | | |

Session code ____ · Date ____ · Start ____ · End ____
