# M7 Arogya: routines, the smallest version

Status: built on `development/m7-arogya-01`, 28 December 2026; this page describes the code. Scope: section 4 of `PERSONAL-REQUIREMENTS-B.md`.
Two roadmap answers are still open. The recommended ones are built, and what depends on them is marked:
**[A]** Done counts for chosen routines, **[B]** records are saved at once, with Undo.
Arogya counts what the owner says they did. No health advice, dose, diet or judgement; no model (D32).

## 1. What the owner sees

| The owner sends | Answer |
|---|---|
| `/settings arogya on` | "Routines: off → on. Existing schedules and reminders stay as they are." [Confirm] [Reject] (the present settings preview) |
| "Track yoga, 5 times a week" / "Yoga track karo, hafte mein 5 baar" | "Routine: Yoga · goal 5 days a week. **[A]** Done on this reminder counts: do yoga · Every day at 6:00 AM." [Save] [Don’t save], then "Saved. /arogya shows your week." |
| the same without a number | "On how many days a week?" with buttons 1 to 7 |
| several schedules fit | "Which schedule belongs to Yoga?" one button each (at most eight; with more, the question says that the schedule can be named more exactly), and "None of these". A second one is added by sending the sentence again; "None of these" then changes only the goal. |
| the schedule has no reminder | the preview says "This schedule has no reminder, so there is no Done button: … Tell me: yoga done." |
| no schedule fits | the preview says "No schedule is called yoga. Only what you tell me counts." |
| the schedule is a study plan | after Save: "That is a study plan. /progress counts it." Nothing is saved. |
| "did yoga 40 minutes" / "yoga ho gaya 40 minute" / "योग हो गया 40 मिनट" | **[B]** "Saved: Yoga · today · 40 min." [Undo], then "Removed: Yoga · today · 40 min." The minutes are optional; "yesterday" and "kal … ho gaya" work, and so does "my" or "mera/meri" before the name. |
| `/arogya` | "This week (Mon 14 to Sun 20 Dec)⏎Yoga: 4 of 5 days · 2 h 10 min reported⏎Not marked: Tue, Thu⏎⏎Last week (7 to 13 Dec)⏎Yoga: 5 of 5 days" |
| "How often did I do yoga this week?" / "Is hafte kitni baar yoga kiya?" | the `/arogya` answer for that routine. A name that is no active routine gets the answer it gets today. |
| "Stop tracking yoga" | "Yoga is no longer tracked. Its records and schedule stay." |
| routines off | `/arogya`: "Routines are off. /settings arogya on turns them on." Sentences get the answer they get today. |

Morning message, one line after the day's list: "Routines this week: Yoga 3 of 5 · Walk 2 of 4." On Monday: "Routines last week: …".
Without a routine, or with routines off, the line is absent. A routine that began after a week is not shown for it, unless something counts there. "Not marked" never means "not done".

## 2. Count: days, one per routine and date in India

A day counts when it has a Done or a typed record that was not undone. Week: Monday to Sunday.
The day of a Done is the date of the **event** (`beta.occurrence.starts`), never of the press: after Later, `pressed_at` stays the
Later press (`e0040_00:73`), and Done has no age limit (the 24 hours at `:81` are for Later only). Dates after today are left out.
"Not marked": days before today, from the day the schedule was linked, with an enabled occurrence and without a mark.
Done of earlier days of the week counts also when the routine is created later. The reminder buttons do not change.

| Case | Rule and reason |
|---|---|
| Done late, even days later | counts on the event's date, so last week can still change |
| Done on a Later repeat | the repeat keeps the original slot (`:59`): one day. Done may close several rows of one event (`:74`), hence distinct dates |
| Done on an advance reminder | counts for the event's date, once that date has come |
| two reminders, two times a day, or two linked schedules | one day; no "1 of 2" |
| Done and typed record on one date, or two records | one day; minutes are the sum of the typed records. Undo of the record leaves the Done |
| replaced schedule | the link follows `beta.ui_change` (`action='replace'`), as `adhyayan.goal_of` does (`e0038_00:89`); old and new dates both count |
| moved date | a new occurrence of the same rule (`e0036_01:158-164`): it counts, and is planned, on the new date, also in another week |
| skipped date | the occurrence is disabled (`:158`), so it is not planned. After an attempted reminder a skip or move is refused (`:117`) |
| paused | only future dates are disabled (`e0036_01:194`); dates that pass meanwhile are not planned. Earlier days stay |
| cancelled, or ended by a restore | earlier days stay, no new ones. Count without the epoch filter. "Track yoga" again links the new schedule; so for a lunar one, which cannot be replaced (`daily_choices.py:560`) |
| reminder not delivered or uncertain | no button to press: "not marked", unless the owner types it |
| goal changed ("Track" again) | the new goal is shown for both weeks |

## 3. Data: `database/experimental/m7/e0042_00_arogya.sql`

Tables go into schema `beta`, like M5 and M6: a new schema would change the schema lists in `rehearse-release-migration.py:112-136`.

- `beta.routine`: `id uuid` PK, `owner_scope text`, `name text` (1 to 40), `weekly_goal smallint` (1 to 7), `state` (`active`, `stopped`),
  `created`; unique (`owner_scope`, `lower(name)`). "Track" on a stopped name makes it active and sets `linked` to now. At most 10 active.
- `beta.routine_schedule`: `rule uuid` PK → `beta.proposal`, `routine` → `beta.routine`, `linked timestamptz`. One schedule, one routine.
- `beta.routine_record`: `id uuid` PK, `owner_scope`, `routine` → `beta.routine`, `request bigint` (the Telegram update), `day date`,
  `minutes smallint NULL` (1 to 1440), `said_at`, `removed_at NULL`; unique (`owner_scope`, `request`), so a repeated update saves once.

`owner_scope` is the owner's id (`adhyayan.scope`, `e0038_00:84`), so data survives a restore. Done is read from
`beta.daily_notice` and never copied. Functions, `SECURITY DEFINER`, EXECUTE only for `personal_gateway`: `routines`, `save_routine`,
`stop_routine`, `record_routine`, `undo_routine_record`, `routine_days(actor,bot,first,last)` (routine, day, planned, marked, minutes).
`save_routine` refuses a rule that is not active in this epoch, has a study goal (`adhyayan.goal_of`), or whose replacement line is
already linked to another routine. Tables: SELECT for `personal_backup` only. Not journaled: no reminder can come from it (D29).
`beta.valid_preferences` (last in `e0040_00:179`) also accepts `["arogya"]` and `["adhyayan","arogya"]`. Guard: `beta.take_trouble` exists.

## 4. Code

- `dincharya/arogya.py`: whole-sentence patterns (with `goal_text.SPENT` and `spent`), texts, `message`, `claims`, `callback`,
  `morning_line`. An error in it becomes one reply; a lost database connection is handled as everywhere. A routine name is matched whole, ignoring case. No transliteration exists in the code, so "योग" needs a short fixed
  list of pairs (yoga/योग, walk/वॉक, exercise/व्यायाम, meditation/ध्यान).
- `daily_live.py`: `configure_arogya` beside `:1848`; call Arogya after the open question (`:535-547`) and **before** learning (`:548`):
  with learning on, "yoga ho gaya 40 minute" would otherwise be answered with "I can't find a topic called yoga" (tried). Skip it while
  learning or a calendar question waits for an answer, as learning does (`gateway.py:209`). `callback_update:1205`: prefix `ar/undo/<id>`, next to `rem/`, so an open preview stays.
  `emit` clears `self.draft` for every message with buttons: Arogya puts it back after the Undo reply, so `emit` is unchanged. `candidate` asks `claims`, so no model reads such a sentence. `READ_ONLY_COMMANDS:271`: `/arogya`.
- `daily_choices.py:130` `no_answer`: ask `arogya.claims`, or a record sent while a question is open gets "I am still waiting".
  Its buttons keep working after a record, "Stop tracking" or a question about the week; only Track closes it, because Track asks itself. The Track preview uses `ask` with tuple answers in `act:157` (no draft table;
  after a restart the button says it is out of date). Schedules come from `active_rules:307`, by name; the link is the rule id.
- A name that is a routine **and** a study topic (learning on): "Is Yoga here the routine or the study topic?" with two buttons.
  Topics are compared with the name as written and without its "my" ("My Yoga", "mera yoga"). "Study topic" keeps the time of the original message, so midnight changes no day.
- A pressed or typed answer first checks that routines are still on. Undo works also while they are off: it only takes a record back.
- A Track sentence in which the calendar reader (`read_fields`) finds a date, a clock time, a part of the day or a repeat other than the weekly goal is left to the calendar.
- Claimed only when Arogya is on, the whole sentence fits and the name is an active routine. Never: a clock time, tomorrow, a question other than the weekly one,
  a negation, "Schedule …", "Remind me …". Everything else is answered exactly as before. The day comes from the message date.
  A message sent while the bot was off is not saved (`dispatch:1746`); the present notice says so.
- `preferences.py:20` `DOMAINS`; **`adhyayan/gateway.py:679` replaces the whole list**, so switching learning would switch routines off:
  change only its own entry. `preference_review.py`: `/settings arogya on|off` at `:133`; `saved_policy:222` shows the learning text for
  any domain: test for `adhyayan`, adds "Routines: on".
- `daily_notice.py:35` `morning_text`: the line, at most 250 characters, after the fitted list and in its own `try`: a failure drops
  the line, not the message, and the line cuts nothing of the day. `/help` names `/arogya` only while routines are on.
- `personal-export.py` `PARTS`: `routines`, `routine-schedules`, `routine-records` (undone ones marked), and `done-marks`: every row with
  `closed='done'`. Before, a Done without Later was in no file.
- Release tools: `regenerate-release-manifest.py:32`, `rehearse-release-migration.py:107,134,211,228` (a Stage from e0041),
  `upgrade-session.py:69-76`, `tools/l2test/pg.py:60-68,131`, `runner.py:83-88`, `scripts/l2test.py:16-31`, `tools/l2test/l3.py:861,1132`.

Rollback: older code refuses `arogya` in `enabled_domains`, so program and database go back together: `upgrade-session.py rollback`,
which works only before CUTOVER. After it, recovery is forward only; `/settings arogya off` is the ordinary way out and keeps all data.

## 5. Tests

1. `tests/test_arogya.py` (offline): the three record sentences, with and without minutes, yesterday; the Track sentences; about 20 sentences
   that stay as they are ("yoga tomorrow at 6 AM", "yoga nahi hua", "yoga ho gaya kya", "Schedule yoga …", unknown name, Arogya off).
2. Order: learning on with no such topic, the same topic (two buttons), learning waiting for an answer, an open question, an open preview
   that can still be changed by a sentence after a record and after Undo.
3. Texts: week over a month and a year, singular ("1 of 1 day"), Monday line, no routine, failed read keeps the morning message.
4. Settings: learning on and off keeps `arogya`, and the reverse; old snapshots stay version one.
5. `tools/l2test/arogya.py` (PostgreSQL, `scripts/l2test.py --suite arogya`): **every row of the table in section 2**, at 23:59 Sunday and 00:01 Monday IST; Undo twice;
   the same update twice; restart between record and Undo; Undo beside a Done; study plan refused; new epoch keeps the count; grants; e0042 on filled e0041 is `L3-M7-UPGRADE`.
6. Off means unchanged: the four corpora of `scripts/corpus-report.py` give byte-identical reports before M7, with it, and with it installed but off.
7. Extended: `test_personal_export` (its rules cover the new parts), `test_daily_notice`, `test_help_surface`, `test_adhyayan_core`, `test_release_rehearsal`, `test_l3test`.

## 6. Left out

Notes, sleep, water, weight, minute goals, editing a record (Undo and send again), days before yesterday, streaks, charts, goal
history, nudges, a routine whose name has a digit or a part of the day ("Evening walk") or begins with "daily", a ninth button for schedules, free questions about routines, a line in `/today`, anything about symptoms.
Questions about health or medicine get the neutral reply they already had ("I can’t help with that. I keep your calendar …").

## 7. If the owner decides otherwise

**[A]** no: drop `routine_schedule`, the schedule question and all Done rules; only typed records count and "Not marked" goes away.
**[B]** no: "Save Yoga · today · 40 min?" [Save] [Don't save] through the same `ask`; `removed_at` and `ar/undo` go away.

## Evidence

28 December 2026, on `0dbb337` (later commits change only this page).

| Check | Result |
|---|---|
| Offline suite, in ten parts | 3076 passed, 10 skipped |
| `scripts/l2test.py` suites | arogya 7/7, companion 16/16, ux 24/24, study 29/29, language 35/35, reliability 13/13, lunar 20/20, m2 with `--m4` 24/24 |
| Level 3 | `L3-M7-UPGRADE` (with a failure after the file and a rollback) and `L3-RENEWAL` passed |
| Four corpora | byte-identical to before M7, both without the feature and with it installed but off |

An independent review by Codex found no defect in the count and seven in reading sentences. Six are fixed with a test that failed first; the seventh (more
than eight schedules that fit) is an accepted limit.
