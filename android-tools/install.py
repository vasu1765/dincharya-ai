#!/usr/bin/env python3
"""Install the lab app (and, with --tests, its test package) on the one connected phone, or remove both.

--personal updates the owner's app instead and keeps its data. Only the lead runs it, after the owner agreed; it needs `build.py personal`
and works with no other option except --serial: that app is never removed, started or tested from here.
The package name is read from the APK itself. Any other app is refused."""
import argparse
import sys

import build
import winrun

FILES = list(zip(build.APKS["test-apk"], (winrun.APP, winrun.TEST_APP)))
PERSONAL = [(build.APKS["personal"][0], winrun.PERSONAL)]


def verify(root, apk, expected):
    aapt = root.tool("sdk", "build-tools", "36.0.0", "aapt2.exe")
    code, out = winrun.run_bounded([str(aapt), "dump", "badging", winrun.windows_path(apk)], 60)
    found = winrun.apk_package(out.decode("utf-8", "replace").replace("\r", ""))
    if code or found != expected:
        raise winrun.Refused(f"{apk.name} is {found or 'unreadable'}, expected {expected}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    winrun.add_app_argument(parser)
    parser.add_argument("--serial", help="needed only with more than one device")
    parser.add_argument("--tests", action="store_true", help="install the test package too")
    parser.add_argument("--start", action="store_true", help="open the app afterwards")
    parser.add_argument("--remove", action="store_true", help="remove the lab app, its cache and the test package")
    parser.add_argument("--personal", action="store_true", help="update the owner's app, keeping its data (only the lead)")
    args = parser.parse_args(argv)
    winrun.require_app(args.app_id)
    if args.personal and (args.tests or args.start or args.remove):
        raise winrun.Refused("--personal only updates the app; no tests, no start, no removal")
    root = winrun.Root.find()
    phone = winrun.Phone(root, args.serial)
    if args.remove:
        for package in (winrun.TEST_APP, winrun.APP):
            phone.adb("uninstall", "--user", "0", package, timeout=60, check=False)
        left = [p for p in (winrun.APP, winrun.TEST_APP) if f"package:{p}\n" in phone.text("shell", "pm", "list", "packages", "--user", "0", p) + "\n"]
        print("still installed: " + ", ".join(left) if left else "removed")
        return 1 if left else 0
    built = root.path / build.built_file("personal" if args.personal else "apk")
    work, commit = built.read_text().split() if built.is_file() else ("nothing", "")
    if args.tests and work != "test-apk":
        raise winrun.Refused("the last build made no test package: run build.py test-apk")
    if args.personal and work != "personal":
        raise winrun.Refused("there is no build of the personal app: run build.py personal")
    print("revision", commit[:12] or "unknown")
    for name, package in PERSONAL if args.personal else FILES[:2 if args.tests else 1]:
        apk = root.tool("src", *name.split("/"))
        verify(root, apk, package)
        answer = phone.text("install", "--user", "0", "-r", "-t", winrun.windows_path(apk), timeout=180)
        if "Success" not in answer:
            raise winrun.Refused("the phone did not install it: " + answer.strip()[-300:])
        print("installed", package)
    if args.start:
        answer = phone.text("shell", "am", "start", "--user", "0", "-W", "-n", winrun.APP + "/app.dincharya.MainActivity", timeout=60)
        if "Status: ok" not in answer:
            raise winrun.Refused("the app did not start: " + answer.strip()[-300:])
        print("started")
    return 0


if __name__ == "__main__":
    sys.exit(winrun.main_guard(main))
