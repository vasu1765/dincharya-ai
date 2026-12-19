#!/usr/bin/python3 -IB
"""HYBRID-03 TEST_LAUNCHER (owner-installed; see docs/engineering/HYBRID-04.md).

  test_launcher.py binding                (prints the execution binding JSON)
  test_launcher.py WORKSPACE SECONDS      (one JSON request on stdin, one JSON receipt on stdout)

Every test runs in its own networkless sandbox on a private scratch copy of the
read-only candidate snapshot, under an owner-pinned interpreter with
assertions enabled, through the trusted unittest runner in hybrid_sandbox.py.
A test passes only when the runner's nonce-bound report shows exactly the
owner-declared number of executed, passing cases, nothing skipped, failed or
errored, and every case inside the declared modules. Exit status zero alone
never passes (H03-05). Raw output goes to a private log directory beside the
snapshot and is never returned.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hybrid_sandbox as hs  # noqa: E402

HEX40 = re.compile(r'[0-9a-f]{40}')
HEX64 = re.compile(r'[0-9a-f]{64}')
TEST_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}')
BINDING = ('base', 'commit', 'tree', 'paths', 'diff_sha256', 'challenge')
TEST_FIELDS = ('id', 'program', 'modules', 'expected_cases')
MAX_CASES = 10000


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
    plans, seen = [], set()
    for test in tests:
        hs.require(type(test) is dict and set(test) == set(TEST_FIELDS) and type(test['id']) is str
                   and TEST_ID.fullmatch(test['id']) and test['id'] not in seen, 'test entry')
        seen.add(test['id'])
        program = policy['test_programs'].get(test['program']) if type(test['program']) is str else None
        hs.require(program is not None, 'test program not pinned by owner policy')
        modules = test['modules']
        hs.require(type(modules) is list and 0 < len(modules) <= 20 and len(set(modules)) == len(modules) and
                   all(type(name) is str and len(name) <= 200 and hs.UNITTEST_NAME.fullmatch(name)
                       for name in modules), 'test modules')
        expected = test['expected_cases']
        hs.require(type(expected) is int and 0 < expected <= MAX_CASES, 'expected case count')
        plans.append((test['id'], program, list(modules), expected))
    return binding, plans


def one_sandbox(policy, mounts, workdir, command, deadline, stdin, stdout, stderr, extra_fds=()):
    status_r, status_w = os.pipe()
    argv = hs.test_argv(policy, status_w, mounts, workdir, command)
    return hs.run_sandbox(argv, status_r, deadline, stdin=stdin, stdout=stdout, stderr=stderr,
                          extra_fds=extra_fds)


def run_probe(policy, workspace, request, deadline):
    request = hs.probe_request(json.dumps(request), workspace, 'isolation-probe.txt')
    with tempfile.TemporaryFile() as output:
        code, verified, timed_out = one_sandbox(
            policy, ['--ro-bind', str(workspace), str(workspace)], str(workspace),
            hs.probe_command(policy, 'test', workspace, request), deadline, hs.subprocess.DEVNULL,
            output, hs.subprocess.DEVNULL)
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


def run_unittest(policy, workspace, program, modules, deadline, log):
    """(exit_code, verified_cases or None) for one owner-declared test."""
    nonce = secrets.token_hex(24)
    with tempfile.TemporaryFile() as stdin, tempfile.TemporaryFile() as report:
        stdin.write((nonce + '\n').encode())
        stdin.seek(0)
        fd = report.fileno()
        command = [program, '-I', '-B', hs.INSIDE + '/hybrid_sandbox.py', 'unittest-run', '--', str(fd), *modules]
        code, verified, timed_out = one_sandbox(
            policy, ['--ro-bind', str(workspace / 'source'), '/candidate'], '/', command, deadline,
            stdin, log, log, extra_fds=(fd,))
        hs.require(not timed_out, 'test budget exhausted')
        hs.require(verified and code is not None, 'test sandbox setup or teardown unverified')
        report.seek(0)
        raw = report.read(hs.MAX_RESULT_BYTES + 1)
    return code, raw, nonce


def run_verify(policy, workspace, request, deadline):
    binding, plans = validate_verify(request, workspace, policy)
    hs.validate_binds(policy, 'test', workspace)
    logs = workspace.parent / (workspace.name + '-test-logs')
    logs.mkdir(mode=0o700)
    results = []
    for test_id, program, modules, expected in plans:
        with (logs / (test_id + '.log')).open('xb') as log:
            code, raw, nonce = run_unittest(policy, workspace, program, modules, deadline, log)
        cases = None if len(raw) > hs.MAX_RESULT_BYTES else hs.verify_unittest_report(raw, nonce, expected,
                                                                                         modules)
        complete = code == 0 and cases == expected
        results.append({'id': test_id, 'exit_code': code if 0 <= code <= 255 else 255,
                        'verified_cases': cases if complete else 0, 'complete': complete})
    print(json.dumps({'protocol': hs.PROTOCOL, 'binding': binding, 'results': results,
                      'cleanup_verified': True}, sort_keys=True), flush=True)
    return 0


def main(argv):
    try:
        hs.install_termination_handlers()
        hs.limit_resources()
        hs.require(os.geteuid() != 0, 'launcher must not run as root')
        policy = hs.load_policy()
        if argv == ['binding']:
            print(json.dumps(hs.binding(policy, 'test'), sort_keys=True), flush=True)
            return 0
        hs.require(len(argv) == 2, 'usage: test_launcher.py WORKSPACE SECONDS')
        hs.verify_binding(policy, 'test')
        workspace = hs.workspace_path(argv[0])
        deadline = time.monotonic() + hs.seconds_value(argv[1], 605)
        request = hs.json_document(sys.stdin.read(1 << 20))
        hs.require(type(request) is dict and request.get('protocol') == hs.PROTOCOL
                   and type(request.get('protocol')) is int, 'request protocol')
        if request.get('operation') == 'probe':
            return run_probe(policy, workspace, request, deadline)
        hs.require(request.get('operation') == 'verify', 'unknown operation')
        return run_verify(policy, workspace, request, deadline)
    except hs.Terminated:
        print('STOP: test launcher terminated; sandbox torn down', file=sys.stderr)
        return hs.EXIT_CLEANUP
    except (hs.Refused, OSError, ValueError) as exc:
        print('STOP: test launcher refused: ' + (str(exc) if isinstance(exc, hs.Refused) else 'local error'),
              file=sys.stderr)
        return hs.EXIT_REFUSED


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
