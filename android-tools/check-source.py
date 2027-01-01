#!/usr/bin/env python3
"""Scan named text files of the Android app for secrets, with the rules of scripts/check-safe-source.py, which does not read these types.

    check-source.py                  every tracked text file below android/ and android-tools/
    check-source.py FILE...
"""
from pathlib import Path
import subprocess
import sys

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
from source_sync import read_input, scan_text  # noqa: E402

TYPES = {".kt", ".kts", ".xml", ".toml", ".ps1", ".py", ".json", ".md"}


def main(names):
    paths = [Path(name).resolve() for name in names] or [
        REPO / name for name in subprocess.run(["git", "-C", str(REPO), "ls-files", "android", "android-tools"], check=True,
                                               capture_output=True, text=True).stdout.splitlines() if Path(name).suffix in TYPES]
    bad = 0
    for path in paths:
        try:
            if path.suffix not in TYPES or REPO not in path.parents:
                raise ValueError("type")
            scan_text(read_input(path, path.suffix).decode("utf-8"))
        except (OSError, ValueError):
            bad += 1
            print("rejected:", path.name, file=sys.stderr)
    print(f"{len(paths)} files checked, {bad} rejected")
    return 1 if bad or not paths else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
