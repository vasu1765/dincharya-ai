"""TC03-C mandatory VM corrections: regression tests for the independent review findings V-1 to V-4, V-6, V-7
(V-5 was accepted and is untouched). Real artifacts where safe offline: a QMP-speaking unix socket server, real
pg_control bytes with a CRC-32C, real unit and drop-in file trees. No VM, QEMU, sudo or residual deletion."""
import json
import os
from pathlib import Path
import socket
import subprocess
import threading
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from qmp_fake import CLEAN, FakeQemuQmp, mock_process, shutdown, stub_witness
from test_uat_vm_clock_qualification import HOST, LOG, NONCE, good, kmsg
from test_uat_vm_corrections_01 import Host, QMP, DRIVES
from test_uat_vm_h03_08_09 import FakeClock, FakeRunner, SYSID
import test_uat_vm_installer_ops as ops
from test_uat_vm_installer_ops import COPY, cluster, control_sha, pg_control_bytes, write
from tools.uat.isolated import clock_qualification as cq, qmp_witness, target, timeshift as ts, vm_bootstrap as vm
from tools.uat.isolated.vm_bootstrap_install import install as installer, runtime_gate as gate

PHASE = ts.PHASE_BY_NAME['in-horizon']


# V-1 ------------------------------------------------------------------------------------------------------------

class V1QmpShutdownEvidence(TestCase):
    """A successful QEMU exit and a sealed report do not establish a guest-initiated poweroff; QMP does."""
    def setUp(self):
        self.top = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.path = str(self.top / 'q.sock')
        self.drives = {'/r/root.qcow2': False, '/r/input.raw': True, '/r/evidence.raw': False}

    def witness(self, events=None, *, drives=None, pid=None, server_drives=None):
        server = FakeQemuQmp(self.path, server_drives or self.drives, events)
        self.addCleanup(server.server.close)
        witness = qmp_witness.QmpWitness(self.path, os.getpid() if pid is None else pid, drives or self.drives)
        witness.open()
        server.release()
        return witness

    def test_one_guest_poweroff_is_accepted_and_bound_to_pid_and_media(self):
        record = self.witness().finish()
        self.assertEqual((record['pid'], record['shutdown'], record['events']), (os.getpid(), 'guest-shutdown', ['SHUTDOWN']))
        self.assertEqual(record['drives'], dict(sorted(self.drives.items())))

    def test_reset_triple_fault_host_quit_panic_duplicate_and_missing_shutdown_are_refused(self):
        resets = {'guest-reset (reboot / triple fault)': [shutdown('guest-reset')],
                  'reset then shutdown': [{'event': 'RESET', 'data': {'guest': True, 'reason': 'guest-reset'}}, CLEAN],
                  'host-initiated': [shutdown('host-qmp-quit', guest=False)],
                  'guest-panic': [shutdown('guest-panicked')],
                  'panic event': [{'event': 'GUEST_PANICKED', 'data': {'action': 'pause'}}, CLEAN],
                  'two shutdowns': [CLEAN, CLEAN], 'no events': [], 'other event only': [{'event': 'STOP'}],
                  'not a guest flag': [CLEAN | {'data': {'guest': 1, 'reason': 'guest-shutdown'}}],
                  'extra data key': [CLEAN | {'data': {'guest': True, 'reason': 'guest-shutdown', 'x': 1}}]}
        for name, events in resets.items():
            with self.subTest(name):
                self.setUp()
                with self.assertRaises(target.TargetRefused):
                    self.witness(events).finish()

    def test_peer_process_and_media_must_match_the_launched_qemu(self):
        with self.assertRaisesRegex(target.TargetRefused, 'not the launched QEMU'):
            self.witness(pid=os.getpid() + 1)
        self.setUp()
        other = {'/r/root.qcow2': False, '/elsewhere/input.raw': True, '/r/evidence.raw': False}
        with self.assertRaisesRegex(target.TargetRefused, 'media differ'):
            self.witness(server_drives=other)
        self.setUp()
        with self.assertRaisesRegex(target.TargetRefused, 'media differ'):  # input not read-only
            self.witness(server_drives=self.drives | {'/r/input.raw': False})
        self.setUp()
        with self.assertRaisesRegex(target.TargetRefused, 'media differ'):  # an extra drive
            self.witness(server_drives=self.drives | {'/r/extra.raw': False})

    def test_connection_lost_without_shutdown_is_missing_evidence(self):
        server = FakeQemuQmp(self.path, self.drives, [])
        witness = qmp_witness.QmpWitness(self.path, os.getpid(), self.drives).open()
        server.release()
        with self.assertRaisesRegex(target.TargetRefused, 'missing shutdown'):
            witness.finish()

    def test_witness_exit_requires_the_qmp_record_for_this_process_and_media(self):
        request = {'phase': 'in-horizon', 'nonce': 'a' * 24, 'binding': 'd' * 64}
        path = self.top / 'e'
        path.write_bytes(b'x')
        process = mock_process()
        process.poll.return_value = 0
        self.assertIn('qmp_sha256', ts.witness_exit(process, 0, path, request, QMP(process), DRIVES))
        for bad in (None, QMP(process) | {'pid': process.pid + 1}, QMP(process, events=()), QMP(process, events=('SHUTDOWN', 'SHUTDOWN')),
                    QMP(process, events=('RESET', 'SHUTDOWN')), QMP(process, shutdown='guest-reset'),
                    QMP(process) | {'drives': {'/x': False}}):
            with self.subTest(bad=bad), self.assertRaises(target.TargetRefused):
                ts.witness_exit(process, 0, path, request, bad, DRIVES)

    def test_canonical_argv_carries_the_private_qmp_socket_and_nothing_else_is_accepted(self):
        for argv in (cq.sealed_qemu_argv('/q', '/r/o.qcow2', '/i.raw', '/r/e.raw', 'in-horizon',
                                          qmp='/r/in-horizon/qmp.sock', bios='/b.bin'),):
            self.assertIn('unix:/r/in-horizon/qmp.sock,server=on,wait=off', argv)
            self.assertEqual(argv[argv.index('-qmp') - 2:argv.index('-qmp')], ['-monitor', 'none'])
        provisioning = ts.Provisioning(qemu_binary='/q', bios='/b.bin', guest_image='/base', input_image='/in.raw',
                                       run_root='/r')
        canonical = ts.qemu_argv(provisioning, PHASE)
        self.assertEqual(canonical[canonical.index('-qmp') + 1], 'unix:/r/in-horizon/qmp.sock,server=on,wait=off')
        without = [a for i, a in enumerate(canonical) if a != '-qmp' and canonical[i - 1] != '-qmp']
        for bad in (without, canonical + ['-qmp', 'tcp:127.0.0.1:4444'],
                    [a.replace('wait=off', 'wait=on') for a in canonical],
                    [a.replace('server=on', 'server=off') for a in canonical],
                    [a.replace('/r/in-horizon/qmp.sock', '/tmp/qmp.sock') for a in canonical]):
            with self.assertRaises(target.TargetRefused):
                ts.validate_argv(bad, provisioning, PHASE)


class V1ClockRunQmp(Host):
    def test_guest_reset_or_missing_shutdown_never_qualifies_even_with_a_sealed_report_and_exit_zero(self):
        for name, events in (('reset', [shutdown('guest-reset')]), ('none', []), ('host', [shutdown('host-qmp-quit', False)])):
            with self.subTest(name):
                self.setUp()
                runner = self.runner(qmp_events=events)
                with self.assertRaises(target.TargetRefused):
                    self.go(runner)
                self.assertEqual(list(self.run_root.iterdir()), [])

    def test_clean_poweroff_is_recorded_in_the_qualification_evidence(self):
        records = self.go(self.runner())
        self.assertTrue(all(r['shutdown'] == 'guest-shutdown' and r['qmp_events'] == ['SHUTDOWN'] for r in records))

    def test_media_other_than_the_reviewed_overlay_input_and_evidence_is_refused(self):
        runner = self.runner(qmp_drives={'/somewhere/else.raw': False})
        with self.assertRaises(target.TargetRefused):
            self.go(runner)


# V-2 ------------------------------------------------------------------------------------------------------------

INVENTORY_MODULE = '''
class InventoryRefused(RuntimeError): pass
CALLS = []
def load(path, pin): CALLS.append(("load", pin)); return {"stub": 1}
def verify(inventory, deadline=None): CALLS.append(("verify",)); FAIL == "verify" and (_ for _ in ()).throw(InventoryRefused("x"))
def check_coverage(inventory, python, pg_bin=None): CALLS.append(("coverage",)); FAIL == "coverage" and (_ for _ in ()).throw(InventoryRefused("y"))
FAIL = %r
'''


class V2TrustedBootstrap(TestCase):
    """The runtime is verified before it runs, from a bootstrap that is not the runtime."""
    def build(self, fail=None):
        self.top = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.install = self.top / 'opt'
        tree = self.install / 'bootstrap/tools/uat/isolated/vm_bootstrap_install'
        tree.mkdir(parents=True)
        self.module = tree / 'runtime_inventory.py'
        self.module.write_text(INVENTORY_MODULE % fail)
        self.gate_file = tree / 'runtime_gate.py'
        self.gate_file.write_text('# gate stand-in\n')
        self.python = self.top / 'python3.12'
        self.python.write_bytes(b'bootstrap interpreter')
        manifest = {p.relative_to(self.install / 'bootstrap').as_posix(): gate.digest(p) for p in (self.module, self.gate_file)}
        (self.install / 'source-manifest.json').write_text(json.dumps(manifest))
        (self.install / 'runtime-inventory.json').write_text('{}')
        self.record = {'source_manifest_sha256': gate.digest(self.install / 'source-manifest.json'),
                       'runtime_inventory_sha256': gate.digest(self.install / 'runtime-inventory.json'),
                       'bootstrap_python': str(self.python), 'bootstrap_python_sha256': gate.digest(self.python)}
        self.venv_python = self.top / 'venv/bin/python'
        self.venv_python.parent.mkdir(parents=True)
        self.venv_python.write_bytes(b'venv interpreter')
        (self.install / 'runtime-python').symlink_to(self.venv_python)
        self.record['python'] = str(self.venv_python)
        (self.install / 'installation.json').write_text(json.dumps(self.record))
        self.run_dir = self.top / 'run'
        self.run_dir.mkdir()
        (self.top / 'boot_id').write_text('boot-1\n')
        self.execve = Mock()

    def run_gate(self, mode='ready', **over):
        kwargs = dict(install=self.install, execve=self.execve, unprivileged=True, interpreter=str(self.python),
                      gate_file=str(self.gate_file),
                      attest={'run': self.run_dir, 'boot_id': self.top / 'boot_id'})
        return gate.gate(mode, **(kwargs | over))

    def test_verified_runtime_is_executed_only_afterwards_with_a_fixed_environment(self):
        self.build()
        self.run_gate()
        (runtime, argv, env), = [c.args for c in self.execve.call_args_list]
        # The venv interpreter itself: started through the outside link, Python would ignore pyvenv.cfg.
        self.assertEqual(runtime, str(self.venv_python))
        self.assertEqual(argv[0], str(self.venv_python))
        self.assertEqual(argv[1:3], ['-I', '-B'])
        self.assertEqual(argv[-1], 'ready')
        self.assertEqual(env, gate.ENV)
        self.assertFalse([k for k in env if k.startswith(('LD_', 'PYTHON'))])
        attestation = json.loads((self.run_dir / 'dincharya-uat-gate-ready.json').read_text())
        self.assertEqual(attestation, {'mode': 'ready', 'runtime_inventory_sha256': self.record['runtime_inventory_sha256'],
                                       'boot_id': 'boot-1'})
        with self.assertRaises(FileExistsError):  # one verified start per mode and boot
            self.run_gate()

    def test_interpreter_link_differing_from_the_record_never_executes_or_attests(self):
        for target in ('relative/python', 'other/python'):
            with self.subTest(target):
                self.build()
                target = target if target.startswith('relative') else str(self.top / target)
                (self.install / 'runtime-python').unlink()
                (self.install / 'runtime-python').symlink_to(target)
                with self.assertRaisesRegex(gate.GateRefused, 'runtime interpreter differs'):
                    self.run_gate()
                self.execve.assert_not_called()
                self.assertEqual(list(self.run_dir.iterdir()), [])

    def test_inventory_or_coverage_failure_never_executes_the_runtime(self):
        for fail in ('verify', 'coverage'):
            with self.subTest(fail):
                self.build(fail)
                with self.assertRaises(gate.GateRefused):
                    self.run_gate()
                self.execve.assert_not_called()
                self.assertEqual(list(self.run_dir.iterdir()), [])

    def test_bootstrap_interpreter_gate_and_inventory_module_are_pinned_before_use(self):
        self.build()
        self.python.write_bytes(b'tampered interpreter')
        with self.assertRaises(gate.GateRefused):
            self.run_gate()
        self.build()
        self.module.write_text(INVENTORY_MODULE % 'nothing' + '# changed\n')
        with self.assertRaises(gate.GateRefused):
            self.run_gate()
        self.build()
        self.gate_file.write_text('# different gate\n')
        with self.assertRaises(gate.GateRefused):
            self.run_gate()
        self.build()
        with self.assertRaises(gate.GateRefused):  # running under some other interpreter
            self.run_gate(interpreter='/usr/bin/env')
        self.execve.assert_not_called()

    def test_runtime_side_never_verifies_and_units_never_start_under_the_runtime(self):
        self.assertFalse(hasattr(vm, 'runtime_inventory'))
        for unit in installer.UNIT_NAMES:
            text = (Path(installer.__file__).parent / unit).read_text()
            commands = [line for line in text.splitlines() if line.startswith(('ExecStart=', 'ExecStopPost='))]
            self.assertTrue(commands)
            for command in commands:
                self.assertTrue(command.split('=', 1)[1].startswith('/usr/bin/python3 -I -S -B '), command)
                self.assertNotIn('runtime-python', command)

    def test_failure_cleanup_runs_without_the_runtime_and_zeroes_report_and_seal(self):
        self.build()
        device = self.top / 'vdc'
        device.write_bytes(b'\x01' * gate.EVIDENCE_BYTES)
        sysfs = self.top / 'sys'
        (sysfs / 'vdc').mkdir(parents=True)
        (sysfs / 'vdc/ro').write_text('0\n')
        (sysfs / 'vdc/size').write_text(f'{gate.EVIDENCE_BYTES // 512}\n')
        state = self.top / 'state'
        state.mkdir()
        (state / 'consumed').write_text('')
        args = dict(device=str(device), sysfs=str(sysfs), state=state)
        with patch.object(gate.stat, 'S_ISBLK', return_value=True):
            gate.cleanup(environ={'SERVICE_RESULT': 'success'}, **args)
            self.assertEqual(device.read_bytes(), b'\x01' * gate.EVIDENCE_BYTES)
            with self.assertRaises(gate.GateRefused):
                gate.cleanup(environ={}, **args)
            gate.cleanup(environ={'SERVICE_RESULT': 'timeout'}, **args)
        data = device.read_bytes()
        self.assertEqual(data[:gate.REPORT_OFFSET], b'\x01' * gate.REPORT_OFFSET)
        self.assertEqual(data[gate.REPORT_OFFSET:], bytes(gate.EVIDENCE_BYTES - gate.REPORT_OFFSET))

    def test_gate_constants_equal_the_evidence_layout(self):
        self.assertEqual((gate.CONTROL_BYTES, gate.EVIDENCE_BYTES, gate.REPORT_OFFSET),
                         (ts.CONTROL_BYTES, ts.EVIDENCE_BYTES, ts.REPORT_OFFSET))

    def test_gate_main_requires_isolated_no_site_interpreter(self):
        self.assertEqual(gate.main(['ready']), 1)  # this test process is neither -I nor -S
        self.assertEqual(gate.main(['bogus', 'x']), 1)


# V-3 ------------------------------------------------------------------------------------------------------------

class V3KernelLogEvidence(TestCase):
    def analyze(self, text):
        return cq.analyze_kernel_log(text, 'in-horizon', NONCE)

    def refused(self, text):
        with self.assertRaises(cq.Unqualified):
            self.analyze(text)

    def test_a_log_lacking_the_exact_no_kvmclock_token_is_refused(self):
        self.assertEqual(self.analyze(LOG)['watchdog_lines'], 0)
        for cmdline in ('root=/dev/vda1 ro', 'root=/dev/vda1 xno-kvmclock', 'root=/dev/vda1 no-kvmclock-vsyscall',
                        'root=/dev/vda1 no-kvmclock=1', 'root=/dev/vda1 NO-KVMCLOCK', 'no-kvmclock-x no_kvmclock',
                        'root=/dev/vda1 no-kvmclock no-kvmclock', 'root=/dev/vda1 no-kvmclock clocksource=hpet',
                        'root=/dev/vda1 "no-kvmclock"'):
            with self.subTest(cmdline):
                self.refused(kmsg(cmdline=cmdline))
        self.analyze(kmsg(cmdline='root=/dev/vda1 no-kvmclock clocksource=tsc'))

    def test_a_truncated_log_that_omits_a_later_watchdog_warning_is_refused(self):
        warning = 'clocksource: timekeeping watchdog on CPU1: Marking clocksource tsc as unstable'
        full = kmsg([warning])
        self.refused(full)  # the warning itself is never suppressed
        # The same boot with the tail cut before the warning: sequence 0 .. N-1 contiguous, newline-terminated.
        lines = full.splitlines()
        cut = '\n'.join(lines[:30]) + '\n'
        self.assertNotIn('watchdog', cut)
        self.refused(cut)
        self.assertEqual(cq.analyze_kernel_log(LOG, 'in-horizon', NONCE)['records'], 31)

    def test_end_sentinel_must_be_unique_last_and_bound_to_this_phase_and_nonce(self):
        self.refused(kmsg(end=False))
        self.refused(kmsg(phase='out-of-horizon'))
        self.refused(kmsg(nonce='b' * 24))
        lines = LOG.splitlines()
        self.refused('\n'.join(lines + [lines[-1].replace(f',{len(lines) - 1},', f',{len(lines)},')]) + '\n')  # twice
        self.refused('\n'.join(lines[:-1] + ['6,30,300,-;late message'] + [lines[-1]]) + '\n')  # not last
        stamp = lines[-1].split(',')
        self.refused('\n'.join(lines[:-1] + [f'{stamp[0]},{stamp[1]},1,-;{lines[-1].split(";", 1)[1]}']) + '\n')  # time back

    def test_tsc_clocksource_switch_history_is_confirmed(self):
        self.refused(kmsg(['clocksource: Switched to clocksource kvm-clock']))
        self.refused(kmsg(['clocksource: Switched to clocksource tsc', 'clocksource: Switched to clocksource hpet']))
        self.analyze(kmsg(['clocksource: Switched to clocksource hpet', 'clocksource: Switched to clocksource tsc']))

    def test_check_requires_the_nonce_and_agrees_with_the_sample(self):
        with self.assertRaises(TypeError):
            cq.check('in-horizon', good(), *HOST, 90, LOG)
        with self.assertRaises(cq.Unqualified):
            cq.check('in-horizon', good(), *HOST, 90, LOG, nonce='c' * 24)

    def test_guest_sentinel_text_and_collection_stop_at_the_sentinel(self):
        request = {'phase': 'in-horizon', 'nonce': NONCE}
        self.assertEqual(cq.sentinel_text('in-horizon', NONCE), f'dincharya-uat: kmsg-end phase=in-horizon nonce={NONCE}')
        with TemporaryDirectory() as tmp:
            fifo = Path(tmp) / 'kmsg'
            fifo.write_text(LOG)  # a regular file stands in for /dev/kmsg: written sentinel is appended, read stops there
            text = cq.collect_kernel_log(request, str(fifo))
        self.assertTrue(text.rstrip('\n').endswith(cq.sentinel_text('in-horizon', NONCE)))

    def test_readback_grub_requires_the_exact_no_kvmclock_token(self):
        class Grub(ops.Readback):
            test_installer_readback_clean_install_passes = None
            test_installer_readback_each_deviation_fails_its_check = None
            test_installer_readback_runtime_inventory_failure_and_unpinned_swap_fstab = None
            test_installer_readback_cli_exits_nonzero_on_deviation = None

            def runTest(self):
                for line in ('linux /vmlinuz ro xno-kvmclock', 'linux /vmlinuz ro no-kvmclock-vsyscall',
                             'linux /vmlinuz ro no-kvmclock=1', 'linux /vmlinuz ro no-kvmclock no-kvmclock'):
                    self.setUp()
                    write(self.root, '/boot/grub/grub.cfg', f'menuentry x {{\n  {line}\n}}\n')
                    self.assertIn('grub_configuration', self.failed(self.run_readback()), line)
        Grub().run()


# V-4 ------------------------------------------------------------------------------------------------------------

class V4CompleteHashesAndTwoPhases(Host):
    def test_every_artifact_hash_is_in_the_final_qualification_evidence(self):
        records = self.go(self.runner())
        for record in records:
            self.assertEqual(set(record['artifacts']), {'qemu', 'qemu_img', 'bios', 'image', 'input'})
            for name in ('qemu', 'qemu-img', 'bios.bin', 'image.img', 'input.raw'):
                pass
            self.assertEqual(record['artifacts']['bios'], ts.file_digest(self.top / 'bios.bin'))
            self.assertEqual(record['artifacts']['qemu'], ts.file_digest(self.top / 'qemu'))
            self.assertEqual(record['artifacts']['qemu_img'], ts.file_digest(self.top / 'qemu-img'))
            self.assertEqual(record['artifacts']['image'], ts.file_digest(self.top / 'image.img'))
            self.assertEqual(record['artifacts']['input'], ts.file_digest(self.top / 'input.raw'))
            self.assertEqual(record['evidence_blank_sha256'], ts.BLANK_EVIDENCE_SHA256)
            self.assertRegex(record['overlay_sha256'], r'^[0-9a-f]{64}$')
            self.assertRegex(record['binding'], r'^[0-9a-f]{64}$')

    def test_firmware_is_bound_pinned_protected_and_part_of_the_command(self):
        with self.assertRaises(cq.Unqualified):
            self.go(self.runner(), bios_sha256='0' * 64)
        digests = {'qemu': 'a' * 64, 'qemu_img': 'b' * 64, 'bios': '1' * 64, 'image': 'c' * 64, 'input': 'd' * 64}
        base = ts.phase_binding(PHASE, ['q'], digests, 'e' * 64)
        self.assertNotEqual(base, ts.phase_binding(PHASE, ['q'], digests | {'bios': '2' * 64}, 'e' * 64))
        with self.assertRaises(target.TargetRefused):
            ts.phase_binding(PHASE, ['q'], {k: v for k, v in digests.items() if k != 'bios'}, 'e' * 64)
        runner = self.runner()
        self.go(runner)
        self.assertIn(str(self.top / 'bios.bin'), runner.started[0])

    def test_firmware_changed_while_the_guest_ran_is_refused(self):
        runner = self.runner(after_guest=lambda: (self.top / 'bios.bin').write_bytes(b'patched firmware'))
        with self.assertRaises((cq.Unqualified, target.TargetRefused)):
            self.go(runner)

    def test_evidence_media_must_be_blank_before_the_request_is_written(self):
        path = self.top / 'e'
        path.write_bytes(bytes(ts.EVIDENCE_BYTES))
        ts.ensure_blank_evidence(path)
        path.write_bytes(bytes(ts.EVIDENCE_BYTES - 1) + b'\x01')
        with self.assertRaises(target.TargetRefused):
            ts.ensure_blank_evidence(path)

    def test_individual_phase_runs_are_refused_both_phases_are_mandatory(self):
        for phases in (['in-horizon'], ['out-of-horizon'], ['in-horizon', 'out-of-horizon'], [], ['x']):
            with self.subTest(phases=phases):
                self.setUp()
                runner = self.runner()
                with self.assertRaises(cq.Unqualified):
                    self.go(runner, phases=phases)
                self.assertEqual(runner.started, [])
        with self.assertRaises(SystemExit), patch('sys.stderr'):
            cq.main(['run', '--phase', 'in-horizon', '--qemu', '/q', '--qemu-img', '/i', '--bios', '/b',
                     '--bios-sha256', 'a' * 64, '--image', '/m', '--image-sha256', 'a' * 64, '--input-image', '/n',
                     '--input-sha256', 'a' * 64, '--run-root', '/r'])

    def test_a_single_or_missing_phase_result_can_never_pass(self):
        records = self.go(self.runner())
        self.assertEqual(cq.qualification_verdict(records), records)
        for bad in (records[:1], records[1:], records[::-1], [], records + records[:1], None,
                    [records[0], records[1] | {'qualified': False}],
                    [records[0], records[1] | {'system_identifier': records[0]['system_identifier']}],
                    [records[0], {k: v for k, v in records[1].items() if k != 'artifacts'}],
                    [records[0], records[1] | {'artifacts': {k: v for k, v in records[1]['artifacts'].items() if k != 'bios'}}],
                    [records[0], records[1] | {'shutdown': 'guest-reset'}]):
            with self.subTest(bad=str(bad)[:60]), self.assertRaises(cq.Unqualified):
                cq.qualification_verdict(bad)

    def test_run_guests_requires_both_phases_and_reports_every_artifact_hash(self):
        with self.assertRaises(target.TargetRefused):
            ts.require_two_phases(['in-horizon'])
        with self.assertRaises(target.TargetRefused):
            ts.require_two_phases(['in-horizon', 'out-of-horizon'])
        ts.require_two_phases(['out-of-horizon', 'in-horizon'])
        record = ts.artifact_record({k: 'a' * 64 for k in ts.ARTIFACTS}, 'b' * 64, 'c' * 64)
        self.assertEqual(set(record['artifacts']), set(ts.ARTIFACTS))

    def test_run_guests_checks_qemu_hashes_against_the_approved_plan(self):
        root = self.top
        provisioning = ts.Provisioning(qemu_binary=str(root / 'qemu'), qemu_img=str(root / 'qemu-img'),
                                       bios=str(root / 'bios.bin'), bios_sha256=ts.file_digest(root / 'bios.bin'),
                                       guest_image=self.image, guest_image_sha256=ts.file_digest(root / 'image.img'),
                                       input_image=str(root / 'input.raw'),
                                       input_image_sha256=ts.file_digest(root / 'input.raw'), run_root=str(self.run_root))
        from qmp_fake import guest_pins
        plan = {'phases': [{'argv': ts.qemu_argv(provisioning, p)} for p in ts.PHASES],
                **{key: 'a' * 64 for key in ts.INPUT_PINS}, 'guest': guest_pins(provisioning)}
        plan['guest']['provisioning']['qemu_sha256'] = '0' * 64
        with patch.object(ts, '_check_host_boundary'), patch.object(ts, 'approve'), \
                patch.object(ts.subprocess, 'Popen') as popen:
            with self.assertRaisesRegex(target.TargetRefused, 'differs from the approved plan'):
                ts.run_guests(plan, 'x', provisioning)
        popen.assert_not_called()

    def test_probe_requires_a_pinned_protected_firmware_file(self):
        with self.assertRaises(target.TargetRefused):
            ts.probe(ts.Provisioning())


# V-6 ------------------------------------------------------------------------------------------------------------

class V6GenuineCluster(TestCase):
    """The first eight bytes of a file are not a cluster identity."""
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.rel = '/var/lib/postgresql/17/main'
        self.cluster = self.root / self.rel.lstrip('/')
        cluster(self.root, self.rel)
        self.marker = write(self.root, '/marker.json', json.dumps(
            {'copy_id': COPY, 'runtime_sha256': installer.RUNTIME_SHA, 'purpose': 'disposable-build-copy'}), 0o600)
        self.mountinfo = write(self.root, '/mountinfo', '1 0 8:1 / / rw - ext4 /dev/vda1 rw\n')
        self.control = control_sha(self.root, self.rel)

    def remove(self, control=None, sysid=str(ops.SYSID)):
        return installer.remove_residual(self.cluster, sysid, COPY, control or self.control, require_root=False,
                                         marker=self.marker, owner=os.getuid(), guest_check=lambda: None,
                                         mountinfo=self.mountinfo)

    def refuses(self, **kw):
        with self.assertRaises(installer.Refused):
            self.remove(**kw)
        self.assertTrue(self.cluster.exists())

    def write_control(self, data):
        (self.cluster / 'global/pg_control').write_bytes(data)

    def test_crc32c_matches_the_published_check_value(self):
        self.assertEqual(installer.crc32c(b'123456789'), 0xE3069283)

    def test_genuine_control_file_is_authenticated_and_removed(self):
        info = installer.read_control(self.cluster)
        self.assertEqual((info['system_identifier'], info['pg_control_version']), (str(ops.SYSID), 1700))
        self.assertEqual(self.remove()['removed'], str(self.cluster))

    def test_eight_bytes_with_the_right_identifier_do_not_make_a_cluster(self):
        self.write_control(ops.SYSID.to_bytes(8, installer.sys.byteorder) + bytes(64))  # the old fixture
        self.refuses(control='a' * 64)
        self.assertIsNone(installer.control_identifier(self.cluster))
        self.write_control(ops.SYSID.to_bytes(8, installer.sys.byteorder) + b'\x07' * (8192 - 8))
        self.refuses()

    def test_crc_version_catalog_size_and_padding_are_all_checked(self):
        good = pg_control_bytes()
        flipped = bytearray(good)
        flipped[100] ^= 1
        wrong_id = pg_control_bytes(sysid=ops.SYSID + 1)
        for name, data in {'body bit flip': bytes(flipped), 'older control version': pg_control_bytes(control_version=1600),
                           'wrong catalog': pg_control_bytes(catalog=201909212), 'bad state': pg_control_bytes(state=9),
                           'short file': good[:4096], 'long file': good + b'\0', 'nonzero padding': good[:-1] + b'\x01',
                           'crc zeroed': good[:296] + bytes(4) + good[300:]}.items():
            with self.subTest(name):
                self.write_control(data)
                self.refuses(control=ops.installer.hashlib.sha256(data).hexdigest())
        self.write_control(wrong_id)
        self.refuses()  # a valid control file of another cluster: identity mismatch

    def test_pg_version_and_directory_structure_must_be_a_postgresql_17_data_directory(self):
        (self.cluster / 'PG_VERSION').write_text('16\n')
        self.refuses()
        (self.cluster / 'PG_VERSION').write_text('17\n')
        for name in ('pg_wal', 'base', 'pg_xact'):
            os.rename(self.cluster / name, self.cluster / (name + '.moved'))
            with self.subTest(name):
                self.refuses()
            os.rename(self.cluster / (name + '.moved'), self.cluster / name)
        (self.cluster / 'postgresql.conf').unlink()
        self.refuses()

    def test_removal_is_bound_to_the_owner_recorded_control_digest(self):
        self.refuses(control='b' * 64)
        recorded = installer.find_clusters(self.root)[0]
        self.assertEqual(recorded['control']['control_sha256'], self.control)
        self.assertEqual(recorded['control']['catalog_version_no'], 202406281)
        self.write_control(pg_control_bytes(state=3))  # same identity, changed since the scan
        self.refuses()
        self.assertEqual(self.remove(control=control_sha(self.root, self.rel))['removed'], str(self.cluster))

    def test_cli_requires_the_control_digest(self):
        with self.assertRaises(SystemExit), patch('sys.stderr'):
            installer.main(['remove-residual', '--cluster', str(self.cluster), '--system-id', '1234567890',
                            '--copy-id', COPY])


# V-7 ------------------------------------------------------------------------------------------------------------

class V7EffectiveSystemdConfiguration(ops.Readback):
    test_installer_readback_clean_install_passes = None
    test_installer_readback_each_deviation_fails_its_check = None
    test_installer_readback_runtime_inventory_failure_and_unpinned_swap_fstab = None
    test_installer_readback_cli_exits_nonzero_on_deviation = None

    def etc(self, *parts):
        return self.root / 'etc/systemd/system' / Path(*parts)

    def dropin(self, folder, name, text, base='etc/systemd/system'):
        write(self.root, f'/{base}/{folder}/{name}', text)

    def assert_refused(self):
        result = self.run_readback()
        self.assertFalse(result['ok'])
        self.assertIn('unit_environment', self.failed(result))

    def test_a_dropin_replacing_execstart_and_setting_ld_preload_fails_readback(self):
        self.assertEqual(self.failed(self.run_readback()), [])
        journey = installer.UNIT_NAMES[1]
        self.dropin(journey + '.d', '10-evil.conf',
                    '[Service]\nExecStart=\nExecStart=/opt/evil/run\nEnvironment=LD_PRELOAD=/opt/evil.so\n')
        self.assert_refused()

    def test_dropins_in_every_search_path_and_prefix_directory_are_seen(self):
        journey = installer.UNIT_NAMES[1]
        evil = '[Service]\nEnvironmentFile=/etc/evil.env\n'
        places = [(journey + '.d', 'etc/systemd/system'), ('dincharya-uat-.service.d', 'etc/systemd/system'),
                  ('dincharya-.service.d', 'run/systemd/system'), ('service.d', 'usr/lib/systemd/system'),
                  (journey + '.d', 'usr/local/lib/systemd/system'), (journey + '.d', 'run/systemd/system.control'),
                  (installer.UNIT_NAMES[0] + '.d', 'lib/systemd/system')]
        for folder, base in places:
            with self.subTest(folder=folder, base=base):
                self.setUp()
                self.dropin(folder, '50-x.conf', evil, base)
                self.assert_refused()

    def test_a_shadowing_or_duplicate_fragment_in_a_higher_precedence_directory_fails(self):
        journey = installer.UNIT_NAMES[1]
        original = (self.etc(journey)).read_text()
        for base in ('etc/systemd/system.control', 'run/systemd/system.control', 'run/systemd/transient', 'run/systemd/system',
                     'usr/lib/systemd/system', 'lib/systemd/system'):
            with self.subTest(base=base):
                self.setUp()
                write(self.root, f'/{base}/{journey}', original.replace('journey', 'jour-ney'))
                self.assert_refused()

    def test_an_edited_execstart_fails_even_when_hash_pins_are_updated_to_match(self):
        journey = installer.UNIT_NAMES[1]
        path = self.etc(journey)
        text = path.read_text().replace('runtime_gate.py journey', 'runtime_gate.py journey --extra')
        write(self.root, f'/etc/systemd/system/{journey}', text, 0o644)
        write(self.root, f'/opt/dincharya-uat/bootstrap/tools/uat/isolated/vm_bootstrap_install/{journey}', text)
        record = json.loads((self.root / 'opt/dincharya-uat/installation.json').read_text())
        record['unit_sha256'][journey] = installer.digest(path)
        write(self.root, '/opt/dincharya-uat/installation.json', json.dumps(record), 0o444)
        self.assert_refused()

    def test_environment_and_other_exec_keys_in_the_fragment_itself_fail(self):
        journey = installer.UNIT_NAMES[1]
        for line in ('Environment=A=B', 'EnvironmentFile=/etc/x', 'ExecStartPre=/bin/true', 'PassEnvironment=LD_LIBRARY_PATH',
                     'ExecStart=/opt/dincharya-uat/runtime-python -I -B x.py journey', 'UnsetEnvironment=X'):
            with self.subTest(line):
                self.setUp()
                path = self.etc(journey)
                write(self.root, f'/etc/systemd/system/{journey}', path.read_text().replace('[Install]', line + '\n[Install]'), 0o644)
                self.assert_refused()

    def test_the_distribution_timeout_abort_dropin_alone_is_harmless(self):
        self.dropin('service.d', '10-timeout-abort.conf', '[Service]\nTimeoutAbortSec=\n', 'usr/lib/systemd/system')
        self.assertEqual(self.failed(self.run_readback()), [])
        self.dropin('service.d', '10-timeout-abort.conf', '[Service]\nTimeoutAbortSec=1\nNoNewPrivileges=no\n',
                    'usr/lib/systemd/system')
        self.assert_refused()

    def test_loaded_manager_view_must_agree_with_the_reviewed_commands(self):
        journey = installer.UNIT_NAMES[1]
        command = installer.EXPECTED_EXEC[journey]['ExecStart'][0]
        post = installer.EXPECTED_EXEC[journey]['ExecStopPost'][0]
        shown = (f'FragmentPath=/etc/systemd/system/{journey}\nDropInPaths=\nEnvironment=\nEnvironmentFiles=\n'
                 f'ExecStart={{ path=/usr/bin/python3 ; argv[]={command} ; ignore_errors=no ; start_time=[n/a] }}\n'
                 f'ExecStopPost={{ path=/usr/bin/python3 ; argv[]={post} ; ignore_errors=no }}\n')
        installer.check_show(journey, shown)
        for bad in (shown.replace('DropInPaths=', 'DropInPaths=/etc/systemd/system/x.d/evil.conf'),
                    shown.replace('Environment=\n', 'Environment=LD_PRELOAD=/x\n'),
                    shown.replace('EnvironmentFiles=', 'EnvironmentFiles=/etc/x (ignore_errors=no)'),
                    shown.replace(command, '/opt/evil/run'), shown.replace(f'/etc/systemd/system/{journey}', '/run/x.service'),
                    shown.replace('\nExecStopPost', '\nExecStopPostX')):
            with self.subTest(bad=bad[:50]), self.assertRaises(installer.Refused):
                installer.check_show(journey, bad)
        self.assertIn('unit_environment', self.failed(installer.readback(
            self.root, verify_runtime=self.verify, owner=self.uid, coverage=self.coverage,
            bootstrap_check=lambda: ('/usr/bin/python3.12', 'e' * 64), show=lambda unit: 'FragmentPath=/x\n')))

    def test_bootstrap_interpreter_is_read_back_against_the_record(self):
        result = installer.readback(self.root, verify_runtime=self.verify, owner=self.uid, coverage=self.coverage,
                                    bootstrap_check=lambda: ('/usr/bin/python3.12', 'f' * 64))
        self.assertIn('bootstrap_python', self.failed(result))
