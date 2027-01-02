#!/usr/bin/env python3
"""The journeys of the phone without the phone. Through idle-run.sh:

    rehearse.py [--class ActionJourneyTest[#test]] [--revision COMMIT] [--backend FILE]

It starts the disposable backend and runs the same test classes with Robolectric on Windows against it: the real screens, the real service,
bot and database, the simulated Telegram. Missing there: the Keystore, alarms that ring, notifications on a screen, a second process, the
network of the phone. With --backend a backend that already runs is used."""
import argparse
from contextlib import nullcontext
import re
import sys
import xml.etree.ElementTree as xml

import build
import e2e
import pictures
import winrun

CLASSES = [name.rsplit(".", 1)[1] for name in (*e2e.JOURNEYS[:-1], pictures.PICTURES)]          # RestartTest needs a second process
REPORTS = "app/build/test-results/testLabUnitTest"


def report(folder, token):
    """(tests, failures) of the last run, with the first lines of each failure."""
    tests, bad = 0, 0
    for file in sorted(folder.glob("TEST-app.dincharya.e2e.*.xml")):
        for shown in file.read_text(errors="replace").split("INSTEAD OF ")[1:]:                   # what stood on the screen; Journey.find writes it
            print("INSTEAD OF " + shown.replace(token, "TOKEN")[:3000])
        for case in xml.parse(file).iter("testcase"):
            failure = case.find("failure")
            tests, bad = tests + 1, bad + (failure is not None)
            print(f"{'PASSED' if failure is None else 'FAILED'} {case.get('name')} {float(case.get('time')):.1f} s")
            if failure is not None:
                print("   " + "\n   ".join([line for line in (failure.text or "").replace(token, "TOKEN").splitlines() if "e2e" in line or not line.startswith("\tat")][:14]))
    return tests, bad


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--class", dest="classes", action="append", help="default: " + ", ".join(CLASSES))
    parser.add_argument("--revision")
    parser.add_argument("--backend", help="file of a backend that already runs")
    args = parser.parse_args(argv)
    winrun.require_idle_run()
    names = args.classes or CLASSES
    if not all(re.fullmatch(r"[A-Z]\w+(#\w+)?", name) for name in names):
        raise winrun.Refused("only names of test classes")
    root = winrun.Root.find()
    facts, reports = root.path / "journeys.properties", root.path / "src" / REPORTS
    for old in reports.glob("TEST-app.dincharya.e2e.*.xml"):
        old.unlink()
    with nullcontext(args.backend) if args.backend else pictures.backend() as file:
        port, token, release = e2e.read_backend(file)
        e2e.check_backend(port, token, release)
        try:
            facts.write_text(f"port={port}\ntoken={token}\n")
            code, commit, _ = build.run("rehearse", args.revision, f' "-Pjourneys={root.win}\\journeys.properties"' + "".join(
                " --tests " + e2e.E2E + name.replace("#", ".") for name in names))
        finally:
            facts.unlink(missing_ok=True)
    tests, bad = report(reports, token)
    print(f"{'PASSED' if tests and not bad and not code else 'FAILED'}: {tests} tests, {bad} failed, at {commit[:12]}")
    return 0 if tests and not bad and not code else 1


if __name__ == "__main__":
    sys.exit(winrun.main_guard(main))
