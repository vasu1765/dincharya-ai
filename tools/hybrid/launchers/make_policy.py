#!/usr/bin/env python3
"""Draft the HYBRID launcher policy.json (protocol 2) for owner review.

  make_policy.py                 print a draft policy (installs nothing)
  make_policy.py init-auth       create the two empty dedicated auth directories

Resolves the subscription CLIs currently on PATH to canonical paths and the
minimal read-only binds each needs. Subscription state is never the owner's
ordinary ~/.codex or ~/.claude: each CLI gets a dedicated, initially empty,
marked directory into which the owner performs a subscription-only login
(see docs/engineering/HYBRID-04.md). No credential is read or written here.
"""
import json
import os
from pathlib import Path
import shutil
import sys

DEFAULT_HOSTS = {
    # Subscription inference and token refresh only. The OpenAI API-key host
    # (api.openai.com) is deliberately absent. Claude subscription inference
    # shares api.anthropic.com with paid API use, so host filtering cannot be
    # a billing boundary there (HYBRID-04 H03-01).
    'codex': ['chatgpt.com', 'auth.openai.com'],
    'claude': ['api.anthropic.com', 'claude.ai', 'platform.claude.com', 'console.anthropic.com'],
}
AUTH_ROOT = Path('.local/share/dincharya-hybrid/auth')
MARKER = '.dincharya-hybrid-auth'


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
            'auth_dir': str(home / AUTH_ROOT / 'codex'), 'hosts': DEFAULT_HOSTS['codex']}


def claude_entry(home, which=shutil.which):
    executable = canonical('claude', which)
    # Only the exact version is bound: an auto-update elsewhere then cannot
    # change what the binding covers, and other versions stay invisible.
    bind = executable if executable.parent.name == 'versions' else executable.parent
    return {'role': 'review', 'executable': str(executable),
            'path': [] if bind == executable else [str(bind)], 'ro_binds': [str(bind)], 'auth_dir': str(home / AUTH_ROOT / 'claude'),
            'hosts': DEFAULT_HOSTS['claude']}


def draft(which=shutil.which, home=None):
    home = Path(home or Path.home()).resolve()
    return {
        'protocol': 2,
        'bwrap': str(canonical('bwrap', which)) if which('bwrap') else '/usr/bin/bwrap',
        'python': '/usr/bin/python3',
        'system_ro_binds': [p for p in ('/usr', '/etc/ssl', '/etc/ca-certificates', '/etc/alternatives')
                            if os.path.isdir(p)],
        'etc_files': [p for p in ('/etc/passwd', '/etc/group', '/etc/hosts', '/etc/nsswitch.conf',
                                  '/etc/localtime') if os.path.exists(p)],
        'agents': {'codex': codex_entry(home, which), 'claude': claude_entry(home, which)},
        'test_programs': {'python3': '/usr/bin/python3'},
    }


def init_auth(home=None):
    """Create empty private marked directories; never touches existing state."""
    home = Path(home or Path.home()).resolve()
    created = []
    for name in ('codex', 'claude'):
        directory = home / AUTH_ROOT / name
        directory.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        directory.mkdir(mode=0o700)
        with (directory / MARKER).open('x', encoding='utf-8') as marker:
            marker.write('dedicated HYBRID subscription state; not the ordinary CLI home\n')
        created.append(str(directory))
    return created


def main():
    try:
        if sys.argv[1:] == ['init-auth']:
            for directory in init_auth():
                print('created ' + directory)
            return 0
        if sys.argv[1:]:
            raise Unresolved('usage: make_policy.py [init-auth]')
        print(json.dumps(draft(), indent=2, sort_keys=True))
    except FileExistsError:
        print('STOP: dedicated auth directory already exists; not modified', file=sys.stderr)
        return 1
    except (Unresolved, OSError) as exc:
        print('STOP: cannot draft policy: ' + (str(exc) if isinstance(exc, Unresolved) else 'local error'),
              file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
