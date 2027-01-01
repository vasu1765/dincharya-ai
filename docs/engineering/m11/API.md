# M11 shared service: read-only API v1

Design from the code at `12ed12c` (M10). Nothing here is built. Examples are invented. "Probe" means: run on 1 January 2027 on a throwaway database, removed afterwards.

## 0. Decisions

| # | Decision | Why |
| --- | --- | --- |
| 1 | **One small database step is unavoidable** (`e0049_00_reader.sql`): no new table, no changed row | Every `beta.*` read goes through `beta.ui_owner`, which demands the lock that only the running bot holds (`0002_daily.sql:23`, `0001_civil.sql:26`). Probe: a second connection as `personal_gateway` cannot take the lock; `bills` and `load` fail with "query returned no rows", and the paused list comes back **empty without an error** |
| 2 | The API logs in as the **existing role `personal_observer`** | It has only `beta.health()` today and is already in the role lists of backup and restore. A new role would change those tools |
| 3 | It runs as its **own container** in its own compose project `dincharya-api`, beside the bot | The database publishes no port, `daily-host.sh` refuses one, and with Docker Desktop a WSL process cannot reach the container network |
| 4 | It opens a connection per request, `REPEATABLE READ READ ONLY`, and closes it | One consistent picture; nothing stays open when the database stops |
| 5 | The existing classes `Study`, `Arogya`, `Vittiya`, `Chintan` are reused on a small `Reader` without any Telegram part | Probe: they work unchanged |
| 6 | `dincharya/api/views.py` returns plain dictionaries and does not import FastAPI; `app.py` only does HTTP | The views are testable in the present environment |

Rejected: reading the tables as `personal_backup`. It needs no database step, but about ten SQL rules would exist twice (as `personal-export.py` does for the export).
Rejected: serving HTTP inside the bot. A fault there could stop reminders.

## 1. Map

All SQL functions take `(actor bigint, bot_id bigint, ...)`, the Telegram owner and bot numbers. "TG" is what is tied to Telegram.

| What | Gathers the data | Makes the text | SQL: arguments → rows | TG |
| --- | --- | --- | --- | --- |
| `/today`, `/tomorrow` | `daily_live.py:806`, `daily_choices.py:642 day_rows` | `daily_queries.py:170 agenda` | `ui_agenda_v2(first,last,include_elapsed)` → title, starts, ends, duration_minutes; at most 16; no id, no reminder state | `reply` |
| `/upcoming` | `daily_choices.py:632 week_rows` (7 calls) | same `agenda` | same | `reply` |
| `/yesterday` | `daily_live.py:800` | `daily_queries.py:154` | `yesterday()` → title, starts, statuses[]; at most 16 | `reply` |
| `/rules` | `daily_choices.py:322 active_rules`, `:331 paused_rules` | `daily_live.py:961 rule_page`, `:1001`; `daily_choices.py:591 repeat_text` | `ui_rule_page_v2(page)` → id, revision, title, frequency, starts, at_time, offsets, next_start, duration, total; 6 a page, 100 in all. `ui_paused_conflict_rules(page)` → rule, revision, title. `ui_gregorian_spec(rule)` → json | buttons and `rule_actions` in memory |
| `/status` | `daily_live.py:788` | same place; `reliability.py:166`, `daily_notice.py:186`, `daily_queries.py:117 health_lines` | `ui_status()`, `ui_projection_conflicts()`, `recent_trouble()` → kind, title, at; `unconfirmed_daily_notices()` | `host-status.json`; `not_projected` exists only in the bot's memory |
| Morning message | `daily_notice.py:35 morning_text` | same | as `/today`, and one line per part | sending: `reserve_daily_notice` |
| Panchang | `personal_history.py:50 lookup` → child process `:74` → `HistoricalPanchang.read`, `delhi_sun.sun_times` | `daily_review.py:93 concise`, inside the child | none; kernel and wheel files | the question is parsed from text |
| Observances | `daily_observance.py:25 TABLE`, `:72 dates` | `:87 shown`, `:93 upcoming` | none | none |
| Learning | `adhyayan/gateway.py:108 goals` | `:554 progress`, `:585 review_command`, `:598 agenda_note`, `:363 history` | `adhyayan.load()` → json of goals, topics, plan; `adhyayan.history(goal,many)` → json | drafts, quiz and card tickets |
| Routines | `arogya.py:144 routines`, `:325 weeks` | `:342 week`, `:356 morning_line`, `:223 steps` | `routines()` → id, name, goal, created, rules[]; `routine_days(first,last)` → routine, day, planned, marked, minutes; `routine_steps(routine)` → revision, items[] | `Undo` buttons |
| Bills | `vittiya.py:148 bills`, `:290 open_dates` | `:302 summary`, `:297 totals`, `:315 morning_line` | `bills()` → id, name, rules[]; `bill_dues(last)` → bill, occurrence, starts, payment, title; `bill_totals(year)` → bill, name, paid, amount_paise | `Undo` buttons |
| Reflection | `chintan.py:43` | `chintan.py:44` | `reflection_status()` → time, questions[], written, skipped (7 days) | question and buttons |
| Settings | `preference_review.py:62` | `:139` | `ui_preferences(NULL)` → epoch, revision, settings | preview buttons |
| Export | `personal-export.py:33 PARTS` | files | direct table reads as `personal_backup` | none. Leave alone; not an API source |

`find_schedule.py` only understands sentences. The app does not need it.

## 2. Reuse, split, leave alone

**As it is:** `Study.goals`, `Arogya.weeks`, `Vittiya.open_dates`, `Chintan.sql`, `load_preferences` (with `request=None`), the SQL reads of section 1, `GregorianRecurrence`.
**Leave alone:** `read_message`, `dispatch`, `emit`, `reply`, all previews and callbacks, the whole worker, `find_schedule.py`, the export.

Smallest set of changes. Each keeps every Telegram text the same byte for byte.

| # | Change | Files | Risk for Telegram | Guard |
| --- | --- | --- | --- | --- |
| R1 | Move the schedule reads `active_rules`, `paused_rules`, `repeat_text`, `gregorian_rule`, `gregorian_summary` into a mixin `ScheduleReads`, inherited by `AnswerButtons`. Move only | new `dincharya/schedule_reads.py`, `daily_choices.py`, `daily_live.py` | Low | `test_daily_notice`, `test_single_dates`, `test_gregorian_recurrence`, `test_find_schedule` |
| R2 | A child mode `data` prints the values as JSON. `concise` and the present modes stay | `personal_history.py` | Low: a new branch | `test_historical_panchang`; new: text from the values equals the present text |
| R3 | `upcoming_rows(today, year)` → rows and missing names; `upcoming` writes them | `daily_observance.py` | Low | `test_festival_dates` |
| R4 | `Study.today(now)` → next topics and due topics; `agenda_note` writes them | `adhyayan/gateway.py` | Low | `test_daily_notice`, `l2test --suite study` |
| R5 | `Vittiya.standing(today)` → open and coming; `summary` writes them | `vittiya.py` | Low | `test_vittiya` |
| R6 | `host_facts(path)` → numbers; `health_lines` writes them | `daily_queries.py` | Low | `test_status_health` |

`/today` itself needs no split: the API reads `beta.calendar` (below), because `ui_agenda_v2` has neither ids nor reminder states.

### Probe 1: the database (hardest)

One `postgres:17` with all 72 migration files, invented rows, one connection holding the bot's lock, and a draft of `e0049`. Result:

| Checked | Result |
| --- | --- |
| The four part classes and the schedule reads, on a `Reader` as `personal_observer`, in a read-only transaction | all answered |
| All reads of every screen together, with the connection | 36 to 41 ms |
| Contents and row versions of every `beta` and `adhyayan` table before and after | equal: no side effect |
| `beta.calendar` against `ui_agenda_v2` (today) and `yesterday` | same rows and same states |
| `looked`, `ui_reply`, `pay_bill`, `acquire`, `take_trouble`, a table read, as observer | all refused |
| The bot's own connection afterwards | reads and writes as before |
| Authority switched off (as after a restore) | no rows: the API says `not_ready` |

Not in the probe: lunar rules, an extended Gregorian rule, settings with parts switched on, `routine_steps`. WP-A covers them.

What `e0049_00_reader.sql` contains, as in the draft:

```sql
CREATE FUNCTION beta.reading() RETURNS boolean ... AS $$ SELECT session_user='personal_observer' $$;
-- beta.ui_owner: a first branch. FOR SHARE is not allowed in a read-only transaction. The old branch stays word for word.
 IF beta.reading() THEN
  SELECT a.epoch INTO STRICT epoch_id FROM beta.authority a WHERE a.recipient=actor AND a.bot=bot_id AND a.enabled;
  RETURN epoch_id;
 END IF;
-- ui_gregorian_spec and ui_paused_conflict_rules check the lock themselves:
--   beta.owned('personal_gateway')  ->  (beta.owned('personal_gateway') OR beta.reading())
--   with pg_get_functiondef and replace, the way e0039_00 does it
CREATE FUNCTION beta.reader_scope() RETURNS TABLE(actor bigint,bot_id bigint) ...;   -- the API stores no Telegram number
CREATE FUNCTION beta.calendar(actor bigint,bot_id bigint,first_day date,last_day date)
 RETURNS TABLE(id bigint,rule uuid,title text,lunar boolean,starts timestamptz,ends timestamptz,
               duration_minutes integer,enabled boolean,done boolean,reminders jsonb) ...;
GRANT USAGE ON SCHEMA adhyayan TO personal_observer;
GRANT EXECUTE ON FUNCTION <the reads of section 3 only> TO personal_observer;
```

`beta.calendar`: at most 42 days and 501 rows. From today on, the rule of `ui_agenda_v2` (active schedule, enabled date); before today, the rule of `yesterday`. It is a third place with these two rules,
so the equality test of the probe becomes a permanent test. Never grant the observer a function that writes: the branch in `ui_owner` is safe only because of that. A test lists its grants exactly.

### Probe 2: Panchang as values

Six dates (an ordinary day, Maha Shivaratri, Adhika month, Diwali, two others): the draft `data` mode gave values from which `concise` wrote **exactly the present text** each time.
0.5 to 0.7 s a day, about 53 MB for that time. So: one calculation at a time, the last 64 days kept in memory. The month is one child as well (section 3).

## 3. API v1

### Common rules

| Subject | Rule |
| --- | --- |
| Address | `http://127.0.0.1:8787/v1/...`; GET, and POST for `/ask` only; any other method gives 405. No endpoint changes anything |
| Access | `Authorization: Bearer TOKEN` on every path. No cookies, no CORS. `/docs` and `/openapi.json` are off outside tests |
| Envelope | `{"as_of": string, "today": string, "data": object}` |
| Instants | RFC 3339 with the offset `+05:30`, whole seconds. In Panchang answers before 1946 the offset of that time |
| Dates, clocks | `"2027-02-09"` and `"07:00"`, always IST |
| Money | integer paise, names end in `_paise` |
| Ids | opaque strings, also the numeric ones |
| Nothing known | `null`. An empty list means "none". Every field is always present; `?` marks one that can be `null` |
| Part switched off | `"enabled": false`, its lists are empty and its objects `null` |
| Money on the screen | Amounts are always sent; the app hides them if the owner wants that |
| A Tithi | Everywhere `{"ordinal": 1 to 30, "paksha": "shukla" or "krishna", "name"}`; 15 is Purnima, 30 Amavasya |
| Weekdays | 1 is Monday, 7 is Sunday |
| Examples | `tests/fixtures/api-v1/`: one file for each state, `index.json` lists them with path and status. They count where this page is silent |
| Words | JSON carries codes (`"sent"`); the app writes the words. Exceptions: `repeat_text`, so the repeat rule exists once, and the answers of `/ask`, which are the bot's own |
| Cache | `as_of` is the moment of the database picture. The app keeps the last answer for each path and shows its `as_of`. **No ETag in v1:** answers are a few KB |
| Version | The path. New fields may appear and the app ignores unknown ones. Removing a field or changing its meaning needs `/v2` |
| Size | `more: true` when a list was cut; never cut silently |

Error: `{"error": {"code": "invalid_parameter", "message": "to must be at most 41 days after from"}}`

| HTTP | code | When |
| --- | --- | --- |
| 401 | `unauthorized` | Token missing or wrong |
| 404 | `not_found` | Unknown path or id |
| 405 | `method_not_allowed` | The path does not know this method |
| 422 | `invalid_parameter` | Replaces FastAPI's own error format |
| 500 | `internal` | Anything else; only the exception class goes to the log |
| 503 | `database_unavailable` | No connection within 3 s, or a statement over 3 s |
| 503 | `not_ready` | Wrong schema, or authority switched off after a restore |
| 503 | `calendar_unavailable` | Panchang calculation failed; only for `/panchang/...` and `/ask` |

Validation messages name the parameter, never its value. Access logs are off: no titles or queries in logs.

### GET /v1/health

No parameters. Reads `beta.health()`, `ui_projection_conflicts`, `recent_trouble`, `unconfirmed_daily_notices` and the host file. Answers 200 also without a database, so the app can say what is wrong.

```json
{"as_of":"2027-02-09T07:05:00+05:30","today":"2027-02-09","data":{
 "api":"1.0","release":"0123456789ab","database":"ok",
 "bot":{"receiving":true,"sending":true},
 "reminders":{"due_now":0,"unconfirmed_7d":1,"missed_7d":0,"replies_unconfirmed_7d":0,"daily_unconfirmed_7d":0,"dates_on_hold":0,
  "events":[{"kind":"unconfirmed","title":"Yoga","starts":"2027-02-03T07:30:00+05:30"}]},
 "maintenance_at":"2027-02-09T03:31:00+05:30",
 "restore_check":{"at":"2027-02-07T03:40:00+05:30","passed_at":"2027-02-07T03:40:00+05:30"},
 "backup_copy":{"at":"2027-02-09T03:45:00+05:30","passed_at":"2027-02-09T03:45:00+05:30"},
 "approval_ends":"2027-03-10T12:00:00+05:30"}}
```

`database`: `ok`, `unavailable` or `not_ready`; if not `ok`, `bot` and `reminders` are `null`. `events`: the newest 20 `unconfirmed` and `missed` ones, oldest first. A check failed when `at` differs from `passed_at?`. What the host did not report is `null`; `backup_copy` is `null` when none is set up. Count distinct events, as `reliability.status_lines` does. Schedules that could not be projected are known only to the bot; they are not shown.

### GET /v1/dashboard

No parameters. All database parts come from one transaction. `panchang` is `null` when the calculation fails or is not ready within 2 s; the rest is still answered.

```json
{"as_of":"2027-02-09T07:05:00+05:30","today":"2027-02-09","data":{
 "appointments":[{"id":"812","schedule_id":"5b0e6c1e-0000-4000-8000-000000000001","title":"Yoga","lunar":false,
   "starts":"2027-02-09T07:30:00+05:30","ends":"2027-02-09T08:00:00+05:30","duration_minutes":30,"cancelled":false,"done":false,
   "reminders":[{"minutes_before":15,"due":"2027-02-09T07:15:00+05:30","state":"planned"}]}],
 "more":false,
 "panchang":{"sunrise":"2027-02-09T07:04:00+05:30","sunset":"2027-02-09T18:06:00+05:30","tithi_at_sunrise":{"ordinal":3,"paksha":"shukla","name":"Shukla Tritiya"},
  "changes":[{"at":"2027-02-09T01:06:00+05:30","ordinal":3,"paksha":"shukla","name":"Shukla Tritiya"}]},
 "routines":{"enabled":true,"week_start":"2027-02-08","items":[{"id":"5b0e6c1e-0000-4000-8000-000000000002","name":"Yoga","goal_days":5,"marked_days":1,"minutes":30,"not_marked":[],"days":[...]}]},
 "bills":{"enabled":true,"open":[{"bill_id":"5b0e6c1e-0000-4000-8000-000000000003","name":"Electricity","occurrence_id":"640","due":"2027-02-05T09:00:00+05:30"}],"coming":[]},
 "learning":{"enabled":true,"next":[{"goal_id":"5b0e6c1e-0000-4000-8000-000000000004","goal":"Algebra","topic_id":"5b0e6c1e-0000-4000-8000-000000000005","topic":"Matrices"}],"revision_due":2},
 "reflection":{"time":"21:30","questions":2,"written_7d":4,"skipped_7d":1}}}
```

Reminder `state`: `planned`, `sent`, `unconfirmed`, `failed`, `missed`, `cancelled`, `unsettled` (due, not finished). `done` is the **Done** button of Telegram, not proof that something was done.
"Over" and "now" are computed by the app from `starts` and `ends`. `panchang` has the fields of `/panchang/day` that Today needs. `routines` is this week; on Monday it is last week, as in the morning message, and `week_start` says which. `next` names the next topic of each active goal with an active plan. Parts as in their own endpoints below.
Today's reflection question is not shown: only `reserve_reflection` chooses it, and that writes.

### GET /v1/agenda?from=DATE&to=DATE

Both required and inclusive; `to - from` is 0 to 41, which covers a month grid. Day, week and month are the same call. Past days work too. Not before 2020-01-01.

```json
{"as_of":"2027-02-09T07:05:00+05:30","today":"2027-02-09","data":{"from":"2027-02-08","to":"2027-02-14",
 "appointments":[],"more":false,"planned_until":"2028-03-15"}}
```

Items are as in the dashboard. An overnight item can start before `from`. `planned_until` is today + 400 days, the limit of the planner; lunar schedules can end earlier (published dates). After it, show "not planned yet", not "free".

### GET /v1/schedules?state=active|paused|all

Default `active`. All at once; the database gives at most 100 active ones.

```json
{"as_of":"2027-02-09T07:05:00+05:30","today":"2027-02-09","data":{"schedules":[
 {"id":"5b0e6c1e-0000-4000-8000-000000000001","revision":1,"title":"Yoga","state":"active","kind":"daily","repeat_text":"Every day at 7:30 AM",
  "first_day":"2027-01-04","time":"07:30","duration_minutes":30,"reminders_before":[15],"next":"2027-02-09T07:30:00+05:30"}],"more":false}}
```

`kind`: `once`, `daily`, `weekly`, `yearly`, `gregorian`, `lunar`. Order: that of `/rules`, then paused ones. `first_day` is the date of a `once` schedule. `next?` is `null` when no date is planned yet. For a paused schedule the present function gives only id, revision and title; the other fields are `null`. Paused lunar schedules are listed like the others.

### GET /v1/panchang/day?date=DATE

Default today; 1901-01-01 to 2100-12-31. Delhi only.

```json
{"as_of":"2027-02-09T07:05:00+05:30","today":"2027-02-09","data":{"date":"2027-02-09","place":"New Delhi",
 "sunrise":"2027-02-09T07:04:00+05:30","sunset":"2027-02-09T18:06:00+05:30",
 "tithi_at_sunrise":{"ordinal":3,"paksha":"shukla","name":"Shukla Tritiya"},
 "month":{"purnimanta":{"name":"Magha","adhika":false},"amanta":{"name":"Magha","adhika":false}},
 "changes":[{"at":"2027-02-09T01:06:00+05:30","ordinal":3,"paksha":"shukla","name":"Shukla Tritiya"}],"festivals":[]}}
```

`tithi_at_sunrise?`, `sunrise?`, `sunset?` and each month can be `null`: uncertain, never guessed. `changes`: each Tithi that begins on that date, also before sunrise. `festivals` as in `/festivals`.

### GET /v1/panchang/month?month=YYYY-MM

Default this month. Every date of one month, for the moons of the grid; a grid that shows days of two months asks twice. The first answer for a month takes about one second, later ones none.

```json
{"as_of":"2027-02-09T07:05:00+05:30","today":"2027-02-09","data":{"month":"2027-03","place":"New Delhi","days":[
 {"date":"2027-03-01","sunrise":"2027-03-01T06:47:00+05:30","sunset":"2027-03-01T18:21:00+05:30","tithi_at_sunrise":{"ordinal":24,"paksha":"krishna","name":"Krishna Navami"}}],
 "festivals":[{"date":"2027-03-06","name":"Maha Shivaratri","tradition":"Delhi","source":"IMD Rashtriya Panchang, Drik Panchang"}]}}
```

`null` as above, by the same guard. Two dates can have the same Tithi, and a short Tithi can be at no sunrise.

### GET /v1/festivals?year=YEAR

Without `year`: from today on, as `/observance upcoming`. With it: the whole year, past dates too.

```json
{"as_of":"2027-02-09T07:05:00+05:30","today":"2027-02-09","data":{"place":"New Delhi","festivals":[
 {"date":"2027-03-06","name":"Maha Shivaratri","tradition":"Delhi","source":"IMD Rashtriya Panchang, Drik Panchang"}],
 "missing":[{"year":2028,"names":["Ram Navami"]}]}}
```

`missing`: festivals without a checked date in a year that the list covers.

### GET /v1/yesterday

`beta.yesterday`, so the answer is exactly that of Telegram. At most 15 appointments; `reminders` has one state for each, with the words of the dashboard. Details of other past days come from `/agenda`.

```json
{"as_of":"2027-02-09T07:05:00+05:30","today":"2027-02-09","data":{"date":"2027-02-08",
 "appointments":[{"title":"Yoga","starts":"2027-02-08T07:30:00+05:30","reminders":["sent"]}],"more":false}}
```

### One summary for each part

| Endpoint | `data` |
| --- | --- |
| `/v1/learning` | `enabled`, `goals: [{id, title, state, target_date?, weekly_minutes?, minutes, topics_done, topics, next_topic?, next_session?, plan_state?, revision_due}]`; archived goals are left out |
| `/v1/learning/goals/{id}` | `enabled`, `goal` as above, `items: [{id, position, title, state, score?, out_of?, revise_on?}]`, `resources: [{topic_id, kind, title, locator?}]`, `reports: [{day, topic, result, minutes?, score?, out_of?}]`, the newest 30 |
| `/v1/routines` | `enabled`, `weeks: [this week, last week]`, each `{week_start, items: [{id, name, goal_days, marked_days, minutes, not_marked, days: seven of {date, planned, marked}}]}` |
| `/v1/routines/{id}` | The same with only this routine, and `steps: [string]` |
| `/v1/bills?year=YEAR` | `enabled`, `open`, `coming` as in the dashboard, `paid?: {year, items: [{bill_id, name, payments, amount_paise}], total_paise}`; default this year, 2000 to 2100 |
| `/v1/reflection` | `time?`, `questions: [string]`, `written_7d`, `skipped_7d`. No diary text exists on the server |
| `/v1/settings` | `language` (`en`, `hi`, `hinglish`), `place`, `timezone`, `lunar_convention?` (`purnimanta`, `amanta`), `intercalation?` (`ordinary`, `adhika`, `both`), `reminders_before?: [minutes]`, `usual_minutes?`, `morning_message?`, `parts: {learning, routines, bills, reflection}`, `study_windows: [{weekdays, from, to}]` |

Goal `state`: `active`, `completed`. Topic `state`: `pending`, `in_progress`, `done`, `skipped`. `result`: `done`, `partial`, `skipped`, `quiz_result`. `plan_state?`: `active`, `paused`.
`not_marked`: planned dates before today without a mark. It never means "not done", and the app says so. `minutes` counts only what was reported.
`open`: due today or before, every unpaid date. `coming`: for each bill its next date within 31 days. Both by date.
In settings `null` means "not chosen", and `reminders_before: []` "none". `parts.reflection` is true when a time is set.

```json
{"as_of":"2027-02-09T07:05:00+05:30","today":"2027-02-09","data":{"enabled":true,"open":[],"coming":[],
 "paid":{"year":2027,"items":[{"bill_id":"5b0e6c1e-0000-4000-8000-000000000003","name":"Electricity","payments":1,"amount_paise":124050}],"total_paise":124050}}}
```

```json
{"as_of":"2027-02-09T07:05:00+05:30","today":"2027-02-09","data":{"enabled":true,"goals":[
 {"id":"5b0e6c1e-0000-4000-8000-000000000004","title":"Algebra","state":"active","target_date":"2027-06-30","weekly_minutes":240,"minutes":95,
  "topics_done":1,"topics":6,"next_topic":"Matrices","next_session":"2027-02-10T18:00:00+05:30","plan_state":"active","revision_due":2}]}}
```

```json
{"as_of":"2027-02-09T07:05:00+05:30","today":"2027-02-09","data":{"enabled":true,"weeks":[
 {"week_start":"2027-02-08","items":[{"id":"5b0e6c1e-0000-4000-8000-000000000002","name":"Yoga","goal_days":5,"marked_days":1,"minutes":30,"not_marked":[],
  "days":[{"date":"2027-02-08","planned":true,"marked":true},{"date":"2027-02-09","planned":true,"marked":false}]}]},
 {"week_start":"2027-02-01","items":[]}]}}
```

```json
{"as_of":"2027-02-09T07:05:00+05:30","today":"2027-02-09","data":{"time":"21:30","questions":["What went well today?"],"written_7d":4,"skipped_7d":1}}
```

### POST /v1/ask

Body `{"text": "What is on today?"}`, 1 to 1000 characters, JSON. The question is read by the bot's own rules. Nothing is changed, drafted, logged or remembered: each question stands alone.

```json
{"as_of":"2027-02-09T07:05:00+05:30","today":"2027-02-09","data":{"kind":"answer","text":"Wed, 10 Feb 2027 (IST)\nNo appointments.",
 "link":"calendar/day/2027-02-10","language":"en","options":[],"proposal":null}}
```

| `kind` | `text` | The app |
| --- | --- | --- |
| `answer` | The bot's answer; also that a part is off | shows it, and `link?` under it |
| `change` | The sentence as it was sent | says that it changes nothing, and offers the sentence for Telegram. Covers everything that would create, change, record or confirm, also settings, payments, `/quiz` and `/recall` |
| `question` | What is unclear | shows `options: [{label, text}]` as buttons; each sends its `text` as a new question |
| `unknown` | Why, in one sentence | shows it with its own examples |

`link?` is a route of the app: `calendar/day/{date}`, `calendar/week/{date}`, `calendar/month/{month}`, `calendar/schedules`, `schedule/{id}`, `area/learning`, `area/learning/{id}`, `area/routines`, `area/routines/{id}`, `area/bills`, `area/reflection`, `settings`, `settings/status`.
`language` is that of `text` (`en`, `hi`, `hinglish`), for reading aloud. When in doubt between `answer` and `change`, it is `change` or `unknown`. A bare date is a Panchang question, as in Telegram; an answer to an earlier question is not understood, because there is none.
`proposal` is always `null` in M11. In M12 a `change` can carry `{id, revision, digest, preview, expires}` there, and the app answers with the id, the revision and the digest of what it showed.

### Never call these from the API

They look like reads or sit beside one, but they write, reserve or advance something:

- **Loop:** `looked` (records the look at Telegram), `off_answer`, `take_trouble` (marks as told), `lost_in_a_row` is harmless but not needed, `acquire`, `journal_live_gate`, `roll_forward`.
- **Tickets:** `ui_reply`, `ui_finish`, `reserve_daily_notice`, `start_daily_notice`, `reserve_reflection` (chooses the next question), `reserve_lunar_notice`, `reserve_held_question`.
- **Learning:** `draw_card`, `turn_card`, `start_quiz`, `record_usage` (also behind `/explain`).
- **Presses:** `press_reminder`, `answer_reflection`, every `undo_*`.
- **Python:** anything that gets a `request` number, `Study.message`, `Chintan.message` (closes an open question), `_waiting`, `morning_text` (starts a calendar child and needs the live review).

The database refuses the SQL ones: the observer has no right to them, and the transaction is read only.

## 4. Process

**Versions.** In the image of the bot (Python 3.12): `fastapi==0.168.3`, `uvicorn==0.58.0`, `starlette==1.10.0`, `pydantic==2.14.4`, `psycopg==3.2.13` (already there). All packages are pinned with hashes in `ops/api-requirements.txt`.
FastAPI also demands `opentelemetry-api`; nothing is configured to send.

**First proofs, 1 January 2027, both passed.** The set builds on the bot's image in 9 s and adds 24 MB; `pip check` is clean. A container in an internal network and a second bridge answers on `127.0.0.1:8788` from WSL and from Windows (`curl.exe`, HTTP 200 in 26 ms), reaches its neighbour in the internal network, and needs 40 MB.

**Container.** `ops/api-compose.yaml`, project `dincharya-api`, one service `api`:

| Setting | Value |
| --- | --- |
| Image | `setup` builds `dincharya-api:HASH` on the bot's image, which already has the astronomy packages. HASH covers that image, the build recipe (in `personal-api.py`) and the lock file, so a release with other packages asks for `setup` and never runs with old ones. `pull_policy: never`. The bot's image also gets the name `dincharya-api-base`; **leave it**: it protects that image from a clean-up |
| Command | `uvicorn dincharya.api.app:create --factory`, one worker, `--limit-concurrency 32`, no access log. Each answer runs in a worker thread, so a slow month holds up nobody. Above 32 connections uvicorn itself answers 503 in plain text |
| Mounts, read only | the release export at `/repo`; `STATE/api` at `/run/api`; the public kernel and wheel as two files. **Not** the operator folder: it holds the bot token |
| Networks | `dincharya-personal_private` (external, to reach `db`) and an own bridge `reach`. A port is not published from an internal network alone |
| Port | `127.0.0.1:8787:8787`. Docker Desktop opens it on the Windows loopback, where `adb reverse tcp:8787 tcp:8787` needs it |
| Limits | 256 MB, `read_only`, `tmpfs /tmp`, `cap_drop: ALL`, the owner's uid, `restart: "no"` |

An own project is necessary: the release tools accept only `db` and `relay` in `dincharya-personal` while it is parked (`rehearse-release-migration.py:351`).

**`dincharya/api/app.py`** only does HTTP. It calls `views.NAME(source, now, values...)`; `source` is what `reader.connect()` gives, and `None` for Panchang and festivals, which need no database. Values are dates, numbers and UUIDs, already checked. A view returns `data`, or `None` for an unknown id (404).
`psycopg.OperationalError`, `views.NotReady` and `views.CalendarUnavailable` become the three 503 codes. `health(source, now, database)` is also called with `None` and `unavailable` or `not_ready`. Anything else becomes `internal`, and only its class is logged.

**Start and stop.** `scripts/personal-api.py setup | start | stop | status | token`; `personal-operate.py` calls it with `--auto`. The bot and worker are untouched.

| Event | What happens |
| --- | --- |
| `personal-api.py start`, `stop` | Now, and from then on with the bot (`STATE/api/enabled`). `start` refuses beside an upgrade or renewal |
| `enable`, Windows login | After the database is up, if `STATE/api/enabled` exists: the API starts in its own process. The bot does not wait; a failure stands in `STATE/api/service.log` and in `personal-api.py status` |
| Bot stops, no internet, approval ended | API keeps reading. `/health` shows that the bot is not running. After the end of the approval the next Windows login starts neither |
| Nightly maintenance 03:30 | API stays up. The database runs, and reads do not change what the backup compares. The journal check counts other connections, but not those of `personal_observer` |
| Database stops | 503 `database_unavailable`; the next request tries again. No crash, no retry loop |
| `disable`, `renew` | The API is stopped before the database is used: a renewal demands that no other client is connected (`upgrade-session.py:311`). A start still under way holds the operation lock, so the stop always comes after it |
| `upgrade` | Refuses until `disable` was run, which stops the API. `personal-api.py start` refuses while an upgrade or renewal is at work |
| After an upgrade or renewal | `enable`, or the renewed background run, starts it again with the new export |
| Restore into a new volume | Run `setup` again: restored roles have no password. The phone keeps its token |

**Host facts.** `Installation.publish()` also writes `STATE/api/host-status.json`: the same facts and `approval_end`, in epoch seconds. The folder is mounted, not the file: the file is replaced, and a file mount would keep the old one.

**Database login.** `setup` (owner, once) makes a random key, stores it in `STATE/api/db.key` (0600) and sets it for `personal_observer` through `docker exec psql`. The other use of this role, `daily-health.sh`, goes over the local socket and needs no password.

**Token.** `token` (and the first `setup`) makes 32 random bytes, prints them once, stores only the SHA-256 in `STATE/api/token.sha256`, and replaces the former one. Compare with `hmac.compare_digest`. Read the file on each request, so a new token counts at once.
On the phone it lives in storage encrypted with a Keystore key. Never in Git, a log, the APK or a URL.

**Writes of M12 fit in without `/v2`.** `POST /v1/actions` is a new path beside the present ones. It gets the same token check, error format and body reader (`content` in `app.py`, 16 KB) and its own codes. Its body can carry the idempotency key and, for a confirmation, the proposal's `id`, `revision` and `digest`. `/ask` already has the empty `proposal`, and schedules carry `revision`.
Nothing of v1 changes, and the API still only writes to the inbox of section 5.

**Release.** A normal upgrade with one database step:

- `database/experimental/m11/` with its manifest; its entry in `regenerate-release-manifest.py SUFFIX`, and `dincharya/api/app.py` in `ENTRY_POINTS`
- a stage e0047 → e0049 in `rehearse-release-migration.py`; `M11_SCOPE` and its steps in `upgrade-session.py`; `m11` in `tools/l2test/pg.py`, `runner.py`, `l3.py`, `scripts/l2test.py`
- `scripts/personal-api.py`, `ops/api-compose.yaml` and `ops/api-requirements.txt` in the manifest
- The number `e0048` belongs to draft #75. Whichever is released second follows the first and starts from its schema

**Development.** One command, the same image, mounts and limits against a given disposable database of `tools/l2test/pg.py`:

```sh
python3 -B scripts/personal-api.py dev dincharya-l2test-NAME        # port 8788; a second argument is another port
```

It prints one JSON line `{"url", "token", "release", "container"}` when the service answers; `release` begins with `test-`. Ctrl+C or SIGTERM removes container and networks. It sets a new key for `personal_observer` in that database and refuses names of other databases.
From Python: `with runpy.run_path("scripts/personal-api.py")["development"](name, port) as service:`. The tests of the HTTP layer run in the image; the command is in `tests/test_api_app.py`.

## 5. What M12 writes demand from M11

**Telegram numbers in the SQL.** They look like plain `bigint`, but each has a meaning:

| Demands | Functions |
| --- | --- |
| An update number, unique and positive | `ui_reply`, `draft`, `draft_v2`, `ui_gregorian_draft`, `ui_draft_lunar*`, `ui_draft_preference`, `ui_change_*`, `review_change`, `adhyayan.draft`, `draw_card`, `start_quiz`, `record_routine`, `pay_bill` |
| The message that carried the preview or reminder | `ui_decide*`, `journal_decide`, `journal_decide_override`, `journal_decide_preference`, `adhyayan.decide`, `turn_card`, `press_reminder`, `answer_reflection` |
| Neither: callable with plain values | `save_routine`, `stop_routine`, `set_routine_steps`, `save_bill`, `stop_bill`, `change_reflection`, `save_card`, both `undo_*` |

It follows:

1. **Only the bot process can save a schedule.** It needs the gateway lock *and* the authority journal, a set of files with one exclusive writer (`authority_journal.py:747`, `journal_runtime.py:49`). So an Android write is an entry in a small inbox table that the bot's loop executes, and the API reads the result. The API never opens the journal and never takes the lock. M12 needs its own database step and a change of the loop.
2. **Idempotency key.** The app makes one UUID per action. The inbox maps it to an internal request number in a range that Telegram never reaches. Do not invent update numbers in the API.
3. **Confirmation.** Telegram proves "the owner saw exactly this" with the message number. The app proves it with the proposal id, its `revision` and a digest of the shown preview. So schedules carry `revision` from v1 on.
4. **Origin.** Each write stores `telegram` or `android`. Nothing in v1 may suggest that Telegram is the only origin.
5. **One reminder, two channels.** `beta.slot` is the one logical reminder, and `sent` demands a Telegram chat and message (`0001_civil.sql`, CHECK). Android needs its own receipt row for the same slot, never a second slot. Therefore v1 calls the field `state` of the reminder, and a later `deliveries` list can be added without `/v2`.

## 6. Work packages

| WP | Owns | Work | Tests |
| --- | --- | --- | --- |
| **A** Database and release | `database/experimental/m11/*`, `scripts/rehearse-release-migration.py`, `upgrade-session.py`, `regenerate-release-manifest.py`, `tools/l2test/{pg,runner,l3}.py`, `scripts/l2test.py`, new `tools/l2test/api.py` | The step of section 2, the upgrade stage, and the suite `api` as probe 1 made permanent, with lunar and Gregorian rules, all parts on and off, and 42 days | `test_release_rehearsal`, `test_l3test`, `test_upgrade_session`; `l2test --suite api`; the observer's exact grants; an M10 → M11 upgrade in L3 |
| **B** Reads | R1 to R6 and their files, new `dincharya/api/{__init__,reader,views}.py`, `tests/test_api_views.py` | The splits, then one function per endpoint: `(reader, now, parameters) → dict` | The guards of section 2; views on invented rows: midnight, Monday, year end, part off, cut lists, paise, offsets; each example of section 3 as a fixture, shared with the Android work |
| **C** Service | new `dincharya/api/app.py`, `ops/api*`, `scripts/personal-api.py`, the small hooks in `scripts/personal-operate.py`, `tests/test_personal_api.py` | HTTP, token, errors, image, start and stop | In the image: 401, 405, 422, 503, no value in an error or a log; the port from Windows; `test_personal_operate`: an API fault never delays the bot, and `disable`, `renew`, `upgrade` stop it |

**Order.** A, B and C start together: the contract is section 3, and B and C use a fake reader. First in A: the SQL file, so that B can test on real data. First in C: image and port.
Then merge A, B, C; then once, through `idle-run.sh`: `l2test --suite api`, the Telegram suites m2, study, arogya, vittiya, chintan, history, companion, and the upgrade in L3. Then a fresh review and the owner's installation.
The Android work needs only section 3 and the fixtures until the merge.

**Done when:** every endpoint answers from a filled disposable database; all Telegram texts are unchanged; a full run leaves every row equal; stopping the API or the database harms neither the bot nor the upgrade.

**Biggest risk:** `beta.ui_owner` stands before every read and write of the bot. An error there stops the bot, not only the API. So the old branch stays word for word, and all Telegram suites and the upgrade rehearsal run on it.

## 7. Decided (1 January 2027)

1. M11 contains this one small database step. The alternative holds second copies of about ten rules.
2. The FastAPI packages are downloaded once, free of charge, to build a local test image. The owner still decides on the installation of the release.
