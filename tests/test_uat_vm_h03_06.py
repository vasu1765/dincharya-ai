"""H03-06: host-verifiable sealed evidence; failed journeys never leave acceptable evidence."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, call, patch

from qmp_fake import guest_pins, mock_process, stub_witness
from tools.uat.isolated import target, timeshift as ts, vm_bootstrap as vm

SYSID = '1234567890123456789'
NONCE = 'a' * 24
PINS = {key: 'b' * 64 for key in ts.INPUT_PINS}
REQUEST = {'phase': 'in-horizon', 'nonce': NONCE, 'host_epoch': 1_797_000_000.0, 'binding': 'd' * 64, **PINS}
REPORT = {'phase': 'in-horizon', 'nonce': NONCE, 'system_identifier': SYSID, 'note': 'synthetic'}


def exited(code=0):
    process = Mock()
    process.poll.return_value = code
    return process


def media(directory, *, seal=True, report=True):
    path = Path(directory) / 'evidence.raw'
    path.write_bytes(bytes(ts.EVIDENCE_BYTES))
    with path.open('r+b') as handle:
        ts._write_frame(handle, 0, ts.CONTROL_BYTES, REQUEST)
    ts.record_cluster(path, REQUEST, SYSID)
    if report:
        ts.record_report(path, REPORT)
    if seal:
        ts.record_seal(path, REQUEST, SYSID, REPORT)
    return path


class HostSealAcceptance(TestCase):
    def read(self, path, process=None):
        # The semantic report validator is separate; this isolates the sealing rules.
        with patch.object(ts, 'validate_report', side_effect=lambda r, q, s: r):
            return ts.read_phase_evidence(process or exited(), path, REQUEST)

    def test_h03_06_report_without_seal_refused(self):
        # Counterexample: ExecStopPost never ran and OnFailure poweroff produced exit 0 after publish.
        with TemporaryDirectory() as tmp:
            path = media(tmp, seal=False)
            with self.assertRaises(target.TargetRefused):
                self.read(path)

    def test_h03_06_sealed_evidence_accepted(self):
        with TemporaryDirectory() as tmp:
            self.assertEqual(self.read(media(tmp)), REPORT)

    def test_h03_06_seal_binds_report_nonce_and_cluster(self):
        with TemporaryDirectory() as tmp:
            path = media(tmp)
            ts.record_report(path, REPORT | {'note': 'altered after seal'})
            with self.assertRaises(target.TargetRefused):
                self.read(path)
        for changed in ({'nonce': 'c' * 24}, {'system_identifier': '9' * 19},
                        {'report_sha256': 'd' * 64}, {'postgres_state': 'in production'},
                        {'seal': 'incomplete'}):
            with TemporaryDirectory() as tmp, self.subTest(changed=changed):
                path = media(tmp)
                seal = ts.seal_frame(REQUEST, SYSID, REPORT) | changed
                with path.open('r+b') as handle:
                    ts._write_frame(handle, ts.SEAL_OFFSET, ts.CONTROL_BYTES, seal)
                with self.assertRaises(target.TargetRefused):
                    self.read(path)

    def test_h03_06_zeroed_seal_or_report_refused(self):
        for offset, size in ((ts.SEAL_OFFSET, ts.CONTROL_BYTES), (ts.REPORT_OFFSET, ts.REPORT_BYTES)):
            with TemporaryDirectory() as tmp, self.subTest(offset=offset):
                path = media(tmp)
                with path.open('r+b') as handle:
                    handle.seek(offset)
                    handle.write(bytes(size))
                with self.assertRaises(target.TargetRefused):
                    self.read(path)

    def test_h03_06_qemu_not_self_exited_zero_refused_even_when_sealed(self):
        with TemporaryDirectory() as tmp:
            path = media(tmp)
            for code in (None, -9, -15, 1, 137):
                with self.subTest(code=code), self.assertRaises(target.TargetRefused):
                    self.read(path, exited(code))

    def test_h03_06_layout_regions_are_disjoint_and_fill_the_image(self):
        self.assertEqual(ts.REPORT_OFFSET, 2 * ts.CONTROL_BYTES)
        self.assertEqual(ts.REPORT_OFFSET + ts.REPORT_BYTES, ts.SEAL_OFFSET)
        self.assertEqual(ts.SEAL_OFFSET + ts.CONTROL_BYTES, ts.EVIDENCE_BYTES)
        self.assertEqual(ts.EVIDENCE_BYTES, 65536)


class RunGuestsRefusals(TestCase):
    def test_h03_06_run_guests_requires_exit_before_sealed_read_and_keeps_no_partial_set(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        for name in ('qemu', 'qemu-img', 'bios.bin', 'base', 'input'):
            (root / name).write_bytes(name.encode())
        provisioning = ts.Provisioning(qemu_binary=str(root / 'qemu'), qemu_img=str(root / 'qemu-img'),
 bios=str(root / 'bios.bin'), bios_sha256=ts.file_digest(root / 'bios.bin'),
                                       guest_image=str(root / 'base'), guest_image_sha256=ts.file_digest(root / 'base'),
                                       input_image=str(root / 'input'), input_image_sha256=ts.file_digest(root / 'input'),
                                       run_root=str(root / 'run'))
        Path(provisioning.run_root).mkdir()
        plan = {'phases': [{'argv': ts.qemu_argv(provisioning, p)} for p in ts.PHASES],
                **{key: 'a' * 64 for key in ts.INPUT_PINS},
                'guest': guest_pins(provisioning)}
        process = mock_process()
        process.wait.return_value = -9
        process.poll.return_value = -9

        def fake_media(_, phase):
            overlay, evidence = ts._phase_paths(provisioning, phase)
            overlay.write_bytes(b'o')
            evidence.write_bytes(bytes(ts.EVIDENCE_BYTES))
            return evidence
        with patch.object(ts, '_check_host_boundary'), patch.object(ts, 'approve'), \
                patch.object(ts, 'prepare_media', side_effect=fake_media), \
                patch.object(ts.qmp_witness, 'QmpWitness', side_effect=stub_witness()), \
                patch.object(ts.subprocess, 'Popen', return_value=process) as popen:
            with self.assertRaises(target.TargetRefused):
                ts.run_guests(plan, 'x', provisioning)
        popen.assert_called_once()  # no second phase after an unsuccessful first one
        self.assertEqual(list(Path(provisioning.run_root).iterdir()), [])


class GuestSealing(TestCase):
    def setUp(self):
        self.backend = Mock(spec=vm.GuestBackend)
        self.request = {'phase': 'in-horizon'}
        self.backend.inputs.return_value = self.request, [{'path': 'm.sql', 'sha256': 'a' * 64}]
        self.backend.init.return_value = SYSID
        self.backend.child.return_value = {'report': 'synthetic'}

    def test_h03_06_seal_written_only_after_stop_and_report_readback_then_poweroff(self):
        vm.journey(self.backend)
        names = [c[0] for c in self.backend.mock_calls]
        self.assertEqual(names[-3:], ['stop', 'publish', 'seal'])  # power-off: unit SuccessAction
        self.backend.seal.assert_called_once_with(self.request, SYSID, {'report': 'synthetic'})

    def test_h03_06_no_seal_when_stop_or_publish_fails(self):
        for name in ('stop', 'publish'):
            with self.subTest(name):
                self.setUp()
                getattr(self.backend, name).side_effect = vm.BootstrapBlocked('x')
                with self.assertRaises(vm.BootstrapBlocked):
                    vm.journey(self.backend)
                self.backend.seal.assert_not_called()

    def test_h03_06_seal_failure_blocks_poweroff(self):
        self.backend.seal.side_effect = OSError()
        with self.assertRaises(OSError):
            vm.journey(self.backend)
        # The error propagates (unit fails: OnFailure, not SuccessAction) and nothing runs after the seal attempt.
        self.assertEqual([c[0] for c in self.backend.mock_calls][-1], 'seal')

    def test_h03_06_seal_is_the_last_guest_action(self):
        vm.journey(self.backend)
        self.assertEqual([c[0] for c in self.backend.mock_calls][-1], 'seal')
        self.backend.invalidate.assert_not_called()

    def test_h03_06_invalidate_zeroes_report_and_seal_but_keeps_control_frames(self):
        with TemporaryDirectory() as tmp:
            path = media(tmp)
            before = path.read_bytes()
            with patch.object(vm, 'EVIDENCE', path):
                vm.GuestBackend().invalidate()
            after = path.read_bytes()
        self.assertEqual(after[:ts.REPORT_OFFSET], before[:ts.REPORT_OFFSET])
        self.assertEqual(after[ts.REPORT_OFFSET:], bytes(ts.EVIDENCE_BYTES - ts.REPORT_OFFSET))

    def test_h03_06_backend_seal_reads_back_and_invalidates_on_mismatch(self):
        with TemporaryDirectory() as tmp:
            path = media(tmp, seal=False)
            backend = vm.GuestBackend()
            with patch.object(vm, 'EVIDENCE', path):
                backend.seal(REQUEST, SYSID, REPORT)
                self.assertEqual(ts.read_seal(path), ts.seal_frame(REQUEST, SYSID, REPORT))
            with patch.object(vm, 'EVIDENCE', path), \
                    patch.object(vm.timeshift, 'read_seal', return_value={'seal': 'other'}), \
                    self.assertRaises(vm.BootstrapBlocked):
                backend.seal(REQUEST, SYSID, REPORT)
            self.assertEqual(path.read_bytes()[ts.REPORT_OFFSET:], bytes(ts.EVIDENCE_BYTES - ts.REPORT_OFFSET))
