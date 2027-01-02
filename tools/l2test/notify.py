"""Reminders on the phone (docs/engineering/m12/NOTIFY.md) with the real bot, database and journal and the simulated Telegram. The phone is
this file: it asks and tells as the app does. A reminder is made due by changing its stored time; the clock is never changed."""
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4
import json
import subprocess
import sys
import time

from psycopg.types.json import Jsonb

from dincharya import daily_notice as dn
from dincharya.actions import kinds
from dincharya.api import notify

from . import actions
from .actions import act, app, result
from .cases import IST, buttons, check, confirmation, press, say, unsettled
from .companion import make, make_due as telegram_due, named, nothing, one, wait_named
from .pg import REPO

WAIT = 90


def feed(env, phone):
    with app(env) as source:
        return notify.VIEWS["reminders"](source, datetime.now(timezone.utc), UUID(phone))


def tell(env, kind, phone, outcome="stored", **fields):
    got = act(env, f"reminder.{kind}", dict(phone=phone, **fields))
    check(got["state"] == "done" and got["result"] == {"type": "reminder", "outcome": outcome}, f"{kind}: {got}")
    return got


def receipt(env, kind, phone, slot, outcome="stored", **more):
    return tell(env, kind, phone, outcome, reminder=slot, at=datetime.now(IST).isoformat(), **more)


def choose(env, channel, phone=None):
    phone = phone or str(uuid4())
    tell(env, "channel", phone, channel=channel)
    return phone


def arm(env, phone):
    tell(env, "armed", phone, reminders=[r["id"] for r in feed(env, phone)["reminders"]])


def slot_of(env, pid):
    return str(env.q("SELECT s.id FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence WHERE o.rule=%s", (pid,))[0][0])


def state(env, slot):
    return env.q("SELECT state FROM beta.slot WHERE id=%s", (int(slot),))[0][0]


def due(env, slot, seconds=0):
    env.admin.execute("UPDATE beta.slot SET due=now()+%s*interval '1 second' WHERE id=%s", (seconds, int(slot)))


def again_due(env, slot):
    env.admin.execute("UPDATE beta.daily_notice SET due=now() WHERE slot=%s AND closed IS NULL", (int(slot),))


def text_of(env, entry):
    now = env.api.messages[entry["result"]["message_id"]]
    return now["text"], [b["text"] for row in now.get("reply_markup", {}).get("inline_keyboard", []) for b in row]


def prepared(env, name, hour, channel="phone_first", armed=True, days=1):
    title, pid = make(env, name, hour, days=days)
    phone = choose(env, channel)
    if armed:
        arm(env, phone)
    return title, pid, slot_of(env, pid), phone


def backup(env, name, hour, days=1):
    """A reminder that the phone did not confirm, so Telegram sent it."""
    title, pid, slot, phone = prepared(env, name, hour, days=days)
    mark = env.api.mark()
    due(env, slot, -WAIT - 5)
    entry = one(wait_named(env, mark, title))
    check(entry["body"]["text"].endswith(f"\n{dn.BACKUP}"), entry["body"]["text"])
    return title, slot, phone, entry


def never(env):
    """Nobody chose the phone: at once, without a word about it. A phone that asks sees only that."""
    title, pid = make(env, "Yoga", 6)
    mark = env.api.mark()
    due(env, slot_of(env, pid))
    entry = one(wait_named(env, mark, title, 8))
    check(dn.BACKUP not in entry["body"]["text"] and len(buttons(entry)) == 3, str(entry["body"]))
    found = feed(env, str(uuid4()))
    check((found["channel"], found["this_phone"], found["reminders"]) == ("telegram", False, []), str(found))
    check(act(env, "reminder.armed", dict(phone=str(uuid4()), reminders=[]))["refusal"]["code"] == "changed", "a phone that was not chosen")


def first(env):
    """Phone first: its receipt ends the reminder; without it the backup comes once, after the wait and not before."""
    title, _, slot, phone = prepared(env, "Tabla", 7)
    check(slot in [r["id"] for r in feed(env, phone)["reminders"]], "not in the list")
    due(env, slot)
    nothing(env, title, 5)
    receipt(env, "shown", phone, slot)
    due(env, slot, -WAIT - 5)
    nothing(env, title, 5)
    check(state(env, slot) == "cancelled", state(env, slot))
    title, slot, phone, entry = backup(env, "Sitar", 8)
    receipt(env, "shown", phone, slot)                          # after the backup: nothing more
    nothing(env, title, 4)
    check(text_of(env, entry)[0] == entry["body"]["text"] and state(env, slot) == "sent", "the late receipt changed something")


def unarmed(env):
    """Not armed, armed too long ago, by another phone, or with notifications off: Telegram does not wait."""
    for name, hour, spoil in (
            ("Veena", 9, None),
            ("Harp", 10, lambda phone: env.admin.execute("UPDATE beta.phone_choice SET armed_at=now()-interval '25 hours'")),
            ("Cello", 11, lambda phone: choose(env, "phone_first")),
            ("Flute", 12, lambda phone: tell(env, "armed", phone, reminders=[])),
            ("Viola", 13, lambda phone: choose(env, "telegram", phone))):
        title, _, slot, phone = prepared(env, name, hour, armed=spoil is not None)
        if spoil:
            spoil(phone)
        mark = env.api.mark()
        due(env, slot)
        entry = one(wait_named(env, mark, title, 8))
        check(dn.BACKUP not in entry["body"]["text"], f"{name}: {entry['body']['text']}")


def both(env):
    """Both: Telegram at once, also after the phone's receipt. Done on the phone before it stops it."""
    title, _, slot, phone = prepared(env, "Drum", 14, "both")
    receipt(env, "shown", phone, slot)
    mark = env.api.mark()
    due(env, slot)
    entry = one(wait_named(env, mark, title, 8))
    check(dn.BACKUP not in entry["body"]["text"], entry["body"]["text"])
    title, _, slot, phone = prepared(env, "Gong", 15, "both")
    env.admin.execute("UPDATE beta.slot SET due=now()+interval '200 seconds' WHERE id=%s", (int(slot),))
    receipt(env, "done", phone, slot)
    due(env, slot)
    nothing(env, title, 5)


def done(env):
    """Done counts once, in each order, and closes the other channel."""
    title, slot, phone, entry = backup(env, "Bell", 16)
    got = receipt(env, "done", phone, slot)
    check(text_of(env, entry) == (entry["body"]["text"].replace(dn.BACKUP, "Done on the phone."), []), str(text_of(env, entry)))
    check(result(env, got["id"])["result"] == got["result"], "the same answer again")
    for button in ("rem/10", "rem/done"):                       # the old buttons, as if the edit had not arrived
        check("Already closed." in press(env, entry["result"]["message_id"], button)[0]["body"]["text"], button)
    count = "SELECT count(*) FROM beta.daily_notice WHERE slot=%s AND closed='done'"
    check(env.q(count, (int(slot),)) == [(1,)], "Done counted twice")
    title, slot, phone, entry = backup(env, "Horn", 17)
    press(env, entry["result"]["message_id"], "rem/done")
    check(slot in feed(env, phone)["settled"], "the phone is not told")
    receipt(env, "done", phone, slot, "closed")
    receipt(env, "later", phone, slot, "closed", minutes=10)
    check(env.q(count, (int(slot),)) == [(1,)], "Done counted twice")


def later(env):
    """Later on the phone: the second ringing ends it. Without its receipt Telegram repeats it once, as a backup."""
    title, _, slot, phone = prepared(env, "Lute", 18)
    due(env, slot)
    receipt(env, "shown", phone, slot)
    wish = receipt(env, "later", phone, slot, minutes=10)
    planned, = env.q("SELECT due FROM beta.daily_notice WHERE slot=%s", (int(slot),))[0]
    check(timedelta(minutes=11) < planned - datetime.now(timezone.utc) < timedelta(minutes=12), f"due {planned}")
    receipt(env, "shown", phone, slot, repeat=wish["id"])
    again_due(env, slot)
    nothing(env, title, 5)
    receipt(env, "later", phone, slot, minutes=60)
    mark = env.api.mark()
    again_due(env, slot)
    entry = one(wait_named(env, mark, title))
    check(entry["body"]["text"].endswith(dn.BACKUP) and len(buttons(entry)) == 3, str(entry["body"]))
    receipt(env, "done", phone, slot)
    check(text_of(env, entry)[1] == [], "its buttons stayed")


def newest(env):
    """Later in both channels: the newest press counts, and the other message says so."""
    title, slot, phone, entry = backup(env, "Oboe", 19)
    press(env, entry["result"]["message_id"], "rem/10")
    check(slot in feed(env, phone)["settled"], "the phone would ring too")
    previous = datetime.now(IST) - timedelta(seconds=30)
    before = text_of(env, entry)
    tell(env, "later", phone, "closed", reminder=slot, at=previous.isoformat(), minutes=60)
    check(text_of(env, entry) == before and slot in feed(env, phone)["settled"], "an older offline press won")
    check(env.q("SELECT source_message FROM beta.daily_notice WHERE slot=%s AND closed IS NULL AND started_at IS NULL",
                (int(slot),)) == [(entry["result"]["message_id"],)], "the Telegram Later was replaced")
    receipt(env, "later", phone, slot, minutes=60)
    check("on the phone." in text_of(env, entry)[0] and slot not in feed(env, phone)["settled"], str(text_of(env, entry)))
    telegram_due(env, entry)
    nothing(env, title, 5)
    press(env, entry["result"]["message_id"], "rem/done")
    again_due(env, slot)
    nothing(env, title, 5)


def cancelled(env):
    """Cancelled after the phone armed it: the phone hears it, and its receipt does no harm."""
    title, _, slot, phone = prepared(env, "Fife", 20)
    press(env, *confirmation([one(say(env, f"Cancel {title}"))]))
    due(env, slot)
    check(slot in feed(env, phone)["settled"], "not settled")
    receipt(env, "shown", phone, slot)
    receipt(env, "later", phone, slot, "gone", minutes=10)
    nothing(env, title, 5)


def restart(env):
    """The bot was off while the phone rang: the receipt that waits is read before anything is sent. Nothing is sent twice."""
    title, _, slot, phone = prepared(env, "Zither", 21)
    env.stop_worker()
    fields = kinds()["reminder.shown"].check(dict(phone=phone, reminder=slot, at=datetime.now(IST).isoformat()))
    env.admin.execute("INSERT INTO beta.app_action(id,epoch,kind,body,expires) SELECT gen_random_uuid(),epoch,'reminder.shown',%s,now()+interval '7 days' "
                      "FROM beta.authority", (Jsonb(fields),))          # as if handed in at the last moment
    due(env, slot, -WAIT - 30)
    mark = env.api.mark()
    env.restart(kill=False)
    time.sleep(4)
    check(not named(env, mark, title) and state(env, slot) == "cancelled", f"{state(env, slot)}")
    title, slot, phone, entry = backup(env, "Banjo", 22)
    env.restart(kill=True)
    nothing(env, title)


def uncertain(env):
    """The answer of Telegram to the backup is lost: uncertain as today, never repeated; Done on the phone still counts."""
    title, _, slot, phone = prepared(env, "Viol", 5)
    env.api.add_fault("drop", contains=f"{title} · ")
    due(env, slot, -WAIT - 5)
    until = time.monotonic() + 20
    while state(env, slot) != "uncertain" and time.monotonic() < until:
        time.sleep(0.3)
    check(state(env, slot) == "uncertain", state(env, slot))
    nothing(env, title, 5)
    receipt(env, "done", phone, slot)
    nothing(env, title, 3)
    check(state(env, slot) == "uncertain" and unsettled(env) >= 0, state(env, slot))


def old_later(env):
    """Review M12: the phone was away. Its Later of half an hour ago arrives, and the receipt of the second ringing follows a moment later."""
    title, _, slot, phone = prepared(env, "Lyre", 4)
    due(env, slot)
    receipt(env, "shown", phone, slot)
    mark, pressed = env.api.mark(), datetime.now(IST) - timedelta(minutes=30)
    wish = tell(env, "later", phone, reminder=slot, at=pressed.isoformat(), minutes=10)
    time.sleep(8)
    tell(env, "shown", phone, reminder=slot, at=(pressed + timedelta(minutes=10)).isoformat(), repeat=wish["id"])
    check(not named(env, mark, title), f"a backup without any wait: {[e['body']['text'] for e in named(env, mark, title)]}")


def long_off(env):
    """Review M12: the laptop was off for more than a day, and the phone rang from its alarm. Its receipt is still on the way."""
    title, _, slot, phone = prepared(env, "Reed", 3)
    env.stop_worker()
    env.admin.execute("UPDATE beta.phone_choice SET armed_at=now()-interval '30 hours'")
    due(env, slot, -3 * 3600)
    mark = env.api.mark()
    env.restart(kill=False)
    time.sleep(9)
    told = [e["body"]["text"] for e in env.api.since(mark, ("sendMessage",)) if title in e["body"]["text"]]
    check(not told, f"told at once: {told}")


def outage(env):
    """Review M12: "both", and the internet is away while the phone rings at home and reports it. Nothing was missed."""
    title, _, slot, phone = prepared(env, "Shawm", 2, "both")
    env.api.outage()
    try:
        time.sleep(8)
        due(env, slot, -6 * 60)
        receipt(env, "shown", phone, slot)
    finally:
        mark = env.api.mark()
        env.api.resume()
    until = time.monotonic() + 30
    while state(env, slot) == "pending" and time.monotonic() < until:
        time.sleep(0.3)
    env.admin.execute("UPDATE beta.trouble SET noted_at=now()-interval '3 hours' WHERE slot=%s", (int(slot),))
    time.sleep(9)
    told = [e["body"]["text"] for e in env.api.since(mark, ("sendMessage",)) if title in e["body"]["text"]]
    check(not told, f"told as missed: {told}")


def phone_rows(env):
    """Rows of every kind from the phone: shown, Done, and a Later that still waits. Nothing of it is due during a run."""
    for name, hour, kind, more in (("Kazoo", 1, "done", {}), ("Ocarina", 0, "later", {"minutes": 60})):
        _, _, slot, phone = prepared(env, name, hour)
        due(env, slot)
        receipt(env, "shown", phone, slot)
        receipt(env, kind, phone, slot, **more)
    check(env.q("SELECT (SELECT count(*) FROM beta.phone_choice),(SELECT count(*) FROM beta.phone_receipt),"
                "(SELECT count(*) FROM beta.daily_notice WHERE phone_action IS NOT NULL)") == [(1, 4, 2)], "phone rows")


def shown_counts(env):
    """What the phone showed counts as sent: the date cannot be skipped, moved or put back any more, and the export says so."""
    wrong = []
    for channel, hour in (("phone_first", "02"), ("both", "05")):
        phone = choose(env, channel)
        name = f"Date {actions.tag()}"
        rule = actions.make(env, name, f"{hour}:07", reminders_before=[15])
        day, moved = (f"{actions.ahead(4)}T{time_}:00+05:30" for time_ in (f"{hour}:07", f"{hour}:33"))
        actions.done(actions.confirm(env, actions.done(actions.act(env, "date.move", dict(schedule_id=rule, starts=day, to=moved)))), "saved")
        slot, = env.q("SELECT s.id FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence WHERE o.rule=%s AND o.starts=%s AND o.enabled", (rule, moved))[0]
        old = actions.done(actions.act(env, "date.skip", dict(schedule_id=rule, starts=moved)))
        receipt(env, "shown", phone, str(slot))
        actions.confirm(env, old)                               # a preview from before
        for kind, more in (("date.skip", {}), ("date.move", {"to": f"{actions.ahead(4)}T{hour}:44:00+05:30"}), ("date.restore", {})):
            got = actions.act(env, kind, dict(schedule_id=rule, starts=moved, **more))
            if (got["refusal"] or {}).get("code") != "reminder_sent":
                wrong.append((channel, kind, got))
        check(env.q("SELECT enabled FROM beta.occurrence WHERE rule=%s AND starts=%s", (rule, moved)) == [(True,)], "changed by the old preview")
    check(not wrong, str(wrong))
    title, _, slot, phone = prepared(env, "Spinet", 23)
    due(env, slot)
    receipt(env, "shown", phone, slot)
    wish = receipt(env, "later", phone, slot, minutes=10)
    receipt(env, "shown", phone, slot, repeat=wish["id"])
    env.admin.execute("ALTER ROLE personal_backup LOGIN")       # as provisioned on the laptop
    folder = env.run_dir / "phone-export"
    run = subprocess.run([sys.executable, "-B", str(REPO / "scripts/personal-export.py"), str(folder), env.pg.name], capture_output=True, text=True, timeout=120)
    check(run.returncode == 0 and "Every count equals the database" in run.stdout, run.stdout + run.stderr[-500:])
    for part in ("reminders", "later-reminders"):
        found = [row["state"] for row in json.loads((folder / f"{part}.json").read_text()) if row["title"] == title]
        check(found == ["shown on the phone"], f"{part}: {found}")


def covered(env):
    """Later in Telegram, then another reminder of the same event is shown on the phone only: the Later does not come as well.
    The day after tomorrow, because the other cases fill each hour of tomorrow."""
    title, pid = make(env, "Celesta", 12, "1 hour before, at start", days=2)
    phone = choose(env, "phone_first")
    first, second = (str(key) for key, in env.q("SELECT s.id FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence WHERE o.rule=%s ORDER BY s.minutes DESC", (pid,)))
    mark = env.api.mark()
    due(env, first)
    entry = one(wait_named(env, mark, title, 8))
    arm(env, phone)
    press(env, entry["result"]["message_id"], "rem/10")
    due(env, second)
    receipt(env, "shown", phone, second)
    telegram_due(env, entry)
    nothing(env, title, 6)
    check(env.q("SELECT closed FROM beta.daily_notice WHERE slot=%s", (int(first),)) == [("covered",)], "not covered")
    press(env, entry["result"]["message_id"], "rem/done")
    # A receipt that is older than the press, but arrives after it, ends nothing.
    title, slot, phone, entry = backup(env, "Dulcimer", 15, days=2)
    rang = datetime.now(IST) - timedelta(seconds=90)
    press(env, entry["result"]["message_id"], "rem/10")
    tell(env, "shown", phone, reminder=slot, at=rang.isoformat())
    mark = env.api.mark()
    telegram_due(env, entry)
    one(wait_named(env, mark, title))


CASES = [("L2-NOT-NEVER", never), ("L2-NOT-FIRST", first), ("L2-NOT-UNARMED", unarmed), ("L2-NOT-BOTH", both), ("L2-NOT-DONE", done),
         ("L2-NOT-LATER", later), ("L2-NOT-NEWEST", newest), ("L2-NOT-CANCELLED", cancelled), ("L2-NOT-RESTART", restart), ("L2-NOT-UNCERTAIN", uncertain),
         ("L2-NOT-OLD-LATER", old_later), ("L2-NOT-LONG-OFF", long_off), ("L2-NOT-OUTAGE", outage), ("L2-NOT-COUNTS", shown_counts), ("L2-NOT-COVERED", covered)]
