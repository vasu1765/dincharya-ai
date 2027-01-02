# M12 plan: Android becomes the daily interface

M11 is accepted (release `509531fd9a1d`, 9 of 9, 2 January 2027). Telegram stays as an optional second channel. The review and the owner's priorities are on [PR #84](https://github.com/vasu1765/dincharya-ai/pull/84).
Personal single-user software: the simplest thing that works. No language model, no cloud, no paid service. Only the owner installs, opens accounts or changes the network.

## Why the app went offline in M11

Measured on 2 January 2027. Android's wireless debugging lost its connection 16 times in the log of one day and came back after one or two seconds, but without `adb reverse`, the way from the app to the laptop.
The service was healthy the whole time. Until package C is installed, `android-tools/connect.py --keep` sets the link again within seconds. ADB is a tool for development, not the connection of M12.

## Packages

| | Package | Branch, worktree | Delivers |
| --- | --- | --- | --- |
| **C** | Private connection | `development/m12-connect-01`, `~/dincharya-m12-c` | The app reaches the laptop without ADB, comes back alone after screen lock, change of network, phone and laptop restart; says honestly how fresh its data is. `CONNECT.md` |
| **W** | Changes from the app | `development/m12-writes-01`, `~/dincharya-m12-w` | Inbox, execution by the bot process, API for preview and confirmation, both channels in agreement. `e0050`. `WRITES.md` |
| **N** | Reminders on the phone | `development/m12-notify-01`, `~/dincharya-m12-n` | Android alarms, receipts, Telegram as backup, Done and Later. `e0051`. `NOTIFY.md` |
| **U** | Design, then screens | `development/m12-design-01`, `~/dincharya-m12-u` | Mock-ups for ChatGPT, then create, edit, pause, cancel, single dates, lunar, settings. `DESIGN.md` |

Each package first writes its page (at most 200 lines: decisions, contract, tests), pushes it, and goes on building without waiting. A contract that another package needs comes first.
Only the lead merges, seals, opens pull requests and talks to the owner. Files with one owner: `dincharya/api/app.py` and the bot loop belong to W; `android/**/data/` belongs to C; `AndroidManifest.xml` belongs to N; screens belong to U. Others ask for a change in their report, or add a new file beside it.

## Fixed for all

1. **One database, one scheduler, one set of rules.** The app calls the same functions as Telegram. No second parser, no second calculation in Kotlin.
2. **A change is a request.** The service never takes the gateway lock and never opens the authority journal. It writes one row to an inbox; the bot process executes it and writes the answer. The service gets exactly the right to do that, nothing else.
3. **It works without Telegram.** Requests from the app are executed also while Telegram or the internet is away. Aim: an answer within two seconds on the home network.
4. **Preview, then confirm.** A schedule changes only after the owner confirmed the shown preview. The confirmation carries its id, `revision` and digest. Expired, changed or foreign: refused, with a new preview.
5. **Each action has a UUID made by the app.** The same UUID twice gives the same answer and one change, also after a lost answer, a restart of either side, or a second tap.
6. **Nothing is changed while offline.** A form stays as it is and says so; it is never sent later by itself. One exception, always visible as "not sent yet": what the owner did with a reminder on the phone (shown, Done, Later).
7. **Both channels agree.** Created, changed or cancelled in one, visible in the other. Confirming in one closes the preview in the other.
8. **One logical reminder.** `beta.slot` stays the only reminder. Each channel has its own receipt for it. Done counts once, from wherever.

### Reminder policy

| Choice in Settings | At the due time |
| --- | --- |
| Telegram only (until the owner chooses) | As today |
| **Phone first, Telegram as backup** (recommended) | The phone rings from its own alarm, also without a connection. If the laptop has no receipt of it after a short wait, Telegram sends it, marked as backup |
| Both | Both at the due time |

A phone that rang but could not report it can so be followed by one Telegram backup. That is chosen: one reminder too many is better than one missing. The backup names itself, and Done on one closes both.
Without a phone that recently fetched and set its alarms, Telegram does not wait at all.

## From the review, for U and C

Label the next entry "Next up" and let it open; a short legend for moon and dots, with the exact number for TalkBack; say that Today and Assistant are connected, or how old they are; a visible Send; last rows scroll above the bar;
hidden amounts also in Calendar and the schedule lists; the bot's answers in Hindi and Hinglish as far as the text comes from fixed sentences; TalkBack names, state and touch size at 200 % on the phone; pictures of 100 % and 200 %, long names, dark start, offline and back.

## Also in M12

- The overlap check reads only 16 appointments a day; "Schedule Train on DATE at 8 PM" is refused (W)
- "Pause until Monday", reminders a month ahead, several times a day, time and reminders of a lunar schedule, its end and exceptions, warning when a checked lunar date is missing (W, then U)
- Things without a date; sunrise and sunset events; history of any past day; more festivals and Nakshatra: a second step of M12, after the first release

## Tests to add

Existing suites stay as they are. New, with disposable databases and the simulated Telegram:

| Test | Package |
| --- | --- |
| Long run over hours on the phone: every loss and return with time and cause, without content | C |
| Screen off, Doze (`dumpsys deviceidle`), Wi-Fi off and on, airplane mode, service and laptop restart, phone restart (owner's help) | C, N |
| The same action twice, answer lost, bot ended between execution and answer, expired preview, both channels confirming at once | W |
| Everything made in one channel is read, changed and cancelled in the other | W |
| Due while the phone is offline, asleep, restarted, in another time zone, without the permission; receipt late, twice, or after the backup; changed or cancelled after the alarm was set; Done in both | N |
| Upgrade from M11, rollback, renewal, nightly maintenance and restore with the new tables | W, N, then the lead |

## Order and releases

1. **M12-A**: package C alone, as soon as it is proven. It needs the owner's choice of the connection.
2. **M12-B**: W, N and the screens together, one upgrade with `e0050` and `e0051`.
3. The second step of M12.
