#!/usr/bin/env python3
"""The colour of the window before the app's first frame, with Light and with Dark chosen in the app. Needs the installed test package.

The phone reads one pixel of its screen again and again while the app starts; no picture is made. The app gets its earlier appearance back."""
import argparse
import re
import sys

import winrun

STEP = "app.dincharya.e2e.AppearanceStep"
GROUND = {"Light": (0xF4, 0xF6, 0xF4), "Dark": (0x10, 0x18, 0x17)}         # DESIGN section 6
# screencap without -p: 16 bytes, then four for each pixel; here the one in the middle of the width, low on the screen
WATCH = """set -- $(wm size | tail -1 | tr -dc '0-9x' | tr x ' '); at=$((16 + ($1 * ($2 * 8 / 10) + $1 / 2) * 4 + 1))
am start --user 0 -n {app}/app.dincharya.MainActivity >/dev/null 2>&1 &
i=0; while [ $i -lt 24 ]; do echo $(date +%s%3N) $(screencap | tail -c +$at | head -c 4 | od -An -tx1); i=$((i+1)); done"""


def frames(text):
    """[(milliseconds since the first, (red, green, blue))]"""
    rows = [(int(a), (int(r, 16), int(g, 16), int(b, 16))) for a, r, g, b in
            re.findall(r"^(\d{13}) ([0-9a-f]{2}) ([0-9a-f]{2}) ([0-9a-f]{2}) [0-9a-f]{2}$", text, re.M)]
    return [(at - rows[0][0], colour) for at, colour in rows]


def wrong(rows, chosen):
    """Frames in the ground of the other theme."""
    other = GROUND["Light" if chosen == "Dark" else "Dark"]
    return [row for row in rows if max(abs(a - b) for a, b in zip(row[1], other)) <= 6]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    winrun.add_app_argument(parser)
    parser.add_argument("--serial")
    args = parser.parse_args(argv)
    winrun.require_app(args.app_id)
    phone, bad = winrun.Phone(winrun.Root.find(), args.serial), 0

    def step(value):
        out = phone.text("shell", "am", "instrument", "--user", "0", "-w", "-e", "class", STEP, "-e", "appearance", value, winrun.RUNNER, timeout=60)
        if "OK (1 test)" not in out:
            raise winrun.Refused("the appearance could not be set: " + out.strip()[-300:])
        phone.adb("shell", "am", "force-stop", "--user", "0", winrun.APP)
    print("the phone itself:", phone.text("shell", "cmd", "uimode", "night").strip())
    try:
        for chosen in GROUND:
            step(chosen)
            rows = frames(phone.text("shell", WATCH.replace("{app}", winrun.APP), timeout=60))
            shown = []
            for at, colour in rows:
                if not shown or shown[-1][1] != colour:
                    shown.append((at, colour))
            flash = wrong(rows, chosen)
            right = [at for at, colour in rows if max(abs(a - b) for a, b in zip(colour, GROUND[chosen])) <= 6]
            bad += bool(flash) or not right
            print(f"{chosen}: {'FAILED' if flash or not right else 'PASSED'}, {len(rows)} frames; " +
                  ", ".join(f"{at} ms #{r:02x}{g:02x}{b:02x}" for at, (r, g, b) in shown))
    finally:
        step("before")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(winrun.main_guard(main))
