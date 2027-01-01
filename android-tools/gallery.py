#!/usr/bin/env python3
"""Draw every screenshot test of a committed revision and collect the pictures in one folder in WSL, to look at them.

    ~/dincharya-handoff/tools/idle-run.sh PYTHON -B android-tools/gallery.py

Nothing is compared or changed in the repository; the list says which pictures differ from the committed ones.
To accept changed pictures as the new references use `build.py record`."""
import argparse
import sys

import build
import winrun


def state(drawn, reference):
    if not reference.is_file():
        return "new"
    return "same" if drawn.read_bytes() == reference.read_bytes() else "CHANGED"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    winrun.add_app_argument(parser)
    parser.add_argument("--revision", help="a commit; default HEAD, without uncommitted changes in android/")
    parser.add_argument("--out", help="folder outside the repository (default ~/dincharya-android-out/gallery)")
    args = parser.parse_args(argv)
    winrun.require_app(args.app_id)
    folder = winrun.output_folder(args.out or winrun.output_folder(None) / "gallery")
    code, commit, root = build.run("record", args.revision)
    names = build.pictures(root.path / "src" / build.RECORDED, folder)
    for name in names:
        print(f"{state(folder / name, winrun.REPO / build.GOLDEN / name):8}{folder / name}")
    print(f"{len(names)} pictures of {commit[:12]} in {folder}")
    return code or (0 if names else 1)


if __name__ == "__main__":
    sys.exit(winrun.main_guard(main))
