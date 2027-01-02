# M12 changes from the app (package W)

The contract is sections 1 to 5. N and U build on it. Examples are invented. `e0050`; the service keeps version `v1` and everything of M11 stays as it is.
Rules for dates, clocks, instants, ids, weekdays (1 is Monday) and the envelope: [m11/API.md](../m11/API.md), section 3.

## 1. One action

`POST /v1/actions`, JSON, at most 16 KB:

```json
{"id":"5b0e6c1e-0000-4000-8000-0000000000a1","kind":"schedule.pause","fields":{"schedule_id":"5b0e6c1e-0000-4000-8000-000000000001","revision":1}}
```

`id` is a random UUID that the app makes **once for each tap** and keeps until it has a result. The same `id` again gives the stored answer and never a second change; that is how a lost answer, a second tap and a restart are handled.
The service waits up to 3 s for the bot. Then, and at any time later:

`GET /v1/actions/{id}` gives the same `data`. 404 `not_found`: it was never handed in, so the app may send it again with the same `id`.

```json
{"as_of":"...","today":"...","data":{"id":"5b0e...a1","kind":"schedule.pause","state":"done","result":{"type":"preview"},"refusal":null,"closed":null}}
```

| `state` | HTTP | Means | The app |
| --- | --- | --- | --- |
| `done` | 200 | `result` is there | shows it |
| `refused` | 200 | Nothing was changed. `refusal: {code, message, preview?}` | shows `message`; if `preview` is there, that is the new preview |
| `waiting` | 202 | The bot has not taken it or not finished | asks again with GET every second. **Not** "failed" |

An action is taken by the bot within its lifetime: **60 s** for everything here. After that it is refused as `not_executed` and will never run, so nothing happens later by itself. Kinds of package N have a longer one.
HTTP errors besides those of M11: 422 `invalid_parameter` (the message names the field; nothing was handed in), 409 `action_mismatch` (this `id` was used for something else), 503 `not_ready` (the database has no `e0050`),
503 `bot_off` (the bot is not running: nothing was handed in; the app may send it again with the same `id`). Results are kept for 60 days.

`closed` belongs to a preview: `null` while it can be confirmed, else `saved`, `declined`, `expired`, `changed` (the schedule or the settings changed since, in either channel) or `superseded`.

## 2. Kinds

| `kind` | `fields` | `result.type` |
| --- | --- | --- |
| `schedule.create` | `title`, `time`, `repeat`, `duration_minutes?`, `reminders_before?` | `preview` |
| `schedule.change` | `schedule_id`, `revision`, and what changes: `title`, `time`, `repeat`, `duration_minutes`, `reminders_before`. Not for paused or lunar ones | `preview` |
| `schedule.pause`, `schedule.resume`, `schedule.cancel` | `schedule_id`, `revision` | `preview` |
| `date.skip` | `schedule_id`, `starts` (the instant of one date) | `preview` |
| `date.move` | `schedule_id`, `starts`, `to` (the new instant) | `preview` |
| `date.restore` | `schedule_id`, `starts` (a skipped date: its instant; a moved one: where it is now) | `preview` |
| `settings.change` | `revision`, `values` | `preview` |
| `text.send` | `text`, 1 to 1000 characters: a sentence of the Assistant that `/ask` called `change` | `preview`, `question`, `answer` or `saved` |
| `choice` | `choice`: what an option or button carries | as `text.send` |
| `preview.confirm` | `preview_id`, `revision`, `digest`: exactly those of the shown preview | `saved` |
| `preview.decline` | `preview_id` | `declined` |

Every creating kind also takes `replaces`, a `preview_id`: the owner went back to the form, and the older preview closes as `superseded`.
`duration_minutes` and `reminders_before`: **left out** = the usual value of Settings; `null` = no length; `[]` = none. At most nine, 0 to 10080 minutes. In `schedule.change` what is left out stays.

`repeat`:

| `kind` | Other fields |
| --- | --- |
| `once` | `date` |
| `daily` | `interval?` (every n days) |
| `weekly` | `weekdays` [1 to 7], `interval?` |
| `monthly` | `days` [1 to 31], `last_day?` true, `ordinals?` [{`nth`: 1 to 5 or -1, `weekday`}], `interval?`, `short_months?` |
| `yearly` | `interval?`; the day is that of `from`, `short_months?` for 29 February |
| `lunar_monthly` | `tithi` 1 to 15, `paksha` (`shukla`, `krishna`, `both`), `months?` (`ordinary`, `adhika`, `both`), `two_days?` (`review`, `first`, `last`) |
| `lunar_yearly` | the same and `month` (`kartika`), `convention?` (`purnimanta`, `amanta`) |

Not for `once` and lunar ones: `from?`, and one of `until?` or `count?`. Without `from` it starts with the next possible date. `short_months` is `clamp` (last day of the month) or `skip`; it is needed when a chosen day is 29 or later.
What is left out of a lunar one comes from Settings; if it is not set there either, it is refused as `needs_choice` with `message` naming the field.

`values` of `settings.change`, only what changes: `language`, `morning_message` (clock or `null`), `reminders_before` (list or `null` = not set), `usual_minutes` (number, `"none"` = no length, `null` = not set), `lunar_convention`, `intercalation`, `two_days`, `birth_basis` (`instant`, `sunrise`), each also `null`; `parts: {"routines": bool, "bills": bool}`.
`GET /v1/settings` gets `revision`, `two_days` and `birth_basis`. `GET /v1/schedules` gets `repeat`, in the form above, and for paused ones all fields.
It also gets `changed`, the single dates that can be brought back, by time, at most 50, `[]` if none and for paused ones: `{"kind": "skipped" or "moved", "starts", "back_to"}`. `starts` is exactly what `date.restore` takes: of a skipped date its own time, of a moved one where it is now. `back_to` is where it returns to. Only the last change of a date is listed: one that was moved and then skipped is `skipped`, and after the restore `moved`. Before e0050 the field is missing. Today, Calendar, /ask and the overlap check do not show skipped dates.

## 3. Preview and confirmation

```json
{"type":"preview","preview_id":"5b0e6c1e-0000-4000-8000-0000000000b1","revision":1,"digest":"64 hex digits","expires":"2027-02-09T07:20:00+05:30",
 "operation":"change","schedule_id":"5b0e6c1e-0000-4000-8000-000000000001","title":"Yoga",
 "text":"Replace Yoga with Yoga?\nEvery day at 8:00 AM\n...",
 "before":{"title":"Yoga","repeat_text":"Every day at 7:30 AM","time":"07:30","duration_minutes":30,"reminders_before":[15]},
 "after":{"title":"Yoga","repeat_text":"Every day at 8:00 AM","time":"08:00","duration_minutes":30,"reminders_before":[15],"first":"2027-02-10T08:00:00+05:30","dates":["2027-02-10T08:00:00+05:30","2027-02-11T08:00:00+05:30","2027-02-12T08:00:00+05:30"],"endless":true},
 "notes":["Single-date changes are not kept."],
 "overlaps":[{"title":"Call","starts":"2027-02-12T08:15:00+05:30","ends":"2027-02-12T08:45:00+05:30","new_starts":"2027-02-12T08:00:00+05:30","new_ends":"2027-02-12T08:30:00+05:30"}],
 "can_confirm":true,"confirm_label":"Save anyway"}
```

- `operation`: `create`, `change`, `pause`, `resume`, `cancel`, `skip`, `move`, `restore`, `settings`, `other` (a part, from a sentence). `text` is the bot's own text and always complete, so a screen that only shows `text`, `overlaps` and the buttons is correct. `before` and `after` can be `null`.
- Both also have `repeat`, in the form of section 2: for `yearly` and every other repeat `from` is the first date that is saved, not the year that was sent. `after.dates` are the first dates, at most three.
- `skip`, `move`, `restore`: `before` is `{title, starts}`, `after` is `{title, starts}` or `null` (skipped). `pause`, `resume`, `cancel`: `after` is `null`.
- `overlaps` is complete: the app must show all of them (a list that scrolls is enough) before it offers `confirm_label`. `can_confirm: false`: it cannot be saved so; `text` says why.
- `settings`: `before` and `after` are the changed `values`.
- **Proof that the owner saw exactly this:** `digest` is the SHA-256 of the preview as it was sent. The bot stores it and accepts a confirmation only with the same id, revision and digest. The app never computes it.
- It lives 15 minutes. A restart of the bot does not end it; only a `question` ends with it.

`saved`: `{"type":"saved","outcome","schedule_id","revision","text","repeated"}`. `outcome`: `created`, `changed`, `paused`, `resumed`, `cancelled`, `skipped`, `moved`, `restored`, `settings`, `other`. `schedule_id` can be a **new** id after `change`. `repeated: true`: it had been confirmed before; nothing was done twice.
`declined`: `{"type":"declined"}`.

`question`: `{"type":"question","text","options":[{"label","choice"}]}`. The app shows the options as buttons and sends `choice`; the owner can also type, which is another `text.send`.
`answer`: `{"type":"answer","text","link","options"}`: nothing was changed. `options` are buttons such as **Undo**; each is a `choice`.

## 4. Refusals

| `code` | Means |
| --- | --- |
| `changed` | The schedule or the settings are not those the app showed. With a new `preview` if it can be made |
| `expired` | More than 15 minutes. With a new `preview` |
| `superseded`, `declined` | This preview was closed by the owner |
| `mismatch` | Revision or digest are not those of the stored preview |
| `not_found` | No such schedule, date or preview |
| `overlap`, `too_many_overlaps` | It cannot be saved at this time; more than 50 dates |
| `past`, `outside_limits` | The time is over, or further than the calendar reaches |
| `reminder_sent` | A reminder of this date was already sent |
| `on_hold` | This date waits for a decision (`/held`) |
| `needs_choice`, `no_lunar_dates` | Lunar: a choice is missing; no checked dates |
| `unsupported` | For example changing a lunar schedule |
| `unchanged` | It is already so |
| `not_executed` | The bot did not run within the lifetime. Nothing was changed |
| `internal` | An error on the laptop, or the bot ended in between. It may have been saved: say so and let the owner look first |

## 5. For package N: one generic entry

N adds **two new files** and edits none of W:

`dincharya/actions/notify.py`. The service uses `check`, the bot `run`; both find the file by itself.

```python
from dincharya.actions import Kind, Invalid, Refused

def check(fields):            # no database. Returns the clean fields (JSON), or raises Invalid("slot must be an id")
def run(do, fields):          # in the bot, one action at a time. Returns the result as a dict, or raises Refused(code, message)

KINDS = {"reminder.done": Kind(check, run, lifetime=7 * 86400), "reminder.later": Kind(...), "reminder.shown": Kind(...)}
```

`do`: `conn` (the bot's connection `personal_gateway`, autocommit, with its lock), `owner`, `bot`, `now`, `action` (the UUID), `request` (a number for this action that no Telegram update can have), `review` (the live review of Telegram).
`run` is called **again with the same `action` and `request`** if the bot ended before the answer was stored, or after an error. So the change and its mark belong in one transaction, keyed by `action`. The phone sends each action until it gets `done` or `refused`.
After a restore from a backup, actions that had not run are not executed; the phone sends them again and gets 404 or the stored answer.

`dincharya/api/notify.py` with `def add(api, answer)` adds GET routes: `answer("name", ...)` calls `dincharya.api.notify.VIEWS["name"](source, now, ...)`.
Never invent a Telegram message number. If a function demands one, give it a sibling in `e0051` that takes the slot and the action.

## 6. Inside

| Part | Decision |
| --- | --- |
| Inbox | `beta.app_action`: one row for each UUID. `personal_observer` may execute `beta.app_submit` (only while the bot holds its lock), `beta.app_result` and `beta.app_rules`, and nothing else that is new |
| Execution | By the bot's own process, on its one connection, at the top of every round before any reminder is claimed, and every 0.2 s while it waits for Telegram. So nothing runs at the same time, and both channels are served in one order |
| No Telegram | The long poll runs in a second thread without a database. If Telegram or the internet is away, the process stays and serves the app; reminders by Telegram wait as before. A Telegram that refuses (revoked token, second reader) is looked at again after 5, 15, 60 and then every 300 s; with a second reader (409) only reading stops, sending goes on. `GET /v1/health` has `bot.telegram`: `null` or `{state: ok, away or refused, code, since}` |
| Same rules | `dincharya/actions/talk.py`: a second `LiveReview` with its own conversation, whose transport is the app instead of Telegram. `changes.py` has the kinds, `forms.py` the fields |
| Numbers | The functions demand a request and a message number. The app's come from a range of its own, from 2^62 on, given by the database. Telegram's have at most 52 bits, and the bot refuses a larger one from Telegram. `beta.app_call(ui_call)` tells them apart |
| Proof | `beta.app_card`: the preview as sent, its number, revision and digest. Only `beta.app_card_open` with the right id, revision and digest gives the number out, and without the number no decision is possible |
| A bot that ended | The same action runs again with the same number. A confirmation first reads what was already decided (`look`). An action after its time is only looked up, never carried out. `text.send` and `choice` can save at once and have no such mark, so they **never run a second time**: interrupted, they are refused as `internal` |
| An error | The action stays open and comes again after 1 and 3 s, one with a longer lifetime after 15 and 300 s, while the others go on. After three attempts it is refused as `internal` |
| One date back | `beta.date_restore` and `beta.retired_date`. The restore check knows a change that was taken back |
| Overlaps | `beta.ui_overlapping` looks at the exact span of time, in both channels. Before, a day with more than 16 entries could not be checked |
| Origin | From the number: `beta.origin_of(request)` is `android` or `telegram` |
| Upgrade | `M12_SCOPE` in `scripts/upgrade-session.py`, from Milestone 11 on either way. It applies every file of `database/experimental/m12/MANIFEST.sha256` |
| Left for later | Learning, bills, routines and reflection have no forms. Their sentences work through `text.send` |

Tests: `tests/test_api_actions.py`, `tests/test_api_app.py` (image of the service), `scripts/l2test.py --suite actions`, `L3-M12-UPGRADE`, `L3-RENEWAL`, `L3-DAILY-RESTORE`.
