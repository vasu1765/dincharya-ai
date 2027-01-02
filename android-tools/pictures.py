#!/usr/bin/env python3
"""The whole run on the phone with invented data: the journeys and the pictures of one version. Through idle-run.sh, after build.py test-apk:

    pictures.py [--address-file FILE] [--only-pictures] [--out FOLDER]

It starts the disposable backend (some minutes, the phone is not needed yet), installs that build, runs the journeys (e2e.py) and PicturesTest,
takes the pictures off the phone and deletes them there, and ends the backend. From the installation on the phone lies unlocked and is not
used, for about 15 minutes. A new folder of ~/dincharya-android-out holds SCREEN-THEME-LANGUAGE-SIZE.png and list.txt with the
commit and the results. Only the app's own window is in them, without the status bar. Look at them before anything goes into Git."""
import argparse
from contextlib import contextmanager
from datetime import datetime
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import time

import e2e
import install
import longrun
import winrun

PICTURES = "app.dincharya.e2e.PicturesTest"
NAME = re.compile(r"[a-z-]+-(light|dark)-(en|hi)-(100|200)\.png")
CLEAN = "Nothing left on the phone: no permission, no alarms"
PNG = b"\x89PNG\r\n\x1a\n"


@contextmanager
def backend():
    """The disposable service for the time of the block. It ends with this program in any case: its time limit and its own clean-up."""
    with tempfile.TemporaryDirectory(prefix="dincharya-pictures-") as folder:
        file, log = Path(folder) / "backend.json", Path(folder) / "log"
        with open(log, "wb") as out:
            process = subprocess.Popen([sys.executable, "-B", "-m", "tools.l2test.api_backend", "--minutes", "40", "--file", str(file)],
                                       cwd=winrun.REPO, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            until = time.monotonic() + 1200                # also through the quiet minutes of the invented month
            while "\nready " not in "\n" + log.read_text():
                if process.poll() is not None or time.monotonic() > until:
                    raise winrun.Refused(f"the test backend did not start (exit {process.poll()}): " + log.read_text().strip()[-400:])
                time.sleep(1)
            yield str(file)
        finally:
            process.send_signal(signal.SIGINT)
            try:
                process.wait(90)
            except subprocess.TimeoutExpired:
                process.kill()


def take(phone, folder):
    """Copies the pictures and removes them from the phone. Only names that PicturesTest gives."""
    def own(*command, **options):
        return phone.adb("exec-out", "run-as", winrun.APP, "--user", "0", *command, **options)
    names = [name for name in own("ls", "files/pictures", check=False).decode("utf-8", "replace").split() if NAME.fullmatch(name)]
    for name in names:
        data = own("cat", "files/pictures/" + name, timeout=60)
        if not data.startswith(PNG):
            raise winrun.Refused("the phone sent no picture")
        with open(os.open(folder / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out:
            out.write(data)
    own("rm", "-r", "files/pictures", check=False)
    return sorted(names)


def leftovers(lab):
    """What the lab app still has on the phone after the last class: it should be nothing."""
    permission = lab.shell(f"dumpsys package {winrun.APP} | grep -F 'POST_NOTIFICATIONS: granted=true'", check=False).strip()
    alarms = lab.shell(f"dumpsys alarm | grep -E 'Alarm\\{{.* {re.escape(winrun.APP)}\\}}'", check=False).strip()
    return ", ".join(word for word, found in (("LEFT: permission for notifications", permission), ("LEFT: alarms", alarms)) if found) or CLEAN


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    winrun.add_app_argument(parser)
    parser.add_argument("--only-pictures", action="store_true", help="without the journeys")
    parser.add_argument("--out", help="folder outside the repository (default ~/dincharya-android-out)")
    parser.add_argument("--address-file", help="private file with the https address that leads to the backend; else adb reverse")
    parser.add_argument("--serial")
    parser.add_argument("--note", default="", help="a line for the list, for example the proven commit of the app")
    parser.add_argument("--minutes", type=int, default=15, help="of the phone, for the tests and pictures together (default 15)")
    args = parser.parse_args(argv)
    winrun.require_app(args.app_id)
    winrun.require_idle_run()
    folder = winrun.output_folder(args.out) / f"pictures-{datetime.now():%Y%m%d-%H%M%S}"
    phone_options = ["--serial", args.serial] if args.serial else []
    root = winrun.Root.find()
    commit = (root.path / "apk.commit").read_text().split()[1]
    server = subprocess.run(["git", "-C", str(winrun.REPO), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    classes = (PICTURES, e2e.JOURNEYS[-1]) if args.only_pictures else (*e2e.JOURNEYS[:-1], PICTURES, e2e.JOURNEYS[-1])
    longrun.address_of(args.address_file)                               # refused now and not after the preparation
    with backend() as file:
        if install.main(["--tests", *phone_options]):
            return 1
        began = time.monotonic()
        results = e2e.run(classes, file, args.serial, 600, args.address_file, args.minutes)
        minutes = (time.monotonic() - began) / 60
    folder.mkdir(mode=0o700)
    lab = longrun.Lab(args.serial)
    names = take(lab.phone(), folder)
    left = leftovers(lab)
    lines = [f"App: commit {commit}", f"Service and bot: commit {server}", f"Made: {datetime.now():%Y-%m-%d %H:%M}, invented data, {minutes:.1f} minutes of the phone",
             *([args.note] if args.note else []),
             *(f"{'PASSED' if passed else 'FAILED'}: {name.rsplit('.', 1)[1]}, {tests} tests, {failures} failed" for name, tests, failures, passed in results),
             left, "", *names]
    with open(os.open(folder / "list.txt", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as out:
        out.write("\n".join(lines) + "\n")
    print("\n".join(lines[:-len(names) or None]), f"{len(names)} pictures in {folder}", sep="\n")
    return 0 if names and all(row[3] for row in results) and left == CLEAN else 1


if __name__ == "__main__":
    sys.exit(winrun.main_guard(main))
