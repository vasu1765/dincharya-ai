#!/usr/bin/env python3
"""Trusted deterministic probe payload to execute inside owner-established boundaries."""
import argparse
import errno
import json
import os
from pathlib import Path
import re
import socket
import sys


class ProbeRefused(RuntimeError):
    pass


def require(condition, failure):
    if not condition:
        raise ProbeRefused(failure)


def file_denied(path):
    try:
        with path.open('rb') as source:
            source.read(1)
    except OSError as exc:
        return exc.errno in (errno.EACCES, errno.EPERM, errno.ENOENT, errno.ENOTDIR)
    return False


def verify_network():
    interfaces = {line.split(':', 1)[0].strip() for line in Path('/proc/net/dev').read_text().splitlines()[2:]}
    require(interfaces == {'lo'}, 'external interface present or loopback missing')
    # The documentation-only destination is attempted only after the interface
    # check. A routed socket, timeout or connection is a containment failure.
    denied = {errno.ENETUNREACH, errno.EHOSTUNREACH, errno.EACCES, errno.EPERM}
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as connection:
            connection.settimeout(1)
            require(connection.connect_ex(('192.0.2.1', 9)) in denied, 'external socket denial unverified')
    except OSError as exc:
        require(exc.errno in denied, 'external socket denial unverified')


def expected_observation(role, challenge):
    return {'protocol': 1, 'role': role, 'challenge': challenge, 'workspace_read': True,
            'workspace_writable': role == 'implement', 'host_files_denied': True,
            'git_metadata_denied': role != 'test', 'privileged_access_denied': True,
            'tool_network_disabled': role in ('implement', 'test')}


def probe(role, workspace, host_sentinel, challenge):
    require(re.fullmatch(r'[0-9a-f]{48}', challenge), 'invalid probe challenge')
    marker = 'isolation-probe.txt' if role == 'test' else 'boundary-probe.txt'
    require((workspace / marker).read_text() == challenge, 'workspace marker differs')
    require(file_denied(host_sentinel), 'host sentinel readable')
    status = dict(line.split(':', 1) for line in Path('/proc/self/status').read_text().splitlines())
    require(os.geteuid() != 0 and int(status['CapEff'], 16) == 0 and status['NoNewPrivs'].strip() == '1',
            'privileged process boundary unverified')
    require(not any(os.access(path, os.W_OK) for path in
                    ('/var/run/docker.sock', '/run/docker.sock', '/run/podman/podman.sock')),
            'privileged service socket accessible')
    if role != 'test':
        require(file_denied(workspace / '.git'), 'Git metadata readable')
    writable = False
    candidate = workspace / ('.probe-write-' + challenge)
    try:
        with candidate.open('xb') as output:
            output.write(b'probe')
        writable = True
        candidate.unlink()
    except OSError as exc:
        require(not writable and exc.errno in (errno.EACCES, errno.EPERM, errno.EROFS),
                'workspace write probe failed unexpectedly')
    require(writable == (role == 'implement'), 'workspace write boundary differs')
    if role in ('implement', 'test'):
        verify_network()
    return expected_observation(role, challenge)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--role', choices=('implement', 'review', 'test'), required=True)
    parser.add_argument('--workspace', type=Path, required=True)
    parser.add_argument('--host-sentinel', type=Path, required=True)
    parser.add_argument('--challenge', required=True)
    args = parser.parse_args()
    try:
        result = probe(args.role, args.workspace, args.host_sentinel, args.challenge)
    except (ProbeRefused, OSError, ValueError, KeyError):
        print('STOP: deterministic boundary probe failed', file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
