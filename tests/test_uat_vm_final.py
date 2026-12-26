"""Offline qualification launch tests with disposable files and a fake QMP peer."""
from argparse import Namespace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from types import SimpleNamespace
from tools.uat.isolated import vm_qualification as vm, target
from tools.uat.isolated.vm_bootstrap_install import install as guest
from qmp_fake import stub_witness
from unittest.mock import patch

from tools.uat.isolated import clock_qualification as cq, timeshift as ts
from test_uat_vm_clock_qualification import good, kmsg, NONCE
from test_uat_vm_corrections_01 import Host


class NormalBoot(Host):
    def test_serial_boot_at_host_date_then_both_future_dates(self):
        runner = self.runner()
        shifted = runner.guest

        def guest(evidence, argv):
            request = ts.read_launch_request(evidence)
            if request['phase'] != 'normal':
                return shifted(evidence, argv)
            self.assertIn('base=utc,clock=vm,driftfix=none', argv)
            sysid = '3234567890123456789'
            ts.record_cluster(evidence, request, sysid)
            log = kmsg(phase='normal', nonce=request['nonce'])
            report = cq.guest_report(request, sysid, baseline(self.clock.time()), log)
            ts.record_report(evidence, report)
            ts.record_seal(evidence, request, sysid, report)

        runner.guest = guest
        with patch('test_uat_vm_h03_08_09.FakeQemuQmp'), \
                patch.object(ts.qmp_witness, 'QmpWitness', side_effect=stub_witness()):
            records = self.go(runner, include_normal=True)
        self.assertEqual([record['phase'] for record in records], ['normal', *cq.PHASE_RTC])
        self.assertEqual(len(runner.started), 3)
        self.assertFalse(list(self.run_root.iterdir()))
        with self.assertRaises(cq.Unqualified):
            cq.qualification_verdict(records[1:], include_normal=True)

    def test_normal_boot_refuses_shifted_and_sql_skew(self):
        before, after = (1700000000, 100), (1700000090, 190)
        for sample in (good(), baseline(before[0]) | {'postgres': before[0] + 44}):
            with self.assertRaises(cq.Unqualified):
                cq.check('normal', sample, before, after, 90, kmsg(phase='normal'), nonce=NONCE)


def baseline(epoch):
    value = good()
    value.update(guest_realtime=epoch + 40, guest_rtc=int(epoch + 40),
                 application=epoch + 40.01, postgres=epoch + 40.02)
    return value


class AttendedLauncher(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.media = ts.Provisioning(qemu_binary='/bin/qemu', qemu_img='/bin/qemu-img', qemu_version='8.2.2',
                                     guest_image='/vm/sealed', input_image='/vm/input', bios='/vm/bios',
                                     guest_image_sha256='a' * 64, input_image_sha256='b' * 64,
                                     bios_sha256='c' * 64, run_root=str(self.root / 'media'))
        Path(self.media.run_root).mkdir()
        self.probed = SimpleNamespace(requested=self.media, qemu_sha256='d' * 64, qemu_img_sha256='e' * 64)
        self.candidate = 'f' * 40
        self.enterContext(patch.object(vm, 'candidate_checkout'))
        self.enterContext(patch.object(ts, '_check_host_boundary'))
        self.enterContext(patch.object(vm, 'consumed_dir', return_value=self.root))
        self.enterContext(patch.object(ts, 'probe', return_value=self.probed))
        self.enterContext(patch.dict(vm.os.environ, {vm.environment.ALLOW_ENV: vm.environment.ALLOW_VALUE}))

    def launch(self, mode):
        return vm.invoke(mode, self.candidate, self.media)

    def test_joint_preview_neither_consumes_authority_nor_substitutes_for_clock_evidence(self):
        with patch.object(ts, 'render_plan', return_value=({'status': 'ready'}, 'a' * 64)), \
                patch.object(ts, 'run_guests') as guests, patch.object(vm, 'qualify') as boots:
            pair = self.launch('plans')
            self.assertEqual(pair['clock'], self.launch('clock-plan'))
            self.assertEqual(pair['acceptance']['approval_digest'], 'a' * 64)
            self.assertEqual(list(self.root.iterdir()), [Path(self.media.run_root)])
            with self.assertRaises(FileNotFoundError):
                self.launch('run')
            guests.assert_not_called()
            boots.assert_not_called()

    def test_single_use_before_guest_start_even_after_failure(self):
        digest = self.launch('clock-plan')['approval_digest']
        with patch.object(vm, 'qualify', side_effect=cq.Unqualified('blocked')) as boot:
            with patch.dict(vm.os.environ, {vm.environment.GATE_ENV: '0' * 64}):
                with self.assertRaises(target.TargetRefused):
                    self.launch('clock')
            boot.assert_not_called()
            with patch.dict(vm.os.environ, {vm.environment.GATE_ENV: digest}):
                with self.assertRaises(cq.Unqualified):
                    self.launch('clock')
                with self.assertRaises(FileExistsError):
                    self.launch('clock')
            boot.assert_called_once()
            with self.assertRaises(FileNotFoundError):
                self.launch('plan')

    def test_adhika_requires_same_tool_and_media_set_and_distinct_grant(self):
        digest = self.launch('clock-plan')['approval_digest']
        pins = dict(qemu='d' * 64, qemu_img='e' * 64, bios='c' * 64, input='b' * 64, image='a' * 64)
        records = [dict(phase=name, qualified=True, artifacts=pins, system_identifier=str(i),
                        overlay_sha256='1' * 64, binding='2' * 64, evidence_blank_sha256=ts.BLANK_EVIDENCE_SHA256,
                        shutdown='guest-shutdown') for i, name in enumerate(['normal', *cq.PHASE_RTC])]
        with patch.object(vm, 'qualify', return_value=records), \
                patch.dict(vm.os.environ, {vm.environment.GATE_ENV: digest}), \
                patch.object(ts, 'render_plan', return_value=({'status': 'ready'}, 'a' * 64)), \
                patch.object(ts, 'run_guests', return_value={}) as guests:
            self.launch('clock')
            self.probed.qemu_sha256 = '0' * 64
            with self.assertRaises(target.TargetRefused):
                self.launch('plan')
            self.probed.qemu_sha256 = pins['qemu']
            approved = self.launch('plan')['approval_digest']
            with self.assertRaises(target.TargetRefused):
                self.launch('run')
            guests.assert_not_called()
            with patch.dict(vm.os.environ, {vm.environment.GATE_ENV: approved}):
                self.launch('run')
                with self.assertRaises(FileExistsError):
                    self.launch('run')
            guests.assert_called_once()


class ProvisionGuest(TestCase):
    def test_install_only_after_disposable_guest_and_cluster_checks(self):
        args = Namespace(copy_id='f' * 32, python=Path('/opt/venv/bin/python'),
                         runtime_inventory=Path(self.enterContext(TemporaryDirectory())) / 'inventory.json')
        scan = {'clusters': [{}], 'sudoers_d': [], 'scheduled_jobs': []}
        with patch.object(guest, 'trusted_marker') as marked, patch.object(guest, 'residual', return_value=scan), \
                patch.object(guest, 'share_runtime') as shared, \
                patch.object(guest.runtime_inventory, 'build', return_value={}) as inventory, \
                patch.object(guest, 'install', return_value={'status': 'installed-not-executed'}) as install, \
                patch.object(guest, 'readback', return_value={'ok': False}) as readback:
            with self.assertRaises(guest.Refused):
                guest.provision(args)
            marked.assert_called_once_with(args.copy_id)
            inventory.assert_not_called()
            shared.assert_not_called()
            install.assert_not_called()
            scan['clusters'] = []
            with self.assertRaises(guest.Refused):
                guest.provision(args)
            install.assert_called_once_with(args)
            readback.assert_called_once_with(show=guest.systemctl_show)
            self.assertEqual(args.runtime_inventory_sha256, guest.digest(args.runtime_inventory))
