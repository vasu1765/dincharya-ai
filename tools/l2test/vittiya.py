"""Bills against the offline Telegram worker and disposable PG17. Run scripts/l2test.py --suite vittiya.
The tests use invented schedules. Calendar changes go through the bot except for moving fixtures into a past year."""
from datetime import date, timedelta
import json
import subprocess
import sys

from . import arogya, companion, lunar, study
from .cases import approve, by_title, check, confirmation, press, say, texts
from .pg import REPO
from .ux import ask, at, change_date, one, tag, tap


def switch(env, on=True):
    if env.shared.get("vittiya") == on:
        return
    before, after = ("off", "on") if on else ("on", "off")
    entry = ask(env, f"/settings vittiya {after}", f"Bills: {before} → {after}")
    got = press(env, *study.button(entry, "pref/yes/"))
    check(any("Settings approved and saved." in t for t in texts(got)), f"{texts(got)}")
    env.shared["vittiya"] = on


def link(env, title):
    entry = ask(env, f"Track {title} bill", "Bill:", "due")
    check(any("Saved." in text for text in texts(tap(env, entry, "Save"))), "link failed")
    return env.q("SELECT id FROM beta.bill WHERE lower(name)=lower(%s) AND state='active'", (title,))[0][0]


def journey(env):
    """Opt-in, one-time bill, Done, a typed amount, repeated Undo after restart, zero and switch off."""
    if "vittiya" not in env.shared:
        ask(env, "/bills", "/settings vittiya on")
    switch(env)
    title, rule = companion.make(env, "Electricity", 6)
    key = link(env, title)
    ask(env, "/bills", title.capitalize())
    text, _ = companion.pressed(env, companion.remind(env, title, rule), "Done", "Done.")
    check("still open" in text, f"Done: {text}")
    ask(env, f"{title} bill paid", "How much")
    preview = one(say(env, f"Schedule Tea {tag()} tomorrow at 3:07 AM; none"))
    receipt = ask(env, f"Paid {title} bill 1,240.50", "Saved:", "₹1,240.50")
    press(env, *confirmation([preview]))
    ask(env, "/bills", "1 paid", "₹1,240.50")
    env.restart(kill=True)
    for _ in range(2):
        press(env, *study.button(receipt, "bi/undo/"))
        check("Removed" in env.api.messages[receipt["result"]["message_id"]]["text"], "Undo failed")
    ask(env, f"Paid {title} bill 0", "nothing to pay")
    check(env.q("SELECT amount_paise,removed_at IS NULL FROM beta.bill_payment WHERE bill=%s ORDER BY said_at", (key,))
          == [(124050, False), (0, True)], "unexpected payments")
    ask(env, f"Stop tracking {title} bill", "no longer tracked")
    check(env.q("SELECT state FROM beta.proposal WHERE id=%s", (rule,)) == [("active",)], "stopped schedule")
    switch(env, False)
    ask(env, "/bills", "/settings vittiya on")
    switch(env)


def later(env):
    """Later then Done leaves an unpaid bill open. Done after a payment has no nag."""
    switch(env)
    title, rule = companion.make(env, "Water", 7)
    link(env, title)
    entry = companion.remind(env, title, rule)
    companion.pressed(env, entry, "Later 10 min", "Again at ")
    mark = env.api.mark()
    companion.make_due(env, entry)
    again = one(companion.wait_named(env, mark, title))
    check("still open" in companion.pressed(env, again, "Done", "Done.")[0], "Later lost the bill")
    title, rule = companion.make(env, "Gas", 8)
    link(env, title)
    ask(env, f"Paid {title} bill 87", "Saved:")
    env.admin.execute("UPDATE beta.slot SET due=due+interval '1 hour' WHERE state='pending' AND due<now()+interval '30 minutes'")
    mark = companion.setting(env, "12:00 AM", "off → 12:00 AM")
    morning = one(companion.mornings(env, mark))["body"]["text"]
    check("Bills: " in morning and "Water" in morning and "Gas" not in morning, f"morning: {morning}")
    companion.setting(env, "off", "→ off")
    check("still open" not in companion.pressed(env, companion.remind(env, title, rule), "Done", "Done.")[0], "paid bill still open")


def edits(env):
    """An early payment follows a second move. A skip keeps the money, a replacement has its own dates."""
    switch(env)
    title = f"Power {tag()}"
    rule, _ = approve(env, f"Schedule {title} every day at 2:12 AM; none")
    first, second = at(2, 2, 12), at(3, 2, 12)
    with arogya.gateway(env) as (sql, _, _):
        check(sql("save_bill", title, rule, first.date()) == [("saved",)], "link")
        bill = next(row[0] for row in sql("bills") if row[1] == title)
        due = next(row[1] for row in sql("bill_dues", first.date()) if row[0] == bill)
        args = (8_001_001, bill, due, arogya.today(), 250)
        pay = sql("pay_bill", *args)
        check(pay != [(None,)] and pay == sql("pay_bill", *args), "repeated request")
        later = next(r[1] for r in sql("bill_dues", second.date()) if r[0] == bill and r[2].astimezone(arogya.IST).date() == second.date())
        for replay in ((args[0], bill, later, args[3], 250), (*args[:4], 275), (*args[:3], args[3]-timedelta(days=1), 250)):
            check(sql("pay_bill", *replay) == [(None,)], "replayed request returned a receipt for different data")
        check(sql("pay_bill", 8_001_002, *args[1:]) == [(None,)], "double payment")
    change_date(env, rule, first, at(4, 2, 13))
    change_date(env, rule, at(4, 2, 13), at(5, 2, 14))
    with arogya.gateway(env) as (sql, _, _):
        rows = [r for r in sql("bill_dues", at(5, 0, 0).date()) if r[0] == bill and r[1] == due]
        check(len(rows) == 1 and rows[0][2].astimezone(arogya.IST).replace(tzinfo=None) == at(5, 2, 14)
              and rows[0][4] == title and rows[0][3] == pay[0][0], f"payment lost on a move: {rows}")
    change_date(env, rule, at(5, 2, 14))
    ask(env, f"Change {title}", "Send the new version in full")
    press(env, *confirmation(say(env, f"Replace with Schedule {title} every day at 2:16 AM; none")))
    new = next(row[0] for row in by_title(env, title) if row[1] == "active")
    with arogya.gateway(env) as (sql, _, _):
        rows = [r for r in sql("bill_dues", second.date()) if r[0] == bill]
        check(rows and all(r[1] != due and r[3] is None for r in rows), f"wrong successor dates: {rows}")
        check((bill, title, 1, 250) in sql("bill_totals", arogya.today().year), "a skip lost a payment")
        check(sql("save_bill", title, new, first.date()) == [("active",)], "second active link")
        check(sql("save_bill", tag(), new, first.date()) == [("taken",)], "rule shared")
        check(sql("pay_bill", 8_001_003, bill, rows[0][1], arogya.today(), 0) != [(None,)], "zero refused")
        check((bill, title, 1, 250) in sql("bill_totals", arogya.today().year), "zero counted")


def history(env):
    """IST, late, edited amount, pause, cancel, another epoch after restore, re-link, old debts and role grants."""
    switch(env)
    title = f"Phone {tag()}"
    rule, _ = approve(env, f"Schedule {title} every day at 2:18 AM; none")
    press(env, *confirmation(say(env, f"Pause {title}")))
    _, new = companion.make(env, "Phone", 3)
    ended, cancelled = companion.make(env, "Closed", 4)
    press(env, *confirmation(say(env, f"Cancel {ended}")))
    first = date(2024, 12, 31)
    with arogya.gateway(env) as (sql, _, _):
        for key in (rule, cancelled):
            check(sql("save_bill", title, key, companion.tomorrow(4).date()) == [("gone",)], "linked inactive schedule")
        check(sql("save_bill", title, new, companion.tomorrow(3).date()) == [("saved",)], "link")
        bill = next(r[0] for r in sql("bills") if r[1] == title)
        check(sql("stop_bill", bill) == [(True,)], "stop before re-link")
        # A later date on the same schedule must not hide an older open bill.
        env.admin.execute("UPDATE beta.bill_schedule SET first_due=%s WHERE bill=%s", (first, bill))
        check(sql("save_bill", title, new, companion.tomorrow(3).date()) == [("saved",)], "re-link")
        check(env.q("SELECT first_due FROM beta.bill_schedule WHERE bill=%s", (bill,)) == [(first,)], "history lost on re-link")
        # Simulate a link before pausing with two old, open occurrences at midnight IST.
        env.admin.execute("UPDATE beta.bill_schedule SET rule=%s,first_due=%s WHERE bill=%s", (rule, first, bill))
        for n, event in enumerate(arogya.events(env, rule)[:2]):
            arogya.put(env, event, first + timedelta(days=n), at(0, 0, 0).time())
            env.admin.execute("UPDATE beta.occurrence SET enabled=true WHERE id=%s", (event,))
        rows = [r for r in sql("bill_dues", arogya.today()) if r[0] == bill]
        check(len(rows) == 2 and all(not r[3] for r in rows), "paused dues")
        event = rows[0][1]
        pay, = sql("pay_bill", 8_002_001, bill, event, date(2025, 1, 1), 190)
        check((bill, title, 1, 190) in sql("bill_totals", 2025) and not any(r[0] == bill for r in sql("bill_totals", 2024)), "year")
        check(sql("undo_bill_payment", *pay) == [(title, first, 190)] == sql("undo_bill_payment", *pay), "Undo")
        check(sql("pay_bill", 8_002_001, bill, event, date(2025, 1, 1), 190) == [(None,)], "replayed after Undo")
        check(sql("pay_bill", 8_002_004, bill, event, first, 190, rows[0][2] + timedelta(minutes=1)) == [(None,)], "stale preview")
        check(sql("pay_bill", 8_002_002, bill, event, date(2025, 1, 1), 195) != [(None,)], "corrected")
        env.admin.execute("UPDATE beta.proposal SET epoch=gen_random_uuid() WHERE id=%s", (rule,))
        check(sql("save_bill", title, new, companion.tomorrow(3).date()) == [("saved",)], "restore lost link")
        check([r for r in sql("bill_dues", arogya.today()) if r[0] == bill] != [], "lost past dues")
        check(sql("stop_bill", bill) == [(True,)] and (bill, title, 1, 195) in sql("bill_totals", 2025), "lost history")
        check(sql("pay_bill", 8_002_003, bill, rows[1][1], first, 1) == [(None,)], "paid after stop")
    for table in ("bill", "bill_schedule", "bill_payment"):
        rights = env.q("SELECT r,p FROM unnest(ARRAY['personal_gateway','personal_worker','personal_backup']) r,"
                       "unnest(ARRAY['SELECT','INSERT','UPDATE','DELETE']) p WHERE has_table_privilege(r,%s,p)", (f"beta.{table}",))
        check(rights == [("personal_backup", "SELECT")], f"{table}: {rights}")
    exposed = env.q("SELECT p.proname FROM pg_proc p WHERE p.pronamespace='beta'::regnamespace AND p.proname LIKE '%%bill%%' "
                    "AND (has_function_privilege('personal_worker',p.oid,'EXECUTE') OR p.proacl IS NULL)", ())
    check(exposed == [], f"open functions {exposed}")


def calendar(env):
    """The schedule determines short months and lunar conflicts. No date is invented for a held event."""
    switch(env)
    rules = []
    for n, policy in enumerate(("clamp to month end", "skip invalid dates")):
        title = f"Rent {tag()}"
        rule, _ = approve(env, f"Schedule {title} on the 31st of every month at 4:0{n} AM; {policy}")
        rules.append((title, rule))
    name = f"Internet {tag()}"
    lunar.publish(env, 13, -5, 10, (3,))
    lunar.publish(env, 13, 10, 100, (31, 60, 90))
    approve(env, f"Schedule Other {tag()} on {lunar.day(60)} at 9:30 PM for 1 hour")
    pid = lunar.make(env, name, 13, "9 PM")
    lunar.restart(env, name)
    with arogya.gateway(env) as (sql, _, _):
        for index, (title, rule) in enumerate([*rules, (name, pid)]):
            dates = [r[0] for r in sql("bill_dates", rule)]
            check(sql("save_bill", title, rule, dates[0]) == [("saved",)], "cannot save")
            key = next(r[0] for r in sql("bills") if r[1] == title)
            shown = [r[2].astimezone(arogya.IST).date() for r in sql("bill_dues", dates[-1]) if r[0] == key]
            check(shown == dates, f"dates differ {shown} {dates}")
            if index == 0:
                check(any(d.month == 2 for d in shown), "no February date")
            elif index == 1:
                check(all(d.day == 31 for d in shown), "missing day shown")
            else:
                check(shown == [lunar.day(n) for n in (3, 31, 90)], f"held date shown {shown}")


def exported(env):
    """A corrected amount counts once. The export includes the undone record."""
    switch(env)
    title, rule = companion.make(env, "Insurance", 5)
    key = link(env, title)
    receipt = ask(env, f"Paid {title} bill 200", "Saved:")
    tap(env, receipt, "Undo")
    ask(env, f"Paid {title} bill 299.99", "Saved:")
    env.admin.execute("ALTER ROLE personal_backup LOGIN")
    folder = env.run_dir / "bills-export"
    run = subprocess.run([sys.executable, "-B", str(REPO / "scripts/personal-export.py"), str(folder), env.pg.name],
                         capture_output=True, text=True, timeout=120)
    check(run.returncode == 0 and "Every count equals the database" in run.stdout, run.stdout + run.stderr[-500:])
    data = {name: [row for row in json.loads((folder / f"{name}.json").read_text()) if row["bill"] == str(key)]
            for name in ("bills", "bill-schedules", "bill-payments")}
    check([row["state"] for row in data["bills"]] == ["active"], "missing bill")
    check([row["schedule"] for row in data["bill-schedules"]] == [str(rule)], "wrong schedule")
    amounts = sorted((row["rupees"], row["state"]) for row in data["bill-payments"])     # both said in the same minute
    check(amounts == [("200.00", "removed"), ("299.99", "counts")], f"amounts {amounts}")
    with arogya.gateway(env) as (sql, _, _):
        live = next(r[3] for r in sql("bill_totals", arogya.today().year) if r[0] == key)
        check(sum(int(value.replace(".", "")) for value, state in amounts if state == "counts") == live, "exported sum")


def switched_off(env):
    """31 December 2026: routines on, bills off. A bill is never offered as a routine, and the reply says how to switch bills on."""
    from dincharya.vittiya import ASK_ON
    if "vittiya" in env.shared:          # on a fresh database bills are off already
        switch(env, False)
    arogya.switch(env, True)
    for text in ("Track the electricity bill", "Bijli ka bill track karo", "Paid electricity bill 1240"):
        check(texts(say(env, text)) == [ASK_ON], text)
    for text in ("Track the electricity bill daily", "Track electricity bill 2 times a week"):
        said = " ".join(texts(say(env, text)))
        check(said and "Routine" not in said and "days a week" not in said, f"{text}: {said}")
    check(env.q("SELECT count(*) FROM beta.routine WHERE lower(name) LIKE '%%bill%%'") == [(0,)], "a bill became a routine")
    switch(env)
    ask(env, "Track the electricity bill", "A bill needs a schedule")


CASES = [("VI-OFF", switched_off), ("VI-JOURNEY", journey), ("VI-LATER", later), ("VI-EDITS", edits), ("VI-HISTORY", history), ("VI-CALENDAR", calendar), ("VI-EXPORT", exported)]
