#!/usr/bin/env python3
"""Bounded full offline suite: one child interpreter, an overall timeout, and a visible FAIL on timeout.

    PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/run-tests.py [--timeout SECONDS] [-p PATTERN] [-q]

The suite is the ordinary `unittest discover -s tests` set, except that tests/test_lunar_application.py is never run
in-process: its SDK tests run only through tests/test_lunar_application_bounded.py (a bounded subprocess wrapper that
turns a teardown hang into a failure with a thread dump). A timeout kills the child's process group, prints the test and
module that were running, and exits 2. Exit codes: 0 all passed, 1 test failures, 2 timeout (never a pass)."""
import argparse
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
EXCLUDED_MODULES = ("test_lunar_application",)   # direct SDK tests: bounded wrapper only

CHILD = r"""
import os, sys, unittest
progress, excluded, pattern, verbosity, start, top = sys.argv[1], tuple(sys.argv[2].split(",")), sys.argv[3], int(sys.argv[4]), sys.argv[5], sys.argv[6]

def flatten(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from flatten(item)
        else:
            yield item

class Result(unittest.TextTestResult):
    def startTest(self, test):
        with open(progress, "w") as handle:
            handle.write(test.id())
        super().startTest(test)

loader = unittest.TestLoader()
suite = unittest.TestSuite(t for t in flatten(loader.discover(start, pattern=pattern, top_level_dir=top))
                           if not t.id().startswith(tuple(m + "." for m in excluded)))
result = unittest.TextTestRunner(verbosity=verbosity, resultclass=Result).run(suite)
sys.exit(0 if result.wasSuccessful() else 1)
"""


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--timeout", type=int, default=3600, help="overall limit in seconds (default 3600)")
    p.add_argument("-p", "--pattern", default="test*.py", help="unittest discovery pattern (default test*.py)")
    p.add_argument("--tests-dir", default="tests", help="directory to discover (default tests; changes only for the runner's own tests)")
    p.add_argument("--exclude", action="append", help="module excluded from in-process discovery (repeatable; default: the direct lunar SDK tests)")
    p.add_argument("-q", "--quiet", action="store_true", help="dot output instead of one line per test")
    args = p.parse_args(argv)
    with tempfile.TemporaryDirectory() as scratch:
        progress = Path(scratch) / "running"
        progress.write_text("(before the first test)")
        excluded = args.exclude if args.exclude is not None else list(EXCLUDED_MODULES)
        tests_dir = Path(args.tests_dir).resolve()
        top = tests_dir   # as `unittest discover -s tests`: modules are named test_x
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=str(ROOT))
        started = time.monotonic()
        child = subprocess.Popen(
            [sys.executable, "-B", "-c", CHILD, str(progress), ",".join(excluded), args.pattern, "1" if args.quiet else "2", str(tests_dir), str(top)],
            cwd=ROOT, env=env, start_new_session=True)
        try:
            code = child.wait(timeout=args.timeout)
        except subprocess.TimeoutExpired:
            running = progress.read_text()
            module = running.rsplit(".", 2)[0] if running.count(".") >= 2 else running
            os.killpg(child.pid, signal.SIGTERM)    # lets a Docker-backed test's harness remove its own container
            try:
                child.wait(30)
            except subprocess.TimeoutExpired:
                os.killpg(child.pid, signal.SIGKILL)
                child.wait()
            print(f"\nFAIL: TIMEOUT after {args.timeout}s while running module {module}\n      test: {running}", flush=True)
            return 2
        print(f"\nsuite finished in {time.monotonic() - started:.0f}s with exit {code}", flush=True)
        return 0 if code == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
