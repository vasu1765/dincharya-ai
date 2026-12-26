"""TEST-INFRA clock qualification for the future-date VM (owner-operated, read-only).

This is not Adhika acceptance and consumes no OD-09 grant. Two modes:

* Automated (preferred): ``run`` verifies the sealed image SHA-256, creates a fresh qcow2
  overlay with ``qemu-img`` (never pre-existing, removed afterwards), writes a
  ``clock-qualification`` launch frame and boots the SAME sealed vm_bootstrap journey
  without login at each phase RTC base. The guest samples SQL/Python/realtime/RTC/monotonic
  clocks, clocksource, CPU flags and the complete kernel log, stops PostgreSQL cleanly and
  publishes a sealed report that the host accepts only under the timeshift H03-06 rules.
* Attended: guest ``sample`` and host ``check`` remain usable on a throwaway overlay.

  host:   python3 -B -m tools.uat.isolated.clock_qualification run --qemu Q --qemu-img I \
              --image IMG --image-sha256 H --input-image INP --input-sha256 H --run-root DIR
  guest:  python3 -I -B clock_qualification.py sample [--psql-socket DIR]
  host:   python3 -B -m tools.uat.isolated.clock_qualification check --phase in-horizon \
              --sample SAMPLE.json --kernel-log LOG.txt --host-before R0 M0 --host-after R1 M1 \
              --boot-seconds S

All QEMU and qemu-img calls go through an injectable runner and never through a shell.
"""
import argparse
import base64
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import time
import zlib

# Mirrors timeshift.PHASES (RTC base, half-open IST window); a test asserts identity.
PHASE_RTC = {'out-of-horizon': '2030-07-15T03:30:00', 'in-horizon': '2031-08-03T03:30:00'}
PROTOCOL = 2
OPERATION = 'clock-qualification'
TOLERANCE_SECONDS = 2.0
BOOT_ALLOWANCE_SECONDS = 600
PHASE_SECONDS = 420
OVERALL_SECONDS = 900
TOOL_SECONDS = 30
MIN_KERNEL_RECORDS = 20
MAX_LOG_BYTES = 4 * 1024 * 1024
REQUIRED_TSC_FLAGS = ('constant_tsc', 'nonstop_tsc')
TSC_FLAGS = frozenset(REQUIRED_TSC_FLAGS) | {'tsc', 'tsc_reliable', 'tsc_known_freq', 'hypervisor'}
SAMPLE_FIELDS = {'protocol', 'guest_realtime', 'guest_rtc', 'application', 'postgres', 'guest_monotonic',
                 'guest_monotonic_end', 'rtc_name', 'clocksource', 'available_clocksources', 'no_kvmclock',
                 'cpu_flags'}
SAFE_PATH = re.compile(r'/[A-Za-z0-9_./-]+')
DIGEST = re.compile(r'[0-9a-f]{64}')
# Informational watchdog lines that report a successful (retried) or skipped check, not instability.
WATCHDOG_BENIGN = re.compile(r'clocksource: (Long readout interval, skipping watchdog check|'
                             r'timekeeping watchdog on CPU\d+: \S+ retried \d+ times before success)')
WATCHDOG = re.compile(
    r'clocksource.*(unstable|watchdog|skew|insane|marking)|timekeeping watchdog|'
    r'(tsc|clock\w*).*(unstable|skew)|marking (tsc|clocksource)', re.IGNORECASE)
KMSG = re.compile(r'(0|[1-9][0-9]*),(0|[1-9][0-9]*),(0|[1-9][0-9]*),([-a-z]*);(.*)')


class Unqualified(RuntimeError):
    pass


def require(condition, reason):
    if not condition:
        raise Unqualified(reason)


def safe_path(value, what='path'):
    """Absolute literal path: no ',' (QEMU option delimiter), control characters, '..' or aliases."""
    require(isinstance(value, str) and SAFE_PATH.fullmatch(value) and os.path.normpath(value) == value
            and '..' not in Path(value).parts, f'unsafe {what}')
    return value


def _finite(value):
    """Exact JSON number types only: a bool is not an int here."""
    return type(value) in (int, float) and math.isfinite(value)


def _string_list(value, *, allowed=None):
    return (type(value) is list and all(type(item) is str and item for item in value)
            and len(set(value)) == len(value) and (allowed is None or set(value) <= allowed))


# Guest side.

def sentinel_text(phase, nonce):
    return f'dincharya-uat: kmsg-end phase={phase} nonce={nonce}'


def read_kmsg(path='/dev/kmsg', sentinel=None):
    """Complete kernel ring buffer from the first record; /dev/kmsg yields one record per read.
    With ``sentinel`` the read ends at the record carrying that exact message (never beyond it)."""
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    chunks = []
    try:
        while True:
            try:
                data = os.read(fd, 65536)
            except BlockingIOError:
                break
            if not data:
                break
            chunks.append(data)
            if sentinel is not None and data.split(b'\n', 1)[0].endswith((';' + sentinel).encode()):
                break
    finally:
        os.close(fd)
    return b''.join(chunks).decode('utf-8', 'replace')


def collect_kernel_log(request, path='/dev/kmsg'):
    """Guest: emit an end sentinel bound to this phase and nonce, then read the whole log up to it."""
    sentinel = sentinel_text(request['phase'], request['nonce'])
    fd = os.open(path, os.O_WRONLY)
    try:
        os.write(fd, ('<6>' + sentinel + '\n').encode())
    finally:
        os.close(fd)
    return read_kmsg(path, sentinel)


def sample(root=Path('/'), postgres=None):
    """Guest side. Reads kernel, RTC and Python clocks plus clocksource state; no writes."""
    realtime = time.clock_gettime(time.CLOCK_REALTIME)
    rtc = int((root / 'sys/class/rtc/rtc0/since_epoch').read_text().strip())
    application = datetime.now(timezone.utc).timestamp()
    monotonic = time.clock_gettime(time.CLOCK_MONOTONIC)
    source = root / 'sys/devices/system/clocksource/clocksource0'
    cmdline = (root / 'proc/cmdline').read_text().split()
    flags = set()
    for line in (root / 'proc/cpuinfo').read_text().splitlines():
        if line.startswith('flags'):
            flags = set(line.split(':', 1)[1].split())
            break
    return {'protocol': PROTOCOL, 'guest_realtime': realtime, 'guest_rtc': rtc, 'application': application,
            'postgres': postgres, 'guest_monotonic': monotonic,
            'guest_monotonic_end': time.clock_gettime(time.CLOCK_MONOTONIC),
            'rtc_name': (root / 'sys/class/rtc/rtc0/name').read_text().strip(),
            'clocksource': (source / 'current_clocksource').read_text().strip(),
            'available_clocksources': (source / 'available_clocksource').read_text().split(),
            'no_kvmclock': 'no-kvmclock' in cmdline, 'cpu_flags': sorted(flags & TSC_FLAGS)}


def guest_report(request, system_identifier, value, kernel_log):
    """Sealed-journey report body. The log is carried whole (compressed) so the host can judge it."""
    raw = kernel_log.encode('utf-8')
    return {'operation': OPERATION, 'phase': request['phase'], 'nonce': request['nonce'],
            'system_identifier': system_identifier, 'sample': value,
            'kernel_log_z': base64.b64encode(zlib.compress(raw, 9)).decode('ascii'),
            'kernel_log_sha256': hashlib.sha256(raw).hexdigest(), 'kernel_log_bytes': len(raw)}


# Host side: judgement.

CMDLINE = re.compile(r'(?:Kernel command line|Command line): (.*)')
SWITCH = re.compile(r'clocksource: Switched to clocksource (\S+)$')
SENTINEL = re.compile(r'dincharya-uat: kmsg-end phase=(\S+) nonce=([0-9a-f]{12,24})')


def analyze_kernel_log(text, phase, nonce):
    """Require the complete log from boot start to this run's end sentinel and reject watchdog/unstable/skew
    evidence. Boundaries: sequence 0 is the 'Linux version' boot record; the last record is the guest's sentinel
    carrying this phase and nonce, so a log cut anywhere before it (dropping later warnings) cannot qualify."""
    require(isinstance(text, str) and text.strip(), 'kernel log missing or empty')
    # Records are newline-terminated; a final record without its newline is a truncated log.
    require(text.endswith('\n'), 'kernel log ends inside a record')
    expected, records, watchdog, stamp = 0, [], 0, -1
    for line in text.split('\n')[:-1]:  # never str.splitlines(): it also splits on U+2028, \x0c, \x85
        if line.startswith(' '):
            require(records, 'kernel log continuation before the first record')
            continue  # dictionary continuation of the preceding record
        match = KMSG.fullmatch(line)
        require(match is not None, 'kernel log record malformed')
        require(int(match[2]) == expected, 'kernel log truncated or discontinuous')
        require(int(match[3]) >= stamp, 'kernel log timestamps go backwards')
        stamp = int(match[3])
        expected += 1
        records.append(match[5])
        if WATCHDOG.search(match[5]) and not WATCHDOG_BENIGN.match(match[5]):
            watchdog += 1
    require(len(records) >= MIN_KERNEL_RECORDS, 'kernel log too short')
    require(records[0].startswith('Linux version'), 'kernel log does not start at boot')
    lines = [m[1] for m in (CMDLINE.fullmatch(r) for r in records) if m]
    # Real kernels emit both "Command line:" and "Kernel command line:"; accept one record of each kind, identical.
    kinds = [r.split(':', 1)[0] for r in records if CMDLINE.fullmatch(r)]
    require(lines and len(kinds) == len(set(kinds)) and len(set(lines)) == 1,
            'kernel command line missing, repeated or inconsistent')
    tokens = lines[0].split()
    require(tokens.count('no-kvmclock') == 1, 'no-kvmclock missing from the kernel command line')
    require(all(t == 'clocksource=tsc' for t in tokens if t.startswith('clocksource=')),
            'conflicting clocksource= on the kernel command line')
    end = SENTINEL.fullmatch(records[-1])
    require(end is not None and end[1] == phase and end[2] == nonce
            and sum(1 for r in records if r.startswith('dincharya-uat: kmsg-end')) == 1,
            'kernel log lacks its end sentinel (truncated)')
    switches = [m[1] for m in (SWITCH.fullmatch(r) for r in records) if m]
    require(all(name != 'kvm-clock' for name in switches) and (not switches or switches[-1] == 'tsc'),
            'kernel log does not end on the tsc clocksource')
    require(watchdog == 0, 'clocksource watchdog warnings present')
    return {'records': len(records), 'watchdog_lines': watchdog}


def check(phase, value, host_before, host_after, boot_seconds, kernel_log, *, nonce, emulated=False):
    """Host side. Returns a sanitized qualification record or raises Unqualified.

    ``emulated``: QEMU TCG with -icount. Its TSC, RTC and timers all derive from one counted virtual clock, and TCG cannot
    advertise the hardware nonstop_tsc bit, so that one flag must be absent instead of present. Nothing else changes."""
    require(phase == 'normal' or phase in PHASE_RTC, 'unknown phase')
    require(type(value) is dict and set(value) == SAMPLE_FIELDS, 'sample fields')
    require(type(value['protocol']) is int and value['protocol'] == PROTOCOL and all(_finite(value[k]) for k in (
        'guest_realtime', 'application', 'postgres', 'guest_monotonic', 'guest_monotonic_end'))
        and type(value['guest_rtc']) is int, 'sample values')
    require(value['no_kvmclock'] is True and type(value['rtc_name']) is str and type(value['clocksource']) is str
            and _string_list(value['available_clocksources']) and _string_list(value['cpu_flags'], allowed=TSC_FLAGS),
            'sample field types')
    require(_finite(boot_seconds) and 0 < boot_seconds <= BOOT_ALLOWANCE_SECONDS, 'boot duration')
    if phase == 'normal':
        require(type(host_before) in (tuple, list) and len(host_before) == 2 and _finite(host_before[0]),
                'normal clock needs the host launch epoch')
        base = host_before[0]
    else:
        base = datetime.fromisoformat(PHASE_RTC[phase]).replace(tzinfo=timezone.utc).timestamp()
    clocks = (value['guest_realtime'], value['guest_rtc'], value['application'], value['postgres'])
    spread = max(clocks) - min(clocks)
    require(spread <= TOLERANCE_SECONDS, 'guest clocks (SQL, Python, realtime, RTC) disagree')
    elapsed = value['guest_realtime'] - base
    require(-TOLERANCE_SECONDS <= elapsed <= boot_seconds + TOLERANCE_SECONDS,
            'guest realtime inconsistent with RTC base and boot duration')
    require(0 < value['guest_monotonic'] <= value['guest_monotonic_end'], 'guest monotonic clock not strictly positive and monotonic')
    require(value['guest_monotonic_end'] <= boot_seconds + TOLERANCE_SECONDS, 'guest monotonic exceeds boot')
    require(value['clocksource'] == 'tsc'
            and 'tsc' in value['available_clocksources'], 'clocksource is not exactly tsc and available')
    if emulated:
        require('constant_tsc' in value['cpu_flags'] and 'nonstop_tsc' not in value['cpu_flags'],
                'CPU flags are not those of the emulated guest')
    else:
        require(all(f in value['cpu_flags'] for f in REQUIRED_TSC_FLAGS),
                'constant_tsc/nonstop_tsc CPU flags missing')
    # sysfs prints '<driver> <device>' (e.g. 'rtc_cmos 00:00'); the driver identifies the emulated CMOS RTC.
    require(value['rtc_name'].split()[:1] in (['rtc_cmos'], ['rtc-cmos']), 'rtc0 is not the emulated CMOS RTC')
    log = analyze_kernel_log(kernel_log, phase, nonce)
    require(all(type(pair) in (tuple, list) and len(pair) == 2 for pair in (host_before, host_after)), 'host clock pairs')
    (real0, mono0), (real1, mono1) = host_before, host_after
    require(all(_finite(x) for x in (real0, mono0, real1, mono1)), 'host clock pairs')
    drift = abs((real1 - real0) - (mono1 - mono0))
    require(mono1 >= mono0 and drift <= TOLERANCE_SECONDS, 'host realtime clock changed')
    require(mono1 - mono0 >= boot_seconds, 'boot duration exceeds host interval')
    separation_days = abs(value['guest_realtime'] - real0) / 86400
    if phase == 'normal':
        require(real0 - TOLERANCE_SECONDS <= min(clocks) <= max(clocks) <= real1 + TOLERANCE_SECONDS,
                'normal guest clocks outside host boot interval')
    else:
        require(separation_days >= 300, 'guest clock not separated from host')
    return {'phase': phase, 'spread_seconds': round(spread, 6), 'elapsed_from_rtc_base': round(elapsed, 3),
            'clocksource': value['clocksource'], 'host_drift_seconds': round(drift, 3),
            'host_separation_days': round(separation_days, 1), 'kernel_records': log['records'],
            'watchdog_lines': log['watchdog_lines'], 'qualified': True}


def validate_report(report, request, system_identifier):
    """Binding and log integrity of a sealed clock-qualification report. Returns (sample, kernel_log)."""
    require(type(report) is dict and set(report) == {'operation', 'phase', 'nonce', 'system_identifier', 'sample',
                                                     'kernel_log_z', 'kernel_log_sha256', 'kernel_log_bytes'},
            'report fields')
    require(report['operation'] == OPERATION == request.get('operation') and report['phase'] == request['phase']
            and report['nonce'] == request['nonce'] and report['system_identifier'] == system_identifier,
            'report binding differs')
    require(isinstance(report['kernel_log_z'], str) and isinstance(report['kernel_log_sha256'], str)
            and type(report['kernel_log_bytes']) is int, 'kernel log fields')
    try:
        engine = zlib.decompressobj()
        raw = engine.decompress(base64.b64decode(report['kernel_log_z'], validate=True), MAX_LOG_BYTES)
        require(not engine.unconsumed_tail and engine.eof, 'kernel log truncated or oversized')
    except (ValueError, zlib.error) as exc:
        raise Unqualified('kernel log undecodable') from exc
    require(len(raw) == report['kernel_log_bytes'] and raw and
            hashlib.sha256(raw).hexdigest() == report['kernel_log_sha256'], 'kernel log digest differs')
    return report['sample'], raw.decode('utf-8', 'replace')


# Host side: media and QEMU.

def qemu_argv(qemu, overlay, phase):
    """Attended serial-console variant: same machine, CPU, RTC; no NIC, one drive."""
    require(phase in PHASE_RTC, 'unknown phase')
    safe_path(qemu, 'qemu path')
    safe_path(overlay, 'overlay path')
    return [qemu, '-nodefaults', '-no-user-config', '-no-reboot', '-machine', 'q35', '-accel', 'kvm',
            '-cpu', 'host,+invtsc', '-smp', '2', '-m', '2048', '-rtc', f'base={PHASE_RTC[phase]},clock=vm,driftfix=none',
            '-nic', 'none', '-display', 'none', '-monitor', 'none', '-serial', 'stdio', '-parallel', 'none',
            '-drive', f'if=virtio,index=0,format=qcow2,file={overlay}']


def sealed_qemu_argv(qemu, overlay, input_image, evidence, phase, *, qmp, bios):
    """Canonical sealed-image invocation (identical drive layout and RTC to timeshift.qemu_argv)."""
    require(phase in PHASE_RTC, 'unknown phase')
    paths = [safe_path(p, 'drive path') for p in (overlay, input_image, evidence)]
    require(len(set(paths)) == 3, 'drive paths must be distinct')
    safe_path(qemu, 'qemu path')
    safe_path(bios, 'firmware path')
    safe_path(qmp, 'qmp socket path')
    require(len(qmp.encode()) <= 100, 'qmp socket path too long')
    return [qemu, '-nodefaults', '-no-user-config', '-no-reboot', '-machine', 'q35', '-accel', 'kvm',
            '-cpu', 'host,+invtsc', '-smp', '2', '-m', '2048', '-bios', bios,
            '-rtc', f'base={PHASE_RTC[phase]},clock=vm,driftfix=none',
            '-nic', 'none', '-display', 'none', '-monitor', 'none', '-qmp', f'unix:{qmp},server=on,wait=off',
            '-serial', 'none', '-parallel', 'none',
            '-drive', f'if=virtio,index=0,format=qcow2,file={paths[0]}',
            '-drive', f'if=virtio,index=1,format=raw,readonly=on,file={paths[1]}',
            '-drive', f'if=virtio,index=2,format=raw,file={paths[2]}']


def check_overlay_chain(info_json, overlay, image):
    """Parse ``qemu-img info --output=json --backing-chain``: exactly overlay -> exact standalone image."""
    try:
        chain = json.loads(info_json)
    except ValueError as exc:
        raise Unqualified('qemu-img info output is not JSON') from exc
    require(isinstance(chain, list) and len(chain) == 2 and all(isinstance(e, dict) for e in chain),
            'unexpected qcow2 backing chain')
    top, base = chain
    require([top.get('filename'), base.get('filename')] == [overlay, image]
            and top.get('format') == 'qcow2' and base.get('format') == 'qcow2', 'unexpected qcow2 chain files')
    require(top.get('backing-filename') == image and top.get('full-backing-filename') == image
            and top.get('backing-filename-format') == 'qcow2', 'overlay backing path or format differs')
    for entry in chain:
        details = (entry.get('format-specific') or {}).get('data') or {}
        require('data-file' not in details and not details.get('corrupt', False), 'unexpected qcow2 metadata')
    require(not any(k in base for k in ('backing-filename', 'full-backing-filename', 'backing-filename-format')),
            'sealed image must be standalone')
    return True


class SubprocessRunner:
    """Production runner. Tests inject a fake with the same two methods."""
    env = {'PATH': '/usr/bin:/bin', 'LC_ALL': 'C'}

    def tool(self, argv, timeout=TOOL_SECONDS):
        try:
            return subprocess.run(argv, check=True, capture_output=True, text=True, timeout=timeout,
                                  stdin=subprocess.DEVNULL, cwd='/', env=self.env).stdout
        except (OSError, subprocess.SubprocessError) as exc:
            raise Unqualified('host tool failed: ' + Path(argv[0]).name) from exc

    def qmp(self, path, process, drives):
        """Open the private QMP witness bound to this exact process and its three media."""
        return _import_timeshift().qmp_witness.QmpWitness(path, process.pid, drives).open(
            alive=lambda: process.poll() is None)

    def start(self, argv):
        return subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, cwd='/', env=self.env)


def _regular(path, what):
    safe_path(path, what)
    info = os.lstat(path)
    require(stat.S_ISREG(info.st_mode), f'{what} must be a regular file')
    return info


def _import_timeshift():
    from . import timeshift  # lazy: the guest `sample` path must stay standard-library only
    return timeshift


def qualification_verdict(records, *, include_normal=False):
    """Both phases are mandatory: a single phase, a missing phase or a repeated cluster never qualifies."""
    require(type(records) is list and [r.get('phase') if type(r) is dict else None for r in records] ==
            (['normal', *PHASE_RTC] if include_normal else list(PHASE_RTC)), 'required phases missing or out of order')
    require(all(r.get('qualified') is True for r in records), 'a phase is not qualified')
    require(len({r.get('system_identifier') for r in records}) == len(records), 'database cluster reused between phases')
    for record in records:
        artifacts = record.get('artifacts')
        require(type(artifacts) is dict and set(artifacts) == set(_import_timeshift().ARTIFACTS)
                and all(type(v) is str and DIGEST.fullmatch(v) for v in artifacts.values())
                and all(type(record.get(k)) is str and DIGEST.fullmatch(record[k])
                        for k in ('overlay_sha256', 'evidence_blank_sha256', 'binding')),
                'qualification evidence omits artifact hashes')
        require(record.get('shutdown') == 'guest-shutdown', 'qualification evidence lacks the guest shutdown event')
    return records


def run(*, qemu, qemu_img, bios, bios_sha256, image, image_sha256, input_image, input_sha256, run_root,
        phases=None, runner=None, boundary=None, artifact_check=None, clock=time, include_normal=False):
    """Automated qualification of the sealed image; both phases serial, no retries, own media only."""
    ts = _import_timeshift()
    runner = runner or SubprocessRunner()
    (boundary or ts._check_host_boundary)()
    artifact_check = artifact_check or ts.protected_artifact
    require(phases is None or list(phases) == list(PHASE_RTC), 'both phases are mandatory and in order')
    phases = ['normal', *PHASE_RTC] if include_normal else list(PHASE_RTC)
    for tool, label in ((qemu, 'qemu'), (qemu_img, 'qemu-img'), (bios, 'firmware')):
        info = _regular(tool, label)
        artifact_check(Path(tool))
        require(info.st_nlink == 1, f'{label} must have one filesystem link')
    require(isinstance(bios_sha256, str) and DIGEST.fullmatch(bios_sha256)
            and ts.file_digest(Path(bios)) == bios_sha256, 'firmware SHA-256 differs from the pin')
    image_info, input_info = _regular(image, 'image'), _regular(input_image, 'input image')
    require(os.path.samestat(image_info, input_info) is False, 'image and input must be distinct files')
    for path, pin, info in ((image, image_sha256, image_info), (input_image, input_sha256, input_info)):
        require(isinstance(pin, str) and DIGEST.fullmatch(pin), 'media SHA-256 pin malformed')
        artifact_check(Path(path))
        require(info.st_nlink == 1, 'media must have one filesystem link')
        require(ts.file_digest(Path(path)) == pin, 'media SHA-256 differs from the pin')
    root = safe_path(run_root, 'run root')
    info = os.lstat(root)
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.geteuid() and not info.st_mode & 0o077
            and not any(Path(root).iterdir()), 'run root must be an empty private directory owned by the launcher')
    provisioning = ts.Provisioning(qemu_binary=qemu, qemu_img=qemu_img, bios=bios, bios_sha256=bios_sha256,
                                   guest_image=image, guest_image_sha256=image_sha256,
                                   input_image=input_image, input_image_sha256=input_sha256, run_root=root)
    digests = ts.media_digests(provisioning)
    require(digests['image'] == image_sha256 and digests['input'] == input_sha256 and digests['bios'] == bios_sha256,
            'media SHA-256 differs from the pin')
    started = clock.monotonic()
    records, identities = [], {}
    for name in phases:
        record = _run_phase(ts, name, provisioning, digests, runner, clock, started)
        # Each phase boots a fresh cluster; a repeated system identifier means a reused or replayed database.
        require(record['system_identifier'] not in identities, 'database cluster reused between phases')
        identities[record['system_identifier']] = name
        records.append(record)
    return qualification_verdict(records, include_normal=include_normal)


def _run_phase(ts, name, provisioning, digests, runner, clock, started):
    if name == 'normal':
        # Infrastructure only. This phase has no calendar window or application cases.
        phase = ts.Phase(name, datetime.fromtimestamp(clock.time(), timezone.utc), (), ())
    else:
        phase = ts.PHASE_BY_NAME[name]
    qemu, qemu_img, image, input_image = (provisioning.qemu_binary, provisioning.qemu_img,
                                          provisioning.guest_image, provisioning.input_image)
    directory = os.path.join(provisioning.run_root, name)
    overlay, evidence = os.path.join(directory, 'root.qcow2'), os.path.join(directory, 'evidence.raw')
    qmp = os.path.join(directory, 'qmp.sock')
    os.mkdir(directory, 0o700)
    owned = os.lstat(directory)
    process = witness = None
    try:
        require(not os.path.lexists(overlay), 'overlay already exists')
        if name == 'normal':
            argv = ts.qemu_argv(provisioning, phase)
        else:
            argv = sealed_qemu_argv(qemu, overlay, input_image, evidence, name, qmp=qmp, bios=provisioning.bios)
        try:
            ts.validate_argv(argv, provisioning, phase)  # exactly the canonical timeshift invocation
        except Exception as exc:
            raise Unqualified('QEMU argv differs from the canonical phase command') from exc
        runner.tool([qemu_img, 'create', '-f', 'qcow2', '-F', 'qcow2', '-b', image, overlay])
        check_overlay_chain(runner.tool([qemu_img, 'info', '--output=json', '--backing-chain', overlay]),
                            overlay, image)
        overlay_sha = ts.file_digest(Path(overlay))
        with open(evidence, 'xb') as handle:
            handle.truncate(ts.EVIDENCE_BYTES)
        ts.ensure_blank_evidence(evidence)
        binding = ts.phase_binding(phase, argv, digests, overlay_sha)
        request = ts.clock_launch_request(phase, os.urandom(12).hex(), clock.time(), binding)
        with open(evidence, 'r+b') as handle:
            ts._write_frame(handle, 0, ts.CONTROL_BYTES, request)
        deadline = min(started + OVERALL_SECONDS - 60, clock.monotonic() + PHASE_SECONDS)
        require(deadline > clock.monotonic(), 'deadline expired before QEMU start')
        before = (clock.time(), clock.monotonic())
        process = runner.start(argv)
        drives = ts.expected_drives(provisioning, phase)
        witness = runner.qmp(qmp, process, drives)
        try:
            status = process.wait(timeout=max(0, deadline - clock.monotonic()))
        except subprocess.TimeoutExpired as exc:
            process.kill()
            process.wait(timeout=15)
            raise Unqualified('QEMU did not exit by itself within the deadline') from exc
        after = (clock.time(), clock.monotonic())
        shutdown = witness.finish()
        exit_witness = ts.witness_exit(process, status, evidence, request, shutdown, drives)
        report, sysid = ts.read_sealed_evidence(process, evidence, request)
        value, log = validate_report(report, request, sysid)
        result = check(name, value, before, after, after[1] - before[1], log, nonce=request['nonce']) | {
            'system_identifier': sysid, 'shutdown': shutdown['shutdown'],
            'qmp_events': shutdown['events']}
        # Recompute the binding from the artifacts as they are now; the guest sealed the request carrying it.
        current = ts.media_digests(provisioning)
        ts.confirm_witness(exit_witness, evidence, request, ts.phase_binding(phase, argv, current, overlay_sha))
        return result | ts.artifact_record(current, overlay_sha, binding)
    finally:
        if witness is not None:
            witness.close()
        # Reap the guest first (bounded); only then may the disposable media go.
        ts.reap_process(process)
        current = os.lstat(directory)
        if stat.S_ISDIR(current.st_mode) and (current.st_dev, current.st_ino) == (owned.st_dev, owned.st_ino):
            # Consumed or failed evidence can never be accepted afterwards, even when the media is retained.
            ts.invalidate_evidence(evidence, owned)
            if process is None or process.poll() is not None:
                shutil.rmtree(directory)


def sql_epoch(socket_dir, runner=None):
    """Guest attended helper: PostgreSQL clock_timestamp as epoch seconds over the Unix socket."""
    runner = runner or SubprocessRunner()
    safe_path(socket_dir, 'socket directory')
    out = runner.tool(['/opt/pg17/bin/psql', '-X', '-At', '-w', '-U', 'postgres', '-h', socket_dir, '-d', 'postgres',
                       '-c', 'SELECT extract(epoch FROM clock_timestamp())'])
    return float(out.strip())


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    modes = parser.add_subparsers(dest='mode', required=True)
    sampler = modes.add_parser('sample')
    sampler.add_argument('--psql-socket', help='socket directory of the local PostgreSQL for the SQL clock')
    checker = modes.add_parser('check')
    checker.add_argument('--phase', required=True, choices=sorted(PHASE_RTC))
    checker.add_argument('--sample', required=True, type=Path)
    checker.add_argument('--kernel-log', required=True, type=Path, help='complete /dev/kmsg text from boot start')
    checker.add_argument('--host-before', nargs=2, type=float, required=True, metavar=('REALTIME', 'MONOTONIC'))
    checker.add_argument('--host-after', nargs=2, type=float, required=True, metavar=('REALTIME', 'MONOTONIC'))
    checker.add_argument('--boot-seconds', type=float, required=True)
    checker.add_argument('--nonce', required=True, help='nonce of the end sentinel record in the kernel log')
    argv_mode = modes.add_parser('argv')
    argv_mode.add_argument('--phase', required=True, choices=sorted(PHASE_RTC))
    argv_mode.add_argument('--qemu', required=True)
    argv_mode.add_argument('--overlay', required=True)
    runner = modes.add_parser('run')
    for flag in ('qemu', 'qemu-img', 'bios', 'bios-sha256', 'image', 'image-sha256', 'input-image', 'input-sha256',
                 'run-root'):
        runner.add_argument('--' + flag, required=True)
    runner.add_argument('--include-normal', action='store_true', help='boot at current UTC before both shifted boots')
    # No --phase: both phases are mandatory in one run.
    args = parser.parse_args(argv)
    try:
        if args.mode == 'sample':
            postgres = sql_epoch(args.psql_socket) if args.psql_socket else None
            print(json.dumps(sample(postgres=postgres), sort_keys=True))
        elif args.mode == 'argv':
            print(json.dumps(qemu_argv(args.qemu, args.overlay, args.phase)))
        elif args.mode == 'run':
            print(json.dumps(run(qemu=args.qemu, qemu_img=args.qemu_img, bios=args.bios,
                                 bios_sha256=args.bios_sha256, image=args.image,
                                 image_sha256=args.image_sha256, input_image=args.input_image,
                                 input_sha256=args.input_sha256, run_root=args.run_root,
                                 include_normal=args.include_normal),
                             sort_keys=True))
        else:
            print(json.dumps(check(args.phase, json.loads(args.sample.read_text()), args.host_before,
                                   args.host_after, args.boot_seconds, args.kernel_log.read_text(),
                                   nonce=args.nonce),
                             sort_keys=True))
    except (Unqualified, OSError, ValueError) as exc:
        print('UNQUALIFIED: ' + (str(exc) if isinstance(exc, Unqualified) else 'input error'), file=sys.stderr)
        return 1
    except Exception as exc:  # target.TargetRefused from host-boundary and evidence checks
        print('UNQUALIFIED: ' + type(exc).__name__ + ': ' + str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
