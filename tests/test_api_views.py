"""The answers of the API (docs/engineering/m11/API.md, section 3) on invented rows, without a database, HTTP or FastAPI.
The rows are written as the database gives them; the expected answers are the files that the app is built on."""
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [p for p in (str(ROOT),) if p not in sys.path]

from dincharya.api import reader, views        # noqa: E402
from dincharya.feedback_intent import IST      # noqa: E402

FIXTURES = ROOT / "tests/fixtures/api-v1"
NOW = datetime(2027, 2, 9, 7, 5, tzinfo=IST)


def fixture(name):
    return json.loads((FIXTURES / f"{name}.json").read_text())["data"]


def utc(text):
    return text and datetime.fromisoformat(text).astimezone(timezone.utc)


def uid(n):
    return UUID(f"5b0e6c1e-0000-4000-8000-{n:012d}")


class Rows:
    """Answers each SQL function with its rows. A value that is a function gets the arguments after the two of the owner."""

    def __init__(self, **calls):
        self.calls, self.asked = calls, []

    def execute(self, statement, args=()):
        name = statement.split("(")[0].split(".")[-1].split()[-1]
        self.asked.append(name)
        rows = self.calls[name]
        self.rows = rows(*args[2:]) if callable(rows) else rows
        return self

    def fetchall(self):
        return list(self.rows)

    def fetchone(self):
        return next(iter(self.rows), None)


ON = {"enabled_domains": ["adhyayan", "arogya", "vittiya"]}
SETTINGS = {**ON, "language": "hinglish", "location": "delhi", "timezone": "Asia/Kolkata", "lunar_convention": "purnimanta", "intercalation": "ordinary",
            "reminder_offsets": [15, 0], "default_duration": 45, "morning_message": "07:00",
            "learning": {"study_windows": [[[0, 1, 2, 3, 4], "18:00", "21:00"], [[6], "09:00", "12:00"]]}}


def database(settings=ON, **calls):
    values = dict(ui_preferences=[(uid(1), 1, settings)], calendar=calendar(fixture("agenda.day")), load=[(GOALS,)], history=[(HISTORY,)], routines=ROUTINES,
                  routine_days=lambda first, last: [row for row in DAYS if first <= row[1] <= last], routine_steps=[(1, fixture("routine")["steps"])],
                  bills=[(uid(31), "Electricity", 1), (uid(33), "Internet", 1), (uid(32), "Rent", 1)],
                  bill_dues=lambda last: [row for row in DUES if last is None or row[2].astimezone(IST).date() <= last], bill_totals=TOTALS,
                  reflection_status=[(time(21, 30), ["What went well today?", "आज किस बात के लिए आभार है?"], 4, 1)],
                  ui_rule_page_v2=lambda page: RULES[6 * page - 6:6 * page], ui_paused_conflict_rules=lambda page: [(uid(9), 2, "Swimming")] if page == 1 else [],
                  ui_gregorian_spec=lambda rule: [(SPECS.get(rule),)], yesterday=[("Yoga", utc("2027-02-08T07:30+05:30"), ["sent"]), ("Walk", utc("2027-02-08T17:30+05:30"), ["sent"]),
                                                                             ("Water the plants", utc("2027-02-08T19:00+05:30"), [])],
                  to_regprocedure=[(False,)], health=[(True, True, True, 0, 1, 0, 0)], recent_trouble=[], unconfirmed_daily_notices=[(0,)], ui_projection_conflicts=[(0,)])
    return reader.Reader(Rows(**{**values, **calls}), 101, 102)


def calendar(data):
    return [(int(a["id"]), UUID(a["schedule_id"]), a["title"], a["lunar"], utc(a["starts"]), utc(a["ends"]), a["duration_minutes"], not a["cancelled"], a["done"],
             [{**r, "due": str(utc(r["due"]))} for r in a["reminders"]]) for a in data["appointments"]]


def topic(n, title, state="pending", position=1, due=None, score=None):
    return dict(id=str(uid(n)), title=title, position=position, state=state, box=1, due=due, score=score)


def goal(n, title, topics=(), state="active", plan=None, **more):
    return dict(id=str(uid(n)), title=title, domain_tag=None, skill_level="any", target_date=None, weekly_minutes=None, version=1, state=state, minutes=0,
                topics=list(topics), resources=[], plan=plan) | more


PLAN = dict(rule=str(uid(5)), revision=1, state="active", clock="18:00", duration=60, gregorian=None, next="2027-02-09T12:30:00+00:00")
GOALS = [
    goal(41, "Algebra", [topic(51, "Sets", "done", 1, "2027-02-06", "9/10"), topic(52, "Matrices", "in_progress", 2, "2027-02-09"), topic(53, "Vectors", position=3),
                         topic(54, "Determinants", "skipped", 4), topic(55, "Eigenvalues", position=5), topic(56, "Vector spaces", position=6)],
         plan=PLAN, target_date="2027-06-30", weekly_minutes=240, minutes=95,
         resources=[dict(topic=str(uid(52)), kind="book", title="Linear algebra, chapter 2", locator=None),
                    dict(topic=str(uid(52)), kind="link", title="Matrix notes", locator="https://example.org/matrices")]),
    goal(42, "संस्कृत"), goal(43, "Databases", [topic(60 + n, f"Part {n}", "done", n) for n in range(1, 5)], "completed", target_date="2027-01-31", minutes=610),
    goal(44, "Old", state="archived")]
HISTORY = [dict(id=9 - n, day=day, kind=kind, minutes=minutes, score=score, out_of=out_of, topic=title, goal="Algebra") for n, (day, title, kind, minutes, score, out_of) in enumerate((
    ("2027-02-07", "Matrices", "partial", 35, None, None), ("2027-02-05", "Sets", "quiz_result", None, 9, 10),
    ("2027-02-04", "Sets", "done", 60, None, None), ("2027-02-02", "Determinants", "skipped", None, None, None)))]
LONG_AGO = datetime(2027, 1, 4, tzinfo=timezone.utc)
ROUTINES = [(uid(21), "Yoga", 5, LONG_AGO, [uid(1)]), (uid(22), "Walk", 3, LONG_AGO, [uid(2)])]
# (routine, date, planned, marked, minutes). Yoga is planned every day; Walk on Monday, Wednesday and Saturday.
DAYS = ([(uid(21), date(2027, 2, 1) + timedelta(days=n), True, n in (0, 2, 3, 4, 5, 6, 7), {0: 35, 2: 30, 7: 30}.get(n)) for n in range(14)]
        + [(uid(22), date(2027, 2, day), planned, marked, minutes) for day, planned, marked, minutes in
           ((1, True, True, 40), (3, True, True, 45), (7, False, True, None), (8, True, False, None), (10, True, False, None), (13, True, False, None))])
DUES = [(uid(31), 600, utc("2027-01-05T09:00+05:30"), uid(99), "Pay the electricity bill"), (uid(31), 640, utc("2027-02-05T09:00+05:30"), None, "Pay the electricity bill"),
        (uid(32), 655, utc("2027-02-12T09:00+05:30"), None, "Pay the rent"), (uid(31), 690, utc("2027-03-05T09:00+05:30"), None, "Pay the electricity bill"),
        (uid(32), 700, utc("2027-03-12T09:00+05:30"), None, "Pay the rent")]
TOTALS = [(uid(31), "Electricity", 1, 124050), (uid(33), "Internet", 1, 0), (uid(32), "Rent", 1, 1800000)]


def rules():
    """The rows of beta.ui_rule_page_v2 and the payloads of the extended rules."""
    from dincharya.gregorian import GregorianRecurrence
    said = {uid(2): dict(unit="week", weekdays=(0, 2, 5)), uid(5): dict(unit="week", weekdays=(1, 3), until=date(2027, 6, 30)), uid(6): dict(unit="month"), uid(11): dict(unit="month")}
    found, specs = [], {}
    for s in fixture("schedules")["schedules"]:
        key, first = UUID(s["id"]), date.fromisoformat(s["first_day"])
        found.append((key, s["revision"], s["title"], "lunar monthly" if s["kind"] == "lunar" else s["kind"], first, time.fromisoformat(s["time"]),
                      s["reminders_before"][::-1], utc(s["next"]), s["duration_minutes"], 10))
        if key in said:
            specs[key] = GregorianRecurrence(first, **said[key]).as_payload()
    return found, specs


RULES, SPECS = rules()


def calculated(asked):
    """What the calculation gave for these dates (29 December 2026); the uncertain ones are invented."""
    def value(data):
        return dict(sunrise=(data["tithi_at_sunrise"] or {}).get("ordinal"), sunrise_at=data["sunrise"] and str(utc(data["sunrise"])),
                    sunset_at=data["sunset"] and str(utc(data["sunset"])))
    if len(asked) == 7:
        return dict(days=[dict(date=d["date"], **value(d)) for d in fixture({"2027-03": "panchang-month", "2027-02": "panchang-month.uncertain"}[asked])["days"]])
    data = next(d for name in ("panchang-day", "panchang-day.festival", "panchang-day.two-changes", "panchang-day.uncertain") if (d := fixture(name))["date"] == asked)
    return dict(day=dict(value(data), transitions=[dict(at=str(utc(c["at"])), ordinal=c["ordinal"], bracket_seconds=0.04) for c in data["changes"]],
                         sunrise_months={name: m and dict(month=m["name"].lower(), intercalation="adhika" if m["adhika"] else "ordinary") for name, m in data["month"].items()}
                         if data["tithi_at_sunrise"] else None))


class Answers(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        with patch.object(reader, "calendar", reader.Calendar(calculated)) as sky:
            self.addCleanup(sky.worker.shutdown)
        patcher = patch.object(reader, "calendar", sky)
        patcher.start()
        self.addCleanup(patcher.stop)

    def same(self, name, found):
        self.assertEqual(fixture(name), json.loads(json.dumps(found)))

    def test_calendar(self):
        for name in ("agenda.day", "agenda.week", "agenda.past-week", "agenda.month", "agenda.after-midnight", "agenda.empty"):
            with self.subTest(name):
                data, asked = fixture(name), []
                source = database(calendar=lambda *days: asked.append(days) or calendar(data))
                first, last = date.fromisoformat(data["from"]), date.fromisoformat(data["to"])
                self.same(name, views.agenda(source, NOW, first, last))
                self.assertEqual(asked, [(first, last)])

    def test_a_cut_calendar_says_so(self):
        row, = calendar(fixture("agenda.cut"))[:1]
        for count, more in ((500, False), (501, True)):
            data = views.agenda(database(calendar=[row] * count), NOW, NOW.date(), NOW.date())
            self.assertEqual((len(data["appointments"]), data["more"]), (500, more))

    def test_schedules(self):
        self.same("schedules", views.schedules(database(), NOW))
        self.same("schedules.all", views.schedules(database(), NOW, "all"))
        self.same("schedules.paused", views.schedules(database(), NOW, "paused"))
        self.same("schedules.empty", views.schedules(database(ui_rule_page_v2=[]), NOW))
        many = [(*RULES[0][:-1], 100)] * 100
        self.assertTrue(views.schedules(database(ui_rule_page_v2=lambda page: many[6 * page - 6:min(6 * page, 100)]), NOW)["more"])

    def test_yesterday(self):
        self.same("yesterday", views.yesterday(database(), NOW))
        self.same("yesterday.empty", views.yesterday(database(yesterday=[]), NOW))
        data = views.yesterday(database(yesterday=[("Yoga", NOW, ["sent"])] * 16), NOW)
        self.assertEqual((len(data["appointments"]), data["more"]), (15, True))

    def test_dashboard(self):
        self.same("dashboard", views.dashboard(database(), NOW))
        off = database({}, reflection_status=[(None, [], 0, 0)])
        self.same("dashboard.parts-off", views.dashboard(off, NOW))
        self.assertFalse({"routines", "bills", "load"} & set(off.conn.asked), "a part that is off is not read")
        nothing = dict(calendar=[], load=[([],)], routines=[], bills=[], bill_dues=[], reflection_status=[(None, [], 0, 0)])
        self.same("dashboard.empty", views.dashboard(database(**nothing), NOW))

    def test_dashboard_without_panchang(self):
        with patch.object(reader, "calendar", reader.Calendar(lambda asked: 1 / 0)):
            self.same("dashboard.no-panchang", views.dashboard(database(), NOW))

    def test_dashboard_shows_last_week_on_monday_only(self):
        for moment, week in ((datetime(2027, 2, 8, 0, 0, tzinfo=IST), "2027-02-01"), (datetime(2027, 2, 7, 23, 59, tzinfo=IST), "2027-02-01"),
                             (datetime(2027, 2, 9, 0, 0, tzinfo=IST), "2027-02-08")):
            for settings in (ON, {}):
                with patch.object(views, "sky", lambda *args, **wait: dict(month=None)):
                    self.assertEqual(views.dashboard(database(settings), moment)["routines"]["week_start"], week)

    def test_panchang(self):
        for name in ("panchang-day", "panchang-day.festival", "panchang-day.two-changes", "panchang-day.uncertain"):
            self.same(name, views.panchang_day(None, NOW, date.fromisoformat(fixture(name)["date"])))
        self.same("panchang-day", views.panchang_day(None, NOW))
        self.same("panchang-month", views.panchang_month(None, NOW, date(2027, 3, 1)))
        self.same("panchang-month.uncertain", views.panchang_month(None, NOW))

    def test_festivals(self):
        self.same("festivals", views.festivals(None, NOW))
        self.same("festivals.year", views.festivals(None, NOW, 2026))
        self.same("festivals.unknown-year", views.festivals(None, NOW, 2029))

    def test_learning(self):
        self.same("learning", views.learning(database(), NOW))
        self.same("learning.empty", views.learning(database(load=[([],)]), NOW))
        self.same("learning.off", views.learning(database({}), NOW))
        asked = []
        self.same("learning-goal", views.learning_goal(database(history=lambda *args: asked.append(args) or [(HISTORY,)]), NOW, uid(41)))
        self.assertEqual(asked, [(uid(41), 30)])
        self.same("learning-goal.off", views.learning_goal(database({}), NOW, uid(41)))
        for unknown in (uid(40), uid(44)):              # archived goals are left out everywhere
            self.assertIsNone(views.learning_goal(database(), NOW, unknown))

    def test_routines(self):
        self.same("routines", views.routines(database(), NOW))
        self.same("routines.off", views.routines(database({}), NOW))
        self.same("routines.empty", views.routines(database(routines=[], routine_days=[]), NOW))
        self.same("routine", views.routine(database(), NOW, uid(21)))
        self.assertIsNone(views.routine(database(routine_steps=[]), NOW, uid(20)))
        self.assertEqual(views.routine(database({}), NOW, uid(21)), dict(enabled=False, weeks=[], steps=[]))

    def test_bills(self):
        self.same("bills", views.bills(database(), NOW))
        last = fixture("bills.last-year")["paid"]
        totals = lambda year: TOTALS if year == 2027 else [(UUID(i["bill_id"]), i["name"], i["payments"], i["amount_paise"]) for i in last["items"]]
        self.same("bills.last-year", views.bills(database(bill_totals=totals), NOW, 2026))
        self.same("bills.empty", views.bills(database(bills=[], bill_dues=[], bill_totals=[]), NOW))
        self.same("bills.off", views.bills(database({}), NOW))

    def test_the_year_ends_at_midnight_in_india(self):
        asked = []
        for moment in (datetime(2027, 12, 31, 18, 29, tzinfo=timezone.utc), datetime(2027, 12, 31, 18, 30, tzinfo=timezone.utc)):
            views.bills(database(bill_totals=lambda year: asked.append(year) or []), moment)
        self.assertEqual(asked, [2027, 2028])

    def test_reflection_and_settings(self):
        self.same("reflection", views.reflection(database(), NOW))
        self.same("reflection.empty", views.reflection(database(reflection_status=[(None, [], 0, 0)]), NOW))
        self.same("settings", views.settings(database(SETTINGS), NOW))
        self.same("settings.defaults", views.settings(database({}, reflection_status=[(None, [], 0, 0)]), NOW))
        self.assertEqual(views.settings(database({"reminder_offsets": []}), NOW)["reminders_before"], [])

    def test_health_says_whether_telegram_works(self):
        seen = dict(to_regprocedure=[(True,)], app_telegram_state=[("refused", 409, utc("2027-02-09T07:00+05:30"))])
        self.assertEqual(views.health(database(**seen), NOW)["bot"]["telegram"], dict(state="refused", code=409, since="2027-02-09T07:00:00+05:30"))
        seen["health"] = [(True, False, False, 0, 1, 0, 0)]                       # the bot is off: what it knew last says nothing
        self.assertIsNone(views.health(database(**seen), NOW)["bot"]["telegram"])

    def test_schedules_carry_the_fields_of_the_form(self):
        """From e0050 on: `repeat` as the app sends it, and everything about a paused one."""
        facts = dict(id=str(uid(9)), revision=2, state="paused", title="Swimming", frequency="weekly", starts="2027-02-02", time="18:30", offsets=[15], duration=45, gregorian=None,
                     is_lunar=False, lunar=None, changed=[dict(kind="moved", starts="2027-02-17T13:00:00+00:00", back_to="2027-02-16T13:00:00+00:00")])
        found, = views.schedules(database(to_regprocedure=[(True,)], app_rules=lambda rule: [(facts,)]), NOW, "paused")["schedules"]
        self.assertEqual(found, dict(id=str(uid(9)), revision=2, title="Swimming", state="paused", kind="weekly", repeat_text="Every Tuesday at 6:30 PM", first_day="2027-02-02", time="18:30",
                                     duration_minutes=45, reminders_before=[15], next=None, repeat={"kind": "weekly", "weekdays": [2], "from": "2027-02-02"},
                                     changed=[dict(kind="moved", starts="2027-02-17T18:30:00+05:30", back_to="2027-02-16T18:30:00+05:30")]))
        facts.update(state="active", changed=[dict(kind="moved", starts="2027-02-17T13:00:00+00:00", back_to="2027-02-16T13:00:00+00:00"),
                                              dict(kind="skipped", starts="2027-02-23T13:00:00+00:00", back_to="2027-02-23T13:00:00+00:00")])
        row = (uid(9), 2, "Swimming", "weekly", date(2027, 2, 2), time(18, 30), [15], utc("2027-02-17T18:30+05:30"), 45)
        self.same("schedules.changed", views.schedules(database(to_regprocedure=[(True,)], app_rules=lambda rule: [(facts,)], ui_rule_page_v2=lambda page: [row] if page == 1 else []), NOW))

    def test_health(self):
        facts = dict(maintenance=utc("2027-02-09T03:31+05:30"), check=utc("2027-02-07T03:40+05:30"), passed=utc("2027-02-07T03:40+05:30"),
                     copy=dict(at=utc("2027-02-09T03:45+05:30"), passed=utc("2027-02-09T03:45+05:30")), approval_end=utc("2027-03-10T12:00+05:30"))
        yoga, late = utc("2027-02-03T07:30+05:30"), utc("2027-02-06T07:30+05:30")
        trouble = dict(health=[(True, False, False, 1, 5, 3, 900)], unconfirmed_daily_notices=[(1,)], ui_projection_conflicts=[(1,)],
                       recent_trouble=[("held", "Yoga", yoga), ("held", "Yoga", yoga), ("reply", None, yoga), ("late", "Yoga", late), ("reply", None, late)])
        with tempfile.TemporaryDirectory() as folder, patch.object(reader, "FOLDER", Path(folder)), patch.dict(os.environ, DINCHARYA_API_RELEASE="test-0123456789ab"):
            self.same("health.no-database", views.health(None, NOW, "unavailable"))
            write = lambda facts: (Path(folder) / "host-status.json").write_text(json.dumps(facts, default=lambda value: value.timestamp()))
            write(facts)
            self.same("health", views.health(database(), NOW))
            write({**facts, "passed": utc("2027-01-31T03:40+05:30"), "copy": None, "approval_end": utc("2027-02-12T12:00+05:30")})
            self.same("health.trouble", views.health(database(**trouble), NOW))
            many = [("late", f"Walk {n}", late + timedelta(minutes=n)) for n in range(25)]
            found = views.health(database(recent_trouble=many), NOW)["reminders"]
            self.assertEqual((found["missed_7d"], len(found["events"]), found["events"][-1]["title"]), (25, 20, "Walk 24"))

    def test_no_web_framework(self):
        """B3 owns HTTP. The views also load where FastAPI is missing."""
        code = "import sys; sys.modules['fastapi'] = sys.modules['starlette'] = None; import dincharya.api.views, dincharya.api.asking"
        subprocess.run([sys.executable, "-B", "-c", code], cwd=ROOT, check=True, timeout=60)


class Calculations(unittest.TestCase):
    def test_kept_shared_and_tried_again(self):
        asked = []

        def values(name):
            asked.append(name)
            if len(asked) == 1:
                raise RuntimeError
            return dict(day=name)
        sky = reader.Calendar(values)
        self.addCleanup(sky.worker.shutdown)
        with self.assertRaises(reader.CalendarUnavailable):
            sky.values("2027-02-09")
        self.assertEqual([sky.values("2027-02-09"), sky.values("2027-02-09")], [dict(day="2027-02-09")] * 2)
        self.assertEqual(asked, ["2027-02-09"] * 2, "a failure is tried again, a result is kept")
        for n in range(reader.KEPT):
            sky.values(f"2028-{n}")
        self.assertEqual(len(sky.jobs), reader.KEPT)

    def test_waiting_ends_and_the_result_is_there_later(self):
        from threading import Event
        go = Event()
        sky = reader.Calendar(lambda asked: go.wait(5) and dict(day=1))
        self.addCleanup(sky.worker.shutdown)
        with self.assertRaises(reader.CalendarUnavailable):
            sky.values("2027-02-09", wait=0.01)
        go.set()
        self.assertEqual(sky.values("2027-02-09"), dict(day=1))


class Connecting(unittest.TestCase):
    def test_not_ready(self):
        @contextmanager
        def given(*answers, **settings):
            rows = iter(answers)
            yield type("Conn", (), dict(execute=lambda self, statement, args=(): type("Cursor", (), dict(fetchone=lambda self: next(rows)))()))()
        with tempfile.TemporaryDirectory() as folder, patch.object(reader, "FOLDER", Path(folder)):
            with self.assertRaises(reader.NotReady), reader.connect():
                pass
            (Path(folder) / "db.key").write_text("invented\n")
            for answers in (((False,),), ((True,), None)):
                with patch.object(reader.psycopg, "connect", lambda **settings: given(*answers)), self.assertRaises(reader.NotReady), reader.connect():
                    pass
            with patch.object(reader.psycopg, "connect", lambda **settings: given((True,), (101, 102))), reader.connect() as source:
                self.assertEqual((source.owner, source.bot, source.conn.read_only), (101, 102, True))


if __name__ == "__main__":
    unittest.main()
