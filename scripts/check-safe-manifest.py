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
    # The archived scanner's directory and name exclusions, applied before anything is opened.
    if (relative.parts[0] != 'docs' or relative.suffix != '.sha256'
            or any(part in {'.git', '.venv', 'venv', 'backups', 'captures', 'private', 'secrets', 'credentials',
                            'node_modules'} or part.startswith('baseline-') for part in relative.parts[:-1])
            or relative.name.startswith('.env') or '.private.' in relative.name
            or any(part in relative.name.lower() for part in ('workflow-input', 'workflow-provenance', 'encryption-key'))
            or not resolved.is_file()):
        raise Rejected('FORBIDDEN_SCAN_PATH')
    fd = os.open(resolved, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)   # same bounded read as read_input()
    try:
        text = read_fd(fd).decode('utf-8')
    finally:
        os.close(fd)
    lines = text[:-1].split('\n')
    if (not text.endswith('\n') or not all(LINE.fullmatch(line) for line in lines)
            or any(name.startswith('/') or '..' in name.split('/') for name in (line[66:] for line in lines))):
        raise Rejected('MALFORMED_MANIFEST')   # relative repository paths only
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
