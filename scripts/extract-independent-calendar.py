#!/usr/bin/env python3
"""Reproduce compact fixtures from separately acquired pinned public sources."""
import argparse
from importlib.metadata import version
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from prototypes.panchang.reference_extraction import write_fixture


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("public_dir", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if version("pypdf") != "6.1.1":
        raise ValueError("pin PDF extractor at 6.1.1")
    write_fixture(args.manifest, args.public_dir, args.output)


if __name__ == "__main__":
    main()
