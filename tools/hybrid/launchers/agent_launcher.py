#!/usr/bin/python3 -IB
"""HYBRID-03 AGENT_LAUNCHER (owner-installed; see docs/engineering/HYBRID-03.md).

  agent_launcher.py implement|review WORKSPACE SECONDS -- codex|claude ARGS...
  agent_launcher.py probe WORKSPACE SECONDS            (probe JSON on stdin)

Exit status is the CLI's own status only after independent PID-namespace
teardown verification; 2 refused, 124 timeout, 125 cleanup or setup unverified.
"""
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hybrid_sandbox as hs  # noqa: E402


def sandbox(policy, role, workspace, command, deadline, *, stdin=None, stdout=None):
    agent = policy['agents']['codex' if role == 'implement' else 'claude']
    scratch = hs.private_tempdir()
    gateway = None
    try:
        deny = scratch / 'deny'
        deny.write_bytes(b'')
        deny.chmod(0)
        sockets = scratch / 'proxy'
        sockets.mkdir(mode=0o700)
        gateway = hs.ConnectFilter(sockets, agent['hosts'])
        status_r, status_w = os.pipe()
        argv = hs.agent_argv(policy, role, workspace, status_w, deny, sockets, command)
        return hs.run_sandbox(argv, status_r, deadline, stdin=stdin, stdout=stdout)
    finally:
        if gateway is not None:
            gateway.close()
        shutil.rmtree(scratch, ignore_errors=True)


def run_cli(policy, role, workspace, seconds, rest):
    hs.require(len(rest) >= 2 and rest[0] == '--', 'expected -- CLI ARGS')
    name, args = rest[1], tuple(rest[2:])
    allowed = hs.ALLOWED_ARGS.get((role, name))
    hs.require(allowed is not None and args in allowed, 'CLI invocation shape not permitted for role')
    executable = policy['agents'][name]['executable']
    code, verified, timed_out = sandbox(policy, role, workspace, [executable, *args],
                                        time.monotonic() + seconds)
    if timed_out:
        return hs.EXIT_TIMEOUT
    if not verified or code is None:
        return hs.EXIT_CLEANUP
    return code if 0 <= code <= 255 else 1


def run_probe(policy, workspace, seconds):
    request = hs.probe_request(sys.stdin.read(65536), workspace, 'boundary-probe.txt')
    deadline = time.monotonic() + seconds
    observations, cleanup = {}, True
    for role in ('implement', 'review'):
        with tempfile.TemporaryFile() as output:
            code, verified, timed_out = sandbox(policy, role, workspace,
                                                hs.probe_command(policy, role, workspace, request),
                                                deadline, stdin=hs.subprocess.DEVNULL, stdout=output)
            hs.require(not timed_out and code == 0, 'probe payload failed in ' + role + ' boundary')
            cleanup = cleanup and verified
            output.seek(0)
            observations[role] = hs.probe_observation(output.read(4096), role, request['challenge'])
    implement, review = observations['implement'], observations['review']
    result = {
        'protocol': hs.PROTOCOL, 'challenge': request['challenge'],
        'implementation_workspace_writable': implement['workspace_writable'] is True,
        'git_metadata_denied': implement['git_metadata_denied'] is True and review['git_metadata_denied'] is True,
        'review_workspace_read_only': review['workspace_writable'] is False,
        'host_files_denied': implement['host_files_denied'] is True and review['host_files_denied'] is True,
        'tool_network_disabled': implement['tool_network_disabled'] is True,
        'privileged_access_denied': (implement['privileged_access_denied'] is True and
                                     review['privileged_access_denied'] is True),
        'cleanup_verified': cleanup,
        'implementation_probe': implement, 'review_probe': review,
    }
    print(json.dumps(result, sort_keys=True), flush=True)
    return 0 if cleanup else hs.EXIT_CLEANUP


def main(argv):
    try:
        hs.require(os.geteuid() != 0, 'launcher must not run as root')
        hs.require(len(argv) >= 3 and argv[0] in ('implement', 'review', 'probe'), 'usage')
        policy = hs.load_policy()
        workspace = hs.workspace_path(argv[1])
        seconds = hs.seconds_value(argv[2], 905)
        if argv[0] == 'probe':
            hs.require(len(argv) == 3, 'probe takes no CLI')
            return run_probe(policy, workspace, seconds)
        return run_cli(policy, argv[0], workspace, seconds, argv[3:])
    except (hs.Refused, OSError, ValueError) as exc:
        print('STOP: agent launcher refused: ' + (str(exc) if isinstance(exc, hs.Refused) else 'local error'),
              file=sys.stderr)
        return hs.EXIT_REFUSED


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
