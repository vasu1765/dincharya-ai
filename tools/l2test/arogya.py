"""Routines through the real worker and a disposable database, and every rule of the count (section 2 of docs/engineering/M7-AROGYA.md).
Invented data only. Run: scripts/l2test.py --suite arogya. The clock is never changed: events are moved to earlier dates in the database."""
from contextlib import contextmanager
from datetime import datetime, time, timedelta
import json
import subprocess
import sys
from types import SimpleNamespace

from dincharya.arogya import OFF, Arogya

from . import study
from .cases import IST, approve, buttons, check, confirmation, press, say, texts, unsettled
from .companion import make, mornings, next_day, pressed, remind, setting
from .pg import REPO
from .ux import ask, one, tag, tap


def today():
    return datetime.now(IST).date()


def switch(env, on=True):
    if env.shared.get("arogya") == on:
        return
    before, after = ("off", "on") if on else ("on", "off")
    entry = ask(env, f"/settings arogya {after}", f"Routines: {before} → {after}. Existing schedules and reminders stay as they are.")
    got = press(env, *study.button(entry, "pref/yes/"))
    check(any(t.startswith("Settings approved and saved.\n") for t in texts(got)), f"{texts(got)}")
    env.shared["arogya"] = on


def track(env, name, goal, *expect):
    """Save a routine through its preview."""
    entry = ask(env, f"Track {name}, {goal} times a week", f"Routine: {name} · goal {goal} day{'s' * (goal != 1)} a week.", *expect)
    one(tap(env, entry, "Save"))


def key(env, name):
    return env.q("SELECT id FROM beta.routine WHERE name=%s", (name,))[0][0]


def events(env, rule):
    return [row[0] for row in env.q("SELECT id FROM beta.occurrence WHERE rule=%s ORDER BY starts", (rule,))]


def put(env, event, day, clock):
    """Move one event, which then has a second of its own: two enabled ones cannot start together."""
    env.shared["second"] = env.shared.get("second", 0) % 59 + 1
    move(env, "id", event, datetime.combine(day, clock, IST) + timedelta(seconds=env.shared["second"]))


def move(env, column, value, start):
    """Give one event another start. The database refuses this to everyone but its administrator without triggers."""
    env.admin.execute("SET session_replication_role=replica")
    try:
        env.admin.execute(f"UPDATE beta.occurrence SET starts=%s WHERE {column}=%s", (start, value))
    finally:
        env.admin.execute("RESET session_replication_role")


@contextmanager
def gateway(env):
    """The database as the bot sees it, while the bot is stopped. Yields (sql, days, week): a function call, the counted days of a
    routine between two dates as {day: (planned, marked, minutes)}, and the text of /arogya at a chosen time."""
    env.stop_worker()
    with env.pg.connect() as conn:
        who = conn.execute("SELECT recipient,bot FROM beta.authority").fetchone()
        conn.execute("SET SESSION AUTHORIZATION personal_gateway")
        conn.execute("SELECT beta.acquire()")

        def sql(call, *args):
            return conn.execute(f"SELECT * FROM beta.{call}({','.join(['%s'] * (len(args) + 2))})", (*who, *args)).fetchall()

        def days(routine, first, last):
            return {row[1]: row[2:] for row in sql("routine_days", first, last) if row[0] == routine}

        yield sql, days, lambda now, only=None: Arogya(SimpleNamespace(conn=conn, owner=who[0], bot=who[1])).week(now, only)
    env.restart(kill=False)


def deliver(env, event, minutes=0):
    """The message number of one reminder that is stored as sent, so that its buttons can be pressed."""
    env.shared["message"] = number = env.shared.get("message", 7_000_000) + 1
    row = env.q("UPDATE beta.slot SET state='sent',chat=(SELECT recipient FROM beta.authority),message=%s WHERE occurrence=%s AND minutes=%s RETURNING id",
                (number, event, minutes))
    check(len(row) == 1, f"no reminder {minutes} minutes before event {event}")
    return number


# -- through Telegram ------------------------------------------------------------------------------------------------
def off_and_on(env):
    """Off: only /arogya answers. Switching routines and learning on and off leaves the other one alone."""
    t = tag()
    ask(env, "/arogya", OFF)
    check("arogya" not in ask(env, "/help")["body"]["text"], "/help names it while it is off")
    before = env.q("SELECT count(*) FROM beta.proposal")
    for text in (f"Track {t}, 5 times a week", f"did {t} 40 minutes"):
        check(not any(b["callback_data"].startswith(("ar/", "ask/")) for b in buttons(one(say(env, text)))), f"{text!r} was read")
    switch(env)
    ask(env, "/help", "/arogya shows your week.")
    ask(env, "/arogya", "You have no routines yet.")
    press(env, *study.button(ask(env, "/settings study on, quiz 3", "Learning settings · on"), "pref/yes/"))
    env.shared["study"] = True
    domains = "SELECT settings->'enabled_domains' FROM beta.preference_revision ORDER BY revision DESC LIMIT 1"
    check(env.q(domains) == [(["adhyayan", "arogya"],)], f"{env.q(domains)}")
    switch(env, False)
    check(env.q(domains) == [(["adhyayan"],)], f"{env.q(domains)}")
    ask(env, "/arogya", OFF)
    switch(env)
    ask(env, "/settings arogya on", "Routines are already on.")
    check(env.q("SELECT count(*) FROM beta.proposal") == before and unsettled(env) == 0, "a schedule was drafted")


def journey(env):
    """Track, Done on the reminder, a typed record, Undo after a restart and twice. The preview that is open stays."""
    switch(env)
    title, pid = make(env, "Yoga", 6)
    entry = ask(env, f"Track {title}", "On how many days a week?")
    entry = one(tap(env, entry, "5"))
    check(f"Routine: {title} · goal 5 days a week. Done on this reminder counts: {title} · " in entry["body"]["text"], f"{entry['body']['text']!r}")
    check(not env.q("SELECT 1 FROM beta.routine WHERE name=%s", (title,)), "saved before the answer")
    check(texts(tap(env, entry, "Save")) == ["Saved. /arogya shows your week."], "not saved")
    ask(env, "/arogya", f"{title}: 0 of 5 days")
    pressed(env, remind(env, title, pid), "Done", "Done.")
    ask(env, "/arogya", f"{title}: 0 of 5 days")                                       # the event is tomorrow
    put(env, events(env, pid)[0], today(), time(0, 0))
    ask(env, "/arogya", f"{title}: 1 of 5 days")
    ask(env, f"How often did I do {title} this week?", f"{title}: 1 of 5 days")
    preview = one(say(env, f"Schedule Tea {tag()} tomorrow at 3:07 AM; none"))
    saved = ask(env, f"did {title} 40 minutes", f"Saved: {title} · today · 40 min.")
    ask(env, "/arogya", f"{title}: 1 of 5 days · 40 min reported")
    env.restart(kill=True)
    data = buttons(saved)[0]["callback_data"]
    for _ in range(2):
        got = press(env, saved["result"]["message_id"], data)
        check(got[0]["method"] == "answerCallbackQuery" and got[0]["body"]["text"] == "Removed.", f"{[e['body'] for e in got]}")
        now = env.api.messages[saved["result"]["message_id"]]
        check(now["text"] == f"Removed: {title} · today · 40 min." and not now["reply_markup"]["inline_keyboard"], f"{now}")
    check(f"{title}: 1 of 5 days\n" in ask(env, "/arogya")["body"]["text"] + "\n", "Undo removed the Done")
    press(env, *confirmation([preview]))
    ask(env, f"kal {title} ho gaya", f"Saved: {title} · yesterday.")
    ask(env, f"Stop tracking {title}", f"{title} is no longer tracked. Its records and schedule stay.")
    check(env.q("SELECT state FROM beta.proposal WHERE id=%s", (pid,)) == [("active",)], "the schedule ended")
    check(env.q("SELECT count(*) FROM beta.routine_record r JOIN beta.routine x ON x.id=r.routine WHERE x.name=%s", (title,)) == [(2,)], "records")
    track(env, title, 3)
    check(unsettled(env) == 0, "a reply was left unsettled")


def record_crash(env):
    """The worker dies after the record is stored, before its answer. Telegram delivers the message again: one record."""
    switch(env)
    name = f"Walk {tag()}"
    track(env, name, 4, f"No schedule is called {name.casefold()}. Only what you tell me counts.")
    env.api.add_fault("deliver-kill", contains=f"Saved: {name}")
    env.api.user_send(f"did {name} 20 minutes")
    env.proc.wait(20)
    env.restart(kill=False)
    ask(env, "/arogya", f"{name}: 1 of 4 days · 20 min reported")


def morning(env):
    """The line stands in the morning message. Without rights on the function the message comes without it."""
    switch(env)
    name = f"Swim {tag()}"
    track(env, name, 2)
    ask(env, f"did {name}", "Saved: ")
    env.admin.execute("UPDATE beta.routine SET created=now()-interval '14 days' WHERE name=%s", (name,))
    env.admin.execute("UPDATE beta.slot SET due=due+interval '1 hour' WHERE state='pending' AND due<now()+interval '30 minutes'")
    mark = setting(env, "12:00 AM", "off → 12:00 AM")
    text = one(mornings(env, mark))["body"]["text"]
    monday = today().weekday() == 0
    check(f"\n\nRoutines {'last' if monday else 'this'} week: " in text and "\n\nSunrise: " in text and f"{name} {0 if monday else 1} of 2" in text, f"{text!r}")
    env.admin.execute("REVOKE EXECUTE ON FUNCTION beta.routine_days(bigint,bigint,date,date) FROM personal_gateway")
    try:
        mark = env.api.mark()
        next_day(env)
        check("Routines" not in one(mornings(env, mark))["body"]["text"], "the line came")
        ask(env, "/arogya", "That did not work.")
        ask(env, "/today", "Today, ")
    finally:
        env.admin.execute("GRANT EXECUTE ON FUNCTION beta.routine_days(bigint,bigint,date,date) TO personal_gateway")
    setting(env, "off", "→ off")
    ask(env, "/arogya", name)


def study_plan(env):
    """A study plan cannot belong to a routine: /progress counts it."""
    switch(env)
    goal = f"Topic {tag()}"
    gid = study.make(env, goal, "First")
    press(env, *study.plan(env, f"/plan {goal} Sun 4:25am 30 min for 3 sessions"))
    rule = study.active(env, gid)[0]
    title = env.q("SELECT title FROM beta.proposal WHERE id=%s", (rule,))[0][0]
    entry = ask(env, f"Track {goal}, 3 times a week", f"Done on this reminder counts: {title}" if goal in title else "Routine: ")
    if goal in title:
        check(texts(tap(env, entry, "Save")) == ["That is a study plan. /progress counts it."], "a study plan was linked")
    with gateway(env) as (sql, _, _):
        check(sql("save_routine", goal, 3, rule) == [("study",)] and not env.q("SELECT 1 FROM beta.routine WHERE name=%s", (goal,)), "saved")
    press(env, *study.plan(env, f"/plan cancel {goal}"))


# -- the count -------------------------------------------------------------------------------------------------------
def count(env):
    """Every rule of the count: midnight of Sunday, late, Later, advance and second reminders, replaced, moved, skipped, paused,
    cancelled, another epoch, a second schedule, typed records, a later link, a new goal."""
    switch(env)
    monday = today() - timedelta(days=today().weekday() + 21)
    day = lambda n: monday + timedelta(days=n)                      # 0 is the Monday of that week, -1 the Sunday before
    t = tag()
    rule = {}
    for n, name in enumerate(("Plain", "Second", "Edited", "Old", "Paused", "Ended")):
        rule[name], _ = approve(env, f"Schedule {name} {t} every day at 1:{10 + 7 * n} AM; {'30 minutes before, ' * (name == 'Plain')}at start")
    dates = lambda pid: [r[0].astimezone(IST) for r in env.q("SELECT starts FROM beta.occurrence WHERE rule=%s AND enabled ORDER BY starts", (pid,))]
    edited = dates(rule["Edited"])
    press(env, *study.plan(env, f"/skip-occurrence {rule['Edited']} {edited[2]:%Y-%m-%d %H:%M}", "once?"))
    press(env, *study.plan(env, f"/move-occurrence {rule['Edited']} {edited[3]:%Y-%m-%d %H:%M} {edited[3]:%Y-%m-%d} 02:41", "once?"))
    ask(env, f"Change Old {t}", "Send the new version in full")
    press(env, *confirmation(say(env, f"Replace with Schedule Old {t} every day at 2:17 AM; at start")))
    new, = (r[0] for r in env.q("SELECT id FROM beta.proposal WHERE title=%s AND state='active'", (f"Old {t}",)))
    press(env, *confirmation(say(env, f"Pause Paused {t}")))
    press(env, *confirmation(say(env, f"Cancel Ended {t}")))
    enabled = {name: dict(env.q("SELECT id,enabled FROM beta.occurrence WHERE rule=%s", (pid,))) for name, pid in {**rule, "New": new}.items()}
    ev = {name: events(env, pid) for name, pid in {**rule, "New": new}.items()}
    with gateway(env) as (sql, days, week):
        press_ = lambda event, choice="done", minutes=0: sql("press_reminder", deliver(env, event, minutes), choice)
        for name, pid in (("Plain", rule["Plain"]), ("Edited", rule["Edited"]), ("Old", new)):
            check(sql("save_routine", f"{name} {t}", 5, pid) == [("saved",)], f"{name} not saved")
        for name in ("Paused", "Ended"):
            check(sql("save_routine", f"{name} {t}", 5, rule[name]) == [("gone",)], f"{name} was linked")
            check(sql("save_routine", f"{name} {t}", 5, rule["Second"]) == [("saved",)], "Second not linked")
            # A link that was made before the schedule was paused or ended.
            env.admin.execute("UPDATE beta.routine_schedule SET rule=%s WHERE rule=%s", (rule[name], rule["Second"]))
        check(sql("save_routine", f"Plain {t}", 5, rule["Second"]) == [("saved",)] == sql("save_routine", f"Plain {t}", 5, rule["Second"]), "second schedule")
        env.admin.execute("UPDATE beta.routine_schedule SET rule=%s WHERE rule=%s", (rule["Old"], new))          # linked before it was replaced
        check(sql("save_routine", f"Other {t}", 5, new) == [("taken",)], "a schedule in two routines")
        ids = {name: key(env, f"{name} {t}") for name in ("Plain", "Edited", "Old", "Paused", "Ended")}

        # Midnight, late and advance presses, two schedules on one day. The link is from Tuesday: earlier days are not planned but count.
        for n, event in enumerate(ev["Plain"][:7]):
            put(env, event, day(n - 1), {0: time(23, 59), 1: time(0, 1)}.get(n, time(1, 10)))
        put(env, ev["Second"][0], day(2), time(20, 0))
        env.admin.execute("UPDATE beta.routine_schedule SET linked=%s WHERE routine=%s", (datetime.combine(day(1), time(12), IST), ids["Plain"]))
        press_(ev["Plain"][0])                                          # Sunday 23:59, pressed weeks later
        press_(ev["Plain"][1])                                          # Monday 00:01
        check((days(ids["Plain"], day(-7), day(-1)), days(ids["Plain"], day(0), day(0))) == ({day(-1): (False, True, None)}, {day(0): (False, True, None)}),
              f"midnight {days(ids['Plain'], day(-7), day(6))}")
        press_(ev["Plain"][3], minutes=30)                              # Wednesday: an advance reminder, the start, and the evening schedule
        press_(ev["Plain"][3])
        press_(ev["Second"][0])
        later = deliver(env, ev["Plain"][4])                            # Thursday: Later, then Done on the message that came again
        sql("press_reminder", later, "10")
        env.admin.execute("UPDATE beta.daily_notice SET started_at=now(),message=%s WHERE source_message=%s", (later + 500_000, later))
        check(not days(ids["Plain"], day(3), day(3))[day(3)][1], "Later alone counts")
        sql("press_reminder", later + 500_000, "done")
        got = days(ids["Plain"], day(0), day(6))
        check(got == {day(0): (False, True, None), day(1): (True, False, None), day(2): (True, True, None), day(3): (True, True, None),
                      day(4): (True, False, None), day(5): (True, False, None)}, f"week {got}")

        # Typed records: with a Done on one day, two on one day, the same update twice, Undo twice, another day.
        first, = sql("record_routine", 9_000_001, ids["Plain"], day(2), 40)
        check(sql("record_routine", 9_000_001, ids["Plain"], day(3), 50) == [first], "one update made two records")
        sql("record_routine", 9_000_002, ids["Plain"], day(1), 20)
        sql("record_routine", 9_000_003, ids["Plain"], day(1), 70)
        sql("record_routine", 9_000_004, ids["Plain"], day(6), None)
        got = days(ids["Plain"], day(0), day(6))
        check((got[day(2)], got[day(1)], got[day(6)]) == ((True, True, 40), (True, True, 90), (False, True, None)), f"records {got}")
        at = datetime.combine(day(9), time(12), IST)                    # Wednesday of the week after
        text = week(at, ids["Plain"])
        check(text.endswith(f"Plain {t}: 5 of 5 days · 2 h 10 min reported\nNot marked: Fri, Sat"), f"{text!r}")
        check(sql("undo_routine_record", *first) == sql("undo_routine_record", *first) == [(f"Plain {t}", day(2), 40)], "Undo")
        check(days(ids["Plain"], day(2), day(2)) == {day(2): (True, True, None)}, "Undo took the Done away")
        check(sql("undo_routine_record", ids["Plain"]) == [], "Undo of something unknown")

        # Skipped, moved, replaced, paused, cancelled: which days are planned, and that marked ones stay.
        def lay(name):
            for n, event in enumerate(ev[name][:6]):
                put(env, event, day(n), time(3, 0))
            return [enabled[name][event] for event in ev[name][:6]]
        env.admin.execute("UPDATE beta.routine_schedule SET linked=%s WHERE routine<>%s", (datetime.combine(day(-7), time(12), IST), ids["Plain"]))
        shown = lay("Edited")                                           # the skipped one, and the old and the new place of the moved one
        check(shown.count(False) == 2, f"{shown}")
        put(env, ev["Edited"][[n for n in range(6) if shown[n]][-1]], day(9), time(3, 0))            # moved to the next week
        press_(ev["Edited"][[n for n in range(6) if shown[n]][-1]])
        planned = [d for d, row in days(ids["Edited"], day(0), day(6)).items() if row[0]]
        check(planned == [day(n) for n in range(6) if shown[n]][:-1], f"skipped or moved {planned} {shown}")
        check(days(ids["Edited"], day(7), day(13)) == {day(9): (True, True, None)}, "the moved date")
        lay("Old"), lay("New")
        press_(ev["Old"][0])
        press_(ev["New"][1])
        got = days(ids["Old"], day(0), day(6))
        check([d for d, row in got.items() if row[1]] == [day(0), day(1)], f"replaced {got}")
        for name in ("Paused", "Ended"):
            lay(name)
            press_(ev[name][0])
            check({d: row[:2] for d, row in days(ids[name], day(0), day(6)).items()} == {day(n): (False, n == 0) for n in range(6)}, f"{name}")

        # Another epoch, as after a restore; a new goal; stopped and started again.
        env.admin.execute("UPDATE beta.daily_notice SET epoch=gen_random_uuid()")
        env.admin.execute("UPDATE beta.proposal SET epoch=gen_random_uuid() WHERE id=%s", (rule["Ended"],))
        check(days(ids["Plain"], day(0), day(0))[day(0)][1] and days(ids["Ended"], day(0), day(0))[day(0)][1], "a restore lost the days")
        env.admin.execute("UPDATE beta.daily_notice SET epoch=(SELECT epoch FROM beta.authority)")
        sql("save_routine", f"plain {t}", 7, None)
        check(f"Plain {t}: 5 of 7 days" in week(at, ids["Plain"]), "the new goal")
        check(sql("stop_routine", ids["Plain"]) == [(True,)] and days(ids["Plain"], day(0), day(6)) == {}, "stopped")
        check(sql("record_routine", 9_000_005, ids["Plain"], day(1), 5) == [(None,)], "a record of a stopped routine")
        check(sql("save_routine", f"Plain {t}", 5, None) == [("saved",)], "started again")
        got = days(ids["Plain"], day(0), day(6))
        check(got[day(2)][:2] == (False, True) and not any(row[0] for row in got.values()), f"linked anew {got}")
        for n in range(10 - len(sql("routines"))):
            sql("save_routine", f"More {n} {t}", 1, None)
        check(sql("save_routine", f"Eleventh {t}", 1, None) == [("full",)], "more than ten")
        for row in sql("routines"):
            sql("stop_routine", row[0])


def grants(env):
    """The bot has only the functions, the backup role only reads, and the export holds every routine, link, record and Done."""
    switch(env)
    title, pid = make(env, "Stretch", 4)
    track(env, title, 2)
    ask(env, f"did {title} 15 minutes", "Saved: ")
    pressed(env, remind(env, title, pid), "Done", "Done.")
    for table in ("routine", "routine_schedule", "routine_record"):
        rights = env.q("SELECT r,p FROM unnest(ARRAY['personal_gateway','personal_worker','personal_backup']) r,"
                       "unnest(ARRAY['SELECT','INSERT','UPDATE','DELETE']) p WHERE has_table_privilege(r,%s,p)", (f"beta.{table}",))
        check(rights == [("personal_backup", "SELECT")], f"{table}: {rights}")
    able = env.q("SELECT p.proname FROM pg_proc p WHERE p.pronamespace='beta'::regnamespace AND (p.proname LIKE '%%routine%%' OR p.proname='rule_versions') "
                 "AND (has_function_privilege('personal_worker',p.oid,'EXECUTE') OR p.proacl IS NULL)", ())
    check(able == [], f"open functions {able}")
    env.admin.execute("ALTER ROLE personal_backup LOGIN")       # as provisioned on the laptop
    folder = env.run_dir / "routines-export"
    run = subprocess.run([sys.executable, "-B", str(REPO / "scripts/personal-export.py"), str(folder), env.pg.name], capture_output=True, text=True, timeout=120)
    check(run.returncode == 0 and "Every count equals the database" in run.stdout, run.stdout + run.stderr[-500:])
    got = {name: json.loads((folder / f"{name}.json").read_text()) for name in ("routines", "routine-schedules", "routine-records", "done-marks")}
    check([(r["days_a_week"], r["state"]) for r in got["routines"] if r["name"] == title] == [(2, "active")], f"{got['routines']}")
    check([r["schedule"] for r in got["routine-schedules"] if r["name"] == title] == [str(pid)], f"{got['routine-schedules']}")
    check([(r["day"], r["minutes"], r["state"]) for r in got["routine-records"] if r["name"] == title] == [(today().isoformat(), 15, "counts")], f"{got['routine-records']}")
    check(len([r for r in got["done-marks"] if r["title"] == title]) == 1, f"{got['done-marks']}")
    violations = env.q("SELECT kind,reason FROM e0034_restore.violations('beta')")
    check(violations == [], f"restore check {violations}")


CASES = [("AR-OFF-ON", off_and_on), ("AR-JOURNEY", journey), ("AR-RECORD-CRASH", record_crash), ("AR-MORNING", morning), ("AR-STUDY-PLAN", study_plan),
         ("AR-GRANTS", grants), ("AR-COUNT", count)]
