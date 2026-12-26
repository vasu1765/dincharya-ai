"""L2R-SUPERVISOR-01: offline tests for the role supervisor, launcher modes and host G-1 witnesses.

Every external action goes through a fake runner and every root is a temporary directory. Nothing here starts QEMU,
systemd, Docker, PostgreSQL or Telegram, and no result is live evidence. The fence in `vmhost.main` stays closed.
"""
from contextlib import redirect_stderr
import io
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

from tools.uat.isolated.telegram import vm_native, vmhost
from tools.uat.isolated.vm import (COMMON_LOCK, ENVIRONMENT, ROLES, Refused, admission, canonical, channel, cleanup,
                                   connector, digest, guest_adapters, guest_main, guest_native, host_witness, plan, probe,
                                   provision, supervisor)
from tests import test_uat_l2r_native_adapter as native
from tests.test_uat_l2r_vm import NONCE, PINS, admitted, invocations, stopped

UID, GID = os.geteuid(), os.getegid()
ROOT_SKIP = unittest.skipIf(UID == 0, "role supervisor tests need an unprivileged test user")
DB_ID = "7123456789012345678"


class Ticker:
    """Strictly increasing clock; `sleep` advances it."""

    def __init__(self, start=100.0, step=0.01):
        self.now, self.step, self.lock = start, step, threading.Lock()

    def __call__(self):
        with self.lock:
            self.now += self.step
            return self.now

    def sleep(self, seconds):
        with self.lock:
            self.now += seconds


def show_state(role, unit, invocation, **override):
    state = {"Id": unit, "InvocationID": invocation, "ActiveState": "active", "ControlGroup": f"/system.slice/{unit}",
             "User": f"dincharya-l2-{role}", "IPAddressDeny": "any", "IPAddressAllow": f"{PINS[role]}/32",
             "RestrictAddressFamilies": "AF_UNIX AF_INET", "ProtectSystem": "strict", "ProtectHome": "yes",
             "NoNewPrivileges": "yes", "CapabilityBoundingSet": "", "AmbientCapabilities": "", "DevicePolicy": "closed",
             "DeviceAllow": "/dev/kvm rw", "KillMode": "control-group", "RuntimeMaxUSec": "1h 30min", "Restart": "no",
             "LimitCORE": "0", "TasksMax": "64", "MemoryMax": str(2 * 1024**3), "MemorySwapMax": "0",
             "LimitNOFILE": "256", "LimitNPROC": "64", "ReadWritePaths": plan.runtime_path(NONCE, role)}
    state.update(override)
    return state


def chain(role, *, snapshots=None, bundle):
    overlay = f"{plan.runtime_path(NONCE, role)}/root.qcow2"
    base = plan.artifact_paths(bundle)["base_qcow2"]
    first = {"filename": overlay, "format": "qcow2", "backing-filename": base, "full-backing-filename": base,
             "backing-filename-format": "qcow2", "format-specific": {"data": {}}}
    if snapshots:
        first["snapshots"] = snapshots
    return [first, {"filename": base, "format": "qcow2", "format-specific": {"data": {}}}]


class FakeRunner:
    def __init__(self, test):
        self.test, self.calls, self.fail, self.overrides, self.qemu = test, [], set(), {}, None
        self.barrier = {}

    def run(self, argv, *, timeout, env, hold=0.0):
        self.calls.append((list(argv), timeout, dict(env), hold))
        key = tuple(argv)
        if any(key[:len(prefix)] == prefix for prefix in self.fail):
            return supervisor.Completed(1, "")
        for prefix, text in self.overrides.items():
            if key[:len(prefix)] == prefix:
                return supervisor.Completed(0, text)
        test = self.test
        if argv[0] == "systemctl":
            unit = argv[-1]
            role = "app" if "-app@" in unit else "client"
            props = show_state(role, unit, test.ids[role][1], **test.unit_override.get(role, {}))
            wanted = argv[argv.index("-p") + 1].split(",")
            return supervisor.Completed(0, "".join(f"{name}={props[name]}\n" for name in wanted if name in props))
        if argv[0] == "bpftool":
            return supervisor.Completed(0, json.dumps([{"id": 14, "attach_type": "ingress"},
                                                       {"id": 15, "attach_type": "egress"}]))
        if argv[0].endswith("qemu-img"):
            role = "app" if "/app/" in argv[-1] else "client"
            return supervisor.Completed(0, json.dumps(chain(role, snapshots=test.snapshots.get(role),
                                                            bundle=test.bundle)))
        if argv[0] == plan.CONNECTOR:
            if hold:
                barrier = self.barrier.setdefault(argv[3], threading.Barrier(2))
                barrier.wait(5)
            relay = Path(test.path / "runtime" / NONCE / argv[3] / "relay")
            try:
                with connector.connector_slot(str(relay), owner=UID):
                    return supervisor.Completed(0, "")
            except ValueError:
                return supervisor.Completed(1, "")
        if argv[0].endswith("qemu-system-x86_64") and any("/probe/" in part for part in argv):
            return test.probe_guest_process(argv)
        if argv[0].endswith("qemu-system-x86_64"):
            if isinstance(self.qemu, BaseException):
                raise self.qemu
            return supervisor.Completed(0 if self.qemu is None else self.qemu, "")
        return supervisor.Completed(0, "")


class FakeNet:
    def __init__(self, outcome="denied"):
        self.outcome, self.seen = outcome, []

    def attempt(self, kind, target):
        self.seen.append((kind, target))
        return self.outcome


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path.cwd(), prefix=".l2r-sup-")
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        for name in ("pending", "consumed", "recovery", "runtime", "proc", "cgroup"):
            (self.path / name).mkdir(mode=0o700)
        (self.path / COMMON_LOCK).touch(mode=0o600)
        self.fd = os.open(self.path, admission._DIR)
        self.addCleanup(os.close, self.fd)
        self.item, self.ids = admitted(), None
        self.ids = invocations(self.item)
        self.bundle = self.item.binding["bundle"]
        self.unit_override, self.snapshots = {}, {}
        record = self.path / "consumed" / f"{self.item.selector}.json"
        record.write_bytes(self.item._record)
        record.chmod(0o600)
        with admission.lock_store_fd(self.fd, uid=UID) as store:
            recovery = cleanup.Recovery.begin(store, self.item)
            recovery.record_units(self.ids)
        self.runtime_fd = os.open(self.path / "runtime", admission._DIR)
        self.addCleanup(os.close, self.runtime_fd)
        provision.provision_run_tree(self.runtime_fd, NONCE, uids=dict.fromkeys(ROLES, UID),
                                     gids=dict.fromkeys(ROLES, GID), owner=UID, chown=lambda *a: None)
        self.clock = Ticker()
        self.runner = FakeRunner(self)
        self.out = io.StringIO()
        self.killed, self.probe_behaviour, self.probe_events = [], "serve", []
        self.probe_stop = threading.Event()

    # ---- the probe guest's QEMU: a process row in the fake /proc and a socket the guest serves, until it is killed -----
    def probe_guest_process(self, argv):
        role = "app" if "/app/" in argv[argv.index("-chardev") + 1] else "client"
        self.probe_events.append(("start", role))
        pid = 7000 + len(self.probe_events)
        row = self.path / "proc" / str(pid)
        row.mkdir()
        (row / "cmdline").write_bytes(b"\0".join(part.encode() for part in argv) + b"\0")
        self.probe_pid = pid
        if self.probe_behaviour != "silent":
            (self.path / "runtime" / NONCE / role / plan.PROBE_DIR / "control" / "agent.sock").write_bytes(b"")
        if self.probe_behaviour == "exit":
            (row / "cmdline").unlink()
            row.rmdir()
            return supervisor.Completed(1, "")
        self.probe_stop.wait(20)
        return supervisor.Completed(137, "")

    def fake_kill(self, pid, sig):
        self.killed.append((pid, sig))
        self.probe_events.append(("kill", pid))
        if self.probe_behaviour == "immortal":
            return
        row = self.path / "proc" / str(pid)
        (row / "cmdline").unlink()
        row.rmdir()
        self.probe_stop.set()

    def roots(self, **overrides):
        values = dict(runtime=str(self.path / "runtime"), store=str(self.path), store_fd=self.fd, store_uid=UID,
                      proc=str(self.path / "proc"), cgroup=str(self.path / "cgroup"), euid=0, owner_uid=UID,
                      role_ids=lambda role: (2001, 3001) if role == "app" else (2002, 3002),
                      chown=lambda fd, uid, gid: None, fs_owner=lambda role: UID, seconds=600.0, kill=self.fake_kill,
                      hasher=lambda path: self.item.binding["artifacts"]["libslirp"])
        values.update(overrides)
        return supervisor.Roots(**values)

    def control(self, role):
        return self.path / "runtime" / NONCE / role / "control"

    def run_main(self, argv, **kwargs):
        options = dict(runner=self.runner, roots=self.roots(), clock=self.clock, sleep=self.clock.sleep, out=self.out)
        options.update(kwargs)
        return supervisor.main(argv, **options)


# ---- the role supervisor -------------------------------------------------------------------------------------------
@ROOT_SKIP
class RoleSupervisor(Base):
    def roots(self, **overrides):
        return super().roots(**{"euid": UID, **overrides})

    def prepare(self, role="app", *, launch=True, binding=True, media=True):
        argv = plan.qemu_argv(role, nonce=NONCE, bundle=self.bundle, pin=PINS[role])
        control = self.control(role)
        if binding:
            guest_main.write_binding(str(control / "binding.json"), role, NONCE, bytes(range(32)))
        if media:
            for name in plan.MEDIA:
                (self.path / "runtime" / NONCE / role / name).write_bytes(b"\0" * 8)
        if launch:
            self.write_launch(role, argv)
        return argv

    def probe_tree(self, role):
        return self.path / "runtime" / NONCE / role / plan.PROBE_DIR

    def prepare_probe(self, role="app", *, launch=True, binding=True, media=True, argv=None, socket=False):
        """What the coordinator leaves for the role supervisor: `<role>/probe/{media, control/{binding,launch}}`."""
        base = self.probe_tree(role)
        (base / "control").mkdir(parents=True, mode=0o700)
        if binding:
            guest_main.write_binding(str(base / "control" / "binding.json"), role, NONCE, bytes(range(32, 64)))
        if media:
            for name in plan.MEDIA:
                (base / name).write_bytes(b"\0" * 8)
        if socket:
            (base / "control" / "agent.sock").write_bytes(b"")
        argv = plan.qemu_argv(role, nonce=NONCE, bundle=self.bundle, pin=PINS[role], probe=True) if argv is None else argv
        if launch:
            (base / "control" / "launch.json").write_bytes(canonical(argv))
            (base / "control" / "launch.json").chmod(0o600)
        return argv

    def write_launch(self, role, argv, *, mode=0o600, data=None):
        path = self.control(role) / "launch.json"
        path.write_bytes(canonical(argv) if data is None else data)
        path.chmod(mode)

    def run_role(self, role="app", **kwargs):
        return self.run_main(["--role", role, "--run", NONCE], **kwargs)

    def test_happy_path_launches_the_exact_plan_and_writes_a_bounded_exit_record(self):
        argv = self.prepare()
        self.assertEqual(self.run_role(), supervisor.EXIT_OK)
        launched = [call for call in self.runner.calls if call[0][0].endswith("qemu-system-x86_64")]
        self.assertEqual(len(launched), 1)
        self.assertEqual(launched[0][0], argv)
        self.assertEqual(launched[0][2], {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"})
        self.assertLessEqual(launched[0][1], 600.0)
        info = (self.control("app") / "exit.json").stat()
        self.assertEqual(stat.S_IMODE(info.st_mode), 0o600)
        record = json.loads((self.control("app") / "exit.json").read_text())
        self.assertEqual({k: record[k] for k in ("version", "role", "nonce", "status", "returncode")},
                         {"version": 1, "role": "app", "nonce": NONCE, "status": "exited", "returncode": 0})
        self.assertLess(info.st_size, 512)
        for call in self.runner.calls:
            self.assertFalse(provision.scan_for_credentials(call[0], call[2], hashes=False))

    def test_nonzero_exit_and_deadline_are_recorded_and_distinguished(self):
        self.prepare()
        self.runner.qemu = 3
        self.assertEqual(self.run_role(), supervisor.EXIT_GUEST_FAILED)
        self.assertEqual(json.loads((self.control("app") / "exit.json").read_text())["status"], "failed")
        (self.control("app") / "exit.json").unlink()
        self.runner.qemu = subprocess.TimeoutExpired(["qemu"], 1)
        self.assertEqual(self.run_role(), supervisor.EXIT_DEADLINE)
        self.assertEqual(json.loads((self.control("app") / "exit.json").read_text())["status"], "deadline")

    def test_missing_launch_file_times_out_without_launching(self):
        self.prepare(launch=False)
        self.assertEqual(self.run_role(roots=self.roots(seconds=3.0)), supervisor.EXIT_REFUSED)
        self.assertEqual(self.runner.calls, [])

    def test_every_refusal_happens_before_the_runner_is_called(self):
        good = plan.qemu_argv("app", nonce=NONCE, bundle=self.bundle, pin=PINS["app"])
        token = "123456789:" + "A" * 35
        cases = {
            "launch file is group readable": dict(mode=0o640),
            "non canonical JSON": dict(data=b'{"b": 1, "a": 2}'),
            "not a list": dict(data=canonical({"argv": good})),
            "non string argv": dict(data=canonical(good + [7])),
            "extra argument": dict(argv=good + ["-snapshot"]),
            "changed role argument": dict(argv=[v.replace("restrict=on", "restrict=off") for v in good]),
            "other role argv": dict(argv=plan.qemu_argv("client", nonce=NONCE, bundle=self.bundle, pin=PINS["client"])),
            "credential shaped argv": dict(argv=good + [token]),
            "other nonce": dict(argv=plan.qemu_argv("app", nonce="b" * 32, bundle=self.bundle, pin=PINS["app"])),
            "bundle outside the install root": dict(argv=["/tmp/qemu-system-x86_64", *good[1:]]),
            "empty": dict(argv=[]),
        }
        for name, case in cases.items():
            with self.subTest(name):
                self.setUp()
                self.prepare(launch=False)
                self.write_launch("app", case.get("argv", good), mode=case.get("mode", 0o600), data=case.get("data"))
                self.assertEqual(self.run_role(roots=self.roots(seconds=3.0)), supervisor.EXIT_REFUSED)
                self.assertEqual(self.runner.calls, [])

    def test_wrong_owner_directory_symlinked_launch_and_hardlinked_launch_are_refused(self):
        self.prepare()
        self.assertEqual(self.run_role(roots=self.roots(euid=UID + 1)), supervisor.EXIT_REFUSED)
        link = self.control("app") / "launch.json"
        data = link.read_bytes()
        link.unlink()
        (self.control("app") / "real.json").write_bytes(data)
        os.symlink("real.json", link)
        self.assertEqual(self.run_role(roots=self.roots(seconds=3.0)), supervisor.EXIT_REFUSED)
        link.unlink()
        os.link(self.control("app") / "real.json", link)
        (self.control("app") / "real.json").chmod(0o600)
        self.assertEqual(self.run_role(roots=self.roots(seconds=3.0)), supervisor.EXIT_REFUSED)
        self.assertEqual(self.runner.calls, [])

    def test_missing_or_wrong_binding_media_or_stale_socket_refuse_launch(self):
        self.prepare(binding=False)
        self.assertEqual(self.run_role(), supervisor.EXIT_REFUSED)
        guest_main.write_binding(str(self.control("app") / "binding.json"), "client", NONCE, bytes(range(32)))
        self.assertEqual(self.run_role(), supervisor.EXIT_REFUSED)       # another role's binding
        (self.control("app") / "binding.json").unlink()
        guest_main.write_binding(str(self.control("app") / "binding.json"), "app", NONCE, bytes(range(32)))
        os.chmod(self.control("app") / "binding.json", 0o640)
        self.assertEqual(self.run_role(), supervisor.EXIT_REFUSED)       # not owner-only
        self.assertEqual(self.runner.calls, [])
        self.setUp()
        self.prepare(media=False)
        self.assertEqual(self.run_role(), supervisor.EXIT_REFUSED)       # media not prepared
        self.assertEqual(self.runner.calls, [])
        self.setUp()
        self.prepare()
        (self.control("app") / "agent.sock").write_bytes(b"")             # stale control socket
        self.assertEqual(self.run_role(), supervisor.EXIT_REFUSED)
        self.assertEqual(self.runner.calls, [])

    def test_root_and_malformed_invocations_are_refused(self):
        self.prepare()
        self.assertEqual(self.run_role(roots=self.roots(euid=0)), supervisor.EXIT_REFUSED)
        for argv in (["--role", "app"], ["--role", "other", "--run", NONCE], ["--role", "app", "--run", "x"],
                     ["--role", "app", "--run", NONCE, "--extra"], []):
            with self.subTest(argv=argv):
                self.assertIn(self.run_main(argv), (supervisor.EXIT_USAGE, supervisor.EXIT_REFUSED))
        self.assertEqual(self.runner.calls, [])

    def test_probe_phase_precedes_launch_and_writes_a_private_fragment(self):
        self.prepare(launch=False)
        request = {"version": 1, "role": "app", "nonce": NONCE, "spec": "e" * 64, "pin": PINS["app"],
                   "cross_pin": PINS["client"]}
        (self.control("app") / "probe-request.json").write_bytes(canonical(request))
        (self.control("app") / "probe-request.json").chmod(0o600)
        net = FakeNet()
        env = supervisor.HostProbeEnv(net=net, kvm=lambda: 12, sockets=lambda: [], slot_owner=UID, env={},
                                      guest_probe=lambda role, nonce: {
                                          "booted": True, "credentials_absent": True,
                                          "denials": dict.fromkeys(supervisor.DENIALS, "verified-denied")})
        argv = plan.qemu_argv("app", nonce=NONCE, bundle=self.bundle, pin=PINS["app"])
        state = {"fragment": None}

        def sleep(seconds):
            if (self.control("app") / "probe-role.json").exists() and state["fragment"] is None:
                state["fragment"] = json.loads((self.control("app") / "probe-role.json").read_text())
                self.write_launch("app", argv)
            self.clock.sleep(seconds)

        self.assertEqual(self.run_role(probe_env=env, sleep=sleep), supervisor.EXIT_OK)
        fragment = state["fragment"]
        self.assertEqual(fragment["kvm_api"], 12)
        self.assertTrue(fragment["booted"] and fragment["credentials_absent"] and fragment["excess_stream_denied"])
        self.assertEqual({k: len(v) for k, v in fragment["connections"].items()},
                         {"allowed": 1, "repeated": 2, "concurrent": 2})
        concurrent = fragment["connections"]["concurrent"]
        self.assertLess(max(r["opened"] for r in concurrent), min(r["closed"] for r in concurrent))
        self.assertEqual(set(fragment["denials"]["host-unit"]), set(supervisor.DENIALS))
        self.assertTrue(all(v == "verified-denied" for v in fragment["denials"]["host-unit"].values()))
        self.assertIn(("tcp4", (PINS["client"], 443)), net.seen)          # the cross-role target is the other pin
        self.assertFalse((self.control("app") / "probe-request.json").exists())
        self.assertEqual(sorted(call[0][0] for call in self.runner.calls).count(plan.CONNECTOR), 6)
        self.assertGreaterEqual(max(call[3] for call in self.runner.calls), 1.0)

    # ---- production wiring of the typed guest probe (the probe guest's OWN channel) ---------------------------------
    class Stream:
        """One stream of the probe guest's own channel: frames go to the REAL dispatcher of the REAL probe-only agent."""

        def __init__(self, dispatcher):
            self.dispatcher, self.reply, self.closed = dispatcher, bytearray(), False

        def settimeout(self, value):
            pass

        def sendall(self, frame):
            self.reply.extend(self.dispatcher.exchange(frame))

        def recv(self, cap):
            chunk = bytes(self.reply[:cap])
            del self.reply[:cap]
            return chunk

        def close(self):
            self.closed = True

    def probe_guest(self, role, *, key=None, net=None, booted=True):
        """A credential-free guest (empty stage directory, the real `GuestProbe`) served by `ProbeOnlyAgent` behind the
        real `GuestDispatcher`, keyed from this role's `binding.json` exactly like the guest imports it."""
        root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=self.path)))
        (root / "stage").mkdir()
        (root / "proc" / "1").mkdir(parents=True)
        (root / "proc" / "1" / "comm").write_text("systemd\n" if booted else "init\n")
        (root / "proc" / "uptime").write_text("12.5 3.0\n")
        guest = guest_adapters.GuestProbe(role, root / "stage", net=net or FakeNet("denied"), proc_root=str(root / "proc"),
                                          run_systemd=str(root), environ={})
        document = json.loads((self.probe_tree(role) / "control" / "binding.json").read_text())
        frames = channel.Frames(bytes.fromhex(document["key"]) if key is None else key, NONCE, role)
        agent = guest_native.ProbeOnlyAgent(role, guest.run, wall=lambda: 1.0, monotonic=lambda: 2.0)
        dispatcher = channel.GuestDispatcher(frames, agent)

        def dial(nonce, called, timeout):
            return self.Stream(dispatcher)

        return dial

    def wired_fragment(self, role="app", *, guest=None, binding=True):
        """Run the real role supervisor with NO injected probe environment (the production path); `guest(role)` builds the
        dialer of the probe guest once the binding exists. Returns (exit code, fragment, roles dialed)."""
        self.prepare(role, launch=False)
        self.prepare_probe(role, binding=binding)
        request = {"version": 1, "role": role, "nonce": NONCE, "spec": "e" * 64, "pin": PINS[role],
                   "cross_pin": PINS["app" if role == "client" else "client"]}
        (self.control(role) / "probe-request.json").write_bytes(canonical(request))
        (self.control(role) / "probe-request.json").chmod(0o600)
        argv = plan.qemu_argv(role, nonce=NONCE, bundle=self.bundle, pin=PINS[role])
        state, dialed = {"fragment": None}, []
        build = (guest or self.probe_guest) if binding else None
        inner = build(role) if build else None

        def dial(nonce, called, timeout):
            dialed.append(called)
            if inner is None:
                raise AssertionError("a guest was dialed without a binding")
            return inner(nonce, called, timeout)

        class Env(supervisor.HostProbeEnv):      # only the host-unit measurements are faked; the guest hook is production's
            def __init__(self, **kwargs):
                super().__init__(net=FakeNet(), kvm=lambda: 12, sockets=lambda: [], slot_owner=UID, env={}, **kwargs)

        def sleep(seconds):
            path = self.control(role) / "probe-role.json"
            if path.exists() and state["fragment"] is None:
                state["fragment"] = json.loads(path.read_text())
                self.write_launch(role, argv)
            self.clock.sleep(seconds)

        with patch.object(supervisor, "HostProbeEnv", Env), patch.object(supervisor, "control_dial", lambda r, u: dial):
            code = self.run_role(role, sleep=sleep)
        self.probe_stop.set()
        return code, state["fragment"], dialed

    def test_production_probe_path_proves_guest_facts_only_from_the_typed_probe_result(self):
        for role in ROLES:
            with self.subTest(role=role):
                self.setUp()
                code, fragment, dialed = self.wired_fragment(role)
                self.assertEqual(code, supervisor.EXIT_OK)
                self.assertEqual(dialed, [role])                           # one stream, the probe guest's own
                self.assertTrue(fragment["booted"] and fragment["credentials_absent"])
                self.assertEqual(fragment["denials"]["guest"], dict.fromkeys(supervisor.DENIALS, "verified-denied"))
                self.assertEqual(fragment["denials"]["host-unit"], dict.fromkeys(supervisor.DENIALS, "verified-denied"))

    def test_every_missing_or_unproven_guest_fact_stays_unproven_so_probe_refuses(self):
        def unreachable(role):
            def dial(nonce, called, timeout):
                raise OSError("no control socket")
            return dial

        refused = {"booted": False, "credentials_absent": False}
        cases = {"no binding": dict(binding=False),
                 "no probe guest": dict(guest=unreachable),
                 "guest keyed differently": dict(guest=lambda role: self.probe_guest(role, key=bytes(range(1, 33))))}
        for name, kwargs in cases.items():
            with self.subTest(name):
                self.setUp()
                code, fragment, _ = self.wired_fragment(**kwargs)
                if name == "no binding":      # no per-probe binding: the probe phase refuses and writes NO fragment
                    self.assertEqual((code, fragment), (supervisor.EXIT_REFUSED, None))
                    self.assertEqual(self.probe_events, [])
                    continue
                self.assertEqual(code, supervisor.EXIT_OK)         # the supervisor launches and `--probe` judges
                self.assertEqual({k: fragment[k] for k in refused}, refused)
                self.assertEqual(fragment["denials"]["guest"], dict.fromkeys(supervisor.DENIALS, "unproven"))
        # a guest that answers but proves less: only what it denied with evidence is verified-denied
        self.setUp()
        _, fragment, _ = self.wired_fragment(guest=lambda role: self.probe_guest(role, booted=False,
                                                                                 net=FakeNet("unknown")))
        self.assertFalse(fragment["booted"])
        self.assertEqual(fragment["denials"]["guest"], dict.fromkeys(supervisor.DENIALS, "unproven"))

    # ---- the probe guest itself: boot, dial, stop, and every refusal ---------------------------------------------------
    def request_probe(self, role="app"):
        request = {"version": 1, "role": role, "nonce": NONCE, "spec": "e" * 64, "pin": PINS[role],
                   "cross_pin": PINS["app" if role == "client" else "client"]}
        (self.control(role) / "probe-request.json").write_bytes(canonical(request))
        (self.control(role) / "probe-request.json").chmod(0o600)

    def qemu_calls(self):
        return [call[0] for call in self.runner.calls if call[0][0].endswith("qemu-system-x86_64")]

    def test_probe_guest_is_booted_through_the_runner_stopped_and_verified_gone_before_the_real_boot(self):
        code, fragment, dialed = self.wired_fragment("app")
        self.assertEqual(code, supervisor.EXIT_OK)
        probe_argv = plan.qemu_argv("app", nonce=NONCE, bundle=self.bundle, pin=PINS["app"], probe=True)
        real_argv = plan.qemu_argv("app", nonce=NONCE, bundle=self.bundle, pin=PINS["app"])
        self.assertEqual(self.qemu_calls(), [probe_argv, real_argv])           # same runner path; probe first, real second
        self.assertNotEqual(probe_argv, real_argv)
        for part in probe_argv:                                                   # nothing of the real boot is shared
            self.assertNotIn(f"{plan.runtime_path(NONCE, 'app')}/control", part)
        self.assertIn(f"{plan.runtime_path(NONCE, 'app')}/probe/control/agent.sock", " ".join(probe_argv))
        self.assertEqual([event[0] for event in self.probe_events], ["start", "kill"])
        self.assertEqual(self.killed[0][0], self.probe_pid)
        self.assertEqual(os.listdir(self.path / "proc"), [])                      # the probe QEMU process row is gone
        self.assertFalse((self.control("app") / "agent.sock").exists())          # the real boot's stale-socket rule holds
        self.assertTrue(fragment["booted"] and fragment["credentials_absent"])
        self.assertEqual(dialed, ["app"])

    def test_a_probe_guest_that_never_serves_or_dies_early_leaves_every_guest_fact_unproven_and_is_still_stopped(self):
        for behaviour in ("silent", "exit"):
            with self.subTest(behaviour):
                self.setUp()
                self.probe_behaviour = behaviour
                code, fragment, dialed = self.wired_fragment("client", guest=lambda role: (lambda *a: 1 / 0))
                self.assertEqual(code, supervisor.EXIT_OK)
                self.assertEqual(dialed, [])                                        # never dialed without a live socket
                self.assertFalse(fragment["booted"] or fragment["credentials_absent"])
                self.assertEqual(fragment["denials"]["guest"], dict.fromkeys(supervisor.DENIALS, "unproven"))
                self.assertEqual(os.listdir(self.path / "proc"), [])

    def test_a_probe_guest_that_survives_its_kill_refuses_and_writes_no_fragment(self):
        self.probe_behaviour = "immortal"
        self.prepare(launch=False)
        self.prepare_probe()
        self.request_probe()
        with patch.object(supervisor.ProbeGuest, "JOIN_SECONDS", 0.2):
            self.assertEqual(self.run_role(roots=self.roots(seconds=60.0), probe_env=supervisor.HostProbeEnv(
                net=FakeNet(), kvm=lambda: 12, sockets=lambda: [], slot_owner=UID, env={},
                guest_probe=lambda role, nonce: None)), supervisor.EXIT_REFUSED)
        self.probe_stop.set()
        self.assertFalse((self.control("app") / "probe-role.json").exists())
        self.assertEqual(len(self.killed), 1)

    def test_probe_launch_record_media_binding_and_socket_deviations_refuse_before_any_qemu(self):
        good = plan.qemu_argv("app", nonce=NONCE, bundle=self.bundle, pin=PINS["app"], probe=True)
        real = plan.qemu_argv("app", nonce=NONCE, bundle=self.bundle, pin=PINS["app"])
        cases = {"launch record absent": dict(launch=False),
                 "binding absent": dict(binding=False),
                 "media absent": dict(media=False),
                 "stale probe socket": dict(socket=True),
                 "the real boot's argv": dict(argv=real),
                 "another pin": dict(argv=plan.qemu_argv("app", nonce=NONCE, bundle=self.bundle, pin=PINS["client"],
                                                         probe=True)),
                 "extra argument": dict(argv=good + ["-snapshot"]),
                 "credential shaped argv": dict(argv=good + ["123456789:" + "A" * 35])}
        for name, case in cases.items():
            with self.subTest(name):
                self.setUp()
                self.prepare(launch=False)
                self.prepare_probe(**case)
                self.request_probe()
                env = supervisor.HostProbeEnv(net=FakeNet(), kvm=lambda: 12, sockets=lambda: [], slot_owner=UID, env={},
                                              guest_probe=lambda role, nonce: None)
                self.assertEqual(self.run_role(roots=self.roots(seconds=3.0), probe_env=env), supervisor.EXIT_REFUSED)
                self.assertEqual(self.qemu_calls(), [])
                self.assertFalse((self.control("app") / "probe-role.json").exists())

    def test_the_probe_dial_targets_only_the_probe_guests_own_socket_and_peer(self):
        import socket as socket_module
        import struct as struct_module
        seen = []

        class Sock:
            def __init__(self, *args):
                self.closed = False

            def settimeout(self, value):
                pass

            def connect(self, path):
                seen.append(path)

            def getsockopt(self, *args):
                return struct_module.pack("3i", 1, UID, GID)

            def close(self):
                self.closed = True

        with patch.object(socket_module, "socket", Sock):
            stream = supervisor.control_dial(self.roots(), UID)(NONCE, "app", 1.0)
            self.assertIsInstance(stream, Sock)
            with patch.object(Sock, "getsockopt", lambda self, *a: struct_module.pack("3i", 1, UID + 1, GID)):
                with self.assertRaises(Refused):
                    supervisor.control_dial(self.roots(), UID)(NONCE, "app", 1.0)
        self.assertEqual(seen[0], f"{self.path}/runtime/{NONCE}/app/probe/control/agent.sock")
        self.assertNotEqual(seen[0], f"{self.path}/runtime/{NONCE}/app/control/agent.sock")

    def test_probe_denials_need_positive_evidence_and_guest_facts_default_to_unproven(self):
        env = supervisor.HostProbeEnv(net=FakeNet("reached"), env={"HTTP_PROXY": "x"})
        self.assertTrue(all(v == "unproven" for v in env.denials("app", PINS["app"], PINS["client"]).values()))
        env = supervisor.HostProbeEnv(net=FakeNet("denied"), env={"https_proxy": "x"})
        result = env.denials("app", PINS["app"], PINS["client"])
        self.assertEqual(result["proxy"], "unproven")
        self.assertEqual(result["dns"], "verified-denied")
        for outcome in ("unknown", "reached"):
            self.assertNotIn("verified-denied", supervisor.HostProbeEnv(net=FakeNet(outcome), env={}).denials(
                "app", PINS["app"], PINS["client"]).values())

    def test_socket_net_never_counts_a_refused_tcp_connection_as_denied(self):
        net = supervisor.SocketNet()
        with patch("socket.socket") as factory:
            factory.return_value.__enter__.return_value.connect.side_effect = ConnectionRefusedError(111, "x")
            self.assertEqual(net.attempt("tcp4", ("127.0.0.1", 443)), "unknown")
            factory.return_value.__enter__.return_value.connect.side_effect = PermissionError(1, "x")
            self.assertEqual(net.attempt("tcp4", ("127.0.0.1", 443)), "denied")
            factory.return_value.__enter__.return_value.connect.side_effect = FileNotFoundError(2, "x")
            self.assertEqual(net.attempt("unix", "/run/docker.sock"), "denied")
            self.assertEqual(net.attempt("tcp4", ("127.0.0.1", 443)), "unknown")

    def test_excess_stream_is_denied_by_the_real_slot_lock_not_by_assertion(self):
        env = supervisor.HostProbeEnv(slot_owner=UID)
        rows, denied = env.connections("app", NONCE, PINS["app"], self.clock, self.runner,
                                       str(self.path / "runtime" / NONCE / "app" / "relay"))
        self.assertTrue(denied)
        self.assertEqual(len(rows["concurrent"]), 2)


# ---- probe, storage attestation and database identifier -------------------------------------------------------------
class Coordinator(Base):
    def fragment(self, role, started, finished, **override):
        pin = PINS[role]
        rel = lambda i, s, e: {"connection": i, "target": [pin, 443], "opened": started + s, "closed": started + e}
        value = {"version": 1, "role": role, "nonce": NONCE, "spec": self.spec_digest, "started": started,
                 "finished": finished, "kvm_api": 12, "booted": True, "credentials_absent": True,
                 "inherited_sockets": [], "excess_stream_denied": True,
                 "connections": {"allowed": [rel(1, 1, 2)], "repeated": [rel(2, 2, 3), rel(3, 3, 4)],
                                 "concurrent": [rel(4, 4, 7), rel(5, 5, 8)]},
                 "denials": {"guest": dict.fromkeys(supervisor.DENIALS, "verified-denied"),
                             "host-unit": dict.fromkeys(supervisor.DENIALS, "verified-denied")}}
        value.update(override)
        return value

    def spec_argv(self):
        self.spec = probe.probe_plan(self.item, self.item.invocations(self.ids))
        self.spec_digest = digest(self.spec)
        return ["--probe", "--run", NONCE, "--spec", self.spec_digest]

    def sleeper(self, fragments, written=None):
        def sleep(seconds):
            for role in ROLES:
                path = self.control(role) / "probe-role.json"
                request = self.control(role) / "probe-request.json"
                if request.exists() and not path.exists() and role in fragments:
                    if written is not None:
                        written.append(json.loads(request.read_text()))
                    path.write_bytes(canonical(fragments[role]))
                    path.chmod(0o600)
                    request.unlink()          # the role supervisor consumes its request
            self.clock.sleep(seconds)
        return sleep

    def run_probe(self, fragments, **kwargs):
        argv = self.spec_argv()
        with admission.lock_store_fd(self.fd, uid=UID):          # the owner unit holds the shared lock
            return self.run_main(argv, sleep=self.sleeper(fragments), **kwargs)

    def good_fragments(self):
        self.spec_argv()
        return {"app": self.fragment("app", 101.0, 110.0), "client": self.fragment("client", 102.0, 111.0)}

    def test_probe_report_is_canonical_accepted_by_verify_probes_and_credential_free(self):
        fragments = self.good_fragments()
        written = []
        argv = self.spec_argv()
        with admission.lock_store_fd(self.fd, uid=UID):
            code = self.run_main(argv, sleep=self.sleeper(fragments, written))
        self.assertEqual(code, supervisor.EXIT_OK, self.out.getvalue())
        text = self.out.getvalue()
        self.assertTrue(text.endswith("\n") and text.count("\n") == 1)
        report = admission.decode(text.strip().encode("ascii"))
        proof = probe.verify_probes(self.item, self.item.invocations(self.ids), report, now=report["finished"])
        self.assertEqual(proof.nonce, NONCE)
        self.assertEqual(report["preconditions"], self.spec["preconditions"])
        self.assertEqual({r["pin"] for r in written}, set(PINS.values()))
        self.assertEqual({r["cross_pin"] for r in written}, set(PINS.values()))
        self.assertFalse(provision.scan_for_credentials(text, hashes=False))
        for role in ROLES:                                         # fragments and requests are removed after reading
            self.assertEqual(sorted(p.name for p in self.control(role).iterdir()), [])
        self.assertEqual(report["roles"]["app"]["bpf"], {"ingress": 14, "egress": 15})

    def test_probe_refuses_the_fragments_the_production_role_path_writes_without_guest_proof(self):
        unproven = {"booted": False, "credentials_absent": False,
                    "denials": {"guest": dict.fromkeys(supervisor.DENIALS, "unproven"),
                                "host-unit": dict.fromkeys(supervisor.DENIALS, "verified-denied")}}
        one_denial = {"denials": {"guest": {**dict.fromkeys(supervisor.DENIALS, "verified-denied"), "dns": "unproven"},
                                  "host-unit": dict.fromkeys(supervisor.DENIALS, "verified-denied")}}
        for name, change in {"nothing proven": unproven, "one guest-link denial unproven": one_denial}.items():
            with self.subTest(name):
                self.setUp()
                fragments = self.good_fragments()
                fragments = {role: dict(value, **change) for role, value in fragments.items()}
                self.assertEqual(self.run_probe(fragments), supervisor.EXIT_REFUSED)
                self.assertEqual(self.out.getvalue(), "")

    def test_probe_is_refused_for_every_deviation(self):
        base = self.good_fragments()
        cases = {
            "spec digest differs": lambda: dict(spec="f" * 64),
            "guest facts unproven": lambda: {"app": dict(base["app"], booted=False)},
            "excess stream not denied": lambda: {"client": dict(base["client"], excess_stream_denied=False)},
            "host denial unproven": lambda: {"app": dict(base["app"], denials={
                "guest": base["app"]["denials"]["guest"],
                "host-unit": {**base["app"]["denials"]["host-unit"], "lan": "unproven"}})},
            "wrong kvm api": lambda: {"app": dict(base["app"], kvm_api=11)},
            "extra fragment field": lambda: {"app": dict(base["app"], extra=1)},
            "fragment from another nonce": lambda: {"app": dict(base["app"], nonce="b" * 32)},
            "inherited socket": lambda: {"app": dict(base["app"], inherited_sockets=[7])},
            "serial streams overlap": lambda: {"app": dict(base["app"], connections=dict(
                base["app"]["connections"], repeated=base["app"]["connections"]["concurrent"]))},
            "guests did not overlap": lambda: {"app": dict(base["app"], finished=101.5),
                                               "client": dict(base["client"], started=105.0)},
        }
        for name, build in cases.items():
            with self.subTest(name):
                self.setUp()
                fragments = self.good_fragments()
                change = build()
                if name == "spec digest differs":
                    fragments = {role: dict(frag, spec="f" * 64) for role, frag in fragments.items()}
                else:
                    fragments.update(change)
                self.assertEqual(self.run_probe(fragments), supervisor.EXIT_REFUSED)
                self.assertEqual(self.out.getvalue(), "")

    def test_probe_refuses_unit_readback_bpf_stale_spec_missing_fragment_and_remaining_guests(self):
        for name in ("unit", "bpf", "bpftool", "spec", "fragment", "qemu", "unit-id", "libslirp"):
            with self.subTest(name):
                self.setUp()
                fragments = self.good_fragments()
                argv = list(self.spec_argv())
                kwargs = {}
                if name == "unit":
                    self.unit_override["app"] = {"IPAddressAllow": "8.8.8.8/32"}
                elif name == "unit-id":
                    self.unit_override["client"] = {"InvocationID": "5" * 32}
                elif name == "bpf":
                    self.runner.overrides[("bpftool",)] = json.dumps([{"id": 14, "attach_type": "ingress"}])
                elif name == "bpftool":
                    self.runner.fail.add(("bpftool",))
                elif name == "spec":
                    argv[-1] = "0" * 64
                elif name == "fragment":
                    fragments.pop("client")
                elif name == "qemu":
                    proc = self.path / "proc" / "4242"
                    proc.mkdir()
                    qemu = plan.qemu_argv("app", nonce=NONCE, bundle=self.bundle, pin=PINS["app"])
                    (proc / "cmdline").write_bytes(b"\0".join(v.encode() for v in qemu) + b"\0")
                elif name == "libslirp":
                    kwargs["roots"] = self.roots(hasher=lambda path: "0" * 64)
                with admission.lock_store_fd(self.fd, uid=UID):
                    self.assertEqual(self.run_main(argv, sleep=self.sleeper(fragments), **kwargs),
                                     supervisor.EXIT_REFUSED)
                self.assertEqual(self.out.getvalue(), "")

    def test_probe_without_the_shared_lock_held_cannot_prove_contention(self):
        fragments = self.good_fragments()
        self.assertEqual(self.run_main(self.spec_argv(), sleep=self.sleeper(fragments)), supervisor.EXIT_REFUSED)

    def test_probe_refuses_identical_or_privileged_role_principals_and_non_root_coordinator(self):
        for roots in (self.roots(role_ids=lambda role: (2001, 3001)), self.roots(role_ids=lambda role: (0, 0)),
                      self.roots(euid=2001)):
            fragments = self.good_fragments()
            with admission.lock_store_fd(self.fd, uid=UID):
                self.assertEqual(self.run_main(self.spec_argv(), roots=roots, sleep=self.sleeper(fragments)),
                                 supervisor.EXIT_REFUSED)

    def test_unit_readback_maps_every_property_and_rejects_malformed_values(self):
        state = show_state("app", "u", "1" * 32)
        row = supervisor.unit_readback(state, PINS["app"], "app", NONCE, "a" * 64, [])
        self.assertEqual(row, probe._required_unit(self.item, "app", PINS["app"]) | {"loaded_libslirp_sha256": "a" * 64})
        for key, value in (("LimitCORE", "x"), ("RuntimeMaxUSec", "forever"), ("MemoryMax", "infinity")):
            with self.assertRaises(Refused):
                supervisor.unit_readback(dict(state, **{key: value}), PINS["app"], "app", NONCE, "a" * 64, [])
        with self.assertRaises(Refused):
            supervisor.unit_readback({k: v for k, v in state.items() if k != "User"}, PINS["app"], "app", NONCE, "a", [])

    # ---- --attest-storage ----
    def attest(self, role="app", **kwargs):
        argv = ["--attest-storage", "--run", NONCE, "--role", role]
        return self.run_main(argv, **kwargs)

    def attest_world(self, *, overlay=True, supervisors=True):
        for role in ROLES:
            if overlay:
                (self.path / "runtime" / NONCE / role / "root.qcow2").write_bytes(b"\0")
            unit = self.ids[role][0]
            group = self.path / "cgroup" / "system.slice" / unit
            group.mkdir(parents=True)
            (group / "cgroup.procs").write_text("4101\n" if supervisors else "")
        proc = self.path / "proc" / "4101"
        proc.mkdir()
        (proc / "cmdline").write_bytes(plan.LAUNCHER.encode() + b"\0--role\0app\0--run\0" + NONCE.encode() + b"\0")

    def test_attest_storage_prints_exactly_the_two_booleans_from_concrete_evidence(self):
        self.attest_world()
        self.assertEqual(self.attest(), supervisor.EXIT_OK)
        self.assertEqual(admission.decode(self.out.getvalue().strip().encode()),
                         {"guest_swap_disabled": True, "probe_guests_gone": True})
        commands = [call[0][0] for call in self.runner.calls]
        self.assertTrue(any(c.endswith("qemu-img") for c in commands) and "systemctl" in commands)

    def test_attest_storage_reports_false_only_from_positive_contrary_evidence(self):
        self.attest_world(overlay=False)
        self.assertEqual(self.attest(), supervisor.EXIT_OK)
        value = admission.decode(self.out.getvalue().strip().encode())
        self.assertEqual(value, {"guest_swap_disabled": False, "probe_guests_gone": True})
        self.setUp()
        self.attest_world()
        self.snapshots["app"] = [{"id": "1"}]
        self.attest()
        self.assertFalse(admission.decode(self.out.getvalue().strip().encode())["guest_swap_disabled"])
        self.setUp()
        self.attest_world()
        (self.path / "proc" / "4101" / "cmdline").write_bytes(
            plan.artifact_paths(self.bundle)["qemu"].encode() + b"\0" + NONCE.encode() + b"\0")
        self.attest()
        self.assertFalse(admission.decode(self.out.getvalue().strip().encode())["probe_guests_gone"])
        self.setUp()
        self.attest_world()
        (self.path / "proc" / "4101" / "cmdline").write_bytes(b"/usr/bin/other\0")
        self.attest()
        self.assertFalse(admission.decode(self.out.getvalue().strip().encode())["probe_guests_gone"])

    def test_attest_storage_reports_probe_guests_not_gone_while_a_probe_subtree_remains(self):
        self.attest_world()
        (self.path / "runtime" / NONCE / "client" / plan.PROBE_DIR).mkdir()        # either role's leftover subtree counts
        self.assertEqual(self.attest(), supervisor.EXIT_OK)
        self.assertFalse(admission.decode(self.out.getvalue().strip().encode())["probe_guests_gone"])

    def test_attest_storage_refuses_on_runner_failure_bad_role_and_unreadable_context(self):
        self.attest_world()
        self.runner.fail.add(("systemctl",))
        self.assertEqual(self.attest(), supervisor.EXIT_REFUSED)
        self.assertEqual(self.out.getvalue(), "")
        self.runner.fail.clear()
        self.assertEqual(self.run_main(["--attest-storage", "--run", NONCE, "--role", "root"]), supervisor.EXIT_USAGE)
        self.assertEqual(self.attest(roots=self.roots(euid=UID + 1)), supervisor.EXIT_REFUSED)
        self.runner.overrides[("systemctl",)] = "ControlGroup=\nActiveState=inactive\n"
        self.assertEqual(self.attest(), supervisor.EXIT_REFUSED)

    # ---- --database-id ----
    def test_database_id_comes_only_from_the_typed_source_and_is_validated(self):
        argv = ["--database-id", "--run", NONCE]
        self.assertEqual(self.run_main(argv, database_source=lambda nonce: DB_ID), supervisor.EXIT_OK)
        self.assertEqual(self.out.getvalue(), DB_ID + "\n")
        for bad in ("0", "01", "x", "", "1" * 21, 7, None):
            with self.subTest(bad=bad):
                self.out = io.StringIO()
                self.assertEqual(self.run_main(argv, database_source=lambda nonce, bad=bad: bad), supervisor.EXIT_REFUSED)
                self.assertEqual(self.out.getvalue(), "")
        self.assertEqual(self.run_main(argv), supervisor.EXIT_REFUSED)         # no source: fail closed
        self.assertEqual(self.runner.calls, [])


# ---- contract with NativeVmOps and the fence -------------------------------------------------------------------------
class Contract(native.Base):
    def issued(self, *flags):
        return [call[0] for call in self.host.calls if call[0][:1] == [plan.LAUNCHER] and flags[0] in call[0]][0]

    def test_exact_argv_vm_native_issues_is_accepted_by_the_supervisor_parser(self):
        ops, found = self.up(boot=False)
        spec = probe.probe_plan(self.item, found)
        self.host.probe_report = {}
        try:
            ops.probe(spec, self.clock() + 100)
        except Refused:
            pass
        ops._end = self.clock() + 100
        directory = self.media.open_role("app")
        self.addCleanup(os.close, directory)
        (self.proc / "sys" / "kernel").mkdir(parents=True)
        (self.proc / "sys" / "fs").mkdir(parents=True)
        (self.proc / "sys/kernel/core_pattern").write_text("|/bin/false\n")
        (self.proc / "sys/fs/suid_dumpable").write_text("0\n")
        (self.proc / "self" / "fd").mkdir(parents=True)
        os.symlink(self.path / "runtime" / NONCE / "app", self.proc / "self" / "fd" / str(directory))
        ops.verify_storage(directory, "app")
        expected = {"--probe": ("probe", {"nonce": NONCE, "spec": digest(spec)}),
                    "--attest-storage": ("attest", {"nonce": NONCE, "role": "app"})}
        # `--database-id` stays a fail-closed launcher mode that the coordinator no longer issues (typed cluster command)
        self.assertEqual(supervisor.parse(["--database-id", "--run", NONCE]), ("database", {"nonce": NONCE}))
        for flag, parsed in expected.items():
            with self.subTest(flag):
                argv = self.issued(flag)
                self.assertEqual(argv[0], plan.LAUNCHER)
                self.assertEqual(supervisor.parse(argv[1:]), parsed)
        for role in ROLES:        # the unit ExecStart lines render exactly the role form
            unit = plan.render_units(PINS)[f"dincharya-l2-{role}@.service"]
            self.assertIn(f"ExecStart={plan.LAUNCHER} --role {role} --run %i", unit)
            self.assertEqual(supervisor.parse(["--role", role, "--run", NONCE]), ("role", {"role": role, "nonce": NONCE}))
        self.assertIn(f"ExecStart={plan.LAUNCHER} --approval %i", plan.render_units(PINS)["dincharya-l2@.service"])

    def test_vm_native_still_refuses_extra_or_missing_storage_fields_from_the_launcher(self):
        ops, _ = self.up(boot=False)
        ops._end = self.clock() + 100
        directory = self.media.open_role("app")
        self.addCleanup(os.close, directory)
        (self.proc / "sys" / "kernel").mkdir(parents=True)
        (self.proc / "sys" / "fs").mkdir(parents=True)
        (self.proc / "sys/kernel/core_pattern").write_text("|/bin/false\n")
        (self.proc / "sys/fs/suid_dumpable").write_text("0\n")
        (self.proc / "self" / "fd").mkdir(parents=True)
        os.symlink(self.path / "runtime" / NONCE / "app", self.proc / "self" / "fd" / str(directory))
        for text in ('{"guest_swap_disabled":true,"probe_guests_gone":true,"extra":true}',
                     '{"guest_swap_disabled":true}', '{"guest_swap_disabled":1,"probe_guests_gone":true}'):
            with self.subTest(text=text):
                self.host.stdout[(plan.LAUNCHER, "--attest-storage")] = text
                with self.assertRaises(Refused):
                    ops.verify_storage(directory, "app")

    def test_cleanup_record_carries_witnesses_but_never_promotes_them(self):
        ops, found = self.up()
        self.guest.close()
        with self.locked() as store:
            recovery = cleanup.Recovery.begin(store, self.item)
            recovery.record_units(self.item.invocations(found))
            readback = ops.stop(self.item.invocations(found), self.item.deadline)
            ops.collect_evidence(self.media, self.item, self.item.deadline)
            record = ops.cleanup_record(recovery, self.media, readback, run="main")
        witness = record["host_witness"]
        self.assertEqual(set(witness["witnesses"]), set(host_witness.WITNESSES))
        self.assertEqual(witness["status"], "uncertain")        # artifact files and tool output are fake here
        self.assertEqual(record["status"], "uncertain")         # TC03-B: closure needs the complete G-1 join
        self.assertFalse(record["recovery_closed"])
        self.assertFalse(provision.scan_for_credentials(canonical(record).decode(), hashes=False))


class Fence(unittest.TestCase):
    def test_vmhost_main_returns_65_for_every_mode_and_never_reaches_the_supervisor(self):
        invocations_ = [["--approval", "a" * 64], ["--role", "app", "--run", NONCE], ["--role", "client", "--run", NONCE],
                        ["--probe", "--run", NONCE, "--spec", "e" * 64],
                        ["--attest-storage", "--run", NONCE, "--role", "app"], ["--database-id", "--run", NONCE],
                        [], ["--unknown"], None]
        with patch.object(supervisor, "main", side_effect=AssertionError("fence lifted")), \
                patch.object(supervisor, "role_main", side_effect=AssertionError("fence lifted")):
            for argv in invocations_:
                with self.subTest(argv=argv), redirect_stderr(io.StringIO()) as err:
                    self.assertEqual(vmhost.main(argv), vmhost.EXIT_BLOCKED)
                    self.assertEqual(vmhost.EXIT_BLOCKED, 65)
                    self.assertIn("blocked", err.getvalue())

    def test_every_mode_is_classified_through_the_single_gate(self):
        seen = []
        with patch.object(vmhost, "gate", side_effect=lambda mode: seen.append(mode) or 65):
            for argv in (["--approval", "a" * 64], ["--role", "app", "--run", NONCE],
                         ["--probe", "--run", NONCE, "--spec", "e" * 64],
                         ["--attest-storage", "--run", NONCE, "--role", "client"], ["--database-id", "--run", NONCE],
                         ["--bad"]):
                vmhost.main(argv)
        self.assertEqual(seen, ["approval", "role", "probe", "attest", "database", "unknown"])

    def test_no_launcher_module_constructs_a_runner_or_supervisor_in_the_cli_path(self):
        source = Path(vmhost.__file__).read_text()
        for name in ("SubprocessRunner", "supervisor.main", "NativeVmOps"):
            self.assertNotIn(name, source.replace("`vm.supervisor.main` with a `SubprocessRunner`", ""))


# ---- host G-1 witnesses ----------------------------------------------------------------------------------------------
class Witnesses(Base):
    def setUp(self):
        super().setUp()
        self.base_file = self.path / "base.qcow2"
        self.base_file.write_bytes(b"base")
        paths = {name: str(self.path / f"art-{name}") for name in plan.ARTIFACT_FILES}
        paths["base_qcow2"] = str(self.base_file)
        paths["qemu_img"] = "/opt/qemu-img"
        patcher = patch.object(plan, "artifact_paths", lambda bundle: paths)
        patcher.start()
        self.addCleanup(patcher.stop)
        for role in ROLES:
            for name in plan.MEDIA:
                (self.path / "runtime" / NONCE / role / name).write_bytes(b"x" * 16)
            (self.control(role) / "binding.json").write_bytes(b"{}")
            (self.control(role) / "launch.json").write_bytes(b"[]")
        self.policy = host_witness.Policy(runtime_root=str(self.path / "runtime"), owned_roots=(str(self.path),),
                                          crash_dirs=(str(self.path / "crash"),), tmp_roots=(str(self.path / "tmp"),),
                                          proc_root=str(self.path / "proc"), cgroup_root=str(self.path / "cgroup"))
        (self.path / "proc" / "sys" / "kernel").mkdir(parents=True)
        (self.path / "proc" / "sys" / "fs").mkdir(parents=True)
        (self.path / "proc/sys/kernel/core_pattern").write_text("|/bin/false\n")
        (self.path / "proc/sys/fs/suid_dumpable").write_text("0\n")
        (self.path / "proc" / "swaps").write_text("Filename\tType\tSize\tUsed\tPriority\n")     # swap off (TC03-B)
        self.wipes = {}
        self.mount, self.snap_text, self.chain_fail = "tmpfs\n", "", False
        self.argvs = {role: plan.qemu_argv(role, nonce=NONCE, bundle=self.bundle, pin=PINS[role]) for role in ROLES}

    def execute(self, argv):
        if argv[0] == "findmnt":
            return self.mount
        if argv[:2] == ["systemctl", "show"]:
            return "PrivateTmp=yes\n"
        if argv[:2] == ["/opt/qemu-img", "snapshot"]:
            return self.snap_text
        if self.chain_fail:
            raise Refused("host command failed")
        role = "app" if "/app/" in argv[-1] else "client"
        return json.dumps(chain(role, snapshots=self.snapshots.get(role), bundle=self.bundle))

    def observe(self):
        return host_witness.observe(nonce=NONCE, bundle=self.bundle, execute=self.execute, policy=self.policy,
                                    qemu_argv=self.argvs, launched_argv=self.argvs, units=self.item.invocations(self.ids))

    def collect(self, observed, **kwargs):
        values = dict(nonce=NONCE, bundle=self.bundle, units=self.item.invocations(self.ids), readback=stopped(self.ids),
                      observed=observed, wipes=self.wipes, policy=self.policy)
        values.update(kwargs)
        return host_witness.collect(**values)

    def remove_tree(self):
        shutil.rmtree(self.path / "runtime" / NONCE)

    def clean(self):
        observed = self.observe()
        self.wipes = self.real_wipes()
        self.remove_tree()
        return observed

    def real_wipes(self):
        """The wipe records `cleanup.zeroize` returns for every credential medium that exists (real files, real readback)."""
        wipes = {}
        for role in ROLES:
            for name in sorted(host_witness.CREDENTIAL_NAMES):
                path = self.path / "runtime" / NONCE / role / ("" if name == plan.MEDIA[1] else "control") / name
                if path.exists():
                    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
                    try:
                        wipes[f"{role}/{name}"] = cleanup.zeroize(fd, name)
                    finally:
                        os.close(fd)
        return wipes

    def states(self, record):
        return {name: row["state"] for name, row in record["witnesses"].items()}

    def test_every_witness_is_removed_only_with_positive_evidence(self):
        record = self.collect(self.clean())
        self.assertEqual(record["status"], "removed", record)
        self.assertEqual(set(record["witnesses"]), set(host_witness.WITNESSES))
        self.assertTrue(all(row["state"] == "removed" and row["reasons"] == [] for row in record["witnesses"].values()))
        facts = record["witnesses"]
        self.assertTrue(facts["overlays"]["facts"]["backing_identity_unchanged"])
        self.assertTrue(all(r["chain_validated"] and r["removed"] for r in facts["overlays"]["facts"]["roles"].values()))
        self.assertTrue(facts["persistent_copies"]["facts"]["tmpfs"])
        self.assertFalse(provision.scan_for_credentials(canonical(record).decode(), hashes=False))
        self.assertEqual(record["version"], 1)

    def test_without_an_observation_removal_cannot_be_proven(self):
        record = self.collect(None)
        self.assertEqual(record["status"], "uncertain")
        self.assertEqual({k: v for k, v in self.states(record).items() if k not in ("processes", "temp_storage")},
                         {"overlays": "uncertain", "snapshots": "uncertain", "credential_media": "uncertain",
                          "persistent_copies": "uncertain"})

    def test_processes_uncertain_for_process_handle_cgroup_and_unreadable_evidence(self):
        observed = self.clean()
        proc = self.path / "proc" / "4101"
        (proc / "fd").mkdir(parents=True)
        (proc / "cmdline").write_bytes(plan.CONNECTOR.encode() + b"\0" + NONCE.encode() + b"\0")
        record = self.collect(observed)
        self.assertEqual(self.states(record)["processes"], "uncertain")
        self.assertEqual(record["witnesses"]["processes"]["facts"]["connector_pids"], [4101])
        (proc / "cmdline").write_bytes(b"/usr/bin/sleep\0")
        os.symlink(f"{self.path}/runtime/{NONCE}/app/credential.raw", proc / "fd" / "3")
        record = self.collect(observed)
        self.assertEqual(record["witnesses"]["processes"]["facts"]["media_holders"], [4101])
        self.assertEqual(self.states(record)["processes"], "uncertain")
        shutil.rmtree(proc)
        group = self.path / "cgroup" / "system.slice" / self.ids["app"][0]
        group.mkdir(parents=True)
        (group / "cgroup.procs").write_text("9\n")
        self.assertEqual(self.states(self.collect(observed))["processes"], "uncertain")
        (group / "cgroup.procs").write_text("")
        self.assertEqual(self.states(self.collect(observed))["processes"], "removed")
        busy = stopped(self.ids)
        busy["app"]["populated"] = True
        self.assertEqual(self.states(self.collect(observed, readback=busy))["processes"], "uncertain")
        self.assertEqual(self.states(self.collect(observed, readback={}))["processes"], "uncertain")
        (self.path / "proc" / "4102").mkdir()                 # no cmdline file: process vanished, not a failure
        self.assertEqual(self.states(self.collect(observed))["processes"], "removed")
        (self.path / "proc" / "4102" / "cmdline").mkdir()     # unreadable command line
        self.assertEqual(self.states(self.collect(observed))["processes"], "uncertain")

    def test_overlays_require_identity_validated_chain_removal_and_unchanged_base(self):
        observed = self.observe()
        self.assertEqual(self.states(self.collect(observed))["overlays"], "uncertain")   # tree still present
        self.remove_tree()
        self.assertEqual(self.states(self.collect(observed))["overlays"], "removed")
        self.base_file.write_bytes(b"changed base")
        self.assertEqual(self.states(self.collect(observed))["overlays"], "uncertain")
        self.base_file.write_bytes(b"base")
        self.assertEqual(self.states(self.collect(observed))["overlays"], "removed" if
                         self.base_file.stat().st_mtime_ns == observed["base"][3] else "uncertain")

    def test_overlay_chain_errors_snapshots_and_unexpected_files_keep_overlays_uncertain(self):
        self.chain_fail = True
        observed = self.observe()
        self.remove_tree()
        record = self.collect(observed)
        self.assertEqual(self.states(record)["overlays"], "uncertain")
        self.assertIn("app overlay chain unproven", record["witnesses"]["overlays"]["reasons"])

    def test_snapshots_uncertain_for_internal_snapshots_listing_flags_and_artefacts(self):
        for name in ("info", "listing", "flag", "artefact"):
            with self.subTest(name):
                self.setUp()
                if name == "info":
                    self.snapshots["app"] = [{"id": "1", "name": "s"}]
                elif name == "listing":
                    self.snap_text = "Snapshot list:\nID TAG\n1 s\n"
                elif name == "flag":
                    self.argvs["app"] = self.argvs["app"] + ["-loadvm"]
                else:
                    (self.path / "runtime" / NONCE / "app" / "ram.vmstate").write_bytes(b"x")
                observed = self.clean()
                self.assertEqual(self.states(self.collect(observed))["snapshots"], "uncertain")
        self.setUp()
        self.assertEqual(self.states(self.collect(self.clean()))["snapshots"], "removed")

    def test_temp_storage_uncertain_for_remaining_tree_and_unit_private_tmp(self):
        observed = self.observe()
        self.assertEqual(self.states(self.collect(observed))["temp_storage"], "uncertain")
        self.remove_tree()
        self.assertEqual(self.states(self.collect(observed))["temp_storage"], "removed")
        leftover = self.path / "tmp" / f"systemd-private-1-{self.ids['app'][0]}-abc"
        leftover.mkdir(parents=True)
        self.assertEqual(self.states(self.collect(observed))["temp_storage"], "uncertain")
        shutil.rmtree(leftover)
        (self.path / "tmp").chmod(0o000)
        try:
            if os.geteuid() != 0:
                self.assertEqual(self.states(self.collect(observed))["temp_storage"], "uncertain")
        finally:
            (self.path / "tmp").chmod(0o700)

    def test_credential_media_need_a_wipe_record_then_unlink(self):
        observed = self.observe()
        self.wipes = self.real_wipes()
        self.assertEqual(self.states(self.collect(observed))["credential_media"], "uncertain")   # still on disk
        self.remove_tree()
        self.assertEqual(self.states(self.collect(observed))["credential_media"], "removed")
        partial = {key: value for key, value in self.wipes.items() if not key.startswith("app/")}
        self.assertEqual(self.states(self.collect(observed, wipes=partial))["credential_media"], "uncertain")
        self.assertEqual(self.states(self.collect(observed, wipes={}))["credential_media"], "uncertain")
        self.assertEqual(self.states(self.collect(observed, wipes=None))["credential_media"], "uncertain")

    def test_credential_media_that_were_never_seen_are_not_removed_by_absence(self):
        for role in ROLES:
            (self.path / "runtime" / NONCE / role / "credential.raw").unlink()
            (self.control(role) / "binding.json").unlink()
        observed = self.clean()      # no wipe record can exist for a medium nobody saw
        self.assertEqual(self.states(self.collect(observed))["credential_media"], "uncertain")

    def test_persistent_copies_uncertain_for_storage_swap_dumps_and_new_crash_entries(self):
        observed = self.clean()
        self.assertEqual(self.states(self.collect(observed))["persistent_copies"], "removed")
        for patch_, expect in ((dict(tmpfs=False), "uncertain"), (dict(dumps_disabled=False), "uncertain"),
                               (dict(tmpfs=None), "uncertain"), (dict(swap_off=None), "uncertain")):
            self.assertEqual(self.states(self.collect(dict(observed, **patch_)))["persistent_copies"], expect)
        (self.path / "crash").mkdir()
        (self.path / "crash" / f"core.qemu.{NONCE}").write_bytes(b"")
        self.assertEqual(self.states(self.collect(observed))["persistent_copies"], "uncertain")   # a new entry, any name
        (self.path / "crash" / f"core.qemu.{NONCE}").unlink()
        self.assertEqual(self.states(self.collect(observed))["persistent_copies"], "removed")
        self.setUp()
        self.mount = "ext4\n"
        self.assertEqual(self.states(self.collect(self.clean()))["persistent_copies"], "uncertain")

    def test_observe_failures_and_collect_never_raise(self):
        def boom(argv):
            raise RuntimeError("unavailable")

        observed = host_witness.observe(nonce=NONCE, bundle=self.bundle, execute=boom, policy=self.policy,
                                        qemu_argv=self.argvs)
        self.remove_tree()
        record = self.collect(observed)
        self.assertEqual(record["status"], "uncertain")
        record = host_witness.collect(nonce="bad", bundle=self.bundle, units={}, readback=None, observed={},
                                      policy=self.policy)
        self.assertEqual(record["status"], "uncertain")
        self.assertEqual(record["nonce"], "invalid")

    def test_a_record_that_looks_like_a_credential_is_withheld(self):
        with patch.object(host_witness, "_temp_storage", lambda *a: host_witness._row(
                "removed", ["123456789:" + "A" * 35])):
            record = self.collect(self.clean())
        self.assertEqual(record["status"], "uncertain")
        self.assertTrue(all(row["reasons"] == ["record withheld"] for row in record["witnesses"].values()))


if __name__ == "__main__":
    unittest.main()
