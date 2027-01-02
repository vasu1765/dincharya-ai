#!/usr/bin/env python3
"""Does a reminder ring on the phone, and how late? Only the lab app, with an invented reminder and a laptop that is away.

    ring.py                  the cases below, about four minutes each, Doze 70. The phone must not be in use: the screen goes off.
    ring.py --case doze      one of them
    ring.py --case doze --backend FILE --address-file FILE
                             the reminder comes from the disposable service (api_backend.py --minutes 90), over the https address in that private
                             file: does its receipt reach the laptop while the phone is still in Doze?
    ring.py --again look     what happened, after the connection to the phone was lost
    ring.py before-restart   prepares a restart; the owner restarts and unlocks the phone within two minutes after "Ready"
    ring.py after-restart    looks what happened, within 25 minutes

An app without a connection keeps no reminders, so the lab app is first connected to a small service, which then goes away; at the end it forgets
the connection. The book of reminders is written into the lab app, and the lab app of the last build is installed again, which makes it set its alarms as
after any update. The receipt in the book says when it rang. Before a state is changed a watcher waits on the phone: it notes the screen, the
process and Doze until the due time and then takes all back, also without this laptop. What it noted decides whether a case proves its state.
Of the phone's own state only lines that name the lab app are read."""
import argparse
import base64
from datetime import datetime, timedelta, timezone
import json
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import time
from urllib.request import Request, urlopen
from uuid import uuid4

import e2e
import install
import longrun
import winrun

sys.path.insert(0, str(winrun.REPO))
from tools.l2test.front import ask_front  # noqa: E402

CASES = {"background": "screen on, another app in front", "off": "screen off", "killed": "screen off, process ended",
         "doze": "screen off, process ended, deep Doze forced"}
BOOK = "no_backup/reminders.json"
GRANT = "no_backup/ring-grant"
PERMISSION = f"--user 0 {winrun.APP} android.permission.POST_NOTIFICATIONS"
PORT = 8791                                            # only for the moment of connecting, over adb
NOTES = "/data/local/tmp/dincharya-ring"
IST = timezone(timedelta(hours=5, minutes=30))
RESTART, AROUND, AFTER = (100, 130, 160), ("900", "901", "902"), "903"      # due while the owner restarts the phone, and the later one
SOON, LATER, DEEP = 180, 1500, 3900  # seconds from the preparation to the due time. This phone refuses deep Doze with an alarm clock within an hour


def book(now, due):
    """A phone that was chosen and has fetched {id: due}."""
    at = lambda moment: moment.isoformat(timespec="seconds")
    return dict(phone="00000000-0000-4000-8000-00000000000a", channel="phone_first", checked_at=at(now),
                reminders=[dict(id=key, event_id=key, title="Invented reminder", starts=at(when), due=at(when)) for key, when in due.items()])


def restarted(saved, booted, now):
    """(passed or None while it is too early, words) for the reminders due around the restart and for the later one, the last of them."""
    due = {row["id"]: datetime.fromisoformat(row["due"]).timestamp() for row in saved.get("reminders", ())}
    for row in saved.get("receipts", ()):
        due[row["reminder"]["id"]] = datetime.fromisoformat(row["reminder"]["due"]).timestamp()
    seconds = {key: late(saved, key) for key in AROUND}
    later = AFTER in saved.get("alarms", ())
    words = ", ".join(f"{key} " + ("no receipt" if value is None else f"shown {value:.0f} s late") for key, value in seconds.items())
    words += f"; the later alarm is {'set' if later else 'NOT set'}"
    if any(key not in due for key in AROUND) or any(seconds[key] is None for key in AROUND):
        return (None if now < max((due[key] for key in AROUND if key in due), default=now) + 150 and all(key in due for key in AROUND) else False), words
    # shown after the start of the phone, and too late for an alarm that was set: it was off, or had not yet started up
    caught = [key for key in AROUND if due[key] + seconds[key] >= booted and seconds[key] > 5]
    if not caught:
        return False, "NOT PROVED: none came due while the phone was off; " + words
    return later, words


def late(saved, key):
    """Seconds from the due time to the receipt, or None while there is none."""
    for receipt in saved.get("receipts", ()):
        if receipt["reminder"]["id"] == key and receipt["what"] == "Shown":
            return (datetime.fromisoformat(receipt["at"]) - datetime.fromisoformat(receipt["reminder"]["due"])).total_seconds()
    return None


def watcher(due, until, every, undo):
    """Runs on the phone by its clock, because a plain `sleep` stands still while the processor does. One line: time, screen, process, Doze."""
    note = (f"echo $(date +%s) $(dumpsys power | grep -m1 -o 'mWakefulness=[A-Za-z]*') pid=$(pidof -s {winrun.APP}) "
            f"deep=$(dumpsys deviceidle get deep) >> {NOTES}")
    return (f"rm -f {NOTES}; while [ $(date +%s) -lt {until} ]; do {note}; sleep {every}; done; {undo}")


def notes(text):
    """[(time, screen off, process gone, deep Doze)]"""
    found = re.findall(r"^(\d+) mWakefulness=(\w+) pid=(\d*) deep=(\w+)$", text, re.M)
    return [(int(at), screen != "Awake", not pid, deep == "IDLE") for at, screen, pid, deep in found]


def unproved(case, rows, begun, due):
    """What the phone did not note as it had to be, from the change to the due time; nothing when the case proves its state."""
    rows = [row for row in rows if begun <= row[0] < due]
    wanted = dict(background=(), off=(1,), killed=(1, 2), doze=(1, 2, 3))[case]
    if not rows:
        return ["the phone noted nothing"]
    return [("", "the screen was on", "the process lived", "Doze was off")[part] for part in wanted if not all(row[part] for row in rows)]


class Away(winrun.Refused):
    pass


class Lab:
    def __init__(self, serial, again=False):
        self.root = winrun.Root.find()
        self.phone, self.serial = winrun.Phone(self.root, serial), serial
        self.apk = self.root.path / "out" / "ring.apk"
        if not again:                                               # a copy: another agent may build meanwhile
            print("revision", (self.root.path / "apk.commit").read_text().split()[-1][:12])
            shutil.copyfile(self.root.tool("src", *install.FILES[0][0].split("/")), self.apk)
        install.verify(self.root, self.apk, winrun.APP)

    def shell(self, line, **options):
        return self.phone.text("shell", line, **options)

    def inside(self, line, **options):
        return self.shell(f"run-as {winrun.APP} sh -c '{line}'", **options)

    def now(self):
        return datetime.fromtimestamp(int(self.shell("date +%s")), IST)

    def allow(self):
        # The next step can be after a restart. Keep the original choice with the invented book.
        permission = self.shell(f"dumpsys package {winrun.APP} | grep -F 'android.permission.POST_NOTIFICATIONS: granted='")
        if "granted=false" in permission:
            self.inside(f"mkdir -p no_backup; touch {GRANT}")
            self.shell(f"pm grant {PERMISSION}")
        elif "granted=true" not in permission:
            raise winrun.Refused("unknown notification permission")

    def connect(self):
        token = secrets.token_urlsafe(32)
        stub, way = longrun.Stub(token, PORT), f"tcp:{PORT}"
        stub.start()
        try:
            self.phone.adb("reverse", way, way)
            longrun.Lab(self.serial).connect(f"http://127.0.0.1:{PORT}", token)
        finally:
            self.phone.adb("reverse", "--remove", way, check=False)
            stub.stop()

    def prepare(self, *seconds):
        """Keys and due times, with their alarms set."""
        self.connect()
        self.allow()
        # After a force stop, as by clean(), Android tells an app nothing until it is opened, not even its update.
        self.shell(f"am start --user 0 -W -n {winrun.APP}/app.dincharya.MainActivity", timeout=60)
        now = self.now()
        due = {str(900 + n): now + timedelta(seconds=s) for n, s in enumerate(seconds)}
        text = base64.b64encode(json.dumps(book(now, due)).encode()).decode()
        self.inside(f"mkdir -p no_backup; echo {text} | base64 -d > {BOOK}")
        if "Success" not in self.phone.text("install", "--user", "0", "-r", "-t", winrun.windows_path(self.apk), timeout=180):
            raise winrun.Refused("the phone did not install it")
        for _ in range(20):
            if set(due) <= set(self.saved().get("alarms", ())):
                return due
            time.sleep(1)
        raise winrun.Refused("the app set no alarms after its update")

    def saved(self):
        try:
            return json.loads(self.inside(f"cat {BOOK}", check=False))
        except ValueError:
            return {}

    def on_screen(self, key):
        """Only our lines leave the phone; a notification of another app is never read."""
        return f"tag={key}" in self.shell(f"dumpsys notification | grep NotificationRecord | grep pkg={winrun.APP}", check=False)

    def watch(self, due, until, every, undo):
        line = watcher(int(due.timestamp()), int(until.timestamp()), every, undo)
        self.shell(f"nohup setsid sh -c {shlex.quote(line)} >/dev/null 2>&1 </dev/null &")
        time.sleep(2)
        if not notes(self.shell(f"cat {NOTES}", check=False)):
            raise winrun.Refused("no watcher on the phone: nothing was changed")

    def back(self, seconds=180):
        """A wireless phone can leave and come back under another name."""
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            try:
                self.phone = winrun.Phone(self.root, self.serial)
                if "here" in self.shell("echo here", check=False):
                    return
            except (winrun.Refused, subprocess.TimeoutExpired):
                pass
            time.sleep(3)
        raise Away("the phone left wireless debugging; its receipt stays there. When it is back: ring.py --again look")

    def clean(self):
        self.shell("pkill -f '[d]incharya-ring'", check=False)          # alone: it would also end a shell whose own line has that name
        self.shell(f"rm -f {NOTES}", check=False)
        try:
            longrun.Lab(self.serial).connect()                      # without a token: the app forgets the connection
        except winrun.Refused as exc:
            print("the lab app may still hold the token of a service that is gone:", exc, flush=True)
        self.shell(f"am force-stop --user 0 {winrun.APP}", check=False)
        if "temporary" in self.inside(f"test -f {GRANT} && echo temporary", check=False):
            self.shell(f"pm revoke {PERMISSION}")
        self.inside(f"rm -f {BOOK} {GRANT}", check=False)


class Laptop:
    """The disposable service, and the lab app connected to it."""

    def __init__(self, lab, backend, address_file):
        self.lab, self.link, self.address = lab, longrun.Lab(lab.serial), longrun.address_of(address_file)
        self.port, self.token, release = e2e.read_backend(backend)
        e2e.check_backend(self.port, self.token, release)
        self.name = "Gong " + "".join(chr(ord("g") + int(digit)) for digit in str(time.time_ns() // 1000 % 10 ** 7))

    def send(self, command):
        answer = ask_front(self.port, self.token, command)
        if not answer or answer.startswith("FAILED"):
            raise winrun.Refused(f"the service: {answer}")
        return answer

    def prepare(self, seconds):
        """The key and due time of a real reminder that the app fetched, set and confirmed."""
        lab, when = self.lab, (self.lab.now() + timedelta(seconds=seconds)).replace(second=0) + timedelta(minutes=1)
        self.link.connect(self.address or f"http://127.0.0.1:{self.port}", self.token)
        lab.shell(f"am force-stop --user 0 {winrun.APP}")
        lab.allow()
        self.send("mark")
        self.send(f"confirm Schedule {self.name} on {when:%Y-%m-%d} at {when:%H:%M} for 1 minute; at start")
        phone = str(uuid4())
        choice = dict(id=str(uuid4()), kind="reminder.channel", fields=dict(phone=phone, channel="phone_first"))
        with urlopen(Request(f"http://127.0.0.1:{self.port}/v1/actions", json.dumps(choice).encode(),
                             {"Authorization": "Bearer " + self.token, "Content-Type": "application/json"}), timeout=30) as answer:
            if json.load(answer)["data"]["state"] != "done":
                raise winrun.Refused("the service did not take the choice")
        text = base64.b64encode(json.dumps(dict(phone=phone, channel="phone_first")).encode()).decode()
        lab.inside(f"mkdir -p no_backup; echo {text} | base64 -d > {BOOK}")
        self.link.open()
        for _ in range(40):
            saved = lab.saved()
            for row in saved.get("reminders", ()):
                if row["title"] == self.name and row["id"] in saved.get("alarms", ()) and row["id"] in saved.get("confirmed", ()):
                    return row["id"], datetime.fromisoformat(row["due"]).astimezone(IST)
            time.sleep(1)
        raise winrun.Refused("the app did not fetch, set and confirm the reminder")

    def heard(self, due, seconds):
        """When the receipt came, as seconds after the due time by the clock of this laptop, or None."""
        while (now := time.time() - due.timestamp()) < seconds:
            if "phone=shown" in self.send("reminder " + self.name):
                return now
            time.sleep(0.5)
        return None


def run(lab, case, laptop=None):
    if laptop:
        key, due = laptop.prepare(DEEP)
    else:
        key, due = "900", lab.prepare(DEEP if case == "doze" else SOON)["900"]
    after = 200 if laptop else 20                                   # Telegram's backup would come 90 seconds after the due time
    lab.shell("input keyevent KEYCODE_HOME")
    # Doze can end wireless debugging, so the phone itself must end Doze.
    lab.watch(due, due + timedelta(seconds=after), 20 if case == "doze" else 4,
              ("dumpsys deviceidle unforce; dumpsys deviceidle motion; " if case == "doze" else "") + "input keyevent WAKEUP" if case != "background" else ":")
    if case != "background":
        lab.shell("input keyevent KEYCODE_SLEEP")
        time.sleep(3)
    if case in ("killed", "doze"):
        lab.shell(f"am kill --user 0 {winrun.APP}")
        time.sleep(2)
    if case == "doze":
        idle = lab.shell("dumpsys deviceidle force-idle").strip()
        if "deep idle mode" not in idle:
            raise winrun.Refused("no deep Doze (an alarm clock of any app within the next hour prevents it): " + idle)
    now = lab.now()
    begun, left = int(now.timestamp()) + 1, (due - now).total_seconds()
    if left < 15:
        raise winrun.Refused("the preparation took too long")
    print(f"{case}: {CASES[case]}. Due in {left:.0f} s", flush=True)
    time.sleep(left)
    heard = laptop.heard(due, 180) if laptop else None
    sent = laptop.send(f"sent {laptop.name} ·") if laptop else "nothing"
    time.sleep(max(0, due.timestamp() + after + 5 - time.time()))
    lab.back()
    rows, seconds, shown = notes(lab.shell(f"cat {NOTES}", check=False)), late(lab.saved(), key), lab.on_screen(key)
    if laptop:
        # A receipt that the laptop has is no longer in the book.
        seconds = heard if seconds is None else seconds
        before = [row for row in rows if row[0] <= due.timestamp() + (heard or 0)]
        print("the laptop heard " + (f"of it {heard:.1f} s after the due time, " + ("still in Doze" if before and before[-1][3] and any(
            row[3] and row[0] >= due.timestamp() + heard for row in rows) else "but not proved in Doze") if heard is not None else "nothing in 180 s")
            + f"; in Telegram: {sent.replace(laptop.name, 'the reminder')}", flush=True)
    faults = unproved(case, rows, begun, int(due.timestamp()))
    passed = seconds is not None and 0 <= seconds <= 10 and shown and not faults and (not laptop or heard is not None and sent == "nothing")
    seen = [row for row in rows if begun <= row[0] < due.timestamp()]
    print(f"{'PASSED' if passed else 'FAILED'}: {case}, " + ("no receipt" if seconds is None else f"rang {seconds:.1f} s after the due time")
          + (", on the screen" if shown else ", not on the screen") + "; " + ("NOT PROVED: " + ", ".join(faults) if faults else
          f"state noted {len(seen)} times, last {due.timestamp() - seen[-1][0]:.0f} s before"), flush=True)
    return passed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    winrun.add_app_argument(parser)
    parser.add_argument("step", nargs="?", choices=("cases", "look", "before-restart", "after-restart"), default="cases")
    parser.add_argument("--case", action="append", choices=CASES)
    parser.add_argument("--again", action="store_true", help="the APK of the last run of this script, not that of the last build")
    parser.add_argument("--backend", help="private file of the disposable service; only with --case doze")
    parser.add_argument("--address-file")
    parser.add_argument("--serial")
    args = parser.parse_args(argv)
    winrun.require_app(args.app_id)
    if args.backend and args.case != ["doze"]:
        raise winrun.Refused("--backend is for --case doze")
    lab = Lab(args.serial, args.again)
    keep, laptop = False, Laptop(lab, args.backend, args.address_file) if args.backend else None
    try:
        if args.step == "before-restart":
            lab.prepare(*RESTART, LATER)
            keep = True
            print("Ready. Restart the phone now and unlock it once.")
            return 0
        if args.step == "look":
            seconds = late(lab.saved(), "900")
            print("no receipt" if seconds is None else f"rang {seconds:.1f} s after the due time")
            return 1 if seconds is None or not 0 <= seconds <= 10 else 0
        if args.step == "after-restart":
            booted = lab.now().timestamp() - float(lab.shell("cat /proc/uptime").split()[0])
            until = time.monotonic() + 240
            while (found := restarted(lab.saved(), booted, lab.now().timestamp()))[0] is None and time.monotonic() < until:
                time.sleep(5)
            passed, words = found
            if passed and winrun.APP not in lab.shell(f"dumpsys alarm | grep {winrun.APP}", check=False):
                passed, words = False, words + ", but Android has none"
            print("PASSED:" if passed else "FAILED:", words)
            return 0 if passed else 1
        results = []
        for case in args.case or CASES:
            try:
                results.append(run(lab, case, laptop))
            finally:
                if case == "doze":
                    lab.shell("dumpsys deviceidle unforce; dumpsys deviceidle motion", check=False)        # a locked phone would stay in Doze without motion
                if case != "background":
                    lab.shell("input keyevent WAKEUP", check=False)
        return 0 if all(results) else 1
    except Away:
        keep = True
        raise
    finally:
        if not keep:
            lab.clean()


if __name__ == "__main__":
    sys.exit(winrun.main_guard(main))
