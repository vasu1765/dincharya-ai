"""TEST-INFRA-02-VM-CORRECTIONS-01 regression tests (V-1 to V-7). No VM, QEMU, sudo or native deletion."""
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from tools.uat.isolated import clock_qualification as cq, target, timeshift as ts, vm_bootstrap as vm
from tools.uat.isolated.vm_bootstrap_install import install as installer, runtime_inventory as inv
from test_uat_vm_clock_qualification import HOST, LOG, NONCE, good, kmsg
from test_uat_vm_h03_08_09 import FakeClock, FakeRunner, SYSID, HOST_EPOCH
from qmp_fake import stub_witness, mock_process, guest_pins
import test_uat_vm_installer_ops as ops
from test_uat_vm_installer_ops import COPY, cluster, write

PHASE = ts.PHASE_BY_NAME['in-horizon']
DRIVES = {'/r/root.qcow2': False, '/r/input.raw': True, '/r/evidence.raw': False}


def QMP(process, events=('SHUTDOWN',), shutdown='guest-shutdown'):
    return {'pid': process.pid, 'drives': dict(sorted(DRIVES.items())), 'shutdown': shutdown, 'events': list(events)}


def zeros(path):
    return Path(path).read_bytes() == bytes(ts.EVIDENCE_BYTES)


class Host(TestCase):
    """Real temp files for the host artifacts, fake QEMU and fake qemu-img."""
    def setUp(self):
        self.top = Path(self.enterContext(TemporaryDirectory())).resolve()
        for name in ('qemu', 'qemu-img', 'bios.bin', 'image.img', 'input.raw'):
            (self.top / name).write_bytes(name.encode() * 10)
        self.run_root = self.top / 'run'
        self.run_root.mkdir(mode=0o700)
        self.clock = FakeClock()
        self.image = str(self.top / 'image.img')

    def go(self, runner, **kw):
        runner.image = self.image
        params = dict(qemu=str(self.top / 'qemu'), qemu_img=str(self.top / 'qemu-img'), bios=str(self.top / 'bios.bin'),
                      bios_sha256=ts.file_digest(self.top / 'bios.bin'), image=self.image,
                      image_sha256=ts.file_digest(self.top / 'image.img'), input_image=str(self.top / 'input.raw'),
                      input_sha256=ts.file_digest(self.top / 'input.raw'), run_root=str(self.run_root),
                      runner=runner, boundary=lambda: None, artifact_check=lambda path: None, clock=self.clock)
        return cq.run(**(params | kw))

    def runner(self, cls=FakeRunner, after_guest=None, **kw):
        runner = cls(self.clock, **kw)
        guest = runner.guest

        def per_phase(evidence, argv):
            runner.sample = good(ts.read_launch_request(evidence)['phase'])
            guest(evidence, argv)
            if after_guest:
                after_guest()
        runner.guest = per_phase
        return runner


class V1WitnessAndInvalidation(Host):
    def test_v1_witness_needs_wait_status_and_poll_both_zero(self):
        request = {'phase': 'in-horizon', 'nonce': 'a' * 24, 'binding': 'd' * 64}
        path = self.top / 'e'
        path.write_bytes(b'x')
        for status, poll in ((0, 0),):
            process = mock_process()
            process.poll.return_value = poll
            self.assertEqual(ts.witness_exit(process, status, path, request, QMP(process), DRIVES)['exit_status'], 0)
        for status, poll in ((1, 0), (-9, 0), (None, 0), (False, 0), (0.0, 0), (0, None), (0, -9), (0, 1)):
            process = mock_process()
            process.poll.return_value = poll
            with self.subTest(status=status, poll=poll), self.assertRaises(target.TargetRefused):
                ts.witness_exit(process, status, path, request, QMP(process), DRIVES)

    def test_v1_evidence_changed_after_witnessed_exit_is_refused(self):
        request = {'phase': 'in-horizon', 'nonce': 'a' * 24, 'binding': 'd' * 64}
        path = self.top / 'e'
        path.write_bytes(b'x')
        process = mock_process()
        process.poll.return_value = 0
        witness = ts.witness_exit(process, 0, path, request, QMP(process), DRIVES)
        self.assertEqual(ts.confirm_witness(witness, path, request, 'd' * 64), witness)
        path.write_bytes(b'y')
        with self.assertRaises(target.TargetRefused):
            ts.confirm_witness(witness, path, request, 'd' * 64)
        path.write_bytes(b'x')
        for bad in ('e' * 64,):
            with self.assertRaises(target.TargetRefused):
                ts.confirm_witness(witness, path, request, bad)

    def test_v1_clock_run_wait_status_not_zero_refused_even_if_poll_says_zero(self):
        runner = self.runner(code=0)
        original = runner.start

        def start(argv):
            process = original(argv)
            wait = process.wait.side_effect
            process.wait.side_effect = lambda timeout=None: (wait(timeout), 3)[1]
            return process
        runner.start = start
        with self.assertRaises(target.TargetRefused):
            self.go(runner)
        self.assertEqual(list(self.run_root.iterdir()), [])

    def test_v1_retained_media_after_unconfirmed_exit_never_holds_acceptable_evidence(self):
        # Even when the owned directory is retained for attended containment, its evidence is destroyed.
        runner = self.runner(hang=True, reaped=False)
        with self.assertRaises(cq.Unqualified):
            self.go(runner)
        evidence = self.run_root / 'out-of-horizon' / 'evidence.raw'
        self.assertTrue(evidence.is_file())
        self.assertTrue(zeros(evidence))

    def test_v1_run_guests_zeroes_retained_evidence_on_unconfirmed_exit_and_after_failure(self):
        root = self.top
        provisioning = ts.Provisioning(qemu_binary=str(root / 'qemu'), qemu_img=str(root / 'qemu-img'),
                                       bios=str(root / 'bios.bin'), bios_sha256=ts.file_digest(root / 'bios.bin'),
                                       guest_image=self.image, guest_image_sha256=ts.file_digest(root / 'image.img'),
                                       input_image=str(root / 'input.raw'),
                                       input_image_sha256=ts.file_digest(root / 'input.raw'),
                                       run_root=str(self.run_root))
        plan = {'phases': [{'argv': ts.qemu_argv(provisioning, p)} for p in ts.PHASES],
                **{key: 'a' * 64 for key in ts.INPUT_PINS},
                'guest': guest_pins(provisioning)}

        def fake_media(_, phase):
            overlay, evidence = ts._phase_paths(provisioning, phase)
            overlay.write_bytes(b'overlay')
            evidence.write_bytes(bytes(ts.EVIDENCE_BYTES))
            return evidence

        def boot(*_, **__):
            ts._phase_paths(provisioning, ts.PHASES[0])[1].write_bytes(b'\x01' * ts.EVIDENCE_BYTES)  # sealed evidence
            return process
        process = mock_process()
        process.poll.return_value = None
        process.wait.side_effect = [subprocess.TimeoutExpired('qemu', 1), -9]
        with patch.object(ts, '_check_host_boundary'), patch.object(ts, 'approve'), \
                patch.object(ts.qmp_witness, 'QmpWitness', side_effect=stub_witness()), \
                patch.object(ts, 'prepare_media', side_effect=fake_media), \
                patch.object(ts.subprocess, 'Popen', side_effect=boot):
            with self.assertRaisesRegex(target.TargetRefused, 'exit could not be verified'):
                ts.run_guests(plan, 'x', provisioning)
        self.assertTrue(zeros(ts._phase_paths(provisioning, ts.PHASES[0])[1]))

    def test_v1_invalidate_never_follows_symlink_or_foreign_directory(self):
        directory = self.top / 'phase'
        directory.mkdir()
        owned = directory.lstat()
        victim = self.top / 'victim'
        victim.write_bytes(b'keep')
        (directory / 'evidence.raw').symlink_to(victim)
        with self.assertRaises(target.TargetRefused):
            ts.invalidate_evidence(directory / 'evidence.raw', owned)
        self.assertEqual(victim.read_bytes(), b'keep')
        other = self.top / 'other'
        other.mkdir()
        (other / 'evidence.raw').write_bytes(b'keep')
        self.assertFalse(ts.invalidate_evidence(other / 'evidence.raw', owned))
        self.assertEqual((other / 'evidence.raw').read_bytes(), b'keep')


class V3StrictClockFields(TestCase):
    def refused(self, value=None, log=LOG, **kw):
        with self.assertRaises(cq.Unqualified):
            cq.check('in-horizon', value or good(), kw.get('before', HOST[0]), kw.get('after', HOST[1]), 90, log, nonce=NONCE)

    def test_v3_exact_json_types_and_key_sets(self):
        t = good()['guest_realtime']
        for field, bad in (('guest_rtc', float(int(t))), ('guest_rtc', True), ('protocol', 2.0), ('protocol', True),
                           ('no_kvmclock', 1), ('no_kvmclock', 'yes'), ('no_kvmclock', [1]),
                           ('rtc_name', ['rtc_cmos']), ('clocksource', ['tsc']),
                           ('available_clocksources', ['tsc', 7]), ('available_clocksources', 'tsc'),
                           ('available_clocksources', ['tsc', 'tsc']), ('available_clocksources', ['tsc', '']),
                           ('cpu_flags', ['constant_tsc', 'nonstop_tsc', 'avx512']),
                           ('cpu_flags', ['constant_tsc', 'nonstop_tsc', 'nonstop_tsc']),
                           ('cpu_flags', ['constant_tsc', 'nonstop_tsc', 3]),
                           ('application', True), ('postgres', 'x'), ('guest_monotonic', False)):
            with self.subTest(field=field, bad=bad):
                self.refused(good() | {field: bad})
        self.refused(good() | {'extra': 1})
        for pair in ((1, 2, 3), 'ab', None, ()):
            self.refused(before=pair)
            self.refused(after=pair)

    def test_v3_kernel_log_contiguity_and_truncation(self):
        lines = LOG.splitlines()
        cases = {
            'no final newline': LOG.rstrip('\n'),
            'cut mid record': LOG + '6,99,5,-;partial',
            'duplicate sequence': '\n'.join(lines[:10] + [lines[9]] + lines[10:]) + '\n',
            'out of order': '\n'.join(lines[:5] + [lines[6], lines[5]] + lines[7:]) + '\n',
            'leading continuation': ' SUBSYSTEM=x\n' + LOG,
            'unicode digits': LOG.replace('6,2,20', '6,٢,20'),
            'leading zero seq': LOG.replace('6,3,30', '6,03,30'),
            'bad flags': LOG.replace('6,4,40,-', '6,4,40,Z!'),
        }
        for name, log in cases.items():
            with self.subTest(name):
                self.refused(log=log)
        ok = LOG.replace('boot message 5', 'boot message 5\n SUBSYSTEM=acpi\n DEVICE=+x')
        self.assertTrue(cq.check('in-horizon', good(), *HOST, 90, ok, nonce=NONCE)['qualified'])

    def test_v3_unicode_separator_inside_a_message_is_data_not_a_record_break(self):
        text = LOG.replace('boot message 5', 'boot\u2028message\x0c5\x85')
        self.assertEqual(cq.analyze_kernel_log(text, 'in-horizon', NONCE)['records'], 31)


class V4BindingAndPhaseIdentity(Host):
    def test_v4_request_and_seal_bind_the_phase_binding(self):
        request = ts.clock_launch_request(PHASE, 'a' * 24, HOST_EPOCH, 'd' * 64)
        self.assertNotEqual(ts.seal_frame(request, SYSID, {'a': 1}),
                            ts.seal_frame(request | {'binding': 'e' * 64}, SYSID, {'a': 1}))
        self.assertEqual(ts.seal_frame(request, SYSID, {'a': 1})['request_sha256'], ts.plan_digest(request))
        path = self.top / 'e'
        path.write_bytes(bytes(ts.EVIDENCE_BYTES))
        for bad in (None, 'D' * 64, 'd' * 63, 7):
            with path.open('r+b') as handle:
                ts._write_frame(handle, 0, ts.CONTROL_BYTES, request | {'binding': bad})
            with self.subTest(bad=bad), self.assertRaises(target.TargetRefused):
                ts.read_launch_request(path)
        with path.open('r+b') as handle:
            ts._write_frame(handle, 0, ts.CONTROL_BYTES, {k: v for k, v in request.items() if k != 'binding'})
        with self.assertRaises(target.TargetRefused):
            ts.read_launch_request(path)

    def test_v4_phase_binding_changes_with_argv_media_overlay_and_phase(self):
        digests = {'qemu': 'a' * 64, 'qemu_img': 'b' * 64, 'bios': '1' * 64, 'image': 'c' * 64, 'input': 'd' * 64}
        base = ts.phase_binding(PHASE, ['q', '-x'], digests, 'e' * 64)
        self.assertEqual(base, ts.phase_binding(PHASE, ['q', '-x'], digests, 'e' * 64))
        variants = [ts.phase_binding(PHASE, ['q', '-y'], digests, 'e' * 64),
                    ts.phase_binding(ts.PHASE_BY_NAME['out-of-horizon'], ['q', '-x'], digests, 'e' * 64),
                    ts.phase_binding(PHASE, ['q', '-x'], digests, 'f' * 64)]
        variants += [ts.phase_binding(PHASE, ['q', '-x'], digests | {k: '0' * 64}, 'e' * 64) for k in digests]
        self.assertEqual(len({base, *variants}), len(variants) + 1)
        with self.assertRaises(target.TargetRefused):
            ts.phase_binding(PHASE, ['q'], {'qemu': 'a' * 64}, 'e' * 64)

    def test_v4_media_changed_while_the_guest_ran_is_refused(self):
        for name in ('input.raw', 'image.img', 'qemu', 'qemu-img', 'bios.bin'):
            with self.subTest(name):
                self.setUp()
                path = self.top / name
                runner = self.runner(after_guest=lambda p=path: p.write_bytes(b'tampered'))
                with self.assertRaises((cq.Unqualified, target.TargetRefused)):
                    self.go(runner)
                self.assertEqual(list(self.run_root.iterdir()), [])

    def test_v4_non_canonical_argv_refused_before_any_media_is_created(self):
        runner = self.runner()
        real = cq.sealed_qemu_argv
        with patch.object(cq, 'sealed_qemu_argv', side_effect=lambda *a, **k: real(*a, **k) + ['-enable-kvm']):
            with self.assertRaisesRegex(cq.Unqualified, 'canonical'):
                self.go(runner)
        self.assertEqual((runner.tools, runner.started), ([], []))
        with patch.object(cq, 'sealed_qemu_argv', side_effect=lambda *a, **k: [x.replace('driftfix=none', 'driftfix=slew') for x in real(*a, **k)]):
            with self.assertRaisesRegex(cq.Unqualified, 'canonical'):
                self.go(runner)

    def test_v4_qemu_tools_must_be_protected_single_link_artifacts(self):
        checked = []
        runner = self.runner()
        self.go(runner, artifact_check=lambda path: checked.append(path.name))
        self.assertEqual(sorted(checked), ['bios.bin', 'image.img', 'input.raw', 'qemu', 'qemu-img'])
        os.link(self.top / 'qemu', self.top / 'qemu-alias')
        with self.assertRaises(cq.Unqualified):
            self.setUp_run_root_clean() or self.go(self.runner())

    def setUp_run_root_clean(self):
        for child in self.run_root.iterdir():
            child.unlink()

    def test_v4_run_guests_refuses_media_not_matching_the_pins_before_boot(self):
        provisioning = ts.Provisioning(qemu_binary=str(self.top / 'qemu'), qemu_img=str(self.top / 'qemu-img'),
                                       bios=str(self.top / 'bios.bin'), bios_sha256=ts.file_digest(self.top / 'bios.bin'),
                                       guest_image=self.image, guest_image_sha256='0' * 64,
                                       input_image=str(self.top / 'input.raw'),
                                       input_image_sha256=ts.file_digest(self.top / 'input.raw'),
                                       run_root=str(self.run_root))
        plan = {'phases': [{'argv': ts.qemu_argv(provisioning, p)} for p in ts.PHASES],
                **{key: 'a' * 64 for key in ts.INPUT_PINS},
                'guest': guest_pins(provisioning)}
        with patch.object(ts, '_check_host_boundary'), patch.object(ts, 'approve'), \
                patch.object(ts.subprocess, 'Popen') as popen:
            with self.assertRaises(target.TargetRefused):
                ts.run_guests(plan, 'x', provisioning)
        popen.assert_not_called()


class SameClusterRunner(FakeRunner):
    def guest(self, evidence, argv):
        request = ts.read_launch_request(evidence)
        ts.record_cluster(evidence, request, SYSID)
        report = cq.guest_report(request, SYSID, good(request['phase']),
                                 self.kernel or kmsg(phase=request['phase'], nonce=request['nonce']))
        ts.record_report(evidence, report)
        ts.record_seal(evidence, request, SYSID, report)


class V5DistinctClusters(Host):
    def test_v5_clock_phases_with_one_cluster_identity_are_refused(self):
        runner = self.runner(SameClusterRunner)
        with self.assertRaisesRegex(cq.Unqualified, 'cluster reused'):
            self.go(runner)
        self.assertEqual(len(runner.started), 2)  # the second phase ran; its record is never returned
        self.assertEqual(list(self.run_root.iterdir()), [])

    def test_v5_distinct_identities_are_accepted_and_bound_to_their_phase(self):
        records = self.go(self.runner())
        ids = {r['phase']: r['system_identifier'] for r in records}
        self.assertEqual(len(set(ids.values())), 2)

    def test_v5_run_guests_refuses_a_reused_cluster_between_phases(self):
        root = self.top
        provisioning = ts.Provisioning(qemu_binary=str(root / 'qemu'), qemu_img=str(root / 'qemu-img'),
                                       bios=str(root / 'bios.bin'), bios_sha256=ts.file_digest(root / 'bios.bin'),
                                       guest_image=self.image, guest_image_sha256=ts.file_digest(root / 'image.img'),
                                       input_image=str(root / 'input.raw'),
                                       input_image_sha256=ts.file_digest(root / 'input.raw'),
                                       run_root=str(self.run_root))
        plan = {'phases': [{'argv': ts.qemu_argv(provisioning, p)} for p in ts.PHASES],
                **{key: 'a' * 64 for key in ts.INPUT_PINS},
                'guest': guest_pins(provisioning)}

        def fake_media(_, phase):
            overlay, evidence = ts._phase_paths(provisioning, phase)
            overlay.write_bytes(b'overlay')
            evidence.write_bytes(bytes(ts.EVIDENCE_BYTES))
            return evidence
        process = mock_process()
        process.wait.return_value = 0
        process.poll.return_value = 0
        with patch.object(ts, '_check_host_boundary'), patch.object(ts, 'approve'), patch.object(ts, '_check_chain'), \
                patch.object(ts.qmp_witness, 'QmpWitness', side_effect=stub_witness()), \
                patch.object(ts, 'prepare_media', side_effect=fake_media), \
                patch.object(ts, 'read_phase_evidence', side_effect=lambda *a: {'system_identifier': SYSID}), \
                patch.object(ts, 'confirm_witness'), patch.object(ts.subprocess, 'Popen', return_value=process) as popen:
            with self.assertRaisesRegex(target.TargetRefused, 'cluster reused'):
                ts.run_guests(plan, 'x', provisioning)
        self.assertEqual(popen.call_count, 2)


class V6ResidualScope(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.cluster = self.root / 'var/lib/postgresql/17/main'
        cluster(self.root, '/var/lib/postgresql/17/main')
        self.outside = self.root / 'outside'
        self.outside.mkdir()
        (self.outside / 'keep').write_text('x')
        self.marker = write(self.root, '/marker.json', json.dumps(
            {'copy_id': COPY, 'runtime_sha256': installer.RUNTIME_SHA, 'purpose': 'disposable-build-copy'}), 0o600)
        self.mountinfo = write(self.root, '/mountinfo', '1 0 8:1 / / rw - ext4 /dev/vda1 rw\n')

    def remove(self, copy_id=COPY, **kw):
        params = dict(require_root=False, marker=self.marker, owner=os.getuid(), guest_check=lambda: None,
                      mountinfo=self.mountinfo) | kw
        return installer.remove_residual(self.cluster, str(1234567890123456789), copy_id,
                                         ops.control_sha(self.root, '/var/lib/postgresql/17/main'), **params)

    def test_v6_marker_must_exist_be_trusted_and_bind_the_copy_id(self):
        self.marker.chmod(0o644)
        with self.assertRaises(installer.Refused):
            self.remove()
        self.marker.chmod(0o600)
        with self.assertRaises(installer.Refused):
            self.remove(copy_id='b' * 32)
        with self.assertRaises(installer.Refused):
            self.remove(copy_id='not-an-id')
        with self.assertRaises(installer.Refused):
            self.remove(owner=os.getuid() + 1)  # not owned by the trusted identity
        for content in ('{}', '{"copy_id":"%s"}' % COPY, 'not json'):
            self.marker.write_text(content)
            with self.subTest(content=content), self.assertRaises((installer.Refused, ValueError)):
                self.remove()
        self.marker.unlink()
        with self.assertRaises(installer.Refused):
            self.remove()
        link = self.root / 'marker-link'
        link.symlink_to(self.outside / 'keep')
        with self.assertRaises(installer.Refused):
            self.remove(marker=link)
        self.assertTrue(self.cluster.exists())

    def test_v6_disposable_guest_check_runs_and_can_refuse(self):
        def refuse():
            raise installer.Refused('not a disposable guest')
        with self.assertRaises(installer.Refused):
            self.remove(guest_check=refuse)
        self.assertTrue(self.cluster.exists())

    def test_v6_mount_at_or_below_the_cluster_is_refused(self):
        for point in (str(self.cluster), str(self.cluster / 'base'), str(self.cluster / 'pg wal')):
            escaped = point.replace(' ', '\\040')
            self.mountinfo.write_text(f'1 0 8:1 / / rw - ext4 /dev/vda1 rw\n2 1 8:2 / {escaped} rw - ext4 /dev/vdb rw\n')
            with self.subTest(point=point), self.assertRaises(installer.Refused):
                self.remove()
            self.assertTrue((self.cluster / 'PG_VERSION').exists())
        self.mountinfo.write_text('1 0 8:1 / / rw - ext4 /dev/vda1 rw\n2 1 8:2 / %s rw - ext4 /dev/vdb rw\n' % self.outside)
        self.assertEqual(self.remove()['removed'], str(self.cluster))

    def test_v6_filesystem_crossing_is_refused_before_anything_is_deleted(self):
        (self.cluster / 'base').mkdir(exist_ok=True)
        (self.cluster / 'base' / 'f').write_text('x')
        device = self.cluster.lstat().st_dev
        with self.assertRaises(installer.Refused):
            installer._check_same_filesystem(self.cluster, device + 1)
        fd = os.open(self.cluster, os.O_RDONLY | os.O_DIRECTORY)
        try:
            with self.assertRaises(installer.Refused):
                installer._empty_directory(fd, device + 1)
        finally:
            os.close(fd)
        self.assertTrue((self.cluster / 'base' / 'f').exists())
        with patch.object(installer, '_check_same_filesystem', side_effect=installer.Refused('crosses')):
            with self.assertRaises(installer.Refused):
                self.remove()
        self.assertTrue((self.cluster / 'base' / 'f').exists())

    def test_v6_symlinks_below_the_cluster_are_unlinked_never_followed(self):
        (self.cluster / 'escape').symlink_to(self.outside)
        (self.cluster / 'file-link').symlink_to(self.outside / 'keep')
        self.remove()
        self.assertFalse(self.cluster.exists())
        self.assertEqual((self.outside / 'keep').read_text(), 'x')

    def test_v6_cli_requires_copy_id(self):
        with self.assertRaises(SystemExit), patch('sys.stderr'):
            installer.main(['remove-residual', '--cluster', str(self.cluster), '--system-id', '1234567890'])


class V7Readback(ops.Readback):
    """Reuses the clean-install fixture of the readback tests; the inherited tests are not re-defined here."""
    test_installer_readback_clean_install_passes = None
    test_installer_readback_each_deviation_fails_its_check = None
    test_installer_readback_runtime_inventory_failure_and_unpinned_swap_fstab = None
    test_installer_readback_cli_exits_nonzero_on_deviation = None

    def deviate(self, name, change):
        change()
        self.assertIn(name, self.failed(self.run_readback()))

    def test_v7_clean_fixture_still_passes(self):
        self.assertEqual(self.failed(self.run_readback()), [])

    def test_v7_service_symlink_must_target_exactly_the_installed_journey_unit(self):
        link = self.root / 'etc/systemd/system/multi-user.target.wants' / installer.UNIT_NAMES[1]
        link.unlink()
        link.symlink_to('/tmp/evil.service')
        self.assertIn('enabled_state', self.failed(self.run_readback()))
        link.unlink()
        link.symlink_to('/etc/systemd/system/' + installer.UNIT_NAMES[0])
        self.assertIn('enabled_state', self.failed(self.run_readback()))
        link.unlink()
        link.symlink_to('../' + installer.UNIT_NAMES[1])  # relative alias: not the exact target
        self.assertIn('enabled_state', self.failed(self.run_readback()))

    def test_v7_other_targets_must_not_pull_in_either_unit(self):
        other = self.root / 'etc/systemd/system/sysinit.target.wants'
        other.mkdir()
        (other / installer.UNIT_NAMES[0]).symlink_to('/etc/systemd/system/' + installer.UNIT_NAMES[0])
        self.assertIn('enabled_state', self.failed(self.run_readback()))

    def test_v7_interpreter_symlink_must_equal_the_recorded_interpreter(self):
        link = self.root / 'opt/dincharya-uat/runtime-python'
        link.unlink()
        link.symlink_to('/opt/other/bin/python')
        self.assertIn('runtime_python_link', self.failed(self.run_readback()))
        link.unlink()
        self.assertIn('runtime_python_link', self.failed(self.run_readback()))

    def test_v7_installed_manifests_are_read_back_pinned_and_read_only(self):
        manifest = self.root / 'opt/dincharya-uat/input-manifest.json'
        manifest.chmod(0o644)
        manifest.write_text(manifest.read_text() + ' ')
        self.assertIn('installed_manifests', self.failed(self.run_readback()))
        self.setUp()
        (self.root / 'opt/dincharya-uat/source-manifest.json').chmod(0o666)
        self.assertIn('installed_manifests', self.failed(self.run_readback()))
        self.setUp()
        record = self.root / 'opt/dincharya-uat/installation.json'
        record.chmod(0o644)
        data = json.loads(record.read_text())
        data['extra'] = 1
        record.write_text(json.dumps(data))
        self.assertIn('installation_record', self.failed(self.run_readback()))

    def test_v7_interpreter_and_postgres_coverage_failure_fails_runtime_check(self):
        self.coverage.side_effect = inv.InventoryRefused('interpreter outside the inventory')
        self.assertIn('runtime_inventory', self.failed(self.run_readback()))
        self.coverage.assert_called_once()
        self.assertEqual(self.coverage.call_args.args[1], self.root / 'opt/dincharya-uat/runtime-python')


class V2Coverage(TestCase):
    def setUp(self):
        self.top = Path(self.enterContext(TemporaryDirectory())).resolve()
        (self.top / 'py/bin').mkdir(parents=True)
        (self.top / 'pg/bin').mkdir(parents=True)
        (self.top / 'rogue').mkdir()
        self.entries = {}

        def add(path, mode='0755'):
            path.write_text('x')
            path.chmod(int(mode, 8))
            self.entries[str(path.resolve())] = {'type': 'file', 'mode': mode}
        self.add = add
        add(self.top / 'py/bin/python3.12')
        (self.top / 'py/bin/python').symlink_to('python3.12')
        for tool in inv.PG_TOOLS:
            add(self.top / 'pg/bin' / tool)
        self.manifest = {'roots': [str(self.top / 'py'), str(self.top / 'pg')], 'entries': self.entries}

    def check(self, python=None):
        inv.check_coverage(self.manifest, python or self.top / 'py/bin/python', pg_bin=str(self.top / 'pg/bin'))

    def test_v2_covered_interpreter_and_tools_pass(self):
        self.check()

    def test_v2_interpreter_or_tool_outside_the_pinned_inventory_is_refused(self):
        rogue = self.top / 'rogue/python'
        rogue.write_text('x')
        rogue.chmod(0o755)
        with self.assertRaises(inv.InventoryRefused):
            self.check(rogue)
        (self.top / 'rogue/initdb').write_text('x')
        (self.top / 'pg/bin/initdb').unlink()
        (self.top / 'pg/bin/initdb').symlink_to(self.top / 'rogue/initdb')
        with self.assertRaises(inv.InventoryRefused):
            self.check()

    def test_v2_missing_or_nonexecutable_tool_is_refused(self):
        (self.top / 'pg/bin/psql').unlink()
        with self.assertRaises(inv.InventoryRefused):
            self.check()
        self.add(self.top / 'pg/bin/psql', '0644')
        with self.assertRaises(inv.InventoryRefused):
            self.check()

    # test_v2_ready_phase_runs_the_coverage_check moved to the trusted bootstrap gate (test_uat_vm_tc03c.py):
    # the coverage check now runs in runtime_gate.verify_runtime, before the runtime is executed.

    def test_v2_pin_rows_need_exact_string_types(self):
        row = {'type': 'file', 'uid': 0, 'gid': 0, 'mode': '0644', 'sha256': 'a' * 64, 'size': 1, 'nlink': 1}
        keys = set(row)
        self.assertTrue(inv._pin_row_ok(row, keys))
        for field, bad in (('mode', 1234), ('sha256', int('1' * 64)), ('mode', ['0644'])):
            with self.subTest(field=field):
                self.assertFalse(inv._pin_row_ok(row | {field: bad}, keys))
