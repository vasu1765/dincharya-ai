# M5 health in Telegram: design

`/status` shall show the last nightly maintenance (it makes the backup), the weekly restore check and the end of the approval. One message
shall come when the approval ends within 5 days, or when the maintenance or the restore check failed. Only `personal-operate.py` on the
host knows the maintenance and check results. The bot runs in a container and knows only its own approval.

## Two ways to get the facts to the bot

| | A. Small file in a directory the bot already reads | B. A row in the database |
| --- | --- | --- |
| How | The host script writes `host-status.json` into the operator folder, mounted read-only at `/run/daily` | A new table, a function and a role that may write it |
| Changes | None to compose or database | A migration and its upgrade, backup and restore checks |
| If it is missing or broken | `/status` says "not known"; it is read only when the owner asks | The same, if the query is guarded |
| Database stopped | Still written | Not possible |

**Chosen: A.** The file is replaced in one step before each start of the runtime, so the bot never sees half a file.

## Who sends the message

The bot cannot. When the maintenance fails, the operation ends and **the bot does not run**, so a message sent by the bot would come only
after the owner had solved the problem. Its once-only pattern (`beta.lunar_notice`) also needs a table for the memory of what was sent.
So the host script sends it, where it already shows the Windows message, with the same bot token and owner from the operator folder.

- **At most once per problem, also after a restart.** `health-notices.json` in the private state folder records the problem before anything is
  sent. When Telegram certainly got nothing (no connection, or a refusal), the record is taken back and the next start tries again. After an unknown
  outcome it is not repeated. If the record cannot be written, for example on a full disk, nothing is sent and the Windows message remains.
- **What counts as the same problem:** the approval with the same end; restore checks failing since the same last passed check; maintenance failing
  since the same last successful one. A renewal, a passed check or a successful maintenance makes the next problem a new one.
- **Reminders do not depend on it.** The approval and restore messages are sent after the runtime was started, in a thread of their own, so they
  delay neither the start nor STOP. The maintenance message is sent when the operation has already ended. Every error is caught and only its type is logged.
- Before 7:00 IST it arrives without a sound, because the maintenance runs at 03:30.
- It is not one of the bot's deliveries: it touches neither the database nor the journal, so an uncertain one cannot stop the bot.

STOP holds back the bot. The maintenance message is sent although STOP is in place, because it says that the bot has stopped.
`disable`, a shutdown and `renew` send nothing.

## Limits

- Other stops, for example a delivery that needs inspection, are still told only by the Windows message and `status`.
- Without internet at the moment of a failed maintenance the message is lost until the next failure; the Windows message remains.
- The nightly and weekly times in `/status` are those of the last start of the runtime. That is after every maintenance.
