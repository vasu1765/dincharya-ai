#!/usr/bin/env python3
"""Install the debug app (and, with --tests, its test package) on the one connected phone, or remove both.

The package name is read from the APK itself. Any other app is refused."""
import argparse
import sys

import winrun

FILES = [("app/build/outputs/apk/debug/app-debug.apk", winrun.APP),
         ("app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk", winrun.TEST_APP)]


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
    parser.add_argument("--remove", action="store_true", help="remove the debug app, its cache and the test package")
    args = parser.parse_args(argv)
    winrun.require_app(args.app_id)
    root = winrun.Root.find()
    phone = winrun.Phone(root, args.serial)
    if args.remove:
        for package in (winrun.TEST_APP, winrun.APP):
            phone.adb("uninstall", "--user", "0", package, timeout=60, check=False)
        left = [p for p in (winrun.APP, winrun.TEST_APP) if f"package:{p}\n" in phone.text("shell", "pm", "list", "packages", "--user", "0", p) + "\n"]
        print("still installed: " + ", ".join(left) if left else "removed")
        return 1 if left else 0
    built = root.path / "apk.commit"
    work, commit = built.read_text().split() if built.is_file() else ("nothing", "")
    if args.tests and work != "test-apk":
        raise winrun.Refused("the last build made no test package: run build.py test-apk")
    print("revision", commit[:12] or "unknown")
    for name, package in FILES[:2 if args.tests else 1]:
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
