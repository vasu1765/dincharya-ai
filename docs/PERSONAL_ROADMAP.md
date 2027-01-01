# Personal roadmap

**From 1 January 2027 ([D38](DECISIONS.md#d38)):** this page covers M2 to M10. From M11 on the [Android-first roadmap](engineering/ANDROID-FIRST-ROADMAP.md) holds. M11 is not started.

**Accepted 29 December 2026 ([D34](DECISIONS.md#d34--personal-roadmap-answers-29-december-2026)).** It replaces the milestone sequence of the [commercial roadmap](COMMERCIAL_MVP_ROADMAP.md) (D33), because the owner is and stays the
only user (D26). Details: [open items of Dincharya and Adhyayan](engineering/PERSONAL-REQUIREMENTS-A.md), [Arogya, Atma-Chintan and Vittiya](engineering/PERSONAL-REQUIREMENTS-B.md).

See the [five-domain comparison](engineering/FIVE-DOMAINS.md) for installed functionality, qualified releases and the remaining scope.

## Rules

- Install one release at a time and use it for some weeks before the next. Independent M8 and M9 engineering can run in parallel. What still annoys the owner then decides the next work.
- No language model until better hardware or a decision for cloud use (D32). Nothing for other users.
- Reliable reminders and the owner's data come before new functions.

## Milestones

| | What the owner gets | State | Size |
| --- | --- | --- | --- |
| M2 | Calendar, reminders, Panchang, lunar schedules | Accepted | |
| M3 Adhyayan | Goals, topics, study plans, revision | Personally accepted (D35) | |
| M4 | Ordinary sentences in English, Hindi, Hinglish; lunar continuation | Personally accepted (D35) | |
| M5 Daily companion | Later and Done, morning message, health in Telegram, export | Accepted · 7/7 (D36) | |
| **M6 Reliability** | One unconfirmed message no longer stops the bot. A list of missed reminders after the laptop slept. An answer when a message came while the bot was off. A message for every stop. A copy of the backup outside the laptop. Small fixes without a database change | Installed and accepted · 6/6 (D36) | M |
| **M7 Arogya** | Weekly count for chosen routines: "Yoga: 4 of 5 this week" | Accepted · 7/7 (D37) | S |
| **M8 Vittiya** | Bills by due date and year, Undo, export | [Installed](engineering/M8-RELEASE.md). Acceptance waits for [corrective release 1](engineering/CLAUDE-TAKEOVER.md) | M |
| **M9 Atma-Chintan** | Daily owner prompt, Written or Not today. The diary stays out of chat | [PG17 qualified](engineering/M9-CHINTAN.md) after M8. Owner installation pending | S |
| **M10 Daily use** | Question cards, steps of a routine, `/yesterday`, upcoming festivals, help in Hindi and Hinglish | [Release page](engineering/M10-RELEASE.md). Install after M9 is accepted | M |

**[Independent work packages](engineering/PERSONAL-PACKAGES.md)** by real use include a list of things without a date, "pause until Monday", reminders a month ahead, "at sunset", owner-written questions for `/recall` in draft #71, more festivals.

**Fixed dates:** renew the approval before 1 February 2027 (each installed release also renews it). Publish the lunar dates for 2028 by 2 November 2027
([procedure](engineering/CALENDAR-REFRESH.md)).

## Dropped

Other users, tenants, quotas, consent, onboarding, pricing, public beta, WhatsApp, n8n workflows, uploaded documents and model-written lessons.
Reasons are in section 2 of the open items.

## Seven decisions accepted on 29 December 2026

[Personal checks and installation order](engineering/PERSONAL-UPGRADES.md) track readiness. Google Drive stays off pending account and upload permissions.

| # | Question | Accepted answer |
| --- | --- | --- |
| 1 | After one message that Telegram did not confirm: stop everything (today, D28), or go on? | Go on. Never send that one again, and name it in Telegram |
| 2 | Reminders missed while the laptop slept: one list after waking, or also send them late? | One list |
| 3 | Where may the encrypted backup be copied each night? | The owner's own Google Drive folder; the passphrase also on paper |
| 4 | The order M6 Reliability, M7 Arogya, M8 Vittiya, M9 Atma-Chintan? | Yes |
| 5 | Vittiya first version: bills, invoices or budgets? | Bills |
| 6 | May Done on a chosen routine count as "did it", and small records be saved at once with Undo? | Yes to both; schedules and bills keep the preview |
| 7 | M5: the scope "daily companion", and one message that may be sent while STOP is in place, when the maintenance failed? | Yes to both |
