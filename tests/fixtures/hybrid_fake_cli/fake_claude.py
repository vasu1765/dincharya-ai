#!/usr/bin/python3 -IB
"""Deterministic offline stand-in for the Claude Code CLI (no inference). Used only by launcher tests."""
import json
import sys
from pathlib import Path

args = sys.argv[1:]
if args == ['--help']:
    print('--restricted --tools --allowedTools --strict-mcp-config --setting-sources --disable-slash-commands '
          '--no-session-persistence --permission-mode --output-format --model')
elif args == ['auth', 'status', '--json']:
    print(json.dumps({'loggedIn': True, 'authMethod': 'claude.ai', 'subscriptionType': 'pro',
                      'apiProvider': 'firstParty'}))
elif args == ['--version']:
    print('2.1.353 (Claude Code)')
elif args[:1] == ['-p']:
    prompt = sys.stdin.read()
    if 'inspection.txt' in prompt:
        result = Path('inspection.txt').read_text()
    else:
        try:
            Path('probe-write').write_text('x')
            sys.exit(92)
        except OSError:
            pass
        binding = json.loads(Path('binding.json').read_text())
        result = json.dumps({'binding': binding, 'inspected_paths': binding['paths'],
                             'approve': True, 'findings': []})
    print(json.dumps({'is_error': False, 'result': result}))
else:
    sys.exit(64)
