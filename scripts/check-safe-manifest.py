#!/usr/bin/env python3
"""Scan explicitly named checksum manifests (docs/**/*.sha256) with the source scanner's content rules.

check-safe-source.py (an archived, owner-reviewed artifact) accepts only source suffixes and refuses a `.sha256` file
before reading it. Checksum manifests are plain text: every line must be `<64 hex>  <relative path>`, and the whole
file must pass the same secret patterns (source_sync.scan_text). Only the index of a rejected input is printed.
"""
from pathlib import Path
import os
import re
import sys
from source_sync import PROJECT, Rejected, SafeArgumentParser, read_fd, scan_text

LINE = re.compile(r'[0-9a-f]{64}  [A-Za-z0-9_./@+-]+')


def check_manifest(value):
    path = Path(value)
    resolved = path.resolve()
    if PROJECT not in resolved.parents or path.is_symlink():
        raise Rejected('SCAN_PATH_OUTSIDE_PROJECT')
    relative = resolved.relative_to(PROJECT)
    if (relative.parts[0] != 'docs' or relative.suffix != '.sha256' or '.private.' in relative.name
            or not resolved.is_file()):
        raise Rejected('FORBIDDEN_SCAN_PATH')
    fd = os.open(resolved, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)   # same bounded read as read_input()
    try:
        text = read_fd(fd).decode('utf-8')
    finally:
        os.close(fd)
    if not text.endswith('\n') or not all(LINE.fullmatch(line) for line in text[:-1].split('\n')):
        raise Rejected('MALFORMED_MANIFEST')
    scan_text(text)


def main():
    parser = SafeArgumentParser(description=__doc__)
    parser.add_argument('files', nargs='+')
    args = parser.parse_args()
    failed = False
    for index, value in enumerate(args.files, 1):
        try:
            check_manifest(value)
        except (OSError, ValueError, UnicodeError, RecursionError):
            print(f'Manifest check rejected input #{index}; review locally.', file=sys.stderr)
            failed = True
    if failed:
        return 1
    print('Checksum manifest checks passed.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
