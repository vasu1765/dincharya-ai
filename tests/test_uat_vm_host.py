"""Mocked host-boundary and teardown contracts without QEMU or external packages."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from qmp_fake import guest_pins, mock_process, stub_witness
from tools.uat.isolated import target, timeshift as ts


class ProtectedArtifacts(TestCase):
    def test_root_owned_read_only_artifact_and_all_parents(self):
        artifact, parent = Mock(), Mock()
        artifact.parents = [parent]
        artifact.stat.return_value = SimpleNamespace(st_uid=0, st_mode=0o644)
        parent.stat.return_value = SimpleNamespace(st_uid=0, st_mode=0o755)
        with patch.object(ts.os, 'access', return_value=False):
            ts.protected_artifact(artifact)
            parent.stat.return_value.st_mode = 0o777
            with self.assertRaises(target.TargetRefused):
                ts.protected_artifact(artifact)
            parent.stat.return_value.st_mode = 0o755
            artifact.stat.return_value.st_uid = 1000
            with self.assertRaises(target.TargetRefused):
                ts.protected_artifact(artifact)
        self.assertEqual(ts.RUN_ACCOUNT, 'dincharya-vm-time')


class OwnedCleanup(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        for name in ('qemu', 'qemu-img', 'bios.bin', 'base', 'input'):  # the run now fingerprints the exact host artifacts
            (self.root / name).write_bytes(name.encode())
        self.provisioning = ts.Provisioning(qemu_binary=str(self.root / 'qemu'),
            qemu_img=str(self.root / 'qemu-img'),
            bios=str(self.root / 'bios.bin'), bios_sha256=ts.file_digest(self.root / 'bios.bin'), guest_image=str(self.root / 'base'),
            guest_image_sha256=ts.file_digest(self.root / 'base'),
            input_image=str(self.root / 'input'), input_image_sha256=ts.file_digest(self.root / 'input'),
            run_root=str(self.root / 'run'))
        Path(self.provisioning.run_root).mkdir()
        self.plan = {'phases': [{'argv': ts.qemu_argv(self.provisioning, phase)} for phase in ts.PHASES],
                     **{key: 'a' * 64 for key in ts.INPUT_PINS},
                'guest': guest_pins(self.provisioning)}
        self.enterContext(patch.object(ts, '_check_host_boundary'))
        self.enterContext(patch.object(ts, 'approve'))
        self.enterContext(patch.object(ts, 'prepare_media', side_effect=self.fake_media))
        self.read = self.enterContext(patch.object(ts, 'read_phase_evidence'))
        self.process = mock_process()
        self.enterContext(patch.object(ts.qmp_witness, 'QmpWitness', side_effect=stub_witness()))
        self.enterContext(patch.object(ts.subprocess, 'Popen', return_value=self.process))

    def fake_media(self, provisioning, phase):
        overlay, evidence = ts._phase_paths(provisioning, phase)
        overlay.write_bytes(b'overlay')
        evidence.write_bytes(bytes(ts.EVIDENCE_BYTES))
        return evidence

    def test_timeout_reaped_owned_media_removed(self):
        self.process.poll.side_effect = [None, -9]
        self.process.wait.side_effect = [subprocess.TimeoutExpired('qemu', 1), -9]
        with self.assertRaises(subprocess.TimeoutExpired):
            ts.run_guests(self.plan, 'synthetic', self.provisioning)
        self.process.terminate.assert_called_once()
        self.read.assert_not_called()
        self.assertEqual(list(Path(self.provisioning.run_root).iterdir()), [])

    def test_timeout_unconfirmed_exit_retains_owned_media(self):
        self.process.poll.return_value = None
        self.process.wait.side_effect = [subprocess.TimeoutExpired('qemu', 1), -9]
        with self.assertRaisesRegex(target.TargetRefused, 'exit could not be verified'):
            ts.run_guests(self.plan, 'synthetic', self.provisioning)
        self.read.assert_not_called()
        self.assertTrue(ts._phase_paths(self.provisioning, ts.PHASES[0])[0].is_file())

    def test_cleanup_failure_does_not_continue_next_phase(self):
        self.process.poll.side_effect = [None, -9]
        self.process.wait.side_effect = [subprocess.TimeoutExpired('qemu', 1), -9]
        with patch.object(ts.shutil, 'rmtree', side_effect=OSError('cleanup')):
            with self.assertRaises(OSError):
                ts.run_guests(self.plan, 'synthetic', self.provisioning)
        self.assertTrue(ts._phase_paths(self.provisioning, ts.PHASES[0])[0].is_file())
        self.assertFalse(ts._phase_paths(self.provisioning, ts.PHASES[1])[0].exists())
