"""Later and Done on reminders, and the morning message, through the real worker and a disposable database. Invented data only.
Run: scripts/l2test.py --suite companion. A reminder or message is made due by changing its stored due time; the clock is never changed."""
from datetime import datetime, timedelta
import time

from dincharya import daily_notice as dn, telegram_ui as ui

from .cases import IST, approve, buttons, check, confirmation, press, say, texts, unsettled
from .ux import ask, one, tag, tap

LABELS = ["Later 10 min", "Later 1 hour", "Done"]


def tomorrow(hour, minute=0, days=1):
    day = datetime.now(IST).date() + timedelta(days=days)
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=IST)


def make(env, name, hour, reminders="at start", minute=0, days=1):
    """(title, schedule) of one appointment, tomorrow or later."""
    title = f"{name} {tag()}"
    pid, _ = approve(env, f"Schedule {title} on {tomorrow(hour, minute, days):%Y-%m-%d} at {hour:02d}:{minute:02d}; {reminders}")
    return title, pid


def due_in(env, pid, minutes_before, seconds):
    env.admin.execute("UPDATE beta.slot s SET due=now()+%s*interval '1 second' FROM beta.occurrence o WHERE o.id=s.occurrence AND o.rule=%s "
                      "AND s.minutes=%s AND s.state='pending'", (seconds, pid, minutes_before))


def named(env, mark, title):
    return [e for e in env.api.since(mark, ("sendMessage",)) if e["body"]["text"].startswith(f"{title} · ")]


def wait_named(env, mark, title, timeout=25):
    until = time.monotonic() + timeout
    while not named(env, mark, title) and time.monotonic() < until:
        time.sleep(0.2)
    time.sleep(1.5)                         # its row is stored after the send
    return named(env, mark, title)


def remind(env, title, pid, minutes_before=0):
    """The ordinary reminder arrives now, with its buttons."""
    mark = env.api.mark()
    due_in(env, pid, minutes_before, 0)
    entry = one(wait_named(env, mark, title))
    check([b["text"] for b in buttons(entry)] == LABELS, f"buttons {buttons(entry)}")
    return entry


def pressed(env, entry, name, notice):
    """(message text, button names) after a press. The button is pressed as the first message showed it, as a slow phone does."""
    data = {"Later 10 min": "rem/10", "Later 1 hour": "rem/60", "Done": "rem/done"}[name]
    mid = entry["result"]["message_id"]
    got = press(env, mid, data)
    check(got[0]["method"] == "answerCallbackQuery" and notice in got[0]["body"]["text"], f"{name}: {[e['body'] for e in got]}")
    now = env.api.messages[mid]
    return now["text"], [b["text"] for row in now.get("reply_markup", {}).get("inline_keyboard", []) for b in row]


def rows(env, entry):
    return env.q("SELECT due,closed,started_at IS NOT NULL,message FROM beta.daily_notice WHERE source_message=%s", (entry["result"]["message_id"],))


def make_due(env, entry):
    env.admin.execute("UPDATE beta.daily_notice SET due=now() WHERE source_message=%s", (entry["result"]["message_id"],))


def nothing(env, title, seconds=8):
    mark = env.api.mark()
    time.sleep(seconds)
    check(not named(env, mark, title), f"unexpected {texts(named(env, mark, title))}")


def later_once(env):
    """Later sends exactly one more reminder, also after a double press and restarts. It has the same buttons."""
    title, pid = make(env, "Yoga", 6)
    entry = remind(env, title, pid)
    before = datetime.now(IST)
    text, left = pressed(env, entry, "Later 10 min", "Again at ")
    due = rows(env, entry)[0][0].astimezone(IST)
    check(timedelta(minutes=9) < due - before < timedelta(minutes=11), f"due {due}")
    check((text, left) == (f"{entry['body']['text']}\nAgain at {ui.clock(due)}.", ["Done"]), f"{text!r} {left}")
    check(pressed(env, entry, "Later 1 hour", f"Already set: again at {ui.clock(due)}.") == (text, ["Done"]), "a second press changed it")
    nothing(env, title, 6)
    env.restart(kill=True)
    mark = env.api.mark()
    make_due(env, entry)
    again = one(wait_named(env, mark, title))
    check(again["body"]["text"] == entry["body"]["text"] and [b["text"] for b in buttons(again)] == LABELS, f"{again['body']}")
    env.restart(kill=True)
    nothing(env, title)
    pressed(env, again, "Later 1 hour", "Again at ")                  # the repeated reminder can be repeated
    check(pressed(env, again, "Done", "Done.") == (f"{again['body']['text']}\nDone.", []), "not closed")
    make_due(env, again)
    nothing(env, title)
    pressed(env, again, "Done", "Already closed.")
    pressed(env, again, "Later 10 min", "Already closed.")
    check(unsettled(env) == 0, "a reply was left unsettled")


def later_crash(env):
    """The worker dies between the stored press and its answer. Telegram delivers the press again: one row, one reminder."""
    title, pid = make(env, "Tabla", 7)
    entry = remind(env, title, pid)
    env.api.add_fault("deliver-kill", method="answerCallbackQuery", contains="Again at")
    env.api.user_press(entry["result"]["message_id"], "rem/10")
    env.proc.wait(20)
    first = rows(env, entry)
    mark = env.api.mark()
    env.restart(kill=False)
    check(env.api.wait_for(mark, lambda e: e["method"] == "editMessageText" and "Again at" in e["body"]["text"], 20), "no answer after the restart")
    check(rows(env, entry) == first and len(first) == 1, "the repeated press changed the time")
    make_due(env, entry)
    one(wait_named(env, mark, title))
    nothing(env, title)


def notice_group(env):
    """From M9 evening prompts also contribute to this counter, even with the option currently off."""
    return "Daily messages" if env.pg.m9 else "Morning messages"


def later_unknown(env):
    """The answer of Telegram is lost: never repeated, counted in /status, and ordinary reminders go on."""
    title, pid = make(env, "Sitar", 8)
    entry = remind(env, title, pid)
    check("messages and later reminders that may" not in ask(env, "/status")["body"]["text"], "counted too early")
    pressed(env, entry, "Later 10 min", "Again at ")
    env.api.add_fault("drop", contains=f"{title} · ")
    make_due(env, entry)
    until = time.monotonic() + 25
    while not rows(env, entry)[0][2] and time.monotonic() < until:
        time.sleep(0.3)
    nothing(env, title, 6)
    env.restart(kill=False)
    nothing(env, title)
    check(rows(env, entry)[0][1:] == (None, True, None), f"{rows(env, entry)}")
    ask(env, "/status", f"{notice_group(env)} and later reminders that may not have arrived (last 7 days): 1", "\nReminders that may not have arrived (last 7 days): 0")
    other, key = make(env, "Veena", 9)
    remind(env, other, key)


def later_second(env):
    """Another reminder of the same event: sent after the press it replaces Later; due soon Later waits; dropped Later is sent."""
    title, pid = make(env, "Harp", 10, "2 hours before, 1 hour before, at start")
    entry = remind(env, title, pid, 120)
    due_in(env, pid, 60, 480)
    text, left = pressed(env, entry, "Later 10 min", "Your next reminder for this comes at ")
    check("Your next reminder for this comes at " in text and left == ["Done"], f"{text!r}")
    second = remind(env, title, pid, 60)
    make_due(env, entry)
    nothing(env, title)
    check(rows(env, entry)[0][1] == "covered", f"{rows(env, entry)}")
    pressed(env, second, "Later 10 min", "Again at ")
    due_in(env, pid, 0, 200)
    make_due(env, second)
    nothing(env, title)
    mark = env.api.mark()
    due_in(env, pid, 0, -900)                               # as after a sleep: older than the lookback, so it is dropped
    one(wait_named(env, mark, title))
    check(env.q("SELECT s.state FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence WHERE o.rule=%s AND s.minutes=0", (pid,)) == [("cancelled",)],
          "the ordinary reminder was sent")


def later_newest(env):
    """Later on two messages of one event: the newest press wins."""
    title, pid = make(env, "Cello", 11, "1 hour before, at start")
    first, second = remind(env, title, pid, 60), remind(env, title, pid, 0)
    pressed(env, first, "Later 1 hour", "Again at ")
    pressed(env, second, "Later 10 min", "Again at ")
    check((rows(env, first)[0][1], rows(env, second)[0][1]) == ("covered", None), "both are open")
    make_due(env, first)
    nothing(env, title)
    mark = env.api.mark()
    make_due(env, second)
    one(wait_named(env, mark, title))


def later_gone(env):
    """Cancelled, paused or replaced after Later: no reminder, and the old message says why. An old message refuses Later."""
    names = [make(env, name, 12, minute=5 * n) for n, name in enumerate(("Flute", "Oboe", "Viola"))]
    entries = [remind(env, *name) for name in names]
    for entry in entries:
        pressed(env, entry, "Later 10 min", "Again at ")
    press(env, *confirmation([one(say(env, f"Cancel {names[0][0]}"))]))
    press(env, *confirmation([one(say(env, f"Pause {names[1][0]}"))]))
    ask(env, f"Change {names[2][0]}", "Send the new version in full")
    press(env, *confirmation([ask(env, f"Replace with Schedule {names[2][0]} on {tomorrow(13):%Y-%m-%d} at 13:30; none")]))
    pressed(env, entries[0], "Later 10 min", "This schedule was cancelled or changed. No later reminder.")
    mark = env.api.mark()
    for (title, _), entry in zip(names, entries):
        make_due(env, entry)
    time.sleep(20)
    check(not [e for title, _ in names for e in named(env, mark, title)], "a cancelled schedule reminded")
    for entry in entries:
        now = env.api.messages[entry["result"]["message_id"]]
        check(now["text"].endswith("\nThis schedule was cancelled or changed. No later reminder.") and
              not now["reply_markup"]["inline_keyboard"], f"{now}")
        check(rows(env, entry)[0][1] == "cancelled", f"{rows(env, entry)}")
    title, pid = make(env, "Bell", 14)
    entry = remind(env, title, pid)
    env.admin.execute("UPDATE beta.attempt a SET at=now()-interval '25 hours' FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence "
                      "WHERE a.slot_id=s.id AND o.rule=%s", (pid,))
    pressed(env, entry, "Later 10 min", "This reminder is too old. Please schedule it again.")
    pressed(env, entry, "Done", "Done.")


def later_epoch(env):
    """After a restore the authority has another epoch: a stored Later never sends."""
    title, pid = make(env, "Gong", 15)
    entry = remind(env, title, pid)
    pressed(env, entry, "Later 10 min", "Again at ")
    env.admin.execute("UPDATE beta.daily_notice SET epoch=gen_random_uuid(),due=now() WHERE source_message=%s", (entry["result"]["message_id"],))
    nothing(env, title)


def later_broken(env):
    """An error in the new database functions leaves ordinary reminders as they are."""
    title, pid = make(env, "Drum", 16)
    changed = ("reserve_daily_notice(bigint,bigint,uuid[])", "press_reminder(bigint,bigint,bigint,text)")
    for name in changed:
        env.admin.execute(f"REVOKE EXECUTE ON FUNCTION beta.{name} FROM personal_gateway")
    try:
        time.sleep(6)
        entry = remind(env, title, pid)
        got = press(env, entry["result"]["message_id"], "rem/10")
        check([e["body"].get("text") for e in got] == ["That did not work. Please press again."], f"{got}")
        ask(env, "/date")
    finally:
        for name in changed:
            env.admin.execute(f"GRANT EXECUTE ON FUNCTION beta.{name} TO personal_gateway")
    check(env.proc.poll() is None, "worker exited")
    env.restart(kill=False)


def shown(env, entry):
    return env.api.messages[entry["result"]["message_id"]]["text"]


def later_done_all(env):
    """Done on one message of an event also ends the Later on its other message, and that message says so."""
    title, pid = make(env, "Lute", 17, "1 hour before, at start")
    first, second = remind(env, title, pid, 60), remind(env, title, pid, 0)
    pressed(env, second, "Later 10 min", "Again at ")
    pressed(env, first, "Done", "Done.")
    make_due(env, second)
    nothing(env, title)
    check(rows(env, second)[0][1] == "done" and shown(env, second).endswith("\nDone."), f"{rows(env, second)} {shown(env, second)!r}")


def later_replaced(env):
    """The message of a Later that a newer one replaced no longer names a time."""
    title, pid = make(env, "Santoor", 18, "1 hour before, at start")
    first, second = remind(env, title, pid, 60), remind(env, title, pid, 0)
    pressed(env, first, "Later 1 hour", "Again at ")
    pressed(env, second, "Later 10 min", "Again at ")
    check(shown(env, first).endswith("\n" + dn.REPLACED) and "Again at" in shown(env, second), f"{shown(env, first)!r} {shown(env, second)!r}")


def later_late(env):
    """A Later that comes a day late can be put off again: its age counts from when it came."""
    title, pid = make(env, "Sarod", 19)
    entry = remind(env, title, pid)
    pressed(env, entry, "Later 10 min", "Again at ")
    mark = env.api.mark()
    env.admin.execute("UPDATE beta.daily_notice SET due=now()-interval '25 hours' WHERE source_message=%s", (entry["result"]["message_id"],))
    again = one(wait_named(env, mark, title))
    pressed(env, again, "Later 10 min", "Again at ")
    env.admin.execute("UPDATE beta.daily_notice SET started_at=now()-interval '25 hours' WHERE message=%s", (again["result"]["message_id"],))
    env.admin.execute("DELETE FROM beta.daily_notice WHERE source_message=%s", (again["result"]["message_id"],))
    pressed(env, again, "Later 10 min", "This reminder is too old. Please schedule it again.")


def later_overdue(env):
    """After a sleep the press is handled between two overdue reminders. The second one replaces Later, and no past time is shown."""
    title, pid = make(env, "Mridangam", 20, "2 hours before, 1 hour before, 30 minutes before")
    entry = remind(env, title, pid, 120)
    env.stop_worker()
    due_in(env, pid, 60, -100)
    due_in(env, pid, 30, -90)
    mark = env.api.mark()
    env.api.user_press(entry["result"]["message_id"], "rem/10")
    env.restart(kill=False)
    time.sleep(8)
    check(len(named(env, mark, title)) == 2, f"{texts(named(env, mark, title))}")
    check(shown(env, entry).endswith("\nYour next reminder for this comes now."), f"{shown(env, entry)!r}")
    make_due(env, entry)
    nothing(env, title)
    check(rows(env, entry)[0][1] == "covered", f"{rows(env, entry)}")


def later_unmatched(env):
    """The repeated reminder came, but its number was lost: its buttons say that the message is not known."""
    title, pid = make(env, "Kora", 21)
    entry = remind(env, title, pid)
    pressed(env, entry, "Later 10 min", "Again at ")
    env.api.add_fault("deliver-drop", contains=f"{title} · ")
    make_due(env, entry)
    time.sleep(10)
    found = [i for i, m in env.api.messages.items() if m.get("text", "").startswith(f"{title} · ") and i != entry["result"]["message_id"]]
    check(len(found) == 1, f"{found}")
    for data in ("rem/10", "rem/done"):
        got = [e["body"].get("text") for e in press(env, found[0], data)]
        check(got == [dn.UNKNOWN], f"{data}: {got}")
    got = [e["body"].get("text") for e in press(env, entry["result"]["message_id"], "rem/10")]
    check(got == ["I already sent this reminder again."], f"{got}")


def later_refused(env):
    """Telegram refuses one Later. Another that is due goes at once, and the refused one comes a minute later. Early in the day:
    the overlap check refuses a time after the first 16 appointments of a day."""
    names = [make(env, name, 5, minute=15 * n) for n, name in enumerate(("Rebab", "Banjo"))]
    entries = [remind(env, *name) for name in names]
    for entry in entries:
        pressed(env, entry, "Later 10 min", "Again at ")
    env.api.add_fault("refuse", contains=f"{names[0][0]} · ")
    mark = env.api.mark()
    for entry in entries:
        make_due(env, entry)
    one(wait_named(env, mark, names[1][0], 20))
    check([e["outcome"] for e in named(env, mark, names[0][0])] == ["refused"], "not refused, or tried again at once")
    until = time.monotonic() + 75
    while len(named(env, mark, names[0][0])) < 2 and time.monotonic() < until:
        time.sleep(0.5)
    nothing(env, names[0][0], 6)
    check([e["outcome"] for e in named(env, mark, names[0][0])] == ["refused", "ok"], "not exactly once")


def day_over(env):
    """A morning message prepared before midnight cannot start after it. The one of today can."""
    env.stop_worker()
    with env.pg.connect() as conn:
        who = conn.execute("SELECT epoch,recipient,bot FROM beta.authority").fetchone()
        conn.execute("DELETE FROM beta.daily_notice WHERE kind='morning'")
        for days, starts in ((1, False), (0, True)):
            ticket, = conn.execute("INSERT INTO beta.daily_notice(epoch,kind,day,due) VALUES(%s,'morning',"
                                   "(now() AT TIME ZONE 'Asia/Kolkata')::date-%s,now()) RETURNING id", (who[0], days)).fetchone()
            conn.execute("SET SESSION AUTHORIZATION personal_gateway")
            conn.execute("SELECT beta.acquire()")
            got, = conn.execute("SELECT beta.start_daily_notice(%s,%s,%s)", (*who[1:], ticket)).fetchone()
            conn.execute("RESET SESSION AUTHORIZATION")
            check(got is starts, f"{days} days ago: started {got}")
        conn.execute("DELETE FROM beta.daily_notice WHERE kind='morning'")
    env.restart(kill=False)


def setting(env, value, *expect):
    shown = ask(env, f"/settings set morning_message {value}", *expect)
    mark = env.api.mark()
    press(env, shown["result"]["message_id"], next(b["callback_data"] for b in buttons(shown) if b["callback_data"].startswith("pref/yes/")))
    return mark


def mornings(env, mark, seconds=0):
    """The morning messages since `mark`: at once when there is one, else after `seconds`."""
    def found():
        return [e for e in env.api.since(mark, ("sendMessage",)) if e["body"]["text"].startswith("Today, ") and "\n\n" in e["body"]["text"]]
    until = time.monotonic() + (seconds or 45)
    while time.monotonic() < until and (seconds or not found()):
        time.sleep(0.3)
    time.sleep(1.5)
    return found()


def next_day(env):
    for days in (-1000, 999):                               # two steps: the days are unique
        env.admin.execute("UPDATE beta.daily_notice SET day=day+%s WHERE kind='morning'", (days,))


def morning(env):
    """Off by default. Once a day: not again after a kill, a restart or another time on the same day, and not after a crash while sending."""
    env.admin.execute("UPDATE beta.slot SET due=due+interval '1 hour' WHERE state='pending' AND due<now()+interval '30 minutes'")
    mark = env.api.mark()
    check(not mornings(env, mark, 7), "sent without the setting")
    ask(env, "/settings", "Morning message (morning_message) · off")
    choice = ask(env, "/settings morning_message", "Example: /settings set morning_message 7:00 AM")
    ask_time = one(tap(env, choice, "7:00 AM"))
    check("off → 7:00 AM" in ask_time["body"]["text"] and "new schedules" not in ask_time["body"]["text"], f"{ask_time['body']['text']!r}")
    mark = setting(env, "12:00 AM", "off → 12:00 AM", "it comes when you confirm")
    entry = one(mornings(env, mark))
    today = datetime.now(IST).date()
    text = entry["body"]["text"]
    check(text.startswith(f"Today, {ui.day(today)} (IST)\n") and "Sunrise: " in text and "Tithi at sunrise: " in text and not buttons(entry), f"{text!r}")
    env.restart(kill=True)
    check(not mornings(env, mark, 10)[1:], "sent again after a kill")
    setting(env, "00:01", "12:00 AM → 12:01 AM")
    env.restart(kill=False)
    check(not mornings(env, mark, 10)[1:], "sent again after another time")
    env.api.add_fault("deliver-kill", contains="Sunrise: ")
    next_day(env)
    env.proc.wait(45)
    env.restart(kill=False)
    check(len(mornings(env, mark, 10)) == 2, "sent again after a crash")          # the first day's and the one it died on
    ask(env, "/status", f"{notice_group(env)} and later reminders that may not have arrived (last 7 days): ")
    setting(env, "off", "12:01 AM → off", "No morning message from now on.")
    next_day(env)
    mark = env.api.mark()
    check(not mornings(env, mark, 8), "sent although it is off")
    violations = env.q("SELECT kind,reason FROM e0034_restore.violations('beta')")
    check(violations == [] and unsettled(env) == 0, f"restore check {violations}")


CASES = [("CP-LATER-ONCE", later_once), ("CP-LATER-CRASH", later_crash), ("CP-LATER-SECOND", later_second), ("CP-LATER-NEWEST", later_newest),
         ("CP-LATER-GONE", later_gone), ("CP-LATER-EPOCH", later_epoch), ("CP-LATER-BROKEN", later_broken), ("CP-LATER-UNKNOWN", later_unknown),
         ("CP-LATER-DONE-ALL", later_done_all), ("CP-LATER-REPLACED", later_replaced), ("CP-LATER-LATE", later_late),
         ("CP-LATER-OVERDUE", later_overdue), ("CP-LATER-UNMATCHED", later_unmatched), ("CP-LATER-REFUSED", later_refused), ("CP-MORNING", morning), ("CP-MORNING-OVER", day_over)]
