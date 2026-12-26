"""Mocked guest bootstrap tests: no native commands, mounts or databases."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, call, patch

from tools.uat.isolated import timeshift, vm_bootstrap as vm


class JourneyTests(TestCase):
    def setUp(self):
        self.backend = Mock(spec=vm.GuestBackend)
        self.request = {'phase': 'in-horizon'}
        self.migrations = [{'path': 'migration.sql', 'sha256': 'a' * 64}]
        self.report = {'report': 'synthetic'}
        self.backend.inputs.return_value = self.request, self.migrations
        self.backend.init.return_value = '1234567890123456789'
        self.backend.child.return_value = self.report

    def test_readiness_ordered_and_bounded(self):
        vm.ready(self.backend)
        self.assertEqual(self.backend.mock_calls, [call.begin(55), call.boundary(), call.claim_ready(),
                         call.source(), call.runtime(), call.mount(), call.inputs(), call.ready_complete()])

    def test_missing_input_never_marks_ready(self):
        self.backend.inputs.side_effect = vm.BootstrapBlocked('missing input')
        with self.assertRaises(vm.BootstrapBlocked):
            vm.ready(self.backend)
        self.backend.ready_complete.assert_not_called()

    def test_success_reports_only_after_postgres_stopped(self):
        vm.journey(self.backend)
        self.assertEqual(self.backend.mock_calls, [call.begin(280), call.boundary(), call.check_mount(),
                         call.claim_journey(), call.source(), call.inputs(), call.init(),
                         call.record_cluster(self.request, self.backend.init.return_value), call.start(),
                         call.database(self.backend.init.return_value), call.migrate(self.migrations),
                         call.child(self.request, self.backend.init.return_value), call.stop(),
                         call.publish(self.report),
                         call.seal(self.request, self.backend.init.return_value, self.report)])

    def test_consumed_attempt_fails_before_init(self):
        self.backend.claim_journey.side_effect = vm.BootstrapBlocked('consumed')
        with self.assertRaises(vm.BootstrapBlocked):
            vm.journey(self.backend)
        self.backend.init.assert_not_called()

    def test_invalid_frame_or_chain_stops_before_cluster(self):
        self.backend.inputs.side_effect = vm.target.TargetRefused('bad frame or chain')
        with self.assertRaises(vm.target.TargetRefused):
            vm.journey(self.backend)
        self.backend.init.assert_not_called()
        self.backend.publish.assert_not_called()

    def test_pg_start_migration_child_failures_stop_without_report(self):
        for name in ('start', 'database', 'migrate', 'child'):
            with self.subTest(name=name):
                self.setUp()
                getattr(self.backend, name).side_effect = subprocess.TimeoutExpired(name, 1)
                with self.assertRaises(subprocess.TimeoutExpired):
                    vm.journey(self.backend)
                self.backend.stop.assert_called_once()
                self.backend.publish.assert_not_called()
                self.backend.seal.assert_not_called()  # the raised error fails the unit: no SuccessAction poweroff

    def test_stop_failure_prevents_report_publication(self):
        self.backend.stop.side_effect = vm.BootstrapBlocked('unverified cleanup')
        with self.assertRaises(vm.BootstrapBlocked):
            vm.journey(self.backend)
        self.backend.publish.assert_not_called()

    def test_report_failure_does_not_request_successful_poweroff(self):
        self.backend.publish.side_effect = OSError()
        with self.assertRaises(OSError):
            vm.journey(self.backend)
        self.backend.seal.assert_not_called()  # the raised error fails the unit: no SuccessAction poweroff

    def test_success_never_stops_its_own_unit(self):
        """A poweroff requested from inside the running oneshot stops it with SIGTERM (result 'signal'), and
        failure-cleanup would zero the sealed evidence. The unit's SuccessAction powers off after a clean exit."""
        vm.journey(self.backend)
        self.assertNotIn('poweroff', [c[0] for c in self.backend.mock_calls])
        self.assertFalse(hasattr(vm.GuestBackend, 'poweroff'))
        unit = (Path(vm.__file__).parent / 'vm_bootstrap_install/dincharya-uat-journey.service').read_text()
        self.assertIn('\nSuccessAction=poweroff\n', unit)
        self.assertIn('\nOnFailure=poweroff.target\n', unit)
        self.assertIn('\nExecStopPost=', unit)
        self.assertNotIn('RemainAfterExit', unit)
        self.assertNotIn('systemctl', Path(vm.__file__).read_text().split('def journey', 1)[1].split('def main', 1)[0])


class BackendTests(TestCase):
    def test_verify_inventory_rejects_extra_missing_symlink_and_tampered(self):
        with TemporaryDirectory() as directory:
            root = Path(directory) / 'input'
            root.mkdir()
            manifest = Path(directory) / 'manifest.json'
            data = b'public input'
            source = root / 'fixture'
            source.write_bytes(data)
            manifest.write_text(json.dumps({'fixture': sha256(data).hexdigest()}))
            vm.verify_export(root, manifest)
            source.write_bytes(b'changed')
            with self.assertRaises(vm.BootstrapBlocked):
                vm.verify_export(root, manifest)
            source.write_bytes(data)
            extra = root / 'extra'
            extra.write_text('extra')
            with self.assertRaises(vm.BootstrapBlocked):
                vm.verify_export(root, manifest)
            extra.unlink()
            source.unlink()
            with self.assertRaises(vm.BootstrapBlocked):
                vm.verify_export(root, manifest)
            source.symlink_to(manifest)
            with self.assertRaises(vm.BootstrapBlocked):
                vm.verify_export(root, manifest)

    @patch.object(vm.subprocess, 'run')
    def test_command_timeout_never_dispatches(self, execute):
        backend = vm.GuestBackend()
        backend.deadline = 0
        with self.assertRaises(vm.BootstrapBlocked):
            backend.command(['unused'])
        execute.assert_not_called()

    @patch.object(vm.subprocess, 'run')
    def test_postgres_command_uses_fixed_identity_and_bounded_timeout(self, execute):
        execute.return_value.stdout = b't\n'
        backend = vm.GuestBackend()
        account = Mock(pw_uid=114, pw_gid=121)
        with patch.object(vm, 'service_elapsed', return_value=0.0), patch.object(vm.pwd, 'getpwnam', return_value=account):
            backend.begin(60)
            self.assertEqual(backend.command(['/opt/pg17/bin/psql'], postgres=True, limit=10), 't')
        # Direct uid/gid switch with no supplementary groups: no runuser/PAM session (no CAP_AUDIT_WRITE in the unit).
        self.assertEqual(execute.call_args.args[0], ['/opt/pg17/bin/psql'])
        self.assertEqual((execute.call_args.kwargs['user'], execute.call_args.kwargs['group'],
                          execute.call_args.kwargs['extra_groups']), (114, 121, []))
        self.assertLessEqual(execute.call_args.kwargs['timeout'], 10)
        self.assertEqual(execute.call_args.kwargs['env'], vm.ENV)

    def test_migration_changed_bytes_stop_before_psql(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'migration.sql').write_bytes(b'different')
            backend = vm.GuestBackend()
            backend.psql = Mock()
            with patch.object(vm, 'INPUT', root), self.assertRaises(vm.BootstrapBlocked):
                backend.migrate([{'path': 'migration.sql', 'sha256': 'a' * 64}])
            backend.psql.assert_not_called()

    def test_migration_exact_bytes_and_router(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            data = b'SELECT 1;'
            (root / 'migration.sql').write_bytes(data)
            backend = vm.GuestBackend()
            backend.psql = Mock(return_value='t')
            with patch.object(vm, 'INPUT', root), patch.object(vm.environment, 'rehearsal', return_value={'router_sql': lambda: 'router-check'}):
                backend.migrate([{'path': 'migration.sql', 'sha256': sha256(data).hexdigest()}])
            self.assertEqual(backend.psql.mock_calls, [call('-f', '-', data=data), call('-c', 'router-check')])

    def test_real_frame_codec_refuses_malformed_input_offline(self):
        with TemporaryDirectory() as directory:
            evidence = Path(directory) / 'evidence'
            evidence.write_bytes(bytes(timeshift.EVIDENCE_BYTES))
            with self.assertRaises(vm.target.TargetRefused):
                timeshift.read_launch_request(evidence)

    def test_report_flush_failure_invalidates(self):
        backend = vm.GuestBackend()
        backend.invalidate = Mock()
        with patch.object(vm.timeshift, 'record_report', side_effect=OSError()), self.assertRaises(OSError):
            backend.publish({'report': 'synthetic'})
        backend.invalidate.assert_called_once()

    def test_clean_shutdown_requires_control_file_state(self):
        backend = vm.GuestBackend()
        backend.command = Mock(side_effect=['', 'Database cluster state: shut down'])
        with TemporaryDirectory() as directory, patch.object(vm, 'PGDATA', Path(directory)):
            backend.stop()
        backend.command = Mock(side_effect=['', 'Database cluster state: in production'])
        with TemporaryDirectory() as directory, patch.object(vm, 'PGDATA', Path(directory)), self.assertRaises(vm.BootstrapBlocked):
            backend.stop()

    def test_failed_systemd_journey_invalidates_report(self):
        with TemporaryDirectory() as directory:
            marker = Path(directory) / 'consumed'
            marker.touch()
            with patch.object(vm, 'CONSUMED', marker), patch.object(vm, 'GuestBackend') as backend, patch.dict(vm.os.environ, {'SERVICE_RESULT': 'timeout'}):
                self.assertEqual(vm.main(['failure-cleanup']), 0)
                backend.return_value.invalidate.assert_called_once()
            with patch.object(vm, 'CONSUMED', marker), patch.object(vm, 'GuestBackend') as backend, patch.dict(vm.os.environ, {'SERVICE_RESULT': 'success'}):
                self.assertEqual(vm.main(['failure-cleanup']), 0)
                backend.assert_not_called()

    def test_failure_cleanup_does_not_depend_on_boot_boundary(self):
        with TemporaryDirectory() as directory:
            marker = Path(directory) / 'consumed'
            marker.touch()
            with patch.object(vm, 'CONSUMED', marker), patch.dict(vm.os.environ, {'SERVICE_RESULT': 'exit-code'}), \
                    patch.object(vm.GuestBackend, 'boundary', side_effect=vm.BootstrapBlocked('nic appeared')) as boundary, \
                    patch.object(vm.GuestBackend, 'evidence_device') as device, \
                    patch.object(vm.GuestBackend, 'invalidate') as invalidate:
                self.assertEqual(vm.main(['failure-cleanup']), 0)
            boundary.assert_not_called()
            device.assert_called_once()
            invalidate.assert_called_once()

    def test_failure_cleanup_refuses_unidentified_evidence_device(self):
        with TemporaryDirectory() as directory:
            marker = Path(directory) / 'consumed'
            marker.touch()
            with patch.object(vm, 'CONSUMED', marker), patch.dict(vm.os.environ, {'SERVICE_RESULT': 'timeout'}), \
                    patch.object(vm.GuestBackend, 'evidence_device', side_effect=vm.BootstrapBlocked('device')), \
                    patch.object(vm.GuestBackend, 'invalidate') as invalidate:
                self.assertEqual(vm.main(['failure-cleanup']), 1)
            invalidate.assert_not_called()

    def test_mounted_candidate_must_match_sealed_source_before_launch(self):
        backend = vm.GuestBackend()
        backend.source_inventory = {'dincharya/application.py': 'a' * 64}
        with patch.object(vm, 'verify_export', return_value={'dincharya/application.py': 'b' * 64}), \
                patch.object(vm.timeshift, 'read_launch_request') as read, self.assertRaises(vm.BootstrapBlocked):
            backend.inputs()
        read.assert_not_called()
