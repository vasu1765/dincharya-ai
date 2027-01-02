"""One function for each endpoint of docs/engineering/m11/API.md, section 3. Each takes the Reader of the request (None where no database
is needed), the time and the parameters, and returns `data` as plain dictionaries, or None for an unknown id. What a day, a week, an open
bill or a due revision is, the classes of the bot decide. No HTTP here."""
from datetime import datetime, timedelta
import os

from dincharya import daily_observance, daily_queries
from dincharya.actions.forms import shape
from dincharya.adhyayan import gateway as learning_part
from dincharya.api import reader
from dincharya.api.reader import CalendarUnavailable, NotReady      # noqa: F401 (the service catches them here)
from dincharya.arogya import Arogya
from dincharya.feedback_intent import IST
from dincharya.historical_intent import DELHI, label
from dincharya.preference_review import load_preferences
from dincharya.vittiya import Vittiya

VERSION = "1.0"
PLACE = "New Delhi"
MOST = 500              # appointments; beta.calendar returns one more when there are others
PLANNED_DAYS = 400      # how far the planner fills the calendar
REPORTS, EVENTS = 30, 20


def at(value):
    """An instant with its Indian offset. In Panchang answers before 1946 the offset of that time."""
    value = datetime.fromisoformat(value) if isinstance(value, str) else value
    return value and value.astimezone(DELHI).replace(microsecond=0).isoformat()


def epoch(seconds):
    return seconds and at(datetime.fromtimestamp(seconds, IST))


def clock(value):
    return value and f"{value:%H:%M}"


def today_of(now):
    return now.astimezone(IST).date()


# -- service -----------------------------------------------------------------------------------------------------------------
def telegram(source):
    """Whether the running bot reaches Telegram. None: not known, also before e0050."""
    row = source.telegram()
    return row and dict(state=row[0], code=row[1], since=at(row[2]))


def health(source, now, database="ok"):
    """Also without a database: then `source` is None and `database` says why."""
    try:
        facts = daily_queries.host_facts(reader.FOLDER / "host-status.json")
        copy = facts["copy"]
        host = dict(maintenance_at=epoch(facts["maintenance"]), restore_check=dict(at=epoch(facts["check"]), passed_at=epoch(facts["passed"])),
                    backup_copy=copy and dict(at=epoch(copy["at"]), passed_at=epoch(copy["passed"])), approval_ends=epoch(facts["approval_end"]))
    except Exception:
        host = dict(maintenance_at=None, restore_check=None, backup_copy=None, approval_ends=None)
    bot = reminders = None
    if source is not None:
        _, poller, worker, due, *_ = source.conn.execute("SELECT * FROM beta.health()").fetchone()
        found = source.rows("beta.recent_trouble")
        events = sorted({(starts, {"held": "unconfirmed", "late": "missed"}[kind], title) for kind, title, starts in found if kind != "reply"})
        bot = dict(receiving=poller, sending=worker, telegram=telegram(source) if poller else None)
        reminders = dict(due_now=due, unconfirmed_7d=sum(kind == "unconfirmed" for _, kind, _ in events),
                         missed_7d=sum(kind == "missed" for _, kind, _ in events), replies_unconfirmed_7d=sum(row[0] == "reply" for row in found),
                         daily_unconfirmed_7d=source.value("beta.unconfirmed_daily_notices"), dates_on_hold=source.value("beta.ui_projection_conflicts"),
                         events=[dict(kind=kind, title=title, starts=at(starts)) for starts, kind, title in events[-EVENTS:]])
    return dict(api=VERSION, release=os.environ.get("DINCHARYA_API_RELEASE"), database=database, bot=bot, reminders=reminders, **host)


# -- calendar ----------------------------------------------------------------------------------------------------------------
def appointments(source, first, last):
    rows = source.rows("beta.calendar", first, last)
    return dict(appointments=[dict(
        id=str(key), schedule_id=str(rule), title=title, lunar=lunar, starts=at(starts), ends=at(ends), duration_minutes=minutes, cancelled=not enabled, done=done,
        reminders=[dict(minutes_before=r["minutes_before"], due=at(r["due"]), state=r["state"]) for r in reminders])
        for key, rule, title, lunar, starts, ends, minutes, enabled, done, reminders in rows[:MOST]], more=len(rows) > MOST)


def agenda(source, now, first, last):
    return {"from": str(first), "to": str(last), **appointments(source, first, last), "planned_until": str(today_of(now) + timedelta(days=PLANNED_DAYS))}


def schedules(source, now, state="active"):
    active = source.active_rules() if state != "paused" else []
    paused = source.paused_rules() if state != "active" else []
    found = [dict(id=str(row[0]), revision=row[1], title=row[2], state="active", kind="lunar" if row[3].startswith("lunar") else row[3], repeat_text=source.repeat_text(row),
                  first_day=str(row[4]), time=clock(row[5]), duration_minutes=row[8], reminders_before=sorted(row[6]), next=at(row[7])) for row in active]
    found += [dict(id=str(rule), revision=revision, title=title, state="paused", kind=None, repeat_text=None, first_day=None, time=None, duration_minutes=None,
                   reminders_before=None, next=None) for rule, revision, title in paused]
    forms = source.forms()
    for one in found:
        facts = forms.get(one["id"])
        side = facts and shape(facts)
        if forms:
            one["repeat"] = side and side["repeat"]
            one["changed"] = [dict(date, starts=at(datetime.fromisoformat(date["starts"])), back_to=at(datetime.fromisoformat(date["back_to"])))
                              for date in (facts or {}).get("changed", ())]
        if side and one["state"] == "paused":           # without e0050 a paused one has only its title
            one |= dict(kind="lunar" if facts["is_lunar"] else facts["frequency"], repeat_text=side["repeat_text"], first_day=facts["starts"], time=side["time"],
                        duration_minutes=side["duration_minutes"], reminders_before=side["reminders_before"])
    return dict(schedules=found, more=len(active) >= 100 or len(paused) >= 102)       # the most that the calendar gives


def yesterday(source, now):
    rows, most = source.rows("beta.yesterday"), daily_queries.AGENDA_ROWS
    return dict(date=str(today_of(now) - timedelta(days=1)), more=len(rows) > most,
                appointments=[dict(title=title, starts=at(starts), reminders=list(states)) for title, starts, states in rows[:most]])


# -- Panchang ----------------------------------------------------------------------------------------------------------------
def tithi(ordinal):
    return ordinal and dict(ordinal=ordinal, paksha="shukla" if ordinal <= 15 else "krishna", name=label(ordinal))


def sun(value):
    return dict(sunrise=at(value["sunrise_at"]), sunset=at(value["sunset_at"]), tithi_at_sunrise=tithi(value["sunrise"]))


def sky(asked, **wait):
    value = reader.calendar.values(str(asked), **wait)["day"]
    months = {name: (found := (value["sunrise_months"] or {}).get(name)) and dict(name=found["month"].title(), adhika=found["intercalation"] == "adhika")
              for name in ("purnimanta", "amanta")}
    return sun(value) | dict(month=months, changes=[dict(at=at(row["at"]), **tithi(row["ordinal"])) for row in value["transitions"]])


def observances(rows):
    return [dict(date=str(when), name=name.title(), tradition=tradition, source=source) for when, name, tradition, source in rows]


def panchang_day(source, now, asked=None):
    asked = asked or today_of(now)
    return dict(date=str(asked), place=PLACE, **sky(asked), festivals=observances(row for row in daily_observance.checked(year=asked.year) if row[0] == asked))


def panchang_month(source, now, first=None):
    month = f"{first or today_of(now):%Y-%m}"
    return dict(month=month, place=PLACE, days=[dict(date=value["date"], **sun(value)) for value in reader.calendar.values(month)["days"]],
                festivals=observances(row for row in daily_observance.checked() if f"{row[0]:%Y-%m}" == month))


def festivals(source, now, year=None):
    rows = daily_observance.checked(None if year else today_of(now), year)
    missing = [dict(year=one, names=[name.title() for name in names]) for one in sorted({year} if year else {row[0].year for row in rows})
               if (names := daily_observance.absent(one))]
    return dict(place=PLACE, festivals=observances(rows), missing=missing)


# -- parts -------------------------------------------------------------------------------------------------------------------
def chosen(source):
    """(the settings of the owner, the parts that are on)."""
    values = load_preferences(source).settings
    return values, values.get("enabled_domains", ())


def goal_data(goal, today):
    plan, topic = goal["plan"], learning_part.next_topic(goal)
    return dict(id=goal["id"], title=goal["title"], state=goal["state"], target_date=goal["target_date"], weekly_minutes=goal["weekly_minutes"], minutes=goal["minutes"],
                topics_done=learning_part._done(goal), topics=len(goal["topics"]), next_topic=topic and topic["title"], next_session=plan and at(plan["next"]),
                plan_state=plan and plan["state"], revision_due=len(learning_part._due([goal], today)))


def learning(source, now):
    on = "adhyayan" in chosen(source)[1]
    return dict(enabled=on, goals=[goal_data(goal, today_of(now)) for goal in learning_part.Study(source).goals()] if on else [])


def learning_goal(source, now, asked):
    if "adhyayan" not in chosen(source)[1]:
        return dict(enabled=False, goal=None, items=[], resources=[], reports=[])
    goal = next((goal for goal in learning_part.Study(source).goals() if goal["id"] == str(asked)), None)
    if goal is None:
        return None
    items = []
    for topic in goal["topics"]:
        score, out_of = map(int, topic["score"].split("/")) if topic["score"] else (None, None)
        items.append(dict(id=topic["id"], position=topic["position"], title=topic["title"], state=topic["state"], score=score, out_of=out_of, revise_on=topic["due"]))
    return dict(enabled=True, goal=goal_data(goal, today_of(now)), items=items,
                resources=[dict(topic_id=r["topic"], kind=r["kind"], title=r["title"], locator=r["locator"]) for r in goal["resources"]],
                reports=[dict(day=r["day"], topic=r["topic"], result=r["kind"], minutes=r["minutes"], score=r["score"], out_of=r["out_of"])
                         for r in source.value("adhyayan.history", asked, REPORTS)])


def routine_weeks(source, now, only=None):
    """This week and last week. The counts are those of /arogya; `days` also has what is planned for the rest of the week."""
    part = Arogya(source)
    weeks = part.weeks(now)
    found = {(row[0], row[1]): row for row in source.rows("beta.routine_days", weeks[-1][0], weeks[0][0] + timedelta(days=6))}

    def days(routine, monday):
        for when in (monday + timedelta(days=n) for n in range(7)):
            _, _, planned, marked, _ = found.get((routine, when), (None, None, False, False, None))
            yield dict(date=str(when), planned=planned, marked=marked)

    return [dict(week_start=str(monday), items=[
        dict(id=str(routine), name=name, goal_days=goal, marked_days=marked, minutes=minutes, not_marked=[str(when) for when in missing], days=list(days(routine, monday)))
        for routine, name, goal, marked, minutes, missing in lines if only in (None, routine)]) for monday, lines in weeks]


def routines(source, now):
    on = "arogya" in chosen(source)[1]
    return dict(enabled=on, weeks=routine_weeks(source, now) if on else [])


def routine(source, now, asked):
    if "arogya" not in chosen(source)[1]:
        return dict(enabled=False, weeks=[], steps=[])
    steps = source.rows("beta.routine_steps", asked)
    return dict(enabled=True, weeks=routine_weeks(source, now, asked), steps=list(steps[0][1])) if steps else None


def standing(source, now, on):
    opened, coming = Vittiya(source).standing(today_of(now)) if on else ((), ())
    return dict(enabled=on, **{name: [dict(bill_id=str(bill), name=title, occurrence_id=str(occurrence), due=at(due)) for bill, title, occurrence, due in sorted(rows, key=lambda row: row[3])]
                               for name, rows in (("open", opened), ("coming", coming))})


def bills(source, now, year=None):
    on, year = "vittiya" in chosen(source)[1], year or today_of(now).year
    rows = Vittiya(source).paid(year) if on else ()
    return standing(source, now, on) | dict(paid=dict(
        year=year, items=[dict(bill_id=str(bill), name=name, payments=count, amount_paise=int(paise)) for bill, name, count, paise in rows],
        total_paise=sum(int(row[3]) for row in rows)) if on else None)


def reflection(source, now):
    (when, questions, written, skipped), = source.rows("beta.reflection_status")
    return dict(time=clock(when), questions=list(questions), written_7d=written, skipped_7d=skipped)


def settings(source, now):
    stored = load_preferences(source)
    values, parts = stored.settings, stored.settings.get("enabled_domains", ())
    offsets = values.get("reminder_offsets")
    return dict(revision=stored.revision, two_days=values.get("repeat_policy"), birth_basis=values.get("birth_basis"), language=values.get("language") or "en", place=PLACE, timezone="Asia/Kolkata", lunar_convention=values.get("lunar_convention"),
                intercalation=values.get("intercalation"), reminders_before=None if offsets is None else list(offsets), usual_minutes=values.get("default_duration"),
                morning_message=values.get("morning_message"),
                parts=dict(learning="adhyayan" in parts, routines="arogya" in parts, bills="vittiya" in parts, reflection=reflection(source, now)["time"] is not None),
                study_windows=[{"weekdays": [n + 1 for n in days], "from": first, "to": last} for days, first, last in values.get("learning", {}).get("study_windows", ())])


def dashboard(source, now):
    today = today_of(now)
    _, parts = chosen(source)
    study, tracked = "adhyayan" in parts, "arogya" in parts
    following, due = learning_part.Study(source).today(now) if study else ((), ())
    monday = today - timedelta(days=today.weekday())
    shown = monday - timedelta(days=7 * (today == monday))              # on Monday last week, as in the morning message
    week = next(week for week in routine_weeks(source, now) if week["week_start"] == str(shown)) if tracked else dict(week_start=str(shown), items=[])
    thoughts = reflection(source, now)
    data = dict(appointments(source, today, today), routines=dict(enabled=tracked, **week), bills=standing(source, now, "vittiya" in parts),
                learning=dict(enabled=study, next=[dict(goal_id=g["id"], goal=g["title"], topic_id=t["id"], topic=t["title"]) for g, t in following], revision_due=len(due)),
                reflection=thoughts | dict(questions=len(thoughts["questions"])))
    try:
        panchang = sky(today, wait=2)
        del panchang["month"]
    except CalendarUnavailable:
        panchang = None
    return data | dict(panchang=panchang)


def ask(source, now, text):
    from dincharya.api.asking import answer
    return answer(source, now, text)
