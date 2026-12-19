"""Functional cases. Ids follow tools/uat/isolated/telegram-e2e-manifest.json where they map.

Every case sends as the scripted synthetic user through the local Bot API and asserts on the recorded Bot API
traffic plus an independent SQL read of the container."""
from datetime import datetime, timedelta
import re
import secrets
import time
from zoneinfo import ZoneInfo

from .stage import OTHER

IST = ZoneInfo("Asia/Kolkata")


class Fail(AssertionError):
    pass


def check(cond, why):
    if not cond:
        raise Fail(why)


def tag():
    return "t" + secrets.token_hex(3)


# -- driver helpers -------------------------------------------------------------------------------------------
def settle(env, mark, timeout=20, quiet=0.8, want=1):
    """Entries sent after `mark`, once at least `want` exist and traffic has been quiet for `quiet` seconds."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        entries = env.api.since(mark)
        if len(entries) >= want and time.time() - entries[-1]["t"] >= quiet:
            return entries
        time.sleep(0.15)
    return env.api.since(mark)


def say(env, text, user=900000000101, want=1, timeout=20):
    mark = env.api.mark()
    env.api.user_send(text, user=user)
    return settle(env, mark, timeout, want=want)


def texts(entries):
    return [e["body"]["text"] for e in entries if e["method"] in ("sendMessage", "editMessageText")]


def buttons(entry):
    markup = entry["body"].get("reply_markup") or {}
    return [b for row in markup.get("inline_keyboard", []) for b in row]


def preview(env, text, want=1):
    """Send a request, return (message_id, confirm_data, cancel_data, proposal_id, entries)."""
    entries = say(env, text, want=want)
    for e in entries:
        data = [b["callback_data"] for b in buttons(e)]
        confirm = [d for d in data if d.startswith("confirm/")]
        if e["method"] == "sendMessage" and confirm:
            cancel = [d for d in data if d.startswith("cancel/")]
            return e["result"]["message_id"], confirm[0], cancel[0] if cancel else None, confirm[0].split("/", 1)[1], entries
    raise Fail("no preview with controls; replies: %r" % texts(entries))


def press(env, message_id, data, want=1, timeout=20):
    mark = env.api.mark()
    env.api.user_press(message_id, data)
    return settle(env, mark, timeout, want=want)


def confirmation(entries):
    """(message_id, confirm data) of the confirmation preview among `entries`."""
    for e in entries:
        for b in buttons(e):
            if e["method"] == "sendMessage" and b["callback_data"].split("/")[0].split("|")[0] in ("confirm", "rtp", "rtr", "rtc"):
                return e["result"]["message_id"], b["callback_data"]
    raise Fail("no confirmation controls; replies: %r; buttons: %r" % (
        texts(entries), [[b["text"] for b in buttons(e)] for e in entries]))


def rule(env, proposal_id):
    rows = env.q("SELECT state,frequency,at_time::text,offsets,title FROM beta.proposal WHERE id=%s", (proposal_id,))
    check(rows, "proposal row missing")
    return rows[0]


def by_title(env, t):
    return env.q("SELECT id,state,frequency,at_time::text,offsets,title FROM beta.proposal WHERE title LIKE %s ORDER BY request_id",
                 (f"%{t}%",))


def occurrences(env, proposal_id):
    return env.q("SELECT starts FROM beta.occurrence WHERE rule=%s AND enabled ORDER BY starts", (proposal_id,))


def unsettled(env):
    return env.q("SELECT count(*) FROM beta.ui_call WHERE state<>'received'")[0][0]


def approve(env, text, want=1):
    mid, confirm, cancel, pid, _ = preview(env, text, want)
    after = press(env, mid, confirm)
    check(any("onfirm" in t or "aved" in t or "cheduled" in t for t in texts(after)) or texts(after),
          "no confirmation receipt")
    return pid, after


def next_minute_due(lead=55):
    t = datetime.now(IST) + timedelta(seconds=lead)
    t = (t + timedelta(minutes=1)).replace(second=0, microsecond=0)
    return t


def reminder_text(env, t):
    return [x for x in env.api.sent_texts() if t in x]


# -- cases ----------------------------------------------------------------------------------------------------
def bind(env):
    out = say(env, "/help")
    check(texts(out) and "Schedule" in texts(out)[0], "help text missing")
    check(env.q("SELECT count(*) FROM beta.proposal")[0][0] == 0, "help created a proposal")


def lookup_civil(env):
    out = say(env, "/rules")
    check(texts(out), "no /rules reply")


def lookup_panchang(env):
    out = say(env, "What was the tithi in Delhi on 2023-12-06?", timeout=40)
    check(out and re.search(r"Krishna|Shukla", " ".join(texts(out))), "no tithi answer: %r" % texts(out))


def civil_daily(env):
    t = tag()
    pid, _ = approve(env, f"Schedule a call {t} every day at 6:30 AM; none")
    state, freq, at, offs, title = rule(env, pid)
    check((state, freq, at) == ("active", "daily", "06:30:00") and not offs, f"rule {state,freq,at,offs}")
    check(len(occurrences(env, pid)) >= 1, "no projected occurrences")
    env.shared["daily"] = t


def weekly_reject(env):
    t = tag()
    mid, confirm, cancel, pid, _ = preview(env, f"Schedule a walk {t} every Friday at 7 AM")
    press(env, mid, cancel)
    state, freq, at, *_ = rule(env, pid)
    check((state, freq, at) == ("cancelled", "weekly", "07:00:00"), f"rule {state,freq,at}")
    check(not occurrences(env, pid), "occurrences for a rejected rule")


def civil_yearly(env):
    t = tag()
    pid, _ = approve(env, f"Schedule a review {t} every year on 07-15 at 7 AM; none")
    state, freq, at, *_ = rule(env, pid)
    check((state, freq, at) == ("active", "yearly", "07:00:00"), f"rule {state,freq,at}")
    check(len(occurrences(env, pid)) >= 1, "no projected occurrences")
    env.shared["yearly"] = t


def civil_monthly(env):
    t = tag()
    pid, _ = approve(env, f"Schedule rent {t} on the 5th of every month at 9 AM")
    state, _, at, *_ = rule(env, pid)
    check((state, at) == ("active", "09:00:00"), f"rule {state,at}")
    check(len(occurrences(env, pid)) >= 1, "no projected occurrences")


def preference_offsets(env):
    t = tag()
    pid, _ = approve(env, f"Schedule yoga {t} tomorrow at 6 AM; 15 minutes before and at start")
    state, freq, at, offs, _ = rule(env, pid)
    check((state, freq, at, sorted(offs)) == ("active", "once", "06:00:00", [0, 15]), f"rule {state,freq,at,offs}")
    n = env.q("SELECT count(*) FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence WHERE o.rule=%s", (pid,))[0][0]
    check(n == 2, f"expected 2 slots, got {n}")


def clarify(env):
    t = tag()
    out = say(env, f"Schedule {t} on 2027-01-13")
    check(texts(out) and not any(buttons(e) for e in out), "expected a clarification without controls")
    mid, confirm, cancel, pid, _ = preview(env, f"Schedule {t} on 2027-01-13 at 02:20; none; point")
    press(env, mid, cancel)
    check(rule(env, pid)[0] == "cancelled", "clarified draft not cancelled")


def duplicate_callback(env):
    t = tag()
    mid, confirm, cancel, pid, _ = preview(env, f"Schedule a stretch {t} tomorrow at 7 PM; none")
    press(env, mid, confirm)
    before = env.q("SELECT count(*) FROM beta.occurrence WHERE rule=%s", (pid,))[0][0]
    again = press(env, mid, confirm)
    check(env.q("SELECT count(*) FROM beta.occurrence WHERE rule=%s", (pid,))[0][0] == before == 1, "duplicate changed occurrences")
    check(len(by_title(env, t)) == 1 and rule(env, pid)[0] == "active", "duplicate confirm altered the rule")
    check(all(e["method"] == "answerCallbackQuery" for e in again), "duplicate produced more than an answer: %r" % texts(again))


def stale_callback(env):
    t = tag()
    mid, confirm, cancel, pid, _ = preview(env, f"Schedule a read {t} tomorrow at 8 PM; none")
    press(env, mid, cancel)
    press(env, mid, confirm, timeout=6)
    check(rule(env, pid)[0] == "cancelled" and not occurrences(env, pid), "stale confirm resurrected a cancelled rule")


def foreign_actor(env):
    mark = env.api.mark()
    before = env.q("SELECT count(*) FROM beta.proposal")[0][0]
    env.api.user_send("Schedule intruder tomorrow at 9 AM; none", user=OTHER)
    env.api.user_send("/rules", user=OTHER)
    time.sleep(3)
    check(not env.api.since(mark), "bot replied to an unauthorized user")
    check(env.q("SELECT count(*) FROM beta.proposal")[0][0] == before, "unauthorized request created a proposal")
    out = say(env, "/help")   # the owner is still served and the update cursor moved past the foreign updates
    check(texts(out), "owner not served after foreign updates")


def pause_resume(env):
    t = env.shared.get("daily")
    check(t, "requires civil_daily")
    out = say(env, "/rules")
    page = [e for e in out if buttons(e)]
    check(page, "rules page without actions")
    entry = next(e for e in out if t in e["body"]["text"] and buttons(e)) if any(t in e["body"]["text"] for e in out) else page[0]
    pause = [b for b in buttons(entry) if re.fullmatch(r"Pause [1-9][0-9]*", b["text"])]
    check(pause, "no Pause action; buttons: %r" % [b["text"] for b in buttons(entry)])
    mid = entry["result"]["message_id"]
    # the page lists every rule; pick the Pause button of our rule by its numbered line
    number = re.search(r"(\d+)\D[^\n]*" + t, entry["body"]["text"])
    target = next((b for b in pause if number and b["text"].endswith(" " + number[1])), pause[0])
    pv = press(env, mid, target["callback_data"])
    press(env, *confirmation(pv))
    state = by_title(env, t)[0][1]
    check(state == "paused", f"expected paused, got {state}")
    out = say(env, "/paused")
    page = next(e for e in out if buttons(e))
    resume = next(b for b in buttons(page) if b["text"].startswith("Resume"))
    rv = press(env, page["result"]["message_id"], resume["callback_data"])
    press(env, *confirmation(rv))
    check(by_title(env, t)[0][1] == "active", "rule not resumed")


def modify_cancel(env):
    t = env.shared.get("yearly")
    check(t, "requires civil_yearly")
    out = say(env, "/rules")
    entry = next(e for e in out if buttons(e))
    modify = [b for b in buttons(entry) if re.fullmatch(r"Modify [1-9][0-9]*", b["text"])]
    check(modify, "no Modify action")
    number = re.search(r"(\d+)\D[^\n]*" + t, entry["body"]["text"])
    target = next((b for b in modify if number and b["text"].endswith(" " + number[1])), modify[0])
    prompt = press(env, entry["result"]["message_id"], target["callback_data"])
    check(texts(prompt), "no modify prompt")
    mid, confirm, cancel, pid, _ = preview(env, f"Replace with Schedule a review {t} every year on 07-15 at 8 AM; none")
    press(env, mid, confirm)
    rows = [r for r in by_title(env, t)]
    check(any(r[1] == "active" and r[3] == "08:00:00" for r in rows), f"replacement not active: {rows}")
    out = say(env, "/rules")
    entry = next(e for e in out if buttons(e))
    cancels = [b for b in buttons(entry) if re.fullmatch(r"Cancel [1-9][0-9]*", b["text"])]
    check(cancels, "no Cancel action")
    number = re.search(r"(\d+)\D[^\n]*" + t, entry["body"]["text"])
    target = next((b for b in cancels if number and b["text"].endswith(" " + number[1])), cancels[0])
    cv = press(env, entry["result"]["message_id"], target["callback_data"])
    press(env, *confirmation(cv))
    check(not any(r[1] == "active" for r in by_title(env, t)), "rule still active after cancel")


def lunar_withheld(env):
    """Without a qualified published lunar profile the product asks for approval scope, then withholds: no rule, no
    occurrences. (Projection of qualified dates needs the published fixture pack, not staged here.)"""
    before = env.q("SELECT count(*) FROM beta.proposal")[0][0]
    out = say(env, f"Schedule L2 Moon {tag()} every Shukla Ekadashi at 6 AM for 1 hour; Purnimanta; ordinary; review; 15 minutes before",
              timeout=60)
    check(out and "first occurrence" in " ".join(texts(out)), "no first-occurrence question: %r" % texts(out))
    nxt = say(env, "automatic future occurrences", timeout=60)
    check("No unique qualified lunar profile" in " ".join(texts(nxt)) and not any(buttons(e) for e in nxt),
          "automatic lunar rule not withheld: %r" % texts(nxt))
    say(env, "What was the tithi in Delhi on 2023-12-06?", timeout=40)
    tithi = say(env, "Remind me on this tithi every year at 7 AM", timeout=60)
    check("No qualified future occurrence" in " ".join(texts(tithi)) and not any(buttons(e) for e in tithi),
          "tithi-anniversary rule not withheld: %r" % texts(tithi))
    check(env.q("SELECT count(*) FROM beta.proposal")[0][0] == before, "withheld lunar request created a rule")


def reminder_delivery(env):
    t = tag()
    due = next_minute_due()
    pid, _ = approve(env, f"Schedule L2 bell {t} on {due:%Y-%m-%d} at {due:%H:%M}; at start")
    mark = env.api.mark()
    got = env.api.wait_for(mark, lambda e: e["method"] == "sendMessage" and f"L2 bell {t} · " in e["body"].get("text", ""),
                           (due - datetime.now(IST)).total_seconds() + 90)
    check(got, "reminder never delivered")
    time.sleep(3)
    n = len([x for x in env.api.sent_texts(mark) if f"L2 bell {t} · " in x])
    check(n == 1, f"reminder delivered {n} times")
    st = env.q("SELECT s.state,s.chat,s.message FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence WHERE o.rule=%s", (pid,))
    check(len(st) == 1 and st[0][0] == "sent" and st[0][2] == got["result"]["message_id"], f"slot row {st}")
    check(env.q("SELECT count(*) FROM beta.journal_delivery_outcome WHERE outcome='sent'")[0][0] >= 1, "no journal sent outcome")
    check(env.proc.poll() is None, "worker exited")


def sent_count(env, t):
    return len([x for x in env.api.sent_texts() if t + " · " in x])


def slot_state(env, pid):
    return [r[0] for r in env.q("SELECT s.state FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence WHERE o.rule=%s", (pid,))]


def crash_before_send(env):
    """Worker SIGKILLed before the reminder is due, restarted before it is due: exactly one delivery."""
    t = tag()
    due = next_minute_due(75)
    pid, _ = approve(env, f"Schedule L2 gong {t} on {due:%Y-%m-%d} at {due:%H:%M}; at start")
    env.restart(kill=True)
    check(sent_count(env, t) == 0, "sent before due")
    mark = env.api.mark()
    got = env.api.wait_for(mark, lambda e: e["method"] == "sendMessage" and f"L2 gong {t} · " in e["body"].get("text", ""),
                           (due - datetime.now(IST)).total_seconds() + 90)
    check(got, "reminder not delivered after restart; worker log: " + env.worker_log(tail=800))
    time.sleep(8)
    check(sent_count(env, t) == 1, f"delivered {sent_count(env, t)} times")
    check(slot_state(env, pid) == ["sent"], f"slot {slot_state(env, pid)}")


def kill_after_send(env):
    """The reminder reaches Telegram, the worker dies before settling: restart must not resend."""
    t = tag()
    due = next_minute_due(60)
    pid, _ = approve(env, f"Schedule L2 drum {t} on {due:%Y-%m-%d} at {due:%H:%M}; at start")
    env.api.add_fault("deliver-kill", contains=f"L2 drum {t} · ")
    mark = env.api.mark()
    got = env.api.wait_for(mark, lambda e: e["outcome"] == "deliver-kill", (due - datetime.now(IST)).total_seconds() + 90)
    check(got, "reminder send never attempted")
    time.sleep(1)
    check(env.proc.poll() is not None, "worker survived the kill")
    state_after_kill = slot_state(env, pid)
    env.shared["kill_after_send"] = dict(slot=state_after_kill)
    env.restart(kill=False) if False else None
    env._t0 = time.time()
    env.start_worker()
    time.sleep(12)
    exited = env.proc.poll()
    slot_after = slot_state(env, pid)
    check(sent_count(env, t) == 1, f"resent: delivered {sent_count(env, t)} times")
    check(slot_after != ["pending"], f"slot returned to pending: {slot_after}")
    env.shared["kill_after_send"].update(restart_exit=exited, slot_after_restart=slot_after,
                                         log=env.worker_log(tail=300).strip().splitlines()[-1:])


def unknown_outcome(env):
    """The endpoint never answers the reminder (undelivered): unknown outcome; no automatic resend."""
    t = tag()
    due = next_minute_due(60)
    pid, _ = approve(env, f"Schedule L2 tabla {t} on {due:%Y-%m-%d} at {due:%H:%M}; at start")
    env.api.add_fault("drop", contains=f"L2 tabla {t} · ")
    mark = env.api.mark()
    got = env.api.wait_for(mark, lambda e: e["outcome"] == "dropped-undelivered", (due - datetime.now(IST)).total_seconds() + 90)
    check(got, "reminder send never attempted")
    time.sleep(8)
    state = slot_state(env, pid)
    check(state == ["uncertain"], f"slot after unanswered send: {state}")
    env._t0 = time.time()
    if env.proc.poll() is None:
        env.stop_worker()
    env.start_worker()
    time.sleep(15)
    check(sent_count(env, t) == 0, "resent after unknown outcome")
    check(slot_state(env, pid) == ["uncertain"], f"slot changed on restart: {slot_state(env, pid)}")
    env.shared["unknown_outcome"] = dict(restart_exit=env.proc.poll(), log=env.worker_log(tail=300).strip().splitlines()[-1:])


# Cases that deliberately leave the database fenced for inspection run in their own fresh environment.
ISOLATED = ("L2-FAULT-KILL-AFTER-SEND", "L2-FAULT-UNKNOWN-OUTCOME")
# Order matters: shared rules first, then real-time reminder faults (each leaves the worker in its designed state).
CASES = [
    ("L2-BIND", bind), ("L2-LOOKUP-CIVIL", lookup_civil), ("L2-LOOKUP-PANCHANG", lookup_panchang),
    ("L2-CIVIL-DAILY-APPROVE", civil_daily), ("L2-CIVIL-WEEKLY-REJECT", weekly_reject),
    ("L2-CIVIL-YEARLY-APPROVE", civil_yearly), ("L2-CIVIL-MONTHLY-APPROVE", civil_monthly),
    ("L2-PREFERENCE-OFFSETS", preference_offsets), ("L2-CLARIFY", clarify),
    ("L2-PAUSE-RESUME", pause_resume), ("L2-MODIFY-CANCEL", modify_cancel),
    ("L2-DUPLICATE-CALLBACK", duplicate_callback), ("L2-STALE-CALLBACK", stale_callback),
    ("L2-FOREIGN-ACTOR", foreign_actor), ("L2-LUNAR-WITHHELD", lunar_withheld),
    ("L2-REMINDER-DELIVERY", reminder_delivery), ("L2-CRASH-BEFORE-SEND-RESTART", crash_before_send),
    ("L2-FAULT-KILL-AFTER-SEND", kill_after_send), ("L2-FAULT-UNKNOWN-OUTCOME", unknown_outcome),
]
