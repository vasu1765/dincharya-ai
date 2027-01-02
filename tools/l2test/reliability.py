"""Unconfirmed messages, gaps and crashes, through the real worker and a disposable database. Invented data only.
Run: scripts/l2test.py --suite reliability. A crash is a killed worker; a sleeping laptop is a worker stopped by SIGSTOP for more than
a minute. Reminders are made due or late by changing their stored due time; the clock is never changed."""
from datetime import datetime, timedelta
import signal
import time

from dincharya.reliability import CLOCK_MESSAGE, HOLD, OFF_MESSAGE, OFF_PRESS, QUIET

from .cases import IST, approve, bookkeeping, by_title, check, slot_state, texts
from .companion import due_in, named, remind, wait_named
from .ux import ask, tag

HELD, LATE = "may not have arrived: ", "You missed these reminders."


def make(env, name, hour, reminders="at start"):
    """(title, schedule) of one appointment on a day of its own, so that none overlaps another."""
    title = f"{name} {tag()}"
    env.shared["day"] = env.shared.get("day", 1) + 1
    when = datetime.now(IST) + timedelta(days=env.shared["day"])
    pid, _ = approve(env, f"Schedule {title} on {when:%Y-%m-%d} at {hour:02d}:00; {reminders}")
    return title, pid


def notices(env, mark, *needles):
    return [x for x in env.api.sent_texts(mark) if any(n in x for n in needles)]


def wait_notice(env, mark, needle, timeout=QUIET + 30):
    until = time.monotonic() + timeout
    while not notices(env, mark, needle) and time.monotonic() < until:
        time.sleep(0.3)
    time.sleep(1)
    got = notices(env, mark, needle)
    check(len(got) == 1, f"{len(got)} messages with {needle!r}; log: {env.worker_log(tail=600)}")
    return got[0]


def quiet(env, mark, *needles, seconds=12):
    time.sleep(seconds)
    check(not notices(env, mark, *needles), f"told again: {notices(env, mark, *needles)}")


def wait_state(env, pid, state, timeout=30):
    until = time.monotonic() + timeout
    while slot_state(env, pid) != [state] and time.monotonic() < until:
        time.sleep(0.2)
    check(slot_state(env, pid) == [state], f"{slot_state(env, pid)} instead of {state}; log: {env.worker_log(tail=600)}")


def running(env):
    check(env.proc.poll() is None, f"the bot stopped: {env.worker_cause()}; {env.worker_log(tail=600)}")


def drop(env, title, pid):
    """This reminder is due now, and Telegram never answers it."""
    env.api.add_fault("drop", contains=f"{title} · ")
    due_in(env, pid, 0, 0)
    wait_state(env, pid, "uncertain")


def crash(env):
    """Start the bot, which dies at the prepared send. That can be before its first look at Telegram."""
    env.stop_worker()
    env._t0 = time.time()
    env.start_worker()
    env.proc.wait(60)


def make_late(env, pid, minutes=10):
    env.admin.execute("UPDATE beta.slot s SET due=now()-%s*interval '1 minute' FROM beta.occurrence o WHERE o.id=s.occurrence AND o.rule=%s "
                      "AND s.state='pending'", (minutes, pid))


def age(env, seconds):
    """Everything that waits in Telegram's queue was sent this long ago."""
    with env.api.cond:
        for update in env.api.updates:
            (update.get("message") or update["callback_query"]["message"])["date"] -= seconds


def off_for(env, seconds):
    """The last look at Telegram was this long ago."""
    env.admin.execute("UPDATE beta.last_look SET at=at-%s*interval '1 second'", (seconds,))


def held(env):
    """One reminder without an answer: the next ones go on, the owner is told once, a restart changes nothing, /status lists it."""
    title, pid = make(env, "Yoga", 6)
    on = datetime.now(IST) + timedelta(days=env.shared["day"])
    other, second = make(env, "Tabla", 7)
    mark = env.api.mark()
    drop(env, title, pid)
    remind(env, other, second)
    running(env)
    text = wait_notice(env, mark, HELD)
    check(text == f"This may not have arrived: {title}, {on.day} {on:%b}, 6:00 AM\nI don’t send it again.", text)
    before, mark = bookkeeping(env), env.api.mark()
    for kill in (True, False):
        env.restart(kill=kill)
        quiet(env, mark, title)
    check(bookkeeping(env) == before, "a restart changed the held reminder")
    reply = ask(env, "/status")["body"]["text"]
    check("Reminders that may not have arrived (last 7 days): 1\n" in reply and title in reply, reply)


def crash_after_send(env):
    """Killed while the send is under way, so the journal and the reminder are open. The next start closes both, tells it once and
    goes on. A second crash right after that message does not repeat it."""
    title, pid = make(env, "Sitar", 6)
    other, second = make(env, "Veena", 7)
    env.api.add_fault("deliver-kill", contains=f"{title} · ")
    due_in(env, pid, 0, 0)
    env.proc.wait(30)
    check(slot_state(env, pid) == ["sending"], f"{slot_state(env, pid)}")
    mark = env.api.mark()
    env.api.add_fault("deliver-kill", contains=HELD)
    crash(env)
    check(slot_state(env, pid) == ["uncertain"] and len(named(env, 0, title)) == 1, "the open reminder was not closed")
    env.restart(kill=False)
    remind(env, other, second)
    quiet(env, mark, title + " · ")
    check(len(notices(env, mark, HELD)) == 1, f"{notices(env, mark, HELD)}")
    running(env)


def refuses(env, title, pid):
    """This start ends before anything is sent or closed."""
    mark = env.api.mark()
    crash(env)
    check("not the same attempt" in (env.worker_cause() or env.worker_log()), f"{env.worker_log(tail=800)}")
    check(slot_state(env, pid) == ["sending"] and not named(env, mark, title), "the open reminder was closed or sent")


def crash_points(env):
    """A claim without a journal entry was never sent, so it is sent now. An open entry and another row stop the start."""
    set_slot = "UPDATE beta.slot s SET {} FROM beta.occurrence o WHERE o.id=s.occurrence AND o.rule=%s"
    title, pid = make(env, "Harp", 6)
    env.stop_worker()
    due_in(env, pid, 0, 0)
    env.admin.execute(set_slot.format("state='sending',attempts=attempts+1,lease=gen_random_uuid(),deadline=now()+interval '2 minutes'"), (pid,))
    mark = env.api.mark()
    env.restart(kill=False)
    wait_state(env, pid, "sent")
    check(len(named(env, mark, title)) == 1, "not sent once")
    title, pid = make(env, "Oboe", 7)
    env.api.add_fault("deliver-kill", contains=f"{title} · ")
    due_in(env, pid, 0, 0)
    env.proc.wait(30)
    lease = env.q("SELECT s.lease FROM beta.slot s WHERE s.state='sending'")[0][0]
    env.admin.execute(set_slot.format("lease=gen_random_uuid()"), (pid,))
    refuses(env, title, pid)
    env.admin.execute(set_slot.format("lease=%s"), (lease, pid))
    mark = env.api.mark()
    env.restart(kill=False)
    wait_state(env, pid, "uncertain")
    quiet(env, mark, title + " · ")
    running(env)


def refused_by_database(env):
    """The database refuses the text of a due reminder: nothing was sent, the bot ends, and the next start sends it once."""
    title, pid = make(env, "Cello", 6)
    body = "beta.journal_reminder_body(uuid,uuid,timestamptz,integer,uuid)"
    mark = env.api.mark()
    env.admin.execute(f"REVOKE EXECUTE ON FUNCTION {body} FROM personal_worker")
    try:
        due_in(env, pid, 0, 0)
        env.proc.wait(30)
        check(slot_state(env, pid) == ["pending"] and not named(env, mark, title), f"{slot_state(env, pid)}")
    finally:
        env.admin.execute(f"GRANT EXECUTE ON FUNCTION {body} TO personal_worker")
    env.restart(kill=False)
    wait_state(env, pid, "sent", 10)                        # a new start does not wait for the time of the next attempt
    check(len(named(env, mark, title)) == 1, "not sent once")


def outage(env):
    """The connection is lost at the moment a reminder is sent, for 230 seconds. The bot goes on without it, also after a start in that time,
    and tries no reminder again. The reminder arrives within seconds of the return, once."""
    title, pid = make(env, "Flugel", 6)
    mark, due, worker = env.api.mark(), 0, None
    until = time.monotonic() + 60
    while worker is None and time.monotonic() < until:      # hold the bot at its claim, after its last look at Telegram
        with env.admin.transaction():
            env.admin.execute("SELECT pg_advisory_xact_lock(18890421)")
            held_until = time.monotonic() + 1.2
            while worker is None and time.monotonic() < held_until:
                worker = env.admin.execute("SELECT pid FROM pg_stat_activity WHERE wait_event='advisory' AND query LIKE '%claim()%'").fetchone()
            if worker is not None:
                due_in(env, pid, 0, 0)
                due = time.monotonic()
                env.api.outage()
        time.sleep(0.3)
    check(worker, "the bot was never at its claim")
    try:
        attempts = lambda: env.q("SELECT s.attempts FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence WHERE o.rule=%s", (pid,))[0][0]
        away = lambda: env.q("SELECT count(*) FROM beta.telegram_state WHERE state='away'") == [(1,)]
        until = time.monotonic() + 40
        while not (attempts() == 1 and slot_state(env, pid) == ["pending"] and away()) and time.monotonic() < until:
            time.sleep(0.3)
        running(env)
        check(slot_state(env, pid) == ["pending"] and attempts() == 1 and away(), f"{slot_state(env, pid)}, {attempts()} attempts, away {away()}")
        env.stop_worker()
        env.start_worker()                                  # a start without a connection tries no reminder
        time.sleep(max(0, 230 - (time.monotonic() - due)))
        running(env)
        check(slot_state(env, pid) == ["pending"] and attempts() == 1, f"{slot_state(env, pid)}, {attempts()} attempts after the start")
    finally:
        env.api.resume()
    wait_state(env, pid, "sent", 15)                        # it looks for Telegram each 5 seconds
    time.sleep(5)
    check(len(named(env, mark, title)) == 1 and not notices(env, mark, LATE, HELD), f"{env.api.sent_texts(mark)}")
    running(env)


def off_released(env):
    """A released gap answer can be asked for again with the same message; and every look at Telegram is stored."""
    env.stop_worker()
    env.api.user_send("/today")
    age(env, 300)
    off_for(env, 300)
    mark = env.api.mark()
    env.admin.execute("ALTER FUNCTION beta.off_answer(bigint,bigint,bigint) RENAME TO off_answer_kept")
    env.admin.execute("CREATE FUNCTION beta.off_answer(a bigint,b bigint,c bigint) RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER AS $$ "
                      "DECLARE t uuid:=beta.off_answer_kept(a,b,c); BEGIN UPDATE beta.ui_call SET state='uncertain' WHERE id=t; "
                      "PERFORM beta.off_release(a,b,t); RETURN beta.off_answer_kept(a,b,c); END $$")
    try:
        env.restart(kill=False)
        time.sleep(5)
    finally:
        env.admin.execute("DROP FUNCTION beta.off_answer(bigint,bigint,bigint)")
        env.admin.execute("ALTER FUNCTION beta.off_answer_kept(bigint,bigint,bigint) RENAME TO off_answer")
    check(notices(env, mark, "I was off") == [OFF_MESSAGE], f"{env.api.sent_texts(mark)}; {env.worker_log(tail=600)}")
    time.sleep(20)                                          # quiet, yet every look is stored
    ago, = env.q("SELECT extract(epoch FROM clock_timestamp()-at) FROM beta.last_look")[0]
    check(ago < 5, f"the last look is {ago} s old")


def reply_lost(env):
    """The answer to a message is lost: the bot goes on, tells it once, and does not handle the message twice."""
    mark = env.api.mark()
    env.api.add_fault("drop", contains="")
    name = f"Lamp {tag()}"
    env.api.user_send(f"Schedule {name} tomorrow at 6:00 AM")
    time.sleep(3)
    env.api.user_send("/today")                             # answered, so Telegram works again and the lost one is told at once
    wait_notice(env, mark, "My answer from ", 10)
    running(env)
    check(len(by_title(env, name)) == 1, "handled twice")
    mark = env.api.mark()
    env.api.add_fault("deliver-kill", contains="")          # and a crash between the reply and the next message
    env.api.user_send("/today")
    env.proc.wait(20)
    env.restart(kill=False)
    wait_notice(env, mark, "My answer from ")
    check(len([x for x in env.api.sent_texts(mark) if x.startswith("Today")]) <= 1, "the reply was repeated")
    ask(env, "/status", "Replies Telegram did not confirm (last 7 days): 2")


def press_lost(env):
    """Confirm was saved and only its answer is lost: the schedule stands once, and the bot goes on."""
    from .cases import occurrences, preview
    name = f"Bell {tag()}"
    mid, confirm, _, pid, _ = preview(env, f"Schedule {name} tomorrow at 6:00 AM; none")
    mark = env.api.mark()
    env.api.add_fault("drop", method="editMessageText")
    env.api.user_press(mid, confirm)
    wait_notice(env, mark, "My answer from ")
    running(env)
    check(len(occurrences(env, pid)) == 1, "not saved once")


def missed(env):
    """Reminders that came too late are listed once, after the ones still due; with two reminders an event is named once."""
    first, one_ = make(env, "Medicine", 8, reminders="10 minutes before, at start")
    second, two = make(env, "Call", 9)
    now_, three = make(env, "Now", 10)
    env.stop_worker()
    for pid in (one_, two):
        make_late(env, pid)
    due_in(env, three, 0, 0)
    mark = env.api.mark()
    env.api.add_fault("deliver-kill", contains=LATE)
    crash(env)
    sent = env.api.sent_texts(mark)
    check([x.split(" ")[0] for x in sent] == ["Now", "You"], f"{sent}")
    lines = sent[1].split("\n")
    check(len(lines) == 3 and lines[1].startswith(first) and lines[2].startswith(second) and "(still to come)" in lines[1], sent[1])
    env.restart(kill=False)
    quiet(env, mark, *[f"{t} · " for t in (first, second)])
    check(len(notices(env, mark, LATE)) == 1, "the list came twice")
    reply = ask(env, "/status")["body"]["text"]
    check("Reminders missed while I was off (last 7 days): 2\n" in reply, reply)
    mark = env.api.mark()
    env.restart(kill=False)
    quiet(env, mark, LATE)                                  # an empty list says nothing


def off(env):
    """Messages and a button press from a gap: one answer, nothing done, also after a crash in between. A new gap has its own answer."""
    title, pid = make(env, "Drum", 6)
    entry = remind(env, title, pid)
    env.stop_worker()
    names = [f"Lost {tag()}" for _ in range(2)]
    env.api.user_press(entry["result"]["message_id"], "rem/done")
    for name in names:
        env.api.user_send(f"Schedule {name} tomorrow at 6:00 AM")
    age(env, 300)
    off_for(env, 300)
    mark = env.api.mark()
    env.api.add_fault("deliver-kill", contains="I was off")
    crash(env)
    env.restart(kill=False)
    time.sleep(8)
    check(notices(env, mark, "I was off") == [OFF_PRESS], f"{notices(env, mark, 'I was off')}")
    check(not any(by_title(env, name) for name in names), "an old message was acted upon")
    check(env.q("SELECT count(*) FROM beta.daily_notice WHERE closed='done'") == [(0,)], "an old press was acted upon")
    ask(env, "/today", "Today")
    env.stop_worker()
    env.api.user_send(f"Schedule {names[0]} tomorrow at 6:00 AM")
    env.api.user_send("/today")
    age(env, 300)
    off_for(env, 300)
    env.api.user_send("/help")                              # written after waking
    mark = env.api.mark()
    env.restart(kill=False)
    time.sleep(8)
    check(notices(env, mark, "I was off") == [OFF_MESSAGE] and len(env.api.sent_texts(mark)) == 2, f"{env.api.sent_texts(mark)}")
    check(not by_title(env, names[0]), "an old message was acted upon")
    mark = env.api.mark()
    env.stop_worker()
    off_for(env, 300)
    env.restart(kill=False)
    quiet(env, mark, "I was off")                           # nothing waited, nothing to say


def slept(env):
    """The laptop sleeps for over a minute in the middle of operation. No crash: one list, one answer, and the due reminder arrives."""
    late, first = make(env, "Early", 6)
    due, second = make(env, "Soon", 7)
    env.proc.send_signal(signal.SIGSTOP)
    try:
        make_late(env, first)
        due_in(env, second, 0, 60)
        name = f"Lost {tag()}"
        env.api.user_send(f"Schedule {name} tomorrow at 6:00 AM")
        mark = env.api.mark()
        time.sleep(80)
    finally:
        env.proc.send_signal(signal.SIGCONT)
    until = time.monotonic() + 40
    while len(env.api.sent_texts(mark)) < 3 and time.monotonic() < until and env.proc.poll() is None:
        time.sleep(0.5)
    if env.proc.poll() is not None:                         # the open connection was lost: the host starts it again
        check(env.proc.returncode == 75, f"exit {env.proc.returncode}")
        env.restart(kill=False)
        time.sleep(15)
    time.sleep(8)
    check(len(notices(env, mark, LATE)) == 1 and late in notices(env, mark, LATE)[0] and len(notices(env, mark, "I was off")) == 1
          and len(named(env, mark, due)) == 1 and not named(env, mark, late), f"{env.api.sent_texts(mark)}; {env.worker_log(tail=500)}")
    check(not by_title(env, name), "an old message was acted upon")


def three(env):
    """Three without an answer in a row: the next reminder waits two minutes and then arrives."""
    lost = [make(env, f"Gong{n}", 6 + n) for n in range(3)]
    good, pid = make(env, "Flute", 11)
    mark = env.api.mark()
    for title, rule in lost:
        drop(env, title, rule)
    began = time.monotonic()
    due_in(env, pid, 0, 0)
    env.restart()                                           # a crash does not end the pause
    time.sleep(20)
    check(slot_state(env, pid) == ["pending"], f"{slot_state(env, pid)}")
    check(wait_named(env, mark, good, HOLD + 30), "the reminder never came")
    check(time.monotonic() - began > HOLD - 20, "it did not wait")
    text = wait_notice(env, mark, "These may not have arrived:")
    check(all(title in text for title, _ in lost), text)
    running(env)


def notice_lost(env):
    """Even the message about it is lost. It is not repeated; /status has the facts."""
    title, pid = make(env, "Horn", 6)
    drop(env, title, pid)
    env.api.add_fault("drop", contains=HELD)
    mark = env.api.mark()
    until = time.monotonic() + QUIET + 30
    while not env.q("SELECT count(*) FROM beta.trouble WHERE kind='held'")[0][0] and time.monotonic() < until:
        time.sleep(0.5)
    quiet(env, mark, HELD, seconds=QUIET + 15)
    env.restart(kill=False)
    quiet(env, mark, HELD)
    ask(env, "/status", "Reminders that may not have arrived (last 7 days): ", title)
    running(env)


def slow_clock(env):
    """The laptop's clock falls up to some seconds behind Telegram's, as on 31 December 2026: every command still gets its one reply,
    also when it is sent again; a clock that is minutes behind is named and nothing is done."""
    try:
        for ahead in (0, 1, 2, 7, 30):
            env.api.ahead = ahead
            for text in ("/help", "/rules", "/settings", "/arogya", "/bills", "/help"):
                mark = env.api.mark()
                env.api.user_send(text)
                until = time.monotonic() + 15
                while not env.api.since(mark) and time.monotonic() < until:
                    time.sleep(0.1)
                time.sleep(0.5)
                got = texts(env.api.since(mark))
                check(len(got) == 1, f"{text} with the clock {ahead} s behind: {len(got)} replies; log: {env.worker_log(tail=600)}")
        env.api.ahead, mark = 300, env.api.mark()
        env.api.user_send("Remind me to call Ravi tomorrow at 5 PM")
        time.sleep(4)
        check(texts(env.api.since(mark)) == [CLOCK_MESSAGE], f"{texts(env.api.since(mark))}")
        check("update=not_read reason=clock" in env.worker_log(tail=2000), "no trace in the log")
    finally:
        env.api.ahead = 0
    ask(env, "/today")
    running(env)


def idle_cursor(env):
    """A fresh lower request survives an idle restart without reviving an old approval."""
    from .ux import proposals
    from .cases import confirmation, occurrences, press, say

    api = env.api
    # Only the local adapter may be rewound. Track poll parameters without logging message bodies.
    check(hasattr(api, "next_update") and hasattr(api, "updates"), "fake adapter required")
    title = f"Practice {tag()}"
    preview = say(env, f"Schedule {title} tomorrow at 8 AM")
    message, payload = confirmation(preview)
    before = proposals(env)
    pid, = env.q("SELECT id FROM beta.proposal WHERE title=%s", (title,))[0]
    with api.cond:
        previous = api.next_update
        check(api.cond.wait_for(lambda: not api.updates, timeout=15), "first message was not acknowledged")
    env.stop_worker()
    off_for(env, 8 * 86400)
    env.admin.execute("UPDATE beta.proposal SET expires=now()-interval '8 days' WHERE title=%s", (title,))
    with api.cond:
        api.next_update = previous - 100
        api.user_press(message, payload)            # undated, and the bot was off: the one answer of the gap
        low = api.user_send("/today")
    observed = []
    original = api.get_updates

    def poll(body):
        with api.cond:
            observed.append(body.get("offset", 0))
            api.cond.notify_all()
        return original(body)

    api.get_updates = poll
    mark = api.mark()
    try:
        env.boot()
        with api.cond:
            check(api.cond.wait_for(lambda: len(observed) >= 2, timeout=30), "no two polls after a restart")
        check(observed[0] == 0, "a stale high number could confirm unread updates")
        wait_notice(env, mark, "Today,", timeout=20)
        with api.cond:
            check(api.cond.wait_for(lambda: not api.updates, timeout=20), "lower update left on the wire")
        check(sum("Today," in text for text in api.sent_texts(mark)) == 1, "fresh request lost or sent twice")
        rows = env.q("SELECT request,transport,completed FROM beta.poll_receipt ORDER BY request DESC LIMIT 3")
        check([r[1] for r in rows] == [low, low - 1, previous], "transport ordering")
        check(rows[0][0] > rows[1][0] > rows[2][0] and all(row[2] for row in rows), "request ordering")
        check(proposals(env) == before, "an earlier button added a proposal")
        check(env.q("SELECT state FROM beta.proposal WHERE id=%s", (pid,)) in ([("pending",)], [("expired",)]),
              "a stale button approved a proposal")
        check(api.sent_texts(mark).count(OFF_PRESS) == 1, f"{api.sent_texts(mark)}")
        # A rising sequence remains a control. Its response proves that the transport is still working.
        with api.cond:
            api.next_update = previous + 100
        ask(env, "/tomorrow", "Tomorrow")
        # A repeat of the same Telegram button with a fresh update number really reaches the callback code.
        press(env, message, payload)
        env.restart(kill=False)
        ask(env, "/today", "Today")
        check(not occurrences(env, pid), "expired confirmation scheduled an event on replay")
        check(proposals(env) == before, "replay created an additional proposal")
        running(env)
    finally:
        api.get_updates = original


def idle_payment(env):
    """A settled reply can reappear after Undo. A reused transport number must still allow a genuinely new amount."""
    from copy import deepcopy
    from . import companion, vittiya, study
    from .ux import one
    from .cases import press, settle

    api = env.api
    check(hasattr(api, "next_update"), "local simulator required")
    vittiya.switch(env)
    title, pid = companion.make(env, "Bus", 10)
    key = vittiya.link(env, title)
    mark = api.mark()
    with api.cond:
        old = api.user_send(f"Paid {title} bill 210")
        settled = deepcopy(api.updates[-1])
    receipt = one(settle(env, mark))
    check("Saved:" in receipt["body"]["text"], "payment missing")
    press(env, *study.button(receipt, "bi/undo/"))
    check("Removed" in api.messages[receipt["result"]["message_id"]]["text"], "before replay")
    env.stop_worker()
    mark = api.mark()
    with api.cond:
        # Telegram has retained a duplicate. Its new wire number no longer matches the number of the original command.
        api.updates.clear()
        api.next_update = old - 80
        settled["update_id"] = api.next_update
        api.updates.append(settled)
        fresh = api.user_send(f"Paid {title} bill 260")
    env.boot()
    wait_notice(env, mark, "Saved:", timeout=20)
    ask(env, "/bills", "1 paid", "₹260")
    rows = env.q("SELECT amount_paise,removed_at IS NULL FROM beta.bill_payment WHERE bill=%s ORDER BY said_at", (key,))
    check(rows == [(21000, False), (26000, True)], "replay revived the old amount or fresh request lost")
    check(sum("Saved:" in body for body in api.sent_texts(mark)) == 1, "replayed the receipt")
    check(len(env.q("SELECT FROM beta.poll_receipt WHERE transport=%s", (fresh,))) == 1, "missing fresh receipt")
    running(env)


def idle_in_flight(env):
    """Crash immediately after Telegram took a fresh reply, before the worker finished the input receipt."""
    api = env.api
    mark = api.mark()
    api.add_fault("deliver-kill", contains="Today,")
    transport = api.user_send("/today")
    crash(env)
    saved = env.q("SELECT request,completed FROM beta.poll_receipt WHERE transport=%s", (transport,))
    check(len(saved) == 1 and not saved[0][1], "did not interrupt this receipt")
    env.restart(kill=False)
    ask(env, "/tomorrow", "Tomorrow")
    check(len(notices(env, mark, "Today,")) == 1, "restart repeated a delivered reply")
    check(env.q("SELECT request,completed FROM beta.poll_receipt WHERE transport=%s", (transport,))
          == [(saved[0][0], True)], "restart allocated another request")
    running(env)


def idle_replay(env):
    """Replay an acknowledged delivery after restart, then reuse its number for a different message."""
    from copy import deepcopy
    from .ux import proposals

    api = env.api
    before = proposals(env)
    mark = api.mark()
    with api.cond:
        raw = api.user_send("/today")
        duplicate = deepcopy(api.updates[-1])
    wait_notice(env, mark, "Today,")
    env.stop_worker()
    check(env.q("SELECT completed FROM beta.poll_receipt WHERE transport=%s ORDER BY request DESC LIMIT 1", (raw,)) == [(True,)],
          "lost the committed receipt")
    # Re-deliver the committed head as if Telegram had missed the poll confirming it.
    with api.cond:
        api.updates[:] = [duplicate]
        api.next_update = raw - 1
        same = api.user_send("/tomorrow")
    check(raw == same, "need the actual id collision")
    env.boot()
    wait_notice(env, mark, "Tomorrow,", timeout=20)
    check(sum("Today," in text for text in api.sent_texts(mark)) == 1, "replayed a confirmed reply")
    check(len(env.q("SELECT request FROM beta.poll_receipt WHERE transport=%s AND completed", (raw,))) == 2,
          "two real messages sharing a transport number need two completed requests")
    check(proposals(env) == before, "replay changed a proposal")
    running(env)


def idle(env):
    """Wait until everything was confirmed and the bot looks at an empty queue again."""
    with env.api.cond:
        check(env.api.cond.wait_for(lambda: not env.api.updates, timeout=20), "an update was not confirmed")
    time.sleep(2.5)


def restarted_numbers(env, lower=40):
    """What Telegram may do after a week without updates."""
    idle(env)
    env.api.next_update -= lower


def _replies(env, mark, *commands):
    """Each command sent at once has one reply, and nothing else came."""
    until = time.monotonic() + 30
    sent = lambda: texts(env.api.since(mark, ("sendMessage",)))
    while len(sent()) < len(commands) and time.monotonic() < until:
        time.sleep(0.2)
    time.sleep(2)
    got = sent()
    check(len(got) == len(commands), f"{len(got)} replies to {len(commands)} messages: {got}; log: {env.worker_log(tail=600)}")
    return got


def idle_burst(env):
    """Messages sent quickly all get their one reply, in order, with rising and with lower numbers, also with a slow clock; a press works
    at once after a quiet week when the bot was on; messages from the time it was off get one answer."""
    from .cases import confirmation, occurrences, say
    api, commands = env.api, ("/today", "/tomorrow", "/help", "/rules", "/status", "/tomorrow")
    free = datetime.now(IST).date() + timedelta(days=40)
    try:
        for lower, ahead in ((0, 0), (40, 0), (40, 20), (40, -20)):
            title = f"Quick {tag()}"
            # Not tomorrow: the earlier cases fill it, and behind sixteen appointments of a day the bot cannot check an overlap.
            mid, payload = confirmation(say(env, f"Schedule {title} on {free:%d %b %Y} at {1 + env.shared.setdefault('quick', 0)} PM"))
            env.shared["quick"] += 1
            pid, = env.q("SELECT id FROM beta.proposal WHERE title=%s", (title,))[0]
            restarted_numbers(env, lower)
            api.ahead, mark = ahead, api.mark()
            api.user_press(mid, payload)
            for command in commands:
                api.user_send(command)
            got = _replies(env, mark, *commands)
            check("Today," in got[0] and all("Tomorrow," in got[n] for n in (1, 5)), f"{got}")
            check(len(occurrences(env, pid)) == 1, "the press did not save the schedule once")
    finally:
        api.ahead = 0
    for lower in (0, 40):
        restarted_numbers(env, lower)
        env.stop_worker()
        name = f"Lost {tag()}"
        for text in (f"Schedule {name} tomorrow at 6:00 AM", "/today", "/rules"):
            api.user_send(text)
        age(env, 300)
        off_for(env, 300)
        api.user_send("/tomorrow")
        mark = api.mark()
        env.restart(kill=False)
        got = _replies(env, mark, "off", "/tomorrow")
        check(got[0] == OFF_MESSAGE and "Tomorrow," in got[1] and not by_title(env, name), f"{got}")
    running(env)


def idle_crash(env):
    """A crash at each point between receiving, recording, saving, replying, finishing and confirming, with rising and with lower numbers:
    a payment and a routine record are saved once and never answered twice."""
    from . import arogya, companion, vittiya
    api = env.api
    vittiya.switch(env)
    arogya.switch(env)
    # point: how often "Saved" reaches the owner. Without its reply the owner hears that the answer may not have arrived.
    for n, (point, replies) in enumerate(dict(received=1, recorded=1, saved=0, replied=1, answered=1, finished=1).items()):
        title, _ = companion.make(env, "Water", 11, minute=5 * n)
        bill, routine = vittiya.link(env, title), ("Walk", "Swim", "Row", "Piano", "Stretch", "Dance")[n]
        arogya.track(env, routine, 3)
        for text, saved, count in (
                (f"Paid {title} bill {310 + n}", f"₹{310 + n}", ("SELECT count(*) FROM beta.bill_payment WHERE bill=%s", bill)),
                (f"did {routine} {40 + n} minutes", f"{40 + n} min", ("SELECT count(*) FROM beta.routine_record WHERE routine=%s", arogya.key(env, routine)))):
            restarted_numbers(env, 40 * (n % 2))
            mark, hook = api.mark(), Crash(env, point, saved)
            number = api.user_send(text)
            hook.wait(number)
            env.restart(kill=False)
            api.user_send("/tomorrow")
            wait_notice(env, mark, "Tomorrow,", 20)
            idle(env)
            check(env.q(count[0], (count[1],)) == [(1,)], f"{point}: {text!r} was saved {env.q(count[0], (count[1],))} times")
            check(len(notices(env, mark, saved)) == replies, f"{point}: {notices(env, mark, saved)}")
            check(env.q("SELECT count(*),bool_and(completed) FROM beta.poll_receipt WHERE request>"
                        "(SELECT max(request)-2 FROM beta.poll_receipt)") == [(2, True)], f"{point}: receipts")
        running(env)


class Crash:
    """End the worker at one point of one message. A lock in the database stands for the crash where only the database is involved: the
    worker gives up after two seconds, with everything before it committed."""

    def __init__(self, env, point, reply):
        self.env, self.point, self.reply, self.hold = env, point, reply, None
        self.real = env.api.get_updates, env.api.handle
        self.head = None
        env.api.get_updates, env.api.handle = self.updates, self.handle
        time.sleep(1.5)                                     # the look that is under way ends first

    def block(self, table):
        self.hold = self.env.pg.connect()
        self.hold.execute("BEGIN")
        self.hold.execute(f"LOCK TABLE beta.{table} IN EXCLUSIVE MODE")

    def updates(self, body):
        if self.point == "finished" and self.head and body.get("offset") == self.head + 1:
            self.env.kill_worker()
            return dict(ok=True, result=[])
        got = self.real[0](body)
        if got["result"] and self.head is None:
            self.head = got["result"][0]["update_id"]
            if self.point == "received":
                self.env.kill_worker()
            if self.point == "recorded":
                self.block("last_look")
        return got

    def handle(self, method, body):
        if method == "sendMessage" and self.reply in body["text"]:
            if self.point == "saved":
                self.env.kill_worker()
                return "drop", None
            if self.point == "answered":
                self.block("poll_receipt")
            got = self.real[1](method, body)
            if self.point == "replied":
                self.env.kill_worker()
            return got
        return self.real[1](method, body)

    def wait(self, number):
        try:
            self.env.proc.wait(30)
            check(self.head == number, "another update was interrupted")
        finally:
            del self.env.api.get_updates, self.env.api.handle
            if self.hold:
                self.hold.rollback()
                self.hold.close()


def idle_cutover(env):
    """The first look after the upgrade, with Telegram's clock ahead, equal and behind the laptop's: the last message of the program
    before comes again, finished or only answered. It is not answered or saved again, and a new lower message is answered."""
    from copy import deepcopy
    from . import companion, vittiya
    api = env.api
    vittiya.switch(env)
    try:
        for n, (ahead, finished_) in enumerate((a, f) for a in (45, 0, -20) for f in (True, False)):
            title, _ = companion.make(env, "Phone", 12, minute=5 * n)
            bill = vittiya.link(env, title)
            idle(env)
            api.ahead = ahead
            api.next_update = env.q("SELECT max(request) FROM beta.poll_receipt")[0][0] + 5     # as before the upgrade: both numbers are equal
            with api.cond:
                number = api.user_send(f"Paid {title} bill {510 + n}")
                last = deepcopy(api.updates[-1])
            wait_notice(env, 0, f"₹{510 + n}", 20)
            idle(env)
            env.stop_worker()
            env.admin.execute("TRUNCATE beta.poll_receipt")
            env.admin.execute("UPDATE beta.cutover_progress SET cursor_id=%s", (number + finished_,))
            mark = api.mark()
            with api.cond:
                api.updates[:], api.next_update = [last], number - 40
                api.user_send("/tomorrow")
            env.boot()
            got = _replies(env, mark, "/tomorrow")
            check("Tomorrow," in got[0], f"{got}")
            check(env.q("SELECT count(*) FROM beta.bill_payment WHERE bill=%s", (bill,)) == [(1,)], "the payment was saved twice")
            api.next_update = number + 1
    finally:
        api.ahead = 0
    running(env)


CASES = [("RL-SLOW-CLOCK", slow_clock), ("RL-HELD", held), ("RL-CRASH-AFTER-SEND", crash_after_send), ("RL-CRASH-POINTS", crash_points),
         ("RL-REFUSED", refused_by_database), ("RL-OUTAGE", outage), ("RL-OFF-RELEASED", off_released), ("RL-REPLY-LOST", reply_lost), ("RL-PRESS-LOST", press_lost),
         ("RL-MISSED", missed), ("RL-OFF", off), ("RL-SLEPT", slept), ("RL-THREE", three), ("RL-NOTICE-LOST", notice_lost),
         ("RL-IDLE-CURSOR", idle_cursor), ("RL-IDLE-CUTOVER", idle_cutover), ("RL-IDLE-CRASH", idle_crash), ("RL-IDLE-BURST", idle_burst),
         ("RL-IDLE-PAYMENT", idle_payment), ("RL-IDLE-IN-FLIGHT", idle_in_flight), ("RL-IDLE-REPLAY", idle_replay)]
