"""Functional cases. Ids follow tools/uat/isolated/telegram-e2e-manifest.json where they map.

Every case sends as the scripted synthetic user through the local Bot API and asserts on the recorded Bot API
traffic plus an independent SQL read of the container."""
from datetime import datetime, timedelta
import json
from pathlib import Path
import re
import secrets
import time
from zoneinfo import ZoneInfo

from dincharya import telegram_ui as ui

from . import stage as stg
from .stage import OTHER

IST = ZoneInfo("Asia/Kolkata")


class Fail(AssertionError):
    pass


class NotRun(Exception):
    """The case cannot run now for a stated, exact reason. Reported as NOT-RUN, never as PASS."""


def check(cond, why):
    if not cond:
        raise Fail(why)


def tag():
    return "t" + secrets.token_hex(3)


# -- driver helpers -------------------------------------------------------------------------------------------
def settle(env, mark, timeout=20, quiet=None, want=1):
    """Entries sent after `mark`, once at least `want` exist and traffic has been quiet for `quiet` seconds. The quiet
    window defaults to the transport's own (`api.quiet`): live Telegram delivers an edit as a separate update after
    the callback answer, so it needs a longer window than the local endpoint."""
    quiet = getattr(env.api, "quiet", 0.8) if quiet is None else quiet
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
    check(texts(out) and not any(b["callback_data"].startswith("confirm/") for e in out for b in buttons(e)),
          "expected a clarification without a confirmation")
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
    check(out and "only the first date" in " ".join(texts(out)), "no first-date question: %r" % texts(out))
    nxt = say(env, "automatic future occurrences", timeout=60)
    check("no checked dates" in " ".join(texts(nxt)) and not any(buttons(e) for e in nxt),
          "automatic lunar rule not withheld: %r" % texts(nxt))
    say(env, "What was the tithi in Delhi on 2023-12-06?", timeout=40)
    tithi = say(env, "Remind me on this tithi every year at 7 AM", timeout=60)
    check("No checked date is available" in " ".join(texts(tithi)) and not any(buttons(e) for e in tithi),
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
    until = time.monotonic() + 30                                    # the worker commits the outcome after the send
    while slot_state(env, pid) == ["sending"] and time.monotonic() < until:
        time.sleep(0.5)
    st = env.q("SELECT s.state,s.chat,s.message FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence WHERE o.rule=%s", (pid,))
    check(len(st) == 1 and st[0][0] == "sent", f"slot row {st}")
    if getattr(env.api, "same_message_ids", True):
        # local endpoint: the delivered message id is the bot's id, so the slot binds to exactly the observed message
        check(st[0][2] == got["result"]["message_id"], f"slot row {st}")
    else:
        # live: the user's id differs from the bot's; the slot binds to the test user's chat and to the journal's sent
        # outcome for the same bot-side message (exactly one delivery observed above)
        check(st[0][1] == stg.OWNER and st[0][2] > 0, f"slot row {st} not bound to the test user {stg.OWNER}")
        check(env.q("SELECT count(*) FROM beta.journal_delivery_outcome WHERE outcome='sent' AND chat=%s AND message=%s",
                    (st[0][1], st[0][2]))[0][0] == 1, f"no journal sent outcome for slot message {st}")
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


BOOKKEEPING = ("slot", "attempt", "journal_delivery_reservation", "journal_delivery_outcome", "journal_intent",
               "journal_operation")


def bookkeeping(env):
    """Delivery bookkeeping as an independent SQL read: slots, attempts, reservations, outcomes, journal operations."""
    out = {t: sorted(map(str, env.q(f"SELECT * FROM beta.{t}"))) for t in BOOKKEEPING}
    out["recording_ready"] = env.q("SELECT beta.recording_ready()")[0][0]
    return out


def wait_exit(env, timeout=40):
    deadline = time.monotonic() + timeout
    while env.proc.poll() is None and time.monotonic() < deadline:
        time.sleep(0.2)
    return env.proc.poll()


INSPECTION = ("InvalidTransition", "Unresolved journal operations require inspection")   # a 'sending' slot, unsettled journal
RECORDING = ("RuntimeError", "Release requires inspection")                             # beta.recording_ready() is false


def restart_fenced(env, t, before, reason):
    """Restart over a database holding an unresolved delivery: the product must refuse for the specific reason, leave
    every attempt, reservation and slot byte-for-byte untouched and send nothing."""
    mark = env.api.mark()
    env._t0 = time.time()
    env.start_worker()
    code = wait_exit(env)
    check(code not in (None, 0), f"restarted worker did not stop fail-closed (exit {code})")
    cause = env.worker_cause()
    check(cause and cause.split(":")[0].endswith(reason[0]) and reason[1] in cause,
          f"restart stopped for the wrong reason: {cause!r}; log: {env.worker_log(tail=400)!r}")
    check(env.worker_log(tail=600).strip().splitlines()[-1].startswith("Daily release stopped"), "no fail-closed stop line")
    after = bookkeeping(env)
    check(after == before, "restart changed attempts, reservations or slots: " + repr(
        {k: (before[k], after[k]) for k in before if before[k] != after[k]}))
    check(not env.api.since(mark), "restarted worker sent traffic: %r" % [e["method"] for e in env.api.since(mark)])
    check(sent_count(env, t) in (0, 1), "unexpected delivery count")
    return code, cause


def kill_after_send(env):
    """The reminder reaches Telegram, the worker dies before settling: restart must not resend and must stop for the
    journal inspection requirement (a sending slot with an unsettled journal operation)."""
    t = tag()
    due = next_minute_due(60)
    pid, _ = approve(env, f"Schedule L2 drum {t} on {due:%Y-%m-%d} at {due:%H:%M}; at start")
    env.api.add_fault("deliver-kill", contains=f"L2 drum {t} · ")
    mark = env.api.mark()
    got = env.api.wait_for(mark, lambda e: e["outcome"] == "deliver-kill", (due - datetime.now(IST)).total_seconds() + 90)
    check(got, "reminder send never attempted")
    time.sleep(1)
    check(env.proc.poll() is not None, "worker survived the kill")
    check(slot_state(env, pid) == ["sending"], f"slot after kill: {slot_state(env, pid)}")
    before = bookkeeping(env)
    check(before["recording_ready"] is False, "recording_ready() true with an in-flight send")
    check(len(before["journal_delivery_reservation"]) == 1 and not before["journal_delivery_outcome"],
          "expected one reservation and no outcome: %r" % before)
    check(sent_count(env, t) == 1, "the killed send did not reach the user once")
    code, cause = restart_fenced(env, t, before, INSPECTION)
    check(sent_count(env, t) == 1, f"resent: delivered {sent_count(env, t)} times")
    env.shared["kill_after_send"] = dict(slot=slot_state(env, pid), restart_exit=code, cause=cause)


def unknown_outcome(env):
    """The endpoint never answers the reminder (undelivered): unknown outcome. The worker stops itself for the
    delivery-inspection requirement; the slot is uncertain; a restart is refused and nothing is resent."""
    t = tag()
    due = next_minute_due(60)
    pid, _ = approve(env, f"Schedule L2 tabla {t} on {due:%Y-%m-%d} at {due:%H:%M}; at start")
    env.api.add_fault("drop", contains=f"L2 tabla {t} · ")
    mark = env.api.mark()
    got = env.api.wait_for(mark, lambda e: e["outcome"] == "dropped-undelivered", (due - datetime.now(IST)).total_seconds() + 90)
    check(got, "reminder send never attempted")
    code = wait_exit(env, 30)
    check(code not in (None, 0), f"worker kept running after an unknown outcome (exit {code})")
    cause = env.worker_cause()
    check(cause and cause.split(":")[0].endswith("InvalidTransition") and "Journaled delivery requires inspection" in cause,
          f"worker stopped for the wrong reason: {cause!r}")
    state = slot_state(env, pid)
    check(state == ["uncertain"], f"slot after unanswered send: {state}")
    before = bookkeeping(env)
    check(before["recording_ready"] is False, "recording_ready() true with an uncertain delivery")
    code2, cause2 = restart_fenced(env, t, before, RECORDING)
    check(sent_count(env, t) == 0, "resent after unknown outcome")
    check(slot_state(env, pid) == ["uncertain"], f"slot changed on restart: {slot_state(env, pid)}")
    env.shared["unknown_outcome"] = dict(stop_cause=cause, restart_exit=code2, restart_cause=cause2)


def rule_button(env, t, kind):
    """(message id, callback data) of the `kind` (Pause, Modify, Cancel, ...) action of the rule titled `t` on /rules."""
    out = say(env, "/rules")
    entry = next((e for e in out if buttons(e) and t in e["body"]["text"]), None)
    check(entry, "rule %s not listed on /rules: %r" % (t, texts(out)))
    number = re.search(r"(\d+)\D[^\n]*" + t, entry["body"]["text"])
    wanted = [b for b in buttons(entry) if re.fullmatch(kind + r" [1-9][0-9]*", b["text"])]
    target = next((b for b in wanted if number and b["text"].endswith(" " + number[1])), None)
    check(target, f"no {kind} action for the rule; buttons: {[b['text'] for b in buttons(entry)]}")
    return entry["result"]["message_id"], target["callback_data"]


def journal_operations(env):
    return env.q("SELECT count(*) FROM beta.journal_operation")[0][0]


def conflict_override(env):
    """A request overlapping an approved occurrence discloses the conflict; cancel declines, approve overrides once."""
    t = tag()
    approve(env, f"Schedule L2 partner {t} tomorrow at 9:00 PM for 30 minutes; none")
    # declined: the disclosure offers approve / inspect / cancel and cancelling leaves the new rule inactive
    out = say(env, f"Schedule L2 clash {t} tomorrow at 9:15 PM for 30 minutes; none")
    page = next((e for e in out if e["method"] == "sendMessage" and any(b["callback_data"].startswith("approve|") for b in buttons(e))), None)
    check(page, "no conflict disclosure with an approve control: %r" % texts(out))
    check(f"L2 partner {t}" in page["body"]["text"] and "Conflicts" in page["body"]["text"], "disclosure omits the conflicting partner")
    actions = {b["callback_data"].split("|")[0] for b in buttons(page)}
    check({"approve", "inspect", "cancel"} <= actions, f"disclosure controls {actions}")
    offer = next(b["callback_data"] for b in buttons(page) if b["callback_data"].startswith("approve|")).split("|")[1]
    clash = by_title(env, f"L2 clash {t}")
    check(len(clash) == 1 and clash[0][1] != "active", f"a conflicting rule became active before approval: {clash}")
    check(not occurrences(env, clash[0][0]), "occurrence created before the override")
    check(env.q("SELECT state FROM beta.override_offer WHERE id=%s", (offer,)) == [("offered",)], "offer not in offered state")
    mid = page["result"]["message_id"]
    ops = journal_operations(env)
    done = press(env, mid, f"approve|{offer}|1", timeout=30)
    check(any("Saved at the same time as the overlapping" in x for x in texts(done)), "no override acknowledgement: %r" % texts(done))
    check(rule(env, clash[0][0])[0] == "active" and len(occurrences(env, clash[0][0])) == 1, "override did not activate exactly one occurrence")
    check(env.q("SELECT state FROM beta.override_offer WHERE id=%s", (offer,)) == [("consumed",)], "offer not consumed")
    check(journal_operations(env) == ops + 1, "override did not record exactly one journal operation")
    # replay: no second effect
    again = press(env, mid, f"approve|{offer}|1", timeout=8)
    check(len(occurrences(env, clash[0][0])) == 1 and journal_operations(env) == ops + 1, "replayed approval changed state")
    check(not any("Saved at the same time" in x for x in texts(again)), "replayed approval re-applied the override")
    # declined path on a second overlapping request
    out = say(env, f"Schedule L2 second {t} tomorrow at 9:20 PM for 30 minutes; none")
    page2 = next((e for e in out if any(b["callback_data"].startswith("cancel|") for b in buttons(e))), None)
    check(page2, "second overlap not disclosed: %r" % texts(out))
    press(env, page2["result"]["message_id"], next(b["callback_data"] for b in buttons(page2) if b["callback_data"].startswith("cancel|")))
    second = by_title(env, f"L2 second {t}")
    check(second and all(r[1] != "active" for r in second) and not any(occurrences(env, r[0]) for r in second),
          f"declined override left an active rule: {second}")


def slow_duplicates(env):
    """A slow Bot API (answers delayed 2.5 s, inside the 4 s client timeout) with repeated confirm presses and repeated
    commands while the first is in flight: one operation, no duplicate effect, worker keeps serving."""
    t = tag()
    mid, confirm, cancel, pid, _ = preview(env, f"Schedule a slow {t} tomorrow at 4:15 PM; none")
    ops = journal_operations(env)
    env.api.add_fault("delay", method="editMessageText", contains="", seconds=2.5)
    mark = env.api.mark()
    for _ in range(3):
        env.api.user_press(mid, confirm)
    env.api.user_send("/help")
    done = settle(env, mark, timeout=40, quiet=2.5, want=3)
    check(any(e["outcome"] == "delayed" for e in env.api.log[mark:]), "the delay fault was not exercised")
    check(rule(env, pid)[0] == "active" and len(occurrences(env, pid)) == 1 and len(by_title(env, t)) == 1,
          "repeated confirm created more than one active rule/occurrence")
    check(journal_operations(env) == ops + 1, f"expected exactly one approval operation, got {journal_operations(env) - ops}")
    confirmed = [x for x in texts(done) if x.startswith("Confirmed")]
    check(len(confirmed) == 1, f"expected one confirmation edit, got {confirmed}")
    check(sum(1 for x in texts(done) if "Schedule" in x and "Help" not in x and "help" not in x.lower()) <= 1, "unexpected extra replies")
    check(unsettled(env) == 0, "a UI call was left unsettled")
    # the same for a rule action: Cancel from /rules, confirm pressed repeatedly with a slow edit
    cmid, cdata = rule_button(env, t, "Cancel")
    pv = press(env, cmid, cdata)
    pmid, pconfirm = confirmation(pv)
    ops = journal_operations(env)
    env.api.add_fault("delay", method="editMessageText", contains="", seconds=2.5)
    mark = env.api.mark()
    for _ in range(3):
        env.api.user_press(pmid, pconfirm)
    settle(env, mark, timeout=40, quiet=2.5, want=3)
    check(by_title(env, t)[0][1] == "cancelled" and not occurrences(env, pid), "slow repeated cancel did not cancel exactly once")
    check(journal_operations(env) == ops + 1, f"expected one cancel operation, got {journal_operations(env) - ops}")
    check(unsettled(env) == 0 and env.proc.poll() is None, "worker stopped or left an unsettled call")


def disconnect_restore(env):
    """Bot API unreachable when the reminder is due, then restored. Observed product behaviour: the worker stops
    on the transport error with the exit code that makes the host start it again, the slot stays pending (nothing reserved or
    attempted), and a restart after restoration delivers exactly once."""
    t = tag()
    due = next_minute_due(60)
    pid, _ = approve(env, f"Schedule L2 sitar {t} on {due:%Y-%m-%d} at {due:%H:%M}; at start")
    time.sleep(max(0, (due - datetime.now(IST)).total_seconds() - 12))
    before = bookkeeping(env)
    env.api.outage()
    try:
        code = wait_exit(env, 40)
        check(code not in (None, 0), f"worker kept running with the endpoint unreachable (exit {code})")
        cause = env.worker_cause()
        check(cause and cause.startswith("httpx.ConnectError"), f"worker stopped for the wrong reason: {cause!r}")
        check(code == 75 and "Daily release stopped: ConnectError" in env.worker_log(tail=600).splitlines(), f"no stop line, or exit {code}")
        time.sleep(max(0, (due - datetime.now(IST)).total_seconds()) + 8)    # past the due minute, still unreachable
    finally:
        env.api.resume()
    held = bookkeeping(env)
    check(slot_state(env, pid) == ["pending"], f"slot while unreachable: {slot_state(env, pid)}")
    check(held["journal_delivery_reservation"] == before["journal_delivery_reservation"] and not held["journal_delivery_outcome"],
          "a delivery attempt was recorded while the endpoint was unreachable")
    check(sent_count(env, t) == 0, "delivered while unreachable")
    mark = env.api.mark()
    env._t0 = time.time()
    env.start_worker()
    env.wait_ready()
    got = env.api.wait_for(mark, lambda e: e["method"] == "sendMessage" and f"L2 sitar {t} · " in e["body"].get("text", ""), 60)
    check(got, "reminder not delivered after the endpoint was restored; log: " + env.worker_log(tail=500))
    time.sleep(8)
    check(sent_count(env, t) == 1, f"delivered {sent_count(env, t)} times")
    check(slot_state(env, pid) == ["sent"], f"slot after restore: {slot_state(env, pid)}")
    env.shared["disconnect"] = dict(cause=cause, exit=code)


# -- qualified lunar scheduling (reviewed fixture, published into the disposable database) ----------------------------
LUNAR_PROFILE = "incident/purnimanta-11"
LUNAR_HOUR = 6


def lunar_days():
    """Selected Shukla Ekadashi days of the digest-verified reviewed profile (no application code involved)."""
    from tools.uat.isolated import lunar_fixture as fx
    repo = Path(__file__).resolve().parents[2]
    _, _, files = fx.load(repo)
    profile = json.loads(files[f"{LUNAR_PROFILE}.profile"])
    return fx.selected_days(profile), profile["end"]


def lunar_upcoming(now=None):
    """Selected days whose 06:00 IST start is still ahead of `now`."""
    now = now or datetime.now(IST)
    days, _ = lunar_days()
    return [d for d in days if datetime.fromisoformat(d).replace(hour=LUNAR_HOUR, tzinfo=IST) > now + timedelta(seconds=30)]


def lunar_precheck(now=None):
    """None when the case can run now, else the exact reason. The worker has no injectable clock and uses real time, so the
    expectation is derived from the reviewed forecast against the real clock. The only bound is the data: once fewer than
    two reviewed selected days remain ahead, the pack no longer exercises automatic scheduling."""
    now = now or datetime.now(IST)
    days, end = lunar_days()
    ahead = lunar_upcoming(now)
    if len(ahead) < 2:
        return (f"the reviewed forecast of {LUNAR_PROFILE} (selected days {days[0]}..{days[-1]}, profile ends {end}) has "
                f"{len(ahead)} selected day(s) ahead of {now:%Y-%m-%d %H:%M} IST; the case needs at least 2")
    return None


def lunar_schedule(env):
    """Reviewed lunar profile published into the disposable database: schedule, approve, inspect and cancel."""
    t = tag()
    before_days = lunar_upcoming()
    out = say(env, f"Schedule L2 Moon {t} every Shukla Ekadashi at 6 AM for 1 hour; Purnimanta; ordinary; review; 15 minutes before", timeout=60)
    check(out and "only the first date" in " ".join(texts(out)), "no first-date question: %r" % texts(out))
    out = say(env, "automatic future occurrences", timeout=60)
    page = next((e for e in out if e["method"] == "sendMessage" and buttons(e)), None)
    check(page, "no lunar preview with controls: %r" % texts(out))
    body = page["body"]["text"]
    after_days = lunar_upcoming()
    firsts = {before_days[0], after_days[0]}
    shown = {d for d in firsts if ui.day(datetime.fromisoformat(d)) in body}
    check(shown and "scheduled automatically" in body and "reviewed astronomical calculation" in body,
          f"preview does not show the reviewed first occurrence {sorted(firsts)}: {body!r}")
    confirm = next(b["callback_data"] for b in buttons(page) if b["callback_data"].startswith("confirm/"))
    pid = confirm.split("/", 1)[1]
    done = press(env, page["result"]["message_id"], confirm)
    check(any("Confirmed" in x for x in texts(done)), "no confirmation: %r" % texts(done))
    state, freq, at, offs, _ = rule(env, pid)
    check((state, at, sorted(offs)) == ("active", "06:00:00", [15]), f"rule {state, freq, at, offs}")
    starts = [r[0].astimezone(IST) for r in occurrences(env, pid)]
    got = [s.date().isoformat() for s in starts]
    check(got in (before_days, after_days), f"materialized {got}, reviewed forecast ahead {before_days} / {after_days}")
    check(all((s.hour, s.minute) == (LUNAR_HOUR, 0) for s in starts), "occurrence not at 06:00 IST")
    check(env.q("SELECT count(*) FROM beta.lunar_generic_rule WHERE rule=%s", (pid,))[0][0] == 1, "no lunar rule binding")
    slots = env.q("SELECT count(*) FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence WHERE o.rule=%s", (pid,))[0][0]
    check(slots == len(starts), f"{slots} slots for {len(starts)} occurrences")
    listing = say(env, "/rules")
    check(any(t in x and "Every lunar month at 6:00 AM" in x for x in texts(listing)), "rule not inspectable on /rules: %r" % texts(listing))
    if env.pg.m4:                               # the current schema: a paused lunar schedule is listed, only to be cancelled
        press(env, *confirmation(press(env, *rule_button(env, t, "Pause"))))
        check(by_title(env, t)[0][1] == "paused" and not occurrences(env, pid), "lunar rule not paused")
        paused = next(e for e in say(env, "/rules paused") if t in e["body"]["text"])
        check([b["text"] for b in buttons(paused)] == [f"Cancel {by_title(env, t)[0][5]}"], f"paused lunar buttons {buttons(paused)}")
        cmid, cdata = paused["result"]["message_id"], buttons(paused)[0]["callback_data"]
    else:
        cmid, cdata = rule_button(env, t, "Cancel")
    pv = press(env, cmid, cdata)
    press(env, *confirmation(pv))
    check(by_title(env, t)[0][1] == "cancelled" and not occurrences(env, pid), "lunar rule not cancelled")


# -- PAN-15: the owner's Ekadashi requests of 12 December, with both adjacent calendar periods published ---------------
PAN15 = tuple(f"{window}/purnimanta-{ordinal}" for window in ("incident", "forecast") for ordinal in (11, 26))


def pan15_dates(now=None):
    """(Shukla days, Krishna days, first covered day, end) still ahead at 06:00 IST in the earliest reviewed period where
    both have one, read from the digest-verified files. None when neither period has a pair left."""
    from tools.uat.isolated import lunar_fixture as fx
    now = (now or datetime.now(IST)) + timedelta(seconds=30)
    _, _, files = fx.load(Path(__file__).resolve().parents[2])
    for shukla, krishna in (PAN15[:2], PAN15[2:]):
        profiles = [json.loads(files[f"{name}.profile"]) for name in (shukla, krishna)]
        ahead = [[d for d in fx.selected_days(p)
                  if now < datetime.fromisoformat(d).replace(hour=6, tzinfo=IST) < now + timedelta(days=400)] for p in profiles]
        if all(ahead):
            return (*ahead, profiles[0]["first"], profiles[0]["end"])
    return None


def pan15_precheck(now=None):
    return None if pan15_dates(now) else "the reviewed calendar files have no Shukla and Krishna Ekadashi pair ahead"


def pan15_request(env, text):
    """The two-message conversation; a calendar question is answered when no preference is saved. Returns the preview."""
    out = say(env, text, timeout=60)
    check(out and "later dates automatically too?" in " ".join(texts(out)), "no approval question: %r" % texts(out))
    out = say(env, "automatic future occurrences", timeout=60)
    if any("Choose Purnimanta or Amanta" in x for x in texts(out)):
        out = say(env, "Purnimanta; ordinary", timeout=60)
    page = next((e for e in out if e["method"] == "sendMessage" and buttons(e)), None)
    check(page, "no preview: %r" % texts(out))
    return page["result"]["message_id"], next(b["callback_data"] for b in buttons(page) if
                                              b["callback_data"].startswith("confirm/")), page["body"]["text"]


def pan15_journey(env, reach="31 December 2027"):
    """One request for every Ekadashi, then Shukla and Krishna separately. All dates come from the reviewed files. `reach`: the last
    published day."""
    def created(mid, confirm, expected):
        done = press(env, mid, confirm)
        check(any("Confirmed" in x for x in texts(done)), "no confirmation: %r" % texts(done))
        pid = confirm.split("/", 1)[1]
        starts = [r[0].astimezone(IST) for r in occurrences(env, pid)]
        check([f"{s:%Y-%m-%d %H:%M}" for s in starts] == [f"{d} 06:00" for d in sorted(expected)],
              f"created {starts}, reviewed {sorted(expected)}")
        return pid

    def cancelled(title, pid):
        press(env, *confirmation(press(env, *rule_button(env, title, "Cancel"))))
        check(rule(env, pid)[0] == "cancelled" and not occurrences(env, pid), f"{title} not cancelled")

    def day(text):
        return ui.day(datetime.fromisoformat(text))

    shukla, krishna, first, end = pan15_dates()
    last = ui.long_day(datetime.fromisoformat(end) - timedelta(days=1))
    until = f"scheduled automatically until {last}"
    if getattr(env.pg, "m4", False):        # the rule continues by itself, so the preview names the last published day
        until = f"scheduled automatically, for now until {reach}"
    mid, confirm, body = pan15_request(env, "Schedule UAT-M Yoga every Ekadashi at 6 AM for 1 hour")
    for want in ("Shukla", "Krishna", day(shukla[0]), day(krishna[0]), until, "reviewed astronomical calculation"):
        check(want in body, f"{want!r} not in the preview: {body!r}")
    cancelled("uat-m yoga", created(mid, confirm, shukla + krishna))
    rules = []
    for name, dates in (("Shukla", shukla), ("Krishna", krishna)):
        mid, confirm, body = pan15_request(
            env, f"Schedule UAT-M {name} every {name} Ekadashi at 6 AM for 1 hour; Purnimanta; ordinary; review")
        for want in (day(dates[0]), until):
            check(want in body, f"{want!r} not in the {name} preview: {body!r}")
        rules.append((f"uat-m {name.lower()}", created(mid, confirm, dates)))
    for title, pid in rules:
        cancelled(title, pid)


def lunar_pan15(env):
    pan15_journey(env)
    # A rule ends with its period. The next period can be reserved now with the exact profile (LUNAR-PUBLICATION.md).
    if pan15_dates()[2] == "2026-12-04":
        out = say(env, f"/lunar-rule {env.lunar_pins[PAN15[2]]} auto 06:00 UAT-M Next; duration 60", timeout=60)
        page = next((e for e in out if e["method"] == "sendMessage" and buttons(e)), None)
        check(page and "18 Mar 2027" in page["body"]["text"] and "until 31 December 2027" in page["body"]["text"],
              "no preview for the next period: %r" % texts(out))
        press(env, page["result"]["message_id"], buttons(page)[0]["callback_data"])
        check(len(occurrences(env, by_title(env, "UAT-M Next")[0][0])) == 10, "next period not reserved")
    # The owner's read-only check, on a database that holds only these four of the 120 profiles.
    import runpy
    tool = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/lunar-coverage.py"))
    env.admin.execute("ALTER ROLE personal_backup LOGIN")
    report = tool["read"](env.pg.name)
    check([(w["first_day"], w["end_day"], w["rules"], w["reviewed"]) for w in report["windows"]]
          == [("2026-12-04", "2027-03-16", 2, 2), ("2027-03-16", "2028-01-01", 2, 2)], f"coverage {report}")
    check(tool["decide"](report, rules=2)[0] in ("valid", "refresh") and tool["decide"](report)[0] == "publish",
          f"coverage verdict {tool['decide'](report, rules=2)}")


# Cases that deliberately leave the database fenced for inspection run in their own fresh environment.
ISOLATED = ("L2-FAULT-KILL-AFTER-SEND", "L2-FAULT-UNKNOWN-OUTCOME", "L2-DISCONNECT-RESTORE", "L2-LUNAR-SCHEDULE",
            "L2-LUNAR-PAN15", "LUNAR-REVIEWED-FILES")
# Per-case environment options and prechecks (a precheck returns None or the exact reason the case cannot run now).
ENV_OPTIONS = {"L2-LUNAR-SCHEDULE": dict(lunar=(LUNAR_PROFILE,)), "L2-LUNAR-PAN15": dict(lunar=PAN15),
               "LUNAR-REVIEWED-FILES": dict(lunar=PAN15)}
PRECHECKS = {"L2-LUNAR-SCHEDULE": lunar_precheck, "L2-LUNAR-PAN15": pan15_precheck, "LUNAR-REVIEWED-FILES": pan15_precheck}
# Order matters: shared rules first, then real-time reminder faults (each leaves the worker in its designed state).
CASES = [
    ("L2-BIND", bind), ("L2-LOOKUP-CIVIL", lookup_civil), ("L2-LOOKUP-PANCHANG", lookup_panchang),
    ("L2-CIVIL-DAILY-APPROVE", civil_daily), ("L2-CIVIL-WEEKLY-REJECT", weekly_reject),
    ("L2-CIVIL-YEARLY-APPROVE", civil_yearly), ("L2-CIVIL-MONTHLY-APPROVE", civil_monthly),
    ("L2-PREFERENCE-OFFSETS", preference_offsets), ("L2-CLARIFY", clarify),
    ("L2-PAUSE-RESUME", pause_resume), ("L2-MODIFY-CANCEL", modify_cancel),
    ("L2-DUPLICATE-CALLBACK", duplicate_callback), ("L2-STALE-CALLBACK", stale_callback),
    ("L2-CONFLICT-OVERRIDE", conflict_override), ("L2-SLOW-DUPLICATES", slow_duplicates),
    ("L2-FOREIGN-ACTOR", foreign_actor), ("L2-LUNAR-WITHHELD", lunar_withheld),
    ("L2-REMINDER-DELIVERY", reminder_delivery), ("L2-CRASH-BEFORE-SEND-RESTART", crash_before_send),
    ("L2-FAULT-KILL-AFTER-SEND", kill_after_send), ("L2-FAULT-UNKNOWN-OUTCOME", unknown_outcome),
    ("L2-DISCONNECT-RESTORE", disconnect_restore), ("L2-LUNAR-SCHEDULE", lunar_schedule),
    ("L2-LUNAR-PAN15", lunar_pan15),
]
