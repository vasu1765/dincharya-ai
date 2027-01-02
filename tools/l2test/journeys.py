"""The journeys of the phone without the phone: the same commands and the same actions over HTTP through the same front door, with the same
invented month, so that only the screens are new when the phone runs them (android-tools/journeys.py). Run: scripts/l2test.py --suite journeys."""
from datetime import datetime, timedelta
import json
import time
from uuid import uuid4

from .api_backend import answered, full, service
from .cases import IST, check
from .front import Front
from .ux import clean, tag

PORT = 8788


class Phone:
    def __init__(self, env):
        full(env)
        self.env, self.served = env, service(env, PORT + 1)
        self.front = env.shared.get("front") or Front(PORT, PORT + 1, self.served.token)
        env.shared["front"] = self.front

    def tell(self, command, *expect, absent=()):
        """What the tests ask the laptop for; `expect` stands in its answer."""
        answer = answered(self.env, self.served, command, self.front)
        check(not answer.startswith("FAILED") and all(word in answer for word in expect) and not any(word in answer for word in absent),
              f"{command}: {answer}, expected {expect} without {absent}")
        return answer

    def call(self, path, body=None):
        """(status, data) through the front door, or None when the connection just ended. A service that does not run is 502, as with tailscale serve."""
        port, self.served.port = self.served.port, PORT
        try:
            status, answer = self.served.call("/v1/" + path, "GET" if body is None else "POST", body and json.dumps(body))
            return status, answer.get("data"), answer.get("error")
        except OSError:
            return None
        finally:
            self.served.port = port

    def act(self, kind, key=None, **fields):
        key = key or str(uuid4())
        got = self.call("actions", dict(id=key, kind=kind, fields=fields))
        until = time.monotonic() + 20
        while got and got[1] and got[1]["state"] == "waiting" and time.monotonic() < until:
            time.sleep(0.3)
            got = self.call(f"actions/{key}")
        return got

    def result(self, kind, type_, **fields):
        status, data, error = self.act(kind, **fields)
        check(status == 200 and data["state"] == "done" and data["result"]["type"] == type_, f"{kind}: {status} {data} {error}")
        return data["result"]

    def confirm(self, shown, key=None):
        return self.act("preview.confirm", key=key, **{name: shown[name] for name in ("preview_id", "revision", "digest")})

    def change(self, kind, **fields):
        """Preview and Confirm."""
        shown = self.result(kind, "preview", **fields)
        status, data, error = self.confirm(shown)
        check(status == 200 and data["state"] == "done", f"{kind}: {data} {error}")
        return shown, data["result"]

    def schedule(self, title):
        status, data, _ = self.call("schedules?state=all")
        return next((one for one in data["schedules"] if one["title"] == title), None)

    def whole(self, kind, title, **fields):
        one = self.schedule(title)
        return self.change(kind, schedule_id=one["id"], revision=one["revision"], **fields)

    def one_date(self, kind, title, starts, **fields):
        return self.change(kind, schedule_id=self.schedule(title)["id"], starts=starts, **fields)


def day(n):
    return datetime.now(IST).date() + timedelta(days=n)


def line(env):
    """One line, the question "AM or PM", the answer, the check, the schedule."""
    phone, name = Phone(env), f"Violin {tag()}"
    asked = phone.result("text.send", "question", text=f"{name} on {day(9)} at 5")
    evening = next(one for one in asked["options"] if one["label"] == "5 PM")
    shown = phone.result("choice", "preview", choice=evening["choice"])
    check(shown["title"] == name and shown["after"]["time"] == "17:00", str(shown))
    phone.tell(f"saved {name}", absent=("active",))
    phone.confirm(shown)
    phone.tell(f"saved {name}", "active once 17:00", "android", f"['{day(9):%m-%d} 17:00']")
    phone.tell(f"say /rules {name}", name, "5:00 PM")


def weekly_lunar(env):
    """The form: weekly on two weekdays with length and reminder; a lunar day; both stand in Telegram."""
    phone, name, moon = Phone(env), f"Cello {tag()}", f"Fast {tag()}"
    phone.change("schedule.create", title=name, time="14:10", duration_minutes=30, reminders_before=[15], repeat=dict(kind="weekly", weekdays=[2, 4]))
    told = phone.tell(f"saved {name}", "active gregorian 14:10 30 [15] android")
    check(all(datetime.strptime(f"{day(0).year}-{text}", "%Y-%m-%d %H:%M").isoweekday() in (2, 4) for text in told.split("['")[1].rstrip("']").split("', '")
              if text >= f"{day(0):%m-%d}"), told)
    phone.tell(f"say /rules {name}", name, "2:10 PM")
    got = phone.act("schedule.create", title=moon, time="03:20", reminders_before=[], repeat=dict(kind="lunar_monthly", tithi=11, paksha="shukla"))
    if got[1]["state"] == "refused":                                    # what the form sends when nothing is saved about lunar months
        check(got[1]["refusal"]["code"] == "needs_choice", str(got))
        shared_lunar(phone)
    shown, _ = phone.change("schedule.create", title=moon, time="03:20", reminders_before=[], repeat=dict(kind="lunar_monthly", tithi=11, paksha="shukla"))
    check(shown["after"]["first"], str(shown))
    phone.tell(f"saved {moon}", "active", "03:20", "android", shown["after"]["first"][5:10])
    phone.tell(f"say /rules {moon}", moon)


def shared_lunar(phone):
    settings = phone.call("settings")[1]
    phone.change("settings.change", revision=settings["revision"], values=dict(lunar_convention="purnimanta", intercalation="ordinary", two_days="review"))


def life(env):
    """Change, pause, start again, skip, move, bring both back, cancel: each in the database, and Telegram says the same."""
    phone, name = Phone(env), f"Banjo {tag()}"
    phone.change("schedule.create", title=name, time="13:20", duration_minutes=10, reminders_before=[], repeat=dict(kind="daily"))
    phone.whole("schedule.change", name, time="13:40")
    phone.tell(f"saved {name}", "cancelled daily 13:20", "active daily 13:40")
    third = f"{day(3)}T13:40:00+05:30"
    for kind, more, there, gone in (("date.skip", {}, (), (f"{day(3):%m-%d}",)), ("date.restore", {}, (f"{day(3):%m-%d} 13:40",), ()),
                                    ("date.move", dict(to=f"{day(3)}T15:10:00+05:30"), (f"{day(3):%m-%d} 15:10",), (f"{day(3):%m-%d} 13:40",))):
        phone.one_date(kind, name, third, **more)
        phone.tell(f"saved {name}", *there, absent=gone)
    phone.one_date("date.restore", name, f"{day(3)}T15:10:00+05:30")
    phone.tell(f"saved {name}", f"{day(3):%m-%d} 13:40", absent=(f"{day(3):%m-%d} 15:10",))
    for kind, state in (("schedule.pause", "paused daily 13:40"), ("schedule.resume", "active daily 13:40"), ("schedule.cancel", "cancelled daily 13:40")):
        phone.whole(kind, name)
        phone.tell(f"saved {name}", state)
    phone.tell(f"say /rules {name}", "No ")
    clean(env)


def overlap(env):
    """Two at one time: the other stands in the check, and "Save anyway" saves."""
    phone, first, second = Phone(env), f"Harp {tag()}", f"Oboe {tag()}"
    phone.change("schedule.create", title=first, time="15:30", duration_minutes=30, reminders_before=[], repeat=dict(kind="once", date=str(day(8))))
    shown, _ = phone.change("schedule.create", title=second, time="15:45", duration_minutes=30, reminders_before=[], repeat=dict(kind="once", date=str(day(8))))
    check([one["title"] for one in shown["overlaps"]] == [first] and shown["confirm_label"] == "Save anyway", str(shown))
    phone.tell(f"saved {second}", "active once 15:45")


def setting(env):
    """The usual length from the app is that of Telegram."""
    phone = Phone(env)
    revision = phone.call("settings")[1]["revision"]
    phone.change("settings.change", revision=revision, values=dict(usual_minutes=15))
    phone.tell("say /settings", "15 min")
    phone.change("settings.change", revision=revision + 1, values=dict(usual_minutes=45))
    phone.tell("say /settings", "45 min")


def sentence(env):
    """A change by a sentence in the Assistant."""
    phone, name = Phone(env), f"Lute {tag()}"
    phone.tell(f"confirm Schedule {name} every day at 1:05 PM for 5 minutes; none")
    shown = phone.result("text.send", "preview", text=f"Cancel {name}")
    check(shown["operation"] == "cancel", str(shown))
    phone.tell(f"saved {name}", "active daily 13:05")
    phone.confirm(shown)
    phone.tell(f"saved {name}", "cancelled daily 13:05")


def both_channels(env):
    """Telegram changes the schedule while the check is open in the app: Confirm changes nothing and says so."""
    phone, name = Phone(env), f"Sitar {tag()}"
    phone.tell(f"confirm Schedule {name} every day at 1:30 PM for 5 minutes; none")
    one = phone.schedule(name)
    shown = phone.result("schedule.pause", "preview", schedule_id=one["id"], revision=one["revision"])
    phone.tell(f"confirm Cancel {name}")
    status, data, _ = phone.confirm(shown)
    check(data["state"] == "refused" and data["refusal"]["code"] == "changed", str(data))
    phone.tell(f"saved {name}", "cancelled daily 13:30", absent=("paused", "active"))


def lost(env):
    """The service takes Confirm and its answer is lost. The same Confirm again, and another one: exactly one schedule."""
    phone, name, key = Phone(env), f"Drum {tag()}", str(uuid4())
    shown = phone.result("schedule.create", "preview", title=name, time="16:20", duration_minutes=5, reminders_before=[], repeat=dict(kind="once", date=str(day(10))))
    phone.tell("lose preview.confirm")
    try:
        check(phone.confirm(shown, key) is None and phone.call(f"actions/{key}") is None, "an answer came through")
        phone.tell(f"saved {name}", f"active once 16:20 5 [] android ['{day(10):%m-%d} 16:20']")
        check(phone.call("dashboard")[0] == 200, "only the answers about actions are lost")
    finally:
        phone.tell("found")
    status, data, _ = phone.call(f"actions/{key}")
    check(data["result"]["type"] == "saved" and not data["result"]["repeated"], str(data))
    check(phone.confirm(shown, key)[1]["result"] == data["result"] and phone.confirm(shown)[1]["result"]["repeated"], "a second Confirm")
    check(phone.tell(f"saved {name}").count("once") == 1, "more than one")


def away(env):
    """The bot stopped, and the service gone: nothing is taken, nothing happens later, and both come back."""
    phone, name = Phone(env), f"Flute {tag()}"
    fields = dict(title=name, time="16:40", duration_minutes=5, reminders_before=[], repeat=dict(kind="once", date=str(day(10))))
    phone.tell("bot off")
    try:
        status, _, error = phone.act("schedule.create", **fields)
        check((status, error["code"]) == (503, "bot_off"), f"{status} {error}")
    finally:
        phone.tell("bot on")
    phone.tell("api off")
    try:
        check(phone.act("schedule.create", **fields) == (502, None, None), "the service answered")
        phone.tell(f"saved {name}", "nothing")
    finally:
        phone.tell("api on")
    phone.change("schedule.create", **fields)
    phone.tell(f"saved {name}", "active once 16:40")


def ringing(env):
    """Phone first, at the real minute. Done on the phone: Telegram sent nothing and knows it is done. With the service away: one backup."""
    phone, me = Phone(env), str(uuid4())
    first, second = f"Gong {tag()}", f"Bell {tag()}"
    now = datetime.now(IST)
    minute = (now + timedelta(seconds=75)).replace(second=0, microsecond=0) + timedelta(minutes=1)
    phone.tell("mark")
    for name, due in ((first, minute), (second, minute + timedelta(minutes=1))):
        phone.tell(f"confirm Schedule {name} on {due:%Y-%m-%d} at {due:%H:%M} for 1 minute; at start")
    try:
        phone.result("reminder.channel", "reminder", phone=me, channel="phone_first")
        feed = {one["title"]: one["id"] for one in phone.call(f"reminders?phone={me}")[1]["reminders"]}
        phone.result("reminder.armed", "reminder", phone=me, reminders=list(feed.values()))
        time.sleep(max(0, (minute - datetime.now(IST)).total_seconds()) + 1)
        for kind in ("shown", "done"):
            phone.result(f"reminder.{kind}", "reminder", phone=me, reminder=feed[first], at=datetime.now(IST).isoformat())
        phone.tell(f"reminder {first}", "cancelled done=1 phone=shown,done")
        phone.tell("api off")
        try:
            time.sleep(60 + 90 + 12 - (datetime.now(IST) - minute).total_seconds())
            told = phone.tell(f"sent {second} ·", "Backup: your phone has not confirmed this reminder.", "[Done]")
            check(told.count(second) == 1, told)
        finally:
            phone.tell("api on")
        phone.result("reminder.shown", "reminder", phone=me, reminder=feed[second], at=(minute + timedelta(minutes=1)).isoformat())
        time.sleep(5)
        check(phone.tell(f"sent {second} ·").count(second) == 1, "a second message")
        phone.tell(f"sent {first} ·", "nothing")
        phone.tell(f"reminder {second}", "sent done=0 phone=shown")
    finally:
        phone.result("reminder.channel", "reminder", phone=me, channel="telegram")
    phone.tell(f"press Done, {second} ·", "Done.")
    phone.tell(f"reminder {second}", "sent done=1")


CASES = [("L2-JRN-LINE", line), ("L2-JRN-FORM", weekly_lunar), ("L2-JRN-LIFE", life), ("L2-JRN-OVERLAP", overlap), ("L2-JRN-SETTING", setting),
         ("L2-JRN-SENTENCE", sentence), ("L2-JRN-BOTH", both_channels), ("L2-JRN-LOST", lost), ("L2-JRN-AWAY", away), ("L2-JRN-RINGING", ringing)]
