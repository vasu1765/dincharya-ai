"""TEST-INFRA-01 future-date clock infrastructure qualification (owner-operated, read-only).

This is not Adhika acceptance and consumes no OD-09 grant. It runs on a
throwaway qcow2 overlay of the preserved prepared runtime (never the sealed
image and never the original), booted KVM-only with no NIC at each phase's
RTC base. Inside the guest, ``sample`` prints one JSON line of clock evidence.
On the host, ``check`` validates that line against the reviewed phase and the
host realtime/monotonic pairs recorded around the boot. Standard library only;
the guest command performs no writes and needs no network.

  guest:  python3 -I -B clock_qualification.py sample
  host:   python3 -B -m tools.uat.isolated.clock_qualification check --phase in-horizon \
              --sample SAMPLE.json --host-before R0 M0 --host-after R1 M1 --boot-seconds S
          python3 -B -m tools.uat.isolated.clock_qualification argv --phase in-horizon \
              --qemu Q --overlay OVERLAY.qcow2
"""
import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
import sys
import time

# Mirrors timeshift.PHASES (RTC base, half-open IST window). The host check
# imports timeshift when available and asserts these values are identical.
PHASE_RTC = {'out-of-horizon': '2030-07-15T03:30:00', 'in-horizon': '2031-08-03T03:30:00'}
TOLERANCE_SECONDS = 2.0
BOOT_ALLOWANCE_SECONDS = 600
WATCHDOG = re.compile(r'clocksource.*(unstable|watchdog|skew)|timekeeping watchdog', re.IGNORECASE)


def sample(root=Path('/')):
    """Guest side. Reads kernel, RTC and Python clocks plus clocksource state."""
    realtime = time.clock_gettime(time.CLOCK_REALTIME)
    rtc = int((root / 'sys/class/rtc/rtc0/since_epoch').read_text().strip())
    application = datetime.now(timezone.utc).timestamp()
    monotonic = time.clock_gettime(time.CLOCK_MONOTONIC)
    source = root / 'sys/devices/system/clocksource/clocksource0'
    cmdline = (root / 'proc/cmdline').read_text().split()
    return {'protocol': 1, 'guest_realtime': realtime, 'guest_rtc': rtc, 'application': application,
            'guest_monotonic': monotonic,
            'rtc_name': (root / 'sys/class/rtc/rtc0/name').read_text().strip(),
            'clocksource': (source / 'current_clocksource').read_text().strip(),
            'available_clocksources': (source / 'available_clocksource').read_text().split(),
            'no_kvmclock': 'no-kvmclock' in cmdline}


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


class Unqualified(RuntimeError):
    pass


def require(condition, reason):
    if not condition:
        raise Unqualified(reason)


def check(phase, value, host_before, host_after, boot_seconds, kernel_messages=''):
    """Host side. Returns a sanitized qualification record or raises Unqualified."""
    require(phase in PHASE_RTC, 'unknown phase')
    require(type(value) is dict and set(value) == {
        'protocol', 'guest_realtime', 'guest_rtc', 'application', 'guest_monotonic', 'rtc_name',
        'clocksource', 'available_clocksources', 'no_kvmclock'}, 'sample fields')
    require(value['protocol'] == 1 and all(_finite(value[k]) for k in (
        'guest_realtime', 'guest_rtc', 'application', 'guest_monotonic')), 'sample values')
    require(_finite(boot_seconds) and 0 < boot_seconds <= BOOT_ALLOWANCE_SECONDS, 'boot duration')
    base = datetime.fromisoformat(PHASE_RTC[phase]).replace(tzinfo=timezone.utc).timestamp()
    clocks = (value['guest_realtime'], value['guest_rtc'], value['application'])
    spread = max(clocks) - min(clocks)
    require(spread <= TOLERANCE_SECONDS, 'guest clocks disagree')
    # The emulated RTC started at the phase base; the guest cannot be earlier
    # than it, and not later than the host-observed boot duration plus tolerance.
    elapsed = value['guest_realtime'] - base
    require(-TOLERANCE_SECONDS <= elapsed <= boot_seconds + TOLERANCE_SECONDS,
            'guest realtime inconsistent with RTC base and boot duration')
    require(value['guest_monotonic'] <= boot_seconds + TOLERANCE_SECONDS, 'guest monotonic exceeds boot')
    require(value['no_kvmclock'] and value['clocksource'] != 'kvm-clock', 'kvm paravirtual clock active')
    require(value['rtc_name'] in ('rtc_cmos', 'rtc-cmos'), 'rtc0 is not the emulated CMOS RTC')
    watchdog = len([line for line in kernel_messages.splitlines() if WATCHDOG.search(line)])
    require(watchdog == 0, 'clocksource watchdog warnings present')
    (real0, mono0), (real1, mono1) = host_before, host_after
    require(all(_finite(x) for x in (real0, mono0, real1, mono1)), 'host clock pairs')
    drift = abs((real1 - real0) - (mono1 - mono0))
    require(mono1 >= mono0 and drift <= TOLERANCE_SECONDS, 'host realtime clock changed')
    require(mono1 - mono0 >= boot_seconds, 'boot duration exceeds host interval')
    separation_days = abs(value['guest_realtime'] - real0) / 86400
    require(separation_days >= 300, 'guest clock not separated from host')
    return {'phase': phase, 'spread_seconds': round(spread, 6), 'elapsed_from_rtc_base': round(elapsed, 3),
            'clocksource': value['clocksource'], 'host_drift_seconds': round(drift, 3),
            'host_separation_days': round(separation_days, 1), 'watchdog_lines': watchdog, 'qualified': True}


def qemu_argv(qemu, overlay, phase):
    """Attended serial-console variant of timeshift.qemu_argv: same machine, CPU, RTC; no NIC, no extra drives."""
    require(phase in PHASE_RTC and Path(qemu).is_absolute() and Path(overlay).is_absolute(), 'argv inputs')
    return [qemu, '-nodefaults', '-no-user-config', '-no-reboot', '-machine', 'q35', '-accel', 'kvm',
            '-cpu', 'host', '-smp', '2', '-m', '2048', '-rtc', f'base={PHASE_RTC[phase]},clock=vm,driftfix=none',
            '-nic', 'none', '-display', 'none', '-monitor', 'none', '-serial', 'stdio', '-parallel', 'none',
            '-drive', f'if=virtio,index=0,format=qcow2,file={overlay}']


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    modes = parser.add_subparsers(dest='mode', required=True)
    modes.add_parser('sample')
    checker = modes.add_parser('check')
    checker.add_argument('--phase', required=True, choices=sorted(PHASE_RTC))
    checker.add_argument('--sample', required=True, type=Path)
    checker.add_argument('--kernel-messages', type=Path, help='guest dmesg text copied from the console')
    checker.add_argument('--host-before', nargs=2, type=float, required=True, metavar=('REALTIME', 'MONOTONIC'))
    checker.add_argument('--host-after', nargs=2, type=float, required=True, metavar=('REALTIME', 'MONOTONIC'))
    checker.add_argument('--boot-seconds', type=float, required=True)
    argv_mode = modes.add_parser('argv')
    argv_mode.add_argument('--phase', required=True, choices=sorted(PHASE_RTC))
    argv_mode.add_argument('--qemu', required=True)
    argv_mode.add_argument('--overlay', required=True)
    args = parser.parse_args(argv)
    try:
        if args.mode == 'sample':
            print(json.dumps(sample(), sort_keys=True))
        elif args.mode == 'argv':
            print(json.dumps(qemu_argv(args.qemu, args.overlay, args.phase)))
        else:
            messages = args.kernel_messages.read_text() if args.kernel_messages else ''
            print(json.dumps(check(args.phase, json.loads(args.sample.read_text()), args.host_before,
                                   args.host_after, args.boot_seconds, messages), sort_keys=True))
    except (Unqualified, OSError, ValueError) as exc:
        print('UNQUALIFIED: ' + (str(exc) if isinstance(exc, Unqualified) else 'input error'), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
