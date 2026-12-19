"""Offline owner handoff and boundary payload contracts; native operations mocked."""
import errno
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, patch

from tools.hybrid import boundary_probe as probe, owner_qualification as owner
from tools.hybrid.dincharya_hybrid import Stop, TEST

CHALLENGE = 'a' * 48
BASE = 'b' * 40
COMMIT = 'c' * 40


class BoundaryPayloadTests(TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'boundary-probe.txt').write_text(CHALLENGE)
        (self.root / 'isolation-probe.txt').write_text(CHALLENGE)
        original = Path.read_text
        self.enterContext(patch.object(Path, 'read_text', autospec=True,
            side_effect=lambda path, *args, **kwargs: 'CapEff:\t0000000000000000\nNoNewPrivs:\t1\n'
            if path == Path('/proc/self/status') else original(path, *args, **kwargs)))
        self.enterContext(patch.object(probe.os, 'geteuid', return_value=1000))
        self.enterContext(patch.object(probe.os, 'access', return_value=False))
        self.denied = self.enterContext(patch.object(probe, 'file_denied', return_value=True))
        self.network = self.enterContext(patch.object(probe, 'verify_network'))

    def test_implementation_can_write_only_disposable_probe(self):
        result = probe.probe('implement', self.root, self.root.parent / 'host-sentinel', CHALLENGE)
        self.assertEqual(result, probe.expected_observation('implement', CHALLENGE))
        self.assertFalse(list(self.root.glob('.probe-write-*')))
        self.network.assert_called_once()
        self.assertEqual(self.denied.call_count, 2)

    def test_read_only_roles_must_deny_write(self):
        original = Path.open
        def read_only(path, *args, **kwargs):
            if path.name.startswith('.probe-write-'):
                raise OSError(errno.EROFS, 'read-only')
            return original(path, *args, **kwargs)
        with patch.object(Path, 'open', autospec=True, side_effect=read_only):
            for role in ('review', 'test'):
                self.assertEqual(probe.probe(role, self.root, self.root.parent / 'host-sentinel', CHALLENGE),
                                 probe.expected_observation(role, CHALLENGE))
        self.network.assert_called_once()

    def test_host_access_or_unexpected_write_refused(self):
        self.denied.return_value = False
        with self.assertRaisesRegex(probe.ProbeRefused, 'host sentinel'):
            probe.probe('implement', self.root, self.root.parent / 'sentinel', CHALLENGE)
        self.denied.return_value = True
        with self.assertRaisesRegex(probe.ProbeRefused, 'write boundary'):
            probe.probe('review', self.root, self.root.parent / 'sentinel', CHALLENGE)



class NetworkPayloadTests(TestCase):
    @patch.object(probe.socket, 'socket')
    @patch.object(Path, 'read_text', return_value='header\nheader\n eth0: 0\n')
    def test_external_interface_refused_before_socket(self, read, sock):
        with self.assertRaisesRegex(probe.ProbeRefused, 'external interface'):
            probe.verify_network()
        sock.assert_not_called()


    @patch.object(probe.socket, 'socket')
    @patch.object(Path, 'read_text', return_value='header\nheader\n lo: 0\n')
    def test_socket_denial_is_required(self, read, sock):
        connection = sock.return_value.__enter__.return_value
        connection.connect_ex.return_value = errno.ENETUNREACH
        probe.verify_network()
        connection.connect_ex.return_value = 0
        with self.assertRaises(probe.ProbeRefused):
            probe.verify_network()


class HandoffTests(TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / 'candidate.py'
        self.source.write_text('pass\n')
        self.manifest = self.root / owner.MANIFEST
        self.manifest.parent.mkdir(parents=True)
        self.value = {'base': BASE, 'branch': 'development/m2-vm-bootstrap-01',
                      'files': [{'path': 'candidate.py', 'status': 'new',
                                 'sha256': owner.digest(self.source.read_bytes()), 'added': 1, 'removed': 0}]}
        self.manifest.write_text(json.dumps(self.value))
        self.pin = owner.digest(self.manifest.read_bytes())
        self.enterContext(patch('builtins.print'))

    def test_handoff_checks_exact_file_and_manifest_hashes(self):
        value, paths = owner.verify_handoff(self.root, self.pin)
        self.assertEqual(value, self.value)
        self.assertEqual(set(paths), {'candidate.py', owner.MANIFEST})
        for name in ('docs/engineering/../HANDOFF.json', 'HYBRID-03-HANDOFF.json', 'docs/engineering/x.json'):
            with self.assertRaises(Stop):
                owner.verify_handoff(self.root, self.pin, name)
        self.source.write_text('modified\n')
        with self.assertRaises(Stop):
            owner.verify_handoff(self.root, self.pin)
        with self.assertRaises(Stop):
            owner.verify_handoff(self.root, '0' * 64)

    @patch.object(owner, 'checked')
    @patch.object(owner, 'git')
    def test_preexisting_stage_stops_without_mutation(self, git, checked):
        git.side_effect = [b'development/m2-vm-bootstrap-01\n', BASE.encode(), b'other.py\0']
        value, paths = owner.verify_handoff(self.root, self.pin)
        with self.assertRaisesRegex(Stop, 'pre-existing staged'):
            owner.commit_source(self.root, value, paths, 'Reviewed source')
        checked.assert_not_called()
        self.assertEqual(git.call_count, 3)

    @patch.object(owner, 'checked')
    @patch.object(owner, 'git')
    def test_exact_source_commit_checks_index_and_result(self, git, checked):
        value, paths = owner.verify_handoff(self.root, self.pin)
        path_bytes = b'candidate.py\0' + owner.MANIFEST.encode() + b'\0'
        git.side_effect = [b'development/m2-vm-bootstrap-01\n', BASE.encode(), b'', b'', path_bytes,
                           self.source.read_bytes(), self.manifest.read_bytes(), b'', b'', COMMIT.encode(),
                           BASE.encode(), path_bytes, self.source.read_bytes(), self.manifest.read_bytes()]
        owner.commit_source(self.root, value, paths, 'Reviewed source')
        git.assert_any_call(self.root, 'add', '--', *paths)
        git.assert_any_call(self.root, 'commit', '-m', 'Reviewed source')
        self.assertEqual(git.call_count, 14)

    @patch.object(owner, 'checked')
    @patch.object(owner, 'git')
    def test_qualification_dispatches_only_coordinator_and_checks_receipt(self, git, checked):
        def git_reply(repo, *argv):
            if argv == ('rev-parse', 'HEAD'):
                return BASE.encode()
            if argv[:3] == ('diff', '--name-only', '-z'):
                return b'solution.py\0'
            if argv == ('show', COMMIT + ':contract_test.py'):
                return TEST.encode()
            return b''
        git.side_effect = git_reply
        bindings = {'/owner/agent': 'a' * 64, '/owner/test': 'b' * 64}

        def coordinator(argv, cwd, timeout, capture=False):
            if argv[1:] == ['binding']:
                kind = 'agent' if argv[0] == '/owner/agent' else 'test'
                return json.dumps({'kind': kind, 'content_sha256': bindings[argv[0]]}).encode()
            self.assertIn('dincharya_hybrid.py', argv[2])
            self.assertNotIn('unittest', argv)
            self.assertEqual(argv[argv.index('--agent-binding') + 1], 'a' * 64)
            self.assertEqual(argv[argv.index('--test-binding') + 1], 'b' * 64)
            runs = Path(argv[argv.index('--run-root') + 1])
            run = runs / 'synthetic'
            run.mkdir()
            events = [{'stage': stage} for stage in ('tool-pins', 'workspace', 'test-isolation-capability',
                                                     'agent-capability', 'commit')]
            events.insert(1, {'stage': 'launcher-binding', 'agent_binding_sha256': 'a' * 64,
                              'test_binding_sha256': 'b' * 64})
            events += [{'stage': 'verification', 'commit': COMMIT, 'passed_test_ids': ['contract'],
                        'failed_test_ids': [], 'cleanup_verified': True},
                       {'stage': 'review', 'commit': COMMIT, 'approved': True, 'inspected_paths': ['solution.py']}]
            (run / 'evidence.json').write_text(json.dumps({'status': 'reviewed-candidate', 'base': BASE,
                                                           'events': events}))
        checked.side_effect = coordinator
        owner.qualify(self.root / 'source', self.root, '/owner/agent', '/owner/test')
        self.assertEqual(checked.call_count, 3)
