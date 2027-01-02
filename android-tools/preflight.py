#!/usr/bin/env python3
"""Show what is missing for an Android build. It only reads; it installs and changes nothing.

Exit 0: a build can start. Exit 1: something is missing. A missing phone alone is a note, not an error."""
import argparse
import json
import sys

import winrun

JDK_MAJOR = "21"
PACKAGES = {"platform-tools": ("platform-tools", "adb.exe"),
            "platforms;android-37.0": ("platforms", "android-37.0", "android.jar"),
            "build-tools;36.0.0": ("build-tools", "36.0.0", "aapt2.exe")}
MIN_SDK = 26                       # minSdk of android/app/build.gradle.kts
MIN_DISK_GB, MIN_COMMIT_MB, GOOD_FREE_MB = 10, 4000, 2500

FACTS = """$o = Get-CimInstance Win32_OperatingSystem
@{ free = [int]($o.FreePhysicalMemory/1024); commit = [int]($o.FreeVirtualMemory/1024);
   disk = [int]((Get-PSDrive ($env:SystemDrive[0])).Free/1GB);
   gradle = [bool]$env:GRADLE_USER_HOME; java = [bool]$env:JAVA_HOME } | ConvertTo-Json -Compress"""


def release_version(path):
    """JAVA_VERSION from the `release` file of a JDK."""
    for line in path.read_text(errors="replace").splitlines():
        if line.startswith("JAVA_VERSION="):
            return line.split("=", 1)[1].strip().strip('"')
    return ""


def check(root, facts, phone_state):
    """[(level, text)] with level OK, NOTE or MISSING."""
    rows = []
    add = lambda good, yes, no, level="MISSING": rows.append(("OK", yes) if good else (level, no))
    release = root.path / "jdk" / "release"
    version = release_version(release) if release.is_file() else ""
    add(version.split(".")[0] == JDK_MAJOR, f"JDK {version}", f"JDK {JDK_MAJOR} in dincharya-android\\jdk")
    add((root.path / "sdk/cmdline-tools/latest/bin/sdkmanager.bat").is_file(), "Android command-line tools",
        "Android command-line tools in sdk\\cmdline-tools\\latest")
    for name, parts in PACKAGES.items():
        add(root.path.joinpath("sdk", *parts).is_file(), name, f"SDK package {name}")
    add((root.path / "sdk/licenses/android-sdk-license").is_file(), "SDK licence accepted",
        "SDK licence: the owner runs sdkmanager --licenses")
    add((winrun.REPO / "android/gradlew.bat").is_file(), "android/ project with the Gradle wrapper",
        "android/ project with the Gradle wrapper (package A1)")
    add(facts["disk"] >= MIN_DISK_GB, f"{facts['disk']} GB free on the Windows disk", f"{MIN_DISK_GB} GB free disk space")
    add(facts["commit"] >= MIN_COMMIT_MB, f"{facts['commit']} MB of memory can still be reserved",
        f"memory: only {facts['commit']} MB can be reserved, {MIN_COMMIT_MB} needed. Close programs")
    add(facts["free"] >= GOOD_FREE_MB, f"{facts['free']} MB of memory free",
        f"only {facts['free']} MB of memory free: the build works but Windows will swap. Closing the browser helps", "NOTE")
    add(phone_state.startswith("ready"), f"phone connected and allowed: {phone_state}", f"phone: {phone_state}", "NOTE")
    return rows


# what the owner does next; more in TOOLCHAIN.md section 10
STEPS = {"no phone": ["On the phone: Settings > About phone, tap Build number seven times.",
                      "Settings > System > Developer options: switch USB debugging on.",
                      "Connect it with a cable that carries data, unlock it, and run this again.",
                      "Still nothing: another cable or USB port, then wireless debugging."],
         "waits for your answer": ["Unlock the phone and press Allow in 'Allow USB debugging?', then run this again.",
                                   "No question on the screen: pull the cable out and put it in again."],
         "offline": ["Pull the cable out, unlock the phone, connect it again."],
         "too old": ["The app needs Android 8 or later. Tell Claude the Android version."],
         "devices are connected": ["Disconnect every device except the phone for Dincharya."]}


def steps(state):
    return next((lines for word, lines in STEPS.items() if word in state), [])


def phone_state(root):
    """"ready", or what is wrong. Reads only the Android version; the serial number is never shown."""
    try:
        level = winrun.Phone(root).text("shell", "getprop", "ro.build.version.sdk").strip()
    except winrun.Refused as exc:
        return str(exc)
    if not level.isdigit() or int(level) < MIN_SDK:
        return f"Android API level {level or 'unknown'} is too old"
    return f"ready (Android API level {level})"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--phone", action="store_true", help="also look for the phone (this starts the adb server)")
    args = parser.parse_args(argv)
    if not winrun.have("powershell.exe"):
        raise winrun.Refused("powershell.exe is not reachable from WSL")
    root = winrun.Root.find()
    code, out = winrun.powershell(FACTS, 40)
    if code:
        raise winrun.Refused("Windows did not answer")
    rows = check(root, json.loads(out.strip().splitlines()[-1]), phone_state(root) if args.phone else "not checked (--phone)")
    for level, text in rows:
        print(f"{level:8}{text}")
    for number, step in enumerate(steps(rows[-1][1]), 1):
        print(f"        {number}. {step}")
    missing = sum(level == "MISSING" for level, _ in rows)
    print(f"{missing} missing" if missing else "ready to build")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(winrun.main_guard(main))
