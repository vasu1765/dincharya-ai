#!/usr/bin/env python3
"""Link the app on the phone with the service on this laptop, over the USB cable.

Run it again after the cable, the phone or the laptop was off: Android forgets the link.
It serves the personal app and its service, for the time until the app has its own connection. With --keep it stays and sets the link again each time it is lost: wireless debugging breaks every few minutes and comes
back alone, but without the link. Ctrl+C ends it. With --token it also makes a new token and types it into the field that you tapped. The token is not shown."""
import argparse
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

import winrun

PORT = 8787


def link(phone):
    phone.adb("reverse", f"tcp:{PORT}", f"tcp:{PORT}")


def keep(connect, pause=time.sleep, now=lambda: time.strftime("%H:%M:%S")):
    """Looks every five seconds. Says only what changed, so the times of the losses can be read afterwards."""
    state = None
    while True:
        try:
            phone = connect()
            there = f"tcp:{PORT} " in phone.text("reverse", "--list", timeout=10)
            if not there:
                link(phone)
            new = "linked" if there or state is None else "linked again"
        except (winrun.Refused, subprocess.TimeoutExpired):
            new = "the phone is away"
        if new != state and not (new == "linked" and state == "linked again"):
            print(now(), new, flush=True)
        state = new
        pause(5)


def new_token(release):
    """A new token of the installed service. The former one ends at once."""
    done = subprocess.run([sys.executable, "-B", str(release / "scripts/personal-api.py"), "token"], capture_output=True, text=True, timeout=60)
    lines = done.stdout.split()
    if done.returncode or not lines or not re.fullmatch(r"[A-Za-z0-9_-]{20,}", lines[-1]):
        raise winrun.Refused("no token: run personal-api.py setup in the release folder first")
    return lines[-1]


def type_token(phone, make):
    """Through the input of the shell, so that the token is in no command line."""
    front = winrun.resumed_package(phone.text("shell", "dumpsys", "activity", "activities"))
    if front != winrun.PERSONAL:
        raise winrun.Refused("open Dincharya on the phone, then Settings, Connect, and tap the field Token")
    with tempfile.TemporaryFile() as keys:
        keys.write(f"input text {make()}\nexit\n".encode())
        keys.seek(0)
        code, _ = winrun.run_bounded([phone.adb_exe, "-s", phone.serial, "shell"], 30, stdin=keys)
    if code:
        raise winrun.Refused("the phone did not take the token; run this again")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--serial", help="needed only with more than one device")
    parser.add_argument("--token", action="store_true", help="also make a new token and type it on the phone")
    parser.add_argument("--keep", action="store_true", help="stay and set the link again whenever it is lost")
    args = parser.parse_args(argv)
    root = winrun.Root.find()
    if args.keep:
        print("The link stays while this window is open. Ctrl+C ends it.")
        keep(lambda: winrun.Phone(root, args.serial))
    phone = winrun.Phone(root, args.serial)
    link(phone)
    print(f"The phone reaches the laptop at http://127.0.0.1:{PORT} while the cable is connected.")
    if args.token:
        input("On the phone: Dincharya, Settings, Connect. Empty the field Token and keep it tapped. Then press Enter here. ")
        type_token(phone, lambda: new_token(Path(__file__).resolve().parents[1]))
        print("The token is typed. Tap Save on the phone.")
    return 0


if __name__ == "__main__":
    sys.exit(winrun.main_guard(main))
