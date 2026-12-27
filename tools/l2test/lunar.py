"""Lunar warning and continuation through the real worker and a disposable database. Invented periods only.
Run: scripts/l2test.py --suite lunar. Every case uses its own Tithi, month naming and hour or days, so the cases do not touch each other."""
from datetime import datetime, timedelta
import hashlib
import json
import re
import time

from dincharya import telegram_ui as ui

from .cases import IST, PAN15, by_title, buttons, check, confirmation, occurrences, pan15_request, press, say, texts
from .ux import tag

TITHI = ("", "Pratipada", "Dwitiya", "Tritiya", "Chaturthi", "Panchami", "Shashthi", "Saptami", "Ashtami", "Navami", "Dashami",
         "Ekadashi", "Dwadashi", "Trayodashi", "Chaturdashi")


def day(n):
    return datetime.now(IST).date() + timedelta(days=n)


def publish(env, ordinal, first, end, dates, scope="qualified", withheld=(), months="purnimanta", kind="algorithm"):
    """One invented period, days counted from today: covered [first, end), with a Tithi on each of `dates`."""
    fields = dict(frequency="monthly", ordinal=ordinal, month=None, convention=months, intercalation="ordinary",
                  repeated="review", birth_basis="explicit_rule")
    artifact = json.dumps(dict(scope=scope, provenance={"kind": kind}, first=str(day(first)), end=str(day(end)), rule=fields,
                               forecasts=[]))
    digest = hashlib.sha256(artifact.encode()).hexdigest()
    env.admin.execute("INSERT INTO beta.lunar_profile VALUES(%s,%s,%s,%s,'monthly',%s,NULL,%s,'ordinary','review','explicit_rule')",
                      (digest, artifact, day(first), day(end), ordinal, months))
    for n in sorted((*dates, *withheld)):
        cycle = (n + 400) // 28
        identity = json.dumps(dict(cycle=cycle, ordinal=ordinal))
        env.admin.execute("INSERT INTO beta.lunar_forecast VALUES(%s,%s,%s,%s,%s,%s,%s)", (digest, identity, cycle, day(n), *(
            (None, "guarded", None) if n in withheld else (day(n), "selected", 5000))))
    return digest


def fresh(case):
    """The worker looks for a due message at its start and then once a minute. A case starts right after a look."""
    def run(env):
        env.restart(kill=False)
        case(env)
    return run


def end_on(env, digest, n):
    """Time passes: the period now ends (exclusive) `n` days from today. The clock itself is never changed."""
    env.admin.execute("ALTER TABLE beta.lunar_profile DISABLE TRIGGER lunar_profile_immutable")
    env.admin.execute("UPDATE beta.lunar_profile SET end_day=%s WHERE digest=%s", (day(n), digest))
    env.admin.execute("ALTER TABLE beta.lunar_profile ENABLE TRIGGER lunar_profile_immutable")


def make(env, title, ordinal, clock, *, old=False, both=False, want="", months="purnimanta"):
    """Confirm an automatic rule. `old`: as if confirmed under the earlier text that named an end date."""
    paksha = "" if both else "Shukla " if ordinal <= 15 else "Krishna "
    mid, confirm, body = pan15_request(env, f"Schedule {title} every {paksha}{TITHI[(ordinal - 1) % 15 + 1]} at {clock} for 1 hour; "
                                            f"{months.capitalize()}; ordinary; review")
    check(want in body, f"{want!r} not in the preview: {body!r}")
    done = press(env, mid, confirm)
    check(any("Confirmed" in x for x in texts(done)), f"no confirmation: {texts(done)}")
    pid = confirm.split("/", 1)[1]
    if old:
        env.admin.execute("DELETE FROM beta.lunar_continuation WHERE rule=%s", (pid,))
    return pid


def dates(env, pid):
    return [(r[0].astimezone(IST).date() - day(0)).days for r in occurrences(env, pid)]


def restart(env, title):
    """Restart the worker: it projects and sends what is due. Returns the messages that name `title`."""
    mark = env.api.mark()
    env.restart(kill=False)
    time.sleep(4)
    return [e for e in env.api.since(mark, ("sendMessage",)) if title in e["body"]["text"]]


def warnings(env, title):
    return [x for x in env.api.sent_texts() if x.startswith(f"The checked dates of {title} end")]


def one(sent, *parts):
    check(len(sent) == 1, f"expected one message, got {texts(sent)}")
    for part in parts:
        check(part in sent[0]["body"]["text"], f"{part!r} not in {sent[0]['body']['text']!r}")
    return sent[0]


def long_day(n):
    value = day(n)
    return f"{value.day} {value:%B} {value.year}"


# -- cases -----------------------------------------------------------------------------------------------------------
def warn_once_and_tap(env):
    """An earlier rule: one warning, no extension without the tap, then an ordinary preview for the next period."""
    t = "aarti " + tag()
    publish(env, 2, -5, 10, (3,))
    pid = make(env, t, 2, "5 AM", old=True)
    publish(env, 2, 10, 100, (33, 62, 92), withheld=(12,))
    entry = one(restart(env, t), f"end on {long_day(9)}", f"continue until {long_day(99)}?")
    check(dates(env, pid) == [3], f"extended without a tap: {dates(env, pid)}")
    check(not restart(env, t), "warned twice")
    mid, data = entry["result"]["message_id"], buttons(entry)[0]["callback_data"]
    shown = press(env, mid, data)
    mid2, confirm = confirmation(shown)
    body = texts(shown)[0]
    for part in (t, "Shukla Dwitiya", "1 uncertain date is left out", f"for now until {long_day(99)}"):
        check(part in body, f"{part!r} not in {body!r}")
    press(env, mid2, confirm)
    new = confirm.split("/", 1)[1]
    check((dates(env, pid), dates(env, new)) == ([3], [33, 62, 92]), f"{dates(env, pid)} {dates(env, new)}")
    check("Nothing to continue" in " ".join(texts(press(env, mid, data))), "a second tap drafted again")
    check(not restart(env, t), "a message although the continuation is in place")


def warn_late(env):
    """The bot was off on the day the warning was due: sent once afterwards, but not after the end."""
    t, u = "bhajan " + tag(), "kirtan " + tag()
    first, second = publish(env, 3, -5, 40, (3, 32)), publish(env, 4, -5, 40, (4, 33))
    make(env, t, 3, "7 AM", old=True)
    make(env, u, 4, "8 AM", old=True)
    check(not restart(env, "until") and not env.q("SELECT 1 FROM beta.lunar_notice n JOIN beta.proposal p ON p.id=n.rule WHERE p.title IN (%s,%s)",
                                                  (t, u)), "warned too early")
    env.stop_worker()
    end_on(env, first, 5)
    end_on(env, second, 0)
    one(restart(env, t), f"end on {long_day(4)}", "Later dates are not ready yet")
    check(not restart(env, u) and not warnings(env, u), "warned after the end")
    check(not restart(env, t), "warned twice")


def warn_crash(env):
    """The worker dies after the reservation while the message is on its way: never a second message."""
    t = "havan " + tag()
    publish(env, 5, -5, 10, (3,))
    make(env, t, 5, "9 AM", old=True)
    env.stop_worker()
    env.api.add_fault("deliver-kill", contains=f"checked dates of {t}")
    mark = env.api.mark()
    env.start_worker()
    check(env.api.wait_for(mark, lambda e: t in e["body"].get("text", ""), 40), "no warning")
    env.proc.wait(10)
    check(env.q("SELECT n.message FROM beta.lunar_notice n JOIN beta.proposal p ON p.id=n.rule WHERE p.title=%s", (t,)) == [(None,)], "not reserved")
    check(not restart(env, t), "sent again after an unknown outcome")


def warn_unknown(env):
    """The request was lost without an answer. The outcome is unknown, so it is not repeated (LUNAR-CONTINUITY.md, Delivery)."""
    t = "dhyana " + tag()
    publish(env, 6, -5, 10, (3,))
    make(env, t, 6, "10 AM", old=True)
    env.stop_worker()
    env.api.add_fault("drop", contains=f"checked dates of {t}")        # reached the endpoint, never delivered or answered
    env._t0 = time.time()
    env.start_worker()
    env.wait_ready()
    time.sleep(6)
    check(env.q("SELECT n.message FROM beta.lunar_notice n JOIN beta.proposal p ON p.id=n.rule WHERE p.title=%s", (t,)) == [(None,)], "not tried")
    check(not restart(env, t), "repeated without knowing the outcome")
    check(not warnings(env, t), "delivered")


def warn_never(env):
    """No warning for a cancelled, paused or first-only rule, a rule already followed by another one, or under STOP."""
    publish(env, 7, -5, 10, (3,))
    names = {k: f"{k.lower()} {tag()}" for k in ("Cancelled", "Paused", "Single", "Followed", "Stopped")}
    make(env, names["Cancelled"], 7, "11 AM", old=True)
    make(env, names["Paused"], 7, "12:30 PM", old=True)
    make(env, names["Followed"], 7, "2 PM", old=True)
    say(env, f"Schedule {names['Single']} every Shukla Saptami at 4 PM for 1 hour; Purnimanta; ordinary; review", timeout=60)
    press(env, *confirmation(say(env, "first only", timeout=60)))
    publish(env, 7, 10, 100, (31, 60, 90))
    for kind, state in (("Cancelled", "cancelled"), ("Paused", "paused")):
        env.stop_worker()
        env.admin.execute("UPDATE beta.proposal SET state=%s WHERE title=%s", (state, names[kind]))
    # The owner already reserved the next period with the exact profile, as LUNAR-PUBLICATION.md describes.
    digest, = env.q("SELECT digest FROM beta.lunar_profile WHERE ordinal=7 ORDER BY first_day DESC LIMIT 1")[0]
    # Written before the worker can warn: a second rule row like a confirmed one.
    env.admin.execute("""WITH p AS (INSERT INTO beta.proposal(request_id,epoch,expires,title,frequency,starts,at_time,offsets,duration_minutes,state)
      SELECT 900000000,epoch,expires,title,'once',%s,at_time,offsets,duration_minutes,'active' FROM beta.proposal WHERE title=%s RETURNING id)
      INSERT INTO beta.lunar_generic_rule SELECT p.id,%s,(SELECT identity FROM beta.lunar_forecast WHERE profile=%s ORDER BY selected_day LIMIT 1),true
      FROM p""", (day(31), names["Followed"], digest, digest))
    restart(env, "")
    check(not [n for n in names.values() if warnings(env, n)], "warned")
    # STOP: the worker leaves without sending or reserving. After STOP is removed the warning arrives.
    env.stop_worker()
    env.restart()
    publish(env, 8, -5, 10, (3,))
    make(env, names["Stopped"], 8, "5 PM", old=True)
    env.stop_worker()
    stop = env.stage.root / "STOP"
    stop.touch()
    mark = env.api.mark()
    env.start_worker()
    env.proc.wait(30)
    check(not env.api.since(mark) and not env.q("SELECT 1 FROM beta.lunar_notice n JOIN beta.proposal p ON p.id=n.rule WHERE p.title=%s",
                                                (names["Stopped"],)), "sent or reserved under STOP")
    stop.unlink()
    one(restart(env, names["Stopped"]), "checked dates")


def continue_single(env):
    """The new preview says it continues. The next period is added once, without a gap or a duplicate, with one message."""
    t = "japa " + tag()
    publish(env, 9, -5, 10, (3,))
    last = publish(env, 9, 10, 100, (31, 60, 90))
    pid = make(env, t, 9, "6 AM", want=f"for now until {long_day(99)}")
    entry = one(restart(env, t), f"now continues until {long_day(99)}", "3 dates added")
    check(dates(env, pid) == [3, 31, 60, 90], f"{dates(env, pid)}")
    slots = env.q("SELECT count(*) FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence WHERE o.rule=%s", (pid,))[0][0]
    check(slots == len(env.q("SELECT unnest(offsets) FROM beta.proposal WHERE id=%s", (pid,))) * 4, f"{slots} reminders")
    check(not restart(env, t) and dates(env, pid) == [3, 31, 60, 90], "changed or told twice")
    end_on(env, last, 12)                                   # the last period is the one that is warned about
    one(restart(env, t), f"end on {long_day(11)}", "continues by itself")
    mid, confirm = confirmation(press(env, entry["result"]["message_id"], buttons(entry)[0]["callback_data"]))
    press(env, mid, confirm)
    check(by_title(env, t)[0][1] == "cancelled" and not dates(env, pid), "not cancelled")
    check(not restart(env, t) and not dates(env, pid), "a cancelled rule continued")


def continue_both(env):
    """Both Pakshas continue together, across two further periods, with one message."""
    t = "path " + tag()
    for ordinal, shift in ((10, 0), (25, 14)):
        publish(env, ordinal, -5, 20, (3 + shift,))
        publish(env, ordinal, 20, 80, (32 + shift, 60 + shift))
        publish(env, ordinal, 80, 140, (90 + shift, 119 + shift))
    pid = make(env, t, 10, "6 PM", both=True, want=f"for now until {long_day(139)}")
    one(restart(env, t), f"now continues until {long_day(139)}", "both Pakshas", "8 dates added")
    check(dates(env, pid) == [3, 17, 32, 46, 60, 74, 90, 104, 119, 133], f"{dates(env, pid)}")
    check(not restart(env, t) and len(dates(env, pid)) == 10, "changed or told twice")


def tap_both(env):
    """The tap for an earlier "both Pakshas" rule: one preview, one new rule for both."""
    t = "stotra " + tag()
    for ordinal, shift in ((1, 0), (16, 2)):
        publish(env, ordinal, -5, 10, (3 + shift,))
        publish(env, ordinal, 10, 100, (31 + shift, 60 + shift))
    pid = make(env, t, 1, "4 AM", both=True, old=True)
    entry = one(restart(env, t), "both Pakshas", f"continue until {long_day(99)}?")
    shown = press(env, entry["result"]["message_id"], buttons(entry)[0]["callback_data"])
    check("First Shukla date" in texts(shown)[0] and "First Krishna date" in texts(shown)[0], f"{texts(shown)}")
    mid, confirm = confirmation(shown)
    press(env, mid, confirm)
    check((dates(env, pid), dates(env, confirm.split("/", 1)[1])) == ([3, 5], [31, 33, 60, 62]), "wrong dates")
    check(not restart(env, t), "a message although the continuation is in place")


def both_with_overlaps(env, ordinal, clock, *overlaps, months="purnimanta"):
    """A "both Pakshas" rule whose next period has four dates, with an appointment in the way on each of `overlaps`."""
    t = "sadhana " + tag()
    for paksha, shift in ((ordinal, 0), (ordinal + 15, 2)):
        publish(env, paksha, -5, 10, (3 + shift,), months=months)
        publish(env, paksha, 10, 100, (31 + shift, 60 + shift), months=months)
    others = [f"bank {tag()}" for _ in overlaps]
    for other, n in zip(others, overlaps):
        press(env, *confirmation(say(env, f"Schedule {other} on {day(n)} at {clock} for 30 minutes")))
    return t, others, make(env, t, ordinal, clock, both=True, months=months)


def questions(sent):
    return [e for e in sent if "Scheduling conflict" in e["body"]["text"]]


def answer(env, question, name):
    """Open the question by its Review button and answer it."""
    shown = one(press(env, question["result"]["message_id"], buttons(question)[0]["callback_data"]), "This decision covers 1 date:")
    pick = {b["text"]: b["callback_data"] for b in buttons(shown)}
    if name == "Approve":
        press(env, shown["result"]["message_id"], pick["Details"])
    return press(env, shown["result"]["message_id"], pick[name])


def clean(env):
    found = env.q("SELECT kind,reason FROM e0034_restore.violations('beta')")
    check(found == [], f"restore check {found}")


def conflict_both(env):
    """One overlap holds only its own date of a "both Pakshas" rule. Skip drops only that date, for good."""
    t, _, pid = both_with_overlaps(env, 14, "11 PM", 33)
    sent = restart(env, t)
    one([e for e in sent if "now continues" in e["body"]["text"]], "3 dates added", "1 date is on hold because of an overlap")
    question = one(questions(sent), "is on hold")
    check("more date" not in question["body"]["text"], f"{texts([question])}")
    check(dates(env, pid) == [3, 5, 31, 60, 62], f"{dates(env, pid)}")
    check(not restart(env, t) and dates(env, pid) == [3, 5, 31, 60, 62], "changed or asked twice")
    answer(env, question, "Skip")
    check(env.q("SELECT decision FROM beta.occurrence_decision d JOIN beta.occurrence_review r ON r.id=d.review WHERE r.rule=%s", (pid,))
          == [("skipped",)], "not skipped")
    check(not restart(env, t) and dates(env, pid) == [3, 5, 31, 60, 62], f"after Skip {dates(env, pid)}")
    clean(env)


def conflict_both_two(env):
    """Two overlaps are two questions. One is approved; the other date is added by itself once the other appointment is gone."""
    for _ in range(9):                                       # questions of earlier cases would come first
        waiting = one(say(env, "/held"))
        if "Nothing on hold" in waiting["body"]["text"]:
            break
        answer(env, waiting, "Skip")
    t, others, pid = both_with_overlaps(env, 13, "1:30 AM", 31, 62, months="amanta")
    sent = restart(env, t)
    asked = sorted(questions(sent), key=lambda e: ui.day(day(62)) in e["body"]["text"])
    check(len(asked) == 2 and dates(env, pid) == [3, 5, 33, 60], f"{texts(asked)} {dates(env, pid)}")
    first = one(say(env, "/held"), t, "1 more question is waiting")
    answer(env, first, "Approve")
    left = one(say(env, "/held"), t, "is on hold")
    check("more" not in left["body"]["text"] and first["body"]["text"].splitlines()[1] != left["body"]["text"].splitlines()[1],
          f"{texts([first, left])}")
    check(dates(env, pid) == [3, 5, 31, 33, 60], f"after Approve {dates(env, pid)}")
    clean(env)
    press(env, *confirmation(say(env, f"Cancel {others[1]}")))
    check(not questions(restart(env, t)) and dates(env, pid) == [3, 5, 31, 33, 60, 62], f"after the overlap ended {dates(env, pid)}")
    one(say(env, "/held"), "Nothing on hold needs an answer now.")
    check(not restart(env, t) and dates(env, pid) == [3, 5, 31, 33, 60, 62], "changed again")
    clean(env)


def conflict_old_batch(env):
    """A question asked before the upgrade still covers its whole batch, as it said. Later dates are then handled one by one."""
    t, _, pid = both_with_overlaps(env, 12, "2:45 AM", 33, months="amanta")
    env.stop_worker()
    env.admin.execute("SELECT beta.lunar_continue(p) FROM beta.proposal p WHERE p.id=%s", (pid,))
    batch = """SELECT f.profile,f.identity,(f.selected_day+p.at_time) AT TIME ZONE 'Asia/Kolkata' AS starts FROM beta.proposal p
      JOIN beta.lunar_rule_member m ON m.rule=p.id JOIN beta.lunar_forecast f ON f.profile=m.profile
      WHERE p.id=%(rule)s AND f.selected_day>=%(first)s"""
    values = dict(rule=pid, first=day(10), held=day(33))
    env.admin.execute(f"""INSERT INTO beta.occurrence_review(epoch,rule,rule_revision,path,conflict_start,candidates)
      SELECT p.epoch,p.id,p.revision,'paired',(%(held)s::date+p.at_time) AT TIME ZONE 'Asia/Kolkata',
        (SELECT jsonb_agg(jsonb_build_object('profile',b.profile,'identity',b.identity,'start',
           to_char(b.starts AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.US"Z"')) ORDER BY b.starts) FROM ({batch}) b)
      FROM beta.proposal p WHERE p.id=%(rule)s""", values)
    env.admin.execute(f"""INSERT INTO beta.lunar_generic_occurrence SELECT %(rule)s,b.profile,b.identity,NULL,'conflict' FROM ({batch}) b
      WHERE (b.starts AT TIME ZONE 'Asia/Kolkata')::date=%(held)s""", values)
    env.admin.execute("INSERT INTO beta.projection_conflict SELECT rule,conflict_start,rule_revision FROM beta.occurrence_review WHERE rule=%s",
                      (pid,))
    question = one(questions(restart(env, t)), "So are 3 more dates")
    check(dates(env, pid) == [3, 5], f"{dates(env, pid)}")
    shown = one(press(env, question["result"]["message_id"], buttons(question)[0]["callback_data"]), "This decision covers 4 dates:")
    press(env, shown["result"]["message_id"], next(b["callback_data"] for b in buttons(shown) if b["text"] == "Skip"))
    for ordinal, shift in ((12, 0), (27, 2)):
        publish(env, ordinal, 100, 180, (120 + shift,), months="amanta")
    restart(env, t)
    check(dates(env, pid) == [3, 5, 120, 122], f"{dates(env, pid)}")
    clean(env)


def reviewed_purnima(env):
    """Publish the reviewed Purnima profile of December 2026 to March 2027 and return its rows. The repository has no copy of the
    file, only its rows and its digest: put together again it must be the same file, byte for byte."""
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    folder = root / "tools/uat/isolated/fixtures/lunar"
    rows = json.loads((root / "docs/evidence/lunar-functional/inventory-comparison.json").read_text())["expected_incident_rows"]["purnimanta-15"]
    profile = json.loads((folder / "incident/purnimanta-11.profile").read_text())
    profile["rule"]["ordinal"] = 15
    profile["forecasts"] = [{**{k: r[k] for k in ("anchor", "day", "intercalation", "month", "status")}, "cycle": 333 + n,
                             "margin_seconds": r["selected_margin_seconds"] and int(r["selected_margin_seconds"])} for n, r in enumerate(rows)]
    artifact = json.dumps(profile, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(artifact.encode()).hexdigest()
    check(digest == json.loads((folder / "incident-inventory.json").read_text())["purnimanta-15.profile"], "not the reviewed Purnima file")
    env.admin.execute("INSERT INTO beta.lunar_profile VALUES(%s,%s,%s,%s,'monthly',15,NULL,'purnimanta','ordinary','review','explicit_rule')",
                      (digest, artifact, profile["first"], profile["end"]))
    for f in profile["forecasts"]:
        env.admin.execute("INSERT INTO beta.lunar_forecast VALUES(%s,%s,%s,%s,%s,%s,%s)", (
            digest, json.dumps(dict(cycle=f["cycle"], ordinal=15)), f["cycle"], f["anchor"], f["day"], f["status"], f["margin_seconds"]))
    return profile["forecasts"]


def look_up(env, text, rows):
    """The answer lists exactly `rows` of the reviewed files, in order: a date, or a withheld date named as such."""
    from .language import quiet
    said = [line for line in quiet(env, text)["body"]["text"].splitlines() if re.search(r"(?:Purnima|Ekadashi)(?: around|:)", line)]
    want = [f"{' around' if r['day'] is None else ':'} {ui.day(datetime.fromisoformat(r['anchor']))}" for r in sorted(rows, key=lambda r: r["anchor"])]
    check(len(said) == len(want) and all(w in s and (" around " not in w or "no single date" in s) for s, w in zip(said, want)), f"{text}: {said} expected {want}")


def reviewed_files(env):
    """The owner's Ekadashi request with the two real reviewed periods: every reviewed date, once, across 15/16 March 2027."""
    from pathlib import Path
    from tools.uat.isolated import lunar_fixture as fx
    _, _, files = fx.load(Path(__file__).resolve().parents[2])
    purnima = reviewed_purnima(env)
    ekadashi = [f for name in PAN15 for f in json.loads(files[f"{name}.profile"])["forecasts"]]
    look_up(env, "Purnima dates in December 2026", [r for r in purnima if r["anchor"] == "2026-12-23"])
    look_up(env, "Purnima January 2027", [r for r in purnima if r["anchor"] == "2027-01-22"])
    look_up(env, "Ekadashi dates in March 2027", [r for r in ekadashi if r["anchor"][:7] == "2027-03"])
    look_up(env, "List the Ekadashi dates in 2027", [r for r in ekadashi if r["anchor"][:4] == "2027"])
    ahead = sorted(d for name in PAN15 for d in fx.selected_days(json.loads(files[f"{name}.profile"]))
                   if datetime.now(IST) < datetime.fromisoformat(d).replace(hour=6, tzinfo=IST))
    mid, confirm, body = pan15_request(env, "Schedule yoga every Ekadashi at 6 AM for 1 hour")
    check("for now until 31 December 2027" in body and "2 uncertain dates are left out" in body, body)
    press(env, mid, confirm)
    one(restart(env, "yoga"), "now continues until 31 December 2027")
    got = [r[0].astimezone(IST).date().isoformat() for r in occurrences(env, confirm.split("/", 1)[1])]
    check(got == ahead and len(set(got)) == len(got), f"{got} expected {ahead}")


def gap_and_unqualified(env):
    """A missing day, or a period that is not qualified, stops the rule there: no extension, a plain warning."""
    for ordinal, first, scope, clock in ((11, 11, "qualified", "7 PM"), (12, 10, "synthetic", "8 PM")):
        t = "seva " + tag()
        publish(env, ordinal, -5, 10, (3,))
        publish(env, ordinal, first, 100, (31, 60), scope=scope)
        pid = make(env, t, ordinal, clock, want=f"for now until {long_day(9)}")
        entry = one(restart(env, t), f"end on {long_day(9)}", "continues by itself when later dates are added")
        check(not buttons(entry) and dates(env, pid) == [3], f"{buttons(entry)} {dates(env, pid)}")


def conflict(env):
    """One new date overlaps another appointment: it is held and asked about, the others are added."""
    t, other = "sandhya " + tag(), "dentist " + tag()
    publish(env, 13, -5, 10, (3,))
    publish(env, 13, 10, 100, (31, 60, 90))
    press(env, *confirmation(say(env, f"Schedule {other} on {day(60)} at 9:30 PM for 1 hour")))
    pid = make(env, t, 13, "9 PM")
    sent = restart(env, t)
    told = [e for e in sent if "now continues" in e["body"]["text"]]
    one(told, "2 dates added", "1 date is on hold because of an overlap")
    asked = one([e for e in sent if e not in told], "Scheduling conflict")
    check([b["text"] for b in buttons(asked)] == ["Review", "Dismiss"] and dates(env, pid) == [3, 31, 90], f"{dates(env, pid)}")
    check(not restart(env, t) and dates(env, pid) == [3, 31, 90], "changed or told twice")


def passed(env, digest, n):
    """Time passes: the date `n` days ahead of this period is now behind us. The clock itself is never changed."""
    env.admin.execute("ALTER TABLE beta.lunar_forecast DISABLE TRIGGER USER")
    env.admin.execute("UPDATE beta.lunar_forecast SET anchor=%s,selected_day=%s WHERE profile=%s AND selected_day=%s", (day(-1), day(-1), digest, day(n)))
    env.admin.execute("ALTER TABLE beta.lunar_forecast ENABLE TRIGGER USER")


def both_one_side_left(env):
    """Only one Paksha of a "both Pakshas" rule has dates ahead: its freed date, new dates and new questions still come."""
    t, other, late = "arati " + tag(), f"bank {tag()}", f"clinic {tag()}"
    first = publish(env, 2, -5, 10, (7,), months="amanta")
    publish(env, 17, -5, 10, (9,), months="amanta")
    publish(env, 2, 10, 100, (), withheld=(35,), months="amanta")
    publish(env, 17, 10, 100, (37, 66), months="amanta")
    for name, n in ((other, 37), (late, 152)):
        press(env, *confirmation(say(env, f"Schedule {name} on {day(n)} at 3:15 AM for 30 minutes")))
    pid = make(env, t, 2, "3:15 AM", both=True, months="amanta")
    one(questions(restart(env, t)), "is on hold")
    check(dates(env, pid) == [7, 9, 66], f"{dates(env, pid)}")
    passed(env, first, 7)
    press(env, *confirmation(say(env, f"Cancel {other}")))
    publish(env, 2, 100, 180, (), withheld=(122,), months="amanta")
    publish(env, 17, 100, 180, (124, 152), months="amanta")
    asked = questions(restart(env, t))
    check(dates(env, pid) == [7, 9, 37, 66, 124], f"{dates(env, pid)}")
    answer(env, one(asked, "is on hold"), "Approve")
    check(dates(env, pid) == [7, 9, 37, 66, 124, 152], f"{dates(env, pid)}")
    clean(env)


def one_rule_fails(env):
    """A rule whose continuation fails is named in /status and in the log. Other rules and due reminders go on; it recovers later."""
    t, u, due = "vrata " + tag(), "homa " + tag(), "tea " + tag()
    for ordinal in (3, 4):
        publish(env, ordinal, -5, 10, (7,), months="amanta")
    bad, good = make(env, t, 3, "7:10 AM", months="amanta"), make(env, u, 4, "8:10 AM", months="amanta")
    at = datetime.now(IST) + timedelta(minutes=2)
    press(env, *confirmation(say(env, f"Schedule {due} on {at:%Y-%m-%d} at {at:%H:%M}; at start")))
    for ordinal in (3, 4):
        publish(env, ordinal, 10, 100, (35, 64), months="amanta")
    env.admin.execute(f"""CREATE FUNCTION beta.l2_fail() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
      IF NEW.rule='{bad}' THEN RAISE EXCEPTION 'invented fault'; END IF; RETURN NEW; END $$;
      CREATE TRIGGER l2_fail BEFORE INSERT ON beta.lunar_rule_member FOR EACH ROW EXECUTE FUNCTION beta.l2_fail()""")
    try:
        mark = env.api.mark()
        restart(env, t)
        check((dates(env, bad), dates(env, good)) == ([7], [7, 35, 64]), f"{dates(env, bad)} {dates(env, good)}")
        check("operation=projection" in env.worker_log(tail=20000) and bad in env.worker_log(tail=20000), "not in the log")
        one(say(env, "/status"), "could not be updated", t)
        check(env.api.wait_for(mark, lambda e: e["body"].get("text", "").startswith(due), 150), "the due reminder did not come")
    finally:
        env.admin.execute("DROP TRIGGER l2_fail ON beta.lunar_rule_member; DROP FUNCTION beta.l2_fail()")
    one(restart(env, t), f"now continues until {long_day(99)}")
    check(dates(env, bad) == [7, 35, 64], f"{dates(env, bad)}")
    check("could not be updated" not in one(say(env, "/status"))["body"]["text"], "still named after it recovered")
    clean(env)


def many_periods(env):
    """There is no fixed number of continuations."""
    t = "katha " + tag()
    publish(env, 5, -5, 10, (7,), months="amanta")
    pid = make(env, t, 5, "9:10 AM", months="amanta")
    env.stop_worker()
    env.admin.execute("ALTER TABLE beta.lunar_rule_member DISABLE TRIGGER USER")
    env.admin.execute("UPDATE beta.lunar_rule_member SET position=-100 WHERE rule=%s", (pid,))
    env.admin.execute("ALTER TABLE beta.lunar_rule_member ENABLE TRIGGER USER")
    publish(env, 5, 10, 100, (35, 64), months="amanta")
    one(restart(env, t), f"now continues until {long_day(99)}")
    check(dates(env, pid) == [7, 35, 64], f"{dates(env, pid)}")


def warn_not_started(env):
    """The worker died after the reservation and before it began to send: the warning is still due after the restart, once."""
    t = "yajna " + tag()
    publish(env, 6, -5, 10, (7,), months="amanta")
    pid = make(env, t, 6, "10:10 AM", old=True, months="amanta")
    env.stop_worker()
    env.admin.execute("INSERT INTO beta.lunar_notice(rule,kind,end_day,chat) SELECT %s,'ending',%s,recipient FROM beta.authority", (pid, day(10)))
    one(restart(env, t), f"end on {long_day(9)}")
    check(not restart(env, t), "warned twice")


def warn_late_successor(env):
    """Another schedule with this title starts only after some dates of the next period: those dates are missing, so warn."""
    t = "parikrama " + tag()
    publish(env, 7, -5, 10, (7,), months="amanta")
    make(env, t, 7, "11:10 AM", old=True, months="amanta")
    env.stop_worker()
    digest = publish(env, 7, 10, 100, (35, 64, 94), months="amanta")
    env.admin.execute("""WITH p AS (INSERT INTO beta.proposal(request_id,epoch,expires,title,frequency,starts,at_time,offsets,duration_minutes,state)
      SELECT 900000001,epoch,expires,title,'once',%s,at_time,offsets,duration_minutes,'active' FROM beta.proposal WHERE title=%s RETURNING id)
      INSERT INTO beta.lunar_generic_rule SELECT p.id,%s,(SELECT identity FROM beta.lunar_forecast WHERE profile=%s AND selected_day=%s),true
      FROM p""", (day(64), t, digest, digest, day(64)))
    one(restart(env, t), f"end on {long_day(9)}", f"continue until {long_day(99)}?")


def mixed_sources(env):
    """The next periods of the two Pakshas come from different kinds of evidence: they are not joined, as in a new request."""
    t = "smarana " + tag()
    for ordinal, shift, kind in ((8, 0, "algorithm"), (23, 2, "direct")):
        publish(env, ordinal, -5, 10, (3 + shift,), months="amanta")
        publish(env, ordinal, 10, 100, (31 + shift, 60 + shift), months="amanta", kind=kind)
    pid = make(env, t, 8, "12:10 AM", both=True, months="amanta", want=f"for now until {long_day(9)}")
    entry = one(restart(env, t), f"end on {long_day(9)}", "continues by itself when later dates are added")
    check(not buttons(entry) and dates(env, pid) == [3, 5], f"{buttons(entry)} {dates(env, pid)}")


CASES = [("LUNAR-WARN-ONCE-TAP", fresh(warn_once_and_tap)), ("LUNAR-WARN-LATE", fresh(warn_late)), ("LUNAR-WARN-CRASH", fresh(warn_crash)),
         ("LUNAR-WARN-UNKNOWN", fresh(warn_unknown)), ("LUNAR-WARN-NEVER", fresh(warn_never)), ("LUNAR-CONTINUE", fresh(continue_single)),
         ("LUNAR-CONTINUE-BOTH", fresh(continue_both)), ("LUNAR-GAP", fresh(gap_and_unqualified)), ("LUNAR-CONFLICT", fresh(conflict)),
         ("LUNAR-TAP-BOTH", fresh(tap_both)), ("LUNAR-CONFLICT-BOTH", fresh(conflict_both)),
         ("LUNAR-CONFLICT-BOTH-TWO", fresh(conflict_both_two)), ("LUNAR-CONFLICT-OLD-BATCH", fresh(conflict_old_batch)), ("LUNAR-REVIEWED-FILES", reviewed_files),
         ("LUNAR-ONE-SIDE-LEFT", fresh(both_one_side_left)), ("LUNAR-ONE-RULE-FAILS", fresh(one_rule_fails)),
         ("LUNAR-MANY-PERIODS", fresh(many_periods)), ("LUNAR-WARN-NOT-STARTED", fresh(warn_not_started)),
         ("LUNAR-WARN-LATE-SUCCESSOR", fresh(warn_late_successor)), ("LUNAR-MIXED-SOURCES", fresh(mixed_sources))]
