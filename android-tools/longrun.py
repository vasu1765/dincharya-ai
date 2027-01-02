#!/usr/bin/env python3
"""How well the lab app reaches the laptop, over hours and through broken connections. Needs `install.py --tests`.

    longrun.py run --hours 8 [--every 15]      one command: a small service with the invented examples, the lab app connected to it, a look
                                               every 15 minutes also in Doze, and at the end the summary. Ctrl+C ends it earlier
    longrun.py cases [NAME ...]                scripted losses while the app is open: service, screen, doze, wifi, airplane
    longrun.py collect                         only fetch the lines of the phone and print the summary

With --address-file FILE the phone uses the https address in that private file (tailscale serve in front of 127.0.0.1:8788), else adb reverse.
The lines hold times, kinds of network, states and numbers: no address, no token, no content. They stay in ~/dincharya-android-out.
`wifi` and `airplane` really switch the network of the phone off for 25 seconds; the phone itself switches it on again."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import statistics
import subprocess
import sys
import threading
import time

import winrun

PORT = 8788                                            # never 8787, the personal service
IST = timezone(timedelta(hours=5, minutes=30))
LAB = "app.dincharya.lab"
EXAMPLES = winrun.REPO / "tests/fixtures/api-v1"
VPN = "com.tailscale.ipn"
WIFI_BACK = 25


# -- the service ------------------------------------------------------------------------------------------------------
class Stub:
    """The examples of the API contract with the time of now. So small that it may run for hours without the lock of the heavy jobs."""

    def __init__(self, token, port=PORT):
        self.token, self.port, self.asked, self.database, self.server = token, port, 0, True, None
        self.files = {}
        for row in json.loads((EXAMPLES / "index.json").read_text()):
            if row["method"] == "GET" and row["status"] == 200:
                self.files.setdefault(row["path"].partition("?")[0], (EXAMPLES / row["file"]).read_text())

    def answer(self, path, authorization):
        self.asked += 1
        if authorization != f"Bearer {self.token}":
            return 401, json.dumps(dict(error=dict(code="unauthorized", message="Token missing or wrong")))
        if not self.database:
            return 503, json.dumps(dict(error=dict(code="database_unavailable", message="x")))
        body = self.files.get(path.partition("?")[0])
        if body is None:
            return 404, json.dumps(dict(error=dict(code="not_found", message="x")))
        now = datetime.now(IST)
        return 200, json.dumps(dict(json.loads(body), as_of=now.isoformat(timespec="seconds"), today=f"{now:%Y-%m-%d}"))

    def start(self):
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                status, text = stub.answer(self.path, self.headers.get("Authorization"))
                data = text.encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *_):
                pass
        self.server = ThreadingHTTPServer(("127.0.0.1", self.port), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server = None


# -- the lines of the phone ---------------------------------------------------------------------------------------------
LINE = re.compile(r"(\d{13}) (look|link|boot) (.*)")


def read(text):
    """[dict(at, what, and its facts)]. Anything else in the file is left out."""
    rows = []
    for line in text.splitlines():
        if found := LINE.fullmatch(line.strip()):
            rows.append(dict(part.partition("=")[::2] for part in found[3].split()) | dict(at=int(found[1]) / 1000, what=found[2]))
    return rows


def losses(rows):
    """What an open screen saw: [(at, kind, seconds until Connected or None)]."""
    found, lost = [], None
    for row in rows:
        if row["what"] != "link":
            continue
        if row["state"] == "Connected":
            if lost:
                found.append((lost["at"], lost["state"], round(row["at"] - lost["at"], 1)))
            lost = None
        elif row["state"] not in ("Trying", "NotSet") and not lost:
            lost = row
    return found + ([(lost["at"], lost["state"], None)] if lost else [])


def summary(rows):
    looks = [row for row in rows if row["what"] == "look"]
    if not looks:
        return ["no looks were recorded"]
    clock = lambda at: f"{datetime.fromtimestamp(at, IST):%d %b %H:%M:%S}"
    hours = (looks[-1]["at"] - looks[0]["at"]) / 3600
    good = [row for row in looks if row["state"] == "Connected"]
    first = [row for row in looks if row["first"] == "Connected"]
    out = [f"{len(looks)} looks in {hours:.1f} hours: {len(first)} answered within 2.5 s at the first try, {len(good) - len(first)} after a new try, "
           f"{len(looks) - len(good)} not within 25 s"]
    for name in ("screen=off", "screen=on", "doze=yes", "net=wifi", "net=mobile"):
        key, value = name.split("=")
        some = [row for row in looks if value in row[key].split("+")]
        if some:
            out.append(f"  {name}: {sum(row['first'] == 'Connected' for row in some)} of {len(some)} at the first try")
    times = sorted(int(row["ms"]) for row in first)
    if times:
        out.append(f"time of an answer: median {statistics.median(times):.0f} ms, slowest {times[-1]} ms")
    out.append(f"latest alarm: {max(int(row['late']) for row in looks)} s late; longest time between two looks: "
               f"{max([b['at'] - a['at'] for a, b in zip(looks, looks[1:])] or [0]) / 60:.0f} min")
    for row in looks:
        if row["first"] != "Connected":
            out.append(f"  {clock(row['at'])} {row['first']}, net={row['net']} doze={row['doze']}: " +
                       (f"back after {int(row['after']) / 1000:.1f} s" if row["state"] == "Connected" else "not back within 25 s"))
    for at, state, seconds in losses(rows):
        out.append(f"  open screen, {clock(at)} {state}: " + ("not back" if seconds is None else f"back after {seconds} s"))
    out += [f"  {clock(row['at'])} the phone had started again" for row in rows if row["what"] == "boot"]
    out.append(f"battery: {looks[0]['battery']} % to {looks[-1]['battery']} %")
    return out


# -- the phone ----------------------------------------------------------------------------------------------------------
class Lab:
    def __init__(self, serial=None):
        self.root, self.serial = winrun.Root.find(), serial

    def phone(self, seconds=60):
        """A wireless phone goes and comes back; its name can change meanwhile."""
        until = time.monotonic() + seconds
        while True:
            try:
                return winrun.Phone(self.root, self.serial)
            except (winrun.Refused, subprocess.TimeoutExpired):
                if time.monotonic() > until:
                    raise
                time.sleep(2)

    def shell(self, *command, **options):
        return self.phone().text("shell", *command, **options)

    def connect(self, address=None, token=None):
        extra = ["-e", "address", address, "-e", "token", token] if token else []
        out = self.shell("am", "instrument", "--user", "0", "-w", "-e", "class", "app.dincharya.e2e.ConnectStep", *extra, winrun.RUNNER, timeout=60)
        if "OK (1 test)" not in out:
            raise winrun.Refused("the lab app was not connected; run install.py --tests first")

    def tell(self, action, *extra):
        """32: also an app that was never opened or was stopped."""
        self.shell("am", "broadcast", "--user", "0", "-f", "32", "-n", f"{winrun.APP}/{LAB}.Recorder", "-a", f"{LAB}.{action}", *extra)

    def open(self):
        self.shell("am", "start", "--user", "0", "-W", "-n", f"{winrun.APP}/app.dincharya.MainActivity", timeout=60)

    def lines(self):
        return self.phone().text("exec-out", "run-as", winrun.APP, "--user", "0", "cat", "files/link.log", check=False)

    def background(self, script):
        """Goes on when the connection to this laptop ends."""
        self.shell(f"nohup setsid sh -c '{script}' >/dev/null 2>&1 &", timeout=20)

    def power(self):
        """What Android says about the energy of the lab app and of the VPN since the last full charge. Nothing of other apps is printed."""
        found = []
        for name in (winrun.APP, VPN):
            listed = self.shell("cmd", "package", "list", "packages", "-U", "--user", "0", name, check=False)
            number = re.search(rf"^package:{re.escape(name)} uid:10(\d+)$", listed, re.M)
            # filtered on the phone: the list there has every app
            line = self.shell(f"dumpsys batterystats --charged {name} | grep -m 1 'UID u0a{int(number[1])}: '", timeout=60, check=False) if number else ""
            use = re.search(r": ([\d.]+)", line)
            found.append(f"{name}: {use[1] + ' mAh' if use else 'not given'}")
        return "energy since the last full charge: " + "; ".join(found)


def save(text, lines):
    folder = winrun.output_folder(None)
    path = folder / f"link-{datetime.now():%Y%m%d-%H%M%S}.log"
    with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as out:
        out.write(text)
    print("\n".join(lines), f"lines in {path}", sep="\n", flush=True)


def address_of(file):
    if not file:
        return None
    path = Path(file)
    if path.stat().st_mode & 0o077:
        raise winrun.Refused("the file with the address must be readable by you only (0600)")
    text = path.read_text().strip()
    if not re.fullmatch(r"https://[a-z0-9.-]+(:\d{2,5})?", text):
        raise winrun.Refused("the file must hold one https address")
    return text


@contextmanager
def connected(lab, address):
    """The service and the lab app on it; afterwards the app has no connection and the service is gone."""
    token = secrets.token_urlsafe(32)
    stub, reverse = Stub(token), None
    stub.start()
    try:
        if not address:
            reverse = (f"tcp:{PORT}",) * 2
            lab.phone().adb("reverse", *reverse)
        lab.connect(address or f"http://127.0.0.1:{PORT}", token)
        yield stub
    finally:
        try:
            lab.tell("STOP")
            lab.connect()
            lab.shell("am", "force-stop", "--user", "0", winrun.APP)
            if reverse:
                lab.phone().adb("reverse", "--remove", reverse[0], check=False)
        except (winrun.Refused, subprocess.TimeoutExpired) as exc:
            print(f"the phone could not be cleaned ({exc}); run: longrun.py collect", flush=True)
        stub.stop()


def run(lab, address, hours, every):
    with connected(lab, address) as stub:
        lab.tell("START", "--ei", "minutes", str(round(hours * 60)), "--ei", "every", str(every))
        print(f"recording for {hours:g} hours, a look every {every} minutes; the phone can be used as always", flush=True)
        try:
            until = time.time() + hours * 3600
            while (left := until - time.time()) > 0:
                time.sleep(min(left, 60))
        except KeyboardInterrupt:
            print("ended earlier", flush=True)
        text = lab.lines()
        save(text, summary(read(text)) + [f"the service was asked {stub.asked} times", lab.power()])
    return 0


# -- scripted losses ----------------------------------------------------------------------------------------------------
def service(lab, stub):
    """Long enough for an open screen that asks only every two minutes while all is well."""
    stub.stop()
    time.sleep(150)
    stub.start()
    return 150


def screen_off(lab):
    status = lab.shell("dumpsys power | grep mWakefulness=")
    state = re.search(r"mWakefulness=(\w+)", status)
    if not state or state[1] not in ("Awake", "Dozing", "Asleep"):
        raise winrun.Refused("cannot verify the screen state")
    return state[1] != "Awake"


def screen(lab, stub):
    try:
        begun = float(lab.shell("date", "+%s"))
        lab.shell("input", "keyevent", "SLEEP")
        time.sleep(90)
        if not screen_off(lab):
            raise winrun.Refused("the screen did not stay off: this case proves nothing")
        lab.tell("LOOK")
        time.sleep(28)  # LOOK can retry for 25 seconds before it writes the line
        if not any(row["at"] >= begun and row["what"] == "look" and row["screen"] == "off"
                   and row["state"] == "Connected" for row in read(lab.lines())):
            raise winrun.Refused("no connected look while the screen was off")
    finally:
        lab.shell("input", "keyevent", "WAKEUP")


def undone(lab, change, seconds, undo):
    """The phone itself takes the change back: the undo is its own process there and waits before the change is made."""
    lab.background(f"sleep {seconds}; {undo}")
    if not lab.shell(f"sleep 1; pgrep -f '^sleep {seconds}$'", check=False).strip():
        raise winrun.Refused("the undo does not wait on the phone: nothing was changed")
    lab.background(change)


def doze(lab, stub):
    """The looks come from a receiver, like those of a reminder, and are started on the phone: the connection may end in Doze."""
    look = f"am broadcast --user 0 -f 32 -n {winrun.APP}/{LAB}.Recorder -a {LAB}.LOOK"
    if lab.shell("dumpsys deviceidle get force").strip() != "false" or "UPDATES STOPPED" in lab.shell("dumpsys battery"):
        raise winrun.Refused("idle or battery already overridden")
    # a phone on its charger turns the screen on when the power goes, so the power goes first
    undone(lab, "dumpsys battery unplug; sleep 3; input keyevent SLEEP; sleep 3; dumpsys deviceidle force-idle; "
                f"for i in 1 2 3; do sleep 20; {look}; done",
           105, "dumpsys deviceidle unforce; dumpsys deviceidle motion; dumpsys battery reset; input keyevent WAKEUP")
    time.sleep(110)
    lab.phone(seconds=180)
    return None


def require_network(lab):
    if lab.shell("settings get global airplane_mode_on").strip() != "0":
        raise winrun.Refused("airplane mode must start and finish off")
    if lab.shell("settings get global wifi_on").strip() != "1":
        raise winrun.Refused("Wi-Fi must start and finish on")


def wifi(lab, stub):
    require_network(lab)
    undone(lab, "svc wifi disable", WIFI_BACK, "svc wifi enable")
    return WIFI_BACK


def airplane(lab, stub):
    require_network(lab)
    undone(lab, "cmd connectivity airplane-mode enable", WIFI_BACK, "cmd connectivity airplane-mode disable")
    return WIFI_BACK


CASES = {"service": service, "screen": screen, "doze": doze, "wifi": wifi, "airplane": airplane}


def verdict(name, rows, gone):
    """(passed, words). `gone`: for how long the way was really cut; what is longer is the time the app needed."""
    looks, lost = [row for row in rows if row["what"] == "look"], losses(rows)
    if name == "doze":
        good = sum(row["first"] == "Connected" and row["doze"] == "yes" and row["screen"] == "off" for row in looks)
        return good == len(looks) >= 3, f"{good} of {len(looks)} looks in Doze answered at the first try, slowest {max([int(r['ms']) for r in looks] or [0])} ms"
    if any(seconds is None for *_, seconds in lost):
        return False, "the app did not come back"
    words = "; ".join(f"{state} for {seconds} s" for _, state, seconds in lost) or "no loss was seen"
    if gone and lost:
        words += f"; the way was cut for {gone} s"
    if name in ("wifi", "airplane"):
        if not looks or looks[-1]["state"] != "Connected" or "wifi" not in looks[-1]["net"].split("+"):
            return False, "no successful probe over restored Wi-Fi"
        if not any("wifi" not in row["net"].split("+") for row in rows):
            return False, "no evidence of leaving Wi-Fi"
        if name == "airplane" and not any(row["state"] == "PhoneOffline" for row in rows):
            return False, "no offline state in airplane mode"
    return bool(lost) or name != "service", words


def cases(lab, address, names):
    bad = 0
    with connected(lab, address) as stub:
        lab.tell("START", "--ei", "minutes", "60", "--ei", "every", "59")
        lab.shell("input", "keyevent", "WAKEUP")
        lab.open()
        time.sleep(8)
        for name in names:
            begun = float(lab.shell("date", "+%s"))
            gone = CASES[name](lab, stub)
            time.sleep((WIFI_BACK if name in ("wifi", "airplane") else 0) + 45)
            if name in ("wifi", "airplane"):
                # The VPN can be back minutes before wireless debugging advertises itself again.
                lab.phone(seconds=360)
                require_network(lab)
                lab.tell("LOOK")
                time.sleep(28)
            text = lab.lines()
            passed, words = verdict(name, [row for row in read(text) if row["at"] >= begun], gone)
            bad += not passed
            print(f"{'PASSED' if passed else 'FAILED'} {name}: {words}", flush=True)
        save(text, [])
    return 1 if bad else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    winrun.add_app_argument(parser)
    parser.add_argument("work", choices=("run", "cases", "collect"))
    parser.add_argument("names", nargs="*", help="cases; all without a name")
    parser.add_argument("--hours", type=float, default=8)
    parser.add_argument("--every", type=int, default=15, help="minutes between two looks, at least 10")
    parser.add_argument("--address-file")
    parser.add_argument("--serial")
    args = parser.parse_args(argv)
    winrun.require_app(args.app_id)
    if set(args.names) - set(CASES) or not 0 < args.hours <= 24 or not 10 <= args.every <= 60:
        raise winrun.Refused("cases are " + ", ".join(CASES) + "; at most 24 hours, a look every 10 to 60 minutes")
    lab, address = Lab(args.serial), address_of(args.address_file)
    if args.work == "collect":
        text = lab.lines()
        save(text, summary(read(text)))
        return 0
    if args.work == "run":
        return run(lab, address, args.hours, args.every)
    return cases(lab, address, args.names or list(CASES))


if __name__ == "__main__":
    sys.exit(winrun.main_guard(main))
