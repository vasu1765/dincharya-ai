# Milestone 4 release and personal acceptance

M4 lets the bot understand ordinary sentences in English, Hindi and Hinglish, and keeps lunar schedules going. It uses no language model: the
[evaluation](M4-MODEL-EVALUATION.md) found no local model that is good enough. The owner installed it while the final M3 language checks were open.

**Installed by the owner on 28 December 2026.** Release `89e603b` runs since 14:22 IST; the approval ends on 1 February 2027, 14:17 IST. The copy of the earlier
database is the Docker volume `dincharya_personal_pg17_pre_89e603bb251e`.

**Personal acceptance, reported by the owner on 28 December 2026:** the installation is healthy and all ten core Telegram checks passed, among them scheduling in
Hindi, questions over several messages, correcting a preview, several requests in one message, delivery of a reminder, skipping one date, cancelling and
Panchang questions. At that point two checks remained, one request in the owner's own words (step 14) and the nightly maintenance of 29 December. No further M4 development
unless actual use shows a defect.

**29 December 2026:** the nightly maintenance ran at 03:30 IST and the bot is running again; STOP is absent and the last weekly restore check (28 December) passed. The final acceptance is recorded below.

## What is new

- **Create** in ordinary words: "कल शाम 6 बजे रवि को फ़ोन करना याद दिलाना", "gym every Monday at 7 AM".
- **Change** a saved schedule by its name: "move yoga to 7:30", "no yoga tomorrow", "yoga ab nahi chahiye". Also one date of an ordinary schedule.
- **Correct** a preview in words: "make it 6 PM", "no, Monday".
- **Several requests** in one message, up to three, with one button for each.
- **Learning** in ordinary words: "I want to learn Sanskrit by 31 December 2028", "finished Vectors".
- **Festivals and Tithis:** "When is Diwali in 2027?", "2 days before Diwali at 9 AM", "When is the next Ekadashi?".
- **Lunar schedules** continue automatically into the next published period, with a message 14 days before the last date if that is not possible.
- A paused schedule can be cancelled. `/held` asks a waiting overlap question again.

Nothing is saved, changed or cancelled without its button. When a message is unclear, the bot asks.

## 1. Upgrade (about fifteen minutes)

This release changes the database (`e0038` to `e0039`). From the prepared release folder:

```bash
cd ~/dincharya-release-<revision>
P=~/venvs/m2-context-safe/bin/python
$P -B scripts/personal-operate.py disable
$P -B scripts/upgrade-session.py upgrade
$P -B scripts/personal-operate.py enable
```

Typing `upgrade` is the one approval. The tool backs up, proves that the backup restores, tries the change on a copy, keeps a copy of the current
database, compares every existing row and renews the approval for 35 days. What to do after an interruption or a failure is in
[the M3 release, section 1](M3-RELEASE.md#1-upgrade-about-ten-minutes); it is the same here.

## 2. Personal acceptance (about fifteen minutes, in Telegram)

Use invented items. Press **Reject** (or **Don't save**) unless the table says Confirm.

| # | You send | You should see |
| --- | --- | --- |
| 1 | `/today` and `/rules` | The same schedules as before |
| 2 | "Remind me to call Ravi tomorrow at 5", then "PM", then "make it 6 PM" | A question, a preview for 5 PM, then a new one for 6 PM. Reject |
| 3 | "कल शाम 6 बजे रवि को फ़ोन करना याद दिलाना" | A preview for tomorrow, 6 PM, with "Kal = tomorrow". Reject |
| 4 | "kal shaam 6 baje Ravi ko call karna yaad dilana", then "7 baje kar do" | A preview for 6 PM, then for 7 PM. Reject |
| 5 | "Lunch on Sunday at 1 PM and dentist on Monday at 5 PM" | A list with one button for each |
| 6 | "Remind me to water plants every day at" and a time 15 minutes from now. **Confirm** | "Reminders: at start", and one reminder at that time |
| 7 | "Move water plants to 9 PM". **Confirm** | The preview shows the old and the new time |
| 8 | "Skip water plants tomorrow". **Confirm** | Only tomorrow is skipped |
| 9 | "Cancel water plants". **Confirm** | It is gone from `/rules` |
| 10 | "I want to learn guitar by 30 June 2027", "beginner", "2 hours a week" | A goal preview. Don't save |
| 11 | "Schedule yoga every Ekadashi at 6 AM", then "Later dates too". If it asks about the calendar: "Purnimanta; ordinary" | A preview with dates until 31 December 2027 that says it continues by itself. Reject |
| 12 | "When is the next Ekadashi?" and "When is Diwali in 2027?" | The dates |
| 13 | "Should I go to the gym tomorrow at 7 AM?" | No preview |
| 14 | One or two of your own usual sentences | What you meant, or a question |

Send "kal" messages after 4 AM: just after midnight the bot asks which day is meant.

The real continuation of a lunar schedule can only be seen when dates for 2028 are published. It was tested on a separate database.

**M4 accepted on owner report ([D35](../DECISIONS.md#d35)).** The owner confirmed the request in their own words, maintenance, restore and all functional checks. Preserve these results unless a new defect appears.


## Known limits

- Unusual wordings still get a question. On 100 sentences the parser's author never saw, 81 were understood, 19 got a question and none was wrong.
- "Stop gym from Monday" asks when no date is left before Monday: cancel the whole schedule, or skip Monday.
- "And the same for the day after" replaces the open preview instead of keeping both. Fixed for the next release.
- One message has room for 400 characters; commands for 1,000.
- Festival dates are in a table for 2026 and 2027. Holi is left out because the sources differ. 2028 is added by hand.
- If the program stops in the moment in which an expiry warning is being sent, that one warning is lost.
