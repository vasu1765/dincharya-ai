"""The reads of the app's service (e0049), as `personal_observer` beside the real worker. Invented data only. Run: scripts/l2test.py --suite api.
The calendar, the schedules and the parts are made through the simulated Telegram. HTTP is not part of this file."""
from contextlib import contextmanager
from datetime import datetime, timedelta
import re
import runpy
import secrets
import sys
from unittest.mock import patch
from uuid import UUID

from psycopg import sql
from psycopg.errors import NoDataFound

from . import arogya, chintan, companion, history, lunar, study, vittiya
from .cases import IST, approve, by_title, check, confirmation, press, say, texts
from .pg import REPO
from .ux import ask, at, change_date, clean, one, tag, tap

OBSERVER = "personal_observer"
# Everything the service may execute. A new line here needs a function that writes nothing.
GRANTED = {
    "beta.health()", "beta.reader_scope()", "beta.calendar(bigint,bigint,date,date)", "beta.yesterday(bigint,bigint)",
    "beta.ui_rule_page_v2(bigint,bigint,integer)", "beta.ui_paused_conflict_rules(bigint,bigint,integer)",
    "beta.ui_gregorian_spec(bigint,bigint,uuid)", "beta.ui_projection_conflicts(bigint,bigint)", "beta.recent_trouble(bigint,bigint)",
    "beta.unconfirmed_daily_notices(bigint,bigint)", "beta.ui_preferences(bigint,bigint,bigint)", "adhyayan.load(bigint,bigint)",
    "adhyayan.history(bigint,bigint,uuid,integer)", "beta.ui_agenda_v2(bigint,bigint,date,date,boolean)", "beta.ui_status(bigint,bigint)",
    "beta.ui_lunar_dates(bigint,bigint,integer[])",
    "beta.routines(bigint,bigint)", "beta.routine_days(bigint,bigint,date,date)", "beta.routine_steps(bigint,bigint,uuid)",
    "beta.bills(bigint,bigint)", "beta.bill_dues(bigint,bigint,date)", "beta.bill_totals(bigint,bigint,integer)",
    "beta.reflection_status(bigint,bigint)"}
# Milestone 12: one write, which only hands in, and its reads.
GRANTED_M12 = {
    "beta.app_submit(bigint,bigint,uuid,text,jsonb,integer)", "beta.app_result(bigint,bigint,uuid)", "beta.app_rules(bigint,bigint,uuid)",
    "beta.phone_feed(bigint,bigint,uuid)", "beta.app_telegram_state(bigint,bigint)"}
OURS = "n.nspname !~ '^pg_' AND n.nspname<>'information_schema'"
MIDNIGHT = "((now() AT TIME ZONE 'Asia/Kolkata')::date::timestamp AT TIME ZONE 'Asia/Kolkata')"


def today():
    return datetime.now(IST).date()


def observer(env):
    """A connection as the service has it: its own login over TCP. `beta.owned` cannot hold for it."""
    if "observer" not in env.shared:
        env.shared["observer"] = secrets.token_hex(16)
        env.admin.execute(sql.SQL("ALTER ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(OBSERVER), sql.Literal(env.shared["observer"])))
    return env.pg.connect(OBSERVER, env.shared["observer"])


def caller(conn, who):
    def call(name, *args):
        name = name if "." in name else "beta." + name
        return conn.execute(f"SELECT * FROM {name}({','.join(['%s'] * (len(args) + 2))})", (*who, *args)).fetchall()
    return call


@contextmanager
def reader(env):
    """One request of the service: a read-only transaction with one picture of the database."""
    with observer(env) as conn:
        conn.execute("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")
        who, = conn.execute("SELECT * FROM beta.reader_scope()").fetchall()
        yield caller(conn, who)
        conn.execute("COMMIT")


@contextmanager
def bot(env):
    """The bot's own login with its lock, while the worker is stopped."""
    env.stop_worker()
    with env.pg.connect() as conn:
        who = conn.execute("SELECT recipient,bot FROM beta.authority").fetchone()
        conn.execute("SET SESSION AUTHORIZATION personal_gateway")
        check(conn.execute("SELECT beta.acquire()").fetchone() == (True,), "the bot's lock is not free")
        yield caller(conn, who)
    env.restart(kill=False)


def refused(conn, sql, args=None, error="InsufficientPrivilege"):
    """The name of the error must be exactly this one."""
    try:
        conn.execute(sql, args)
    except Exception as exc:
        check(type(exc).__name__ == error, f"{sql}: {type(exc).__name__} {exc}")
    else:
        check(False, f"not refused: {sql}")


def fill(env):
    """Yesterday with every reminder state, then each kind of schedule, a paused one, a skipped and a moved date, and something in every part."""
    if "names" in env.shared:
        return env.shared["names"]
    history.yesterday(env)
    t = tag()
    gone = env.q("SELECT title FROM beta.proposal WHERE title LIKE 'Violin%%'", ())[0][0]
    press(env, *confirmation([one(say(env, f"Cancel {gone}"))]))         # its reminder of yesterday stays history
    for text in (f"Swim {t} every day at 2:20 AM for 30 minutes; 15 minutes before and at start", f"Rent {t} on the 5th of every month at 4:10 AM",
                 f"Harp {t} every 2 weeks on {at(3, 0, 0):%A} at 1:10 AM; none", f"Chess {t} every Monday at 4:40 AM", f"Nap {t} every day at 1:40 PM; at start",
                 f"Gala {t} every year on {at(20, 0, 0):%m-%d} at 3:20 AM; none", f"Vigil {t} on {at(2, 0, 0):%Y-%m-%d} at 11:40 PM for 1 hour; at start"):
        approve(env, "Schedule " + text)
    names = {name: by_title(env, f"{name} {t}")[0][0] for name in ("Swim", "Rent", "Harp", "Chess", "Nap", "Gala", "Vigil")}
    change_date(env, names["Swim"], at(4, 2, 20))
    change_date(env, names["Swim"], at(5, 2, 20), at(5, 3, 40))
    lunar.publish(env, 2, -5, 60, (3, 32))
    lunar.publish(env, 3, -5, 60, (4, 33))
    names["Aarti"], names["Kirtan"] = (UUID(lunar.make(env, f"{name} {t}", ordinal, "5 AM")) for name, ordinal in (("Aarti", 2), ("Kirtan", 3)))
    for name in ("Nap", "Kirtan"):
        press(env, *confirmation([one(say(env, f"Pause {name} {t}"))]))
    check(env.q("SELECT count(*) FROM beta.proposal WHERE state='paused'") == [(2,)], "not paused")
    study.make(env, "Algebra", "Matrices", "Vectors")
    study.save(env, study.ask(env, "/done Matrices 25 min"), "Report saved")
    title, walk = companion.make(env, "Walk", 7)
    companion.pressed(env, companion.remind(env, title, walk), "Done", "Done.")
    names["Walk"] = UUID(walk)
    arogya.switch(env)
    arogya.track(env, "Walk", 3)
    tap(env, ask(env, "/steps Walk | Pack bag", "Save your steps"), "Save")
    ask(env, "did walk 20 minutes", "Saved:")
    vittiya.switch(env)
    vittiya.link(env, "Walk")
    ask(env, "Paid walk bill 42", "Saved:", "₹42")
    chintan.confirm(env, "add What went well today?")
    names["tag"] = t
    env.shared["names"] = names
    return names


def reads(call, names):
    """Every granted read that the bot has as well, by name and arguments. None depends on the minute it is asked."""
    first = today()
    routine, = [row[0] for row in call("routines")] or [names["Walk"]]
    calls = [("yesterday",), *[("ui_rule_page_v2", page) for page in range(1, 18)], ("ui_paused_conflict_rules", 1), ("ui_projection_conflicts",),
             *[("ui_gregorian_spec", rule) for name, rule in names.items() if name != "tag"], ("recent_trouble",), ("unconfirmed_daily_notices",),
             ("ui_preferences", None), ("adhyayan.load",), ("adhyayan.history", None, 30), ("ui_agenda_v2", first, first + timedelta(days=6), False),
             ("ui_status",), ("routines",), ("routine_days", first - timedelta(days=13), first + timedelta(days=6)),
             ("routine_steps", routine), ("bills",), ("bill_dues", first + timedelta(days=7)), ("bill_totals", first.year), ("reflection_status",)]
    found = {item: call(*item) for item in calls}
    found["lunar"] = call("ui_lunar_dates", "{2,3}")
    return found


# -- cases -----------------------------------------------------------------------------------------------------------
def lock(env):
    """The running bot keeps its lock. The reader answers beside it. Nobody else gets in through the old branch, which is unchanged."""
    held = env.q("SELECT a.usename::text FROM pg_locks l JOIN pg_stat_activity a USING(pid) WHERE l.locktype='advisory' AND l.granted AND l.classid=943821 "
                 "AND l.objsubid=2 AND l.objid=1")
    check(held == [("personal_gateway",)], f"the worker does not hold the lock: {held}")
    with reader(env) as call:
        check(len(call("ui_preferences", None)) == 1, "no answer beside the bot")
    with observer(env) as conn:
        enabled, poller, *_ = conn.execute("SELECT * FROM beta.health()").fetchone()
        check((enabled, poller) == (True, True), "health")
        who = conn.execute("SELECT * FROM beta.reader_scope()").fetchone()
        refused(conn, "SELECT * FROM beta.bills(%s,%s)", (who[0] + 1, who[1]), "NoDataFound")
        with patch.object(sys, "path", [str(REPO / "scripts"), *sys.path]):
            tool = runpy.run_path(str(REPO / "scripts/rehearse-release-migration.py"))
        count = lambda statement: env.q(tool[statement].rstrip(";"))[0][0]
        everyone, others = count("SESSIONS"), count("SCRUB_SESSIONS")
        check(others == everyone - 1 > 0, f"the nightly journal check must see the bot, and not the app's reader: {everyone} {others}")
    with env.pg.connect("personal_gateway", env.stage.keys["personal_gateway"]) as second:
        check(second.execute("SELECT beta.acquire()").fetchone() == (False,), "a second connection got the lock")
        refused(second, "SELECT * FROM beta.bills(%s,%s)", who, "NoDataFound")
        refused(second, "SELECT * FROM beta.calendar(%s,%s,current_date,current_date)", who)
        refused(second, "SELECT * FROM beta.reader_scope()")
    body, = env.q("SELECT prosrc FROM pg_proc WHERE oid='beta.ui_owner(bigint,bigint)'::regprocedure")[0]
    original = re.search(r"CREATE FUNCTION beta\.ui_owner.*?\$\$(.*?)\$\$", (REPO / "database/personal/0002_daily.sql").read_text(), re.S)[1]
    without, found = re.subn(r" IF beta\.reading\(\) THEN\n.*?\n END IF;\n", "", body, flags=re.S)
    check(found == 1 and without == original, f"the bot's branch changed: {body}")


def same_rows(day, agenda, found):
    """One day as /today reads it against the same day of beta.calendar, whose title is plain."""
    shown = [(row[0].split(" · lunar ")[0], " · lunar " in row[0], *row[1:]) for row in agenda]
    check(len(agenda) < 16 and shown == [(title, moon, starts, ends, length) for _, _, title, moon, starts, ends, length, *_ in found], f"{day}: {shown} {found}")
    check(all(enabled for *_, enabled, _, _ in found), f"{day}: a cancelled date")


def calendar(env):
    """42 days beside the running bot equal the bot's own agenda and its /yesterday: all kinds, paused, skipped, moved and overnight dates."""
    names, first = fill(env), today()
    days = [first + timedelta(days=n) for n in range(42)]
    with reader(env) as call:
        daily = [call("calendar", day, day) for day in days]
        whole, before = call("calendar", days[0], days[-1]), call("calendar", first - timedelta(days=1), first - timedelta(days=1))
        joined = call("calendar", first - timedelta(days=1), days[-2])
    with bot(env) as call:
        agenda, past = [call("ui_agenda_v2", day, day, day == first) for day in days], call("yesterday")
    for day, rows, found in zip(days, agenda, daily):
        same_rows(day, rows, found)
    check(whole == sorted({row[0]: row for rows in daily for row in rows}.values(), key=lambda row: (row[4], row[0])), "42 days differ from the single days")
    check([(row[2], row[4], [r["state"] for r in row[9]]) for row in before] == past and len(past) == 3, f"{before} {past}")
    check([row[0] for row in joined] == [row[0] for row in before] + [row[0] for row in whole if row[4].astimezone(IST).date() < days[-1]], "a window over midnight")
    check({state for _, _, states in past for state in states} == {"sent", "unconfirmed", "missed"}, f"{past}")

    def on(name):
        return [row[4].astimezone(IST).replace(tzinfo=None) for row in whole if row[1] == names[name]]
    swim = on("Swim")
    check(at(4, 2, 20) not in swim and at(5, 2, 20) not in swim and at(5, 3, 40) in swim and at(6, 2, 20) in swim, f"skipped and moved {swim[:8]}")
    check(not on("Nap") and not on("Kirtan"), "a paused schedule has dates")
    check(on("Aarti") == [at(3, 5, 0), at(32, 5, 0)] and len(on("Harp")) in (2, 3) and on("Rent") and len(on("Chess")) in (5, 6) and on("Gala") == [at(20, 3, 20)], "repeated dates")
    check([row[3] for row in whole if row[1] == names["Aarti"]] == [True, True] and sum(row[3] for row in whole) == 2, "lunar mark")
    who = env.q("SELECT recipient,bot FROM beta.authority")[0]
    with env.pg.connect() as conn:              # a lunar birthday has its mark in the older table; nothing of this stays
        conn.execute("BEGIN")
        conn.execute("INSERT INTO beta.lunar_schedule VALUES(%s,'invented-birthday','ordinary',true,'sunrise','review')", (names["Gala"],))
        conn.execute("SET LOCAL SESSION AUTHORIZATION personal_observer")
        marks = conn.execute("SELECT lunar FROM beta.calendar(%s,%s,%s,%s) WHERE rule=%s", (*who, days[0], days[-1], names["Gala"])).fetchall()
        conn.execute("ROLLBACK")
    check(marks == [(True,)], f"a lunar birthday is not marked as lunar: {marks}")
    vigil = [n for n, rows in enumerate(daily) if any(row[1] == names["Vigil"] for row in rows)]
    check(vigil == [2, 3], f"overnight {vigil}")
    planned = next(row for row in whole if row[1] == names["Swim"] and row[4].astimezone(IST).replace(tzinfo=None) == at(6, 2, 20))
    shown = [(r["minutes_before"], datetime.fromisoformat(r["due"]).astimezone(IST).replace(tzinfo=None), r["state"]) for r in planned[9]]
    check(shown == [(15, at(6, 2, 5), "planned"), (0, at(6, 2, 20), "planned")] and planned[6] == 30 and not planned[8], f"{planned}")
    walk = next(row for row in whole if row[1] == names["Walk"])
    check(walk[8] and [r["state"] for r in walk[9]] == ["sent"] and [row[1] for row in whole if row[8]] == [names["Walk"]], f"Done {walk}")
    said = ask(env, "/tomorrow", "Tomorrow")["body"]["text"]
    check(daily[1] and all(row[2] in said for row in daily[1]), f"Telegram shows other names: {said}")


def parts(env):
    """Each read gives the reader what it gives the bot, with all parts on and with all parts off."""
    names = fill(env)
    for active in (True, False):
        if not active:
            for part, off in (("arogya", "Routines: on → off"), ("vittiya", "Bills: on → off")):
                press(env, *study.button(ask(env, f"/settings {part} off", off), "pref/yes/"))
            press(env, *study.button(study.ask(env, "/settings study off"), "pref/yes/"))
        with reader(env) as call:
            beside = reads(call, names)
        with bot(env) as call:
            check(beside == reads(call, names), "the reader and the bot see different rows")
        (_, _, settings), = beside[("ui_preferences", None)]
        check(sorted(settings.get("enabled_domains", [])) == (["adhyayan", "arogya", "vittiya"] if active else []), f"{settings}")
        (routine, name, goal, _, _), = beside[("routines",)]
        check((name, goal) == ("Walk", 3) and beside[("routine_steps", routine)] == ([(1, ["Pack bag"])] if active else []), f"{beside[('routine_steps', routine)]}")
    found = {item if item == "lunar" else item[0]: rows for item, rows in beside.items() if rows}
    for name in ("lunar", "ui_agenda_v2", "ui_status", "yesterday", "recent_trouble", "routine_days", "bills", "bill_dues"):
        check(found.get(name), f"{name} has no row, so it proves nothing")
    check([row[3] for row in beside[("bill_totals", today().year)]] == [4200], "paise")
    check([(goal["title"], len(goal["topics"])) for goal in beside[("adhyayan.load",)][0][0]] == [("Algebra", 2)], "learning")
    check([(row["kind"], row["minutes"], row["goal"]) for row in beside[("adhyayan.history", None, 30)][0][0]] == [("done", 25, "Algebra")], "study report")
    check([row[0] for row in beside["lunar"] if row[4]] == [2, 2, 3, 3], f"{beside['lunar']}")
    check(beside[("reflection_status",)][0][1] == ["What went well today?"], "reflection")
    listed = {row[0]: row[3] for page in range(1, 18) for row in beside[("ui_rule_page_v2", page)]}
    check({name: listed.get(names[name]) for name in ("Swim", "Chess", "Rent", "Harp", "Aarti", "Nap")}
          == dict(Swim="daily", Chess="weekly", Rent="gregorian", Harp="gregorian", Aarti="lunar monthly", Nap=None), f"{listed}")
    check({row[0] for row in beside[("ui_paused_conflict_rules", 1)]} == {names["Nap"], names["Kirtan"]}, "paused schedules, also lunar ones")
    check(beside[("ui_gregorian_spec", names["Rent"])][0][0]["unit"] == "month" and beside[("ui_gregorian_spec", names["Swim"])] == [(None,)], "repeat rule")
    for part in ("arogya", "vittiya"):
        env.shared[part] = False
        (arogya if part == "arogya" else vittiya).switch(env)


def digests(env):
    """Every table with the version of each row, and every sequence."""
    tables = env.q(f"SELECT format('%I.%I',n.nspname,c.relname) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE c.relkind='r' AND {OURS} ORDER BY 1")
    check(len(tables) > 60, f"{len(tables)} tables")
    out = {name: env.q(f"SELECT count(*),md5(coalesce(string_agg(x.ctid::text||x.xmin::text||x.xmax::text||x::text,'|' ORDER BY x.ctid),'')) FROM {name} x")[0]
           for name, in tables}
    return out, env.q("SELECT schemaname,sequencename,last_value FROM pg_sequences ORDER BY 1,2")


def readonly(env):
    """With the worker stopped, every read with good and bad arguments leaves each row, row version and sequence alone, also outside a read-only transaction."""
    names, first = fill(env), today()
    env.stop_worker()
    before = digests(env)
    with reader(env) as call:
        inside = reads(call, names)
        inside["month"] = call("calendar", first - timedelta(days=20), first + timedelta(days=21))
    with observer(env) as conn:
        who = conn.execute("SELECT * FROM beta.reader_scope()").fetchone()
        call = caller(conn, who)
        outside = reads(call, names)                     # an ordinary transaction could write: the functions do not
        outside["month"] = call("calendar", first - timedelta(days=20), first + timedelta(days=21))
        conn.execute("SELECT * FROM beta.health()")
        check(inside == outside, "two transactions read differently")
        for args in ((first, first + timedelta(days=42)), (first, first - timedelta(days=1)), (None, first), (first, None)):
            refused(conn, "SELECT * FROM beta.calendar(%s,%s,%s,%s)", (*who, *args), "RaiseException")
        refused(conn, "SELECT * FROM beta.ui_rule_page_v2(%s,%s,0)", who, "RaiseException")
        check(call("ui_gregorian_spec", secrets.token_hex(16)) == [(None,)] and call("routine_steps", secrets.token_hex(16)) == [], "unknown ids")
    check(digests(env) == before, "a read changed a row")
    env.restart(kill=False)


def grants(env):
    """The observer has exactly the listed functions, no table, no sequence and no role. Each other function and each write is really refused."""
    able = {name for name, in env.q(f"SELECT p.oid::regprocedure::text FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE {OURS} "
                                    f"AND has_schema_privilege('{OBSERVER}',n.oid,'USAGE') AND has_function_privilege('{OBSERVER}',p.oid,'EXECUTE')")}
    due = GRANTED | (GRANTED_M12 if env.q("SELECT to_regclass('beta.app_action') IS NOT NULL")[0][0] else set())
    check(able == due, f"too many {able - due}, missing {due - able}")
    check(env.q(f"SELECT c.oid::regclass::text FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE {OURS} AND CASE c.relkind WHEN 'S' THEN "
                f"has_sequence_privilege('{OBSERVER}',c.oid,'USAGE,SELECT,UPDATE') WHEN 'r' THEN has_any_column_privilege('{OBSERVER}',c.oid,'SELECT,INSERT,UPDATE') "
                f"OR has_table_privilege('{OBSERVER}',c.oid,'DELETE,TRUNCATE,REFERENCES,TRIGGER') WHEN 'v' THEN has_table_privilege('{OBSERVER}',c.oid,'SELECT') END") == [], "a table")
    check(env.q(f"SELECT n.nspname::text FROM pg_namespace n WHERE {OURS} AND has_schema_privilege('{OBSERVER}',n.oid,'CREATE')") == [], "may create")
    check(env.q("SELECT r.rolsuper,r.rolcreaterole,r.rolcreatedb,r.rolbypassrls,r.rolreplication,(SELECT count(*) FROM pg_auth_members m WHERE m.member=r.oid) "
                "FROM pg_roles r WHERE r.rolname=%s", (OBSERVER,)) == [(False, False, False, False, False, 0)], "role")
    others = env.q("SELECT p.oid::regprocedure::text,format('%I.%I',n.nspname,p.proname),ARRAY(SELECT format_type(t,NULL) FROM unnest(p.proargtypes) WITH ORDINALITY a(t,i) "
                   "ORDER BY i) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname IN ('beta','adhyayan') AND p.prokind='f' AND NOT p.proisstrict")
    others = [row for row in others if row[0] not in due]
    names = {row[1].split(".")[1] for row in others}
    never = {"looked", "off_answer", "take_trouble", "acquire", "ui_reply", "ui_finish", "reserve_daily_notice", "start_daily_notice", "reserve_reflection",
             "draw_card", "turn_card", "start_quiz", "record_usage", "press_reminder", "answer_reflection", "pay_bill", "record_routine", "save_bill", "ui_change_draft_v2"}
    check(never <= names, f"not tried: {never - names}")
    with observer(env) as conn:
        for _, name, types in others:
            refused(conn, f"SELECT {name}({','.join('NULL::' + kind for kind in types)})")
        for write in ("SELECT * FROM beta.proposal", "SELECT * FROM adhyayan.goal", "INSERT INTO beta.trouble DEFAULT VALUES", "UPDATE beta.authority SET enabled=false",
                    "DELETE FROM beta.slot", "TRUNCATE beta.slot", "CREATE TABLE beta.own(a int)", "CREATE TABLE public.own(a int)", "SET ROLE personal_executor",
                    "SET SESSION AUTHORIZATION personal_gateway"):
            refused(conn, write)
        who = conn.execute("SELECT * FROM beta.reader_scope()").fetchone()
        conn.execute("BEGIN READ ONLY")
        refused(conn, "CREATE TEMP SEQUENCE own", error="ReadOnlySqlTransaction")
        conn.execute("ROLLBACK")
        check(who, "no scope")


def limits(env):
    """Row 501 tells that there are more. The first ones are kept, in order."""
    fill(env)
    env.stop_worker()
    rule, = env.q("SELECT id FROM beta.proposal WHERE state='active' LIMIT 1")[0]
    day, last = today() + timedelta(days=50), env.q("SELECT max(id) FROM beta.occurrence")[0][0]
    env.admin.execute("SET session_replication_role=replica")
    try:
        env.admin.execute("DELETE FROM beta.slot WHERE occurrence IN (SELECT id FROM beta.occurrence WHERE starts>=%s)", (datetime.combine(day, datetime.min.time(), IST),))
        env.admin.execute("UPDATE beta.occurrence SET enabled=false WHERE starts>=%s", (datetime.combine(day, datetime.min.time(), IST),))
        env.admin.execute("INSERT INTO beta.occurrence(rule,starts) SELECT %s,%s+n*interval '1 second' FROM generate_series(0,599) n",
                          (rule, datetime.combine(day, datetime.min.time(), IST)))
    finally:
        env.admin.execute("RESET session_replication_role")
    with reader(env) as call:
        rows = call("calendar", day, day)
    check(len(rows) == 501 and [row[0] for row in rows] == [row[0] for row in sorted(rows, key=lambda row: row[4])] and min(row[0] for row in rows) > last
          and rows[500][4] - rows[0][4] == timedelta(seconds=500), f"{len(rows)} rows")


def off(env):
    """Without authority, as after a restore, there is no scope and no read gives a row. Its health answers."""
    names = fill(env)
    env.stop_worker()
    with observer(env) as conn:
        who = conn.execute("SELECT * FROM beta.reader_scope()").fetchone()
        env.admin.execute("SET session_replication_role=replica")
        env.admin.execute("UPDATE beta.authority SET enabled=false")
        check(conn.execute("SELECT * FROM beta.reader_scope()").fetchall() == [], "a scope without authority")
        check(conn.execute("SELECT enabled FROM beta.health()").fetchone() == (False,), "health")
        check(conn.execute("SELECT * FROM beta.ui_paused_conflict_rules(%s,%s,1)", who).fetchall() == [], "paused schedules without authority")
        for name, rest in (("calendar", ",current_date,current_date"), ("yesterday", ""), ("ui_rule_page_v2", ",1"), ("ui_gregorian_spec", f",'{names['Rent']}'"),
                           ("recent_trouble", ""), ("unconfirmed_daily_notices", ""), ("ui_preferences", ",NULL"), ("routines", ""), ("ui_projection_conflicts", ""),
                           ("routine_days", ",current_date,current_date"), ("bills", ""), ("bill_dues", ",current_date"),
                           ("ui_agenda_v2", ",current_date,current_date,false"), ("ui_status", ""), ("ui_lunar_dates", ",'{2}'::int[]"),
                           ("bill_totals", ",2027"), ("reflection_status", "")):
            refused(conn, f"SELECT * FROM beta.{name}(%s,%s{rest})", who, "NoDataFound")
        refused(conn, "SELECT adhyayan.load(%s,%s)", who, "NoDataFound")
        try:                                             # an empty answer or the refusal, as the planner orders its join
            check(conn.execute("SELECT * FROM beta.routine_steps(%s,%s,%s)", (*who, arogya.key(env, "Walk"))).fetchall() == [], "steps without authority")
        except NoDataFound:
            pass
        refused(conn, "SELECT adhyayan.history(%s,%s,NULL,30)", who, "NoDataFound")
        env.admin.execute("UPDATE beta.authority SET enabled=true")
        env.admin.execute("RESET session_replication_role")
        check(conn.execute("SELECT * FROM beta.reader_scope()").fetchone() == who, "the scope did not come back")


def after_upgrade(env, title):
    """For L3: the migrated database answers the reader beside the started bot, and the grants are complete."""
    with reader(env) as call:
        rows = call("calendar", today(), today() + timedelta(days=41))
        found = [row for row in rows if row[2] == title and row[4].astimezone(IST).date() == today()]      # the test moved this date to today
        check(len(found) == 1 and found[0][8] and [r["state"] for r in found[0][9]] == ["sent"], f"{found}")
        check([row[3] for row in call("bill_totals", today().year)] == [4200], "the payment")
    grants(env)


CASES = [("API-LOCK", lock), ("API-CALENDAR", calendar), ("API-PARTS", parts), ("API-READONLY", readonly), ("API-GRANTS", grants), ("API-LIMITS", limits), ("API-OFF", off)]
