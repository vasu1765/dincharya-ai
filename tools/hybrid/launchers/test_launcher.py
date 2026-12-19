#!/usr/bin/python3 -IB
"""HYBRID-03 TEST_LAUNCHER (owner-installed; see docs/engineering/HYBRID-03.md).

  test_launcher.py WORKSPACE SECONDS     (one JSON request on stdin, one JSON receipt on stdout)

Every test runs in its own networkless sandbox on a private scratch copy of the
read-only candidate snapshot, with assertions enabled and an owner-pinned
program. Raw output goes to a private log directory beside the snapshot and is
never returned. Any timeout, setup failure or unverified teardown makes the
whole invocation nonzero; a test failure with verified teardown is a receipt.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hybrid_sandbox as hs  # noqa: E402

HEX40 = re.compile(r'[0-9a-f]{40}')
HEX64 = re.compile(r'[0-9a-f]{64}')
TEST_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}')
BINDING = ('base', 'commit', 'tree', 'paths', 'diff_sha256', 'challenge')


def validate_verify(request, workspace, policy):
    hs.require(set(request) == {'protocol', 'operation', 'binding', 'tests'}, 'verify request fields')
    binding = request['binding']
    hs.require(type(binding) is dict and set(binding) == set(BINDING) and
               all(type(binding[key]) is str and HEX40.fullmatch(binding[key]) for key in ('base', 'commit', 'tree'))
               and type(binding['diff_sha256']) is str and HEX64.fullmatch(binding['diff_sha256'])
               and type(binding['challenge']) is str and hs.CHALLENGE.fullmatch(binding['challenge'])
               and type(binding['paths']) is list and binding['paths']
               and all(type(item) is str for item in binding['paths']), 'binding shape')
    recorded = hs.json_document((workspace / 'binding.json').read_text(encoding='utf-8'))
    hs.require(recorded == binding, 'request binding differs from snapshot binding.json')
    diff = (workspace / 'changes.diff').read_bytes()
    hs.require(hashlib.sha256(diff).hexdigest() == binding['diff_sha256'], 'snapshot diff digest differs')
    source = workspace / 'source'
    hs.require(source.is_dir() and not source.is_symlink(), 'snapshot source missing')
    tests = request['tests']
    hs.require(type(tests) is list and 0 < len(tests) <= 20, 'test list')
    commands, seen = [], set()
    for test in tests:
        hs.require(type(test) is dict and set(test) == {'id', 'argv'} and type(test['id']) is str
                   and TEST_ID.fullmatch(test['id']) and test['id'] not in seen, 'test entry')
        seen.add(test['id'])
        argv = test['argv']
        hs.require(type(argv) is list and 0 < len(argv) <= 40 and all(
            type(arg) is str and 0 < len(arg) <= 1000 and '\x00' not in arg for arg in argv), 'test argv')
        program = policy['test_programs'].get(argv[0])
        hs.require(program is not None, 'test program not pinned by owner policy')
        # Assertions stay enabled: refuse optimisation flags in any position.
        hs.require(not any(re.fullmatch(r'-[A-Za-z]*O+[A-Za-z]*', arg) for arg in argv[1:]),
                   'optimisation flag refused')
        commands.append((test['id'], [program, *argv[1:]]))
    return binding, commands


def one_sandbox(policy, mounts, workdir, command, deadline, stdout, stderr):
    status_r, status_w = os.pipe()
    argv = hs.test_argv(policy, status_w, mounts, workdir, command)
    return hs.run_sandbox(argv, status_r, deadline, stdin=hs.subprocess.DEVNULL, stdout=stdout, stderr=stderr)


def run_probe(policy, workspace, request, deadline):
    request = hs.probe_request(json.dumps(request), workspace, 'isolation-probe.txt')
    with tempfile.TemporaryFile() as output:
        code, verified, timed_out = one_sandbox(
            policy, ['--ro-bind', str(workspace), str(workspace)], str(workspace),
            hs.probe_command(policy, 'test', workspace, request), deadline, output, hs.subprocess.DEVNULL)
        hs.require(not timed_out and code == 0, 'probe payload failed in test boundary')
        output.seek(0)
        observation = hs.probe_observation(output.read(4096), 'test', request['challenge'])
    result = {'protocol': hs.PROTOCOL, 'challenge': request['challenge'],
              'network_disabled': observation['tool_network_disabled'] is True,
              'host_files_denied': observation['host_files_denied'] is True,
              'source_read_only': observation['workspace_writable'] is False,
              'cleanup_verified': verified, 'test_probe': observation}
    print(json.dumps(result, sort_keys=True), flush=True)
    return 0 if verified else hs.EXIT_CLEANUP


def run_verify(policy, workspace, request, deadline):
    binding, commands = validate_verify(request, workspace, policy)
    logs = workspace.parent / (workspace.name + '-test-logs')
    logs.mkdir(mode=0o700)
    results = []
    for test_id, command in commands:
        with (logs / (test_id + '.log')).open('xb') as log:
            code, verified, timed_out = one_sandbox(
                policy, ['--ro-bind', str(workspace / 'source'), '/candidate'], '/',
                [policy['python'], '-I', '-B', hs.INSIDE + '/hybrid_sandbox.py', 'test-exec', '--', *command],
                deadline, log, log)
        hs.require(not timed_out, 'test budget exhausted')
        hs.require(verified and code is not None, 'test sandbox setup or teardown unverified')
        results.append({'id': test_id, 'exit_code': code if 0 <= code <= 255 else 255})
    print(json.dumps({'protocol': hs.PROTOCOL, 'binding': binding, 'results': results,
                      'cleanup_verified': True}, sort_keys=True), flush=True)
    return 0


def main(argv):
    try:
        hs.require(os.geteuid() != 0, 'launcher must not run as root')
        hs.require(len(argv) == 2, 'usage: test_launcher.py WORKSPACE SECONDS')
        policy = hs.load_policy()
        workspace = hs.workspace_path(argv[0])
        deadline = time.monotonic() + hs.seconds_value(argv[1], 605)
        request = hs.json_document(sys.stdin.read(1 << 20))
        hs.require(type(request) is dict and request.get('protocol') == hs.PROTOCOL
                   and type(request.get('protocol')) is int, 'request protocol')
        if request.get('operation') == 'probe':
            return run_probe(policy, workspace, request, deadline)
        hs.require(request.get('operation') == 'verify', 'unknown operation')
        return run_verify(policy, workspace, request, deadline)
    except (hs.Refused, OSError, ValueError) as exc:
        print('STOP: test launcher refused: ' + (str(exc) if isinstance(exc, hs.Refused) else 'local error'),
              file=sys.stderr)
        return hs.EXIT_REFUSED


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
