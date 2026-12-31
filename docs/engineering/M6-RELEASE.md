# Milestone 6 release and personal acceptance

**Accepted on owner evidence, 31 December 2026 ([D36](../DECISIONS.md#d36)).** Installed at `95a539772795`. The owner confirmed the migration rehearsal preserved the inventory, backup, restore, migration and cutover passed, and all six personal checks passed, including real laptop sleep, missed reminders, an offline command and an internet outage.
The attended sequence continues with [M7](PERSONAL-UPGRADES.md). Retain the steps below for reference.

## What is new

- **One unconfirmed message no longer stops the bot.** It is held, never sent again, told once and listed in `/status`. Everything else goes on.
- **After the laptop slept:** one list of the reminders that were too late to send.
- **A message or button press while the bot was off** gets one answer: "I was off when you wrote. Please send it again." It is never acted upon.
- **Every stop that needs the owner** gives one Telegram message.
- **After an internet outage** the bot starts again within seconds; a reminder still inside its five minutes is sent.
- **Understood now:** "Schedule yoga for 10 days every day at 6 AM", "every Tuesday in January", "every day at 6 AM starting Monday", "I studied Vectors yesterday, 40 min",
  "When is sunrise tomorrow?", "Send me the morning message at 7", saved references of a topic.
- **A copy of the encrypted backup outside the laptop** is prepared and switched off. It has never run against Google Drive ([set-up](M6-RELIABILITY.md#the-copy-of-the-backup-outside-the-laptop)).

## 1. Upgrade (about fifteen minutes)

It changes the database (`e0040` to `e0041`, two new tables). The commands are the same as for [Milestone 5](M5-RELEASE.md#1-upgrade-about-fifteen-minutes), from this
release's own folder. If the bot stopped in the middle of sending, look at that first: Milestone 5 cannot close such a send.

## 2. Personal acceptance

| # | You do | You should see |
| --- | --- | --- |
| 1 | `/today`, `/rules` and `/status` | The same schedules, and no reminder that may not have arrived |
| 2 | "Remind me to stretch today at" and a time 5 minutes from now. Confirm. Put the laptop to sleep before that time and wake it 15 minutes later | One list that names "stretch"; the reminder itself does not come late |
| 3 | Send "/today" while the laptop sleeps, more than a minute before you wake it | "I was off when you wrote. Please send it again." once |
| 4 | "Remind me to drink water today at" and a time 5 minutes from now. Confirm. Switch the internet off one minute before and on again two minutes after that time | One reminder, a little late |
| 5 | "Schedule yoga for 10 days every day at 6 AM" | A preview with 10 dates. Reject |
| 6 | "When is sunrise tomorrow?" | The two times |

## Known limits

- A crash in the moment in which a Confirm is being stored still stops the bot. It tells the owner.
- A database error in the moment in which a reminder is being prepared holds that reminder and tells the owner.
- Several crashes within seconds can use up the tries of one reminder, or cause a pause of two minutes.
- If Telegram refuses the answer about being off, it is not repeated.
- From 100 newer study reports in one goal on, a report for an earlier day leaves the revision date as it is.
- Engineering simulated sleep. The owner later confirmed recovery after actual laptop sleep.
