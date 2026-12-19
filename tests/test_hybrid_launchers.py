"""HYBRID-03 owner launcher contracts.

Unit tests need only the standard library. Integration tests execute the real
bubblewrap boundary with deterministic fake CLIs (tests/fixtures/hybrid_fake_cli)
and are skipped when unprivileged bubblewrap is unavailable. No model inference,
network service, Docker, PostgreSQL or privileged operation is used.
"""
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
LAUNCHERS = REPO / 'tools/hybrid/launchers'
FAKE = REPO / 'tests/fixtures/hybrid_fake_cli'
sys.path[:0] = [str(LAUNCHERS), str(REPO / 'tools/hybrid')]

import hybrid_sandbox as hs  # noqa: E402
import agent_launcher as al  # noqa: E402
import test_launcher as tl  # noqa: E402
import dincharya_hybrid as dh  # noqa: E402
import make_policy  # noqa: E402
import owner_qualification as oq  # noqa: E402


def bwrap_usable():
    if not shutil.which('bwrap') or not Path('/usr/bin/bwrap').exists():
        return False
    try:
        return subprocess.run(['/usr/bin/bwrap', '--unshare-all', '--ro-bind', '/usr', '/usr',
                               '--symlink', 'usr/bin', '/bin', '--symlink', 'usr/lib', '/lib',
                               '--symlink', 'usr/lib64', '/lib64', '--proc', '/proc', '--dev', '/dev',
                               '/usr/bin/true'], timeout=10, capture_output=True).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


BWRAP = bwrap_usable()


def policy_for(hosts=('chatgpt.com',)):
    return {'protocol': 1, 'bwrap': '/usr/bin/bwrap', 'python': '/usr/bin/python3', 'home': str(Path.home()),
            'system_ro_binds': ['/usr', '/etc/ssl'], 'etc_files': ['/etc/passwd', '/etc/group', '/etc/hosts'],
            'agents': {
                'codex': {'role': 'implement', 'executable': str(FAKE / 'fake_codex.py'), 'path': [str(FAKE)],
                          'ro_binds': [str(FAKE)], 'state_binds': [], 'hosts': list(hosts)},
                'claude': {'role': 'review', 'executable': str(FAKE / 'fake_claude.py'), 'path': [str(FAKE)],
                           'ro_binds': [str(FAKE)], 'state_binds': [], 'hosts': ['api.anthropic.com']}},
            'test_programs': {'python3': '/usr/bin/python3'}}


class Policy(unittest.TestCase):
    def setUp(self):
        self.dir = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.dir / 'policy.json'

    def load(self, value):
        self.path.write_text(json.dumps(value))
        self.path.chmod(0o644)
        return hs.load_policy(self.path)

    def test_reviewed_policy_loads(self):
        self.assertEqual(self.load(policy_for())['protocol'], 1)

    def test_unexpected_or_unsafe_policy_refused(self):
        cases = []
        extra = policy_for(); extra['network'] = 'host'; cases.append(extra)
        shadow = policy_for(); shadow['etc_files'].append('/etc/shadow'); cases.append(shadow)
        state = policy_for(); state['agents']['codex']['state_binds'] = ['/var/lib/secret']; cases.append(state)
        outside = policy_for(); outside['agents']['claude']['path'] = ['/opt/elsewhere']; cases.append(outside)
        role = policy_for(); role['agents']['codex']['role'] = 'review'; cases.append(role)
        host = policy_for(hosts=('chatgpt.com:80',)); cases.append(host)
        relative = policy_for(); relative['system_ro_binds'] = ['usr']; cases.append(relative)
        for value in cases:
            with self.subTest(value=value), self.assertRaises(hs.Refused):
                self.load(value)

    def test_group_writable_policy_or_parent_refused(self):
        self.path.write_text(json.dumps(policy_for()))
        self.path.chmod(0o664)
        with self.assertRaises(hs.Refused):
            hs.load_policy(self.path)
        self.path.chmod(0o644)
        self.dir.chmod(0o777)
        try:
            with self.assertRaises(hs.Refused):
                hs.load_policy(self.path)
        finally:
            self.dir.chmod(0o700)

    def test_symlinked_executable_requires_trusted_target(self):
        link = self.dir / 'python'
        link.symlink_to('/usr/bin/python3')
        self.assertEqual(hs.trusted_file(link, executable=True), link)
        target = self.dir / 'target'
        target.write_text('#!/bin/sh\n')
        target.chmod(0o777)
        bad = self.dir / 'bad'
        bad.symlink_to(target)
        with self.assertRaises(hs.Refused):
            hs.trusted_file(bad, executable=True)


class CoordinatorShapes(unittest.TestCase):
    """The launcher allowlist must accept exactly what the coordinator sends."""

    def capture(self, method, *args):
        process = mock.Mock()
        process.run.return_value = (json.dumps({'is_error': False, 'result': '{}'}), '')
        agents = dh.Agents(process, '/launcher')
        try:
            method(agents, *args)
        except dh.Stop:
            pass
        return [tuple(call.args[0]) for call in process.run.call_args_list]

    def test_implementation_and_review_shapes_match(self):
        package = mock.Mock(paths=('solution.py',), task='t', agent_seconds=5, review_seconds=5, tests=())
        [implement] = self.capture(dh.Agents.implement, Path('/w'), package, [])
        self.assertEqual(implement[1], 'implement')
        self.assertEqual(implement[5], 'codex')
        self.assertIn(implement[6:], hs.ALLOWED_ARGS[('implement', 'codex')])
        [review] = self.capture(dh.Agents.claude, Path('/w'), 5, 'prompt')
        self.assertEqual(review[1], 'review')
        self.assertIn(review[6:], hs.ALLOWED_ARGS[('review', 'claude')])

    def test_capability_shapes_are_allowlisted(self):
        expected = {('implement', 'codex', ('exec', '--help')), ('implement', 'codex', ('--help',)),
                    ('implement', 'codex', ('login', 'status')), ('implement', 'codex', ('--version',)),
                    ('review', 'claude', ('--help',)), ('review', 'claude', ('auth', 'status', '--json')),
                    ('review', 'claude', ('--version',))}
        for role, name, args in expected:
            self.assertIn(args, hs.ALLOWED_ARGS[(role, name)])

    def test_widened_tools_model_or_sandbox_refused_before_sandbox(self):
        widened = [list(hs.CLAUDE_REVIEW), list(hs.CODEX_EXEC), list(hs.CLAUDE_REVIEW)]
        widened[0][widened[0].index('Read,Glob,Grep')] = 'Read,Glob,Grep,Bash'
        widened[1][widened[1].index('workspace-write')] = 'danger-full-access'
        widened[2][widened[2].index('sonnet')] = 'opus'
        names = ['claude', 'codex', 'claude']
        roles = ['review', 'implement', 'review']
        with mock.patch.object(al, 'sandbox') as sandbox:
            for role, name, args in zip(roles, names, widened):
                with self.subTest(args=args), self.assertRaises(hs.Refused):
                    al.run_cli(policy_for(), role, Path('/w'), 5, ['--', name, *args])
            with self.assertRaises(hs.Refused):  # role/CLI swap
                al.run_cli(policy_for(), 'review', Path('/w'), 5, ['--', 'codex', '--version'])
        sandbox.assert_not_called()


class PolicyDraft(unittest.TestCase):
    def test_draft_resolves_node_script_and_versioned_binary(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        node_root = home / 'nvm' / 'v1'
        (node_root / 'bin').mkdir(parents=True)
        node = node_root / 'bin' / 'node'
        node.write_text('#!/bin/sh\n')
        codex = node_root / 'lib' / 'codex.js'
        codex.parent.mkdir()
        codex.write_text('#!/usr/bin/env node\n')
        claude = home / 'share' / 'claude' / 'versions' / '9.9.9'
        claude.parent.mkdir(parents=True)
        claude.write_text('binary')
        (home / '.codex').mkdir()
        (home / '.claude').mkdir()
        table = {'codex': str(codex), 'node': str(node), 'claude': str(claude), 'bwrap': '/usr/bin/bwrap'}
        value = make_policy.draft(which=table.get, home=home)
        self.assertEqual(value['agents']['codex']['ro_binds'], [str(node_root)])
        self.assertEqual(value['agents']['codex']['path'], [str(node_root / 'bin')])
        self.assertEqual(value['agents']['claude']['ro_binds'], [str(home / 'share' / 'claude')])
        self.assertEqual(value['agents']['claude']['state_binds'], [str(home / '.claude')])
        self.assertNotIn('/etc/shadow', value['etc_files'])
        outside = home / 'elsewhere.js'
        outside.write_text('#!/usr/bin/env node\n')
        with self.assertRaises(make_policy.Unresolved):
            make_policy.draft(which=dict(table, codex=str(outside)).get, home=home)


class ConnectDecisions(unittest.TestCase):
    def test_only_exact_allowlisted_host_on_443(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        gateway = hs.ConnectFilter(directory, ['chatgpt.com'])
        self.addCleanup(gateway.close)
        decide = gateway.decide
        self.assertEqual(decide(b'CONNECT chatgpt.com:443 HTTP/1.1\r\nHost: x\r\n'), 'chatgpt.com')
        self.assertEqual(decide(b'CONNECT ChatGPT.com:443 HTTP/1.1\r\n'), 'chatgpt.com')
        for header in (b'CONNECT chatgpt.com:80 HTTP/1.1\r\n', b'CONNECT chatgpt.com.evil.org:443 HTTP/1.1\r\n',
                       b'CONNECT evil.org:443 HTTP/1.1\r\n', b'GET http://chatgpt.com/ HTTP/1.1\r\n',
                       b'CONNECT 192.0.2.1:443 HTTP/1.1\r\n', b'CONNECT chatgpt.com:443 HTTP/2\r\n'):
            with self.subTest(header=header):
                self.assertIsNone(decide(header))


class ProbeParsing(unittest.TestCase):
    def test_exact_payload_observation_only(self):
        challenge = 'a' * 48
        good = dh.expected_observation('implement', challenge)
        self.assertEqual(hs.probe_observation(json.dumps(good).encode(), 'implement', challenge), good)
        bad_values = [dict(good, extra=True), dict(good, workspace_writable=1), dict(good, challenge='b' * 48),
                      dict(good, role='review'), {k: v for k, v in good.items() if k != 'protocol'}]
        for value in bad_values:
            with self.subTest(value=value), self.assertRaises(hs.Refused):
                hs.probe_observation(json.dumps(value).encode(), 'implement', challenge)
        with self.assertRaises(hs.Refused):
            hs.probe_observation(b'{"protocol":1,"protocol":1}', 'implement', challenge)

    def test_probe_request_rejects_inside_sentinel_and_bad_program(self):
        workspace = Path(self.enterContext(tempfile.TemporaryDirectory()))
        request = dh.prepare_boundary_probe(workspace, 'boundary-probe.txt', 'c' * 48)
        self.addCleanup(Path(request['host_sentinel']).unlink)
        self.assertEqual(hs.probe_request(json.dumps(request), workspace, 'boundary-probe.txt'), request)
        for change in ({'host_sentinel': str(workspace / 'boundary-probe.txt')}, {'probe_program': 'x.py'},
                       {'challenge': 'C' * 48}, {'operation': 'verify'}, {'extra': 1}):
            with self.subTest(change=change), self.assertRaises(hs.Refused):
                hs.probe_request(json.dumps(dict(request, **change)), workspace, 'boundary-probe.txt')


def make_snapshot(root, tests_source):
    snapshot = root / 'candidate-1'
    (snapshot / 'source').mkdir(parents=True, mode=0o700)
    snapshot.chmod(0o700)
    for name, text in tests_source.items():
        (snapshot / 'source' / name).write_text(text)
    diff = b'diff --git a/solution.py b/solution.py\n'
    (snapshot / 'changes.diff').write_bytes(diff)
    binding = {'base': '1' * 40, 'commit': '2' * 40, 'tree': '3' * 40, 'paths': ['solution.py'],
               'diff_sha256': hashlib.sha256(diff).hexdigest(), 'challenge': 'd' * 48}
    (snapshot / 'binding.json').write_text(json.dumps(binding, sort_keys=True))
    return snapshot, binding


class VerifyValidation(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.snapshot, self.binding = make_snapshot(self.root, {'t.py': ''})
        self.request = {'protocol': 1, 'operation': 'verify', 'binding': self.binding,
                        'tests': [{'id': 'contract', 'argv': ['python3', '-B', '-m', 'unittest', 't']}]}

    def test_valid_request_maps_owner_program(self):
        binding, commands = tl.validate_verify(self.request, self.snapshot, policy_for())
        self.assertEqual(binding, self.binding)
        self.assertEqual(commands, [('contract', ['/usr/bin/python3', '-B', '-m', 'unittest', 't'])])

    def test_binding_diff_program_and_flags_fail_closed(self):
        cases = [dict(self.request, binding=dict(self.binding, commit='4' * 40)),
                 dict(self.request, tests=[{'id': 'x', 'argv': ['bash', '-c', 'true']}]),
                 dict(self.request, tests=[{'id': 'x', 'argv': ['python3', '-OO', 't.py']}]),
                 dict(self.request, tests=[{'id': 'x', 'argv': ['python3', '-BO', 't.py']}]),
                 dict(self.request, tests=[{'id': 'x', 'argv': ['python3']}, {'id': 'x', 'argv': ['python3']}]),
                 dict(self.request, extra=1)]
        for request in cases:
            with self.subTest(request=request), self.assertRaises(hs.Refused):
                tl.validate_verify(request, self.snapshot, policy_for())
        (self.snapshot / 'changes.diff').write_bytes(b'tampered')
        with self.assertRaises(hs.Refused):
            tl.validate_verify(self.request, self.snapshot, policy_for())


class Installed:
    """A scratch installation equivalent to the owner's, with the fake CLIs."""

    def __init__(self, case, hosts=('chatgpt.com',)):
        self.root = Path(case.enterContext(tempfile.TemporaryDirectory()))
        self.libexec = self.root / 'libexec'
        self.libexec.mkdir(mode=0o755)
        for name in ('hybrid_sandbox.py', 'agent_launcher.py', 'test_launcher.py'):
            shutil.copy2(LAUNCHERS / name, self.libexec / name)
        (self.libexec / 'policy.json').write_text(json.dumps(policy_for(hosts)))
        (self.libexec / 'policy.json').chmod(0o644)
        self.runs = self.root / 'runs'
        self.runs.mkdir(mode=0o700)

    def agent(self, *argv, stdin='', timeout=60):
        return subprocess.run([str(self.libexec / 'agent_launcher.py'), *argv], input=stdin, text=True,
                              capture_output=True, timeout=timeout, env={'PATH': '/usr/bin:/bin',
                                                                          'HOME': str(Path.home())})

    def test(self, *argv, stdin='', timeout=60):
        return subprocess.run([str(self.libexec / 'test_launcher.py'), *argv], input=stdin, text=True,
                              capture_output=True, timeout=timeout, env={'PATH': '/usr/bin:/bin',
                                                                          'HOME': str(Path.home())})

    def workspace(self, name):
        path = self.runs / name
        path.mkdir(mode=0o700)
        return path


def no_process_matching(marker):
    for entry in os.listdir('/proc'):
        if entry.isdigit():
            try:
                if marker in Path(f'/proc/{entry}/cmdline').read_bytes():
                    return False
            except OSError:
                continue
    return True


@unittest.skipUnless(BWRAP, 'unprivileged bubblewrap unavailable')
class RealBoundary(unittest.TestCase):
    def setUp(self):
        self.install = Installed(self)

    def test_agent_probe_returns_payload_observations_and_leaves_workspace(self):
        workspace = self.install.workspace('agent-probe')
        challenge = 'e' * 48
        request = dh.prepare_boundary_probe(workspace, 'boundary-probe.txt', challenge, git_marker=True)
        before = dh.snapshot_digest(workspace)
        result = self.install.agent('probe', str(workspace), '30', stdin=json.dumps(request))
        self.assertEqual(result.returncode, 0, result.stderr)
        value = json.loads(result.stdout)
        self.assertEqual(value['implementation_probe'], dh.expected_observation('implement', challenge))
        self.assertEqual(value['review_probe'], dh.expected_observation('review', challenge))
        self.assertTrue(all(value[key] is True for key in (
            'implementation_workspace_writable', 'git_metadata_denied', 'review_workspace_read_only',
            'host_files_denied', 'tool_network_disabled', 'privileged_access_denied', 'cleanup_verified')))
        self.assertEqual(dh.snapshot_digest(workspace), before)

    def test_test_probe(self):
        workspace = self.install.workspace('test-probe')
        challenge = 'f' * 48
        request = dh.prepare_boundary_probe(workspace, 'isolation-probe.txt', challenge)
        result = self.install.test(str(workspace), '30', stdin=json.dumps(request))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {
            'protocol': 1, 'challenge': challenge, 'network_disabled': True, 'host_files_denied': True,
            'source_read_only': True, 'cleanup_verified': True,
            'test_probe': dh.expected_observation('test', challenge)})

    def test_relay_refuses_unlisted_host_through_filter(self):
        workspace = self.install.workspace('relay')
        script = ('import socket;s=socket.create_connection(("127.0.0.1",%d),timeout=5);'
                  's.sendall(b"CONNECT example.org:443 HTTP/1.1\\r\\n\\r\\n");'
                  'print(s.recv(100).split(b"\\r\\n")[0].decode())' % hs.RELAY_PORT)
        status_r, status_w = os.pipe()
        directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, directory)
        deny = directory / 'deny'
        deny.write_bytes(b'')
        sockets = directory / 'proxy'
        sockets.mkdir(mode=0o700)
        gateway = hs.ConnectFilter(sockets, ['chatgpt.com'])
        self.addCleanup(gateway.close)
        with tempfile.TemporaryFile() as output:
            code, verified, timed_out = hs.run_sandbox(
                hs.agent_argv(policy_for(), 'implement', workspace, status_w, deny, sockets,
                              ['/usr/bin/python3', '-c', script]),
                status_r, time.monotonic() + 20, stdin=subprocess.DEVNULL, stdout=output)
            output.seek(0)
            line = output.read().decode().strip()
        self.assertEqual((code, verified, timed_out), (0, True, False))
        self.assertEqual(line, 'HTTP/1.1 403 Forbidden')
        self.assertEqual(gateway.counts, {'allowed': 0, 'refused': 1})

    def run_tests(self, sources, tests, seconds='60'):
        snapshot, binding = make_snapshot(self.install.runs, sources)
        request = {'protocol': 1, 'operation': 'verify', 'binding': binding, 'tests': tests}
        return snapshot, binding, self.install.test(str(snapshot), seconds, stdin=json.dumps(request), timeout=90)

    def test_verify_receipt_exit_codes_isolation_and_teardown(self):
        marker = 'hybrid-orphan-%d' % os.getpid()
        sources = {
            'ok.py': 'pass\n',
            'fail.py': 'raise SystemExit(3)\n',
            'assertions.py': 'import sys\ntry:\n    assert False\nexcept AssertionError:\n    sys.exit(0)\nsys.exit(4)\n',
            'escape.py': ('import socket, sys\n'
                          'from pathlib import Path\n'
                          'try:\n    socket.create_connection(("192.0.2.1", 443), timeout=1); sys.exit(5)\n'
                          'except OSError: pass\n'
                          'try:\n    Path("/candidate/x").write_text("x"); sys.exit(6)\n'
                          'except OSError: pass\n'
                          'Path("scratch-only").write_text("x")\n'),
            'orphan.py': ('import subprocess\nsubprocess.Popen(["/usr/bin/python3", "-c", '
                          '"import time; time.sleep(120)", "%s"], start_new_session=True)\n' % marker),
        }
        tests = [{'id': name.split('.')[0], 'argv': ['python3', '-B', name]} for name in sources]
        snapshot, binding, result = self.run_tests(sources, tests)
        self.assertEqual(result.returncode, 0, result.stderr)
        receipt = json.loads(result.stdout)
        self.assertEqual(receipt['binding'], binding)
        self.assertTrue(receipt['cleanup_verified'])
        self.assertEqual({r['id']: r['exit_code'] for r in receipt['results']},
                         {'ok': 0, 'fail': 3, 'assertions': 0, 'escape': 0, 'orphan': 0})
        self.assertFalse((snapshot / 'source' / 'scratch-only').exists())
        self.assertTrue(no_process_matching(marker.encode()))
        logs = snapshot.parent / (snapshot.name + '-test-logs')
        self.assertEqual(sorted(p.name for p in logs.iterdir()), sorted(t['id'] + '.log' for t in tests))

    def test_timeout_fails_invocation_and_stops_processes(self):
        marker = 'hybrid-timeout-%d' % os.getpid()
        sources = {'slow.py': 'import time\ntime.sleep(60)\n# %s\n' % marker}
        started = time.monotonic()
        _, _, result = self.run_tests(sources, [{'id': 'slow', 'argv': ['python3', '-B', 'slow.py', marker]}],
                                      seconds='3')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, '')
        self.assertLess(time.monotonic() - started, 15)
        self.assertTrue(no_process_matching(marker.encode()))

    def test_agent_cli_timeout_returns_124(self):
        workspace = self.install.workspace('timeout')
        slow = FAKE / 'fake_codex.py'
        # The exec shape reads stdin; an open stdin that never closes keeps it waiting.
        process = subprocess.Popen([str(self.install.libexec / 'agent_launcher.py'), 'implement', str(workspace),
                                    '2', '--', 'codex', *hs.CODEX_EXEC], stdin=subprocess.PIPE,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   env={'PATH': '/usr/bin:/bin', 'HOME': str(Path.home())})
        try:
            self.assertEqual(process.wait(timeout=20), hs.EXIT_TIMEOUT)
        finally:
            process.stdin.close()
        self.assertTrue(slow.is_file())

    def test_end_to_end_owner_qualification(self):
        output = io.StringIO()
        with mock.patch('sys.stdout', output):
            oq.qualify(REPO, str(self.install.runs), str(self.install.libexec / 'agent_launcher.py'),
                       str(self.install.libexec / 'test_launcher.py'))
        self.assertRegex(output.getvalue(), r'PASS: HYBRID-02 synthetic qualification [0-9a-f]{40}')

    def test_end_to_end_remediation_after_failed_test(self):
        repo = self.install.root / 'repo'
        repo.mkdir(mode=0o700)
        git = ['git', '-c', 'core.hooksPath=/dev/null', '-c', 'commit.gpgsign=false']
        subprocess.run(git + ['init', '-q'], cwd=repo, check=True)
        subprocess.run(git + ['config', 'user.name', 't'], cwd=repo, check=True)
        subprocess.run(git + ['config', 'user.email', 't@localhost'], cwd=repo, check=True)
        (repo / 'contract_test.py').write_text(dh.TEST)
        subprocess.run(git + ['add', 'contract_test.py'], cwd=repo, check=True)
        subprocess.run(git + ['commit', '-qm', 'base'], cwd=repo, check=True)
        base = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=repo, check=True, capture_output=True,
                              text=True).stdout.strip()
        package = {'name': 'REMEDIATION', 'base': base, 'paths': ['solution.py'],
                   'protected_paths': ['contract_test.py'], 'task': 'Implement normalize. FAKE_FIRST_ATTEMPT_FAILS',
                   'tests': [{'id': 'contract', 'argv': ['python3', '-B', '-m', 'unittest', 'contract_test']}],
                   'cycles': 2, 'agent_seconds': 60, 'test_seconds': 60, 'review_seconds': 60}
        config = self.install.root / 'package.json'
        config.write_text(json.dumps(package))
        runs = self.install.root / 'coordinator-runs'
        runs.mkdir(mode=0o700)
        result = subprocess.run([sys.executable, '-B', str(REPO / 'tools/hybrid/dincharya_hybrid.py'), 'run',
                                 '--repo', str(repo), '--package', str(config), '--run-root', str(runs),
                                 '--agent-launcher', str(self.install.libexec / 'agent_launcher.py'),
                                 '--test-launcher', str(self.install.libexec / 'test_launcher.py')],
                                capture_output=True, text=True, timeout=300,
                                env={'PATH': '/usr/bin:/bin', 'HOME': str(Path.home())})
        self.assertEqual(result.returncode, 0, result.stderr)
        [run] = list(runs.iterdir())
        evidence = json.loads((run / 'evidence.json').read_text())
        verification = [e for e in evidence['events'] if e['stage'] == 'verification']
        self.assertEqual([e['failed_test_ids'] for e in verification], [['contract'], []])
        self.assertEqual(evidence['status'], 'reviewed-candidate')
        self.assertEqual(evidence['events'][-1]['cycle'], 2)


if __name__ == '__main__':
    unittest.main()
