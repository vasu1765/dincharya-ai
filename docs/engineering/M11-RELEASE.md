# Milestone 11 release and personal acceptance

The Android app that reads, its service on the laptop, and the correction for quiet weeks (#75). On top of Milestone 10. Not installed and not accepted.
Telegram stays as it is and keeps sending every reminder. No language model, no account, no cloud.

## What is new

| On the phone | What it shows |
| --- | --- |
| **Today** | The next entry, problems, all of today, learning, routines, bills and the reflection |
| **Calendar** | Day, week and month with Tithi and festivals; schedules and their reminders |
| **Assistant** | Questions like "What do I have tomorrow?", answered as in Telegram. It changes nothing; changes stay in Telegram until Milestone 12 |
| **Areas** | Learning, routines, bills and reflection |
| **Settings** | Appearance, language, hidden amounts, connection, saved data |

Without the laptop the app shows what it saved last, with its time.

In the bot: a quiet week no longer changes the order of messages or repeats one ([R1](R1-RELEASE.md)).

## 1. Installation (about twenty minutes)

One upgrade from Milestone 10 with two database files: `e0048` (messages after a quiet week) and `e0049` (reading for the app). Existing rows stay as they are.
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

Wait for `Upgrade complete. STOP is in place.` After an interruption run `upgrade` again. If a database file failed, run `"$P" -B scripts/upgrade-session.py rollback`:
it puts the Milestone 10 database back. This is possible only before the cutover. After it, repairs go forward.
More in the [usual procedure](PERSONAL-UPGRADES.md#one-release-per-installation).

Then the service, once. The bot goes on meanwhile. `setup` may take some minutes and prints a token that you do not need:

```bash
"$P" -B scripts/personal-api.py setup &&
  "$P" -B scripts/personal-api.py start
```

Then the phone, unlocked, with the app installed, connected by USB or by Android's wireless debugging. The command asks you to open **Settings**, **Connect** and the field **Token**, and types a new token there:

```bash
"$P" -B android-tools/connect.py --token
```

Tap **Save** on the phone. The app then shows your own data.

**Every day:** the service starts and stops with the bot. After the connection was away, or after a restart, run `"$P" -B android-tools/connect.py` once. Without a connection the app shows the saved data.

**To take it back:** `"$P" -B scripts/personal-api.py stop` ends only the service. The bot does not need it.

## 2. Owner checks

| # | You do | You should see |
| --- | --- | --- |
| 1 | In Telegram: `/today`, `/rules`, `/status` | The same as before the upgrade |
| 2 | In the app: **Today** | The same appointments as `/today`, and the right next entry |
| 3 | **Calendar**: a day, the week, the month; go to another month and back | Your appointments, with Tithi and festivals in the month |
| 4 | **Areas**: open each part that you use | The same numbers as `/progress`, `/arogya`, `/bills` and `/reflect` |
| 5 | **Assistant**: "What do I have tomorrow?", then "Schedule tea at 5 pm" | The right answer, then a note that changes are made in Telegram. Nothing is saved |
| 6 | **Settings**: dark, your language, amounts hidden, and back | The app changes at once; the amounts disappear |
| 7 | Take the cable out or switch wireless debugging off, close the app, open it again | The saved data with its time, and a note that the laptop is not reached |
| 8 | Add an appointment in Telegram, connect again, run `connect.py`, pull Today down | The new appointment |
| 9 | The next morning | Morning message and reminders in Telegram as usual, each once |

Report `M11 1–9 PASS`, or the number of the step that failed and what you saw instead. Leave out private text.

## Evidence

Only invented data, disposable PostgreSQL 17 databases, a simulated Telegram, and the debug app on the owner's phone were used.

| Test | Result |
| --- | --- |
| All offline tests | 3,242. In the full run one old M2 timing test failed; alone it passed three of three |
| App on the laptop, with all reference pictures | passed |
| App on the phone: journeys, pictures, restart | 14, 5 and 2, all passed |
| First frame in light and in dark on the phone | passed |
| Reading for the app, in the database | 7 of 7 |
| The service over HTTP, with its start and stop beside the installation scripts | 10 of 10, in two runs |
| Reliability, with messages after a quiet week | 21 of 21 |
| The ten Telegram suites | passed before the last corrections, which do not touch them |
| Upgrade from M10 and from M10 with R1, each with an injected failure, rollback and retry; renewal | passed |
| `connect.py` on the phone | the link and the typing of an invented token worked; with the installed service it is first used in the installation |

An independent Claude review of the backend found two defects, both corrected with tests: a request of the app during the nightly journal check stopped the bot,
and lunar birthdays had no lunar mark. The pictures from the phone are on the branch `review/m11-pictures-01`.

## Known limits

- The app reads only. Changing, confirming and reminders from the app belong to Milestone 12.
- New data needs the running laptop, and USB or wireless debugging.
- Amounts that you typed into a title are hidden on Today and in Bills, not in Calendar and the list of schedules.
- The coming dates of a single schedule are not saved for use without the laptop.
- With sixteen appointments on one day the bot refuses a later one on that day. Milestone 10 does the same; the correction belongs to Milestone 12.
