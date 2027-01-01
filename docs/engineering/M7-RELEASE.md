# Milestone 7 release and personal acceptance

**Engineering qualified.** The [roadmap choices](../DECISIONS.md#d34--personal-roadmap-answers-29-december-2026) are approved.
M6 is accepted ([D36](../DECISIONS.md#d36)). M7 is the next attended upgrade. See the [combined checklist](PERSONAL-UPGRADES.md) for the exact revision and commands.

## What is new

Everything here is off until `/settings arogya on` is confirmed. Until then the bot answers as in Milestone 6.

- **A routine with a weekly goal:** "Track yoga, 5 times a week". Nothing is saved before Save.
- **Done counts:** pressing Done on the reminder of the schedule that belongs to the routine counts for the day of the event.
- **Telling it:** "did yoga 40 minutes", "yoga ho gaya 40 minute", "yoga done yesterday". It is saved at once and has an Undo button.
- **The week:** `/arogya` or "How often did I do yoga this week?" shows this week and last week. The morning message has one line about it.
- **Ending it:** "Stop tracking yoga". The schedule and all records stay.
- The export of your data has four new files: routines, their schedules, records, and every Done.

## 1. Upgrade (about fifteen minutes)

It changes the database (`e0041` to `e0042`, three new tables). The commands are the same as for [Milestone 5](M5-RELEASE.md#1-upgrade-about-fifteen-minutes), from this
release's own folder. The installed release must be Milestone 6. Going back is possible only until the cutover; after it, `/settings arogya off` is the way out and keeps all data.

## 2. Personal acceptance

Replace "yoga" by an activity that you really have in `/rules`, with a reminder.

| # | You do | You should see |
| --- | --- | --- |
| 1 | `/today`, `/rules` and `/arogya` | The same schedules, and "Routines are off." |
| 2 | `/settings arogya on`. Confirm | "Routines: on" at the end of the answer |
| 3 | "Track yoga, 5 times a week". Save | The preview names your schedule and its time |
| 4 | Press Done on its next reminder, then `/arogya` after the event's day has begun | One day more |
| 5 | "did yoga 20 minutes", then `/arogya` | Still one day for today, and "20 min reported" |
| 6 | Press Undo, then `/arogya` | The minutes are gone; the Done stays |
| 7 | Next morning, with the morning message on | One line about your routines after the day's list; on a Monday it is about last week |

## Known limits

- "Not marked" only means that there was no Done and no message from you.
- A record can be for today or yesterday. To correct one, press Undo and send it again.
- The name of a routine cannot have a digit or a part of the day, such as "Evening walk".
- At most ten routines. When more than eight schedules fit a name, name the schedule more exactly.
- Only yoga, walk, exercise and meditation are known in Hindi and English as the same routine.
- A message sent while the bot was off is not saved; the bot says so.
