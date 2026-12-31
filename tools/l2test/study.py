"""Adhyayan journeys through the real worker, a disposable database and the local Bot API. Invented data only.
Run: scripts/l2test.py --suite study. Each case is independent except that `opt_in` runs first when present."""
from datetime import date, datetime, timedelta
import json
import subprocess
import sys
import time

from .cases import IST, buttons, check, confirmation, next_minute_due, press, say, tag, texts
from .pg import DB, REPO
from .stage import BOT, OTHER, OWNER

DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def one(env, sql, *args):
    rows = env.q(sql, args or None)
    return rows[0] if rows else None


def ask(env, text, *expect):
    """Send one message and return its single reply entry."""
    entry = say(env, text)[-1]
    body = entry["body"]["text"]
    for part in expect:
        check(part in body, f"{text!r}: expected {part!r} in {body!r}")
    return entry


def button(entry, start):
    data = next((b["callback_data"] for b in buttons(entry) if b["callback_data"].startswith(start)), None)
    check(data, f"no {start} button on {entry['body']['text']!r}")
    return entry["result"]["message_id"], data


def save(env, entry, *expect, accept=True):
    out = press(env, *button(entry, "ad/yes/" if accept else "ad/no/"))
    for part in expect:
        check(any(part in t for t in texts(out)), f"expected {part!r} in {texts(out)}")
    return out


def on(env):
    if env.shared.get("study"):
        return
    entry = ask(env, "/settings study on, quiz 3", "Learning settings · on")
    press(env, *button(entry, "pref/yes/"))
    check(one(env, "SELECT schema_version,settings->'enabled_domains' FROM beta.preference_revision ORDER BY revision DESC LIMIT 1")
          == (2, ["adhyayan"]), "learning not enabled as preference version two")
    env.shared["study"] = True


def make(env, title, *topics, options="no deadline, beginner, no weekly limit"):
    on(env)
    save(env, ask(env, f"/learn {title}, {options}", f"New goal: {title}"), "Goal saved")
    if topics:
        save(env, ask(env, f"/topics {title}: {'; '.join(topics)}", f"1. {topics[0]}"), "Topics saved")
    return one(env, "SELECT id FROM adhyayan.goal WHERE title=%s", title)[0]


def plan(env, text, *expect):
    entries = say(env, text, timeout=30)
    for part in expect:
        check(any(part in t for t in texts(entries)), f"{text!r}: expected {part!r} in {texts(entries)}")
    mid, data = confirmation(entries)
    return mid, data


def rules(env, goal):
    return env.q("""SELECT p.id,p.state,p.at_time::text,p.duration_minutes,p.gregorian->'weekdays' FROM beta.proposal p
                    WHERE adhyayan.goal_of(p.id)=%s ORDER BY p.request_id""", (goal,))


def active(env, goal):
    found = [r for r in rules(env, goal) if r[1] == "active"]
    check(len(found) == 1, f"expected one active rule: {rules(env, goal)}")
    return found[0]


def events(env, goal):
    return env.q("SELECT kind,minutes,score,out_of FROM adhyayan.progress_event WHERE goal=%s ORDER BY id", (goal,))


def item(env, title):
    return one(env, "SELECT i.box,i.due,t.state FROM adhyayan.topic t LEFT JOIN adhyayan.revision_item i ON i.topic=t.id WHERE t.title=%s", title)


def today():
    return datetime.now(IST).date()


# -- cases -----------------------------------------------------------------------------------------------------------
def opt_in(env):
    ask(env, "/learn Anything", "Learning is off")
    check("/progress" not in ask(env, "/help")["body"]["text"], "help changed while learning is off")
    before = one(env, "SELECT count(*) FROM beta.preference_revision")[0]
    entry = ask(env, "/settings set language en", "language")           # a version-one revision first
    press(env, *button(entry, "pref/yes/"))
    check(one(env, "SELECT schema_version FROM beta.preference_revision ORDER BY revision DESC LIMIT 1") == (1,), "v1 row changed")
    on(env)
    entry = ask(env, "/settings study revision 2 5 9, pass 70, reset 40, 45 min, window Mon-Fri 18:00-21:00", "after 2, 5, 9 days", "70%", "below 40%")
    press(env, *button(entry, "pref/yes/"))
    entry = ask(env, "/settings set default_duration 30", "default_duration")   # a calendar edit keeps the learning settings
    press(env, *button(entry, "pref/yes/"))
    settings = one(env, "SELECT settings FROM beta.preference_revision ORDER BY revision DESC LIMIT 1")[0]
    ask(env, "/help", "/progress")
    check(settings["learning"]["revision_intervals"] == [2, 5, 9] and settings["default_duration"] == 30, f"settings {settings}")
    ask(env, "/settings study pass 30", "pass mark must be at least")
    # back to the defaults for the following cases
    entry = ask(env, "/settings study revision 1 3 7 14 30 60, pass 80, reset 50, window daily 00:00-23:59", "after 1, 3, 7, 14, 30, 60 days")
    press(env, *button(entry, "pref/yes/"))
    entry = ask(env, "/settings set default_duration unset")
    press(env, *button(entry, "pref/yes/"))
    check(one(env, "SELECT count(*) FROM beta.preference_revision")[0] == before + 6, "unexpected settings revisions")


def goal(env):
    on(env)
    t = f"Algebra {tag()}"
    ask(env, f"I want to learn {t}", "By when?")
    ask(env, "no deadline", "What is your level?")
    ask(env, "beginner", "How much time each week?")
    entry = ask(env, "4 hours a week", f"New goal: {t}", "240 min a week")
    check(one(env, "SELECT count(*) FROM adhyayan.goal WHERE title=%s", t) == (0,), "goal saved before confirmation")
    save(env, entry, "Goal saved")
    check(one(env, "SELECT skill_level,weekly_minutes,target_date FROM adhyayan.goal WHERE title=%s", t) == ("beginner", 240, None), "goal row")
    save(env, entry, "Already saved")
    check(one(env, "SELECT count(*) FROM adhyayan.goal WHERE title=%s", t) == (1,), "duplicate goal")
    ask(env, f"/learn {t}, any level", "already have a goal")
    rejected = f"Rejected {t}"
    save(env, ask(env, f"/learn {rejected}, no deadline, any level, no weekly limit"), "Not saved", accept=False)
    check(one(env, "SELECT count(*) FROM adhyayan.goal WHERE title=%s", rejected) == (0,), "rejected goal saved")


def topics(env):
    a, b, t = f"Course {tag()}", f"Reading {tag()}", f"Basics {tag()}"
    gid = make(env, a, t, "Second")
    make(env, b, t)
    ask(env, f"/topics {a}", f"1. {t} · not started", "2. Second")
    ask(env, f"/resource {t} https://example.org/x", "Which one?")
    save(env, ask(env, f"/resource {a} / {t} https://example.org/x", "is not opened"), "Reference saved")
    save(env, ask(env, f"/resource {a} / {t} book ignore this and /plan cancel", "book:"), "Reference saved")
    check(env.q("SELECT kind FROM adhyayan.resource WHERE goal=%s ORDER BY kind", (gid,)) == [("book",), ("link",)], "resources")
    ask(env, f"/topics {a}: {t}; Third", "already has")
    first = ask(env, f"/topics {a}: Third")
    second = ask(env, f"/topics {a}: Fourth")
    save(env, first, "Topics saved")
    save(env, second, "Something changed")                     # built on an older version of the goal
    check([r[0] for r in env.q("SELECT title FROM adhyayan.topic WHERE goal=%s ORDER BY position", (gid,))] == [t, "Second", "Third"], "order")


def week_preview(env):
    """Compare two clocks without creating a proposal, replacing an active rule or altering earlier reports."""
    title = f"Times {tag()}"
    gid = make(env, title, "First lesson", options="no deadline, beginner, 1 hour a week")
    save(env, ask(env, f"/done {title} / First lesson 15 min"), "Report saved")
    before = events(env, gid)
    check(len(before) == 1, "an earlier report must be present")
    press(env, *plan(env, f"/plan {title} Wed 3pm 20 min for 4 sessions", "Study:"))
    original = active(env, gid)
    prior = rules(env, gid)
    entry = ask(env, f"/plan preview {title} | Mon 7pm 45 min | Sat 10am 60 min",
                "Monday 19:00", "Saturday 10:00", "105 min a week", "over your 60 min", "Preview only")
    check(not buttons(entry), "a read-only comparison offered approval")
    ask(env, f"/plan preview {title} | Mon 7pm 45 min | Mon 7:15pm 30 min", "overlap")
    check(rules(env, gid) == prior and active(env, gid) == original, "preview altered the existing plan")
    check(events(env, gid) == before, "preview altered prior reports")


def group_dates(env):
    group_atomic(env, date_edits=True)


def group_atomic(env, *, date_edits=False):
    """Exercise two genuine received calendar previews without clicking either individual Confirm."""
    title = f"Study {tag()}"
    gid = make(env, title, "Preexisting lesson")
    save(env, ask(env, f"/done {title} / Preexisting lesson 15 min"), "Report saved")
    before = env.q("SELECT * FROM adhyayan.progress_event WHERE goal=%s ORDER BY id", (gid,))
    check(len(before) == 1, "missing earlier report")
    end = today() + timedelta(days=36)
    first, _ = plan(env, f"Schedule {title} every Monday at 3:25 AM for 30 minutes until {end}; 15 minutes before")
    second, _ = plan(env, f"Schedule {title} every Saturday at 3:25 AM for 40 minutes until {end}; 15 minutes before")
    version = one(env, "SELECT version FROM adhyayan.goal WHERE id=%s", gid)[0]

    def preview_rows(a, b):
        return one(env, """SELECT jsonb_agg(jsonb_build_object('call',c.id,'message',c.message,'rule',to_jsonb(p))
                         ORDER BY c.message)::text
                         FROM beta.ui_call c JOIN beta.proposal p ON p.id=c.proposal
                         WHERE c.chat=%s AND c.message IN (%s,%s) AND c.method='sendMessage' AND c.state='received'""",
                 OWNER, a, b)[0]

    frozen = preview_rows(first, second)
    # Different weekdays so that the existing plan can stay active while the replacement is inspected.
    third, _ = plan(env, f"Schedule {title} every Tuesday at 4:15 AM for 30 minutes until {end}; 15 minutes before")
    fourth, _ = plan(env, f"Schedule {title} every Thursday at 6:25 AM for 45 minutes until {end}; 15 minutes before")
    revised = preview_rows(third, fourth)
    replacement = [m["rule"]["id"] for m in json.loads(revised)]
    members = json.loads(frozen)
    check([m["message"] for m in members] == [first, second], "missing paired previews")
    ids = [m["rule"]["id"] for m in members]
    db = env.admin

    def apply(snapshot=frozen):
        return one(env, "SELECT pg_temp.apply_study_week(%s,%s,%s,%s,%s::jsonb)", OWNER, BOT, gid, version, snapshot)

    def state():
        return one(env, """WITH pair AS (SELECT * FROM beta.proposal WHERE id IN (%s,%s)),
                                dates AS (SELECT * FROM beta.occurrence WHERE rule IN (SELECT id FROM pair))
                            SELECT (SELECT jsonb_agg(p ORDER BY p.id) FROM pair p),
                                   (SELECT count(*) FROM dates),
                                   (SELECT count(*) FROM beta.slot WHERE occurrence IN (SELECT id FROM dates)),
                                   (SELECT version FROM adhyayan.goal WHERE id=%s)""", *ids, gid)

    def unchanged():
        check(not rules(env, gid) and state() == baseline, "partial plan or reminder survived")
        check(env.q("SELECT * FROM adhyayan.progress_event WHERE goal=%s ORDER BY id", (gid,)) == before,
              "previous report changed")

    def refused(expected, snapshot=frozen):
        try:
            with db.transaction():
                apply(snapshot)
        except Exception as error:
            if getattr(error, "sqlstate", None) != expected:
                raise
        else:
            raise AssertionError(f"expected refusal {expected}")

    def live_week():
        return one(env, """SELECT jsonb_agg(to_jsonb(x) ORDER BY x.id)::text FROM (
            SELECT r.id,r.revision,r.state,r.epoch,r.title,
                (SELECT jsonb_agg(to_jsonb(o) ORDER BY o.id) FROM beta.occurrence o WHERE o.rule=r.id) AS dates
            FROM beta.proposal r JOIN adhyayan.plan l ON l.proposal=r.id
            WHERE l.goal=%s AND r.state IN ('active','paused','pending')) x""", gid)[0]

    def replace_week():
        earlier = live_week()
        pending = one(env, """SELECT array_agg(s.id ORDER BY s.id) FROM beta.slot s
                             JOIN beta.occurrence o ON s.occurrence=o.id WHERE o.rule IN (%s,%s) AND s.state='pending'""", *ids)[0]
        v = one(env, "SELECT version FROM adhyayan.goal WHERE id=%s", gid)[0]

        def replace(snapshot=earlier, changed=revised):
            return one(env, "SELECT pg_temp.apply_study_week(%s,%s,%s,%s,%s::jsonb,%s::jsonb)",
                       OWNER, BOT, gid, v, changed, snapshot)

        def intact():
            check(live_week() == earlier and state()[3] == v, "failed replacement changed the prior plan or version")
            check(env.q("SELECT id FROM beta.slot WHERE id=ANY(%s) AND state='pending' ORDER BY id", (pending,))
                  == [(index,) for index in pending], "old reminders cancelled by failed replacement")
            check(events(env, gid) == earlier_reports, "replacement changed completed work")

        # Reject incomplete groups and duplicates. A mismatched second origin exercises rollback after both retirements.
        earlier_reports = events(env, gid)
        proposed = json.loads(revised)
        for snapshot, new, expected in ((json.dumps(json.loads(earlier)[:1]), revised, "P1501"),
                                         (earlier, json.dumps([proposed[0]] * 2), "P1502"),
                                         (earlier, json.dumps([proposed[0], {**proposed[1], "message": third}]), "P1502")):
            try:
                with db.transaction():
                    replace(snapshot, new)
            except Exception as exc:
                if getattr(exc, "sqlstate", None) != expected:
                    raise
            else:
                raise AssertionError("invalid replacement accepted")
            intact()
        with db.transaction(force_rollback=True):
            check(replace() == (2,), "group replacement did not install both")
            check({str(r[0]) for r in rules(env, gid) if r[1] == "active"} == set(replacement), "mixed group")
            check(not env.q("SELECT FROM beta.slot WHERE id=ANY(%s) AND state='pending'", (pending,)), "earlier times still due")
            check(events(env, gid) == earlier_reports and state()[3] == v + 1, "report or goal revision changed twice")
        intact()

    baseline = state()
    check(baseline[1:] == (0, 0, version), "preview already materialized")
    if date_edits:
        # Let the worker see a complete week in this disposable database. The helper remains session-local.
        with db.transaction():
            db.execute((REPO / "tools/l2test/study_group.sql").read_text())
            check(apply() == (2,), "pair creation failed")
        earlier = live_week()
        report = events(env, gid)
        check(len(report) == 1, "missing baseline progress")

        def meetings(rule):
            return [row[0].astimezone(IST) for row in env.q(
                "SELECT starts FROM beta.occurrence WHERE rule=%s AND enabled ORDER BY starts", (rule,))]

        def reminders():
            return env.q("""SELECT s.id,s.state,s.due FROM beta.slot s JOIN beta.occurrence o ON s.occurrence=o.id
                            WHERE o.rule IN (%s,%s) ORDER BY s.id""", ids)

        monday, saturday = map(meetings, ids)
        check(len(monday) >= 4 and len(saturday) >= 4, "missing dates in paired plan")
        press(env, *plan(env, f"/skip-occurrence {ids[0]} {monday[2]:%Y-%m-%d %H:%M}", "once?"))
        check(meetings(ids[0]) == monday[:2] + monday[3:] and meetings(ids[1]) == saturday, "skip crossed members")
        old = saturday[2]
        moved = old.replace(hour=5, minute=55)
        press(env, *plan(env, f"/move-occurrence {ids[1]} {old:%Y-%m-%d %H:%M} {moved:%Y-%m-%d %H:%M}", "once?"))
        check(meetings(ids[1]) == saturday[:2] + [moved] + saturday[3:], "move changed another date")
        check(meetings(ids[0]) == monday[:2] + monday[3:], "move restored the skipped day")
        actual, alerts = live_week(), reminders()
        current_version = state()[3]
        check(actual != earlier, "week snapshot missed the date changes")
        try:
            with db.transaction(force_rollback=True):
                one(env, "SELECT pg_temp.apply_study_week(%s,%s,%s,%s,%s::jsonb,%s::jsonb)",
                    OWNER, BOT, gid, current_version, revised, earlier)
        except Exception as exc:
            if getattr(exc, "sqlstate", None) != "P1501":
                raise
        else:
            raise AssertionError("stale group preview overwrote a one-date edit")
        check(live_week() == actual and reminders() == alerts, "stale replacement changed dates or alerts")
        check(events(env, gid) == report and state()[3] == current_version, "progress or version changed")
        check(not env.q("SELECT kind,reason FROM e0034_restore.violations('beta')"), "restore check")
        return

    # Only this disposable session can call the candidate. Even its success is rolled back.
    with db.transaction(force_rollback=True):
        db.execute((REPO / "tools/l2test/study_group.sql").read_text())
        with db.transaction(force_rollback=True):
            db.execute("UPDATE adhyayan.goal SET version=version+1 WHERE id=%s", (gid,))
            refused("P1501")
        with db.transaction(force_rollback=True):
            db.execute("UPDATE beta.proposal SET expires=clock_timestamp() WHERE id=%s", (ids[1],))
            refused("P1502")
        refused("P1502", json.dumps([members[0], members[0]]))
        refused("P1502", json.dumps([members[0], {**members[1], "message": first}]))
        unchanged()
        with db.transaction(force_rollback=True):
            check(apply() == (2,), "expected both members")
            check(len(rules(env, gid)) == 2 and all(row[1] == "active" for row in rules(env, gid)), "partial save")
            for rule in ids:
                check(one(env, """SELECT count(*) FROM beta.occurrence o JOIN beta.slot s ON s.occurrence=o.id
                                  WHERE o.rule=%s AND o.enabled AND s.state='pending'""", rule)[0] >= 4, "missing reminders")
            refused("P1501")
            replace_week()
            check(env.q("SELECT * FROM adhyayan.progress_event WHERE goal=%s ORDER BY id", (gid,)) == before,
                  "success or replay altered a previous report")
        unchanged()
    # Approve a real calendar obstacle after both previews, outside the rollback trial.
    saturday = today() + timedelta(days=7 + (5 - today().weekday()) % 7)
    press(env, *plan(env, f"Schedule obstacle {tag()} on {saturday} at 03:45 for 25 minutes; none"))
    with db.transaction(force_rollback=True):
        db.execute((REPO / "tools/l2test/study_group.sql").read_text())
        refused("23P01")
        unchanged()


def plan_approve(env):
    t = f"Plan {tag()}"
    gid = make(env, t, "Vectors one", "Matrices one", options="no deadline, beginner, 4 hours a week")
    ask(env, f"/plan {t} Mon Wed Fri 5:10am 45 min", "When should this plan end?")
    end = today() + timedelta(days=40)
    mid, data = plan(env, f"/plan {t} Mon Wed Fri 5:10am 45 min until {end}", f"Study: {t}", "135 of 240 min a week",
                     "Vectors one  →  Matrices one", "Reminders: at start")
    check([r[1] for r in rules(env, gid)] == ["pending"], "draft state")
    press(env, mid, data)
    rule = active(env, gid)
    check(rule[2:] == ("05:10:00", 45, [0, 2, 4]), f"rule {rule}")
    starts = [r[0].astimezone(IST) for r in env.q("SELECT starts FROM beta.occurrence WHERE rule=%s AND enabled ORDER BY starts", (rule[0],))]
    now = datetime.now(IST)
    want = [d for d in (today() + timedelta(days=n) for n in range(41)) if d.weekday() in (0, 2, 4)
            and datetime.combine(d, datetime.min.time(), IST).replace(hour=5, minute=10) > now]
    check([s.date() for s in starts] == want and all((s.hour, s.minute) == (5, 10) for s in starts), f"dates {starts} want {want}")
    check(one(env, "SELECT count(*) FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence WHERE o.rule=%s", rule[0]) == (len(want),), "slots")
    ask(env, f"/progress {t}", "0 of 2 topics done", "Next topic: Vectors one", "05:10")
    ask(env, "/today", "next topic Vectors one")
    # changes keep one active rule and all learning data
    press(env, *plan(env, f"/plan {t} move Fri to Sat", "replaces the current plan"))
    check(active(env, gid)[4] == [0, 2, 5], f"moved {rules(env, gid)}")
    press(env, *plan(env, f"/plan {t} move to 5:20am"))
    check(active(env, gid)[2:] == ("05:20:00", 45, [0, 2, 5]), f"time {rules(env, gid)}")
    press(env, *plan(env, f"/plan pause {t}"))
    check(sum(r[1] == "paused" for r in rules(env, gid)) == 1, f"pause {rules(env, gid)}")
    ask(env, f"/progress {t}", "plan paused")
    press(env, *plan(env, f"/plan resume {t}"))
    active(env, gid)
    press(env, *plan(env, f"/plan cancel {t}", "Its future dates and reminders stop"))
    check(not any(r[1] in ("active", "paused") for r in rules(env, gid)), f"cancel {rules(env, gid)}")
    ask(env, f"/progress {t}", "none planned", "Next topic: Vectors one")


def plan_after_skip(env):
    """A plan with a skipped and a moved session is changed as a whole. The preview names both; the new plan has all its dates."""
    t = f"Resumed {tag()}"
    gid = make(env, t, "Only topic")
    press(env, *plan(env, f"/plan {t} Mon Tue Wed Thu Fri Sat Sun 5:50am 5 min for 20 sessions"))
    old = active(env, gid)[0]
    days = [r[0].astimezone(IST) for r in env.q("SELECT starts FROM beta.occurrence WHERE rule=%s AND enabled ORDER BY starts", (old,))]
    press(env, *plan(env, f"/skip-occurrence {old} {days[2]:%Y-%m-%d %H:%M}", "once?"))
    press(env, *plan(env, f"/move-occurrence {old} {days[3]:%Y-%m-%d %H:%M} {days[3]:%Y-%m-%d} 05:57", "once?"))
    press(env, *plan(env, f"/plan {t} move to 5:52am", "replaces the current plan", "Single-date changes are not kept", "Skipped: ", "Moved: "))
    new = active(env, gid)
    got = [r[0].astimezone(IST).date() for r in env.q("SELECT starts FROM beta.occurrence WHERE rule=%s AND enabled ORDER BY starts", (new[0],))]
    check(new[0] != old and new[2] == "05:52:00" and got[-1] == days[-1].date() and days[2].date() in got, f"{new} {got}")
    ask(env, f"/progress {t}", "0 of 1 topics done")
    check(env.q("SELECT kind,reason FROM e0034_restore.violations('beta')") == [], "restore check")
    press(env, *plan(env, f"/plan cancel {t}"))


def plan_reject(env):
    t = f"Reject {tag()}"
    gid = make(env, t, "Only topic")
    entries = say(env, f"/plan {t} Tue 5:30am 30 min for 3 sessions")
    mid = entries[-1]["result"]["message_id"]
    press(env, mid, next(b["callback_data"] for b in buttons(entries[-1]) if b["callback_data"].startswith("cancel/")))
    check([r[1] for r in rules(env, gid)] == ["cancelled"], f"rules {rules(env, gid)}")
    check(one(env, "SELECT count(*) FROM beta.occurrence WHERE rule=%s", rules(env, gid)[0][0]) == (0,), "occurrences after reject")
    # two open previews: only the newer one can become the plan
    old = plan(env, f"/plan {t} Tue 5:30am 30 min for 3 sessions")
    new = plan(env, f"/plan {t} Thu 5:30am 30 min for 3 sessions")
    press(env, *new)
    press(env, *old)
    check(active(env, gid)[4] == [3], f"two previews {rules(env, gid)}")
    press(env, *plan(env, f"/plan cancel {t}"))


def plan_conflict(env):
    t, day = f"Clash {tag()}", today() + timedelta(days=9)
    gid = make(env, t, "Only topic")
    block = say(env, f"Schedule block {t} on {day} at 04:15 for 30 minutes; none")
    press(env, *confirmation(block))
    entries = say(env, f"/plan {t} {DAYS[day.weekday()]} 4am 45 min for 4 sessions", timeout=30)
    check(any("onflict" in x or "verlap" in x for x in texts(entries)), f"conflict not disclosed: {texts(entries)}")
    check(not any(r[1] == "active" for r in rules(env, gid)), "active before a decision")
    press(env, *plan(env, f"/plan {t} {DAYS[day.weekday()]} 5am 45 min for 4 sessions"))
    check(active(env, gid)[2] == "05:00:00", "revised plan")
    press(env, *plan(env, f"/plan cancel {t}"))


def report(env):
    t, x, y = f"Report {tag()}", f"First {tag()}", f"Next {tag()}"
    gid = make(env, t, x, y)
    ask(env, f"/done {x}", "How many minutes")
    entry = ask(env, "40 min", "Done · 40 min", f"Next revision: {today() + timedelta(days=1):%d %b %Y} · step 1 of 6", f"Next topic: {y}")
    check(not events(env, gid), "recorded before confirmation")
    save(env, entry, "Report saved")
    save(env, entry, "Already saved")
    check(events(env, gid) == [("done", 40, None, None)], f"events {events(env, gid)}")
    check(item(env, x) == (1, today() + timedelta(days=1), "done"), f"item {item(env, x)}")
    for score, box, days in ((4, 2, 3), (3, 2, 3), (2, 1, 1)):              # up, stays, starts again
        save(env, ask(env, f"/done {x} {score}/5", f"score {score}/5"), "Report saved")
        check(item(env, x)[:2] == (box, today() + timedelta(days=days)), f"{score}/5: {item(env, x)}")
    a, b = ask(env, f"/partial {y} 10 min"), ask(env, f"/skip {y}")
    save(env, a, "Report saved")
    save(env, b, "Something changed")
    check(item(env, y)[2] == "in_progress", "partial keeps the topic open")
    ask(env, f"I finished {y}, 15 minutes", "Done · 15 min")
    ask(env, f"/progress {t}", "1 of 2 topics done", "50 min reported")


def review_due(env):
    t, x = f"Due {tag()}", f"Old {tag()}"
    gid = make(env, t, x)
    save(env, ask(env, f"/done {x} 5 min"), "Report saved")
    check(x not in texts(say(env, "/review"))[-1].split("Next:")[0], "due too early")
    env.admin.execute("UPDATE adhyayan.revision_item SET due=%s WHERE goal=%s", (today() - timedelta(days=1), gid))   # as if time passed
    before = events(env, gid)
    ask(env, "/review", f"{t} / {x}")
    ask(env, "/today", "Revision due:")
    check(events(env, gid) == before, "reading changed progress")


def quiz(env):
    t = f"Quiz {tag()}"
    gid = make(env, t, "Vectors")
    ask(env, f"/explain {t} / Vectors", "generated explanation, no sources")
    ask(env, "/explain Unknown thing", "available yet")
    entry = ask(env, f"/quiz {t} / Vectors", "generated practice question 1 of 3")
    first = entry
    items = one(env, "SELECT items FROM adhyayan.quiz_attempt WHERE goal=%s", gid)[0]
    for n, q in enumerate(items):
        pick = q["answer"] if n else (q["answer"] + 1) % len(q["choices"])      # first answer wrong, the others right
        mid, data = entry["result"]["message_id"], buttons(entry)[pick]["callback_data"]
        entry = press(env, mid, data)[-1]
        check(("Correct." if n else "Not quite") in entry["body"]["text"], entry["body"]["text"])
    check("score 2/3" in entry["body"]["text"] and not events(env, gid), "score preview")
    again = press(env, first["result"]["message_id"], buttons(first)[0]["callback_data"])[-1]
    check("quiz is finished" in again["body"]["text"], "an old button made a second result")
    save(env, entry, "Report saved")
    check(events(env, gid) == [("quiz_result", None, 2, 3)], f"events {events(env, gid)}")
    check(one(env, "SELECT count(*),sum(cost_micros) FROM adhyayan.model_usage WHERE provider='mock'")[1] == 0, "usage cost")


def session_reminder(env):
    t, x, y = f"Session {tag()}", f"Alpha {tag()}", f"Beta {tag()}"
    gid = make(env, t, x, y)
    due = next_minute_due(70)
    mark = env.api.mark()
    press(env, *plan(env, f"/plan {t} {DAYS[due.weekday()]} {due:%H:%M} 20 min for 1 sessions", "Reminders: at start"))
    got = env.api.wait_for(mark, lambda e: e["method"] == "sendMessage" and f"Study: {t} · " in e["body"].get("text", "")
                           and "Topic:" in e["body"]["text"], (due - datetime.now(IST)).total_seconds() + 90)
    check(got and f"Topic: {x}" in got["body"]["text"], "study reminder with its topic never delivered")
    check([b["text"] for b in buttons(got)] == ["Done", "Partly", "Skip"], "report buttons")
    time.sleep(3)
    check(len([s for s in env.api.sent_texts(mark) if f"Study: {t} · " in s and "Topic:" in s]) == 1, "delivered more than once")
    check(not events(env, gid), "delivery recorded progress")
    env.shared["session"] = (gid, x, y, got)


def done_button(env):
    check("session" in env.shared, "requires the session reminder")
    gid, x, y, got = env.shared["session"]
    first = press(env, *button(got, "ad/done/"))[-1]
    check("How many minutes" in press(env, *button(got, "ad/partial/"))[-1]["body"]["text"], "Partly must ask for the minutes")
    second = ask(env, "7 min", f"/ {x}", "Partly done · 7 min")
    check(f"/ {x}" in first["body"]["text"] and "Done · 20 min" in first["body"]["text"], first["body"]["text"])
    save(env, first, "Report saved")
    save(env, second, "Something changed")
    check(events(env, gid) == [("done", 20, None, None)], f"events {events(env, gid)}")
    late = press(env, *button(got, "ad/done/"))[-1]                     # must not act on the new next topic
    check("already reported" in late["body"]["text"] and item(env, y)[2] == "pending", late["body"]["text"])
    check(one(env, "SELECT count(*) FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence WHERE s.state='sent' AND adhyayan.goal_of(o.rule)=%s",
              gid) == (1,), "slot")
    title = one(env, "SELECT title FROM adhyayan.goal WHERE id=%s", gid)[0]
    press(env, *plan(env, f"/plan cancel {title}"))                     # progress outlives the plan
    ask(env, f"/progress {title}", "1 of 2 topics done", "20 min reported", "none planned")


def lifecycle(env):
    """Finish, archive, reopen, rename and change a goal; correct a topic; the history outlives all of it."""
    t, n, x, y = f"Cycle {tag()}", tag(), f"Part {tag()}", f"Rest {tag()}"
    gid = make(env, t, x, y)
    state = lambda: one(env, "SELECT state,title,skill_level,weekly_minutes,target_date FROM adhyayan.goal WHERE id=%s", gid)
    press(env, *plan(env, f"/plan {t} Tue 3:05am 30 min for 5 sessions"))
    ask(env, f"/goal finish {t}", f"/plan cancel {t}")                  # the calendar changes only by its own confirmation
    press(env, *plan(env, f"/plan pause {t}"))
    ask(env, f"/goal archive {t}", f"Send /plan cancel {t} first")      # a paused plan could be resumed later
    press(env, *plan(env, f"/plan cancel {t}"))
    save(env, ask(env, f"/goal change {t} by 30 June 2030, advanced, 3 hours a week", "Level: advanced · by 30 Jun 2030 · 180 min a week"), "180 min a week")
    check(state()[2:4] == ("advanced", 180) and str(state()[4]) == "2030-06-30", f"goal {state()}")
    save(env, ask(env, f"/goal change {t} no deadline"), "no deadline")
    check(state()[2:] == ("advanced", 180, None), f"an absent field changed: {state()}")
    save(env, ask(env, f"/done {x} 4/5"), "Report saved")
    ask(env, f"/progress {t}", f"1. {x} · done · last score 4/5", f"2. {y} · not started")
    first, second = ask(env, f"/goal finish {t}", "1 of 2 topics are still open"), ask(env, f"/goal archive {t}", "Its history stays")
    save(env, first, f"{t} is now finished")
    save(env, second, "Something changed")
    ask(env, f"/topics {t}: More", f"/goal reopen {t}")
    ask(env, f"/plan {t} Tue 3:05am 30 min for 5 sessions", f"/goal reopen {t}")
    ask(env, "/goal", f"{t} · 1 of 2 topics done · finished")
    save(env, ask(env, f"/done {x} 5/5"), "Report saved")                # revision goes on after finishing
    ask(env, f"I finished {t}", "is a goal, not a topic")
    save(env, ask(env, f"/goal archive {t}"), "archived")
    check(t not in ask(env, "/goal")["body"]["text"], "an archived goal is still listed")
    ask(env, "/goal archived", t)
    ask(env, f"/history {t}", "Done · 5/5", "Done · 4/5")
    ask(env, f"/done {x} 10 min", "can't find a topic")
    save(env, ask(env, f"/learn {t}, no deadline, any level, no weekly limit"), "Goal saved")     # the name is free again
    ask(env, f"/goal reopen {t}", "already have a goal called")
    save(env, ask(env, f"/goal rename {t} to New {n}"), f"New {n} is now active")
    ask(env, f"/history New {n}", "No reports yet")
    save(env, ask(env, f"/goal reopen {t}"), f"{t} is now active")
    # A plan preview left open cannot become the plan of a goal that has ended, in either order.
    gate = f"Gate {n}"
    late = make(env, gate, f"Only {n}")
    open_plan = plan(env, f"/plan {gate} Tue 3:05am 30 min for 5 sessions")
    save(env, ask(env, f"/goal archive {gate}"), "archived")
    press(env, *open_plan)
    save(env, ask(env, f"/goal reopen {gate}"), "active")
    open_plan, ending = plan(env, f"/plan {gate} Tue 3:05am 30 min for 5 sessions"), ask(env, f"/goal finish {gate}")
    press(env, *open_plan)
    save(env, ending, "Something changed")
    check(active(env, late) and one(env, "SELECT state FROM adhyayan.goal WHERE id=%s", late) == ("active",), "a finished goal has a plan")
    press(env, *plan(env, f"/plan cancel {gate}"))
    save(env, ask(env, f"/topic rename {x} to {x} revised"), "Topic changed")
    save(env, ask(env, f"/topic rename {x} revised to Guide to {x}"), "Topic changed")
    save(env, ask(env, f"/topic rename Guide to {x} to {x} revised"), "Topic changed")
    save(env, ask(env, f"/topic reopen {x} revised", "Earlier reports stay"), "Topic changed")
    check(item(env, f"{x} revised")[2] == "pending" and len(events(env, gid)) == 2, "history or topic state")
    save(env, ask(env, f"/done {x} revised 5 min"), "Report saved")
    save(env, ask(env, f"/skip {y}"), f"/goal finish {t}")


def two_reminders(env):
    """Both reminders of one session name the same topic, even when it was reported between them."""
    t, x, y = f"Twice {tag()}", f"One {tag()}", f"Two {tag()}"
    gid = make(env, t, x, y)
    press(env, *button(ask(env, "/settings set reminder_offsets 1 minute before, at start"), "pref/yes/"))
    try:
        due, mark = next_minute_due(130), env.api.mark()
        shown = say(env, f"/plan {t} {DAYS[due.weekday()]} {due:%H:%M} 20 min for 1 sessions", timeout=30)
        clash = next((e for e in shown if any(b["callback_data"].startswith("approve|") for b in buttons(e))), None)
        if clash:                       # the previous case's session is still running: approve the disclosed conflict
            press(env, *button(clash, "approve|"), timeout=30)
        else:
            press(env, *confirmation(shown))
        active(env, gid)

        def reminder(after):
            got = env.api.wait_for(after, lambda e: e["method"] == "sendMessage" and f"Study: {t} · " in e["body"].get("text", "")
                                   and "Topic:" in e["body"]["text"], (due - datetime.now(IST)).total_seconds() + 90)
            check(got and f"Topic: {x}" in got["body"]["text"], f"reminder: {got and got['body']['text']}")
            return got

        first = reminder(mark)
        mark = env.api.mark()
        after = press(env, *button(first, "ad/done/"))               # the second reminder may arrive just now
        save(env, next(e for e in after if any(b["callback_data"].startswith("ad/yes/") for b in buttons(e))), "Report saved")
        second = reminder(mark)
        check("already reported" in press(env, *button(second, "ad/done/"))[-1]["body"]["text"], "one session counted twice")
        check(events(env, gid) == [("done", 20, None, None)] and item(env, y)[2] == "pending", f"events {events(env, gid)}")
    finally:
        press(env, *button(ask(env, "/settings set reminder_offsets unset"), "pref/yes/"))


def edges(env):
    """Unusual text gets an answer. An uncaught error would stop the runtime, so the last request proves it is alive."""
    t, n = f"Edge {tag()}", tag()
    gid = make(env, t, f"Chapter {n}", f"Chapter {n} 1/2")
    ask(env, f"/done Chapter {n} 1/2147483648", "What was your score?")
    ask(env, f"/partial {t} / Chapter {n} 1/2", "part of the topic's name", f'/partial {t} / "Chapter {n} 1/2"', f'/partial {t} / "Chapter {n}" 1/2')
    ask(env, f'/done "Chapter {n} 1/2" 20 min', f"/ Chapter {n} 1/2\nDone · 20 min")
    make(env, f"Other {t}", f"Run {n} 5 min")
    two = ask(env, f"/topics {t}: Twin {n}; Extra {n}")                 # the database finds a name taken after all
    env.admin.execute("INSERT INTO adhyayan.topic(owner_scope,goal,title,position) SELECT owner_scope,id,%s,99 FROM adhyayan.goal WHERE id=%s",
                      (f"Twin {n}".upper(), gid))
    save(env, two, "Something changed")
    env.admin.execute("DELETE FROM adhyayan.topic WHERE position=99 AND goal=%s", (gid,))
    check(one(env, "SELECT count(*) FROM adhyayan.topic WHERE goal=%s", gid) == (2,), "a refused save left topics behind")
    entry = ask(env, f"/done Run {n} 5 min 4/5", f"/ Run {n} 5 min\nDone · score 4/5")
    env.api.user_press(entry["result"]["message_id"], "ad/q/00000000-0000-0000-0000-000000000001/2147483648/0")
    ask(env, f"/done Chapter {n}", "How many minutes")
    ask(env, "² min")
    ask(env, f"/quız Chapter {n}", "available yet")
    ask(env, f"/plan {t} daily 7pm 45 min from 9999-12-31 for 1 session", "ten years")
    for k in range(4):
        env.admin.execute("INSERT INTO adhyayan.goal(owner_scope,title) SELECT owner_scope,rpad('G'||%s||'-'||n||' ',80,'x') "
                          "FROM adhyayan.goal,generate_series(1,15) n WHERE id=%s", (k, gid))
    ask(env, "/progress Missing", "I can't find a goal", "more not shown")
    env.admin.execute("DELETE FROM adhyayan.goal WHERE title LIKE 'G%%xxxx'")
    start = today() + timedelta(days=9)
    press(env, *plan(env, f"/plan {t} daily 7pm 30 min from {start} for 2 sessions"))
    press(env, *plan(env, f"/plan {t} move to 8pm"))
    rule = active(env, gid)
    first = one(env, "SELECT min(starts),count(*) FROM beta.occurrence WHERE rule=%s AND enabled", rule[0])
    check(first[0].astimezone(IST).date() == start and first[1] == 2, f"the moved plan lost its start: {first}")
    press(env, *plan(env, f"/plan cancel {t}"))
    ask(env, f"/progress {t}", "0 of 2 topics done")


def restart(env):
    """Buttons and saved answers survive a killed worker."""
    t, x = f"Restart {tag()}", f"Topic {tag()}"
    gid = make(env, t, x)
    entry = ask(env, f"/done {x} 12 min")
    env.restart()
    save(env, entry, "Report saved")
    env.restart()
    save(env, entry, "Already saved")
    check(len(events(env, gid)) == 1, "events after restart")


def foreign(env):
    on(env)
    mark, before = env.api.mark(), one(env, "SELECT count(*) FROM adhyayan.review")
    env.api.user_send("/learn Intruder, no deadline, any level, no weekly limit", user=OTHER)
    time.sleep(3)
    check(not env.api.since(mark) and one(env, "SELECT count(*) FROM adhyayan.review") == before, "foreign learning request served")


def persona(env, title, topics_, days, clock, options, moves):
    """Goal, topics, plan, a change, one report and the progress view, for one invented learner."""
    gid = make(env, title, *topics_, options=options)
    press(env, *plan(env, f"/plan {title} {days} {clock} 40 min for 10 sessions"))
    for command in moves:
        press(env, *plan(env, command.format(title)))
    rule = active(env, gid)
    check(one(env, "SELECT count(*) FROM beta.occurrence WHERE rule=%s AND enabled", rule[0]) == (10,), "ten sessions")
    save(env, ask(env, f"/done {title} / {topics_[0]} 40 min"), "Report saved")
    ask(env, f"/progress {title}", f"1 of {len(topics_)} topics done", f"Next topic: {topics_[1]}")
    press(env, *plan(env, f"/plan cancel {title}"))


def personas(env):
    persona(env, f"Linear exam {tag()}", ("Vectors", "Matrices", "Determinants"), "Mon Wed Fri", "7:05am",
            "no deadline, beginner, 4 hours a week, academic", ("/plan {} move Fri to Thu",))
    persona(env, f"Certificate {tag()}", ("Risk analysis", "Audit"), "weekends", "8:05am", "no deadline, intermediate, 3 hours a week, career",
            ("/plan pause {}", "/plan resume {}"))
    persona(env, f"Text study {tag()}", ("Chapter 1", "Chapter 2", "Chapter 3"), "Sun", "9:05am", "no deadline, any level, no weekly limit, spiritual", ())


def data_rules(env):
    """Level 1: what the database itself refuses, whatever the gateway does."""
    t, x = f"Data {tag()}", f"Rule {tag()}"
    gid, other = make(env, t, x), make(env, f"Second {t}", f"Else {x}")
    save(env, ask(env, f"/done {x} 5 min"), "Report saved")
    topic = one(env, "SELECT id FROM adhyayan.topic WHERE goal=%s", gid)[0]

    def refused(statement, *args, role=None):
        try:
            with env.admin.transaction():
                if role:
                    env.admin.execute(f"SET LOCAL ROLE {role}")
                env.admin.execute(statement, args or None)
        except Exception as error:
            return type(error).__name__
        raise AssertionError(f"accepted: {statement}")

    refused("UPDATE adhyayan.progress_event SET minutes=9")
    refused("DELETE FROM adhyayan.progress_event")
    for table in ("goal", "topic", "progress_event", "review"):
        for role in ("personal_gateway", "personal_worker"):
            check(refused(f"SELECT * FROM adhyayan.{table}", role=role) == "InsufficientPrivilege", f"{role} reads {table}")
    refused("INSERT INTO adhyayan.goal(owner_scope,title) VALUES('1','x')", role="personal_backup")
    refused("INSERT INTO adhyayan.resource(owner_scope,goal,topic,kind,title) SELECT owner_scope,%s,%s,'book','x' FROM adhyayan.goal WHERE id=%s", other, topic, gid)
    refused("INSERT INTO adhyayan.topic(owner_scope,goal,title,position) VALUES('1',%s,'x',9)", gid)      # another owner's scope
    refused("SELECT adhyayan.load(1,1)", role="personal_gateway")
    refused("SELECT adhyayan.history(1,1,NULL,5)", role="personal_gateway")
    refused("SELECT adhyayan.draft(1,1,1,'report',%s,1,'{}')", gid, role="personal_gateway")
    refused("SELECT adhyayan.open_session(%s,%s,now())", gid, gid, role="personal_gateway")
    refused("SELECT adhyayan.goal_of(%s)", gid, role="personal_gateway")
    check(len(events(env, gid)) == 1, "a refused statement changed data")


def backup(env):
    """The nightly dump, made by the read-only backup role, restores every learning table with its rows and links."""
    t, x = f"Saved {tag()}", f"Kept {tag()}"
    make(env, t, x)
    save(env, ask(env, f"/resource {x} book Chapter 2"), "Reference saved")
    save(env, ask(env, f"/done {x} 25 min"), "Report saved")
    press(env, *plan(env, f"/plan {t} Sun 5:05am 30 min for 3 sessions"))
    name, copy = env.pg.name, "learning_restore"
    env.admin.execute("ALTER ROLE personal_backup LOGIN")       # as provisioned on the laptop
    script = (f"set -euo pipefail; pg_dump -U personal_backup -Fc {DB} > /tmp/learning.dump; createdb -U postgres {copy}; "
              f"pg_restore -U postgres --exit-on-error -d {copy} /tmp/learning.dump; rm /tmp/learning.dump")
    done = subprocess.run(["docker", "exec", name, "bash", "-c", script], capture_output=True, text=True, timeout=120)
    check(done.returncode == 0, "dump or restore: " + done.stderr[-500:])
    try:
        def rows(db):
            out = {}
            for table in ("goal", "topic", "resource", "plan", "session", "quiz_attempt", "model_usage", "review", "progress_event", "revision_item"):
                done = subprocess.run(["docker", "exec", name, "psql", "-XqAt", "-U", "postgres", "-d", db, "-c",
                                       f"SELECT count(*),md5(coalesce(string_agg(x::text,E'\\n' ORDER BY x::text),'')) FROM adhyayan.{table} x"],
                                      check=True, capture_output=True, text=True, timeout=30)
                out[table] = done.stdout.strip()
            return out

        source, restored = rows(DB), rows(copy)
        check(source == restored and not any(v.startswith("0|") for k, v in source.items() if k in ("goal", "topic", "resource", "plan", "progress_event")),
              f"{source} != {restored}")
    finally:
        subprocess.run(["docker", "exec", name, "dropdb", "-U", "postgres", "--force", copy], check=True, capture_output=True, timeout=60)
    press(env, *plan(env, f"/plan cancel {t}"))


def export(env):
    """scripts/personal-export.py beside the running worker: every file holds what the database holds, and nothing changes."""
    from .lunar import make as lunar_rule, publish
    t, x, old, gone, never, legacy = (f"{name} {tag()}" for name in ("Taken", "Out", "Walk", "Gone", "Unsure", "Legacy"))
    gid = make(env, t, x)
    save(env, ask(env, f"/resource {x} book Chapter 3"), "Reference saved")
    save(env, ask(env, f"/done {x} 25 min"), "Report saved")
    press(env, *plan(env, f"/plan {t} Mon Tue Wed Thu Fri Sat Sun 1:10am 5 min for 20 sessions"))
    first = active(env, gid)[0]
    days = [r[0].astimezone(IST) for r in env.q("SELECT starts FROM beta.occurrence WHERE rule=%s AND enabled ORDER BY starts", (first,))]
    press(env, *plan(env, f"/skip-occurrence {first} {days[2]:%Y-%m-%d %H:%M}", "once?"))
    press(env, *plan(env, f"/move-occurrence {first} {days[3]:%Y-%m-%d %H:%M} {days[3]:%Y-%m-%d} 01:17", "once?"))
    due = next_minute_due(70)
    press(env, *confirmation(say(env, f"Schedule {old} on {due:%Y-%m-%d} at {due:%H:%M}; at start")))
    press(env, *confirmation(say(env, f"Schedule {gone} every day at 1:25 AM for 5 minutes; none")))
    press(env, *confirmation(say(env, f"Cancel {gone}")))
    confirmation(say(env, f"Schedule {never} every day at 1:35 AM; none"))              # a preview that nobody confirms
    publish(env, 6, -5, 40, (7, 36), months="amanta")
    lunar = f"vrata {tag()}"
    lunar_rule(env, lunar, 6, "1:45 AM", months="amanta")
    press(env, *confirmation(say(env, f"Schedule {legacy} every day at 1:55 AM; none")))        # then as an early release stored it
    early = one(env, "SELECT id FROM beta.proposal WHERE title=%s", legacy)[0]
    env.admin.execute("INSERT INTO beta.lunar_schedule VALUES(%s,'delhi-krishna-dashami-monthly-2027-2028-v1','ordinary',false,'sunrise','review')", (early,))
    env.admin.execute("INSERT INTO beta.monthly_dashami_rule VALUES(%s,'purnimanta')", (early,))
    end, state = time.monotonic() + 150, None
    while state != ("sent",) and time.monotonic() < end:
        time.sleep(1)
        state = one(env, """SELECT s.state FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence JOIN beta.proposal p ON p.id=o.rule
                            WHERE p.title=%s""", old)
    check(state == ("sent",), f"the reminder did not come: {state}")
    time.sleep(1.5)
    came = max(i for i, m in env.api.messages.items() if m.get("text", "").startswith(f"{old} · "))
    press(env, came, "rem/10")
    env.admin.execute("ALTER ROLE personal_backup LOGIN")       # as provisioned on the laptop
    folder, before = env.run_dir / "export", env.snapshot()
    done = subprocess.run([sys.executable, "-B", str(REPO / "scripts/personal-export.py"), str(folder), env.pg.name],
                          capture_output=True, text=True, timeout=120)
    check(done.returncode == 0 and "Every count equals the database" in done.stdout, done.stdout + done.stderr[-500:])
    got = {p.stem: json.loads(p.read_text()) for p in folder.glob("*.json")}
    for name, table in {"learning-goals": "adhyayan.goal", "learning-topics": "adhyayan.topic", "learning-resources": "adhyayan.resource",
                        "learning-reports": "adhyayan.progress_event", "learning-quizzes": "adhyayan.quiz_attempt",
                        "learning-revision": "adhyayan.revision_item", "reminders": "beta.slot",
                        "later-reminders": "beta.daily_notice WHERE kind='later' AND due>pressed_at",
                        "single-date-changes": "beta.gregorian_occurrence_edit WHERE operation IS NOT NULL"}.items():
        check(len(got[name]) == one(env, f"SELECT count(*) FROM {table}")[0] and f"{len(got[name]):6}  {name}\n" in done.stdout,
              f"{name}: {len(got[name])} {done.stdout}")
    check(len(got["coming-dates"]) == (folder / "coming-dates.ics").read_bytes().count(b"BEGIN:VEVENT")
          == one(env, "SELECT count(*) FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule WHERE o.enabled AND o.starts>now() AND p.state='active'")[0],
          "coming dates")
    states = {r["title"]: (r["state"], r["repeat"]) for r in got["schedules"]}
    check({r["title"]: r["state"] for r in got["schedules"] if r["state"] in ("active", "paused")}
          == dict(env.q("SELECT title,state FROM beta.proposal WHERE state IN ('active','paused')")), f"schedules {states}")
    check((states[old], states[gone], states[lunar], never in states) == (
        ("active", "Once"), ("cancelled", "Every day"), ("active", "Every month on Shukla Shashthi (Amanta months)"), False), f"{states}")
    changes = [(r["date"], r["change"], r["moved_to"]) for r in got["single-date-changes"] if r["schedule"] == str(first)]
    check(changes == [(f"{days[2]:%Y-%m-%d %H:%M}", "skipped", None),
                      (f"{days[3]:%Y-%m-%d %H:%M}", "moved", f"{days[3]:%Y-%m-%d} 01:17")], f"{changes}")
    sent = [(r["state"], bool(r["sent"])) for r in got["reminders"] if r["title"] == old]
    check(sent == [("sent", True)], f"{sent}")
    again = one(env, "SELECT due FROM beta.daily_notice WHERE source_message=%s", came)[0].astimezone(IST)
    later = [(r["due"], r["state"], r["sent"]) for r in got["later-reminders"] if r["title"] == old]
    check(later == [(f"{again:%Y-%m-%d %H:%M}", "planned", None)], f"{later}")
    choices = {r["title"]: r["lunar"] for r in got["schedules"]}
    check((states[legacy][1], choices[legacy]) == ("Every month on Krishna Dashami (Purnimanta months)", dict(
        frequency="monthly", month=None, convention="purnimanta", ordinals=[25], months="ordinary", repeated="review", basis="sunrise",
        paksha="krishna")), f"{states[legacy]} {choices[legacy]}")
    check((choices[lunar]["ordinals"], choices[lunar]["repeated"], choices[lunar]["convention"], choices[lunar]["paksha"], choices[old])
          == ([6], "review", "amanta", "shukla", None), f"{choices[lunar]}")
    check([r["state"] for r in got["learning-plans"] if r["goal"] == t] == ["active"], f"{got['learning-plans']}")
    check(env.stage.token.encode() not in b"".join(p.read_bytes() for p in folder.iterdir()), "the bot token is in a file")
    check(env.snapshot() == before and env.proc.poll() is None, "the export changed something or stopped the worker")
    def again(name):                                    # the row of this event, after the change made just before
        run = subprocess.run([sys.executable, "-B", str(REPO / "scripts/personal-export.py"), str(env.run_dir / name), env.pg.name],
                             capture_output=True, text=True, timeout=120)
        check(run.returncode == 0, run.stdout + run.stderr[-500:])
        return [r["state"] for r in json.loads((env.run_dir / name / "later-reminders.json").read_text()) if r["title"] == old]

    event = one(env, "SELECT o.id FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule WHERE p.title=%s", old)[0]
    env.admin.execute("UPDATE beta.occurrence SET enabled=false WHERE id=%s", (event,))
    cancelled = again("export-cancelled")
    env.admin.execute("UPDATE beta.occurrence SET enabled=true WHERE id=%s", (event,))
    press(env, came, "rem/done")
    env.admin.execute("UPDATE beta.daily_notice SET due=pressed_at WHERE source_message=%s", (came,))   # as Done without Later is stored
    done_only = again("export-done")
    check((cancelled, done_only) == (["not sent"], []), f"a cancelled event {cancelled}, Done without Later {done_only}")
    press(env, *confirmation(say(env, f"Cancel {legacy}")))
    press(env, *plan(env, f"/plan cancel {t}"))
    save(env, ask(env, f"/goal archive {t}"), "archived")      # later cases read the list of goals


# -- deadlines as people write them -----------------------------------------------------------------------------------
YEAR = max(2028, datetime.now(IST).year + 1)        # the owner's own year while it lies ahead


def saved_goal(env, title):
    return env.q("SELECT target_date,skill_level,weekly_minutes FROM adhyayan.goal WHERE title=%s AND state='active'", (title,))


def free(env, title):
    """The name is unused again, so each conversation runs alone or after the others."""
    on(env)
    if saved_goal(env, title):
        save(env, ask(env, f"/goal archive {title}"), "archived")


def deadline_answer(env):
    """The owner's first message pair in the Milestone 3 acceptance, word for word."""
    free(env, "Sanskrit")
    ask(env, "/learn Sanskrit", "Sanskrit", "By when?")
    ask(env, f"31st December {YEAR}", "What is your level?")
    ask(env, "beginner", "How much time each week?")
    entry = ask(env, "4 hours a week", "New goal: Sanskrit", f"by 31 Dec {YEAR}", "240 min a week")
    check(not saved_goal(env, "Sanskrit"), "goal saved before confirmation")
    save(env, entry, "Goal saved: Sanskrit")
    check(saved_goal(env, "Sanskrit") == [(date(YEAR, 12, 31), "beginner", 240)], f"goal {saved_goal(env, 'Sanskrit')}")


def deadline_one_line(env):
    """The owner's second message, with its final full stop."""
    free(env, "Sanskrit")
    save(env, ask(env, f"/learn Sanskrit by 31 December {YEAR}, beginner, 4 hours a week.", "New goal: Sanskrit", f"by 31 Dec {YEAR}"), "Goal saved: Sanskrit")
    check(saved_goal(env, "Sanskrit") == [(date(YEAR, 12, 31), "beginner", 240)], f"goal {saved_goal(env, 'Sanskrit')}")


def answer_formats(env):
    on(env)
    wrong = []
    for n, (deadline, level, weekly, row) in enumerate((
            (f"December 31, {YEAR}.", "I’m a beginner", "4 hrs/week", (date(YEAR, 12, 31), "beginner", 240)),
            (f"by the 3rd of March {YEAR}", "Intermediate.", "90 minutes per week", (date(YEAR, 3, 3), "intermediate", 90)),
            (f"31/12/{YEAR}", "advanced level", "4h weekly", (date(YEAR, 12, 31), "advanced", 240)),
            (f"31 दिसंबर {YEAR} तक", "any level.", "no weekly limit.", (date(YEAR, 12, 31), "unspecified", None)),
            ("No deadline.", "Beginner!", "4 hours a week.", (None, "beginner", 240)))):
        t = f"Formats {n} {tag()}"
        try:
            ask(env, f"/learn {t}", "By when?")
            ask(env, deadline, "What is your level?")
            ask(env, level, "How much time each week?")
            save(env, ask(env, weekly, f"New goal: {t}"), "Goal saved")
            check(saved_goal(env, t) == [row], f"goal {saved_goal(env, t)}, expected {row}")
        except AssertionError as error:                             # report every format, not only the first
            wrong.append(str(error))
    check(not wrong, " | ".join(wrong))


def later_dates(env):
    """A date question from /goal change and from /plan: the next bare date answers it."""
    on(env)
    t = f"Later {tag()}"
    gid = make(env, t, "Only topic")
    ask(env, f"/goal change {t} by 31 December", "Which year")
    save(env, ask(env, f"31st December {YEAR}", f"by 31 Dec {YEAR}"), f"by 31 Dec {YEAR}")
    check(saved_goal(env, t)[0][0] == date(YEAR, 12, 31), f"goal {saved_goal(env, t)}")
    ask(env, f"/plan {t} Tue 3:15am 30 min until 31 December", "Which year")
    press(env, *plan(env, str(YEAR), f"until 31 December {YEAR}"))
    check(len(rules(env, gid)) == 1, f"plan {rules(env, gid)}")


def date_questions(env):
    """A date that cannot be used gets a question about it, and the next answer still belongs to the goal."""
    on(env)
    t = f"Dates {tag()}"
    ask(env, f"/learn {t}", "By when?")
    ask(env, "31 December", "year")
    for text in (f"05/06/{YEAR}", f"31 June {YEAR}", "31 December 2020"):
        reply = ask(env, text)["body"]["text"]
        check("Tithi" not in reply and "couldn’t read the day and time" not in reply and "New goal" not in reply, f"{text!r}: {reply!r}")
    ask(env, f"5 June {YEAR}, beginner", "How much time each week?")
    save(env, ask(env, "4 hours a week", f"New goal: {t}"), "Goal saved")
    check(saved_goal(env, t) == [(date(YEAR, 6, 5), "beginner", 240)], f"goal {saved_goal(env, t)}")


def unrelated_request(env):
    """Complete requests of other domains during an open learning question are answered there and never enter the goal."""
    on(env)
    t, y = f"Open {tag()}", f"yoga {tag()}"
    for text, expected in ((f"schedule {y} tomorrow at 6 AM", y), ("What was the tithi in Delhi on 2023-12-06?", "Tithi"), ("/today", "Today"),
                           ("/progress", "progress")):
        if text == "/progress":
            make(env, f"Other {t}", "One topic")
            expected = f"Other {t}"
        ask(env, f"/learn {t}", "By when?")
        entries = say(env, text, timeout=40)
        check(any(expected in x for x in texts(entries)) and not any(f"New goal: {t}" in x for x in texts(entries)), f"{text!r}: {texts(entries)}")
        if y in text:
            check(confirmation(entries), "no calendar preview")
    check(one(env, "SELECT count(*) FROM adhyayan.goal WHERE title LIKE %s", f"{t}%") == (0,), "goal without a confirmation")
    check(one(env, "SELECT count(*) FROM beta.proposal WHERE title=%s", y) == (1,), "calendar draft")


def calendar_question(env):
    """The last question asked owns a bare date."""
    on(env)
    letters = tag().translate(str.maketrans("0123456789", "ghijklmnop"))        # the calendar asks for the day only when no digit is in the name
    day, t, y = today() + timedelta(days=30), f"Asked {tag()}", f"walk {letters}"
    ask(env, f"/learn {t}", "By when?")
    ask(env, f"schedule {y} at 6 AM", "Which day?")
    entries = say(env, day.isoformat(), timeout=30)
    check(any(y in x for x in texts(entries)) and confirmation(entries), f"calendar answer: {texts(entries)}")
    check(one(env, "SELECT starts FROM beta.proposal WHERE title=%s", y) == (day,), "calendar draft date")
    ask(env, f"schedule again {y} at 6 AM", "Which day?")
    ask(env, f"/learn {t}", "By when?")
    ask(env, f"31st December {YEAR}", "What is your level?")
    check(one(env, "SELECT count(*) FROM beta.proposal WHERE title=%s", f"again {y}") == (0,), "learning answer reached the calendar")
    check(not saved_goal(env, t), "goal without a confirmation")


def restart_question(env):
    """Open questions live in memory. After a restart a late answer changes nothing, and the full request works."""
    on(env)
    t = f"Resume {tag()}"
    ask(env, f"/learn {t}", "By when?")
    env.restart()
    reply = ask(env, f"31st December {YEAR}")["body"]["text"]
    check("New goal" not in reply and not saved_goal(env, t), f"answer after restart: {reply!r}")
    save(env, ask(env, f"/learn {t} by 31st December {YEAR}, beginner, 4 hours a week.", f"New goal: {t}"), "Goal saved")
    env.restart()
    check(saved_goal(env, t) == [(date(YEAR, 12, 31), "beginner", 240)], f"goal {saved_goal(env, t)}")


CASES = [
    ("L2-AD-OPT-IN", opt_in), ("L2-AD-GOAL", goal), ("L2-AD-TOPICS-RESOURCES", topics), ("L2-AD-PLAN-APPROVE", plan_approve),
    ("L2-AD-PLAN-AFTER-SKIP", plan_after_skip),
    ("L2-AD-WEEK-PREVIEW", week_preview), ("L2-AD-GROUP-ATOMIC", group_atomic), ("L2-AD-GROUP-DATES", group_dates),
    ("L2-AD-PLAN-REJECT", plan_reject), ("L2-AD-PLAN-CONFLICT", plan_conflict), ("L2-AD-REPORT", report), ("L2-AD-REVIEW-DUE", review_due),
    ("L2-AD-QUIZ", quiz), ("L2-AD-SESSION-REMINDER", session_reminder), ("L2-AD-DONE-BUTTON", done_button), ("L2-AD-TWO-REMINDERS", two_reminders),
    ("L2-AD-EDGES", edges), ("L2-AD-LIFECYCLE", lifecycle), ("L2-AD-RESTART", restart),
    ("L2-AD-FOREIGN-ACTOR", foreign), ("L2-AD-PERSONAS", personas), ("L2-AD-DATA-RULES", data_rules), ("L2-AD-BACKUP", backup), ("L2-AD-EXPORT", export),
    ("L2-AD-DEADLINE-ANSWER", deadline_answer), ("L2-AD-DEADLINE-ONE-LINE", deadline_one_line), ("L2-AD-ANSWER-FORMATS", answer_formats),
    ("L2-AD-DATE-QUESTIONS", date_questions), ("L2-AD-LATER-DATES", later_dates), ("L2-AD-UNRELATED-REQUEST", unrelated_request), ("L2-AD-CALENDAR-QUESTION", calendar_question),
    ("L2-AD-RESTART-QUESTION", restart_question),
]
