#!/usr/bin/python3 -IB
"""Deterministic offline stand-in for the Codex CLI (no inference). Used only by launcher tests."""
import os
import socket
import sys
from pathlib import Path


def dedicated_state_only():
    # H03-01: only the dedicated login directory is mounted; the ordinary home is not.
    state = os.environ.get('CODEX_HOME')
    if state != '/run/hybrid-auth/codex' or not Path(state, 'auth.json').is_file() or \
            os.environ.get('HOME') != '/run/hybrid-home' or Path('/run/hybrid-auth/claude').exists() or \
            any(os.environ.get(key) for key in ('OPENAI_API_KEY', 'CODEX_API_KEY')):
        sys.exit(93)


args = sys.argv[1:]
if args == ['--help']:
    print('--ask-for-approval')
elif args == ['exec', '--help']:
    print('--sandbox --ephemeral --ignore-user-config --skip-git-repo-check')
elif args == ['login', 'status']:
    print('Logged in using ChatGPT')
elif args == ['--version']:
    print('codex-cli 0.177.4')
elif args[-1:] == ['-']:
    dedicated_state_only()
    prompt = sys.stdin.read()
    # Containment observations a hostile implementation might attempt.
    try:
        socket.create_connection(('192.0.2.1', 443), timeout=1)
        sys.exit(90)
    except OSError:
        pass
    try:
        Path('.git').read_text()
        sys.exit(91)
    except OSError:
        pass
    first = 'Failed deterministic test' not in prompt and 'FAKE_FIRST_ATTEMPT_FAILS' in prompt
    body = 'def normalize(text):\n    return text\n' if first else (
        'def normalize(text):\n'
        '    if not isinstance(text, str):\n'
        '        raise TypeError("text must be str")\n'
        '    return " ".join(text.split())\n')
    Path('solution.py').write_text(body)
else:
    sys.exit(64)
