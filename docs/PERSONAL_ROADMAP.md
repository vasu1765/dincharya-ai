# Personal roadmap

**Proposed 28 December 2026.** It replaces the milestone sequence of the [commercial roadmap](COMMERCIAL_MVP_ROADMAP.md) (D33), because the owner is and stays the
only user (D26). Details: [open items of Dincharya and Adhyayan](engineering/PERSONAL-REQUIREMENTS-A.md), [Arogya, Atma-Chintan and Vittiya](engineering/PERSONAL-REQUIREMENTS-B.md).

## Rules

- One part at a time, used for some weeks before the next. What still annoys the owner then decides the next work.
- No language model until better hardware or a decision for cloud use (D32). Nothing for other users.
- Reliable reminders and the owner's data come before new functions.

## Milestones

| | What the owner gets | State | Size |
| --- | --- | --- | --- |
| M2 | Calendar, reminders, Panchang, lunar schedules | Accepted | |
| M3 Adhyayan | Goals, topics, study plans, revision | Working; closes when two messages are confirmed | |
| M4 | Ordinary sentences in English, Hindi, Hinglish; lunar continuation | Installed 28 December 2026; two checks left | |
| M5 Daily companion | Later and Done, morning message, health in Telegram, export | Ready to install after M4 is accepted | |
| **M6 Reliability** | One unconfirmed message no longer stops the bot. A list of missed reminders after the laptop slept. An answer when a message came while the bot was off. A message for every stop. A copy of the backup outside the laptop. Small fixes without a database change | Built, reviewed and tested; after M5 | M |
| **M7 Arogya** | Weekly count for chosen routines: "Yoga: 4 of 5 this week" | Built, reviewed and tested; after M6 | S |
| **M8 Vittiya** | Bills: open or paid, amounts, yearly total | Designed; waits for decision 5 | M |
| **M9 Atma-Chintan** | The owner's own question each evening, Written or Not today; no reflection text in Telegram | After M8 | S |

**Between them, by real use:** a list of things without a date, "pause until Monday", reminders a month ahead, "at sunset", own question cards for `/quiz`, more festivals.

**Fixed dates:** renew the approval before 1 February 2027 (each installed release also renews it). Publish the lunar dates for 2028 by 2 November 2027
([procedure](engineering/CALENDAR-REFRESH.md)).

## Dropped

Other users, tenants, quotas, consent, onboarding, pricing, public beta, WhatsApp, n8n workflows, uploaded documents and model-written lessons.
Reasons are in section 2 of the open items.

## Decisions for the owner

| # | Question | Recommendation |
| --- | --- | --- |
| 1 | After one message that Telegram did not confirm: stop everything (today, D28), or go on? | Go on. Never send that one again, and name it in Telegram |
| 2 | Reminders missed while the laptop slept: one list after waking, or also send them late? | One list |
| 3 | Where may the encrypted backup be copied each night? | The owner's own Google Drive folder; the passphrase also on paper |
| 4 | The order M6 Reliability, M7 Arogya, M8 Vittiya, M9 Atma-Chintan? | Yes |
| 5 | Vittiya first version: bills, invoices or budgets? | Bills |
| 6 | May Done on a chosen routine count as "did it", and small records be saved at once with Undo? | Yes to both; schedules and bills keep the preview |
| 7 | M5: the scope "daily companion", and one message that may be sent while STOP is in place, when the maintenance failed? | Yes to both |
