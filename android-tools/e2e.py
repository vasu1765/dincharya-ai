#!/usr/bin/env python3
"""Tests on the phone. Without --backend: the class StartTest or another one that needs no server.

With --backend, against a disposable backend: phone -> adb reverse -> Windows 127.0.0.1 -> WSL or Docker -> test API.

The test backend must already run: `python -m tools.l2test.api_backend`. It writes a 0600 JSON file with `port`, `token`, `release` and
`control`, the port on which the tests ask it for changes such as "api off". JOURNEYS run in this order, each in a new process of the app.
`release` is a random word, test-..., that the test API returns as `data.release` of /v1/health (see docs/engineering/m11/API.md).
The personal service answers with a Git revision instead, and its port 8787 is always refused."""
import argparse
import json
from pathlib import Path
import re
import stat
import sys

import winrun

HEALTH = "/v1/health"
PERSONAL_PORT = 8787
JOURNEYS = ("app.dincharya.e2e.ReadOnlyJourneyTest", "app.dincharya.e2e.RestartTest")      # the last one deletes the test token again
LOCKED = "PHONE IS LOCKED"                             # Journey.kt
TEST_CLASS = re.compile(r"app\.dincharya(\.[a-z][a-z0-9_]*)*\.[A-Z]\w*(#\w+)?")


def read_backend(path):
    path = Path(path)
    try:
        if stat.S_IMODE(path.stat().st_mode) & 0o077:
            raise winrun.Refused("the backend file must be readable by you only (0600)")
        data = json.loads(path.read_text())
        port, token, release, control = int(data["port"]), data["token"], data["release"], int(data["control"])
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise winrun.Refused("no usable backend file; start the test backend first") from exc
    if PERSONAL_PORT in (port, control):
        raise winrun.Refused("8787 is the port of the personal service")
    if not (1024 <= port <= 65535 and 1024 <= control <= 65535 and port != control and re.fullmatch(r"[\w-]{16,}", str(token)) and re.fullmatch(r"test-[\w-]{8,}", str(release))):
        raise winrun.Refused("the backend file is damaged")
    return port, token, release, control


def result(output):
    """(tests, passed) from `am instrument -w`. Its exit code is 0 even when tests fail, so the text decides."""
    done = re.search(r"^OK \((\d+) tests?\)", output, re.M)
    failed = re.search(r"FAILURES!!!|INSTRUMENTATION_FAILED|INSTRUMENTATION_ABORTED|Process crashed", output)
    return (int(done.group(1)) if done else 0), bool(done and int(done.group(1)) and not failed)


def check_backend(port, token, release):
    """Asked through Windows, on the same way the phone will use."""
    code, body = winrun.run_bounded(["curl.exe", "-sS", "-m", "10", "-H", "Authorization: Bearer " + token,
                                     f"http://127.0.0.1:{port}{HEALTH}"], 20)
    try:
        found = json.loads(body)["data"]["release"]
    except (ValueError, KeyError, TypeError):
        found = None
    if code or found != release:
        raise winrun.Refused("the service on this port is not the disposable test backend, or Windows cannot reach it")


def run(classes, backend, serial, timeout):
    """Each class in a new process of the app: [(name, tests, failures, passed)]."""
    extra, ports, token, results = [], (), None, []
    if backend:
        port, token, release, control = read_backend(backend)
        check_backend(port, token, release)
        extra, ports = ["-e", "port", str(port), "-e", "control", str(control), "-e", "token", token], (port, control)
    phone = winrun.Phone(winrun.Root.find(), serial)
    there = re.findall(r" tcp:(\d+) ", phone.text("reverse", "--list")) if ports else []
    new = [port for port in ports if str(port) not in there]              # only what this run adds is removed
    try:
        for port in new:
            phone.adb("reverse", f"tcp:{port}", f"tcp:{port}")
        for name in classes:
            try:
                output = phone.text("shell", "am", "instrument", "--user", "0", "-w", "-e", "class", name, *extra, winrun.RUNNER, timeout=timeout)
            finally:
                phone.adb("shell", "am", "force-stop", "--user", "0", winrun.APP, check=False)
            if LOCKED in output:
                raise winrun.Refused("the phone is locked or its screen is off: unlock it, keep it unlocked, and start again")
            print((output.replace(token, "TOKEN") if token else output).strip()[-4000:])
            tests, passed = result(output)
            failures = re.search(r"^Tests run: (\d+),\s+Failures: (\d+)", output, re.M)
            tests, failures = (int(failures[1]), int(failures[2])) if failures else (tests, 0)
            print(f"{'PASSED' if passed else 'FAILED'}: {name.rsplit('.', 1)[1]}, {tests} tests, {failures} failed", flush=True)
            results.append((name, tests, failures, passed))
    finally:
        for port in new:
            phone.adb("reverse", "--remove", f"tcp:{port}", check=False)
    return results


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    winrun.add_app_argument(parser)
    parser.add_argument("--backend", help="JSON file written by the test backend")
    parser.add_argument("--class", dest="test_class", help="default StartTest, or all journeys with a backend")
    parser.add_argument("--serial")
    parser.add_argument("--timeout", type=int, default=300, help="seconds for one class on the phone (at most 900)")
    args = parser.parse_args(argv)
    winrun.require_app(args.app_id)
    classes = (args.test_class,) if args.test_class else JOURNEYS if args.backend else ("app.dincharya.StartTest",)
    if not all(TEST_CLASS.fullmatch(name) for name in classes):
        raise winrun.Refused("only test classes of app.dincharya can run")
    if not 10 <= args.timeout <= 900:
        raise winrun.Refused("--timeout must be 10 to 900")
    return 0 if all(passed for *_, passed in run(classes, args.backend, args.serial, args.timeout)) else 1


if __name__ == "__main__":
    sys.exit(winrun.main_guard(main))
