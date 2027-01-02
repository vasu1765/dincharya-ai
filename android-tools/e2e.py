#!/usr/bin/env python3
"""Tests on the phone. Without --backend: the class StartTest or another one that needs no server.

With --backend, against a disposable backend. Usually phone -> adb reverse -> Windows 127.0.0.1 -> WSL -> test API. With --address-file the
phone uses the https address in that private file instead (tailscale serve in front of the same port), which needs no adb reverse.

The test backend must already run: `python -m tools.l2test.api_backend`. It writes a 0600 JSON file with `port`, `token` and `release`; on
the same port the tests ask it for changes such as "api off". JOURNEYS run in this order, each in a new process of the app and as a job
of the phone itself, so they go on when wireless debugging is lost. Only the output is fetched, also later.
`release` is a random word, test-..., that the test API returns as `data.release` of /v1/health (see docs/engineering/m11/API.md).
The personal service answers with a Git revision instead, and its port 8787 is always refused."""
import argparse
import json
from pathlib import Path
import re
import shlex
import stat
import subprocess
import sys
import time

import longrun
import winrun

HEALTH = "/v1/health"
PERSONAL_PORT = 8787
E2E = "app.dincharya.e2e."
REMINDERS = E2E + "ReminderJourneyTest"
JOURNEYS = (E2E + "ActionJourneyTest", REMINDERS, E2E + "ReadOnlyJourneyTest", E2E + "RestartTest")      # most important first; the last one deletes the test token again
OUTPUT, END = "/data/local/tmp/dincharya-e2e.txt", "JOB ENDED"
CLEANING = 75                                          # seconds for the last class
LOCKED = "PHONE IS LOCKED"                             # Journey.kt
TEST_CLASS = re.compile(r"app\.dincharya(\.[a-z][a-z0-9_]*)*\.[A-Z]\w*(#\w+)?")


def read_backend(path):
    path = Path(path)
    try:
        if stat.S_IMODE(path.stat().st_mode) & 0o077:
            raise winrun.Refused("the backend file must be readable by you only (0600)")
        data = json.loads(path.read_text())
        port, token, release = int(data["port"]), data["token"], data["release"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise winrun.Refused("no usable backend file; start the test backend first") from exc
    if port == PERSONAL_PORT:
        raise winrun.Refused("8787 is the port of the personal service")
    if not (1024 <= port <= 65535 and re.fullmatch(r"[\w-]{16,}", str(token)) and re.fullmatch(r"test-[\w-]{8,}", str(release))):
        raise winrun.Refused("the backend file is damaged")
    return port, token, release


def result(output):
    """(tests, passed) from `am instrument -w`. Its exit code is 0 even when tests fail, so the text decides."""
    done = re.search(r"^OK \((\d+) tests?\)", output, re.M)
    failed = re.search(r"FAILURES!!!|INSTRUMENTATION_FAILED|INSTRUMENTATION_ABORTED|Process crashed", output)
    return (int(done.group(1)) if done else 0), bool(done and int(done.group(1)) and not failed)


def check_backend(port, token, release):
    """Asked through Windows, on the same way the phone will use."""
    for attempt in range(6):                               # Windows learns of a new listener in WSL with a delay
        code, body = winrun.run_bounded(["curl.exe", "-sS", "-m", "10", "-H", "Authorization: Bearer " + token,
                                         f"http://127.0.0.1:{port}{HEALTH}"], 20)
        try:
            found = json.loads(body)["data"]["release"]
        except (ValueError, KeyError, TypeError):
            found = None
        if not code and found == release:
            return
        time.sleep(5 if attempt < 5 else 0)
    else:
        raise winrun.Refused("the service on this port is not the disposable test backend, or Windows cannot reach it")


def job(name, extra, timeout):
    """The line for the phone's own shell. It ends by itself. The permission is only for the time of the reminders, and the phone takes it back."""
    test = shlex.join(["timeout", str(timeout), "am", "instrument", "--user", "0", "-w", "-e", "class", name, *extra, winrun.RUNNER])
    permission = f"--user 0 {winrun.APP} android.permission.POST_NOTIFICATIONS"
    steps = [test, f"am force-stop --user 0 {winrun.APP}"]
    if name.startswith(REMINDERS):
        # A pre-existing grant belongs to the owner. The shell on the phone survives a lost ADB connection.
        query = f"dumpsys package {winrun.APP} | grep -F 'android.permission.POST_NOTIFICATIONS: granted='"
        steps = [
            f'case "$({query})" in '
            f'*granted=true*) ;; *granted=false*) pm grant {permission} || exit 1; '
            f"trap 'pm revoke {permission}' EXIT ;; *) echo 'unknown notification permission'; exit 1 ;; esac",
            *steps,
        ]
    return f"({'; '.join(steps)}) > {OUTPUT} 2>&1; echo {END} >> {OUTPUT}"


def on_phone(lab, name, extra, timeout):
    """Starts one class and waits for its output, also over a lost connection."""
    lab.shell(f"rm -f {OUTPUT}; nohup setsid sh -c {shlex.quote(job(name, extra, timeout))} >/dev/null 2>&1 </dev/null &", timeout=20)
    until = time.monotonic() + timeout + 120
    while True:
        try:
            output = lab.phone().text("exec-out", "cat", OUTPUT, check=False)
            if END in output:
                lab.phone().adb("shell", "rm", "-f", OUTPUT, check=False)
                return output.replace(END, "")
        except (winrun.Refused, subprocess.TimeoutExpired):
            pass                                                         # the phone goes on without us
        if time.monotonic() > until:
            raise subprocess.TimeoutExpired("the phone", timeout)
        time.sleep(2)


def run(classes, backend, serial, timeout, address_file=None, minutes=None):
    """Each class in a new process of the app: [(name, tests, failures, passed)]. With `minutes` the phone is free again after them: a class
    gets only the time that is left without the last one, which cleans up."""
    end = time.monotonic() + minutes * 60 if minutes else None
    extra, port, token, results = [], None, None, []
    address = longrun.address_of(address_file)
    if backend:
        port, token, release = read_backend(backend)
        check_backend(port, token, release)
        extra = ["-e", "token", token, *(["-e", "address", address] if address else ["-e", "port", str(port)])]
    lab = longrun.Lab(serial)
    new = port and not address and str(port) not in re.findall(r" tcp:(\d+) ", lab.phone().text("reverse", "--list"))      # only what this run adds is removed
    try:
        if new:
            lab.phone().adb("reverse", f"tcp:{port}", f"tcp:{port}")
        for name in classes:
            left = timeout if not end else min(timeout, int(end - time.monotonic()) - (0 if name == classes[-1] else CLEANING))
            if left < (360 if name == REMINDERS else 30):
                if name != classes[-1]:
                    print(f"NOT RUN: {name.rsplit('.', 1)[1]}, no time left", flush=True)
                    results.append((name, 0, 0, False))
                    continue
                left = CLEANING
            try:
                output = on_phone(lab, name, extra, left)
            except subprocess.TimeoutExpired:
                if not end or name == classes[-1]:
                    raise
                output = "no answer of the phone in time"                # the last class still cleans up
            if LOCKED in output:
                raise winrun.Refused("the phone is locked or its screen is off: unlock it, keep it unlocked, and start again")
            for secret, word in ((token, "TOKEN"), (address, "ADDRESS"), (address and address.partition("//")[2], "ADDRESS")):
                output = output.replace(secret, word) if secret else output
            print(output.strip()[-6000:])
            tests, passed = result(output)
            failures = re.search(r"^Tests run: (\d+),\s+Failures: (\d+)", output, re.M)
            tests, failures = (int(failures[1]), int(failures[2])) if failures else (tests, 0)
            print(f"{'PASSED' if passed else 'FAILED'}: {name.rsplit('.', 1)[1]}, {tests} tests, {failures} failed", flush=True)
            results.append((name, tests, failures, passed))
    finally:
        if new:
            lab.phone().adb("reverse", "--remove", f"tcp:{port}", check=False)
    return results


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    winrun.add_app_argument(parser)
    parser.add_argument("--backend", help="JSON file written by the test backend")
    parser.add_argument("--address-file", help="private file with the https address that leads to the backend")
    parser.add_argument("--class", dest="test_class", help="default StartTest, or all journeys with a backend")
    parser.add_argument("--serial")
    parser.add_argument("--timeout", type=int, default=600, help="seconds for one class on the phone (at most 900)")
    args = parser.parse_args(argv)
    winrun.require_app(args.app_id)
    classes = (args.test_class,) if args.test_class else JOURNEYS if args.backend else ("app.dincharya.StartTest",)
    if not all(TEST_CLASS.fullmatch(name) for name in classes):
        raise winrun.Refused("only test classes of app.dincharya can run")
    if not 10 <= args.timeout <= 900:
        raise winrun.Refused("--timeout must be 10 to 900")
    return 0 if all(passed for *_, passed in run(classes, args.backend, args.serial, args.timeout, args.address_file)) else 1


if __name__ == "__main__":
    sys.exit(winrun.main_guard(main))
