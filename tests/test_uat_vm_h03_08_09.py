"""H03-08 clock qualification rules and H03-09 sealed-image/overlay/argv binding with mocked QEMU."""
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from tools.uat.isolated import clock_qualification as cq, target, timeshift as ts, vm_bootstrap as vm
from test_uat_vm_clock_qualification import HOST, LOG, NONCE, base, good, kmsg
from qmp_fake import FakeQemuQmp, CLEAN

SYSID = '1234567890123456789'
HOST_EPOCH = 1_797_000_000.0


def check(value=None, log=LOG, **kw):
    return cq.check('in-horizon', value or good(), kw.get('before', HOST[0]), kw.get('after', HOST[1]), 90, log, nonce=NONCE)


class ClockRules(TestCase):
    def refused(self, value=None, log=LOG, **kw):
        with self.assertRaises(cq.Unqualified):
            check(value, log, **kw)

    def test_h03_08_clocksource_exactly_tsc_and_available(self):
        for name, value in (('kvm-clock', good() | {'clocksource': 'kvm-clock'}),
                            ('hpet', good() | {'clocksource': 'hpet'}),
                            ('acpi_pm', good() | {'clocksource': 'acpi_pm'}),
                            ('tsc-prefix', good() | {'clocksource': 'tsc-early'}),
                            ('not available', good() | {'available_clocksources': ['hpet', 'acpi_pm']}),
                            ('empty', good() | {'clocksource': ''})):
            with self.subTest(name):
                self.refused(value)

    def test_h03_08_cpu_tsc_flags_required(self):
        for flags in ([], ['constant_tsc'], ['nonstop_tsc'], ['tsc'], 'constant_tsc nonstop_tsc'):
            with self.subTest(flags=flags):
                self.refused(good() | {'cpu_flags': flags})

    def test_h03_08_monotonic_strictly_positive_and_nondecreasing(self):
        for first, last in ((0, 5), (-1, 5), (10, 5), (float('nan'), 5), (5, float('inf'))):
            with self.subTest(first=first, last=last):
                self.refused(good() | {'guest_monotonic': first, 'guest_monotonic_end': last})

    def test_h03_08_sql_python_realtime_rtc_agree(self):
        t = good()['guest_realtime']
        for field in ('postgres', 'application', 'guest_rtc', 'guest_realtime'):
            with self.subTest(field=field):
                self.refused(good() | {field: t + 5})
        self.refused(good() | {'postgres': None})
        value = good()
        del value['postgres']
        self.refused(value)

    def test_h03_08_kernel_log_is_mandatory_complete_and_from_boot_start(self):
        truncated = '\n'.join(LOG.splitlines()[5:]) + '\n'  # ring buffer lost the first records
        gap = '\n'.join(l for l in LOG.splitlines() if not l.startswith('6,7,')) + '\n'
        for name, log in (('empty', ''), ('blank', '  \n'), ('none', None), ('truncated start', truncated),
                          ('gap', gap), ('short', '\n'.join(LOG.splitlines()[:10]) + '\n'),
                          ('garbage', 'not a kmsg log\n' * 30),
                          ('no linux version', LOG.replace('Linux version', 'Kernel')),
                          ('no cmdline', LOG.replace('Command line:', 'Cmd:'))):
            with self.subTest(name):
                self.refused(log=log)
        with self.assertRaises(TypeError):
            cq.check('in-horizon', good(), *HOST, 90, nonce=NONCE)  # the log can no longer be omitted

    def test_h03_08_watchdog_unstable_and_skew_lines_refused_not_suppressed(self):
        for text in ('clocksource: timekeeping watchdog on CPU1: Marking clocksource tsc as unstable',
                     'tsc: Marking TSC unstable due to clocksource watchdog',
                     'clocksource: Clocksource tsc unstable (delta = 123 ns)',
                     'clocksource: tsc: mask: skew detected', 'Clocksource hpet skew too large'):
            with self.subTest(text):
                self.refused(log=kmsg([text]))
        self.assertTrue(check(log=kmsg(['clocksource: Switched to clocksource tsc']))['qualified'])


class Safety(TestCase):
    def test_h03_09_argv_refuses_unsafe_paths(self):
        for bad in ('/a,b/o.qcow2', '/a\nb/o.qcow2', '/a\x00/o', 'relative/o.qcow2', '/a/../o', '/a b/o',
                    '/a//o', '/a/./o', '', None, 3, '/o;rm', '/o$(x)'):
            with self.subTest(bad=bad):
                with self.assertRaises(cq.Unqualified):
                    cq.qemu_argv('/usr/bin/qemu', bad, 'in-horizon')
                with self.assertRaises(cq.Unqualified):
                    cq.sealed_qemu_argv('/usr/bin/qemu', '/o.qcow2', '/i.raw', bad, 'in-horizon', qmp='/q.sock', bios='/b.bin')
        with self.assertRaises(cq.Unqualified):
            cq.sealed_qemu_argv('/q', '/same', '/same', '/e', 'in-horizon', qmp='/q.sock', bios='/b.bin')

    def test_h03_09_sealed_argv_matches_the_timeshift_drive_layout(self):
        argv = cq.sealed_qemu_argv('/usr/bin/qemu', '/r/root.qcow2', '/in.raw', '/r/e.raw', 'in-horizon',
                                   qmp='/r/in-horizon/qmp.sock', bios='/bios.bin')
        self.assertEqual([a for a in argv if a.startswith('if=virtio')],
                         ['if=virtio,index=0,format=qcow2,file=/r/root.qcow2',
                          'if=virtio,index=1,format=raw,readonly=on,file=/in.raw',
                          'if=virtio,index=2,format=raw,file=/r/e.raw'])
        provisioning = ts.Provisioning(qemu_binary='/usr/bin/qemu', bios='/bios.bin', guest_image='/base.img', input_image='/in.raw',
                                       run_root='/r')
        phase = ts.PHASE_BY_NAME['in-horizon']
        want = ts.qemu_argv(provisioning, phase)
        want[want.index('-drive') + 1] = 'if=virtio,index=0,format=qcow2,file=/r/root.qcow2'
        want[-1] = 'if=virtio,index=2,format=raw,file=/r/e.raw'
        self.assertEqual(argv, want)

    def test_h03_09_overlay_chain_info_parsing(self):
        def chain(**top):
            return json.dumps([{'filename': '/r/o', 'format': 'qcow2', 'backing-filename': '/img',
                                'full-backing-filename': '/img', 'backing-filename-format': 'qcow2', **top},
                               {'filename': '/img', 'format': 'qcow2'}])
        self.assertTrue(cq.check_overlay_chain(chain(), '/r/o', '/img'))
        bad = [chain(**{'backing-filename': '/other'}), chain(**{'full-backing-filename': 'img'}),
               chain(**{'backing-filename-format': 'raw'}), chain(format='raw'),
               chain(**{'format-specific': {'data': {'data-file': '/x'}}}), 'not json', '{}', '[]',
               json.dumps([{'filename': '/r/o', 'format': 'qcow2'}]),
               json.dumps(json.loads(chain()) + [{'filename': '/x', 'format': 'qcow2'}]),
               json.dumps([json.loads(chain())[0], {'filename': '/img', 'format': 'qcow2',
                                                    'backing-filename': '/z'}])]
        for text in bad:
            with self.subTest(text=text[:60]), self.assertRaises(cq.Unqualified):
                cq.check_overlay_chain(text, '/r/o', '/img')


class FakeClock:
    def __init__(self):
        self.t = 100.0

    def time(self):
        return HOST_EPOCH + self.t

    def monotonic(self):
        return self.t


class FakeRunner:
    """Stands in for qemu-img and QEMU; the 'guest' writes sealed evidence unless told otherwise."""
    def __init__(self, clock, *, seal=True, code=0, hang=False, kernel=None, sample=None, reaped=True, info=None,
                 qmp_events=None, qmp_drives=None):
        self.clock, self.seal, self.code, self.hang, self.kernel = clock, seal, code, hang, kernel
        self.qmp_events, self.qmp_drives, self.servers = qmp_events, qmp_drives, []
        self.sample, self.reaped, self.info = sample, reaped, info
        self.tools, self.started = [], []

    def tool(self, argv, timeout=30):
        self.tools.append(argv)
        if argv[1] == 'create':
            Path(argv[-1]).write_bytes(b'qcow2')
            return ''
        overlay, image = argv[-1], argv[argv.index('-b') + 1] if '-b' in argv else self.image
        return self.info or json.dumps([
            {'filename': overlay, 'format': 'qcow2', 'backing-filename': self.image,
             'full-backing-filename': self.image, 'backing-filename-format': 'qcow2'},
            {'filename': self.image, 'format': 'qcow2'}])

    def qmp(self, path, process, drives):
        return ts.qmp_witness.QmpWitness(path, process.pid, drives).open()

    def start(self, argv):
        self.started.append(argv)
        evidence = next(a for a in argv if 'index=2' in a).split('file=')[1]
        runner = self
        process = Mock()
        process.pid = os.getpid()
        state = {'done': False}
        qmp_path = next(a for a in argv if a.startswith('unix:')).split(':', 1)[1].split(',')[0]
        drives = {a.split('file=')[1]: 'readonly=on' in a for a in argv if a.startswith('if=virtio')}
        server = FakeQemuQmp(qmp_path, runner.qmp_drives or drives, runner.qmp_events)
        runner.servers.append(server)

        def wait(timeout=None):
            if runner.hang and not state.get('killed'):
                raise subprocess.TimeoutExpired('qemu', timeout)
            if not runner.hang:
                runner.guest(evidence, argv)
            runner.clock.t += 90
            state['done'] = True
            server.release()
            return runner.code
        process.wait.side_effect = wait

        def kill():
            state.update(killed=True)
            server.events = []
            server.release()
        process.kill.side_effect = kill
        process.poll.side_effect = lambda: (runner.code if state['done'] else None) if not runner.hang else \
            (-9 if state.get('killed') and runner.reaped else None)
        return process

    def guest(self, evidence, argv):
        request = ts.read_launch_request(evidence)
        phase = request['phase']
        sample = self.sample or good(phase)
        # RTC base for this phase is argv's -rtc value; the sample must be consistent with it.
        ts.record_cluster(evidence, request, SYSID if phase == 'in-horizon' else '2234567890123456789')
        sysid = SYSID if phase == 'in-horizon' else '2234567890123456789'
        kernel = self.kernel if self.kernel is not None else kmsg(phase=phase, nonce=request['nonce'])
        report = cq.guest_report(request, sysid, sample, kernel)
        ts.record_report(evidence, report)
        if self.seal:
            ts.record_seal(evidence, request, sysid, report)


class AutomatedRun(TestCase):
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

    def sample_for(self, phase):
        return good(phase, offset=40.0)

    def runner(self, **kw):
        runner = FakeRunner(self.clock, **kw)
        guest = runner.guest

        def per_phase(evidence, argv):
            runner.sample = good(ts.read_launch_request(evidence)['phase'])
            guest(evidence, argv)
        runner.guest = per_phase
        return runner

    def test_h03_09_full_run_both_phases_serial_creates_overlay_and_cleans_up(self):
        runner = self.runner()
        records = self.go(runner)
        self.assertEqual([r['phase'] for r in records], ['out-of-horizon', 'in-horizon'])
        self.assertTrue(all(r['qualified'] for r in records))
        creates = [t for t in runner.tools if t[1] == 'create']
        self.assertEqual(len(creates), 2)
        for argv in creates:
            self.assertEqual(argv[argv.index('-b') + 1], self.image)
            self.assertEqual(argv[argv.index('-F') + 1], 'qcow2')
            self.assertTrue(argv[-1].startswith(str(self.run_root)))
        self.assertTrue(all(isinstance(a, list) for a in runner.started))
        self.assertEqual(len(runner.started), 2)
        self.assertEqual(list(self.run_root.iterdir()), [])
        self.assertIn('base=2030-07-15T03:30:00', ' '.join(runner.started[0]))
        self.assertIn('base=2031-08-03T03:30:00', ' '.join(runner.started[1]))

    def test_h03_09_image_hash_mismatch_refuses_before_any_tool_runs(self):
        runner = self.runner()
        with self.assertRaises(cq.Unqualified):
            self.go(runner, image_sha256='a' * 64)
        with self.assertRaises(cq.Unqualified):
            self.go(runner, input_sha256='a' * 64)
        self.assertEqual((runner.tools, runner.started), ([], []))

    def test_h03_09_unsafe_or_dirty_inputs_refused(self):
        runner = self.runner()
        (self.run_root / 'stale').write_text('x')
        with self.assertRaises(cq.Unqualified):
            self.go(runner)
        (self.run_root / 'stale').unlink()
        self.run_root.chmod(0o755)
        with self.assertRaises(cq.Unqualified):
            self.go(runner)
        self.run_root.chmod(0o700)
        with self.assertRaises(cq.Unqualified):
            self.go(runner, run_root=str(self.run_root) + ',x')
        with self.assertRaises(cq.Unqualified):
            self.go(runner, phases=['bogus'])
        self.assertEqual(runner.started, [])

    def test_h03_09_wrong_overlay_chain_stops_before_boot_and_removes_media(self):
        runner = self.runner(info='[]')
        with self.assertRaises(cq.Unqualified):
            self.go(runner)
        self.assertEqual(runner.started, [])
        self.assertEqual(list(self.run_root.iterdir()), [])

    def test_h03_06_host_timeout_kills_qemu_refuses_evidence_and_removes_media_when_reaped(self):
        runner = self.runner(hang=True)
        with self.assertRaisesRegex(cq.Unqualified, 'did not exit by itself'):
            self.go(runner)
        self.assertEqual(len(runner.started), 1)  # no second phase
        self.assertEqual(list(self.run_root.iterdir()), [])

    def test_h03_06_unconfirmed_exit_retains_owned_media(self):
        runner = self.runner(hang=True, reaped=False)
        with self.assertRaises(cq.Unqualified):
            self.go(runner)
        self.assertEqual([p.name for p in self.run_root.iterdir()], ['out-of-horizon'])

    def test_h03_06_killed_or_nonzero_exit_is_refused_even_with_sealed_evidence(self):
        for code in (-9, 1, 137):
            with self.subTest(code=code):
                self.setUp()
                with self.assertRaises(target.TargetRefused):
                    self.go(self.runner(code=code))

    def test_h03_06_unsealed_evidence_refused(self):
        with self.assertRaises(target.TargetRefused):
            self.go(self.runner(seal=False))

    def test_h03_08_failing_sample_or_log_refuses_the_run_and_still_removes_media(self):
        for kernel in ('', kmsg(['tsc: Marking TSC unstable due to clocksource watchdog'])):
            with self.subTest(kernel=kernel[:20]):
                self.setUp()
                with self.assertRaises(cq.Unqualified):
                    self.go(self.runner(kernel=kernel))
                self.assertEqual(list(self.run_root.iterdir()), [])

    def test_h03_08_report_log_digest_tamper_refused(self):
        request = ts.clock_launch_request(ts.PHASE_BY_NAME['in-horizon'], 'a' * 24, HOST_EPOCH, 'd' * 64)
        report = cq.guest_report(request, SYSID, good(), LOG)
        self.assertEqual(cq.validate_report(report, request, SYSID)[1], LOG)
        for change in ({'kernel_log_sha256': 'b' * 64}, {'kernel_log_bytes': 3}, {'nonce': 'c' * 24},
                       {'system_identifier': '9' * 19}, {'kernel_log_z': 'AAAA'}, {'extra': 1}):
            with self.subTest(change=change), self.assertRaises(cq.Unqualified):
                cq.validate_report(report | change, request, SYSID)


class GuestOperation(TestCase):
    def setUp(self):
        self.backend = Mock(spec=vm.GuestBackend)
        self.request = ts.clock_launch_request(ts.PHASE_BY_NAME['in-horizon'], 'a' * 24, HOST_EPOCH, 'd' * 64)
        self.backend.inputs.return_value = (self.request, None)
        self.backend.init.return_value = SYSID

    def test_h03_08_clock_journey_never_runs_adhika_cases_and_is_sealed(self):
        vm.journey(self.backend)
        names = [c[0] for c in self.backend.mock_calls]
        for forbidden in ('database', 'migrate', 'child'):
            self.assertNotIn(forbidden, names)
        self.assertEqual(names[-7:], ['start', 'clock_sample', 'stop', 'clock_report', 'publish', 'seal', 'poweroff'])

    def test_h03_08_stop_failure_prevents_clock_report(self):
        self.backend.stop.side_effect = vm.BootstrapBlocked('x')
        with self.assertRaises(vm.BootstrapBlocked):
            vm.journey(self.backend)
        self.backend.clock_report.assert_not_called()
        self.backend.publish.assert_not_called()

    def test_h03_08_clock_launch_frame_codec(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'e'
            path.write_bytes(bytes(ts.EVIDENCE_BYTES))
            with path.open('r+b') as handle:
                ts._write_frame(handle, 0, ts.CONTROL_BYTES, self.request)
            self.assertEqual(ts.read_launch_request(path), self.request)
            for bad in (self.request | {'operation': 'other'}, self.request | {'extra': 1},
                        {k: v for k, v in self.request.items() if k != 'nonce'},
                        self.request | {'phase': 'nope'}):
                with path.open('r+b') as handle:
                    ts._write_frame(handle, 0, ts.CONTROL_BYTES, bad)
                with self.subTest(bad=bad), self.assertRaises(target.TargetRefused):
                    ts.read_launch_request(path)

    def test_h03_08_backend_inputs_skips_fixture_validation_for_clock_request(self):
        backend = vm.GuestBackend()
        backend.source_inventory = {'f': 'a' * 64}
        with TemporaryDirectory() as tmp:
            evidence = Path(tmp) / 'e'
            evidence.write_bytes(bytes(ts.EVIDENCE_BYTES))
            with evidence.open('r+b') as handle:
                ts._write_frame(handle, 0, ts.CONTROL_BYTES, self.request)
            with patch.object(vm, 'verify_export', return_value={'f': 'a' * 64}), patch.object(vm, 'EVIDENCE', evidence), \
                    patch.object(vm.timeshift, 'guest_inputs') as inputs:
                self.assertEqual(backend.inputs(), (self.request, None))
            inputs.assert_not_called()

    def test_h03_08_clock_sample_requires_cluster_identity(self):
        backend = vm.GuestBackend()
        backend.psql = Mock(return_value='9999999999999999999|1943000000.5')
        with self.assertRaises(vm.BootstrapBlocked):
            backend.clock_sample(SYSID)
        backend.psql = Mock(return_value=SYSID + '|1943000000.5')
        with patch.object(vm.clock_qualification, 'sample', return_value={'ok': 1}) as sample:
            self.assertEqual(backend.clock_sample(SYSID), {'ok': 1})
        sample.assert_called_once_with(postgres=1943000000.5)
