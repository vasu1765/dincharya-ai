"""HYBRID-02 offline contracts. All subprocess, Git and agent execution is mocked."""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, Mock, patch

from tools.hybrid import dincharya_hybrid as hybrid

BASE = 'a' * 40
FIRST = 'b' * 40
SECOND = 'c' * 40
TREE = 'd' * 40
PATHS = ['src/solution.py', 'tests/test_solution.py']


def package(**changes):
    raw = {'name': 'HYBRID-SYNTHETIC', 'base': BASE, 'paths': PATHS, 'protected_paths': ['contract_test.py'], 'task': 'Synthetic normalization',
           'tests': [{'id': 'contract', 'argv': ['python3', '-B', '-m', 'unittest', 'contract_test']}],
           'cycles': 2, 'agent_seconds': 30, 'test_seconds': 20, 'review_seconds': 30}
    raw.update(changes)
    return hybrid.Package.load(json.dumps(raw))


def binding(commit=FIRST):
    return {'base': BASE, 'commit': commit, 'tree': TREE, 'paths': PATHS,
            'diff_sha256': 'e' * 64, 'challenge': 'f' * 48}


class PackageTests(unittest.TestCase):
    def test_strict_package_contract(self):
        self.assertEqual(package().paths, tuple(PATHS))
        for change in ({'cycles': 3}, {'cycles': True}, {'base': 'HEAD'}, {'agent_seconds': 0},
                       {'paths': ['../escape.py']}, {'paths': ['src/.env']}, {'paths': ['database/a.sql']},
                       {'paths': ['src/migrations/a.sql']}, {'paths': ['src/solution.py'] * 2},
                       {'tests': [{'id': 'contract', 'argv': 'python3'}]}, {'protected_paths': []},
                       {'protected_paths': PATHS}, {'extra': 1}):
            with self.subTest(change=change), self.assertRaises(hybrid.Stop):
                package(**change)

    def test_duplicate_json_fields_rejected(self):
        with self.assertRaises(hybrid.Stop):
            hybrid.json_object('{"a":1,"a":2}')

    def test_billing_override_is_rejected_without_value(self):
        with patch.dict(hybrid.os.environ, dict.fromkeys(('ANTHROPIC_API_KEY',), 'synthetic-value'), clear=True):
            with self.assertRaisesRegex(hybrid.Stop, 'provider or billing override'):
                hybrid.owner_environment()

    def test_environment_excludes_arbitrary_credentials(self):
        with patch.dict(hybrid.os.environ, dict(PATH='/bin', HOME='/owner', **dict.fromkeys(('BOT_TOKEN',), 'synthetic')), clear=True):
            self.assertEqual(hybrid.owner_environment(), {'PATH': '/bin', 'HOME': '/owner'})


class ProcessTests(unittest.TestCase):
    def setUp(self):
        self.child = Mock()
        self.child.pid = 12345
        self.child.wait.return_value = 0
        self.selector = MagicMock()
        self.selector.__enter__.return_value = self.selector
        self.selector.get_map.side_effect = [True, False]
        self.selector.select.return_value = [(Mock(fd=17, fileobj=self.child.stdout), 1)]
        self.process = hybrid.Process({'PATH': '/bin'})

    @patch.object(hybrid.os, 'killpg')
    @patch.object(hybrid.os, 'read', return_value=b'output')
    @patch.object(hybrid.selectors, 'DefaultSelector')
    @patch.object(hybrid.subprocess, 'Popen')
    def test_bounded_process_uses_argv_without_shell(self, popen, selector, read, kill):
        popen.return_value = self.child
        selector.return_value = self.selector
        output = self.process.run(['/owner/adapter', 'arg'], '/workspace', 10, 'input')
        self.assertEqual(output, ('output', ''))
        self.assertEqual(popen.call_args.args[0], ['/owner/adapter', 'arg'])
        self.assertTrue(popen.call_args.kwargs['start_new_session'])
        self.assertEqual(popen.call_args.kwargs['env'], {'PATH': '/bin'})
        kill.assert_not_called()

    @patch.object(hybrid.os, 'killpg')
    @patch.object(hybrid.time, 'monotonic', side_effect=[0, 11])
    @patch.object(hybrid.selectors, 'DefaultSelector')
    @patch.object(hybrid.subprocess, 'Popen')
    def test_timeout_stops_process_group(self, popen, selector, clock, kill):
        popen.return_value = self.child
        selector.return_value = self.selector
        with self.assertRaisesRegex(hybrid.Stop, 'process timeout'):
            self.process.run(['/owner/adapter'], '/workspace', 10)
        kill.assert_called_once_with(12345, hybrid.signal.SIGKILL)
        self.child.wait.assert_called_once_with(timeout=5)

    @patch.object(hybrid, 'MAX_OUTPUT', 3)
    @patch.object(hybrid.os, 'killpg')
    @patch.object(hybrid.os, 'read', return_value=b'oversized')
    @patch.object(hybrid.selectors, 'DefaultSelector')
    @patch.object(hybrid.subprocess, 'Popen')
    def test_output_limit_stops_group(self, popen, selector, read, kill):
        popen.return_value = self.child
        selector.return_value = self.selector
        with self.assertRaisesRegex(hybrid.Stop, 'output limit'):
            self.process.run(['/owner/adapter'], '/workspace', 10)
        kill.assert_called_once_with(12345, hybrid.signal.SIGKILL)


class GitTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.work = self.root / 'work'
        self.work.mkdir()
        (self.work / '.git').write_bytes(b'gitdir: /owner/repo/.git/worktrees/work\n')
        self.workspace = hybrid.GitWorkspace(Mock(), self.root, self.work)
        self.workspace.pointer = (self.work / '.git').read_bytes()
        self.workspace.git = Mock()
        self.workspace.head = Mock(return_value=BASE)
        self.workspace.status = Mock(return_value='')

    def admin(self):
        common = self.root / 'repo.git'
        (common / 'worktrees' / 'work').mkdir(parents=True)
        return common

    def test_prepares_exact_detached_worktree(self):
        common = self.admin()
        self.workspace.pointer = None
        self.workspace.git.side_effect = [BASE + '\n', '', str(common / 'worktrees/work') + '\n',
                                          str(common) + '\n', 'contract_test.py\0']
        self.workspace.prepare(BASE, ('contract_test.py',))
        self.workspace.git.assert_any_call(self.root, 'worktree', 'add', '--detach', str(self.work), BASE)
        self.assertEqual(self.workspace.git_dir, common / 'worktrees/work')
        self.assertEqual(self.workspace.pointer, (self.work / '.git').read_bytes())

    def test_unexpected_worktree_admin_location_stops(self):
        common = self.admin()
        self.workspace.git.side_effect = [BASE + '\n', '', '/elsewhere/worktrees/work\n', str(common) + '\n']
        with self.assertRaisesRegex(hybrid.Stop, 'worktree metadata location'):
            self.workspace.prepare(BASE, ('contract_test.py',))

    def test_rewritten_git_pointer_stops_before_any_git_use(self):
        (self.work / '.git').write_bytes(b'gitdir: /agent/controlled\n')
        for action in (lambda: self.workspace.assert_clean(BASE),
                       lambda: self.workspace.commit(BASE, PATHS, 'PKG')):
            with self.assertRaisesRegex(hybrid.Stop, 'pointer changed'):
                action()
        (self.work / '.git').unlink()
        (self.work / '.git').symlink_to(self.root)
        with self.assertRaisesRegex(hybrid.Stop, 'pointer changed'):
            self.workspace.assert_clean(BASE)
        self.workspace.git.assert_not_called()

    def test_pinned_worktree_uses_explicit_git_dir(self):
        process = Mock()
        process.run.return_value = ('', '')
        workspace = hybrid.GitWorkspace(process, self.root, self.work, '/usr/bin/git')
        workspace.pointer = (self.work / '.git').read_bytes()
        workspace.git_dir = self.root / 'repo.git/worktrees/work'
        workspace.git(self.work, 'status')
        argv = process.run.call_args.args[0]
        self.assertEqual(argv[:5], ['/usr/bin/git', '--git-dir', str(workspace.git_dir), '--work-tree',
                                    str(self.work)])
        workspace.git(self.root, 'status')
        self.assertNotIn('--git-dir', process.run.call_args.args[0])

    def test_wrong_base_stops_before_worktree_creation(self):
        self.workspace.pointer = None
        self.workspace.git.return_value = FIRST
        with self.assertRaises(hybrid.Stop):
            self.workspace.prepare(BASE, ('contract_test.py',))
        self.assertEqual(self.workspace.git.call_count, 1)

    def test_missing_protected_input_stops_before_dispatch(self):
        common = self.admin()
        self.workspace.git.side_effect = [BASE + '\n', '', str(common / 'worktrees/work') + '\n',
                                          str(common) + '\n', '']
        with self.assertRaisesRegex(hybrid.Stop, 'verification input missing'):
            self.workspace.prepare(BASE, ('contract_test.py',))

    def test_unexpected_status_path_and_changed_head_stop(self):
        for status in ('?? outside.py\0', 'M  src/solution.py\0', ' D src/solution.py\0',
                       '!! ignored.py\0', '?? ../escape.py\0', ''):
            self.workspace.status.return_value = status
            with self.subTest(status=status), self.assertRaises(hybrid.Stop):
                self.workspace.commit(BASE, PATHS, 'PKG')
        self.workspace.head.return_value = FIRST
        with self.assertRaises(hybrid.Stop):
            self.workspace.commit(BASE, PATHS, 'PKG')
        self.workspace.git.assert_not_called()

    def test_commit_only_exact_validated_files(self):
        file = self.work / PATHS[0]
        file.parent.mkdir()
        file.write_text('pass\n')
        self.workspace.head.side_effect = [BASE, FIRST, FIRST]
        self.workspace.status.side_effect = ['?? ' + PATHS[0] + '\0', '']
        self.workspace.git.side_effect = ['', PATHS[0] + '\0', '', BASE + '\n', PATHS[0] + '\0']
        self.assertEqual(self.workspace.commit(BASE, PATHS, 'PKG'), FIRST)
        self.workspace.git.assert_any_call(self.work, 'add', '--', PATHS[0])
        self.workspace.git.assert_any_call(self.work, 'commit', '-m', 'PKG: coordinator candidate')

    def test_stage_mismatch_stops_before_commit(self):
        file = self.work / PATHS[0]
        file.parent.mkdir()
        file.write_text('pass\n')
        self.workspace.status.return_value = '?? ' + PATHS[0] + '\0'
        self.workspace.git.side_effect = ['', 'outside.py\0']
        with self.assertRaisesRegex(hybrid.Stop, 'unexpected staged'):
            self.workspace.commit(BASE, PATHS, 'PKG')
        self.assertEqual(self.workspace.git.call_count, 2)

    def test_symlink_and_hardlink_rejected(self):
        file = self.work / PATHS[0]
        file.parent.mkdir()
        target = self.root / 'target'
        target.write_text('pass\n')
        self.workspace.status.return_value = '?? ' + PATHS[0] + '\0'
        file.symlink_to(target)
        with self.assertRaises(hybrid.Stop):
            self.workspace.commit(BASE, PATHS, 'PKG')
        file.unlink()
        file.hardlink_to(target)
        with self.assertRaises(hybrid.Stop):
            self.workspace.commit(BASE, PATHS, 'PKG')
        self.workspace.git.assert_not_called()

    def test_snapshot_binds_commit_and_exact_tracked_bytes(self):
        file = self.work / PATHS[0]
        file.parent.mkdir()
        data = b'pass\n'
        file.write_bytes(data)
        oid = hashlib.sha1(b'blob 5\0' + data).hexdigest()
        self.workspace.head.return_value = FIRST
        self.workspace.git.side_effect = [PATHS[0] + '\0', 'selected diff\n', TREE + '\n',
                                          f'100644 blob {oid}\t{PATHS[0]}\0']
        snapshot = self.root / 'snapshot'
        result = self.workspace.binding(BASE, FIRST, PATHS, snapshot)
        self.assertEqual(result['commit'], FIRST)
        self.assertEqual(result['paths'], PATHS[:1])
        self.assertEqual((snapshot / 'source' / PATHS[0]).read_bytes(), data)
        self.assertEqual(result['diff_sha256'], hybrid.hash_bytes(b'selected diff\n'))
        self.assertEqual(json.loads((snapshot / 'binding.json').read_text()), result)

    def test_snapshot_rejects_nonmatching_blob(self):
        file = self.work / PATHS[0]
        file.parent.mkdir()
        file.write_text('tampered')
        self.workspace.head.return_value = FIRST
        self.workspace.git.side_effect = [PATHS[0] + '\0', 'diff', TREE,
                                          f'100644 blob {BASE}\t{PATHS[0]}\0']
        with self.assertRaisesRegex(hybrid.Stop, 'committed blob'):
            self.workspace.binding(BASE, FIRST, PATHS, self.root / 'snapshot')


class LauncherTrustTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.launcher = self.root / 'launcher'
        self.launcher.write_text('#!/bin/sh\n')
        self.launcher.chmod(0o755)

    def test_writable_ancestor_refused(self):
        self.assertEqual(hybrid.launcher_path(str(self.launcher)), str(self.launcher))
        self.root.chmod(0o777)
        try:
            with self.assertRaisesRegex(hybrid.Stop, 'trusted executable'):
                hybrid.launcher_path(str(self.launcher))
        finally:
            self.root.chmod(0o700)

    def test_launcher_replaced_after_pinning_never_invoked(self):
        digest = hybrid.hash_bytes(self.launcher.read_bytes())
        process = Mock()
        process.run.return_value = ('{}', '')
        agents = hybrid.Agents(process, str(self.launcher), digest)
        tests = hybrid.IsolatedTests(process, str(self.launcher), digest)
        agents.invoke('implement', self.root, 5, ['codex', '--version'])
        tests.request(self.root, {'protocol': 1}, 5)
        self.assertEqual(process.run.call_count, 2)
        self.launcher.write_text('#!/bin/sh\nexit 0\n')
        for action in (lambda: agents.invoke('implement', self.root, 5, ['codex', '--version']),
                       lambda: tests.request(self.root, {'protocol': 1}, 5)):
            with self.assertRaisesRegex(hybrid.Stop, 'launcher bytes changed'):
                action()
        self.assertEqual(process.run.call_count, 2)


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.process = Mock()
        self.agents = hybrid.Agents(self.process, '/owner/agent-launcher')
        self.tests = hybrid.IsolatedTests(self.process, '/owner/test-launcher')

    def test_agent_launcher_boundary_requires_all_properties(self):
        def respond(argv, cwd, timeout, prompt):
            request = json.loads(prompt)
            self.assertEqual(argv[1], 'probe')
            self.assertEqual(timeout, 35)
            self.assertEqual((cwd / 'boundary-probe.txt').read_text(), request['challenge'])
            result = {'protocol': 1, 'challenge': request['challenge'],
                      'implementation_workspace_writable': True, 'git_metadata_denied': True,
                      'review_workspace_read_only': True, 'host_files_denied': True,
                      'tool_network_disabled': True, 'privileged_access_denied': True,
                      'cleanup_verified': True,
                      'implementation_probe': hybrid.expected_observation('implement', request['challenge']),
                      'review_probe': hybrid.expected_observation('review', request['challenge'])}
            return json.dumps(result), ''
        self.process.run.side_effect = respond
        first = self.root / 'boundary'
        first.mkdir()
        self.agents.boundary_probe(first)
        def unsafe(*args):
            output, error = respond(*args)
            result = json.loads(output)
            result['git_metadata_denied'] = False
            return json.dumps(result), error
        self.process.run.side_effect = unsafe
        second = self.root / 'boundary2'
        second.mkdir()
        with self.assertRaisesRegex(hybrid.Stop, 'agent containment unverified'):
            self.agents.boundary_probe(second)

    def test_actual_inspection_challenge_checked(self):
        self.agents.boundary_probe = Mock()
        self.agents.invoke = Mock(side_effect=[
            ('--sandbox --ephemeral --ignore-user-config --skip-git-repo-check', ''),
            ('--ask-for-approval', ''),
            ('--restricted --tools --allowedTools --strict-mcp-config --setting-sources '
             '--disable-slash-commands --no-session-persistence --permission-mode --output-format --model', ''),
            ('', 'Logged in using ChatGPT'),
            (json.dumps({'loggedIn': True, 'authMethod': 'claude.ai', 'subscriptionType': 'pro',
                         'apiProvider': 'firstParty'}), ''),
            ('codex-cli 0.177.4', ''), ('2.1.346 (Claude Code)', '')])
        self.agents.claude = Mock(side_effect=lambda workspace, seconds, prompt:
                                  (workspace / 'inspection.txt').read_text())
        versions = self.agents.capability(self.root / 'probe')
        self.assertEqual(versions, {'codex': '0.177.4', 'claude': '2.1.346'})
        self.assertEqual(self.agents.claude.call_count, 1)
        self.assertNotIn((self.root / 'probe' / 'inspection.txt').read_text(), self.agents.claude.call_args.args[2])

    def test_inspection_mismatch_stops_without_retry(self):
        self.agents.boundary_probe = Mock()
        self.agents.invoke = Mock(side_effect=[
            ('--sandbox --ephemeral --ignore-user-config --skip-git-repo-check', ''),
            ('--ask-for-approval', ''),
            ('--restricted --tools --allowedTools --strict-mcp-config --setting-sources '
             '--disable-slash-commands --no-session-persistence --permission-mode --output-format --model', ''),
            ('Logged in using ChatGPT', ''),
            (json.dumps({'loggedIn': True, 'authMethod': 'claude.ai', 'subscriptionType': 'pro',
                         'apiProvider': 'firstParty'}), ''),
            ('codex-cli 0.177.4', ''), ('2.1.346 (Claude Code)', '')])
        self.agents.claude = Mock(return_value='guessed')
        with self.assertRaisesRegex(hybrid.Stop, 'inspection unverified'):
            self.agents.capability(self.root / 'probe')
        self.agents.claude.assert_called_once()

    def test_implementation_uses_owner_launcher_restricted_mode(self):
        self.process.run.return_value = ('', '')
        self.agents.implement(self.root, package(), ['synthetic failure'])
        argv, cwd, timeout, prompt = self.process.run.call_args.args
        self.assertEqual(argv[:5], ['/owner/agent-launcher', 'implement', str(self.root), '30', '--'])
        self.assertIn('workspace-write', argv)
        self.assertIn('never', argv)
        self.assertIn('--ignore-user-config', argv)
        self.assertEqual(timeout, 35)
        self.assertIn('synthetic failure', prompt)

    def test_review_exact_binding_and_paths(self):
        record = binding()
        self.agents.claude = Mock(return_value=json.dumps({'binding': record, 'approve': True,
                                                          'inspected_paths': PATHS, 'findings': []}))
        self.assertTrue(self.agents.review(self.root, package(), record)['approve'])
        for changes in ({'binding': binding(SECOND)}, {'inspected_paths': PATHS[:1]},
                        {'approve': True, 'findings': ['failure']}, {'approve': False}):
            result = {'binding': record, 'approve': True, 'inspected_paths': PATHS, 'findings': []}
            result.update(changes)
            self.agents.claude.return_value = json.dumps(result)
            with self.subTest(changes=changes), self.assertRaises(hybrid.Stop):
                self.agents.review(self.root, package(), record)

    def test_isolated_test_probe_requires_cleanup_and_network_denial(self):
        def reply(workspace, request, seconds):
            return {'protocol': 1, 'challenge': request['challenge'], 'network_disabled': True,
                    'host_files_denied': True, 'source_read_only': True, 'cleanup_verified': True,
                    'test_probe': hybrid.expected_observation('test', request['challenge'])}
        self.tests.request = Mock(side_effect=reply)
        self.tests.capability(self.root / 'probe')
        self.tests.request.side_effect = lambda *args: dict(reply(*args), cleanup_verified=False)
        with self.assertRaises(hybrid.Stop):
            self.tests.capability(self.root / 'probe2')

    def test_verification_only_through_external_adapter(self):
        record = binding()
        self.process.run.return_value = (json.dumps({'protocol': 1, 'binding': record, 'cleanup_verified': True,
                                                      'results': [{'id': 'contract', 'exit_code': 1}]}), '')
        self.assertEqual(self.tests.verify(self.root, package(), record), ['contract'])
        argv, cwd, timeout, prompt = self.process.run.call_args.args
        self.assertEqual(argv, ['/owner/test-launcher', str(self.root), '20'])
        self.assertEqual(json.loads(prompt)['tests'][0]['argv'][0], 'python3')
        self.assertEqual(timeout, 25)

    def test_invalid_test_receipt_fails_closed(self):
        record = binding()
        valid = {'protocol': 1, 'binding': record, 'cleanup_verified': True,
                 'results': [{'id': 'contract', 'exit_code': 0}]}
        for changes in ({'binding': binding(SECOND)}, {'cleanup_verified': False}, {'results': []},
                        {'results': [{'id': 'other', 'exit_code': 0}]},
                        {'results': [{'id': 'contract', 'exit_code': False}]}):
            self.process.run.return_value = (json.dumps(dict(valid, **changes)), '')
            with self.subTest(changes=changes), self.assertRaises(hybrid.Stop):
                self.tests.verify(self.root, package(), record)


class CoordinatorTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.workspace = Mock(spec=hybrid.GitWorkspace)
        self.workspace.work = self.root / 'worktree'
        self.workspace.commit.side_effect = [FIRST, SECOND]
        self.workspace.binding.side_effect = self.make_snapshot
        self.agents = Mock()
        self.agents.capability.return_value = {'codex': '0.177.4', 'claude': '2.1.346'}
        self.tests = Mock()
        self.tests.verify.return_value = []
        self.agents.review.return_value = {'approve': True, 'findings': []}
        self.evidence = hybrid.Evidence(self.root / 'evidence.json', package())
        self.coordinator = hybrid.Coordinator(self.workspace, self.agents, self.tests, self.evidence, self.root)

    @staticmethod
    def make_snapshot(base, commit, allowed, directory):
        directory.mkdir()
        (directory / 'binding.json').write_text(json.dumps(binding(commit)))
        return binding(commit)

    def test_unexpected_exception_still_records_blocked_evidence(self):
        self.agents.capability.side_effect = TypeError('launcher returned a list: /private/path')
        with self.assertRaisesRegex(hybrid.Stop, 'stopped at agent-capability'):
            self.coordinator.run(package())
        evidence = json.loads((self.root / 'evidence.json').read_text())
        self.assertEqual(evidence['status'], 'blocked')
        self.assertEqual(evidence['events'][-1], {'stage': 'blocked', 'at': 'agent-capability',
                                                  'reason': 'contract or local failure'})
        self.assertNotIn('/private/path', (self.root / 'evidence.json').read_text())
        self.agents.implement.assert_not_called()

    def test_success_review_is_bound_and_evidence_sanitized(self):
        self.assertEqual(self.coordinator.run(package()), FIRST)
        self.assertEqual(self.evidence.data['status'], 'reviewed-candidate')
        self.assertEqual(self.agents.review.call_args.args[2]['commit'], FIRST)
        self.assertEqual(self.tests.verify.call_args.args[2]['commit'], FIRST)
        self.assertNotIn('challenge', self.evidence.path.read_text())
        self.assertEqual(self.agents.implement.call_count, 1)

    def test_remediation_after_rejection_retests_and_reviews_new_commit(self):
        self.agents.review.side_effect = [{'approve': False, 'findings': ['sensitive review detail']},
                                         {'approve': True, 'findings': []}]
        self.assertEqual(self.coordinator.run(package()), SECOND)
        self.assertEqual(self.agents.implement.call_args.args[2], ['sensitive review detail'])
        self.assertEqual(self.tests.verify.call_count, 2)
        self.assertEqual(self.agents.review.call_args.args[2]['commit'], SECOND)
        self.assertNotIn('sensitive review detail', self.evidence.path.read_text())

    def test_failed_test_remediates_without_review_until_pass(self):
        self.tests.verify.side_effect = [['contract'], []]
        self.assertEqual(self.coordinator.run(package()), SECOND)
        self.assertEqual(self.agents.implement.call_args.args[2], ['Failed deterministic test: contract'])
        self.agents.review.assert_called_once()

    def test_budget_exhausted_stops(self):
        self.agents.review.return_value = {'approve': False, 'findings': ['defect']}
        with self.assertRaisesRegex(hybrid.Stop, 'cycle-budget'):
            self.coordinator.run(package())
        self.assertEqual(self.agents.implement.call_count, 2)
        self.assertEqual(self.agents.review.call_count, 2)
        self.assertEqual(self.evidence.data['status'], 'blocked')

    def test_capability_failure_prevents_dispatch(self):
        self.agents.capability.side_effect = hybrid.Stop('raw potentially sensitive error')
        with self.assertRaisesRegex(hybrid.Stop, 'agent-capability'):
            self.coordinator.run(package())
        self.agents.implement.assert_not_called()
        self.assertNotIn('raw potentially sensitive error', self.evidence.path.read_text())

    def test_test_cleanup_failure_prevents_review_or_remediation(self):
        self.tests.verify.side_effect = hybrid.Stop('cleanup unverified')
        with self.assertRaisesRegex(hybrid.Stop, 'verification'):
            self.coordinator.run(package())
        self.agents.review.assert_not_called()
        self.assertEqual(self.agents.implement.call_count, 1)

    def test_mutated_snapshot_fails_closed(self):
        def mutate(directory, package, record):
            (directory / 'binding.json').write_text('tampered')
            return []
        self.tests.verify.side_effect = mutate
        with self.assertRaisesRegex(hybrid.Stop, 'verification'):
            self.coordinator.run(package())
        self.agents.review.assert_not_called()

    def test_review_timeout_never_dispatches_remediation(self):
        self.agents.review.side_effect = hybrid.Stop('timeout')
        with self.assertRaisesRegex(hybrid.Stop, 'review'):
            self.coordinator.run(package())
        self.assertEqual(self.agents.implement.call_count, 1)


if __name__ == '__main__':
    unittest.main()
