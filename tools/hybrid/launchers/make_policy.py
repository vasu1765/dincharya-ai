#!/usr/bin/env python3
"""Draft the HYBRID-03 launcher policy.json for owner review (prints JSON; installs nothing).

Resolves the subscription CLIs currently on PATH to canonical paths and the
minimal read-only and state directories each needs. The owner reviews every
entry, then installs the file root-owned beside the launchers.
"""
import json
import os
from pathlib import Path
import shutil
import sys

DEFAULT_HOSTS = {
    # Subscription inference and token refresh only; adjust after reviewing refusals.
    'codex': ['chatgpt.com', 'auth.openai.com', 'api.openai.com'],
    'claude': ['api.anthropic.com', 'claude.ai', 'console.anthropic.com', 'platform.claude.com'],
}


class Unresolved(RuntimeError):
    pass


def canonical(name, which=shutil.which):
    found = which(name)
    if not found:
        raise Unresolved(name + ' is not on PATH')
    return Path(found).resolve(strict=True)


def codex_entry(home, which=shutil.which):
    executable = canonical('codex', which)
    with executable.open('rb') as handle:
        interpreter = handle.readline()
    if interpreter.startswith(b'#!') and b'node' in interpreter:
        node = canonical('node', which)
        root = node.parent.parent
        if not executable.is_relative_to(root):
            raise Unresolved('codex script is outside the node installation that runs it')
        binds, path = [str(root)], [str(node.parent)]
    else:
        binds, path = [str(executable.parent)], [str(executable.parent)]
    return {'role': 'implement', 'executable': str(executable), 'path': path, 'ro_binds': binds,
            'state_binds': [str(p) for p in (home / '.codex',) if p.exists()], 'hosts': DEFAULT_HOSTS['codex']}


def claude_entry(home, which=shutil.which):
    executable = canonical('claude', which)
    root = executable.parent.parent if executable.parent.name == 'versions' else executable.parent
    return {'role': 'review', 'executable': str(executable), 'path': [str(executable.parent)],
            'ro_binds': [str(root)],
            'state_binds': [str(p) for p in (home / '.claude', home / '.claude.json') if p.exists()],
            'hosts': DEFAULT_HOSTS['claude']}


def draft(which=shutil.which, home=None):
    home = Path(home or Path.home()).resolve()
    return {
        'protocol': 1,
        'bwrap': str(canonical('bwrap', which)) if which('bwrap') else '/usr/bin/bwrap',
        'python': '/usr/bin/python3',
        'home': str(home),
        'system_ro_binds': [p for p in ('/usr', '/etc/ssl', '/etc/ca-certificates', '/etc/alternatives')
                            if os.path.isdir(p)],
        'etc_files': [p for p in ('/etc/passwd', '/etc/group', '/etc/hosts', '/etc/nsswitch.conf',
                                  '/etc/localtime') if os.path.exists(p)],
        'agents': {'codex': codex_entry(home, which), 'claude': claude_entry(home, which)},
        'test_programs': {'python3': '/usr/bin/python3'},
    }


def main():
    try:
        print(json.dumps(draft(), indent=2, sort_keys=True))
    except (Unresolved, OSError) as exc:
        print('STOP: cannot draft policy: ' + (str(exc) if isinstance(exc, Unresolved) else 'local error'),
              file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
