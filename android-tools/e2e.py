#!/usr/bin/env python3
"""Tests on the phone. Without --backend: the class StartTest or another one that needs no server.

With --backend, against a disposable backend: phone -> adb reverse -> Windows 127.0.0.1 -> WSL or Docker -> test API.

The test backend (package T2) must already run; it writes a 0600 JSON file with `port`, `token` and `release`.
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
    code, body = winrun.run_bounded(["curl.exe", "-sS", "-m", "10", "-H", "Authorization: Bearer " + token,
                                     f"http://127.0.0.1:{port}{HEALTH}"], 20)
    try:
        found = json.loads(body)["data"]["release"]
    except (ValueError, KeyError, TypeError):
        found = None
    if code or found != release:
        raise winrun.Refused("the service on this port is not the disposable test backend, or Windows cannot reach it")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    winrun.add_app_argument(parser)
    parser.add_argument("--backend", help="JSON file written by the test backend")
    parser.add_argument("--class", dest="test_class", help="default StartTest, or ReadOnlyJourneyTest with a backend")
    parser.add_argument("--serial")
    parser.add_argument("--timeout", type=int, default=300, help="seconds for the tests on the phone (at most 900)")
    args = parser.parse_args(argv)
    winrun.require_app(args.app_id)
    test_class = args.test_class or ("app.dincharya.e2e.ReadOnlyJourneyTest" if args.backend else "app.dincharya.StartTest")
    if not TEST_CLASS.fullmatch(test_class):
        raise winrun.Refused("only test classes of app.dincharya can run")
    if not 10 <= args.timeout <= 900:
        raise winrun.Refused("--timeout must be 10 to 900")
    extra, port, token = [], None, None
    if args.backend:
        port, token, release = read_backend(args.backend)
        check_backend(port, token, release)
        extra = ["-e", "port", str(port), "-e", "token", token]
    phone = winrun.Phone(winrun.Root.find(), args.serial)
    if port:
        phone.adb("reverse", f"tcp:{port}", f"tcp:{port}")
    try:
        output = phone.text("shell", "am", "instrument", "-w", "-e", "class", test_class, *extra,
                            winrun.RUNNER, timeout=args.timeout)
    finally:
        phone.adb("shell", "am", "force-stop", winrun.APP, check=False)
        if port:
            phone.adb("reverse", "--remove", f"tcp:{port}", check=False)
    print((output.replace(token, "TOKEN") if token else output).strip()[-4000:])
    tests, passed = result(output)
    print(f"{'PASSED' if passed else 'FAILED'}: {tests} tests")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(winrun.main_guard(main))
