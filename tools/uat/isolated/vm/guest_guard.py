"""Privileged guest guard (L2R-GUEST-COMPLETE-02): the only root code the unprivileged control agent can reach.

The control agent has an empty capability set, a read-only stage directory and no right to manage the application worker
unit, so four things need a separate, tiny, network-less root service:

* `start-worker` / `worker-state` / `kill-worker` / `stop-worker`: exactly `dincharya-l2-worker.service` through
  `systemctl` with FIXED argv (no request value ever reaches an argv);
* `kill-worker` is bound to the exact worker PROCESS: the guard opens a pidfd, verifies the pid's start ticks AFTER the
  pidfd is held, signals through the pidfd (never by pid number or `systemctl kill`) and polls the pidfd for the exit;
* every request must come from the exact authorized agent INVOCATION (`AgentBinding`: peer pid is the agent unit's
  MainPID, its exe, full argv and cgroup are the reviewed ones), not merely from the agent's uid;
* `unstage`: overwrite-zero, fsync and unlink exactly this role's staged credential files, then read the absence back;
* `witness`: the root `/proc` descriptor scan, the tmpfs and persistent-root scans and the core-dump settings, returned as
  credential-free item records (names, types and counts only).

It is socket activated (`dincharya-l2-guard.socket`, `Accept=yes`, the connection arrives on descriptor 0), serves ONE
request line per connection, and refuses every connection whose `SO_PEERCRED` uid is not the agent uid, every unknown
command and every argument outside the fixed schema. It never reads file contents, never returns exception text, and never
accepts an executable, path or signal from a caller. `GuardClient` is the agent-side stub.
"""
import json
import os
import select
import signal
import socket
import struct
import subprocess
import time

from . import ROLES, Refused, proc_identity, require
from .guest_witness import CONSUMER_UNITS, GuestTeardown, consumer_uids
from ..telegram.l2r_protocol import TEARDOWN_ITEMS

SOCKET_PATH = "/run/dincharya-l2-guard.sock"
WORKER_UNIT = "dincharya-l2-worker.service"
SYSTEMCTL = "/usr/bin/systemctl"
AGENT_USER, WORKER_USER = "dincharya-l2-agent", "dincharya-l2-worker"
COMMANDS = ("start-worker", "worker-state", "kill-worker", "stop-worker", "unstage", "witness")
REQUEST_LIMIT, REPLY_LIMIT, IO_TIMEOUT_S = 512, 64 * 1024, 5.0
SYSTEMCTL_TIMEOUT_S, GONE_WAIT_S = 30.0, 10.0
ITEM_STATES = ("removed", "uncertain")
FORWARDER_UNITS = ("dincharya-l2-botapi.socket", "dincharya-l2-botapi.service")
PEERCRED = struct.Struct("3i")


class GuardError(Exception):
    """A fixed-code guard failure; never carries exception text."""


# --- argument schema: the only values a caller may influence ---------------------------------------------------------------
def parse_request(raw):
    """`{"cmd": C}` for every command except `kill-worker`, which is `{"cmd", "pid", "start_ticks"}` (both exact ints)."""
    require(isinstance(raw, bytes) and 0 < len(raw) <= REQUEST_LIMIT, "guard request size")
    try:
        value = json.loads(raw.decode("ascii"))
    except (UnicodeError, ValueError):
        raise Refused("guard request is not JSON") from None
    require(type(value) is dict and value.get("cmd") in COMMANDS, "unknown guard command")
    if value["cmd"] == "kill-worker":
        require(set(value) == {"cmd", "pid", "start_ticks"} and all(type(value[k]) is int and 0 < value[k] < 2**62
                                                                   for k in ("pid", "start_ticks")),
                "kill-worker needs the exact pid and start ticks")
    else:
        require(set(value) == {"cmd"}, "guard command takes no arguments")
    return value


def systemctl_argv(action, *extra):
    """Fixed argv for the one managed unit."""
    require(action in ("start", "stop", "show"), "unreviewed systemctl action")
    if action == "show":
        return [SYSTEMCTL, "show", "--property=MainPID", "--property=ActiveState", WORKER_UNIT]
    return [SYSTEMCTL, action, WORKER_UNIT]


def subprocess_runner(argv, *, timeout):
    """No shell, no caller input in argv, stdout bounded by the fixed `show` property list, stderr discarded."""
    try:
        done = subprocess.run(list(argv), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              text=True, timeout=timeout, check=False, shell=False,
                              env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"})
    except (subprocess.TimeoutExpired, OSError):
        return 1, ""
    return done.returncode, done.stdout[:2048]


def start_ticks(proc_root, pid):
    with open(f"{proc_root}/{pid}/stat", "rb") as stream:
        raw = stream.read(4096).decode("ascii", "replace")
    return int(raw.rsplit(")", 1)[1].split()[19])


def process_exited(fd, timeout):
    """True once the pidfd is readable (the process terminated); a pidfd becomes readable at exit, zombie or not."""
    poller = select.poll()
    poller.register(fd, select.POLLIN)
    return bool(poller.poll(max(0, int(timeout * 1000))))


def pidfd_pid(proc_root, fd):
    """The pid the pidfd currently refers to (`-1` once it exited), from the kernel's fdinfo of THIS process."""
    with open(f"{proc_root}/self/fdinfo/{fd}", "rb") as stream:
        for line in stream.read(4096).decode("ascii", "replace").splitlines():
            if line.startswith("Pid:"):
                return int(line.split()[1])
    raise ValueError("pidfd fdinfo carries no pid")


AGENT_UNIT = "dincharya-l2-agent.service"
AGENT_LAUNCHER = "/opt/dincharya-uat-vm-guest/bin/l2r-agent"   # provision.GUEST_ROOT/bin/l2r-agent (asserted equal by the tests)
AGENT_INTERPRETER = "/usr/bin/python3"


class AgentBinding:
    """Binds a privileged request to the exact authorized agent invocation, not just its uid.

    A peer is the authorized agent only if ALL of these hold, each read from the kernel or from systemd at request time:
    the agent unit is `active` with a well-formed InvocationID (and equal to the recorded one when `invocation` is given),
    the peer pid is that unit's `MainPID`, the peer's `/proc/<pid>/exe` is the reviewed interpreter, its complete argv is the
    reviewed `launcher serve --role ROLE` form (or the explicit `argv`), its cgroup is the unit's `ControlGroup`, and its
    start ticks are stable across the checks (and equal to the recorded ticks when `start_ticks` is given). Anything that
    cannot be read is a refusal.
    """

    def __init__(self, role, *, runner=None, proc_root="/proc", argv=None, interpreter=AGENT_INTERPRETER,
                 invocation=None, start_ticks=None, unit=AGENT_UNIT):
        require(role in ROLES, "invalid binding")
        self.role, self.runner, self.proc_root, self.unit = role, runner or subprocess_runner, str(proc_root), unit
        self.interpreter = interpreter
        self.argv = list(argv) if argv is not None else [interpreter, "-I", AGENT_LAUNCHER, "serve", "--role", role]
        self.invocation, self.start_ticks = invocation, start_ticks

    def _unit(self):
        code, out = self.runner([SYSTEMCTL, "show", "--property=MainPID", "--property=ActiveState",
                                 "--property=InvocationID", "--property=ControlGroup", self.unit],
                                timeout=SYSTEMCTL_TIMEOUT_S)
        require(code == 0, "agent unit state unavailable")
        values = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
        require(set(values) == {"MainPID", "ActiveState", "InvocationID", "ControlGroup"} and values["MainPID"].isdigit()
                and values["ActiveState"] == "active" and len(values["InvocationID"]) == 32
                and values["ControlGroup"].startswith("/"), "agent unit state differs")
        require(self.invocation is None or values["InvocationID"] == self.invocation, "agent invocation differs")
        return int(values["MainPID"]), values["ControlGroup"]

    def check(self, pid):
        require(type(pid) is int and pid > 0, "peer pid differs")
        main, group = self._unit()
        require(main == pid, "peer is not the agent unit's main process")
        ticks = start_ticks(self.proc_root, pid)
        require(self.start_ticks is None or ticks == self.start_ticks, "agent start ticks differ")
        base = f"{self.proc_root}/{pid}"
        require(os.path.realpath(os.readlink(f"{base}/exe")) == os.path.realpath(self.interpreter), "peer executable differs")
        with open(f"{base}/cmdline", "rb") as stream:
            require(proc_identity.split(stream.read(8192)) == self.argv, "peer command line differs")
        with open(f"{base}/cgroup", "rb") as stream:
            require(stream.read(4096).decode("utf-8", "replace").strip() == f"0::{group}", "peer cgroup differs")
        require(start_ticks(self.proc_root, pid) == ticks, "peer identity changed during verification")
        return True


# --- the guard -----------------------------------------------------------------------------------------------------------------
class Guard:
    def __init__(self, role, *, stage_dir, agent_uid, peer_binding=None, consumer_uids=(), runner=subprocess_runner,
                 proc_root="/proc", teardown_roots=None, sleep=time.sleep, monotonic=time.monotonic,
                 pidfd_open=None, pidfd_send_signal=None):
        require(role in ROLES and type(agent_uid) is int and agent_uid > 0, "invalid guard configuration")
        self.role, self.stage_dir, self.agent_uid = role, str(stage_dir), agent_uid
        self.peer_binding = peer_binding      # `check(pid) -> True`; without one EVERY request is refused (fail closed)
        self.pidfd_open = pidfd_open or os.pidfd_open
        self.pidfd_send_signal = pidfd_send_signal or signal.pidfd_send_signal
        self.consumer_uids, self.runner, self.proc_root = tuple(consumer_uids), runner, str(proc_root)
        self.teardown_roots = dict(teardown_roots or {})
        self.sleep, self.monotonic = sleep, monotonic

    # peer authentication is a precondition of everything else
    def handle(self, raw, peer_uid, peer_pid):
        if peer_uid != self.agent_uid:
            return {"ok": False, "error": "refused"}
        try:
            require(self.peer_binding is not None and self.peer_binding.check(peer_pid) is True,
                    "peer is not the authorized agent invocation")
        except Exception:
            return {"ok": False, "error": "refused"}
        try:
            request = parse_request(raw)
            result = getattr(self, "_" + request["cmd"].replace("-", "_"))(request, peer_pid)
        except Refused:
            return {"ok": False, "error": "refused"}
        except Exception:
            return {"ok": False, "error": "failed"}
        return {"ok": True, "result": result}

    # --- worker unit ---------------------------------------------------------------------------------------------------------
    def _show(self):
        code, out = self.runner(systemctl_argv("show"), timeout=SYSTEMCTL_TIMEOUT_S)
        require(code == 0, "worker unit state unavailable")
        values = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
        require(set(values) == {"MainPID", "ActiveState"} and values["MainPID"].isdigit(), "worker unit state differs")
        return int(values["MainPID"]), values["ActiveState"]

    def _identity(self, pid):
        return {"pid": pid, "start_ticks": start_ticks(self.proc_root, pid)}

    def _start_worker(self, request, peer_pid):
        code, _ = self.runner(systemctl_argv("start"), timeout=SYSTEMCTL_TIMEOUT_S)
        require(code == 0, "worker unit did not start")
        pid, state = self._show()
        require(state == "active" and pid > 0, "worker unit is not active")
        return self._identity(pid)

    def _worker_state(self, request, peer_pid):
        pid, state = self._show()
        if state != "active" or pid <= 0:
            return {"active": False, "pid": 0, "start_ticks": 0}
        return {"active": True, **self._identity(pid)}

    def _kill_worker(self, request, peer_pid):
        """SIGKILL the exact leased worker PROCESS. The pid is opened as a pidfd FIRST; the identity (start ticks, and that the
        pidfd still refers to this pid) is verified AFTER the pidfd is held; the signal goes through the pidfd, so a worker
        replacement after the check cannot receive it; death is the pidfd becoming readable. `gone` is never inferred from
        a path that merely cannot be read."""
        pid, state = self._show()
        require(state == "active" and pid == request["pid"], "only the exact leased worker instance is killed")
        try:
            fd = self.pidfd_open(pid)
        except OSError:
            raise Refused("worker process is not available") from None
        try:
            require(start_ticks(self.proc_root, pid) == request["start_ticks"], "worker instance differs")
            require(pidfd_pid("/proc", fd) == pid, "worker process identity differs")
            self.pidfd_send_signal(fd, signal.SIGKILL)
            return {"gone": process_exited(fd, GONE_WAIT_S)}
        except (OSError, ValueError):
            raise Refused("worker kill failed") from None
        finally:
            os.close(fd)

    def _stop_worker(self, request, peer_pid):
        code, _ = self.runner(systemctl_argv("stop"), timeout=SYSTEMCTL_TIMEOUT_S)
        pid, state = self._show()
        return {"stopped": code == 0 and state in ("inactive", "failed") and pid == 0}

    # --- staged credentials and the teardown scans ------------------------------------------------------------------------------
    def _unit_show(self, unit):
        """`LimitCORE` of one credential-consumer unit through the fixed-argv runner (no caller value reaches argv)."""
        require(unit in CONSUMER_UNITS, "unreviewed unit")
        code, out = self.runner([SYSTEMCTL, "show", "--property=LimitCORE", unit], timeout=SYSTEMCTL_TIMEOUT_S)
        require(code == 0, "unit state unavailable")
        values = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
        return {"LimitCORE": values.get("LimitCORE")}

    def _teardown(self, peer_pid):
        options = {"consumer_units": CONSUMER_UNITS, "unit_show": self._unit_show, **self.teardown_roots}
        return GuestTeardown(stage_dir=self.stage_dir, stop=lambda: True, markers=("dincharya.daily_live",),
                             consumer_uids=self.consumer_uids, proc_root=self.proc_root, self_pid=peer_pid, **options)

    def _stop_forwarder(self):
        """The Bot API forwarder holds the token in memory for the application role: stop its socket and service (fixed
        argv) BEFORE the staged files are wiped. The processes witness independently proves it is gone."""
        if self.role != "app":
            return None
        code, _ = self.runner([SYSTEMCTL, "stop", *FORWARDER_UNITS], timeout=SYSTEMCTL_TIMEOUT_S)
        return code == 0

    def _unstage(self, request, peer_pid):
        forwarder = self._stop_forwarder()
        teardown = self._teardown(peer_pid)
        item = teardown.credential_files(self.role)
        return {"credential_files": item, "wipes": teardown.wipes, "forwarder_stopped": forwarder}

    def _witness(self, request, peer_pid):
        probe = self._teardown(peer_pid)
        items = {"processes": probe.processes(), "credential_files": probe.credential_files_readback(self.role),
                 "temporary_storage": probe.temporary_storage(), "session_persistence": probe.session_persistence(),
                 "persistent_copies": probe.persistent_copies(), "core_dumps": probe.core_dumps()}
        assert tuple(items) == TEARDOWN_ITEMS
        return {"items": items}


# --- socket service ---------------------------------------------------------------------------------------------------------------
def peer_credentials(conn):
    pid, uid, _gid = PEERCRED.unpack(conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, PEERCRED.size))
    return uid, pid


def read_line(conn, limit=REQUEST_LIMIT):
    conn.settimeout(IO_TIMEOUT_S)
    data = b""
    while b"\n" not in data and len(data) <= limit:
        chunk = conn.recv(limit + 1 - len(data))
        if not chunk:
            break
        data += chunk
    line, newline, rest = data.partition(b"\n")
    return line if newline and not rest and 0 < len(line) <= limit else None


def serve_connection(guard, conn):
    """One request, one reply. A bad peer is answered with the fixed refusal and nothing else is read or run."""
    try:
        uid, pid = peer_credentials(conn)
        raw = read_line(conn)            # bounded and never parsed for a peer that is not the agent (`handle` checks first)
        reply = guard.handle(raw, uid, pid) if raw is not None else {"ok": False, "error": "refused"}
        conn.sendall(json.dumps(reply, sort_keys=True, separators=(",", ":")).encode("ascii") + b"\n")
    except (OSError, ValueError):
        pass
    finally:
        try:
            conn.close()
        except OSError:
            pass


def main(argv, *, conn_factory=None, getpwnam=None):
    """`serve --role ROLE`: the connection is descriptor 0 (socket unit with Accept=yes)."""
    if len(argv) != 3 or argv[0] != "serve" or argv[1] != "--role" or argv[2] not in ROLES:
        return 64
    import pwd
    lookup = getpwnam or pwd.getpwnam
    try:
        agent_uid = lookup(AGENT_USER).pw_uid
    except KeyError:
        return 69
    role = argv[2]
    guard = Guard(role, stage_dir="/run/dincharya-l2-credential", agent_uid=agent_uid, peer_binding=AgentBinding(role),
                  consumer_uids=consumer_uids((AGENT_USER, WORKER_USER), getpwnam))
    conn = conn_factory() if conn_factory else socket.socket(fileno=0)
    serve_connection(guard, conn)
    return 0


# --- agent-side stub -----------------------------------------------------------------------------------------------------------------
class GuardClient:
    """Typed calls to the guard. Every failure is a `GuardError` with a fixed code, never exception text."""

    def __init__(self, path=SOCKET_PATH, *, connect=None):
        self.path, self._connect = path, connect

    def _open(self):
        if self._connect is not None:
            return self._connect()
        conn = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        conn.settimeout(SYSTEMCTL_TIMEOUT_S + GONE_WAIT_S + 10)
        conn.connect(self.path)
        return conn

    def call(self, command, **args):
        require(command in COMMANDS, "unknown guard command")
        body = json.dumps({"cmd": command, **args}, sort_keys=True, separators=(",", ":")).encode("ascii") + b"\n"
        try:
            conn = self._open()
            try:
                conn.sendall(body)
                data = b""
                while not data.endswith(b"\n") and len(data) <= REPLY_LIMIT:
                    chunk = conn.recv(65536)
                    if not chunk:
                        break
                    data += chunk
            finally:
                conn.close()
            reply = json.loads(data.decode("ascii"))
        except (OSError, ValueError):
            raise GuardError("unavailable") from None
        if type(reply) is not dict or reply.get("ok") is not True or type(reply.get("result")) is not dict:
            raise GuardError("refused")
        return reply["result"]


def valid_item(item):
    return (type(item) is dict and set(item) == {"state", "scanned"} and item["state"] in ITEM_STATES
            and type(item["scanned"]) is int and 0 <= item["scanned"] <= 10_000_000)
