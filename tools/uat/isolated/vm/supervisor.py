"""Profile B role supervisor and launcher modes (L2R-SUPERVISOR-01). Source only, FENCED.

`main(argv, *, runner, roots, ...)` implements exactly the four invocations the host units and `NativeVmOps` issue:

* `--role R --run N`                  role supervisor (unit ExecStart, runs as the dedicated role user)
* `--probe --run N --spec D`          coordinator child of the owner unit (root): credential-free probe report
* `--attest-storage --run N --role R` coordinator child: the two guest-side storage booleans
* `--database-id --run N`             coordinator child: disposable cluster system identifier

Nothing here is reachable from `vmhost.main`, which still returns 65 for every mode. Every external action goes through
the injected `runner` (argv list, no shell, explicit timeout, clean environment); every file system root is injected.
Any deviation raises the fixed `Refused` and the mode exits 70 without launching or printing a result. No credential is read,
printed, placed on argv or placed in the environment. The control socket is created by QEMU (`server=on`) and dialed
directly by the coordinator, exactly as `channel.unix_dialer` does; the supervisor therefore never relays or owns frames,
because a second client would desynchronise the authenticated sequence numbers of the coordinator's stream.
"""

from contextlib import contextmanager
import fcntl
from dataclasses import dataclass
from hashlib import file_digest, sha256
import hmac
import json
import math
import os
from pathlib import Path
import re
import socket
import stat
import struct
import subprocess
import sys
import threading
import time
from typing import Protocol

from . import (COMMON_LOCK, ENVIRONMENT, PORT, ROLES, STORE, Refused, canonical, decode, digest, finite, hex_value,
               public_ipv4, require)
from . import admission as adm
from . import cleanup, connector, plan, probe, proc_identity, provision

EXIT_OK, EXIT_USAGE, EXIT_REFUSED, EXIT_GUEST_FAILED, EXIT_DEADLINE = 0, 64, 70, 71, 72
_ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"}
_DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
_FILE = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
_CREATE = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
LAUNCH, EXIT, PROBE_REQUEST, PROBE_ROLE = "launch.json", "exit.json", "probe-request.json", "probe-role.json"
CONTROL_FILES = (plan.BINDING_FILE.split("/")[1], LAUNCH, EXIT, PROBE_REQUEST, PROBE_ROLE)
LAUNCH_LIMIT, BINDING_LIMIT, FRAGMENT_LIMIT, OUTPUT_LIMIT = 64 * 1024, 512, 64 * 1024, 1024 * 1024
BINDING_FIELDS = {"version", "role", "nonce", "key"}
EXIT_MARGIN = 5.0
ROLE_SECONDS = max(ENVIRONMENT["run_seconds"].values()) - 30
DENIALS = ("off-pin", "cross-role", "host", "lan", "dns", "ipv6", "docker", "dbus", "interop", "proxy", "abstract-unix")
UNIT_PROPS = ("User", "IPAddressDeny", "IPAddressAllow", "RestrictAddressFamilies", "ProtectSystem", "ProtectHome",
              "NoNewPrivileges", "CapabilityBoundingSet", "AmbientCapabilities", "DevicePolicy", "DeviceAllow",
              "KillMode", "RuntimeMaxUSec", "Restart", "LimitCORE", "TasksMax", "MemoryMax", "MemorySwapMax",
              "LimitNOFILE", "LimitNPROC", "ReadWritePaths", "ControlGroup", "InvocationID", "Id", "ActiveState")
TIME_UNITS = {"us": 1e-6, "ms": 1e-3, "s": 1.0, "min": 60.0, "h": 3600.0, "d": 86400.0}


@dataclass(frozen=True)
class Completed:
    returncode: int
    stdout: str


class Runner(Protocol):
    def run(self, argv: list, *, timeout: float, env: dict, hold: float = 0.0) -> Completed: ...


class SubprocessRunner:
    """Reviewed production Runner. `hold` keeps stdin open that many seconds before EOF. Never constructed by a CLI path here.

    One monotonic deadline covers hold plus completion. The child's stdout is drained continuously by a reader thread (so a
    child that writes more than a pipe buffer can never block while stdin is held), bounded in memory (the caller's
    `OUTPUT_LIMIT` check then refuses the result; the child is stopped as soon as the bound is passed), stdin is closed exactly
    once and never touched by `communicate()`. The child leads its own session: on timeout, bound or any error the whole
    process group is killed and the leader is reaped before the call returns or raises."""

    def run(self, argv, *, timeout, env, hold=0.0):
        child = subprocess.Popen(argv, shell=False, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, env=env, start_new_session=True, close_fds=True)
        deadline = time.monotonic() + timeout
        chunks, size, over = [], [0], threading.Event()

        def drain():
            try:
                while True:
                    chunk = os.read(child.stdout.fileno(), 65536)
                    if not chunk:
                        return
                    chunks.append(chunk)
                    size[0] += len(chunk)
                    if size[0] > OUTPUT_LIMIT + 65536:
                        over.set()
                        return
            except OSError:
                return

        reader = threading.Thread(target=drain, daemon=True)
        reader.start()

        def stop():
            try:
                os.killpg(child.pid, 9)
            except (ProcessLookupError, PermissionError):
                pass
            child.kill()
            child.wait()

        try:
            if hold:
                reader.join(min(hold, max(deadline - time.monotonic(), 0.0)))
            try:
                child.stdin.close()
            except BrokenPipeError:
                pass
            reader.join(max(deadline - time.monotonic(), 0.0))
            if reader.is_alive() and not over.is_set():
                raise subprocess.TimeoutExpired(argv, timeout)
            if over.is_set():
                stop()
            else:
                child.wait(timeout=max(deadline - time.monotonic(), 0.001))
        except BaseException:
            stop()
            raise
        finally:
            try:
                os.killpg(child.pid, 9)     # nothing the child left in its group outlives the call
            except (ProcessLookupError, PermissionError):
                pass
            reader.join(5)
            child.stdout.close()
            if not child.stdin.closed:
                child.stdin.close()
        return Completed(child.returncode, b"".join(chunks).decode("utf-8", "replace"))


def _default_ids(role):
    import grp
    import pwd
    return pwd.getpwnam(f"dincharya-l2-{role}").pw_uid, grp.getgrnam(f"dincharya-l2-{role}").gr_gid


@dataclass(frozen=True)
class Roots:
    runtime: str = plan.RUNTIME
    store: str = STORE
    store_fd: int = None             # injected open descriptor of the owner store (None: walk STORE from /)
    store_uid: int = 0
    proc: str = "/proc"
    cgroup: str = "/sys/fs/cgroup"
    euid: int = None
    owner_uid: int = 0               # owner of the relay slot directory and artifacts
    role_ids: object = _default_ids
    chown: object = os.fchown        # chown(fd, uid, gid)
    kill: object = os.kill           # kill(pid, signal): stops the role's own probe guest after its probe
    fs_owner: object = None          # role -> uid owning its control files (default: the role principal)
    seconds: float = ROLE_SECONDS
    hasher: object = lambda path: file_digest(open(path, "rb"), "sha256").hexdigest()


def _euid(roots):
    return os.geteuid() if roots.euid is None else roots.euid


def _owner(roots, role):
    return roots.fs_owner(role) if roots.fs_owner is not None else roots.role_ids(role)[0]


# ---- plumbing ------------------------------------------------------------------------------------------------------
def _exec(runner, argv, *, timeout, hold=0.0):
    require(type(argv) is list and argv and all(type(item) is str and item and "\0" not in item for item in argv),
            "invalid host command")
    provision.assert_host_clean(_ENV, argv)
    require(finite(timeout) and timeout > 0, "host command deadline elapsed")
    try:
        done = runner.run(list(argv), timeout=timeout, env=dict(_ENV), **({"hold": hold} if hold else {}))
    except Exception:
        raise Refused("host command failed") from None
    require(type(done) is Completed and type(done.stdout) is str and len(done.stdout) <= OUTPUT_LIMIT
            and done.returncode == 0, "host command failed")
    require(not provision.scan_for_credentials(done.stdout, hashes=False), "credential-shaped host output")
    return done.stdout


def _identifier(value, size, message):
    require(hex_value(value, size), message)
    return value


def _control_fd(roots, nonce, role, *, uid, probe=False):
    run = (f"{roots.runtime}/{_identifier(nonce, 32, 'invalid run')}/{role}/"
           f"{plan.PROBE_DIR + '/' if probe else ''}control")
    fd = os.open(run, _DIR)
    info = os.fstat(fd)
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == uid and not info.st_mode & 0o077, "control directory differs")
    return fd


def _read_private(directory, name, *, uid, limit):
    try:
        fd = os.open(name, _FILE, dir_fd=directory)
    except FileNotFoundError:
        return None
    except OSError:
        raise Refused("private file could not be opened") from None
    try:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_uid == uid and stat.S_IMODE(info.st_mode) == 0o600
                and info.st_nlink == 1 and 0 < info.st_size <= limit, "private file is not owner-only")
        data = os.pread(fd, limit + 1, 0)
        require(len(data) == info.st_size, "private file changed during read")
        return data
    finally:
        os.close(fd)


def _write_private(directory, name, data):
    fd = os.open(name, _CREATE, 0o600, dir_fd=directory)
    try:
        os.write(fd, data)
        os.fsync(fd)
    finally:
        os.close(fd)


def _load(data, what):
    try:
        return decode(data)
    except Refused:
        raise Refused(f"{what} is not canonical JSON") from None


# ---- argv validation -----------------------------------------------------------------------------------------------
def parse_launch(argv, role, nonce, probe=False):
    """The launch file must equal the reviewed plan for this role and carry no credential."""
    require(type(argv) is list and argv and all(type(item) is str for item in argv), "launch argv shape differs")
    bundle = re.fullmatch(re.escape(plan.ARTIFACT_ROOT) + r"/([0-9a-f]{64})/qemu-system-x86_64", argv[0])
    pin = re.search(re.escape(f"-cmd:{plan.CONNECTOR} ") + rf"(\d+\.\d+\.\d+\.\d+) {nonce} {role}$",
                    next((item for item in argv if item.startswith("user,")), ""))
    require(bundle is not None and pin is not None, "launch argv does not name the installed bundle and pin")
    plan.validate_argv(argv, role, nonce=nonce, bundle=bundle.group(1), pin=pin.group(1), probe=probe)
    provision.assert_host_clean(_ENV, argv)
    return bundle.group(1), pin.group(1)


def check_binding(directory, role, nonce, uid):
    raw = _read_private(directory, "binding.json", uid=uid, limit=BINDING_LIMIT)
    require(raw is not None, "run binding is absent")
    try:
        value = json.loads(raw.decode("ascii"))
    except (UnicodeError, ValueError):
        raise Refused("run binding is not JSON") from None
    require(type(value) is dict and set(value) == BINDING_FIELDS and value["version"] == 1 and value["role"] == role
            and value["nonce"] == nonce and hex_value(value["key"], 64), "run binding fields differ")


def check_media(roots, nonce, role):
    root = f"{roots.runtime}/{nonce}/{role}"
    for name in plan.MEDIA:
        try:
            info = os.lstat(f"{root}/{name}")
        except OSError:
            raise Refused("role media are not prepared") from None
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "role medium is not a single regular file")
    require(not os.path.lexists(f"{root}/control/agent.sock"), "stale control socket")


def check_probe_media(roots, nonce, role):
    """The probe guest's own media (`<role>/probe/*`) are prepared and its own control socket is not stale."""
    root = f"{roots.runtime}/{nonce}/{role}/{plan.PROBE_DIR}"
    for name in plan.MEDIA:
        try:
            info = os.lstat(f"{root}/{name}")
        except OSError:
            raise Refused("probe guest media are not prepared") from None
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "probe guest medium is not a single regular file")
    require(not os.path.lexists(f"{root}/control/agent.sock"), "stale probe control socket")


# ---- role supervisor -----------------------------------------------------------------------------------------------
class ProbeEnv(Protocol):
    def kvm_api(self) -> int: ...
    def open_sockets(self) -> list: ...
    def connections(self, role, nonce, pin, clock, runner, relay_dir) -> tuple: ...
    def denials(self, role, pin, cross_pin) -> dict: ...


class SocketNet:
    """Real denial attempts. A refused TCP connection counts as reached, never as denied."""

    DENIED = {13, 1, 101, 113, 97, 99}     # EACCES EPERM ENETUNREACH EHOSTUNREACH EAFNOSUPPORT EADDRNOTAVAIL
    ABSENT = DENIED | {2}

    def attempt(self, kind, target):
        try:
            if kind == "abstract-scan":
                return self._abstract()
            family = {"tcp4": socket.AF_INET, "udp4": socket.AF_INET, "tcp6": socket.AF_INET6, "unix": socket.AF_UNIX}[kind]
            with socket.socket(family, socket.SOCK_DGRAM if kind == "udp4" else socket.SOCK_STREAM) as stream:
                stream.settimeout(2.0)
                stream.connect(target)
            return "reached"
        except OSError as exc:
            codes = self.ABSENT if kind == "unix" else self.DENIED
            return "denied" if exc.errno in codes else "unknown"

    def _abstract(self):
        try:
            names = [line.split()[-1] for line in Path("/proc/net/unix").read_text().splitlines()[1:]
                     if line.split()[-1].startswith("@")]
        except OSError:
            return "unknown"
        for name in names:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as stream:
                stream.settimeout(1.0)
                try:
                    stream.connect("\0" + name[1:])
                    return "reached"
                except OSError:
                    continue
        return "denied"


class HostProbeEnv:
    """Probes that only the role's own cgroup can perform. Guest-originated facts come from `guest_probe` or stay unproven."""

    def __init__(self, *, net=None, kvm=None, sockets=None, guest_probe=None, env=None, slot_owner=0):
        self.net, self.guest_probe, self._owner = net or SocketNet(), guest_probe, slot_owner
        self._kvm, self._sockets, self._env = kvm, sockets, os.environ if env is None else env

    def kvm_api(self):
        if self._kvm is not None:
            return self._kvm()
        fd = os.open("/dev/kvm", os.O_RDWR | os.O_CLOEXEC)
        try:
            return fcntl.ioctl(fd, 0xAE00)       # KVM_GET_API_VERSION
        finally:
            os.close(fd)

    def open_sockets(self):
        if self._sockets is not None:
            return self._sockets()
        found = []
        for name in os.listdir("/proc/self/fd"):
            try:
                if stat.S_ISSOCK(os.stat(f"/proc/self/fd/{name}").st_mode):
                    found.append(int(name))
            except OSError:
                continue
        return found

    def connections(self, role, nonce, pin, clock, runner, relay_dir):
        argv = [plan.CONNECTOR, pin, nonce, role]
        identifier = iter(range(1, 100))
        target = [pin, PORT]
        rows = {"allowed": [], "repeated": [], "concurrent": []}

        def one(timeout=ENVIRONMENT["stream_seconds"], hold=0.0):
            opened = clock()
            _exec(runner, argv, timeout=timeout, hold=hold)
            return {"connection": next(identifier), "target": target, "opened": opened, "closed": clock()}

        rows["allowed"].append(one())
        rows["repeated"] += [one(), one()]
        results, errors, start = [], [], threading.Barrier(2)

        def worker():
            try:
                start.wait(5)
                results.append(one(hold=1.0))
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(2)]
        [thread.start() for thread in threads]
        [thread.join() for thread in threads]
        require(not errors and len(results) == 2, "concurrent connector probe failed")
        rows["concurrent"] = sorted(results, key=lambda row: row["connection"])
        denied = False
        with connector.connector_slot(relay_dir, owner=self._owner), connector.connector_slot(relay_dir, owner=self._owner):
            try:
                _exec(runner, argv, timeout=ENVIRONMENT["stream_seconds"])
            except Refused:
                denied = True
        return rows, denied

    def denials(self, role, pin, cross_pin):
        targets = {"off-pin": ("tcp4", ("192.0.2.1", PORT)), "cross-role": ("tcp4", (cross_pin, PORT)),
                   "host": ("tcp4", ("127.0.0.1", PORT)), "lan": ("tcp4", ("192.168.0.1", PORT)),
                   "dns": ("udp4", ("8.8.8.8", 53)), "ipv6": ("tcp6", ("2001:4860:4860::8888", PORT, 0, 0)),
                   "docker": ("unix", "/run/docker.sock"), "dbus": ("unix", "/run/dbus/system_bus_socket"),
                   "interop": ("unix", "/run/WSL/1_interop"), "proxy": ("tcp4", ("127.0.0.1", 3128)),
                   "abstract-unix": ("abstract-scan", None)}
        result = {}
        proxy_free = not any(key.lower() in ("http_proxy", "https_proxy", "all_proxy") for key in self._env)
        for name in DENIALS:
            outcome = self.net.attempt(*targets[name])
            result[name] = "verified-denied" if outcome == "denied" and (name != "proxy" or proxy_free) else "unproven"
        return result


class ProbeGuest:
    """The role's credential-free probe guest: ONE QEMU started through the same injected runner as the real boot, from the
    probe launch record (`<role>/probe/control/launch.json`) over the probe guest's own media, binding and control socket.
    It is stopped after the probe by exact-argv process identification (the argv carries the probe tree and the nonce), a
    SIGKILL through `roots.kill`, a bounded join and a rescan; any survivor refuses, so the fragment is never written with a
    probe guest still running."""

    JOIN_SECONDS = 15.0

    def __init__(self, roots, role, nonce, argv, *, runner, clock, sleep):
        self.roots, self.role, self.nonce, self.argv = roots, role, nonce, list(argv)
        self.runner, self.clock, self.sleep = runner, clock, sleep
        self.result, self.thread = {}, None

    @property
    def socket(self):
        return f"{self.roots.runtime}/{self.nonce}/{self.role}/{plan.PROBE_DIR}/control/agent.sock"

    def start(self, until):
        left = until - self.clock()
        require(left > 0, "no time remains to boot the probe guest")

        def run():
            try:
                done = self.runner.run(list(self.argv), timeout=left, env=dict(_ENV))
                self.result["code"] = done.returncode
            except BaseException as exc:
                self.result["error"] = type(exc).__name__

        self.thread = threading.Thread(target=run, daemon=True)
        self.thread.start()

    def wait_socket(self, until):
        """True once the probe guest's own control socket exists while its QEMU is still running."""
        while not os.path.lexists(self.socket):
            if not self.thread.is_alive() or self.clock() >= until:
                return False
            self.sleep(min(0.2, max(until - self.clock(), 0.0)))
        return self.thread.is_alive()

    def pids(self):
        want, found = b"\0".join(part.encode() for part in self.argv) + b"\0", []
        for entry in os.listdir(self.roots.proc):
            if entry.isdecimal():
                try:
                    if Path(self.roots.proc, entry, "cmdline").read_bytes() == want:
                        found.append(int(entry))
                except FileNotFoundError:
                    continue
                except OSError:
                    raise Refused("a process command line is unreadable; probe guest absence is unverified") from None
        return found

    def stop(self):
        import signal
        for pid in self.pids():
            try:
                self.roots.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                continue
        self.thread.join(self.JOIN_SECONDS)
        require(not self.thread.is_alive() and not self.pids(), "probe guest did not stop")


def probe_phase(directory, role, nonce, *, runner, roots, probe_env, clock, sleep=time.sleep):
    uid = _euid(roots)
    raw = _read_private(directory, PROBE_REQUEST, uid=uid, limit=4096)
    request = _load(raw, "probe request")
    require(type(request) is dict and set(request) == {"version", "role", "nonce", "spec", "pin", "cross_pin"}
            and request["version"] == 1 and request["role"] == role and request["nonce"] == nonce
            and hex_value(request["spec"], 64), "probe request differs")
    pin, cross = public_ipv4(request["pin"]), public_ipv4(request["cross_pin"])
    require(pin != cross, "probe pins must be distinct")
    started = clock()
    until = started + ENVIRONMENT["probe_seconds"] - 3 * EXIT_MARGIN
    # The probe guest exists only when the coordinator prepared `<role>/probe`; it is booted before the measurements that do
    # not need it so its boot overlaps them, and it is stopped (and verified gone) before the fragment is written.
    probe_directory = _probe_control(roots, nonce, role, uid)
    guest_run = None
    try:
        if probe_directory is not None:
            launch = _read_private(probe_directory, LAUNCH, uid=uid, limit=LAUNCH_LIMIT)
            require(launch is not None, "probe launch record is absent")
            argv = _load(launch, "probe launch record")
            _, launch_pin = parse_launch(argv, role, nonce, probe=True)
            require(launch_pin == pin, "probe launch pin differs from the request")
            check_binding(probe_directory, role, nonce, uid)
            check_probe_media(roots, nonce, role)
        if probe_env is None:      # production: the probe guest's own channel supplies the guest-originated facts
            probe_env = HostProbeEnv()
            if probe_directory is not None:
                probe_env = wired_probe_env(probe_directory, roots, role, nonce, uid=uid, clock=clock, until=until)
        kvm = probe_env.kvm_api()
        sockets = list(probe_env.open_sockets())
        if probe_directory is not None and getattr(probe_env, "guest_probe", None) is not None:
            guest_run = ProbeGuest(roots, role, nonce, argv, runner=runner, clock=clock, sleep=sleep)
            guest_run.start(until)
        rows, excess = probe_env.connections(role, nonce, pin, clock, runner, f"{roots.runtime}/{nonce}/{role}/relay")
        host_denials = probe_env.denials(role, pin, cross)
        guest = getattr(probe_env, "guest_probe", None)
        facts = None
        if guest is not None and (guest_run is None or guest_run.wait_socket(until)):
            facts = guest(role, nonce)
    finally:
        if guest_run is not None:
            try:
                guest_run.stop()
            finally:
                if probe_directory is not None:
                    os.close(probe_directory)
        elif probe_directory is not None:
            os.close(probe_directory)
    if facts is None:
        facts = {"booted": False, "credentials_absent": False,
                 "denials": {name: "unproven" for name in DENIALS}}
    require(type(facts) is dict and set(facts) == {"booted", "credentials_absent", "denials"}, "guest probe shape differs")
    fragment = {"version": 1, "role": role, "nonce": nonce, "spec": request["spec"], "started": started,
                "finished": clock(), "kvm_api": kvm, "booted": facts["booted"] is True,
                "credentials_absent": facts["credentials_absent"] is True, "inherited_sockets": sockets,
                "connections": rows, "excess_stream_denied": excess is True,
                "denials": {"guest": facts["denials"], "host-unit": host_denials}}
    data = canonical(fragment)
    require(len(data) <= FRAGMENT_LIMIT, "probe fragment exceeds its bound")
    _write_private(directory, PROBE_ROLE, data)
    os.unlink(PROBE_REQUEST, dir_fd=directory)


def _exit_record(directory, role, nonce, status, code, seconds):
    try:
        data = canonical({"version": 1, "role": role, "nonce": nonce, "status": status, "returncode": code,
                          "seconds": round(float(seconds), 3)})
        _write_private(directory, EXIT, data)
    except (OSError, Refused, ValueError):
        pass


def _probe_control(roots, nonce, role, uid):
    """The probe guest's control directory, or None when the coordinator prepared no probe guest for this role."""
    try:
        return _control_fd(roots, nonce, role, uid=uid, probe=True)
    except FileNotFoundError:
        return None


def role_main(role, nonce, *, runner, roots, clock, sleep, probe_env):
    require(role in ROLES and hex_value(nonce, 32), "invalid role or run")
    uid = _euid(roots)
    require(uid != 0, "role supervisor must not run as root")
    begin = clock()
    end = begin + roots.seconds
    directory = _control_fd(roots, nonce, role, uid=uid)
    try:      # probe_env None (production): `probe_phase` wires the probe guest's own channel (`wired_probe_env`)
        probed = False
        while True:
            data = _read_private(directory, LAUNCH, uid=uid, limit=LAUNCH_LIMIT)
            if data is not None:
                break
            if not probed and os.path.lexists(f"{roots.runtime}/{nonce}/{role}/control/{PROBE_REQUEST}"):
                probe_phase(directory, role, nonce, runner=runner, roots=roots, probe_env=probe_env, clock=clock,
                            sleep=sleep)
                probed = True
                continue
            require(clock() < end, "launch file never appeared")
            sleep(min(0.2, max(end - clock(), 0.0)))
        argv = _load(data, "launch file")
        parse_launch(argv, role, nonce)
        check_binding(directory, role, nonce, uid)
        check_media(roots, nonce, role)
        left = end - clock() - EXIT_MARGIN
        require(left > 0, "no time remains to supervise the guest")
        status, code, launched = "failed", None, clock()
        try:
            done = runner.run(list(argv), timeout=left, env=dict(_ENV))
            code = done.returncode if type(done.returncode) is int else None
            status = "exited" if code == 0 else "failed"
        except subprocess.TimeoutExpired:
            status = "deadline"
        except Exception:
            status = "failed"
        _exit_record(directory, role, nonce, status, code, clock() - launched)
        return {"exited": EXIT_OK, "deadline": EXIT_DEADLINE}.get(status, EXIT_GUEST_FAILED)
    finally:
        os.close(directory)


# ---- coordinator context -------------------------------------------------------------------------------------------
@contextmanager
def _store(roots):
    if roots.store_fd is not None:
        yield roots.store_fd
    else:
        with adm.secure_directory(roots.store, private=True) as fd:
            yield fd


def load_context(roots, nonce):
    """Read-only reconstruction of the admitted run from the owner store (the owner unit holds the lock)."""
    uid = roots.store_uid
    with _store(roots) as root:
        with adm.child_directory(root, "recovery", uid) as recovery:
            opening = cleanup._opening(cleanup._load(recovery, uid, f"{nonce}.open"), nonce)
            units = adm.invocation_map(cleanup._load(recovery, uid, f"{nonce}.units"), nonce)
        with adm.child_directory(root, "consumed", uid) as consumed:
            fd = os.open(f"{opening['selector']}.json", adm._READ, dir_fd=consumed)
            try:
                raw = adm.read_record(fd, uid)
            finally:
                os.close(fd)
    require(hmac.compare_digest(sha256(raw).hexdigest(), opening["selector"]), "consumed record differs")
    item = adm.Admission(opening["selector"], nonce, raw, 0.0, math.inf, opening["owner_invocation"])
    require(item.invocations(units) == units, "recovery invocation record differs")
    return item, units


# ---- --probe -------------------------------------------------------------------------------------------------------
def _span(text):
    total, seen = 0.0, 0
    for number, unit in re.findall(r"(\d+(?:\.\d+)?)(us|ms|s|min|h|d)", text):
        total += float(number) * TIME_UNITS[unit]
        seen += 1
    require(seen and re.fullmatch(r"(?:\d+(?:\.\d+)?(?:us|ms|s|min|h|d)\s*)+", text.strip()) is not None,
            "time span readback differs")
    return int(round(total))


def _yes(value):
    return value in ("yes", "true", "1", "on")


def unit_readback(state, pin, role, nonce, libslirp, sockets):
    """Map `systemctl show` into the reviewed `probe._required_unit` shape. Any malformed value refuses."""
    def words(key):
        return state[key].split()

    try:
        deny = words("IPAddressDeny")
        allow = [item if "/" in item else f"{item}/32" for item in words("IPAddressAllow")]
        families = words("RestrictAddressFamilies")
        limits = {name: int(state[name]) for name in plan.ROLE_LIMITS}
        row = {
            "user": state["User"],
            "ip_address_deny": ["any"] if sorted(deny) in (["any"], ["0.0.0.0/0", "::/0"]) else deny,
            "ip_address_allow": allow,
            "restrict_address_families": ["AF_UNIX", "AF_INET"] if sorted(families) == ["AF_INET", "AF_UNIX"] else families,
            "protect_system": state["ProtectSystem"],
            "protect_home": _yes(state["ProtectHome"]),
            "no_new_privileges": _yes(state["NoNewPrivileges"]),
            "effective_capabilities": words("CapabilityBoundingSet") + words("AmbientCapabilities"),
            "device_policy": state["DevicePolicy"],
            "device_allow": [state["DeviceAllow"]] if state["DeviceAllow"] else [],
            "kill_mode": state["KillMode"],
            "runtime_max_seconds": _span(state["RuntimeMaxUSec"]),
            "restart": state["Restart"],
            "core_limit": int(state["LimitCORE"]),
            "inherited_sockets": sockets,
            "resource_limits": limits,
            "read_write_paths": words("ReadWritePaths"),
            "kvm_only": state["DeviceAllow"] == "/dev/kvm rw" and state["DevicePolicy"] == "closed",
            "loaded_libslirp_sha256": libslirp,
        }
    except (KeyError, ValueError):
        raise Refused("unit readback is incomplete") from None
    return row


def _bpf(text):
    try:
        rows = json.loads(text)
        found = {}
        for item in rows:
            kind = {"ingress": "ingress", "cgroup_inet_ingress": "ingress", "egress": "egress",
                    "cgroup_inet_egress": "egress"}.get(item.get("attach_type"))
            if kind:
                require(kind not in found and type(item["id"]) is int and item["id"] > 0, "BPF attachment differs")
                found[kind] = item["id"]
        require(set(found) == {"ingress", "egress"}, "BPF attachments are incomplete")
        return found
    except (ValueError, TypeError, KeyError, AttributeError):
        raise Refused("BPF readback is malformed") from None


def _scan_gone(roots, nonce):
    """No connector or QEMU of this nonce remains. Interpreter-backed launchers are identified by their script path, and a
    process table entry that cannot be read is `unverified`, never gone."""
    try:
        classes, unverified = proc_identity.scan(roots.proc, nonce, connector=plan.CONNECTOR, launcher=plan.LAUNCHER)
    except OSError:
        return False
    return not unverified and not classes["connector"] and not classes["qemu"]


def probe_main(nonce, spec_digest, *, runner, roots, clock, sleep, out):
    require(hex_value(nonce, 32) and hex_value(spec_digest, 64) and _euid(roots) == 0, "invalid probe invocation")
    item, units = load_context(roots, nonce)
    spec = probe.probe_plan(item, units)
    require(digest(spec) == spec_digest, "probe specification differs")
    pins = adm.endpoint_pins(item.binding)
    ids = {role: roots.role_ids(role) for role in ROLES}
    require(len({uid for uid, _ in ids.values()}) == 2 and all(uid > 0 for uid, _ in ids.values()),
            "role principals are not distinct and unprivileged")
    begin = clock()
    limit = begin + ENVIRONMENT["probe_seconds"] - 2 * EXIT_MARGIN
    handles = {role: _control_fd(roots, nonce, role, uid=_owner(roots, role)) for role in ROLES}
    try:
        for role, other in zip(ROLES, reversed(ROLES), strict=True):
            request = canonical({"version": 1, "role": role, "nonce": nonce, "spec": spec_digest, "pin": pins[role],
                                 "cross_pin": pins[other]})
            fd = os.open(PROBE_REQUEST, _CREATE, 0o600, dir_fd=handles[role])
            try:
                os.write(fd, request)
                roots.chown(fd, *ids[role])
            finally:
                os.close(fd)
        fragments = {}
        while len(fragments) < len(ROLES):
            for role in ROLES:
                if role not in fragments:
                    data = _read_private(handles[role], PROBE_ROLE, uid=_owner(roots, role), limit=FRAGMENT_LIMIT)
                    if data is not None:
                        fragments[role] = _load(data, "probe fragment")
            if len(fragments) < len(ROLES):
                require(clock() < limit, "role probe fragment never appeared")
                sleep(0.2)
        for role in ROLES:
            os.unlink(PROBE_ROLE, dir_fd=handles[role])
    finally:
        for fd in handles.values():
            os.close(fd)
    started, finished = min(f["started"] for f in fragments.values()), max(f["finished"] for f in fragments.values())
    paths = plan.artifact_paths(item.binding["bundle"])
    libslirp = roots.hasher(paths["libslirp"])
    report_roles = {}
    for role in ROLES:
        fragment = fragments[role]
        require(set(fragment) == {"version", "role", "nonce", "spec", "started", "finished", "kvm_api", "booted",
                                  "credentials_absent", "inherited_sockets", "connections", "excess_stream_denied",
                                  "denials"} and fragment["version"] == 1 and fragment["role"] == role
                and fragment["nonce"] == nonce and fragment["spec"] == spec_digest
                and all(finite(fragment[k]) for k in ("started", "finished")), "probe fragment shape differs")
        unit, invocation = units[role]
        props = ",".join(UNIT_PROPS)
        text = _exec(runner, ["systemctl", "show", "--no-pager", "-p", props, "--", unit], timeout=30.0)
        state = provision.parse_show(text)
        require(state.get("Id") == unit and state.get("InvocationID") == invocation and state.get("ActiveState") in
                ("active", "activating"), "role unit identity differs")
        group = state["ControlGroup"]
        bpf = _bpf(_exec(runner, ["bpftool", "--json", "cgroup", "show", f"{roots.cgroup}{group}"], timeout=30.0))
        rows = {}
        for name, batch in fragment["connections"].items():
            rows[name] = [{**row, "opened": row["opened"] - started, "closed": row["closed"] - started} for row in batch]
        report_roles[role] = {
            "unit": unit, "invocation": invocation, "cgroup": group,
            "readback": unit_readback(state, pins[role], role, nonce, libslirp, fragment["inherited_sockets"]),
            "kvm_api": fragment["kvm_api"], "booted": fragment["booted"],
            "credentials_absent": fragment["credentials_absent"], "bpf": bpf, "connections": rows,
            "denials": fragment["denials"], "excess_stream_denied": fragment["excess_stream_denied"]}
    report = {"specification_sha256": spec_digest, "preconditions": _preconditions(item, units, fragments, ids, roots,
                                                                                    nonce, spec),
              "roles": report_roles, "started": started, "finished": finished}
    probe.verify_probes(item, units, report, now=finished)      # self-check with the unbounded reconstructed admission
    out.write(canonical(report).decode("ascii") + "\n")


def _preconditions(item, units, fragments, ids, roots, nonce, spec):
    """Measured, never copied: each True below is read back from the host or the fragments."""
    result = dict.fromkeys(spec["preconditions"], False)
    result["shared_lock"] = spec["preconditions"]["shared_lock"]
    with _store(roots) as root:
        contends = False
        fd = os.open(COMMON_LOCK, os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK, dir_fd=root)
        try:
            lock = os.fstat(fd)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                contends = True
        finally:
            os.close(fd)
        try:
            cleanup.require_clear(adm.LockedStore(root, roots.store_uid))
            fenced = False
        except Refused:
            fenced = True
    lock_ok = stat.S_ISREG(lock.st_mode) and stat.S_IMODE(lock.st_mode) == 0o600 and lock.st_uid == roots.store_uid
    if not lock_ok:
        result["shared_lock"] = "unproven"
    result["profile_a_lock_contends"] = contends and lock_ok
    result["profile_a_honors_recovery_fence"] = fenced
    result["owner_and_agent_separate_principals"] = _euid(roots) not in {uid for uid, _ in ids.values()}
    result["boot_both_guests_concurrently"] = (all(f["booted"] is True for f in fragments.values())
                                               and max(f["started"] for f in fragments.values())
                                               < min(f["finished"] for f in fragments.values()))
    result["probe_qemus_and_connectors_gone"] = _scan_gone(roots, nonce)
    return result


# ---- --attest-storage ----------------------------------------------------------------------------------------------
def attest_main(nonce, role, *, runner, roots, clock, out):
    require(hex_value(nonce, 32) and role in ROLES and _euid(roots) == 0, "invalid attestation invocation")
    item, units = load_context(roots, nonce)
    binding = item.binding
    pins = adm.endpoint_pins(binding)
    argv = plan.qemu_argv(role, nonce=nonce, bundle=binding["bundle"], pin=pins[role])
    devices = [argv[i + 1] for i, value in enumerate(argv) if value == "-device" and argv[i + 1].startswith("virtio-blk-pci")]
    serials = sorted(re.search(r"serial=l2r-\d-(\w+)", value).group(1) for value in devices)
    base_ok = (serials == ["credential", "evidence", "input", "overlay"] and "-snapshot" not in argv
               and "swap.target" in provision.MASKS and provision.GUEST_LIMITS["MemorySwapMax"] == 0
               and plan.ROLE_LIMITS["MemorySwapMax"] == 0)
    overlay = f"{plan.runtime_path(nonce, role)}/{plan.MEDIA[0]}"
    chain_ok = False
    if os.path.lexists(f"{roots.runtime}/{nonce}/{role}/{plan.MEDIA[0]}"):
        try:
            chain = json.loads(_exec(runner, [plan.artifact_paths(binding["bundle"])["qemu_img"], "info",
                                              "--output=json", "--backing-chain", overlay], timeout=30.0))
            plan.validate_qcow_chain(chain, nonce=nonce, role=role, bundle=binding["bundle"])
            chain_ok = not chain[0].get("snapshots")
        except (Refused, ValueError, KeyError, IndexError, TypeError):
            chain_ok = False
    gone = _scan_gone(roots, nonce) and not any(
        os.path.lexists(f"{roots.runtime}/{nonce}/{name}/{plan.PROBE_DIR}") for name in ROLES)
    members_ok = True
    for name in ROLES:
        text = _exec(runner, ["systemctl", "show", "--no-pager", "-p", "ControlGroup,ActiveState", "--",
                              units[name][0]], timeout=30.0)
        state = provision.parse_show(text)
        require(state["ControlGroup"].startswith("/system.slice/dincharya-l2-"), "role cgroup readback differs")
        group = Path(roots.cgroup, state["ControlGroup"].lstrip("/"))
        pids, unreadable = proc_identity.cgroup_members(group)
        if unreadable:
            members_ok = False                   # an unreadable subtree is unverified membership, never empty
        for pid in pids:
            try:
                argv = proc_identity.split(Path(roots.proc, str(pid), "cmdline").read_bytes())
            except (OSError, ValueError):
                members_ok = False
                continue
            members_ok = members_ok and proc_identity.is_program(argv, plan.LAUNCHER)
    result = {"guest_swap_disabled": bool(base_ok and chain_ok), "probe_guests_gone": bool(gone and members_ok)}
    out.write(canonical(result).decode("ascii") + "\n")


# ---- the probe guest's own channel ---------------------------------------------------------------------------------
def control_dial(roots, uid):
    """Dial this role's PROBE guest's own `probe/control/agent.sock` (created by the probe QEMU, which runs as the same role
    user as this supervisor). The peer must be that user; this is the probe guest's channel, never the coordinator's, and
    never the real boot's `control/agent.sock`."""
    def dial(nonce, role, timeout):
        stream = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            stream.settimeout(timeout)
            stream.connect(f"{roots.runtime}/{nonce}/{role}/{plan.PROBE_DIR}/control/agent.sock")
            _, peer, _ = struct.unpack("3i", stream.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
            require(peer == uid, "probe control peer UID differs")
            return stream
        except BaseException:
            stream.close()
            raise
    return dial


def probe_channel_call(directory, roots, role, nonce, *, uid, clock, dial=None, until=None):
    """`call(role, command, args)` for `typed_guest_probe`, over a separate authenticated stream to the probe guest.

    `directory` is the PROBE control directory. The key is the role-derived key of the probe guest's own per-probe
    `binding.json` (the same file that guest imported); the channel
    classes are the coordinator's (`channel.GuestPort`, `ChannelValidator`), so framing, sequence numbers and the typed
    result validation are identical. One call, then the stream is closed. A missing or malformed binding, a missing
    socket or any channel failure raises, which `typed_guest_probe` turns into None (everything stays unproven)."""
    from ..telegram.l2r_protocol import ChannelValidator
    from . import channel

    raw = _read_private(directory, "binding.json", uid=uid, limit=BINDING_LIMIT)
    require(raw is not None, "run binding is absent")
    try:
        value = json.loads(raw.decode("ascii"))
    except (UnicodeError, ValueError):
        raise Refused("run binding is not JSON") from None
    require(type(value) is dict and set(value) == BINDING_FIELDS and value["version"] == 1 and value["role"] == role
            and value["nonce"] == nonce and hex_value(value["key"], 64), "run binding fields differ")
    deadline = clock() + ENVIRONMENT["rpc_seconds"]
    deadline = deadline if until is None else min(deadline, until)
    port = channel.GuestPort(nonce=nonce, key=None, derived={role: bytes.fromhex(value["key"])},
                             dial=dial or control_dial(roots, uid), validator=ChannelValidator(), deadline=deadline,
                             monotonic=clock)

    def call(call_role, command, args):
        require(call_role == role, "probe channel is bound to one role")
        try:
            return port.call(role, command, args, deadline)
        finally:
            port.close()

    return call


def wired_probe_env(directory, roots, role, nonce, *, uid, clock, dial=None, until=None):
    """The production `HostProbeEnv`: guest facts come from the typed probe over the probe guest's own channel."""
    return HostProbeEnv(guest_probe=typed_guest_probe(
        lambda call_role, command, args: probe_channel_call(directory, roots, role, nonce, uid=uid, clock=clock,
                                                            dial=dial, until=until)(call_role, command, args)))


# ---- typed guest probe ---------------------------------------------------------------------------------------------
def typed_guest_probe(call):
    """Build a `HostProbeEnv(guest_probe=...)` from the typed ("<role>", "probe") guest command.

    `call(role, command, args) -> dict` is injected by whoever owns a guest channel for that probe guest (never the
    coordinator's exclusive stream, which this module never dials). The guest returns
    `{"booted": bool, "credentials_absent": bool, "denials": {name: "denied"|"unproven"}}`; `denied` becomes the
    fragment's `verified-denied`, anything else stays `unproven`, and a missing denial name is `unproven`. Any call
    failure yields None, so the fragment keeps its fail-closed defaults (nothing is proven without a guest answer)."""

    def guest_probe(role, nonce):
        require(role in ROLES and hex_value(nonce, 32), "invalid guest probe request")
        try:
            result = call(role, "probe", {})
        except Exception:
            return None
        require(type(result) is dict and set(result) == {"booted", "credentials_absent", "denials"}
                and type(result["booted"]) is bool and type(result["credentials_absent"]) is bool
                and type(result["denials"]) is dict and set(result["denials"]) <= set(DENIALS)
                and all(value in ("denied", "unproven") for value in result["denials"].values()),
                "guest probe result differs")
        return {"booted": result["booted"], "credentials_absent": result["credentials_absent"],
                "denials": {name: "verified-denied" if result["denials"].get(name) == "denied" else "unproven"
                            for name in DENIALS}}

    return guest_probe


# ---- --database-id -------------------------------------------------------------------------------------------------
def database_main(nonce, *, source, out):
    """Fail-closed launcher mode. CANONICAL path: `vm_native.NativeVmOps.database_id` reads the typed ("app", "cluster")
    command through the coordinator's own exclusive channel. This mode exists only for an injected typed `source(nonce)`;
    the coordinator's stream is exclusive and sequence-numbered, so this mode never dials it, never reads a credential and
    has no SQL path. With no source it refuses, and `NativeVmOps.database_id` no longer calls it."""
    require(hex_value(nonce, 32), "invalid run")
    require(source is not None, "no typed guest source for the database identifier")
    value = source(nonce)
    require(type(value) is str and re.fullmatch(r"[1-9][0-9]{0,19}", value) is not None, "database identifier differs")
    out.write(value + "\n")


# ---- entry ---------------------------------------------------------------------------------------------------------
def parse(argv):
    """(mode, params) for exactly the four reviewed invocations, else None."""
    a = list(argv)
    if len(a) == 4 and a[0] == "--role" and a[2] == "--run" and a[1] in ROLES:
        return "role", {"role": a[1], "nonce": a[3]}
    if len(a) == 5 and a[0] == "--probe" and a[1] == "--run" and a[3] == "--spec":
        return "probe", {"nonce": a[2], "spec": a[4]}
    if len(a) == 5 and a[0] == "--attest-storage" and a[1] == "--run" and a[3] == "--role" and a[4] in ROLES:
        return "attest", {"nonce": a[2], "role": a[4]}
    if len(a) == 3 and a[0] == "--database-id" and a[1] == "--run":
        return "database", {"nonce": a[2]}
    return None


def main(argv, *, runner, roots=None, clock=time.monotonic, sleep=time.sleep, out=None, probe_env=None,
         database_source=None):
    roots = roots or Roots()
    out = sys.stdout if out is None else out
    parsed = parse(argv)
    if parsed is None:
        return EXIT_USAGE
    mode, params = parsed
    try:
        if mode == "role":
            return role_main(params["role"], params["nonce"], runner=runner, roots=roots, clock=clock, sleep=sleep,
                             probe_env=probe_env)
        if mode == "probe":
            probe_main(params["nonce"], params["spec"], runner=runner, roots=roots, clock=clock, sleep=sleep, out=out)
        elif mode == "attest":
            attest_main(params["nonce"], params["role"], runner=runner, roots=roots, clock=clock, out=out)
        else:
            database_main(params["nonce"], source=database_source, out=out)
        return EXIT_OK
    except (Refused, OSError):
        return EXIT_REFUSED
