# Milestone 4 release and personal acceptance

M4 lets the bot understand ordinary sentences in English, Hindi and Hinglish, and keeps lunar schedules going. It uses no language model: the
[evaluation](M4-MODEL-EVALUATION.md) found no local model that is good enough. Installing it needs the owner's approval, after Milestone 3 is accepted.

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

Use invented items; press Reject unless the table says Confirm.

| # | You send | You should see |
| --- | --- | --- |
| 1 | `/today` and `/rules` | The same schedules as before |
| 2 | "Remind me to call Ravi tomorrow at 5", then "PM" | A question, then a preview for 5 PM |
| 3 | "make it 6 PM" | A new preview for 6 PM; the old one is closed |
| 4 | "कल शाम 6 बजे रवि को फ़ोन करना याद दिलाना" | A preview for tomorrow, 6 PM |
| 5 | "Lunch on Sunday at 1 PM and dentist on Monday at 5 PM" | A list with one button for each |
| 6 | "Remind me to water plants every day at" and a time 15 minutes from now, then Confirm | "Reminders: at start" in the preview, and one reminder at that time |
| 7 | "Skip water plants tomorrow", then Confirm | Only tomorrow's date is skipped |
| 8 | "Cancel water plants", then Confirm | Cancelled; no longer in `/rules` |
| 9 | "Should I go to the gym tomorrow at 7 AM?" | No preview |
| 10 | "When is the next Ekadashi?" and "When is Diwali in 2027?" | The dates |
| 11 | One of your own usual sentences | What you meant, or a question |

M4 is ready to accept when all eleven work and the next morning's `personal-operate.py check` shows a maintenance run.

## Known limits

- Unusual wordings still get a question. On 100 sentences the parser's author never saw, 81 were understood, 19 got a question and none was wrong.
- "Stop gym from Monday" asks when no date is left before Monday: cancel the whole schedule, or skip Monday.
- One message has room for 400 characters; commands for 1,000.
- Festival dates are in a table for 2026 and 2027. Holi is left out because the sources differ. 2028 is added by hand.
- If the program stops in the moment in which an expiry warning is being sent, that one warning is lost.
