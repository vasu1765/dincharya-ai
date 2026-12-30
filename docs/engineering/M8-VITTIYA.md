# M8 Vittiya: bills, the smallest version

Engineering candidate on M7 `47d016d`. See [qualification and acceptance](M8-RELEASE.md).
Accepted by the owner: **[A]** bills come first, not invoices or budgets (question 5 there); **[B]** a payment is saved at once, with
Undo, as routine records are. Vittiya notes what the owner types. It touches no bank and no money, and gives no investment, tax or loan advice.
No model (D32). "Tried" means: sent through the offline review on this commit.

## 1. What the owner sees

| They send | Answer |
|---|---|
| `/settings vittiya on` | "Bills: off → on. Existing schedules and reminders stay as they are." [Confirm] [Reject] |
| "Track the electricity bill" / "Bijli ka bill track karo" | "Bill: Electricity · pay the electricity bill, every month on the 5th at 9:00 AM. First due date: 5 Jan." [Save] [Don't save], then "Saved. /bills shows what is open." |
| the same, last date at most 31 days ago | a further button: [Save, 5 Dec is still open] |
| several schedules fit | "Which schedule belongs to Electricity?" with buttons |
| no schedule fits | "A bill needs a schedule for its due dates. Send this first: Remind me to pay the electricity bill on the 5th of every month at 9 AM" |
| "Paid electricity bill 1240" / "Bijli ka bill bhar diya ₹1,240.50" / "बिजली का बिल भर दिया 1240" | **[B]** "Saved: Electricity · due 5 Jan · paid today · ₹1,240." [Undo], then "Removed: Electricity · due 5 Jan · ₹1,240." |
| "Electricity bill paid" (no amount) | "How much was it? Send for example: Paid electricity bill 1240. Nothing was saved." |
| "Paid electricity bill 0" | "Saved: Electricity · due 5 Jan · nothing to pay." It closes a date that needs no payment. |
| `/bills`, "Which bills are open?", "Kaunse bill baaki hain?" | "Open⏎Rent · was due 1 Jan⏎⏎Coming⏎Internet · due 8 Jan⏎⏎Paid in 2027⏎Electricity: 3 paid · ₹3,910" |
| `/bills 2026`, "How much was electricity this year?", "Is saal bijli ka kitna bill aaya?" | "Paid in 2026⏎Electricity: 12 paid · ₹15,480" |
| "Stop tracking the electricity bill" | "Electricity is no longer tracked. Its payments and schedule stay." |
| bills off | `/bills`: "Bills are off. /settings vittiya on turns them on." Sentences are answered as today. |

Morning message, one line after the routines: "Bills: Rent open since 1 Jan · Internet due tomorrow." Only open dates and those due today or
tomorrow; otherwise no line. "Coming" is the next due date of each bill within 31 days.

**Amounts.** One number: 1240, 1,240, 1,24,000 or two decimals, optionally with ₹, Rs, rupees, रुपये; at most ₹1 crore; Devanagari digits work.
"1.2k", "12 hundred", "1240.5", two numbers, or words of a part payment: "I can't read that amount. Send one number, for example 1240 or
1240.50. Nothing was saved." A number of 12 or more digits: "That looks like an account or card number. Nothing was saved."

## 2. Which date is due, and which one a payment closes

A due date is an enabled `beta.occurrence` of the linked schedule, from `first_due` on; its day is the date of `starts` in India. It is
**open** when that day is today or earlier and it has no payment. Dates exist 400 days ahead (`e0035_00:142`, `e0036_00:246`), so an early
payment has a date to belong to. "Paid …" without a date chooses:

1. exactly one open date: that one, except when the next date is nearer to today than the open one: then ask;
2. several open dates: "Which one did you pay?" one button for each date, oldest first;
3. none open, there is only one date in the next 14 days: that date, saved at once. If several are close, confirm the next one first.
   This keeps a repeated payment from automatically closing the following week;
4. none open, the next is later: "Electricity is paid up to 5 Jan. Is this for 5 Feb?" [5 Feb] [Don't save]. This also catches a payment
   that is typed twice.

| Case | Rule and reason |
|---|---|
| paid late | closes the open date; the year is that of the day of payment (today, or "yesterday"/"kal"), not of the due date |
| two payments | one live payment per date (unique index). The second one goes through rules 1 to 4 |
| part payment | not recorded. When the bill is fully paid, send the whole amount |
| wrong or changed amount | Undo, then send it again. No amount is stored with the bill, so another amount next month needs nothing |
| Undo | the payment is marked as removed and the date is open again; works after a restart; a second press gives the same answer |
| date moved | a move makes a new occurrence (`e0036_01:158-164`). A payment is stored with the first one, `original` (`:122`, `:127`), so an early payment moves along. The new date is the due date |
| date skipped | not due. A payment already made stays in the total |
| schedule replaced | dates of all versions belong to the bill (`beta.rule_versions`, `e0042_00:43`). An open old date stays open. When a date was paid early and then replaced, its successor appears open: close it with "Paid … 0" |
| paused, cancelled | only coming dates end (`e0036_01:194`); open ones stay open. Dates that pass during a pause are not due |
| ended by a restore, or a new schedule after a cancel | "Track" again links the new schedule; history stays. While a linked schedule is active: "Electricity already has a schedule. Change it in /rules." |
| overlap on hold | a held date has no occurrence and is not due until it is kept in `/held`; the preview and `/bills` do not promise it |
| 29th, 30th, 31st | the calendar already asks: last day of a shorter month, or skip that month (`gregorian.py:63`, tried). With "skip", nothing is due that month |
| one-time or lunar schedule | works; a lunar one cannot be replaced, so "Track" again |

**Done on a bill reminder does not mean paid.** It ends the reminder as today; `beta.press_reminder` does not change. When the date is still
unpaid the message then reads "Done. The bill is still open. When it is paid, send: Paid electricity bill and the amount." The callback knows only
title and start (`daily_notice.py:140`); two enabled events never share a start (`0001_civil.sql:48`), so the start finds the bill.

**Review corrections before installation.** When two occurrences fall on the same Indian day the buttons include the clock.
A save checks the selected start again. A Telegram retry only matches the exact active bill, occurrence, payment date and paise.
An old button after a move requires a fresh selection. Re-linking the same schedule can extend its coverage earlier but never hide open dates.

## 3. Data: `database/experimental/m8/e0043_00_vittiya.sql`

Schema `beta`, as e0042. SELECT only for `personal_backup`; not journaled (no reminder comes from it, D29). Guard: `beta.routine_days` exists.

- `beta.bill`: `id uuid` PK, `owner_scope text`, `name text` (1 to 40), `state` (`active`, `stopped`), `created`; unique (`owner_scope`,
  `lower(name)`). At most 20 active.
- `beta.bill_schedule`: `rule uuid` PK → `beta.proposal`, `bill` → `beta.bill`, `first_due date`, `linked`.
- `beta.bill_payment`: `id uuid` PK, `owner_scope`, `bill` → `beta.bill`, `occurrence bigint` → `beta.occurrence` (the original one), `request bigint`,
  `paid_on date`, `amount_paise bigint` (0 to 1,000,000,000), `said_at`, `removed_at NULL`; unique (`owner_scope`, `request`), and unique
  (`occurrence`) where `removed_at IS NULL`. Whole paise, so no rounding.

Functions, `SECURITY DEFINER`, only for `personal_gateway`: `bills` (with all rule versions), `save_bill`, `stop_bill`, `bill_dues(actor,bot,last)` (bill,
original occurrence, start, payment), `pay_bill` (repeats the answer for a repeated request; refuses a date that is paid or no longer due),
`undo_bill_payment`, `bill_totals(actor,bot,year)` (count without zero amounts, sum). `save_bill` refuses as `save_routine` does
(`e0042_00:73-79`). `beta.valid_preferences` (`e0042_00:158`) lists all eight sorted combinations of the three domains.

## 4. Code

- `dincharya/vittiya.py`, class `Vittiya`. From `arogya.py`: `without:51`, `name_in:57`, the words that mean calendar `_CALENDAR:37`, `_DAY:39`,
  `when:101`, the flow read → `meant` → `reply_to` → `ask`, and `rule_versions`. Move `sql`, `log`, `answered:177` (keeps an open preview) and the
  checks of `callback:261` to one small base class for both, instead of a copy. Own list of pairs: bijli/बिजली, kiraya/किराया, pani/पानी.
- **Order** (`daily_live.py:557`): open question, **bills, routines**, learning, calendar. Bills come before routines because "Track the
  electricity bill" is read as a routine (tried); starting and stopping a bill needs the word bill/bil/बिल, so "Track yoga" is never taken, and "Track rent"
  stays a routine. Also `model_candidate:408`, `no_answer` (`daily_choices.py:139`), `act` kind `bill` (`:187`), `configure_vittiya` (`:1876`),
  prefix `bi/undo/` (`:1234`), `/bills` in the read-only commands (`:278`) and `/help` (`:727`).
- A payment is claimed only when bills are on, no calendar or learning question waits (as `arogya.py:142`), the **whole** sentence is in the past
  tense ("paid", "bhar diya", "भर दिया", "de diya") and names an active bill. "Paid leave tomorrow at 10 AM" and "Pay electricity bill tomorrow at 10 AM"
  stay calendar entries (tried); a clock, tomorrow, a question or "not" is never claimed. "Paid for the movie tickets" stays as it is.
  "Send 500 to Asha" already gets "I can't help with that myself, but I can remind you" (tried). "Should I buy gold?" gets the usual scope answer.
- `preferences.py:20`; `preference_review.py:134,176,241`: one switch function for routines and bills; "Bills: on" after a change.
- `daily_notice.py:48`: the bill line in its own `try`, at most 250 characters; `callback:151`: the Done text, in a `try` so that Done never fails.
- `personal-export.py` `PARTS`: `bills`, `bill-schedules`, `bill-payments` (due date, day, amount in rupees with two decimals, removed ones marked).
- Release tools: the places that name `m7` or `e0042` in `regenerate-release-manifest.py:33`, `rehearse-release-migration.py:109,137,221,240`,
  `upgrade-session.py:69-76,627,685`, `l2test.py:16,28,32,82`, `tools/l2test/pg.py:66-74,138`, `runner.py:83-88`, `l3.py:861,1130,1150`.

Rollback as for M7: older code refuses `vittiya` in the settings, so program and database go back together, before CUTOVER only.
Afterwards `/settings vittiya off` hides everything and keeps the data.

## 5. Tests to write first

1. `tests/test_vittiya.py`, amounts: every accepted and refused form above; Indian grouping in the output; the sum in paise.
2. Sentences: the three payment forms, yesterday, Track, Stop, totals; about 25 that must stay as they are, with bills on: "Paid leave tomorrow at 10 AM",
   "Pay rent tomorrow at 9 AM", "Paid the bill?", "Bill nahi bhara", "Electricity bill ho gaya", an unknown bill, "Track yoga", a routine named Electricity.
3. Order: open question, open preview that can still be changed after a payment and after Undo, learning waiting, routines on and off.
4. Rules 1 to 4 with fixed dates: today is the due date, weekly bill, 14 and 15 days ahead, nearer next date, 31 January to 28 February, 31 December.
5. `tools/l2test/vittiya.py` (PostgreSQL): **every row of the table in section 2**; moved twice after an early payment; same update twice; two payments of
   one date at once; Undo after a restart; Done, Later then Done, Done after payment; new epoch; grants; e0043 on a filled e0042.
6. Extend: settings (all eight combinations; learning, routines and bills switched in any order), `test_personal_export` (total equals the exported rows),
   `test_daily_notice`, `test_help_surface`, `test_language_corpus`, `test_arogya`, `test_adhyayan_core:245`, `test_release_rehearsal`, `test_l3test:79`.

## 6. Left out

Part payments, notes, expected amounts, other currencies, lowest and highest, financial year, a payment day before yesterday, bills without a
schedule, invoices, budgets, expenses, SMS or mail, payment links, extra reminders for open bills. **[A]** other answer: this page waits.
**[B]** other answer: "Save … ?" [Save] [Don't save] through `ask`.
