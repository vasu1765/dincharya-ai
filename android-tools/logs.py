#!/usr/bin/env python3
"""The last log lines of the debug app's own process, and of no other app. Nothing is followed; the command ends."""
import argparse
import sys

import winrun


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    winrun.add_app_argument(parser)
    parser.add_argument("--serial")
    parser.add_argument("--lines", type=int, default=300)
    args = parser.parse_args(argv)
    winrun.require_app(args.app_id)
    if not 1 <= args.lines <= 5000:
        raise winrun.Refused("--lines must be 1 to 5000")
    phone = winrun.Phone(winrun.Root.find(), args.serial)
    pid = phone.pid()
    if pid is None:
        raise winrun.Refused("the app is not running; logs are read only by its process number")
    text = phone.text("logcat", "-d", "--pid=" + pid, "-v", "time", timeout=30)
    print("\n".join(text.splitlines()[-args.lines:]))
    return 0


if __name__ == "__main__":
    sys.exit(winrun.main_guard(main))
