"""Owner-installed, single-boot guest bootstrap for the time-shift harness.

All native entry points use fixed guest paths. Unit tests inject a backend and
never execute guest utility commands. The external OD-09 gate remains on the host.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import pwd
import re
import stat
import subprocess
import sys
import time

# systemd invokes this sealed script with Python isolated mode.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    __package__ = "tools.uat.isolated"

from . import clock_qualification, environment, pgharness, target, timeshift

INSTALL = Path('/opt/dincharya-uat')
TRUSTED = INSTALL / 'bootstrap'
INPUT = Path('/mnt/dincharya-uat-input')
EVIDENCE = Path('/dev/vdc')
STATE = Path('/var/lib/dincharya-uat')
PGDATA = STATE / 'pgdata'
STAGED = STATE / 'staged-evidence'
READY = STATE / 'ready'
READY_ATTEMPT = STATE / 'ready-attempt'
CONSUMED = STATE / 'consumed'
PG = Path('/opt/pg17/bin')
SOCKET = Path('/var/run/postgresql')
ENV = {'PATH': '/usr/bin:/bin', 'LC_ALL': 'C', 'HOME': '/nonexistent'}
GATE_RUN = Path('/run')
BOOT_ID = Path('/proc/sys/kernel/random/boot_id')
READY_SECONDS = 60
JOURNEY_SECONDS = 300
STOP_SECONDS = 15


class BootstrapBlocked(RuntimeError):
    pass


def require(condition, reason):
    if not condition:
        raise BootstrapBlocked(reason)


def verify_export(root, manifest_file):
    """Check the complete regular-file inventory before executing input code."""
    manifest = json.loads(manifest_file.read_text(), object_pairs_hook=timeshift._unique_fields)
    require(isinstance(manifest, dict) and manifest, 'input inventory missing')
    actual = {}
    for path in sorted(root.rglob('*')):
        relative = path.relative_to(root).as_posix()
        mode = path.lstat().st_mode
        require(not stat.S_ISLNK(mode), 'input symlink refused')
        if stat.S_ISDIR(mode):
            if relative == 'lost+found':
                require(not any(path.iterdir()), 'nonempty lost+found')
            continue
        require(stat.S_ISREG(mode), 'input must contain regular files only')
        require(relative in manifest and isinstance(manifest[relative], str)
                and timeshift.DIGEST.fullmatch(manifest[relative]), 'unexpected input path or pin')
        actual[relative] = timeshift.file_digest(path)
    require(actual == manifest, 'input inventory or digest differs')
    return actual


def _block_device(name):
    path = Path('/dev') / name
    require(stat.S_ISBLK(path.lstat().st_mode), 'expected block device missing')
    st = path.stat()
    sysdev = Path('/sys/class/block') / name
    require((sysdev / 'dev').read_text().strip() == f'{os.major(st.st_rdev)}:{os.minor(st.st_rdev)}'
            and '/virtio' in str(sysdev.resolve()), 'unexpected block device identity')
    return sysdev


def _mount_rows():
    return [line.split(' - ', 1) for line in Path('/proc/self/mountinfo').read_text().splitlines()]


def service_elapsed(stat_path='/proc/self/stat'):
    """Seconds since this process (the unit's ExecStart, before the gate's execve) started."""
    fields = Path(stat_path).read_text().rsplit(')', 1)[1].split()
    return max(0.0, time.clock_gettime(time.CLOCK_BOOTTIME) - int(fields[19]) / os.sysconf('SC_CLK_TCK'))


def runtime_interpreter(link=None):
    """The venv interpreter the installed link names (one level). Started through the link itself, Python would
    not find pyvenv.cfg and the child would run without the pinned packages."""
    target = os.readlink(link or INSTALL / 'runtime-python')
    require(os.path.isabs(target) and (Path(target).parent.parent / 'pyvenv.cfg').is_file(),
            'runtime interpreter is not the pinned venv')
    return target


class GuestBackend:
    """The only interface that changes guest state; all commands have deadlines."""
    def __init__(self):
        self.deadline = None
        self.source_inventory = None

    def begin(self, seconds):
        # The unit timeout runs from ExecStart, which the gate (same process, execve) already spent part of.
        self.deadline = time.monotonic() + seconds - service_elapsed()

    def command(self, argv, *, limit=30, data=None, postgres=False, cleanup=False):
        remaining = limit if cleanup else min(limit, self.deadline - time.monotonic())
        require(remaining > 0, 'guest deadline expired')
        # Drop to postgres directly (no PAM session: the units have no CAP_AUDIT_WRITE for runuser's audit record).
        identity = {}
        if postgres:
            account = pwd.getpwnam('postgres')
            identity = {'user': account.pw_uid, 'group': account.pw_gid, 'extra_groups': []}
        result = subprocess.run(argv, input=data, stdin=subprocess.DEVNULL if data is None else None,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd='/', env=ENV,
                                timeout=remaining, check=True, **identity)
        return result.stdout.decode('utf-8').strip()

    def evidence_device(self):
        """Minimal identity check sufficient to zero the report region safely."""
        require(os.geteuid() == 0 and Path(__file__).resolve().is_relative_to(TRUSTED),
                'sealed guest root required')
        device = _block_device('vdc')
        require((device / 'ro').read_text().strip() == '0' and
                (device / 'size').read_text().strip() == str(timeshift.EVIDENCE_BYTES // 512) and
                not any(re.fullmatch(r'/dev/vdc[0-9]*', right.split()[1]) for _, right in _mount_rows()),
                'evidence device differs or is mounted')

    def boundary(self):
        require(os.geteuid() == 0 and Path(__file__).resolve().is_relative_to(TRUSTED),
                'sealed guest root required')
        require('QEMU' in Path('/sys/class/dmi/id/sys_vendor').read_text(), 'QEMU guest required')
        require({x.name for x in Path('/sys/class/net').iterdir()} == {'lo'}, 'unexpected guest network interface')
        require(len(Path('/proc/swaps').read_text().splitlines()) == 1, 'guest swap enabled')
        devices = {name: _block_device(name) for name in ('vda', 'vdb', 'vdc')}
        require((devices['vdb'] / 'ro').read_text().strip() == '1' and
                (devices['vdc'] / 'ro').read_text().strip() == '0' and
                (devices['vdc'] / 'size').read_text().strip() == str(timeshift.EVIDENCE_BYTES // 512),
                'guest input or evidence device differs')
        rows = _mount_rows()
        roots = [right.split()[1] for left, right in rows if left.split()[4] == '/']
        require(len(roots) == 1 and re.fullmatch(r'/dev/vda[0-9]*', roots[0]), 'unexpected guest root')
        require(not any(re.fullmatch(r'/dev/vdc[0-9]*', right.split()[1]) or
                        left.split()[2] == (devices['vdc'] / 'dev').read_text().strip()
                        for left, right in rows), 'evidence is mounted')
        target.check_environment(os.environ)

    def source(self):
        self.source_inventory = verify_export(TRUSTED, INSTALL / 'source-manifest.json')

    def runtime(self):
        """The inventory was verified by the trusted bootstrap gate (distribution Python, ``-I -S``) BEFORE this
        interpreter was executed. Nothing is verified here: a verifier running under the runtime it checks proves
        nothing. This only requires the gate's one-shot attestation for this boot and this exact pin."""
        try:
            record = json.loads((INSTALL / 'installation.json').read_text(),
                                object_pairs_hook=timeshift._unique_fields)
            pin = record.get('runtime_inventory_sha256') if isinstance(record, dict) else None
            require(isinstance(pin, str) and timeshift.DIGEST.fullmatch(pin), 'runtime inventory pin missing')
            attestation = json.loads((GATE_RUN / 'dincharya-uat-gate-ready.json').read_text(),
                                     object_pairs_hook=timeshift._unique_fields)
            require(attestation == {'mode': 'ready', 'runtime_inventory_sha256': pin,
                                    'boot_id': BOOT_ID.read_text().strip()},
                    'runtime gate attestation differs')
        except (OSError, ValueError, target.TargetRefused) as exc:
            raise BootstrapBlocked('runtime gate attestation missing or differs') from exc

    def mount(self):
        require(not INPUT.is_mount() and INPUT.is_dir() and not any(INPUT.iterdir()) and
                not any(re.fullmatch(r'/dev/vdb[0-9]*', right.split()[1]) for _, right in _mount_rows()),
                'input mountpoint not fresh')
        self.command(['/usr/bin/mount', '-t', 'ext4', '-o', 'ro,noload,nodev,nosuid,noexec', '/dev/vdb', str(INPUT)])
        self.check_mount()

    def check_mount(self):
        rows = [(left.split(), right.split()) for left, right in _mount_rows() if left.split()[4] == str(INPUT)]
        require(len(rows) == 1, 'input mount missing')
        left, right = rows[0]
        options = set(left[5].split(',')) | set(right[2].split(','))
        # ext4 may report noload as norecovery in the superblock options.
        require(right[:2] == ['ext4', '/dev/vdb'] and {'ro', 'nodev', 'nosuid', 'noexec'} <= options
                and bool({'noload', 'norecovery'} & options), 'input mount protections differ')

    def inputs(self):
        inventory = verify_export(INPUT, INSTALL / 'input-manifest.json')
        require(self.source_inventory and all(inventory.get(path) == pin
                                              for path, pin in self.source_inventory.items()),
                'mounted candidate differs from sealed bootstrap source')
        request = timeshift.read_launch_request(EVIDENCE)
        with EVIDENCE.open('rb') as handle:
            handle.seek(timeshift.CONTROL_BYTES)
            require(handle.read(timeshift.EVIDENCE_BYTES - timeshift.CONTROL_BYTES) ==
                    bytes(timeshift.EVIDENCE_BYTES - timeshift.CONTROL_BYTES), 'evidence already used')
        if request.get('operation') == timeshift.CLOCK_OPERATION:
            return request, None  # infrastructure-only: no fixtures, migrations or Adhika cases
        _, _, migrations = timeshift.guest_inputs(request, repo=INPUT)
        require(len(migrations) == 56 and len({item['path'] for item in migrations}) == 56,
                'migration count differs')
        return request, migrations

    def claim_ready(self):
        require(STATE.is_dir() and not any(STATE.iterdir()), 'guest state is not fresh')
        READY_ATTEMPT.touch(mode=0o600, exist_ok=False)

    def ready_complete(self):
        READY.touch(mode=0o600, exist_ok=False)

    def claim_journey(self):
        require(READY.is_file() and not CONSUMED.exists(), 'ready marker missing or attempt consumed')
        CONSUMED.touch(mode=0o600, exist_ok=False)

    def init(self):
        account = pwd.getpwnam('postgres')
        require(account.pw_uid != 0 and account.pw_shell in ('/usr/sbin/nologin', '/bin/false'),
                'dedicated PostgreSQL identity required')
        require(not PGDATA.exists(), 'cluster directory already exists')
        PGDATA.mkdir(mode=0o700)
        os.chown(PGDATA, account.pw_uid, account.pw_gid)
        require(SOCKET.resolve() == Path('/run/postgresql'), 'unexpected socket directory')
        SOCKET.mkdir(mode=0o700, exist_ok=True)
        require(not any(SOCKET.iterdir()), 'socket directory not empty')
        os.chown(SOCKET, account.pw_uid, account.pw_gid)
        SOCKET.chmod(0o700)
        self.command([str(PG / 'initdb'), '-D', str(PGDATA), '-U', 'postgres', '--encoding=UTF8',
                      '--auth-local=trust', '--auth-host=reject'], postgres=True)
        output = self.command([str(PG / 'pg_controldata'), str(PGDATA)], postgres=True)
        ids = re.findall(r'^Database system identifier:\s*(\d+)$', output, flags=re.MULTILINE)
        require(len(ids) == 1 and target.SYSTEM_ID.fullmatch(ids[0]), 'cluster control identity missing')
        return ids[0]

    def record_cluster(self, request, sysid):
        timeshift.record_cluster(EVIDENCE, request, sysid)

    def start(self):
        self.command([str(PG / 'pg_ctl'), '-D', str(PGDATA), '-l', str(PGDATA / 'postgres.log'),
                      '-o', "-c listen_addresses='' -c unix_socket_directories=/var/run/postgresql -c unix_socket_permissions=0700",
                      '-w', '-t', '20', 'start'], postgres=True, limit=25)

    def psql(self, *extra, database=target.DB_NAME, data=None):
        return self.command([str(PG / 'psql'), '-X', '-q', '-At', '-v', 'ON_ERROR_STOP=1', '-w',
                             '-U', 'postgres', '-h', str(SOCKET), '-d', database, *extra],
                            postgres=True, data=data)

    def database(self, sysid):
        self.command([str(PG / 'createdb'), '-w', '-U', 'postgres', '-h', str(SOCKET), '-T', 'template0',
                      '--encoding=UTF8', target.DB_NAME], postgres=True)
        require(self.psql('-c', pgharness.IDENTITY_SQL) ==
                f'{target.DB_NAME}|{sysid}|t|{SOCKET}|170011', 'database identity differs')
        require(self.psql('-c', "SELECT current_setting('listen_addresses')='' AND current_setting('server_encoding')='UTF8' AND NOT EXISTS(SELECT FROM pg_namespace WHERE nspname NOT IN ('pg_catalog','information_schema','public','pg_toast')) AND NOT EXISTS(SELECT FROM pg_class WHERE relnamespace='public'::regnamespace)") == 't',
                'database not fresh or socket-only')

    def clock_sample(self, sysid):
        """Clock-qualification operation: SQL and Python clocks inside the fresh socket-only cluster."""
        row = self.psql('-c', "SELECT system_identifier::text || '|' || extract(epoch FROM clock_timestamp())::text "
                              "FROM pg_control_system()", database='postgres')
        identifier, _, epoch = row.partition('|')
        require(identifier == sysid, 'clock sample cluster identity differs')
        return clock_qualification.sample(postgres=float(epoch))

    def clock_report(self, request, sysid, value):
        return clock_qualification.guest_report(request, sysid, value, clock_qualification.collect_kernel_log(request))

    def migrate(self, migrations):
        for row in migrations:
            relative = Path(row['path'])
            require(not relative.is_absolute() and '..' not in relative.parts, 'invalid migration path')
            data = (INPUT / relative).read_bytes()
            require(sha256(data).hexdigest() == row['sha256'], 'migration digest differs')
            self.psql('-f', '-', data=data)
        require(self.psql('-c', environment.rehearsal(INPUT)['router_sql']()) == 't', 'router unavailable')

    def child(self, request, sysid):
        # A successful report is not exposed to the host until PostgreSQL has stopped.
        account = pwd.getpwnam('postgres')
        with EVIDENCE.open('rb') as raw, STAGED.open('xb') as staged:
            data = raw.read(timeshift.EVIDENCE_BYTES)
            require(len(data) == timeshift.EVIDENCE_BYTES, 'short evidence device')
            staged.write(data)
            staged.flush()
            os.fsync(staged.fileno())
        STAGED.chmod(0o600)
        os.chown(STAGED, account.pw_uid, account.pw_gid)
        self.command([runtime_interpreter(), '-I', '-B', str(Path(__file__).resolve()), 'child', sysid],
                     postgres=True, limit=timeshift.CHILD_SECONDS)
        with STAGED.open('rb') as staged:
            require(os.fstat(staged.fileno()).st_size == timeshift.EVIDENCE_BYTES, 'staged evidence size differs')
            require(timeshift._read_frame(staged, 0, timeshift.CONTROL_BYTES) == request, 'staged request differs')
            require(timeshift._read_frame(staged, timeshift.CONTROL_BYTES, timeshift.CONTROL_BYTES) ==
                    timeshift._cluster_witness(request, sysid), 'staged cluster witness differs')
            report = timeshift._read_frame(staged, timeshift.REPORT_OFFSET, timeshift.REPORT_BYTES)
        return timeshift.validate_report(report, request, sysid)

    def stop(self):
        deadline = time.monotonic() + STOP_SECONDS
        self.command([str(PG / 'pg_ctl'), '-D', str(PGDATA), '-w', '-t', '12', '-m', 'fast', 'stop'],
                     postgres=True, limit=13, cleanup=True)
        require(not (PGDATA / 'postmaster.pid').exists(), 'PostgreSQL exit unverified')
        output = self.command([str(PG / 'pg_controldata'), str(PGDATA)], postgres=True,
                              limit=deadline - time.monotonic(), cleanup=True)
        require(re.search(r'^Database cluster state:\s*shut down$', output, flags=re.MULTILINE),
                'PostgreSQL clean shutdown unverified')

    def publish(self, report):
        try:
            timeshift.record_report(EVIDENCE, report)
            with EVIDENCE.open('rb') as raw:
                require(timeshift._read_frame(raw, timeshift.REPORT_OFFSET, timeshift.REPORT_BYTES) == report,
                        'report flush readback differs')
        except Exception:
            self.invalidate()
            raise

    def seal(self, request, sysid, report):
        """Completion seal, written only after clean PostgreSQL stop and report readback."""
        try:
            timeshift.record_seal(EVIDENCE, request, sysid, report)
            require(timeshift.read_seal(EVIDENCE) == timeshift.seal_frame(request, sysid, report),
                    'seal flush readback differs')
        except Exception:
            self.invalidate()
            raise

    def invalidate(self):
        """Zero the report and the completion seal (everything after the control frames)."""
        with EVIDENCE.open('r+b') as raw:
            raw.seek(timeshift.REPORT_OFFSET)
            raw.write(bytes(timeshift.EVIDENCE_BYTES - timeshift.REPORT_OFFSET))
            raw.flush()
            os.fsync(raw.fileno())


def ready(backend):
    backend.begin(READY_SECONDS - 5)
    backend.boundary()
    backend.claim_ready()
    backend.source()
    backend.runtime()
    backend.mount()
    backend.inputs()
    backend.ready_complete()


def journey(backend):
    backend.begin(JOURNEY_SECONDS - STOP_SECONDS - 5)
    backend.boundary()
    backend.check_mount()
    backend.claim_journey()
    backend.source()
    request, migrations = backend.inputs()
    sysid = backend.init()
    backend.record_cluster(request, sysid)
    clock = request.get('operation') == timeshift.CLOCK_OPERATION
    try:
        backend.start()
        if clock:
            value = backend.clock_sample(sysid)
        else:
            backend.database(sysid)
            backend.migrate(migrations)
            report = backend.child(request, sysid)
    finally:
        backend.stop()
    if clock:
        report = backend.clock_report(request, sysid, value)
    backend.publish(report)
    backend.seal(request, sysid, report)
    # Power-off follows from the unit's SuccessAction=poweroff once this process has exited cleanly. Requesting it
    # here would stop this still-running unit (SIGTERM), and failure-cleanup would then zero the sealed evidence.


def main(argv):
    try:
        require(__debug__, 'Python assertions disabled')
        if argv == ['ready']:
            ready(GuestBackend())
        elif argv == ['journey']:
            journey(GuestBackend())
        elif argv == ['failure-cleanup']:
            # systemd ExecStopPost runs after failed/timed-out journey, including
            # a kill between final frame flush and the poweroff request. It
            # depends only on the evidence device identity, never on the boot
            # boundary whose violation may itself be the cause of failure.
            require(os.environ.get('SERVICE_RESULT'), 'systemd service result required')
            if os.environ['SERVICE_RESULT'] != 'success' and CONSUMED.is_file():
                backend = GuestBackend()
                backend.evidence_device()
                backend.invalidate()
        elif len(argv) == 2 and argv[0] == 'child':
            require(Path(__file__).resolve().is_relative_to(TRUSTED) and
                    os.geteuid() == pwd.getpwnam('postgres').pw_uid and target.SYSTEM_ID.fullmatch(argv[1]),
                    'invalid child identity')
            timeshift.run_guest_child(STAGED, argv[1], repo=INPUT)
        else:
            raise BootstrapBlocked('invalid bootstrap command')
        return 0
    except Exception as exc:
        print('GUEST BOOTSTRAP BLOCKED: ' + type(exc).__name__, file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
