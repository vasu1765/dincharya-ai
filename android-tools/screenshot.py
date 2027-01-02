#!/usr/bin/env python3
"""One picture of the phone screen, only while the debug app is in front.

The status bar of the phone is in the picture. Turn on Do Not Disturb, look at the picture, and never commit it:
pictures for the repository come from the screenshot tests, which draw invented data on the laptop."""
import argparse
from datetime import datetime
import os
import sys

import winrun

PNG = b"\x89PNG\r\n\x1a\n"


def in_front(phone):
    return winrun.resumed_package(phone.text("shell", "dumpsys", "activity", "activities")) == winrun.APP


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    winrun.add_app_argument(parser)
    parser.add_argument("--serial")
    parser.add_argument("--out", help="folder outside the repository (default ~/dincharya-android-out)")
    args = parser.parse_args(argv)
    winrun.require_app(args.app_id)
    folder = winrun.output_folder(args.out)
    phone = winrun.Phone(winrun.Root.find(), args.serial)
    if not in_front(phone):
        raise winrun.Refused(f"{winrun.APP} is not in front")
    picture = phone.adb("exec-out", "screencap", "-p", timeout=30)
    if not in_front(phone):                      # another app may have come up meanwhile
        raise winrun.Refused("another app came to the front; the picture was dropped")
    if not picture.startswith(PNG):
        raise winrun.Refused("the phone sent no picture")
    path = folder / f"screen-{datetime.now():%Y%m%d-%H%M%S}.png"
    with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as handle:
        handle.write(picture)
    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(winrun.main_guard(main))
