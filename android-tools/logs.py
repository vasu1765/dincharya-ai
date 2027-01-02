#!/usr/bin/env python3
"""The last log lines of the debug app's own process, and of no other app: crashes, errors and warnings, and everything under the app's
own tags. --all adds the lines that Android and the maker of the phone write there. Nothing is followed; the command ends."""
import argparse
import re
import sys

import winrun


LINE = re.compile(r"\S+ \S+ ([VDIWEF])/(.*?)\s*\(\s*\d+\): ")           # logcat -v time
OWN = ("Dincharya", "AndroidRuntime", "System.err", "TestRunner")


def useful(line):
    found = LINE.match(line)
    return not found or found[1] in "WEF" or found[2].startswith(OWN)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    winrun.add_app_argument(parser)
    parser.add_argument("--serial")
    parser.add_argument("--lines", type=int, default=300)
    parser.add_argument("--all", action="store_true", help="also the system's lines")
    args = parser.parse_args(argv)
    winrun.require_app(args.app_id)
    if not 1 <= args.lines <= 5000:
        raise winrun.Refused("--lines must be 1 to 5000")
    phone = winrun.Phone(winrun.Root.find(), args.serial)
    pid = phone.pid()
    if pid is None:
        raise winrun.Refused("the app is not running; logs are read only by its process number")
    text = phone.text("logcat", "-d", "--pid=" + pid, "-v", "time", timeout=30)
    print("\n".join([line for line in text.splitlines() if args.all or useful(line)][-args.lines:]))
    return 0


if __name__ == "__main__":
    sys.exit(winrun.main_guard(main))
