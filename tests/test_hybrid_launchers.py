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
import signal
import socket
import subprocess
import sys
import tempfile
import threading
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


SYNTHETIC = 'synthetic-placeholder-not-a-credential'


def make_auth(root):
    """Dedicated, marked, private subscription state with synthetic placeholder values only."""
    base = Path(root) / 'auth'
    base.mkdir(mode=0o700)
    dirs = {}
    for name, file, value in (
            ('codex', 'auth.json', {'auth_mode': 'chatgpt', 'OPENAI_API_KEY': None,
                                    'tokens': {'access_token': SYNTHETIC}}),
            ('claude', '.credentials.json', {'claudeAiOauth': {'accessToken': SYNTHETIC}})):
        directory = base / name
        directory.mkdir(mode=0o700)
        (directory / hs.AUTH_MARKER).write_text('test\n')
        (directory / file).write_text(json.dumps(value))
        (directory / file).chmod(0o600)
        dirs[name] = str(directory)
    return dirs


def policy_for(auth, hosts=('chatgpt.com',)):
    # FAKE serves both agents in tests; production policies bind separate trees.
    return {'protocol': 2, 'bwrap': '/usr/bin/bwrap', 'python': '/usr/bin/python3',
            'system_ro_binds': ['/usr', '/etc/ssl'], 'etc_files': ['/etc/passwd', '/etc/group', '/etc/hosts'],
            'agents': {
                'codex': {'role': 'implement', 'executable': str(FAKE / 'fake_codex.py'), 'path': [str(FAKE)],
                          'ro_binds': [str(FAKE)], 'auth_dir': auth['codex'], 'hosts': list(hosts)},
                'claude': {'role': 'review', 'executable': str(FAKE / 'fake_claude.py'), 'path': [],
                           'ro_binds': [str(FAKE / 'fake_claude.py')], 'auth_dir': auth['claude'],
                           'hosts': ['api.anthropic.com']}},
            'test_programs': {'python3': '/usr/bin/python3'}}


class Policy(unittest.TestCase):
    def setUp(self):
        self.dir = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.path = self.dir / 'policy.json'
        self.auth = make_auth(self.dir)

    def policy(self, **kwargs):
        return policy_for(self.auth, **kwargs)

    def load(self, value):
        self.path.write_text(json.dumps(value))
        self.path.chmod(0o644)
        return hs.load_policy(self.path)

    def test_reviewed_policy_loads(self):
        self.assertEqual(self.load(self.policy())['protocol'], 2)

    def test_unexpected_or_unsafe_policy_refused(self):
        cases = []
        extra = self.policy(); extra['network'] = 'host'; cases.append(extra)
        old = self.policy(); old['protocol'] = 1; cases.append(old)
        shadow = self.policy(); shadow['etc_files'].append('/etc/shadow'); cases.append(shadow)
        state = self.policy(); state['agents']['codex']['state_binds'] = ['/var/lib/secret']; cases.append(state)
        outside = self.policy(); outside['agents']['claude']['path'] = ['/opt/elsewhere']; cases.append(outside)
        role = self.policy(); role['agents']['codex']['role'] = 'review'; cases.append(role)
        host = self.policy(hosts=('chatgpt.com:80',)); cases.append(host)
        relative = self.policy(); relative['system_ro_binds'] = ['usr']; cases.append(relative)
        for value in cases:
            with self.subTest(value=value), self.assertRaises(hs.Refused):
                self.load(value)

    def test_bind_sources_resolved_and_overlaps_refused(self):
        # H03-02 counterexamples: symlinked, missing, writable and overlapping bind sources.
        link = self.dir / 'link'
        link.symlink_to(FAKE)
        writable = self.dir / 'writable'
        writable.mkdir(mode=0o777)
        writable.chmod(0o777)
        cases = []
        symlinked = self.policy(); symlinked['agents']['codex']['ro_binds'] = [str(link)]
        symlinked['agents']['codex']['path'] = [str(link)]
        symlinked['agents']['codex']['executable'] = str(link / 'fake_codex.py'); cases.append(symlinked)
        missing = self.policy(); missing['system_ro_binds'] = ['/usr', '/nonexistent-hybrid']; cases.append(missing)
        open_dir = self.policy(); open_dir['system_ro_binds'] = ['/usr', str(writable)]; cases.append(open_dir)
        nested = self.policy(); nested['system_ro_binds'] = ['/usr', '/usr/lib']; cases.append(nested)
        shadowing = self.policy(); shadowing['agents']['codex']['ro_binds'] = [str(FAKE), '/usr/share']
        cases.append(shadowing)
        reserved = self.policy(); reserved['system_ro_binds'] = ['/usr', '/run']; cases.append(reserved)
        etc_overlap = self.policy(); etc_overlap['etc_files'].append('/etc/ssl/certs'); cases.append(etc_overlap)
        for value in cases:
            with self.subTest(value=value), self.assertRaises(hs.Refused):
                self.load(value)
        policy = self.load(self.policy())
        for workspace in (FAKE, FAKE / 'sub', Path('/usr/share'), hs.HERE):
            with self.subTest(workspace=workspace), self.assertRaises(hs.Refused):
                hs.validate_binds(policy, 'implement', workspace)
        self.assertTrue(hs.validate_binds(policy, 'implement', self.dir / 'workspace'))

    def test_group_writable_policy_or_parent_refused(self):
        self.path.write_text(json.dumps(self.policy()))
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


class SubscriptionState(unittest.TestCase):
    """H03-01: dedicated, login-only state; never the ordinary CLI homes; no API-key configuration."""

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.auth = make_auth(self.root)

    def write(self, name, file, value, mode=0o600):
        path = Path(self.auth[name]) / file
        path.write_text(value if isinstance(value, str) else json.dumps(value))
        path.chmod(mode)

    def test_synthetic_subscription_state_accepted(self):
        self.assertTrue(hs.check_subscription_state('codex', self.auth['codex']))
        self.assertTrue(hs.check_subscription_state('claude', self.auth['claude']))
        self.write('claude', '.claude.json', {'customApiKeyResponses': {'approved': [], 'rejected': []},
                                              'oauthAccount': {'emailAddress': ''}})
        self.assertTrue(hs.check_subscription_state('claude', self.auth['claude']))

    def test_api_key_or_provider_configuration_refused(self):
        cases = [('codex', 'auth.json', {'auth_mode': 'chatgpt', 'OPENAI_API_KEY': 'value', 'tokens': {'a': 'b'}}),
                 ('codex', 'auth.json', {'auth_mode': 'apikey', 'tokens': {'a': 'b'}}),
                 ('codex', 'auth.json', {'OPENAI_API_KEY': None}),
                 ('codex', 'config.toml', 'model_provider = "openai"\n'),
                 ('codex', 'config.toml', '[model_providers.x]\nbase_url = "https://example.invalid"\n'),
                 ('claude', '.credentials.json', {'primaryApiKey': 'value'}),
                 ('claude', '.claude.json', {'primaryApiKey': 'value'}),
                 ('claude', '.claude.json', {'customApiKeyResponses': {'approved': ['suffix']}}),
                 ('claude', 'settings.json', {'apiKeyHelper': '/bin/echo'}),
                 ('claude', 'settings.json', {'env': {'ANTHROPIC_BASE_URL': 'https://example.invalid'}})]
        for name, file, value in cases:
            original = {path.name: path.read_bytes() for path in Path(self.auth[name]).iterdir()}
            self.write(name, file, value)
            with self.subTest(name=name, file=file), self.assertRaises(hs.Refused):
                hs.check_subscription_state(name, self.auth[name])
            for path in Path(self.auth[name]).iterdir():
                if path.name not in original:
                    path.unlink()
            for file_name, data in original.items():
                (Path(self.auth[name]) / file_name).write_bytes(data)

    def test_readable_state_file_refused(self):
        (Path(self.auth['codex']) / 'auth.json').chmod(0o644)
        with self.assertRaises(hs.Refused):
            hs.check_subscription_state('codex', self.auth['codex'])

    def test_ordinary_cli_homes_and_unmarked_directories_refused(self):
        home = self.root / 'home'
        for name in ('.codex', '.claude', '.config/x'):
            (home / name).mkdir(parents=True, mode=0o700)
            (home / name / hs.AUTH_MARKER).write_text('x')
        with mock.patch.object(hs.Path, 'home', return_value=home):
            for directory in (home / '.codex', home / '.claude', home / '.config' / 'x', home):
                with self.subTest(directory=directory), self.assertRaises(hs.Refused):
                    hs.auth_directory(str(directory), 'codex')
        unmarked = self.root / 'unmarked'
        unmarked.mkdir(mode=0o700)
        shared = self.root / 'shared'
        shared.mkdir(mode=0o750)
        (shared / hs.AUTH_MARKER).write_text('x')
        for directory in (unmarked, shared):
            with self.subTest(directory=directory), self.assertRaises(hs.Refused):
                hs.auth_directory(str(directory), 'codex')

    def test_same_auth_directory_for_both_agents_refused(self):
        policy = policy_for(dict(self.auth, claude=self.auth['codex']))
        path = self.root / 'policy.json'
        path.write_text(json.dumps(policy))
        path.chmod(0o644)
        with self.assertRaises(hs.Refused):
            hs.load_policy(path)

    def test_profile_mounts_only_dedicated_state_and_forces_subscription_login(self):
        policy = policy_for(self.auth)
        workspace = self.root / 'w'
        workspace.mkdir(mode=0o700)
        for role, name, variable in (('implement', 'codex', 'CODEX_HOME'), ('review', 'claude', 'CLAUDE_CONFIG_DIR')):
            argv = hs.agent_argv(policy, role, workspace, 9, self.root / 'deny', self.root / 'sock', ['x'])
            self.assertIn(['--bind', self.auth[name], f'{hs.AUTH_INSIDE}/{name}'],
                          [argv[i:i + 3] for i in range(len(argv))])
            self.assertIn(['--setenv', variable, f'{hs.AUTH_INSIDE}/{name}'],
                          [argv[i:i + 3] for i in range(len(argv))])
            self.assertIn(['--setenv', 'HOME', hs.HOME_INSIDE], [argv[i:i + 3] for i in range(len(argv))])
            other = 'claude' if name == 'codex' else 'codex'
            self.assertNotIn(self.auth[other], argv)
            self.assertFalse(any(str(Path.home()) == item or item.startswith(str(Path.home() / '.codex')) or
                                 item.startswith(str(Path.home() / '.claude')) for item in argv))
            self.assertIn('--clearenv', argv)
        self.assertIn('forced_login_method="chatgpt"', hs.CODEX_EXEC)
        self.assertIn('{"forceLoginMethod":"claudeai"}', hs.CLAUDE_REVIEW)
        self.assertIn(hs.AUTH_DENY, hs.CLAUDE_REVIEW)
        review = hs.agent_argv(policy, 'review', workspace, 9, self.root / 'deny', self.root / 'sock', ['x'])
        implement = hs.agent_argv(policy, 'implement', workspace, 9, self.root / 'deny', self.root / 'sock', ['x'])
        self.assertIn('--disable-userns', review)
        self.assertNotIn('--disable-userns', implement)   # Codex's own bubblewrap needs a nested namespace

    def test_state_changed_to_api_key_during_run_fails(self):
        def tamper(*args, **kwargs):
            self.write('codex', 'auth.json', {'auth_mode': 'apikey', 'OPENAI_API_KEY': 'value'})
            return 0, True, False
        with mock.patch.object(al, 'sandbox', side_effect=tamper):
            code = al.run_cli(policy_for(self.auth), 'implement', self.root, 5, ['--', 'codex', '--version'])
        self.assertEqual(code, hs.EXIT_AUTH)
        with mock.patch.object(al, 'sandbox') as sandbox, self.assertRaises(hs.Refused):
            al.run_cli(policy_for(self.auth), 'implement', self.root, 5, ['--', 'codex', '--version'])
        sandbox.assert_not_called()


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

    def test_widened_tools_model_sandbox_or_login_refused_before_sandbox(self):
        widened = [list(hs.CLAUDE_REVIEW), list(hs.CODEX_EXEC), list(hs.CLAUDE_REVIEW), list(hs.CODEX_EXEC),
                   list(hs.CLAUDE_REVIEW)]
        widened[0][widened[0].index('Read,Glob,Grep')] = 'Read,Glob,Grep,Bash'
        widened[1][widened[1].index('workspace-write')] = 'danger-full-access'
        widened[2][widened[2].index('sonnet')] = 'opus'
        widened[3][widened[3].index('forced_login_method="chatgpt"')] = 'forced_login_method="api"'
        widened[4][widened[4].index('{"forceLoginMethod":"claudeai"}')] = '{"apiKeyHelper":"/bin/echo"}'
        names = ['claude', 'codex', 'claude', 'codex', 'claude']
        roles = ['review', 'implement', 'review', 'implement', 'review']
        auth = make_auth(self.enterContext(tempfile.TemporaryDirectory()))
        with mock.patch.object(al, 'sandbox') as sandbox:
            for role, name, args in zip(roles, names, widened):
                with self.subTest(args=args), self.assertRaises(hs.Refused):
                    al.run_cli(policy_for(auth), role, Path('/w'), 5, ['--', name, *args])
            with self.assertRaises(hs.Refused):  # role/CLI swap
                al.run_cli(policy_for(auth), 'review', Path('/w'), 5, ['--', 'codex', '--version'])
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
        self.assertEqual(value['protocol'], 2)
        self.assertEqual(value['agents']['codex']['ro_binds'], [str(node_root)])
        self.assertEqual(value['agents']['codex']['path'], [str(node_root / 'bin')])
        self.assertEqual(value['agents']['claude']['ro_binds'], [str(claude)])
        self.assertEqual(value['agents']['claude']['path'], [])
        for name in ('codex', 'claude'):
            self.assertEqual(value['agents'][name]['auth_dir'], str(home / make_policy.AUTH_ROOT / name))
            self.assertNotIn('state_binds', value['agents'][name])
        self.assertNotIn('api.openai.com', value['agents']['codex']['hosts'])
        self.assertNotIn('/etc/shadow', value['etc_files'])
        created = make_policy.init_auth(home)
        for name, directory in zip(('codex', 'claude'), created):
            self.assertEqual(Path(directory).stat().st_mode & 0o777, 0o700)
            self.assertEqual(sorted(p.name for p in Path(directory).iterdir()), [make_policy.MARKER])
            self.assertEqual(make_policy.MARKER, hs.AUTH_MARKER)
        with self.assertRaises(FileExistsError):
            make_policy.init_auth(home)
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
        self.assertEqual(decide(b'CONNECT chatgpt.com:443 HTTP/1.1\r\nHost: chatgpt.com:443\r\n'), 'chatgpt.com')
        self.assertEqual(decide(b'CONNECT ChatGPT.com:443 HTTP/1.1\r\n'), 'chatgpt.com')
        for header in (b'CONNECT chatgpt.com:80 HTTP/1.1\r\n', b'CONNECT chatgpt.com.evil.org:443 HTTP/1.1\r\n',
                       b'CONNECT evil.org:443 HTTP/1.1\r\n', b'GET http://chatgpt.com/ HTTP/1.1\r\n',
                       b'CONNECT 192.0.2.1:443 HTTP/1.1\r\n', b'CONNECT chatgpt.com:443 HTTP/2\r\n'):
            with self.subTest(header=header):
                self.assertIsNone(decide(header))

    def test_malformed_requests_previously_accepted_are_refused(self):
        # H03-10 counterexamples: the earlier pattern ended in `.*` with DOTALL, so
        # any trailing bytes after a valid request line were accepted.
        legacy = __import__('re').compile(rb'CONNECT ([A-Za-z0-9.-]{1,253}):([0-9]{1,5}) HTTP/1\.[01]\r\n.*',
                                          flags=__import__('re').DOTALL)
        malformed = [b'CONNECT chatgpt.com:443 HTTP/1.1\r\nCONNECT evil.org:443 HTTP/1.1\r\n',
                     b'CONNECT chatgpt.com:443 HTTP/1.1\r\nHost: evil.org\r\n',
                     b'CONNECT chatgpt.com:443 HTTP/1.1\r\n folded: continuation\r\n',
                     b'CONNECT chatgpt.com:443 HTTP/1.1\r\nno colon here\r\n',
                     b'CONNECT chatgpt.com:443 HTTP/1.1\r\nX: a\x00b\r\n',
                     b'CONNECT chatgpt.com:443 HTTP/1.1\r\n\r\n',
                     b'CONNECT chatgpt.com:0443 HTTP/1.1\r\n',
                     b'CONNECT chatgpt.com:443 HTTP/1.1\r\n' + b'X: y\r\n' * hs.MAX_HEADER_LINES,
                     b'CONNECT -chatgpt.com:443 HTTP/1.1\r\n']
        for header in malformed:
            with self.subTest(header=header):
                self.assertIsNone(hs.parse_connect(header))
        self.assertTrue(legacy.fullmatch(malformed[0]))


class FilterResources(unittest.TestCase):
    """H03-10: bounded concurrency, idle time, bytes and verified teardown. Offline socketpair upstreams."""

    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.upstreams = []

    def connector(self, host):
        near, far = socket.socketpair()
        self.upstreams.append(far)
        self.addCleanup(far.close)
        return near

    def start(self, **limits):
        gateway = hs.ConnectFilter(self.directory, ['chatgpt.com'], connector=self.connector, **limits)
        self.addCleanup(gateway.close)
        return gateway

    def client(self, request=b'CONNECT chatgpt.com:443 HTTP/1.1\r\n\r\n'):
        client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.addCleanup(client.close)
        client.settimeout(5)
        client.connect(str(self.directory / 's'))
        if request:
            client.sendall(request)
        return client

    @staticmethod
    def status(client):
        return client.recv(200).split(b'\r\n')[0]

    def test_data_before_tunnel_is_refused_not_forwarded(self):
        gateway = self.start()
        client = self.client(b'CONNECT chatgpt.com:443 HTTP/1.1\r\n\r\nPIPELINED')
        self.assertEqual(self.status(client), b'HTTP/1.1 403 Forbidden')
        self.assertEqual(self.upstreams, [])
        self.assertEqual(gateway.counts['allowed'], 0)

    def test_concurrency_bound(self):
        gateway = self.start(max_connections=2)
        held = [self.client(), self.client()]
        for client in held:
            self.assertEqual(self.status(client), b'HTTP/1.1 200 Connection Established')
        extra = self.client(request=b'')
        self.assertEqual(self.status(extra), b'HTTP/1.1 503 Service Unavailable')
        self.assertEqual(gateway.counts['limited'], 1)
        self.assertLessEqual(threading.active_count(), 2 + 2 + 1 + 5)

    def test_idle_tunnel_closed(self):
        self.start(idle_seconds=0.5)
        client = self.client()
        self.assertEqual(self.status(client), b'HTTP/1.1 200 Connection Established')
        started = time.monotonic()
        self.assertEqual(client.recv(10), b'')
        self.assertLess(time.monotonic() - started, 3)

    def test_per_connection_and_total_byte_caps(self):
        for limits in ({'connection_bytes': 1000}, {'total_bytes': 1000}):
            with self.subTest(limits=limits):
                self.upstreams.clear()
                directory = Path(tempfile.mkdtemp(dir=self.directory))
                gateway = hs.ConnectFilter(directory, ['chatgpt.com'], connector=self.connector, **limits)
                self.addCleanup(gateway.close)
                client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                self.addCleanup(client.close)
                client.settimeout(5)
                client.connect(str(directory / 's'))
                client.sendall(b'CONNECT chatgpt.com:443 HTTP/1.1\r\n\r\n')
                self.assertEqual(self.status(client), b'HTTP/1.1 200 Connection Established')
                for _ in range(4):
                    try:
                        client.sendall(b'x' * 600)
                        time.sleep(0.1)
                    except OSError:
                        break
                self.assertEqual(client.recv(10), b'')
                upstream = self.upstreams[0]
                upstream.settimeout(2)
                received = b''
                while True:
                    data = upstream.recv(65536)
                    if not data:
                        break
                    received += data
                self.assertLessEqual(len(received), 1000)

    def test_close_severs_tunnels_and_joins_every_thread(self):
        gateway = self.start()
        clients = [self.client() for _ in range(3)]
        for client in clients:
            self.assertEqual(self.status(client), b'HTTP/1.1 200 Connection Established')
        self.assertTrue(gateway.close())
        for client in clients:
            self.assertEqual(client.recv(10), b'')
        self.assertEqual(gateway.threads, set())
        self.assertFalse(gateway.thread.is_alive())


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


def unittest_test(test_id='contract', modules=('t',), expected=1, program='python3'):
    return {'id': test_id, 'program': program, 'modules': list(modules), 'expected_cases': expected}


class VerifyValidation(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.snapshot, self.binding = make_snapshot(self.root, {'t.py': ''})
        self.policy = policy_for(make_auth(self.root))
        self.request = {'protocol': 1, 'operation': 'verify', 'binding': self.binding, 'tests': [unittest_test()]}

    def test_valid_request_maps_owner_program(self):
        binding, plans = tl.validate_verify(self.request, self.snapshot, self.policy)
        self.assertEqual(binding, self.binding)
        self.assertEqual(plans, [('contract', '/usr/bin/python3', ['t'], 1)])

    def test_binding_diff_program_and_counts_fail_closed(self):
        cases = [dict(self.request, binding=dict(self.binding, commit='4' * 40)),
                 dict(self.request, tests=[unittest_test(program='bash')]),
                 dict(self.request, tests=[{'id': 'x', 'argv': ['python3', '-B', 't.py']}]),
                 dict(self.request, tests=[unittest_test(expected=0)]),
                 dict(self.request, tests=[unittest_test(expected=True)]),
                 dict(self.request, tests=[unittest_test(modules=('-O',))]),
                 dict(self.request, tests=[unittest_test(modules=('t', 't'))]),
                 dict(self.request, tests=[unittest_test(modules=())]),
                 dict(self.request, tests=[unittest_test(), unittest_test()]),
                 dict(self.request, extra=1)]
        for request in cases:
            with self.subTest(request=request), self.assertRaises(hs.Refused):
                tl.validate_verify(request, self.snapshot, self.policy)
        (self.snapshot / 'changes.diff').write_bytes(b'tampered')
        with self.assertRaises(hs.Refused):
            tl.validate_verify(self.request, self.snapshot, self.policy)


class RunnerReport(unittest.TestCase):
    """H03-05: completion is the runner's nonce-bound report of exactly the declared cases."""
    NONCE = 'a' * 48

    def report(self, passes=('t.A.test_one', 't.A.test_two'), planned=2, nonce=NONCE, **end):
        lines = [{'nonce': nonce, 'event': 'start', 'planned': planned}]
        lines += [{'nonce': nonce, 'event': 'pass', 'test': test} for test in passes]
        counts = {'planned': planned, 'run': len(passes), 'successes': len(passes), 'failures': 0, 'errors': 0,
                  'skipped': 0, 'expected_failures': 0, 'unexpected_successes': 0}
        counts.update(end)
        lines.append({'nonce': nonce, 'event': 'end', **counts})
        return ''.join(json.dumps(line) + '\n' for line in lines).encode()

    def test_complete_report_verified(self):
        self.assertEqual(hs.verify_unittest_report(self.report(), self.NONCE, 2, ['t']), 2)

    def test_incomplete_or_forged_reports_refused(self):
        cases = [(self.report(), 3, ['t']),                                  # fewer cases than declared
                 (self.report(nonce='b' * 48), 2, ['t']),                     # forged without the nonce
                 (self.report(skipped=1), 2, ['t']),
                 (self.report(failures=1), 2, ['t']),
                 (self.report(run=3), 2, ['t']),
                 (self.report(passes=('t.A.test_one', 't.A.test_one')), 2, ['t']),
                 (self.report(passes=('other.A.test', 't.A.test_two')), 2, ['t']),
                 (self.report()[:-40], 2, ['t']),                             # truncated: no end record
                 (b'', 2, ['t']), (b'\xff', 2, ['t']),
                 (self.report().replace(b'"start"', b'"start", "extra": 1'), 2, ['t'])]
        for raw, expected, names in cases:
            with self.subTest(raw=raw[:60], expected=expected):
                self.assertIsNone(hs.verify_unittest_report(raw, self.NONCE, expected, names))


class Teardown(unittest.TestCase):
    """H03-03: inspection unavailable or incomplete fails closed."""

    def test_unreadable_process_table_is_unverifiable(self):
        with mock.patch.object(hs.os, 'listdir', side_effect=PermissionError), self.assertRaises(hs.Unverifiable):
            hs.namespace_members(1)

    def test_unreadable_namespace_of_nested_owner_process_is_unverifiable(self):
        with mock.patch.object(hs.os, 'listdir', return_value=['4242']), \
                mock.patch.object(hs, '_namespace_chain', side_effect=PermissionError), \
                mock.patch.object(hs, '_status_fields', return_value=({os.getuid()}, ['4242', '7'])):
            with self.assertRaises(hs.Unverifiable):
                hs.namespace_members(1)
        with mock.patch.object(hs.os, 'listdir', return_value=['4242']), \
                mock.patch.object(hs, '_namespace_chain', side_effect=PermissionError):
            for fields in (({os.getuid()}, ['4242']), ({0}, ['4242', '7'])):
                with self.subTest(fields=fields), mock.patch.object(hs, '_status_fields', return_value=fields):
                    self.assertEqual(hs.namespace_members(1), [])
            with mock.patch.object(hs, '_status_fields', return_value=(None, None)), \
                    self.assertRaises(hs.Unverifiable):
                hs.namespace_members(1)

    def test_inspection_errors_report_unavailable(self):
        with mock.patch.object(hs, '_namespace_chain', side_effect=hs.Unverifiable):
            self.assertFalse(hs.inspection_available(1, 2))
        with mock.patch.object(hs, '_namespace_chain', return_value=None):
            self.assertFalse(hs.inspection_available(1, 2))



class Installed:
    """A scratch installation equivalent to the owner's, with the fake CLIs and synthetic auth state."""

    def __init__(self, case, hosts=('chatgpt.com',)):
        self.root = Path(case.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.libexec = self.root / 'libexec'
        self.libexec.mkdir(mode=0o755)
        for name in ('hybrid_sandbox.py', 'agent_launcher.py', 'test_launcher.py'):
            shutil.copy2(LAUNCHERS / name, self.libexec / name)
        self.auth = make_auth(self.root)
        (self.libexec / 'policy.json').write_text(json.dumps(policy_for(self.auth, hosts)))
        (self.libexec / 'policy.json').chmod(0o644)
        self.runs = self.root / 'runs'
        self.runs.mkdir(mode=0o700)
        self.bindings = {kind: self.binding(kind) for kind in ('agent', 'test')}

    def binding(self, kind):
        result = subprocess.run([str(self.libexec / (kind + '_launcher.py')), 'binding'], text=True,
                                capture_output=True, timeout=120, env=self.environment(None))
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)

    @staticmethod
    def environment(binding, **extra):
        env = {'PATH': '/usr/bin:/bin', 'HOME': str(Path.home()), **extra}
        if binding:
            env[hs.FINGERPRINT_ENV] = binding['fingerprint_sha256']
        return env

    def agent(self, *argv, stdin='', timeout=60, **extra):
        return subprocess.run([str(self.libexec / 'agent_launcher.py'), *argv], input=stdin, text=True,
                              capture_output=True, timeout=timeout,
                              env=self.environment(self.bindings['agent'], **extra))

    def test(self, *argv, stdin='', timeout=60):
        return subprocess.run([str(self.libexec / 'test_launcher.py'), *argv], input=stdin, text=True,
                              capture_output=True, timeout=timeout, env=self.environment(self.bindings['test']))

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
                hs.agent_argv(policy_for(self.install.auth), 'implement', workspace, status_w, deny, sockets,
                              ['/usr/bin/python3', '-c', script]),
                status_r, time.monotonic() + 20, stdin=subprocess.DEVNULL, stdout=output)
            output.seek(0)
            line = output.read().decode().strip()
        self.assertEqual((code, verified, timed_out), (0, True, False))
        self.assertEqual(line, 'HTTP/1.1 403 Forbidden')
        self.assertEqual(gateway.counts, {'allowed': 0, 'refused': 1, 'limited': 0})

    def run_tests(self, sources, tests, seconds='60'):
        snapshot, binding = make_snapshot(self.install.runs, sources)
        request = {'protocol': 1, 'operation': 'verify', 'binding': binding, 'tests': tests}
        return snapshot, binding, self.install.test(str(snapshot), seconds, stdin=json.dumps(request), timeout=90)

    def test_verify_requires_runner_verified_complete_cases(self):
        marker = 'hybrid-orphan-%d' % os.getpid()
        case = 'import unittest\nclass T(unittest.TestCase):\n'
        sources = {
            'test_ok.py': case + '    def test_one(self):\n        self.assertEqual(1, 1)\n'
                          '    def test_assert_enabled(self):\n        with self.assertRaises(AssertionError):\n'
                          '            assert False\n',
            'test_fail.py': case + '    def test_one(self):\n        self.fail("x")\n',
            # H03-05 counterexamples: each exits 0 without the declared assertions passing.
            'test_exit_zero.py': 'import os\nos._exit(0)\n',
            'test_skip.py': case + '    def test_one(self):\n        pass\n'
                            '    @unittest.skip("x")\n    def test_two(self):\n        pass\n',
            'test_fewer.py': case + '    def test_one(self):\n        pass\n',
            'test_forge.py': ('import json, os, sys\nfd = int(sys.argv[sys.argv.index("--") + 1])\n'
                              'os.write(fd, json.dumps({"nonce": "0" * 48, "event": "end"}).encode() + b"\\n")\n'
                              'os._exit(0)\n'),
            'test_escape.py': case + ('    def test_boundary(self):\n'
                                      '        import socket\n        from pathlib import Path\n'
                                      '        with self.assertRaises(OSError):\n'
                                      '            socket.create_connection(("192.0.2.1", 443), timeout=1)\n'
                                      '        with self.assertRaises(OSError):\n'
                                      '            Path("/candidate/x").write_text("x")\n'
                                      '        Path("scratch-only").write_text("x")\n'),
            'test_orphan.py': case + ('    def test_spawn(self):\n        import subprocess\n'
                                      '        subprocess.Popen(["/usr/bin/python3", "-c", "import time; time.sleep(120)",'
                                      ' "%s"], start_new_session=True)\n' % marker),
        }
        expected = {'test_ok': 2, 'test_fail': 1, 'test_exit_zero': 1, 'test_skip': 2, 'test_fewer': 2,
                    'test_forge': 1, 'test_escape': 1, 'test_orphan': 1}
        tests = [unittest_test(name.replace('_', '-'), (name,), count) for name, count in expected.items()]
        snapshot, binding, result = self.run_tests(sources, tests)
        self.assertEqual(result.returncode, 0, result.stderr)
        receipt = json.loads(result.stdout)
        self.assertEqual(receipt['binding'], binding)
        self.assertTrue(receipt['cleanup_verified'])
        outcome = {r['id']: (r['exit_code'] == 0, r['complete'], r['verified_cases']) for r in receipt['results']}
        self.assertEqual(outcome, {
            'test-ok': (True, True, 2), 'test-fail': (False, False, 0), 'test-exit-zero': (True, False, 0),
            'test-skip': (False, False, 0), 'test-fewer': (True, False, 0), 'test-forge': (True, False, 0),
            'test-escape': (True, True, 1), 'test-orphan': (True, True, 1)})
        self.assertFalse((snapshot / 'source' / 'scratch-only').exists())
        self.assertTrue(no_process_matching(marker.encode()))
        logs = snapshot.parent / (snapshot.name + '-test-logs')
        self.assertEqual(sorted(p.name for p in logs.iterdir()), sorted(t['id'] + '.log' for t in tests))

    def test_timeout_fails_invocation_and_stops_processes(self):
        marker = 'hybrid-timeout-%d' % os.getpid()
        sources = {'test_slow.py': 'import time\ntime.sleep(60)\n# %s\n' % marker}
        started = time.monotonic()
        _, _, result = self.run_tests(sources, [unittest_test('slow', ('test_slow',), 1)], seconds='3')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, '')
        self.assertLess(time.monotonic() - started, 15)

    def test_changed_dependency_or_missing_fingerprint_refused(self):
        # H03-02: rewriting any bound file (same bytes) changes its ctime and the fingerprint.
        workspace = self.install.workspace('binding')
        policy = self.install.libexec / 'policy.json'
        policy.write_bytes(policy.read_bytes())
        result = self.install.agent('implement', str(workspace), '5', '--', 'codex', '--version')
        self.assertEqual(result.returncode, hs.EXIT_REFUSED)
        self.assertIn('changed', result.stderr)
        fresh = self.install.binding('agent')
        self.assertEqual(fresh['content_sha256'], self.install.bindings['agent']['content_sha256'])
        result = subprocess.run([str(self.install.libexec / 'agent_launcher.py'), 'implement', str(workspace), '5',
                                 '--', 'codex', '--version'], capture_output=True, text=True, timeout=60,
                                env=self.install.environment(None))
        self.assertEqual(result.returncode, hs.EXIT_REFUSED)
        (self.install.libexec / 'hybrid_sandbox.py').write_text(
            (self.install.libexec / 'hybrid_sandbox.py').read_text() + '\n# changed\n')
        self.assertNotEqual(self.install.binding('agent')['content_sha256'],
                            self.install.bindings['agent']['content_sha256'])

    def test_api_key_in_launcher_environment_never_reaches_cli(self):
        workspace = self.install.workspace('env')
        result = self.install.agent('implement', str(workspace), '30', '--', 'codex', *hs.CODEX_EXEC,
                                    stdin='task', OPENAI_API_KEY='synthetic-never-used',
                                    CODEX_API_KEY='synthetic-never-used')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((workspace / 'solution.py').is_file())

    def sandbox_with_marker(self, marker, script):
        """A launcher-like owner process running a sandbox, for abnormal-termination tests."""
        program = ('import os, sys, time\nsys.path.insert(0, %r)\nimport hybrid_sandbox as hs\n'
                   'hs.install_termination_handlers()\n'
                   'policy = hs.load_policy()\nw = %r\nr, s = os.pipe()\n'
                   'argv = hs.agent_argv(policy, "implement", hs.Path(w), s, hs.Path(w) / "deny", hs.Path(w), %r)\n'
                   'try:\n    print(hs.run_sandbox(argv, r, time.monotonic() + 60), flush=True)\n'
                   'except hs.Terminated:\n    print("terminated", flush=True)\n')
        workspace = self.install.workspace('abnormal-' + marker[-6:])
        (workspace / 'deny').write_bytes(b'')
        code = program % (str(self.install.libexec), str(workspace), ['/usr/bin/python3', '-c', script, marker])
        # The marker must appear only in bubblewrap's and the sandbox's command lines.
        launcher = self.install.root / ('launcher-%d.py' % len(marker + script))
        launcher.write_text(code)
        return subprocess.Popen(['/usr/bin/python3', '-I', str(launcher)], stdout=subprocess.PIPE, text=True,
                                start_new_session=True)

    def wait_for(self, marker, present, seconds=10):
        stop = time.monotonic() + seconds
        while time.monotonic() < stop:
            if no_process_matching(marker.encode()) != present:
                return True
            time.sleep(0.1)
        return False

    def test_launcher_sigkill_and_sigterm_leave_no_sandbox_process(self):
        # H03-03 abnormal termination: no orphan survives the owner launcher.
        for sig in (signal.SIGKILL, signal.SIGTERM):
            with self.subTest(signal=sig):
                marker = 'hybrid-abnormal-%d-%d' % (os.getpid(), sig)
                process = self.sandbox_with_marker(marker, 'import subprocess, sys, time\n'
                                                   'subprocess.Popen(["/usr/bin/sleep", "300"], start_new_session=True)\n'
                                                   'time.sleep(300)\n')
                self.assertTrue(self.wait_for(marker, True), 'sandbox did not start')
                time.sleep(0.5)
                self.assertIsNone(process.poll())
                process.send_signal(sig)
                output = process.communicate(timeout=20)[0]
                self.assertTrue(self.wait_for(marker, False), 'sandbox process survived')
                if sig == signal.SIGTERM:
                    self.assertEqual(output.strip(), 'terminated')

    def test_nested_pid_namespace_members_are_found(self):
        # H03-03 counterexample: an exact-inode scan misses processes in nested namespaces.
        marker = 'hybrid-nested-%d' % os.getpid()
        seen = {}
        original = hs.inspection_available

        def inspect(pid, inode):
            seen['inode'] = inode
            return original(pid, inode)

        status_r, status_w = os.pipe()
        workspace = self.install.workspace('nested')
        (workspace / 'deny').write_bytes(b'')
        script = ('import subprocess, sys, time\n'
                  'subprocess.Popen(["/usr/bin/unshare", "--user", "--pid", "--fork", "/usr/bin/python3", "-c",'
                  ' "import time; time.sleep(30)", sys.argv[1]])\ntime.sleep(30)\n')
        argv = hs.agent_argv(policy_for(self.install.auth), 'implement', workspace, status_w, workspace / 'deny',
                             workspace, ['/usr/bin/python3', '-c', script, marker])
        result = {}
        runner = threading.Thread(target=lambda: result.update(value=hs.run_sandbox(
            argv, status_r, time.monotonic() + 6, inspect=inspect)))
        runner.start()
        self.assertTrue(self.wait_for(marker, True))
        time.sleep(1)
        nested = [int(entry) for entry in os.listdir('/proc') if entry.isdigit() and
                  marker.encode() in Path(f'/proc/{entry}/cmdline').read_bytes() and
                  len(hs._status_fields(entry)[1]) > 2]
        members = hs.namespace_members(seen['inode'])
        exact = [pid for pid in members if os.stat(f'/proc/{pid}/ns/pid').st_ino == seen['inode']]
        runner.join()
        self.assertTrue(nested)
        self.assertTrue(set(nested) <= set(members))
        self.assertFalse(set(nested) & set(exact))
        self.assertEqual(result['value'][1:], (True, True))
        self.assertTrue(no_process_matching(marker.encode()))

    def test_unavailable_inspection_kills_sandbox_and_fails_closed(self):
        marker = 'hybrid-uninspectable-%d' % os.getpid()
        status_r, status_w = os.pipe()
        workspace = self.install.workspace('uninspectable')
        (workspace / 'deny').write_bytes(b'')
        argv = hs.agent_argv(policy_for(self.install.auth), 'implement', workspace, status_w, workspace / 'deny',
                             workspace, ['/usr/bin/python3', '-c', 'import time; time.sleep(60)', marker])
        started = time.monotonic()
        result = hs.run_sandbox(argv, status_r, time.monotonic() + 30, inspect=lambda pid, inode: False)
        self.assertEqual(result, (None, False, False))
        self.assertLess(time.monotonic() - started, 10)
        self.assertTrue(self.wait_for(marker, False))

    def test_agent_cli_timeout_returns_124(self):
        workspace = self.install.workspace('timeout')
        slow = FAKE / 'fake_codex.py'
        # The exec shape reads stdin; an open stdin that never closes keeps it waiting.
        process = subprocess.Popen([str(self.install.libexec / 'agent_launcher.py'), 'implement', str(workspace),
                                    '2', '--', 'codex', *hs.CODEX_EXEC], stdin=subprocess.PIPE,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   env=self.install.environment(self.install.bindings['agent']))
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
                   'tests': [unittest_test('contract', ('contract_test',), 4)],
                   'cycles': 2, 'agent_seconds': 60, 'test_seconds': 60, 'review_seconds': 60}
        config = self.install.root / 'package.json'
        config.write_text(json.dumps(package))
        runs = self.install.root / 'coordinator-runs'
        runs.mkdir(mode=0o700)
        result = subprocess.run([sys.executable, '-B', str(REPO / 'tools/hybrid/dincharya_hybrid.py'), 'run',
                                 '--repo', str(repo), '--package', str(config), '--run-root', str(runs),
                                 '--agent-launcher', str(self.install.libexec / 'agent_launcher.py'),
                                 '--test-launcher', str(self.install.libexec / 'test_launcher.py'),
                                 '--agent-binding', self.install.bindings['agent']['content_sha256'],
                                 '--test-binding', self.install.bindings['test']['content_sha256']],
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
