#!/usr/bin/env python3
"""Build or test the Android app on Windows from a committed revision.

    ~/dincharya-handoff/tools/idle-run.sh PYTHON -B android-tools/build.py apk

The committed android/ folder is copied to dincharya-android\\src and built there. Nobody edits src.
`apk` and every test build the lab app app.dincharya.test. `personal` builds app.dincharya.dev, the owner's app; only the lead needs it.
There is no release build."""
import argparse
import hashlib
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys

import winrun

# name: (Gradle tasks, time limit in seconds)
WORK = {"apk": ("assembleLab", 1200),
        "personal": ("assembleDebug", 1200),
        "unit": ("testLabUnitTest", 1200),
        "screens": ("testLabUnitTest --tests *ScreenshotTest", 1200),
        "record": ("testLabUnitTest --tests *ScreenshotTest -Pscreens=record -PscreensDir=build/screens", 1200),
        "rehearse": ("testLabUnitTest", 1500),                       # only through rehearse.py, which has the backend
        "test-apk": ("assembleLab assembleLabAndroidTest", 1200),
        "lint": ("lintLab", 1200)}
OPTIONS = "--no-daemon --console=plain"
GOLDEN = "android/app/src/test/screenshots"            # reference images in the repository
RECORDED = "app/build/screens"                         # what `record` and gallery.py draw
DIFFERENCES = "app/build/outputs/roborazzi"            # *_compare.png of a failed comparison
FIXTURES = "tests/fixtures/api-v1"                     # the examples of the API contract, tested on both sides
LAB_APK = "app/build/outputs/apk/lab/app-lab.apk"
APKS = {"apk": [LAB_APK],
        "personal": ["app/build/outputs/apk/debug/app-debug.apk"],
        "test-apk": [LAB_APK, "app/build/outputs/apk/androidTest/lab/app-lab-androidTest.apk"]}


def built_file(work):
    """Which revision the last APK is. The personal app has its own file, so a lab build cannot pass for it."""
    return "personal.commit" if work == "personal" else "apk.commit"


def git(*args):
    return subprocess.run(["git", "-C", str(winrun.REPO), *args], check=True, capture_output=True, timeout=60).stdout


def committed_files(revision):
    """The commit and its files of android/. Without a named revision it is HEAD, and then nothing may be uncommitted.
    A named one is built exactly as it is, so that an agent can go on writing while its build waits in the queue."""
    if revision is None and git("status", "--porcelain", "--", "android").strip():
        raise winrun.Refused("android/ has changes that are not committed; commit them first")
    try:
        commit = git("rev-parse", "--verify", "--end-of-options", (revision or "HEAD") + "^{commit}").decode().strip()
        names = git("ls-tree", "-r", "-z", "--name-only", commit + ":android").decode().split("\0")[:-1]
    except subprocess.CalledProcessError as exc:
        raise winrun.Refused("this revision has no android/ folder") from exc
    fixtures = git("ls-tree", "-r", "-z", "--name-only", commit, "--", FIXTURES).decode().split("\0")[:-1]
    return commit, names + ["fixtures/api-v1" + n[len(FIXTURES):] for n in fixtures]


def stale(old, new):
    """Files of the last copy that the new revision no longer has. Names that leave src are refused."""
    gone = sorted(set(old) - set(new))
    for name in gone:
        if PurePosixPath(name).is_absolute() or ".." in PurePosixPath(name).parts:
            raise winrun.Refused("the file list of the build folder is damaged; delete src")
    return gone


def copy_source(root, commit, names):
    """Replace the source files in src; build results stay, so that the next build is short."""
    src, listing = root.path / "src", root.path / "src.files"
    src.mkdir(parents=True, exist_ok=True)
    for name in stale(listing.read_text().split("\n")[:-1] if listing.exists() else [], names):
        (src / name).unlink(missing_ok=True)
    listing.write_text("".join(n + "\n" for n in names))
    archive = root.path / "src.tar"
    parts = [git("archive", "--format=tar", commit + ":android")]
    if any(n.startswith("fixtures/") for n in names):
        parts.append(git("archive", "--format=tar", "--prefix=fixtures/api-v1/", f"{commit}:{FIXTURES}"))
    for part in parts:
        unpack(root, archive, part)


def unpack(root, archive, data):
    archive.write_bytes(data)
    # unpacked by Windows itself: writing many small files from WSL is about sixteen times slower
    code, out = winrun.powershell(f"tar.exe -xf {winrun.quote(root.win + chr(92) + 'src.tar')} "
                                  f"-C {winrun.quote(root.win + chr(92) + 'src')}; exit $LASTEXITCODE", 120)
    archive.unlink()
    if code:
        raise winrun.Refused("copying the source failed: " + out.strip()[-300:])


def run(work, revision=None, more=""):
    """Build one committed revision, with `more` for Gradle. Returns (exit code, commit, root)."""
    winrun.require_idle_run()
    root = winrun.Root.find()
    root.tool("jdk", "bin", "java.exe")
    root.tool("sdk", "licenses", "android-sdk-license")
    commit, names = committed_files(revision)
    tasks, limit = WORK[work]
    with winrun.build_lock():
        copy_source(root, commit, names)
        for old in (RECORDED, DIFFERENCES):
            shutil.rmtree(root.path / "src" / old, ignore_errors=True)
        code, log = winrun.run_in_src(root, f"gradlew.bat {OPTIONS} {tasks}{more}", f"build-{work}.log", limit)
        if not code and work in APKS:
            (root.path / built_file(work)).write_text(f"{work} {commit}\n")     # install.py names the revision it installs
    print("\n".join(summary(log, 80 if code else 15)))
    if code:
        print(f"FAILED {work} at {commit[:12]}" + (f": time limit of {limit}s" if code == winrun.TIMED_OUT else ""))
    return code, commit, root


def summary(log, lines):
    """The end of a Gradle log without its list of tasks that went well."""
    return [line for line in log.splitlines() if line.strip() and not (line.startswith("> Task") and not line.endswith("FAILED"))][-lines:]


def pictures(source, target):
    """Replace the pictures in `target` by those of `source`; returns their names."""
    made = {p.name: p.read_bytes() for p in sorted(Path(source).glob("*.png"))}
    target.mkdir(parents=True, exist_ok=True)
    for old in target.glob("*.png"):
        old.unlink()
    for name, data in made.items():
        (target / name).write_bytes(data)
    return list(made)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("work", choices=[work for work in WORK if work != "rehearse"])
    parser.add_argument("--revision", help="a commit; default HEAD, without uncommitted changes in android/")
    winrun.add_app_argument(parser)
    args = parser.parse_args(argv)
    winrun.require_app(args.app_id)
    code, commit, root = run(args.work, args.revision)
    if code:
        if list((root.path / "src" / DIFFERENCES).glob("*.png")):
            folder = winrun.output_folder(None) / "differences"
            print(f"differences in {folder}:", *pictures(root.path / "src" / DIFFERENCES, folder))
        return code
    for name in APKS.get(args.work, ()):
        data = root.tool("src", *name.split("/")).read_bytes()
        print(f"{Path(name).name}  {len(data) / 1e6:.1f} MB  sha256 {hashlib.sha256(data).hexdigest()}")
    if args.work == "record":
        made = pictures(root.path / "src" / RECORDED, winrun.REPO / GOLDEN)
        print(f"{len(made)} reference images are in {GOLDEN}; look at every changed image before you commit it")
    print(f"PASSED {args.work} at {commit[:12]}")
    return 0


if __name__ == "__main__":
    sys.exit(winrun.main_guard(main))
