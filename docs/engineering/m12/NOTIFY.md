# M12 N: reminders on the phone

The phone rings by itself from its own alarms. `beta.slot` stays the only reminder; each channel has its own receipt for it.
While the owner never chooses the phone, every text and every sending time stays as it is.

## 1. What Android says (pages read on 2 January 2027)

| Subject | Fact | Page |
| --- | --- | --- |
| Exact alarms | `USE_EXACT_ALARM` is granted at installation, cannot be revoked, and is meant for alarm clocks and **calendars**. The Play policy does not touch an app installed directly. `SCHEDULE_EXACT_ALARM` needs the owner and can be taken away, which stops the app and deletes its alarms | [Alarms](https://developer.android.com/develop/background-work/services/alarms) |
| Doze | `setExactAndAllowWhileIdle`: at most one in nine minutes for each app, and about ten seconds of network. `setAlarmClock`: the time is never moved, and the system leaves Doze shortly before | [Doze](https://developer.android.com/training/monitoring-device-state/doze-standby), [AlarmManager](https://developer.android.com/reference/android/app/AlarmManager) |
| Seldom used app | Jobs and alarms get rarer with the standby bucket; in `rare` there is no network | [Power](https://developer.android.com/topic/performance/power/power-details) |
| Restart | All alarms are gone. `BOOT_COMPLETED` comes after the first unlock | Alarms |
| Time, zone | `TIME_SET` and `TIMEZONE_CHANGED` still reach a receiver in the manifest | [Broadcasts](https://developer.android.com/develop/background-work/background-tasks/broadcasts/broadcast-exceptions) |
| Force stop | Android 15 also cancels all pending intents: **nothing rings until the owner opens the app**. Then it gets `BOOT_COMPLETED` | [Android 15](https://developer.android.com/about/versions/15/behavior-changes-all) |
| Permission | `POST_NOTIFICATIONS`: off after installation; the app chooses when to ask. After repeated refusal only the system settings help | [Permission](https://developer.android.com/develop/ui/views/notifications/notification-permission) |
| Channel | Sound and importance belong to the owner once the channel is made; the app can read them and open their page | [Channels](https://developer.android.com/develop/ui/views/notifications/channels) |
| Background work | WorkManager is recommended for it; it uses JobScheduler. Neither runs in Doze | [Persistent work](https://developer.android.com/develop/background-work/background-tasks/persistent) |
| Samsung | After about 3 unused days an app can "sleep" (jobs and alarms restricted), after about 16 "deeply": no notifications at all. "Never sleeping apps" prevents both; an intent opens that list | [Samsung](https://developer.samsung.com/mobile/app-management.html) |

## 2. Decisions

| # | Decision | Why |
| --- | --- | --- |
| 1 | `USE_EXACT_ALARM` (and `SCHEDULE_EXACT_ALARM` only up to Android 12L) | One permission less to ask for |
| 2 | `setAlarmClock` for every reminder | The only one without a limit, and the network should be back when it rings, so the receipt arrives. Price: the alarm sign in the status bar, and the phone may name the next reminder as its next alarm |
| 3 | 14 days ahead, at most 200 | `more: true` when it was cut; the phone fetches again long before. No page names a limit of alarms; 200 is a careful number |
| 4 | `JobScheduler`, not WorkManager | One periodic job and one for waiting receipts need no library |
| 5 | The backup waits 90 s | The phone needs a few seconds; a reminder is too late for Telegram after five minutes |
| 6 | "Recently armed" is 24 hours, and the phone confirms at least every 6 hours | A wrong "yes" costs 90 seconds, not a reminder |
| 7 | One phone counts: the one on which the owner chose it | A second installation (the lab app) never delays Telegram |
| 8 | **The morning message and the reflection question stay in Telegram** in this step; the settings say so | The bot makes their text at that minute from today's state. A copy made hours before could be wrong |
| 9 | A study reminder has **Later** on the phone, not Done | In Telegram, Done there begins a study report. A tap opens the app |
| 10 | The choice is no schedule change: it counts after one tap and is not in the journal | After a restore it is "Telegram only" again, and the app asks anew |

## 3. Contract

Changes are actions of [WRITES.md](WRITES.md): `POST /v1/actions` with one UUID each. `phone` is a UUID that the app makes once.

### GET /v1/reminders?phone=UUID

```json
{"as_of":"2027-02-09T07:05:00+05:30","today":"2027-02-09","data":{
 "channel":"phone_first","this_phone":true,"armed_at":"2027-02-09T06:10:00+05:30","armed":41,"wait_seconds":90,
 "reminders":[{"id":"9123","event_id":"812","title":"Yoga","starts":"2027-02-09T07:30:00+05:30","due":"2027-02-09T07:15:00+05:30","study":false}],
 "until":"2027-02-23T07:05:00+05:30","more":false,
 "settled":["9101"]}}
```

`channel`: `telegram`, `phone_first`, `both`. `reminders` is empty for `telegram` and for another phone: then the phone deletes its alarms.
`settled`: reminders due from 48 hours ago to ten minutes ahead that must not ring or stay on the screen: Done or Later in Telegram, cancelled, paused, moved.
A change in a schedule always makes another reminder, so **the list of ids is the version of the set**.

### Actions

| `kind` | `fields` | Effect | Lifetime |
| --- | --- | --- | --- |
| `reminder.channel` | `channel`, `phone` | Stores the choice. Nothing waits until this phone has armed | 60 s |
| `reminder.armed` | `phone`, `reminders`: the ids, at most 200 | Exactly these ring on the phone. Empty: notifications are off or alarms could not be set, and Telegram does not wait | 60 s |
| `reminder.shown` | `phone`, `reminder`, `at`, `repeat?` (the action of the Later it belongs to) | Receipt | 7 days |
| `reminder.done` | `phone`, `reminder`, `at` | Receipt, and Done | 7 days |
| `reminder.later` | `phone`, `reminder`, `at`, `minutes` (10 or 60) | Receipt, and the laptop keeps the same wish as backup | 7 days |

`result`: `{"type":"reminder","outcome"}`: `stored`; `closed` (Done was pressed before); `gone` (cancelled or changed); `unknown`. Each of them ends the phone's work for that action; so does `refused`.

## 4. Who sends what

| Situation at the due time | Telegram |
| --- | --- |
| Never chosen, or "Telegram only" | As today |
| Phone first, this id armed within 24 h | Waits 90 s. A receipt ends it: the slot is closed without a Telegram message. Otherwise the message with "Backup: your phone has not confirmed this reminder." |
| Phone first, not armed, or not recently | At once, as today |
| Both | At once |
| Telegram did not confirm | As today: `uncertain`, never sent again |

- **Done counts once**: it writes the same row as Telegram's button, one for each reminder. So routines, calendar and "yesterday" need no second rule.
- Done or Later on the phone also changes the Telegram message, if there is one: "Done on the phone.", without buttons. If Telegram is away the buttons stay; pressing them counts nothing twice.
- Done or Later in Telegram reaches the phone with its next look (`settled`). There is no push. Until then the notification stays; Done there is `closed`.
- **Later on the phone** rings again on the phone. The laptop keeps the wish with 90 s more: without the receipt of the second ringing Telegram repeats it, marked as backup.
- A receipt after the backup is stored and changes nothing else. A receipt for a reminder that the laptop noted as missed (it was off) takes that note away; for armed reminders "You missed these" waits two hours, however long the laptop was off. What the phone showed is never told as missed.
- **What the phone showed counts as sent**: in the calendar, in the export, and for a date, which then can no longer be skipped, moved or put back. It also ends a Later that was pressed before it.
- A Later that was long on its way gets its 90 s from its arrival.
- A phone clock that is more than five minutes fast cannot close a reminder that is not due yet.

## 5. On the phone

**At the due time**: ask the laptop (at most 2.5 s), ring unless the id is `settled`, store the receipt, send it. Without an answer it rings, and says "Not checked since 6:40 AM" if that is over an hour ago.

**It looks for changes** when the app comes to the front, at each reminder, after each change made in the app, and every hour (in Doze less often). So a phone that is away can miss a change made in Telegram: the old reminder rings with the line above.

**Restart, update, time or zone change**: all alarms are set again from the phone's own list, without the laptop. Alarms are instants; another zone moves nothing. What became due in the last hour while the phone was off is shown now; older ones become one line, "3 reminders were due while the phone was off".

**Receipts** wait on the phone in order until the laptop answers, also over a restart, visible as "not sent yet".

**Notification**: title, time of the event, Later 10 min, Later 1 hour, Done, in the language of the app. If the owner hides amounts, they are hidden in titles. A lock screen that hides private content shows only "Reminder".

**Switching on**: the choice, then the question of Android, then the first fetch. After a refusal the page says that Telegram goes on alone, and opens the system settings. "Shown" is only reported when notifications and the channel are on.

**The token is forgotten**: while it still counts, the phone says that it has no alarms any more, so Telegram does not wait, and sends what it still has (at most four seconds). Then alarms, notifications, titles and unsent receipts are deleted; the question before names how many (`unsent`).
**Saved data deleted, or another token**: the same, but receipts stay without their titles, and the reminders are fetched again at once. Until the laptop answers, `stopped` is true and nothing rings on the phone; Telegram's backup then comes after its 90 s.
The choice stays in both cases, so a new connection brings the reminders back.

### For the page (package U): `app.dincharya.reminders.Reminders`

`Reminders.of(context)`: `state` has `channel`, `next`, `armed`, `confirmedAt`, `checkedAt`, `unsent`, `stopped`, and `missing`: `OtherPhone`, `NoPermission`, `ChannelOff`, `NoExactAlarms`, `BatteryLimited`, `NotConfirmed`.
`choose(channel)` gives the laptop's answer back; `refresh(always = true)` when the page opens; `look()` after the system settings. `Reminders.permissionToAsk(context)` and `settingsFor(context, missing)` give the permission and the settings page.
`MainActivity.onStart` needs one line, `Reminders.refreshSoon(this)`. It also brings the alarms back after a force stop.

## 6. Database, e0051

Two tables: `beta.phone_choice` (one row: channel, phone, armed ids, time, epoch) and `beta.phone_receipt` (one row for each action). `beta.daily_notice` gets one optional column for a Later or Done without a Telegram message.
Replaced: `beta.claim` (one more condition), `beta.take_trouble` (the two hours, and no answers to the app), `beta.recent_trouble` and `beta.reserve_daily_notice` (what the phone showed), `beta.press_reminder` (closed after Done on the phone), the three functions that change a single date, `beta.calendar` and `beta.yesterday` (a phone receipt is `sent`). It needs e0050. New: one read for the service, the writes for the bot, one question for the worker.

## 7. Needed from others

| From | What |
| --- | --- |
| W | Waiting actions are worked off **before** reminders are sent, also after a start, so that a waiting receipt stops the backup |
| C | A way to send a GET and an action from a receiver, without a screen |
| U | The page; `Reminders.refresh()` after each confirmed change |

## 8. What can still go wrong

| Situation | Result |
| --- | --- |
| The phone rang, its receipt did not arrive within 90 s (another network, service stopped) | **Twice**: one backup |
| Laptop off, and the phone force-stopped, in deep sleep, off, or not unlocked since its restart | **Missing**. With a laptop that runs, Telegram sends it |
| Changed in Telegram while the phone could not look | The old one rings, and the new one comes by Telegram |
| "Forget the token" without the laptop | Up to a day Telegram still waits its 90 s, and the unsent Done and Later are lost, as the question says |
| Do not disturb, or the phone silent | Shown without a sound, and it counts as shown. The same is true of Telegram |
| Connection lost at the moment of Telegram's answer | `uncertain`, as today: it may be missing in Telegram |
| The phone was off at the due time and starts within the hour, with a laptop that ran | **Twice**: the backup came by Telegram, and the phone shows it after its start |
| The laptop was off at the due time and comes back within five minutes | A backup can come although the phone rang |

## 9. Tests

- **Unit, fake clock** (Kotlin): every order of fetch, ring, Done, Later, second ring, cancel, offline, restart, zone, clock, refusal; the queue
- **`l2test --suite notify`**: the real bot and the simulated Telegram: never chosen, phone first with and without receipt, both, late, twice, after the backup, Done in each order, Later and its backup, cancelled after arming, old arming, another phone, uncertain Telegram, restart
- **Phone, lab app only**: `android-tools/ring.py` without a laptop: another app in front, screen off, process ended, Doze. A restart is one step of the owner between `ring.py before-restart` and `ring.py after-restart`
