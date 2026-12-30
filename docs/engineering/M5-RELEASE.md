# Milestone 5 release and personal acceptance

**Engineering qualified.** The [roadmap choices](../DECISIONS.md#d34--personal-roadmap-answers-29-december-2026) are approved.
M4 acceptance is complete ([D35](../DECISIONS.md#d35)). M5 is the first attended installation. See the [combined checklist](PERSONAL-UPGRADES.md) for the exact revision and commands.

## What is new

- **Buttons on ordinary reminders:** Later 10 min, Later 1 hour, Done. Study reminders keep their report buttons.
- **Morning message,** off by default: today's schedule, learning that is due, sunrise and Tithi, at a time you choose.
- **Health in Telegram:** `/status` shows the last backup, the weekly restore check and the end of the approval. One message comes for each problem that
  needs you. The one about a failed nightly maintenance comes although STOP is in place, because the bot has stopped then ([design](M5-HEALTH.md)).
- **Data export:** readable files of schedules, history and learning.
- **Festival dates for 2028.** The lunar dates for 2028 are prepared, not published ([procedure](CALENDAR-REFRESH.md), by 2 November 2027).
- "And the same for the day after" keeps the first preview open.

## 1. Upgrade (about fifteen minutes)

It changes the database (`e0039` to `e0040`, one new table). From the prepared release folder:

```bash
cd ~/dincharya-release-<revision>
P=~/venvs/m2-context-safe/bin/python
$P -B scripts/personal-operate.py disable
$P -B scripts/upgrade-session.py upgrade
$P -B scripts/personal-operate.py enable
```

Interruption and rollback are as in [the M3 release](M3-RELEASE.md#1-upgrade-about-ten-minutes). The messages about problems need this folder's
`personal-operate.py`, so run `enable` from here.

## 2. Personal acceptance

| # | You do | You should see |
| --- | --- | --- |
| 1 | `/today` and `/rules` | The same schedules as before |
| 2 | `/status` | Last backup, restore check passed, end of the approval |
| 3 | "Remind me to drink water today at" and a time 5 minutes from now. Confirm | One reminder with three buttons |
| 4 | Press Later 10 min | "Again at …", then exactly one more reminder at that time |
| 5 | Press Done on it | "Done." and no buttons |
| 6 | `/settings set morning_message 7:00 AM`, then confirm | If it is later than 7:00 AM, today's message comes at once; from then on one each morning |
| 7 | `$P -B scripts/personal-export.py ~/dincharya-export` | The counts, and readable files in that folder. They are not encrypted |

## Known limits

- An unconfirmed morning message or Later reminder is never sent again; `/status` counts it.
- A morning message for a day on which the laptop was off all day, or that could not start before midnight, is not sent later.
- After a rollback to Milestone 4 the new settings are gone, because the earlier database comes back.
- Problems other than maintenance, restore check and approval are still told by the Windows message only.
