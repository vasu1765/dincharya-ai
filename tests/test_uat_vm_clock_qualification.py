"""Offline contracts for the owner-operated future-date clock qualification (no QEMU, no guest)."""
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from tools.uat.isolated import clock_qualification as cq


def base(phase):
    return datetime.fromisoformat(cq.PHASE_RTC[phase]).replace(tzinfo=timezone.utc).timestamp()


def good(phase='in-horizon', offset=40.0):
    t = base(phase) + offset
    return {'protocol': 2, 'guest_realtime': t, 'guest_rtc': int(t), 'application': t + 0.01, 'postgres': t + 0.02,
            'guest_monotonic': offset + 5, 'guest_monotonic_end': offset + 5.5, 'rtc_name': 'rtc_cmos',
            'clocksource': 'tsc', 'available_clocksources': ['tsc', 'hpet', 'acpi_pm'], 'no_kvmclock': True,
            'cpu_flags': ['constant_tsc', 'hypervisor', 'nonstop_tsc', 'tsc']}


NONCE = 'a' * 24


def kmsg(extra=(), count=30, phase='in-horizon', nonce=NONCE, cmdline='root=/dev/vda1 no-kvmclock', end=True):
    lines = ['6,0,0,-;Linux version 6.1.0 (debian)', f'6,1,5,-;Command line: {cmdline}']
    lines += [f'6,{i},{i * 10},-;boot message {i}' for i in range(2, count)]
    lines += [f'6,{count + i},{(count + i) * 10},-;{text}' for i, text in enumerate(extra)]
    if end:
        n = count + len(extra)
        lines.append(f'14,{n},{n * 10},-;dincharya-uat: kmsg-end phase={phase} nonce={nonce}')
    return '\n'.join(lines) + '\n'


LOG = kmsg()


HOST = ((1_797_000_000.0, 100.0), (1_797_000_120.0, 220.0))


class PhaseMirror(TestCase):
    def test_rtc_bases_identical_to_timeshift(self):
        from tools.uat.isolated import timeshift
        self.assertEqual({p.name: p.rtc_base.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S')
                          for p in timeshift.PHASES}, cq.PHASE_RTC)


class Check(TestCase):
    def test_qualified_record(self):
        record = cq.check('in-horizon', good(), *HOST, boot_seconds=90, kernel_log=LOG, nonce=NONCE)
        self.assertTrue(record['qualified'])
        self.assertEqual(record['clocksource'], 'tsc')
        self.assertGreater(record['host_separation_days'], 300)

    def test_each_failure_is_unqualified(self):
        cases = {
            'disagree': (dict(good(), application=good()['guest_realtime'] + 5), {}),
            'before base': (dict(good(offset=-10), guest_rtc=int(base('in-horizon') - 10)), {}),
            'after boot': (good(offset=500), {}),
            'kvmclock': (dict(good(), clocksource='kvm-clock'), {}),
            'no flag': (dict(good(), no_kvmclock=False), {}),
            'rtc': (dict(good(), rtc_name='rtc-efi'), {}),
            'extra field': (dict(good(), extra=1), {}),
            'non-finite': (dict(good(), application=float('nan')), {}),
            'wrong phase': (good('out-of-horizon'), {}),
            'watchdog': (good(), {'kernel_messages': kmsg(['clocksource: timekeeping watchdog on CPU1: Marking clocksource tsc as unstable'])}),
            'host stepped': (good(), {'host_after': (1_797_000_200.0, 220.0)}),
        }
        for name, (value, extra) in cases.items():
            with self.subTest(name), self.assertRaises(cq.Unqualified):
                cq.check('in-horizon', value, extra.get('host_before', HOST[0]), extra.get('host_after', HOST[1]),
                         90, extra.get('kernel_messages', LOG), nonce=NONCE)

    def test_argv_is_nicless_kvm_with_phase_rtc(self):
        argv = cq.qemu_argv('/usr/bin/qemu-system-x86_64', '/owner/overlay.qcow2', 'out-of-horizon')
        self.assertIn('base=2030-07-15T03:30:00,clock=vm,driftfix=none', argv)
        self.assertEqual(argv[argv.index('-nic') + 1], 'none')
        self.assertEqual(argv.count('-drive'), 1)
        with self.assertRaises(cq.Unqualified):
            cq.qemu_argv('qemu', '/o.qcow2', 'in-horizon')


class Sample(TestCase):
    def test_guest_sample_reads_only_expected_files(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            rtc = root / 'sys/class/rtc/rtc0'
            rtc.mkdir(parents=True)
            (rtc / 'since_epoch').write_text('1943058600\n')
            (rtc / 'name').write_text('rtc_cmos\n')
            source = root / 'sys/devices/system/clocksource/clocksource0'
            source.mkdir(parents=True)
            (source / 'current_clocksource').write_text('tsc\n')
            (source / 'available_clocksource').write_text('tsc hpet acpi_pm\n')
            (root / 'proc').mkdir()
            (root / 'proc/cmdline').write_text('BOOT_IMAGE=/vmlinuz root=/dev/vda1 ro no-kvmclock\n')
            (root / 'proc/cpuinfo').write_text('processor\t: 0\nflags\t\t: fpu tsc constant_tsc nonstop_tsc hypervisor\n')
            value = cq.sample(root)
        self.assertEqual(value['guest_rtc'], 1943058600)
        self.assertTrue(value['no_kvmclock'])
        self.assertEqual(value['cpu_flags'], ['constant_tsc', 'hypervisor', 'nonstop_tsc', 'tsc'])
        self.assertEqual(value['clocksource'], 'tsc')
