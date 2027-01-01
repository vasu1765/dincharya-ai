# R1: the bot still hears you after a quiet week

A small release on top of Milestone 10 (`12ed12c`), made from draft #75. Not installed and not accepted.

## What it does

Telegram may start its message numbers lower after a week without messages. The installed program asks only for higher numbers, so it
would not hear you any more. R1 recognizes each message and button press by its own id. Telegram's number only confirms what was read.
You see nothing new. Replies, reminders and buttons stay as they are.

This has not been seen on your bot. After 14 quiet days in December the numbers simply went on. Without R1, one message or press in every
seven days avoids the problem.

## How it works

- After a start and while nothing waits, the bot asks for everything that waits. Only directly after a finished message does it confirm that one.
- Every input gets a request number in the new table `beta.poll_receipt`. Payments, records and replies are saved under it, as before. While
  Telegram's numbers rise, both numbers are the same.
- An input that comes again after a crash keeps its request number, so it is not saved or answered twice. The table holds digests and numbers, no text.
- The clock corrections of [M8](M8-FIX-01.md) are unchanged.

Changed from draft #75:

| Draft | R1 |
| --- | --- |
| Two database files | One: `database/experimental/poll_order/e0048_00_poll_order.sql` |
| At the upgrade it compared the laptop's time with Telegram's time | No time: the last number before the upgrade is known to be finished. The number after it keeps its number, so what was begun is not repeated |
| A last message that Telegram sent again after the upgrade was answered twice | Not answered again |
| A second rule against old button presses | Removed. The "I was off" rule of M6 covers them, and a press after a quiet week works at once |
| A second copy of the sender checks, without the log lines of M8 | Removed |

## Installation (about fifteen minutes)

One database step from Milestone 10 (`e0047`). It applies one file. Existing rows stay as they are, and the new table starts empty.
Only the owner installs, outside 02:45 to 04:15 IST. Replace REV with the revision of the release folder:

```bash
REV=REV        # write the folder suffix here, twelve characters
P=~/venvs/m2-context-safe/bin/python
cd ~/dincharya-release-"$REV" &&
  test "$(git rev-parse HEAD | cut -c1-12)" = "$REV" &&
  "$P" -B scripts/regenerate-release-manifest.py --check
```

Only if that succeeds:

```bash
"$P" -B scripts/personal-operate.py disable &&
  "$P" -B scripts/upgrade-session.py upgrade &&
  "$P" -B scripts/personal-operate.py enable
```

Wait for `Upgrade complete. STOP is in place.` After an interruption run `upgrade` again. If the database file failed, run
`"$P" -B scripts/upgrade-session.py rollback`: it puts the Milestone 10 database back. This is possible only before the cutover.
After it, repairs go forward. More in the [usual procedure](PERSONAL-UPGRADES.md#one-release-per-installation).

## Owner checks

| # | You do | You should see |
| --- | --- | --- |
| 1 | `/today`, `/rules`, `/bills` and `/status`, sent quickly one after the other | One reply each, the same content as before |
| 2 | Schedule something for a few minutes later, confirm, press **Done** on its reminder | One reminder, one answer |
| 3 | The next morning | The usual morning message, once |

Report `R1 1–3 PASS`, or the number that failed and what you saw. Leave out private text.

## Evidence

Only invented data, disposable PostgreSQL 17 databases and a simulated Telegram were used.

| Test | Result |
| --- | --- |
| All offline tests | 3,153, no failure |
| Live journeys: reliability (21) | 20 passed in the full run. One counted the unconfirmed replies of the new cases that ran before it. The new cases now run last; it then passed with two of them |
| Live journeys: bills 7, routines 7, morning message and buttons 16, conversation 24 | all passed |
| Upgrade from a filled M10 database, with an injected failure, rollback and retry, a slow clock and then lower numbers (`L3-POLL-UPGRADE`) | passed, after a correction of the test itself |
| Renewal of the approval, and an upgrade without a database step, at the new schema | passed |

The new reliability cases (`RL-IDLE-*`) cover:

- **Crashes.** At six points between receiving and confirming, with rising and with lower numbers, one payment and one routine record each: saved once,
  and the reply is never sent twice.
- **The upgrade.** The last message comes again, finished or only answered, with the laptop's clock 45 seconds behind, right, and 20 seconds ahead.
- **Six commands at once.** One reply each, in order, also with a clock that is 20 seconds off. Messages from the time the bot was off get one "I was off".

Shown to fail before: the M10 program gives no reply to a lower number, and draft #75 answers the last message again after the upgrade.

Time to a reply, 60 commands each: median 61 ms with M10 and 54 ms with R1. Twenty commands at once: 2.4 and 2.2 seconds. That is no real difference.

## Known limits

- The payment whose reply was cut off by a crash is saved, and the bot says that its answer may not have arrived. This is as before.
- A lower number that arrives in the same second in which the last message is confirmed would be lost. Telegram restarts its numbers only
  after a week, so the two should not meet.
- Telegram keeps messages for at most 24 hours. Anything older is lost with or without R1.
- R1 starts from Milestone 10. Another release with a database step, such as M11, must be built on R1 or include it.

## Advice

Not urgent for someone who uses the bot every day. The better way is to include R1 in the next release that needs a database step anyway.
Install it alone only before a week or more without using the bot, and only if one message a week is not possible.
