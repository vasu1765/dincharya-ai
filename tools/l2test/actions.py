"""Changes from the app (docs/engineering/m12/WRITES.md), against the real bot, database and journal and the simulated Telegram. The
service's side is its own code on its own login; only HTTP is left out, which tests/test_api_actions.py covers."""
from contextlib import contextmanager
from datetime import datetime, timedelta
import hashlib
import json
import time
from uuid import uuid4

from dincharya import actions
from dincharya.api import acting
from dincharya.api.reader import Reader
from .api import observer
from .cases import PAN15, approve, check, next_minute_due, occurrences, pan15_precheck
from .ux import IST, ask, at, change_date, clean, starts, tag, tap


@contextmanager
def app(env):
    with observer(env) as conn:
        conn.autocommit = True
        yield Reader(conn, *conn.execute("SELECT * FROM beta.reader_scope()").fetchone())


def act(env, kind, fields=None, *, key=None, wait=6):
    """One tap on the phone: the same way as POST /v1/actions."""
    asked = acting.read(dict(id=key or str(uuid4()), kind=kind, fields=fields or {}))
    with app(env) as source:
        return acting.submit(source, *asked, wait=wait)


def raw(env, kind, body, *, key=None, seconds=60):
    """Hand in without waiting, past the check of the fields."""
    from psycopg.types.json import Jsonb
    key = key or str(uuid4())
    with app(env) as source:
        return key, source.value("beta.app_submit", key, kind, Jsonb(body), seconds)


def result(env, key, timeout=10):
    until = time.monotonic() + timeout
    while True:
        with app(env) as source:
            found = acting.shown(source, key)
        if found["state"] != "waiting" or time.monotonic() > until:
            return found
        time.sleep(0.05)


def inbox(env):
    """Handed in once, answered once, also for a kind that this bot does not know."""
    began = time.monotonic()
    key, state = raw(env, "future.kind", {"a": 1})
    found = result(env, key)
    check(state == "new" and found["refusal"]["code"] == "unsupported", str(found))
    check(time.monotonic() - began < 2, f"took {time.monotonic() - began:.1f} s")
    check(raw(env, "future.kind", {"a": 1}, key=key)[1] == "same" and raw(env, "future.kind", {"a": 2}, key=key)[1] == "mismatch", "one id, one request")
    check(env.q("SELECT attempts,state FROM beta.app_action WHERE id=%s", (key,)) == [(1, "refused")], "one attempt")
    with app(env) as source:
        check(acting.shown(source, uuid4()) is None, "an unknown id")


def bot_off(env):
    """While the bot does not run nothing is handed in; an answer that exists can still be read."""
    key, _ = raw(env, "future.kind", {})
    result(env, key)
    env.stop_worker()
    before = env.q("SELECT count(*) FROM beta.app_action")
    check(raw(env, "future.kind", {})[1] == "off" and env.q("SELECT count(*) FROM beta.app_action") == before, "stored while off")
    check(raw(env, "future.kind", {}, key=key)[1] == "same", "the old answer")


def done(found, kind="preview"):
    check(found["state"] == "done" and found["result"]["type"] == kind, str(found))
    return found["result"]


def refused(found, code, preview=False):
    check(found["state"] == "refused" and found["refusal"]["code"] == code and ("preview" in found["refusal"]) == preview, f"{code}: {found}")
    return found["refusal"].get("preview")


def confirm(env, shown, *, key=None, wait=6):
    return act(env, "preview.confirm", {name: shown[name] for name in ("preview_id", "revision", "digest")}, key=key, wait=wait)


def facts(env, rule):
    with app(env) as source:
        return source.rows("beta.app_rules", rule)[0][0]


def make(env, name, at, repeat=None, **more):
    """A saved schedule, made in the app."""
    found = done(confirm(env, done(act(env, "schedule.create", dict(title=name, time=at, repeat=repeat or {"kind": "daily"}, **more)))), "saved")
    check(found["outcome"] == "created", str(found))
    return found["schedule_id"]


def ahead(days):
    return str(datetime.now(IST).date() + timedelta(days=days))


def quiet_telegram(env, mark):
    """Nothing of the app reaches Telegram."""
    found = [entry["body"].get("text") for entry in env.api.since(mark)]
    check(found == [], f"Telegram got {found}")


def create(env):
    """Every kind of repeat: preview, its fields, confirmation, the saved schedule, and both channels show it."""
    mark = env.api.mark()
    for n, repeat in enumerate((
            {"kind": "once", "date": ahead(3)}, {"kind": "daily"}, {"kind": "daily", "interval": 3}, {"kind": "weekly", "weekdays": [2]}, {"kind": "weekly", "weekdays": [1, 4], "interval": 2},
            {"kind": "monthly", "days": [31], "short_months": "clamp"}, {"kind": "monthly", "ordinals": [{"nth": -1, "weekday": 5}], "until": ahead(300)},
            {"kind": "yearly", "from": "1990-05-06"})):
        name, at = f"Plan {tag()}", f"{n + 3:02d}:0{n + 1}"
        shown = done(act(env, "schedule.create", dict(title=name, time=at, repeat=repeat, duration_minutes=7, reminders_before=[5, 60])))
        after = shown["after"]
        check((shown["operation"], shown["before"], shown["can_confirm"], shown["overlaps"]) == ("create", None, True, []), str(shown))
        check((after["title"], after["time"], after["duration_minutes"], after["reminders_before"]) == (name, at, 7, [5, 60]) and name in shown["text"], str(shown))
        asked = {**repeat, "from": after["first"][:10]} if "from" in repeat else repeat          # the first date, from which it is stored, not the year of birth
        check(all(after["repeat"].get(field) == value for field, value in asked.items()), f"{repeat} became {after['repeat']}")
        check(after["first"] == after["dates"][0] and datetime.fromisoformat(after["first"]) > datetime.now(IST), str(after))
        kept = done(confirm(env, shown), "saved")
        check(kept["outcome"] == "created" and facts(env, kept["schedule_id"])["state"] == "active", str(kept))
        check(env.q("SELECT beta.origin_of(request_id) FROM beta.proposal WHERE id=%s", (kept["schedule_id"],)) == [("android",)], "origin")
        check(occurrences(env, kept["schedule_id"]), "no dates")
    quiet_telegram(env, mark)
    ask(env, f"/rules {name}", name)


def form_errors(env):
    """What no calendar can hold never reaches the bot."""
    good = dict(title="Yoga", time="07:30", repeat={"kind": "daily"})
    for change, word in (({"time": "7:30"}, "time"), ({"title": " "}, "title"), ({"repeat": {"kind": "hourly"}}, "repeat.kind"), ({"repeat": {"kind": "weekly"}}, "weekdays"),
                         ({"repeat": {"kind": "monthly", "days": [31]}}, "repeat"), ({"duration_minutes": 0}, "duration_minutes"), ({"reminders_before": [-1]}, "reminders_before"), ({"colour": 1}, "colour")):
        try:
            act(env, "schedule.create", good | change)
        except actions.Invalid as problem:
            check(word in str(problem), str(problem))
        else:
            raise AssertionError(f"accepted {change}")
    refused(act(env, "schedule.create", dict(title="Yoga", time="07:30", repeat={"kind": "once", "date": ahead(-2)})), "past")


def defaults(env):
    """What the form leaves out comes from Settings; an explicit "none" does not."""
    shown = done(act(env, "settings.change", dict(revision=settings_revision(env), values=dict(usual_minutes=25, reminders_before=[10], morning_message="06:15"))))
    check(shown["operation"] == "settings" and shown["after"] == dict(usual_minutes=25, reminders_before=[10], morning_message="06:15"), str(shown))
    done(confirm(env, shown), "saved")
    ask(env, "/settings", "25 min", "10 min before", "6:15 AM")
    with_usual = done(act(env, "schedule.create", dict(title="Usual", time="04:10", repeat={"kind": "daily"})))["after"]
    check((with_usual["duration_minutes"], with_usual["reminders_before"]) == (25, [10]), str(with_usual))
    without = done(act(env, "schedule.create", dict(title="Bare", time="04:10", repeat={"kind": "daily"}, duration_minutes=None, reminders_before=[])))["after"]
    check((without["duration_minutes"], without["reminders_before"]) == (None, []), str(without))
    refused(act(env, "settings.change", dict(revision=settings_revision(env), values=dict(usual_minutes=25))), "unchanged")
    new = refused(act(env, "settings.change", dict(revision=0, values=dict(usual_minutes=None, reminders_before=None))), "changed", preview=True)
    done(confirm(env, new), "saved")


def settings_revision(env):
    with app(env) as source:
        return source.rows("beta.ui_preferences", None)[0][1]


def edit(env):
    """Change, pause, resume and cancel, with the other channel looking on."""
    name, at = f"Edit {tag()}", "02:11"
    rule = make(env, name, at, duration_minutes=10, reminders_before=[5])
    shown = done(act(env, "schedule.change", dict(schedule_id=rule, revision=1, time="02:41")))
    check((shown["operation"], shown["before"]["time"], shown["after"]["time"], shown["after"]["duration_minutes"], shown["after"]["reminders_before"]) == ("change", at, "02:41", 10, [5]), str(shown))
    kept = done(confirm(env, shown), "saved")
    new = kept["schedule_id"]
    check(kept["outcome"] == "changed" and new != rule and facts(env, rule)["state"] == "cancelled", str(kept))
    refused(act(env, "schedule.cancel", dict(schedule_id=rule, revision=1)), "not_found")
    for action, outcome, state in (("pause", "paused", "paused"), ("resume", "resumed", "active")):
        shown = done(act(env, f"schedule.{action}", dict(schedule_id=new, revision=facts(env, new)["revision"])))
        kept = done(confirm(env, shown), "saved")
        check(kept["outcome"] == outcome and facts(env, new)["state"] == state and kept["revision"] == shown["revision"] + 1, str(kept))
    refused(act(env, "schedule.resume", dict(schedule_id=new, revision=kept["revision"])), "unchanged")
    stale = refused(act(env, "schedule.cancel", dict(schedule_id=new, revision=1)), "changed", preview=True)
    check(stale["revision"] == kept["revision"], str(stale))
    check(done(confirm(env, stale), "saved")["outcome"] == "cancelled" and facts(env, new)["state"] == "cancelled", "cancel")
    clean(env)


def one_date(env):
    """Skip, move, and put both back; the same move again; a pause in between brings nothing twice."""
    name = f"Date {tag()}"
    rule = make(env, name, "02:07", reminders_before=[15])
    day, moved = f"{ahead(4)}T02:07:00+05:30", f"{ahead(4)}T03:33:00+05:30"

    def enabled():
        return [row[0].astimezone(IST).isoformat() for row in env.q("SELECT starts FROM beta.occurrence WHERE rule=%s AND enabled ORDER BY 1", (rule,))]

    def change(kind, **fields):
        shown = done(act(env, kind, dict(schedule_id=rule, **fields)))
        return shown, done(confirm(env, shown), "saved")["outcome"]
    before = enabled()
    shown, outcome = change("date.skip", starts=day)
    check((shown["operation"], shown["before"]["starts"], shown["after"], outcome) == ("skip", day, None, "skipped") and day not in enabled(), str(shown))
    refused(act(env, "date.skip", dict(schedule_id=rule, starts=day)), "not_found")
    shown, outcome = change("date.restore", starts=day)
    check((shown["operation"], shown["after"]["starts"], outcome) == ("restore", day, "restored") and enabled() == before, str(shown))
    for _ in range(2):
        shown, outcome = change("date.move", starts=day, to=moved)
        check((shown["before"]["starts"], shown["after"]["starts"], outcome) == (day, moved, "moved") and day not in enabled() and moved in enabled(), str(shown))
        check(env.q("SELECT count(*) FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence WHERE o.rule=%s AND o.starts=%s AND s.state='pending'", (rule, moved)) == [(1,)], "its reminder")
        shown, outcome = change("date.restore", starts=moved)
        check(outcome == "restored" and enabled() == before, str(shown))
    refused(act(env, "date.restore", dict(schedule_id=rule, starts=day)), "not_found")
    further = f"{ahead(4)}T04:44:00+05:30"              # moved twice and skipped there, then everything back, one step at a time
    change("date.move", starts=day, to=moved)
    change("date.move", starts=moved, to=further)
    change("date.skip", starts=further)
    clean(env)
    for at, now in ((further, further), (further, moved), (moved, day)):
        shown, outcome = change("date.restore", starts=at)
        check((shown["after"]["starts"], outcome) == (now, "restored") and now in enabled(), str(shown))
        clean(env)
    check(enabled() == before, "all back")
    for action in ("pause", "resume"):
        done(confirm(env, done(act(env, f"schedule.{action}", dict(schedule_id=rule, revision=facts(env, rule)["revision"])))), "saved")
    check(enabled() == before, "after pause and resume")
    check(env.q("SELECT count(*) FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence WHERE o.rule=%s AND o.starts=%s AND s.state='pending'", (rule, day)) == [(1,)], "the reminder of the restored date")
    clean(env)


def proof(env):
    """Only exactly what was shown can be confirmed, and once."""
    shown = done(act(env, "schedule.create", dict(title=f"Proof {tag()}", time="02:19", repeat={"kind": "daily"})))
    written, = env.q("SELECT shown FROM beta.app_card WHERE id=%s", (shown["preview_id"],))[0]
    check({**json.loads(written), "digest": hashlib.sha256(written.encode()).hexdigest()} == shown, "the digest covers what was sent")
    refused(confirm(env, shown | dict(digest="0" * 64)), "mismatch")
    refused(confirm(env, shown | dict(revision=9)), "mismatch")
    refused(confirm(env, shown | dict(preview_id=str(uuid4()))), "not_found")
    key = str(uuid4())
    first = done(confirm(env, shown, key=key), "saved")
    check(done(confirm(env, shown, key=key), "saved") == first and not first["repeated"], "the same tap")
    other = done(confirm(env, shown), "saved")
    check(other == first | dict(repeated=True), str(other))
    check(env.q("SELECT count(*) FROM beta.proposal WHERE title=%s", (shown["title"],)) == [(1,)], "one schedule")
    closed = done(act(env, "schedule.create", dict(title="Not this", time="02:23", repeat={"kind": "daily"})))
    done(act(env, "preview.decline", dict(preview_id=closed["preview_id"])), "declined")
    refused(confirm(env, closed), "declined")
    check(env.q("SELECT state FROM beta.proposal WHERE title='Not this'") == [("cancelled",)], "the draft ended")
    older = done(act(env, "schedule.create", dict(title="Older", time="02:23", repeat={"kind": "daily"})))
    done(act(env, "schedule.create", dict(title="Newer", time="02:23", repeat={"kind": "daily"}, replaces=older["preview_id"])))
    refused(confirm(env, older), "superseded")


def expired(env):
    """After its time a preview comes back as a new one; an action after its time never runs."""
    shown = done(act(env, "schedule.create", dict(title="Late", time="02:29", repeat={"kind": "daily"})))
    env.admin.execute("UPDATE beta.app_card SET expires=now()-interval '1 second' WHERE id=%s", (shown["preview_id"],))
    new = refused(confirm(env, shown), "expired", preview=True)
    check(new["preview_id"] != shown["preview_id"] and done(confirm(env, new), "saved")["outcome"] == "created", str(new))
    env.stop_worker()
    key = str(uuid4())
    env.admin.execute("INSERT INTO beta.app_action(id,epoch,kind,body,submitted,expires) SELECT %s,epoch,'preview.decline','{}',now()-interval '2 minutes',now()-interval '1 minute' FROM beta.authority", (key,))
    refused(result(env, key), "not_executed")
    env.boot()
    refused(result(env, key), "not_executed")


def crash(env):
    """The bot ends after the change and before the answer: the next start answers the same action, without a second change."""
    for name, before in (("Crash A", "running"), ("Crash B", "late")):
        shown = done(act(env, "schedule.create", dict(title=name, time="02:31" if name[-1] == "A" else "02:37", repeat={"kind": "daily"})))
        key = str(uuid4())
        first = done(confirm(env, shown, key=key), "saved")
        env.kill_worker()
        env.admin.execute("UPDATE beta.app_card SET closed=NULL,result=NULL WHERE id=%s", (shown["preview_id"],))
        env.admin.execute("UPDATE beta.app_action SET state='running',attempts=1,finished=NULL,result=NULL,expires=expires-%s*interval '1 hour' WHERE id=%s", (int(before == "late"), key))
        env.boot()
        again = done(result(env, key), "saved")
        check({**again, "text": first["text"]} == first, f"{again} {first}")
        check(env.q("SELECT count(*) FROM beta.proposal WHERE title=%s AND state='active'", (name,)) == [(1,)], "one schedule")
    shown = done(act(env, "schedule.create", dict(title="Crash C", time="02:43", repeat={"kind": "daily"})))
    env.kill_worker()
    env.boot()
    check(done(confirm(env, shown), "saved")["outcome"] == "created", "a preview outlives a restart")
    clean(env)


def both(env):
    """The same schedule cancelled in both channels: one wins, the other is told."""
    name = f"Both {tag()}"
    rule = make(env, name, "02:53")
    mine = done(act(env, "schedule.cancel", dict(schedule_id=rule, revision=1)))
    theirs = tap(env, ask(env, f"/rules {name}", name), "Cancel 1")[0]
    tap(env, theirs, "Confirm")
    check(facts(env, rule)["state"] == "cancelled", "Telegram cancelled")
    refused(confirm(env, mine), "changed")
    rule = make(env, name, "02:53")
    theirs = tap(env, ask(env, f"/rules {name}", name), "Cancel 1")[0]
    done(confirm(env, done(act(env, "schedule.cancel", dict(schedule_id=rule, revision=1)))), "saved")
    texts_now = [e["body"]["text"] for e in tap(env, theirs, "Confirm")]
    check(any("expired" in text.lower() for text in texts_now), str(texts_now))
    clean(env)


def across(env):
    """Made in Telegram, changed in the app, moved in Telegram, put back in the app, cancelled in Telegram."""
    name = f"Across {tag()}"
    rule, _ = approve(env, f"Schedule {name} every day at 12:11 AM for 20 minutes; 10 minutes before")
    found = facts(env, rule)
    check((found["title"], found["time"], found["duration"], found["offsets"]) == (name, "00:11", 20, [10]), str(found))
    rule = done(confirm(env, done(act(env, "schedule.change", dict(schedule_id=rule, revision=found["revision"], time="00:21")))), "saved")["schedule_id"]
    ask(env, f"/rules {name}", name, "12:21 AM")
    change_date(env, rule, at(3, 0, 21), at(3, 0, 41))
    done(confirm(env, done(act(env, "date.restore", dict(schedule_id=rule, starts=f"{ahead(3)}T00:41:00+05:30")))), "saved")
    check(at(3, 0, 21) in starts(env, rule) and at(3, 0, 41) not in starts(env, rule), "the date is back")
    tap(env, tap(env, ask(env, f"/rules {name}", name), "Cancel 1")[0], "Confirm")
    check(facts(env, rule)["state"] == "cancelled", "cancelled")
    clean(env)


def moon(env):
    """Lunar schedules as Telegram offers them: one half, both halves, a choice from Settings, and a yearly one without checked dates."""
    def asked(**more):
        return act(env, "schedule.create", dict(title=f"Moon {tag()}", time="06:00", duration_minutes=60, reminders_before=[15], repeat={"kind": "lunar_monthly", "tithi": 11, **more}))
    refused(asked(paksha="shukla"), "needs_choice")
    both_halves = dict(months="ordinary", convention="purnimanta", two_days="review")
    for paksha in ("shukla", "krishna", "both"):
        shown = done(asked(paksha=paksha, **both_halves))
        check(shown["after"]["repeat"] == dict(kind="lunar_monthly", tithi=11, paksha=paksha, **both_halves) and shown["after"]["first"], str(shown))
        rule = done(confirm(env, shown), "saved")["schedule_id"]
        check([f"{one:%Y-%m-%dT%H:%M}:00+05:30" for one in starts(env, rule)][:3] == shown["after"]["dates"][:3], f"{starts(env, rule)} {shown['after']}")
        revision = facts(env, rule)["revision"]
        refused(act(env, "schedule.change", dict(schedule_id=rule, revision=revision, time="07:00")), "unsupported")
        check(done(confirm(env, done(act(env, "schedule.cancel", dict(schedule_id=rule, revision=revision)))), "saved")["outcome"] == "cancelled", "cancel")
    refused(act(env, "schedule.create", dict(title="Moon", time="06:00", repeat=dict(kind="lunar_yearly", tithi=2, paksha="shukla", month="kartika", **both_halves))), "no_lunar_dates")
    clean(env)


def overlaps(env):
    """All overlaps in fields, and saving anyway."""
    first = make(env, f"A very long title for an appointment that the page of Telegram has to shorten {tag()}"[:80], "05:10", duration_minutes=30)
    shown = done(act(env, "schedule.create", dict(title="Beside", time="05:20", repeat={"kind": "once", "date": ahead(2)}, duration_minutes=30)))
    check(len(shown["overlaps"]) == 1 and shown["confirm_label"] == "Save anyway" and shown["can_confirm"], str(shown))
    one = shown["overlaps"][0]
    check((one["title"], one["starts"], one["new_starts"]) == (facts(env, first)["title"], f"{ahead(2)}T05:10:00+05:30", f"{ahead(2)}T05:20:00+05:30"), str(one))
    check(done(confirm(env, shown), "saved")["outcome"] == "created", "saved anyway")
    clean(env)


def busy_day(env):
    """More than sixteen appointments on a day do not hide an overlap, and do not stop a request (both channels)."""
    for n in range(18):
        make(env, f"Busy {n}", f"{n // 2 + 6:02d}:{30 * (n % 2):02d}", {"kind": "once", "date": ahead(9)}, duration_minutes=10)
    shown = done(act(env, "schedule.create", dict(title="Free", time="20:00", repeat={"kind": "once", "date": ahead(9)}, duration_minutes=10)))
    check(shown["overlaps"] == [] and shown["can_confirm"], str(shown))
    ask(env, f"Schedule Evening on {ahead(9)} at 8:30 PM for 10 minutes", "Evening")
    shown = done(act(env, "schedule.create", dict(title="Taken", time="14:05", repeat={"kind": "once", "date": ahead(9)}, duration_minutes=10)))
    check([one["title"] for one in shown["overlaps"]] == ["Busy 16"], str(shown))


def sentences(env):
    """The parser of the bot, in the app: a preview, a question with buttons, an answer, and a change of the newest preview."""
    mark = env.api.mark()
    shown = done(act(env, "text.send", dict(text="Dentist tomorrow 4 pm")))
    check((shown["operation"], shown["title"], shown["after"]["time"]) == ("create", "Dentist", "16:00"), str(shown))
    newer = done(act(env, "text.send", dict(text="make it 5 pm")))
    check(newer["after"]["time"] == "17:00", str(newer))
    refused(confirm(env, shown), "superseded")
    question = done(act(env, "text.send", dict(text="Schedule Yoga tomorrow at 4; none")), "question")
    check([one["label"] for one in question["options"]] [:2] == ["4 AM", "4 PM"], str(question))
    shown = done(act(env, "choice", dict(choice=question["options"][1]["choice"])))
    check(shown["after"]["time"] == "16:00", str(shown))
    check(done(confirm(env, shown), "saved")["outcome"] == "created", "saved")
    refused(act(env, "choice", dict(choice=question["options"][1]["choice"])), "expired")
    answer = done(act(env, "text.send", dict(text="What is on tomorrow?")), "answer")
    check("Yoga" in answer["text"], str(answer))
    shown = done(act(env, "text.send", dict(text=f"Schedule Train on {ahead(12)} at 8 PM")))
    check((shown["title"], shown["after"]["time"]) == ("Train", "20:00"), str(shown))
    quiet_telegram(env, mark)
    for text, time_of_day in (("Visit dentist tomorrow 4 pm", "16:00"), ("make it 5 pm", "17:00"), ("kal 4 baje visit dentist", "16:00")):       # an open preview for 5 PM answers "AM or PM?"
        check(done(act(env, "text.send", dict(text=text)))["after"]["time"] == time_of_day, text)
        ask(env, text, f"{int(time_of_day[:2]) - 12}:00 PM")
    ask(env, f"Schedule Train on {ahead(12)} at 8 PM", "Train", "8:00 PM")


def telegram_away(env):
    """Telegram cannot be reached: the bot stays, serves the app within two seconds, and comes back by itself."""
    env.api.outage()
    try:
        time.sleep(8)
        check(env.proc.poll() is None, "the bot ended")
        slow = []
        for n in range(4):
            began = time.monotonic()
            make(env, f"Away {n}", f"01:0{n}")
            slow.append(time.monotonic() - began)
            time.sleep(1.5)
        check(max(slow) < 4, f"two actions took {slow}")
    finally:
        env.api.resume()
    time.sleep(7)
    ask(env, "/rules away", "Away 1")
    env.api.outage()
    try:
        env.kill_worker()
        env.start_worker()
        until = time.monotonic() + 30
        while env.q("SELECT count(*) FROM pg_locks WHERE locktype='advisory' AND classid=943821 AND objid=1") == [(0,)] and time.monotonic() < until:
            time.sleep(0.3)
        make(env, "Started offline", "01:31")
    finally:
        env.api.resume()
    time.sleep(7)
    ask(env, "/rules started", "Started offline")


def said_twice(env):
    """Review M12: a sentence that saves at once, and the bot ends between that and the answer (the same step as in `crash`)."""
    from . import arogya
    arogya.switch(env)
    arogya.track(env, "Stretching", 3)
    count = "SELECT count(*) FROM beta.routine_record WHERE removed_at IS NULL AND minutes=30"
    wrong = []
    for hours, before in ((1, 1), (0, 2)):
        key = str(uuid4())
        done(act(env, "text.send", dict(text="stretching done 30 min"), key=key), "answer")
        check(env.q(count) == [(before,)], f"saved {env.q(count)}")
        env.kill_worker()
        env.admin.execute("UPDATE beta.app_action SET state='running',attempts=1,finished=NULL,result=NULL,expires=now()+interval '40 seconds'-%s*interval '1 hour' WHERE id=%s", (hours, key))
        env.boot()
        found = result(env, key)
        if env.q(count) != [(before,)]:
            wrong.append(f"saved {env.q(count)[0][0] - before + 1} times")
        if (found["refusal"] or {}).get("code") == "not_executed":
            wrong.append("told that nothing was changed, but it was saved")
    from . import vittiya
    vittiya.switch(env)
    count, paid = "SELECT count(*) FROM beta.bill_payment", []
    for hours in (1, 0):                                    # a bill each: a second payment in a month is asked about first
        name = f"Gas {tag()}"
        make(env, name, f"00:3{1 + hours}", {"kind": "monthly", "days": [datetime.now(IST).day % 28 + 1]})
        vittiya.link(env, name)
        key = str(uuid4())
        check("Saved" in done(act(env, "text.send", dict(text=f"Paid {name} bill 500"), key=key), "answer")["text"], "the payment")
        paid.append(env.q(count)[0][0])
        env.kill_worker()
        env.admin.execute("UPDATE beta.app_action SET state='running',attempts=1,finished=NULL,result=NULL,expires=now()+interval '40 seconds'-%s*interval '1 hour' WHERE id=%s", (hours, key))
        env.boot()
        refused(result(env, key), "internal")
        if env.q(count)[0][0] != paid[-1]:
            wrong.append("paid twice")
    check(paid[1] == paid[0] + 1, f"payments {paid}")
    check(not wrong, str(wrong))


def brought_back(env):
    """What the schedule's page reads is what the restore takes: a skipped date, one moved to another day at the same hour, and both in a row."""
    from dincharya.api import views

    def listed(rule):
        with app(env) as source:
            return next(one for one in views.schedules(source, datetime.now(IST))["schedules"] if one["id"] == rule)["changed"]

    def change(rule, kind, **fields):
        done(confirm(env, done(act(env, kind, dict(schedule_id=rule, **fields)))), "saved")

    def reads(rule, *expected):
        check(listed(rule) == [dict(kind=kind, starts=at, back_to=back) for kind, at, back in expected], f"{expected}: {listed(rule)}")

    def back(rule):
        change(rule, "date.restore", starts=listed(rule)[-1]["starts"])
    weekly = {"kind": "weekly", "weekdays": [datetime.now(IST).isoweekday()]}
    rule = make(env, f"Back {tag()}", "00:37", weekly, reminders_before=[5])
    before = starts(env, rule)
    week, later = (f"{ahead(n)}T00:37:00+05:30" for n in (7, 14))
    next_day, far = f"{ahead(8)}T00:37:00+05:30", f"{ahead(9)}T01:13:00+05:30"
    reads(rule)
    change(rule, "date.skip", starts=week)
    reads(rule, ("skipped", week, week))
    back(rule)
    reads(rule)
    check(starts(env, rule) == before, "the skipped date is back")
    change(rule, "date.move", starts=week, to=next_day)
    reads(rule, ("moved", next_day, week))
    back(rule)
    reads(rule)
    check(starts(env, rule) == before, "the moved date is back")
    change(rule, "date.move", starts=week, to=next_day)
    change(rule, "date.move", starts=next_day, to=far)
    reads(rule, ("moved", far, next_day))
    change(rule, "date.skip", starts=far)
    change(rule, "date.skip", starts=later)
    reads(rule, ("skipped", far, far), ("skipped", later, later))
    for left in ([("skipped", far, far)], [("moved", far, next_day)], [("moved", next_day, week)], []):
        back(rule)
        reads(rule, *left)
    check(starts(env, rule) == before, "all are back")
    clean(env)


def joiners(env):
    """Hindi spellings and emoji with their invisible joiners arrive unchanged in the preview, the database and Telegram, from a form and as a sentence."""
    for hour, (name, at_time) in enumerate((("शक्\u200dति पूजा", "01:41"), ("श्री\u200cमान भोज", "01:43"), ("Family 👨\u200d👩\u200d👧 dinner", "01:47")), 2):      # no two at one time
        shown = done(act(env, "schedule.create", dict(title=name, time=at_time, repeat={"kind": "once", "date": ahead(6)})))
        check(shown["title"] == shown["after"]["title"] == name and name in shown["text"], ascii(shown))
        check(facts(env, done(confirm(env, shown), "saved")["schedule_id"])["title"] == name, "the saved title")
        said = done(act(env, "text.send", dict(text=f"{name} on {ahead(7)} at {hour}:13 AM")))
        check(said["title"] == name, ascii(said))
        done(confirm(env, said), "saved")
        tap(env, ask(env, f"Schedule {name} on {ahead(8)} at {hour}:17 AM", name), "Confirm")
        check(env.q("SELECT count(*) FROM beta.proposal WHERE title=%s AND state='active'", (name,)) == [(3,)], ascii(name))
    clean(env)


def once_more(env):
    """A database error of a moment: the action stays open and is carried out at the next attempt; Telegram is served meanwhile."""
    key = str(uuid4())
    with env.admin.transaction():
        env.admin.execute("LOCK TABLE beta.app_card IN EXCLUSIVE MODE")
        found = act(env, "schedule.create", dict(title="Once more", time="00:33", repeat={"kind": "daily"}), key=key, wait=3.5)
        check(found["state"] == "waiting", str(found))
    until = time.monotonic() + 15
    while (found := result(env, key))["state"] == "waiting" and time.monotonic() < until:
        time.sleep(0.2)
    done(confirm(env, done(found)), "saved")
    check(env.q("SELECT attempts>1 FROM beta.app_action WHERE id=%s", (key,)) == [(True,)], "no second attempt")
    clean(env)


def leap(env):
    """A yearly schedule of 29 February, made in Telegram, changes in the app and keeps its day."""
    name = f"Leap {tag()}"
    rule, _ = approve(env, f"Schedule {name} every year on 2028-02-29 at 12:51 AM; none")
    shown = done(act(env, "schedule.change", dict(schedule_id=rule, revision=facts(env, rule)["revision"], time="00:57")))
    check(shown["after"]["first"] == "2028-02-29T00:57:00+05:30" and shown["after"]["repeat"]["from"] == "2028-02-29", str(shown))
    done(confirm(env, shown), "saved")
    clean(env)


def telegram_refuses(env):
    """A revoked token (401) and a second reader (409): the bot stays, the app works and says so, the looks become rarer. With 409
    reminders still go out, and what was written meanwhile is answered once."""
    from dincharya.api import views

    def told():
        with app(env) as source:
            return views.health(source, datetime.now(IST))["bot"]["telegram"]

    def until(state, seconds):
        end = time.monotonic() + seconds
        while told()["state"] != state and time.monotonic() < end:
            time.sleep(0.3)
        check(told()["state"] == state, str(told()))
    for code, method in ((401, "*"), (409, "getUpdates")):
        env.api.refusals.clear()
        env.api.refusing[method] = code
        try:
            until("refused", 12)
            check(told()["code"] == code, str(told()))
            began = time.monotonic()
            make(env, f"Refused {tag()}", "00:4" + str(code % 10))
            check(time.monotonic() - began < 4, "slow")
            if code == 409:
                mark = env.api.mark()
                due = next_minute_due(20)
                name = f"Bell {tag()}"
                make(env, name, f"{due:%H:%M}", {"kind": "once", "date": str(due.date())}, reminders_before=[0], duration_minutes=None)
                while not [e for e in env.api.since(mark, ("sendMessage",)) if name in e["body"]["text"]] and time.time() < due.timestamp() + 20:
                    time.sleep(0.5)
                check(len([e for e in env.api.since(mark, ("sendMessage",)) if name in e["body"]["text"]]) == 1, "the reminder by Telegram")
                env.api.user_send("/tomorrow")
            else:
                time.sleep(22)
            times = [at for at, _ in env.api.refusals]
            check(len(times) < 8 and times[-1] - times[-2] > 9, f"looks {[round(b - a, 1) for a, b in zip(times, times[1:])]}")
            check(env.proc.poll() is None, "the bot ended")
        finally:
            env.api.refusing.clear()
        until("ok", 75)
        time.sleep(3)
        if code == 409:
            check(len([e for e in env.api.since(mark, ("sendMessage",)) if "Tomorrow" in e["body"]["text"]]) == 1, "answered once")
    ask(env, "/rules refused", "Refused")


OWN_DATABASE = [("L2-ACT-LUNAR", dict(lunar=PAN15), pan15_precheck)]
CASES = [("L2-ACT-INBOX", inbox), ("L2-ACT-CREATE", create), ("L2-ACT-FORM", form_errors), ("L2-ACT-SETTINGS", defaults), ("L2-ACT-EDIT", edit), ("L2-ACT-DATE", one_date),
         ("L2-ACT-PROOF", proof), ("L2-ACT-EXPIRED", expired), ("L2-ACT-CRASH", crash), ("L2-ACT-BOTH", both), ("L2-ACT-ACROSS", across), ("L2-ACT-LUNAR", moon), ("L2-ACT-OVERLAP", overlaps), ("L2-ACT-BUSY", busy_day),
         ("L2-ACT-TEXT", sentences), ("L2-ACT-AWAY", telegram_away), ("L2-ACT-OFF", bot_off),
         ("L2-ACT-SAID-TWICE", said_twice), ("L2-ACT-CHANGED", brought_back), ("L2-ACT-JOINERS", joiners), ("L2-ACT-AGAIN", once_more), ("L2-ACT-LEAP", leap), ("L2-ACT-REFUSED", telegram_refuses)]
