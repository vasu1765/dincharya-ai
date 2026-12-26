"""L2R-NATIVE-ADAPTER-01: offline tests for `vm_native.NativeVmOps` and the guest handler factory.

Every host action goes through a fake Runner; every root is a temporary directory. Nothing here starts systemd, QEMU,
PostgreSQL, Docker or Telegram, and no test result is live evidence.
"""
from contextlib import contextmanager, redirect_stderr
from dataclasses import replace
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from tools.uat.isolated.telegram import agent_client, vm_native, vmhost
from tools.uat.isolated.telegram.config import BOT_USERNAME
from tools.uat.isolated.telegram.userclient import UserClientAdapter
from tools.uat.isolated.vm import (COMMON_LOCK, ROLES, Refused, admission, canonical, channel, cleanup, digest,
                                   fault, guest_main, guest_native, plan, probe, provision)
from tests import socket_support
from tests.test_uat_l2r_vm import (CHANNEL_KEY, NONCE, PINS, RAW, WALL, FakeStream, admitted, grant, invocations,
                                   successful_probes)

PIDS = {"app": 4101, "client": 4102}
RUN_SECRET = bytes(range(32))


class Clock:
    def __init__(self):
        self.now = 21.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def installed_launchers(path):
    """The installed launcher bytes: exactly the rendered ones (TC03-A2 T-08b binds them by digest)."""
    modules = provision.HOST_LAUNCHERS
    return provision.host_launcher(modules[path]).encode() if path in modules else b""


class FakeHost:
    """Simulates the narrow systemctl/git/findmnt/swapon/launcher surface the adapter uses."""

    def __init__(self, test):
        self.test, self.calls, self.events = test, [], []
        self.item, self.ids = test.item, test.ids
        self.state = {}
        self.fail = set()            # argv prefixes (tuples) that exit nonzero
        self.override = {}           # (unit, property) -> value
        self.stdout = {}             # argv prefix tuple -> text
        self.probe_report = None
        self.state[f"dincharya-l2@{self.item.selector}.service"] = self.props("owner", self.ids["owner"][0], "9" * 32)

    def props(self, role, unit, invocation, active="active"):
        base = {"Id": unit, "InvocationID": invocation, "ActiveState": active, "Job": "", "Restart": "no",
                "ControlGroup": f"/system.slice/{unit}" if active != "inactive" else ""}
        if role != "owner":
            base |= {"User": f"dincharya-l2-{role}", "Group": f"dincharya-l2-{role}", "ProtectSystem": "strict",
                     "ProtectHome": "yes", "DevicePolicy": "closed", "KillMode": "control-group", "NoNewPrivileges": "yes",
                     "PrivateTmp": "yes", "PrivateMounts": "yes", "RestrictSUIDSGID": "yes", "LockPersonality": "yes",
                     "CapabilityBoundingSet": "", "AmbientCapabilities": "", "IPAddressDeny": "any",
                     "IPAddressAllow": f"{PINS[role]}/32", "RestrictAddressFamilies": "AF_UNIX AF_INET",
                     "TasksMax": "64", "MemoryMax": str(2 * 1024**3), "MemorySwapMax": "0", "LimitNOFILE": "256",
                     "LimitNPROC": "64", "LimitCORE": "0", "FreezerState": "running",
                     "ExecStart": f"{{ path={plan.LAUNCHER} ; argv[]={plan.LAUNCHER} --role {role} --run {NONCE} }}",
                     "ExecStartPre": "", "ExecStartPost": "", "ExecStop": "", "ExecStopPost": "", "ExecReload": "",
                     "ExecCondition": "", "Environment": "", "EnvironmentFiles": "", "DropInPaths": "",
                     "FragmentPath": f"/etc/systemd/system/dincharya-l2-{role}@.service"}
        return base

    def run(self, argv, *, timeout, env):
        self.calls.append((list(argv), timeout, dict(env)))
        key = tuple(argv)
        self.events.append(" ".join(argv[:3]))
        if any(key[:len(prefix)] == prefix for prefix in self.fail):
            return vm_native.Completed(1, "")
        for prefix, text in self.stdout.items():
            if key[:len(prefix)] == prefix:
                return vm_native.Completed(0, text)
        if argv[0] == "systemctl":
            return self.systemctl(argv)
        if argv[0] == plan.artifact_paths(self.item.binding["bundle"])["qemu_img"]:
            return self.qemu_img(argv)
        if argv[:1] == [plan.LAUNCHER]:
            if "--probe" in argv:
                return vm_native.Completed(0, (canonical(self.probe_report).decode() if self.probe_report else "{}") + "\n")
            if "--attest-storage" in argv:
                return vm_native.Completed(0, canonical({"guest_swap_disabled": True, "probe_guests_gone": True}).decode())
        if argv[0] == "findmnt":
            return vm_native.Completed(0, "tmpfs rw,nosuid,nodev,noswap\n")
        if argv[0] == "swapon":
            return vm_native.Completed(0, "")
        return vm_native.Completed(0, "")

    def qemu_img(self, argv):
        """`qemu-img create` makes the file; `info` reads the backing chain back for the exact overlay path."""
        base = plan.artifact_paths(self.item.binding["bundle"])["base_qcow2"]
        if argv[1] == "create":
            self.created = getattr(self, "created", [])
            if argv[2:4] == ["-f", "qcow2"]:
                Path(argv[-1]).write_bytes(b"QFI\xfb" + b"\0" * 60)
                self.created.append(("qcow2", argv[-1], base == argv[argv.index("-b") + 1]))
            else:
                Path(argv[-2]).write_bytes(b"\0" * int(argv[-1]))
                self.created.append(("raw", argv[-2], int(argv[-1])))
            return vm_native.Completed(0, "")
        if argv[1] == "info":
            overlay = argv[-1]
            row = {"filename": overlay, "format": "qcow2", "backing-filename": base, "full-backing-filename": base,
                   "backing-filename-format": "qcow2", "format-specific": {"type": "qcow2", "data": {}}}
            standalone = {"filename": base, "format": "qcow2", "format-specific": {"type": "qcow2", "data": {}}}
            return vm_native.Completed(0, json.dumps([row, standalone]))
        return vm_native.Completed(0, "")

    def systemctl(self, argv):
        verb = argv[1]
        unit = argv[-2] if verb == "set-property" else argv[-1]
        if verb == "show":
            wanted = argv[argv.index("-p") + 1].split(",")
            row = self.state[unit]
            return vm_native.Completed(0, "".join(f"{name}={self.override.get((unit, name), row[name])}\n"
                                                  for name in wanted if (unit, name) in self.override or name in row))
        if verb == "start":
            role = "app" if "-app@" in unit else "client"
            self.state[unit] = self.props(role, unit, self.ids[role][1])
            self.start_processes(role, unit)
        elif verb == "stop":
            role = "app" if "-app@" in unit else "client"
            self.state[unit] = self.props(role, unit, self.ids[role][1], "inactive")
            self.stop_processes(role, unit)
        elif verb == "freeze":
            self.state[unit]["FreezerState"] = "frozen"
        elif verb == "thaw":
            self.state[unit]["FreezerState"] = "running"
        elif verb == "set-property":
            self.state[unit]["IPAddressAllow"] = argv[-1].partition("=")[2]
        return vm_native.Completed(0, "")

    def start_processes(self, role, unit):
        proc = self.test.proc / str(PIDS[role])
        proc.mkdir(parents=True)
        argv = plan.qemu_argv(role, nonce=NONCE, bundle=self.item.binding["bundle"], pin=PINS[role])
        (proc / "cmdline").write_bytes(b"\0".join(part.encode() for part in argv) + b"\0")
        (proc / "fd").mkdir()
        group = self.test.cgroup / "system.slice" / unit
        group.mkdir(parents=True)
        (group / "cgroup.procs").write_text(f"{PIDS[role]}\n")

    def stop_processes(self, role, unit):
        for path in (self.test.proc / str(PIDS[role]) / "cmdline", self.test.cgroup / "system.slice" / unit / "cgroup.procs"):
            path.unlink(missing_ok=True)
        (self.test.proc / str(PIDS[role]) / "fd").rmdir() if (self.test.proc / str(PIDS[role]) / "fd").exists() else None
        (self.test.proc / str(PIDS[role])).rmdir() if (self.test.proc / str(PIDS[role])).exists() else None


class Handler:
    """Guest side handler used behind the real GuestDispatcher."""

    def __init__(self, role):
        self.role = role

    def handle(self, command, args, *, timeout):
        if command == "clock":
            return {"wall": float(WALL), "mono": 5.0}
        if command == "identity":
            return {"user_id": 102, "bot_id": 101, "bot_username": BOT_USERNAME}
        if command == "status":
            return {"app": "running", "worker": "running", "cursor": 0, "updates": [], "sent": []}
        return {"error": "refused"}


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path.cwd(), prefix=".l2r-native-")
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        for name in ("pending", "consumed", "recovery", "runtime", "proc", "cgroup", "repo"):
            (self.path / name).mkdir(mode=0o700)
        (self.path / COMMON_LOCK).touch(mode=0o600)
        self.proc, self.cgroup = self.path / "proc", self.path / "cgroup"
        self.fd = os.open(self.path, admission._DIR)
        self.addCleanup(os.close, self.fd)
        self.runtime_fd = os.open(self.path / "runtime", admission._DIR)
        self.addCleanup(os.close, self.runtime_fd)
        self.uid, self.gid = os.geteuid(), os.getegid()
        self.item = admitted()
        self.ids = invocations(self.item)
        self.clock = Clock()
        self.host = FakeHost(self)
        self.chowned = []
        self.order = []
        self.dispatchers = {}

    def locked(self):
        return admission.lock_store_fd(self.fd, uid=self.uid)

    def ops(self, **overrides):
        def dial(nonce, role, timeout):
            self.order.append(f"dial-{role}")
            self.dispatchers.setdefault(role, channel.GuestDispatcher(
                channel.Frames(channel.role_key(RUN_SECRET, NONCE, role), NONCE, role), Handler(role)))
            dispatcher = self.dispatchers[role]

            class Loop(FakeStream):
                def sendall(inner, frame):
                    inner.reply.extend(dispatcher.exchange(frame))

            return Loop(b"")

        options = dict(runtime_fd=self.runtime_fd, runtime_root=str(self.path / "runtime"), owner_uid=self.uid,
                       role_ids={"uids": dict.fromkeys(ROLES, self.uid), "gids": dict.fromkeys(ROLES, self.gid)},
                       repo=self.path / "repo", store_root=str(self.path), monotonic=self.clock, sleep=self.clock.sleep,
                       secret_factory=lambda: RUN_SECRET, chown=lambda p, u, g: self.chowned.append((str(p), u, g)),
                       owner_sources_opener=Mock(), read_bytes=installed_launchers, cgroup_root=str(self.cgroup),
                       proc_root=str(self.proc), dial=dial)
        options.update(overrides)
        return vm_native.NativeVmOps(self.host, **options)

    def socket_stub(self, role):
        control = self.path / "runtime" / NONCE / role / "control"
        old = os.getcwd()
        os.chdir(control)
        try:
            sock = socket_support.unix_socket()
            sock.bind("agent.sock")
            sock.close()
        finally:
            os.chdir(old)

    def pins_units(self):
        return plan.render_units(PINS)

    def up(self, ops=None, *, boot=True):
        """Drive the adapter to the booted state without probe/credentials (inject is covered elsewhere)."""
        ops = ops or self.ops()
        self.media = ops.media(NONCE)
        found = ops.reserve_units(self.item, self.pins_units(), self.item.deadline)
        for role in ROLES:
            self.socket_stub(role)
            (self.path / "runtime" / NONCE / role / "credential.raw").write_bytes(b"x" * 64)
        self.guest = None
        if boot:
            args = {role: plan.qemu_argv(role, nonce=NONCE, bundle=self.item.binding["bundle"], pin=PINS[role])
                    for role in ROLES}
            ops.prepare_media(self.item, self.clock() + 100)      # media precede credential injection and boot (TC03-A1 T-03)
            self.guest = ops.boot(args, self.item, self.item.invocations(found), self.clock() + 100)
        return ops, found


class ArgvAndReadback(Base):
    def test_reserve_units_exact_commands_and_owner_binding(self):
        ops, found = self.up(boot=False)
        shown = "Id,InvocationID,ActiveState,ControlGroup,Job,Restart"
        owner = self.ids["owner"][0]
        expected = [["systemctl", "show", "--no-pager", "-p", shown, "--", owner]]
        for role in ROLES:
            unit = f"dincharya-l2-{role}@{NONCE}.service"
            expected += [["systemctl", "start", "--no-block", "--", unit],
                         ["systemctl", "show", "--no-pager", "-p", shown, "--", unit]]
        self.assertEqual([call[0] for call in self.host.calls], expected)
        self.assertEqual(found["app"], (f"dincharya-l2-app@{NONCE}.service", self.ids["app"][1]))
        for argv, timeout, env in self.host.calls:
            self.assertEqual(sorted(env), ["LC_ALL", "PATH"])
            self.assertGreater(timeout, 0)
            self.assertLessEqual(timeout, vm_native.COMMAND_SECONDS)
            provision.assert_host_clean(env, argv)
        ops2 = self.ops()
        self.host.override[(owner, "InvocationID")] = "8" * 32
        with self.assertRaises(Refused):
            ops2.reserve_units(self.item, self.pins_units(), self.item.deadline)

    def test_reserve_units_refuses_different_rendered_units(self):
        ops = self.ops()
        ops.media(NONCE)
        units = self.pins_units()
        units["dincharya-l2-app@.service"] += "ExecStartPost=/bin/true\n"
        with self.assertRaises(Refused):
            ops.reserve_units(self.item, units, self.item.deadline)
        self.assertEqual(self.host.calls, [])

    def test_boot_validates_canonical_qemu_and_launch_file_is_exact(self):
        ops, found = self.up()
        for role in ROLES:
            launch = self.path / "runtime" / NONCE / role / "control" / "launch.json"
            want = plan.qemu_argv(role, nonce=NONCE, bundle=self.item.binding["bundle"], pin=PINS[role])
            self.assertEqual(json.loads(launch.read_bytes()), want)
            plan.validate_argv(want, role, nonce=NONCE, bundle=self.item.binding["bundle"], pin=PINS[role])
            self.assertEqual(launch.stat().st_mode & 0o777, 0o600)
        # no QEMU argv ever reaches the host Runner: the supervisor receives it only through the private file
        self.assertFalse(any(call[0][0].endswith("qemu-system-x86_64") for call in self.host.calls))

    def test_noncanonical_qemu_argv_is_refused_before_any_side_effect(self):
        ops = self.ops()
        ops.media(NONCE)
        found = ops.reserve_units(self.item, self.pins_units(), self.item.deadline)
        args = {role: plan.qemu_argv(role, nonce=NONCE, bundle=self.item.binding["bundle"], pin=PINS[role])
                for role in ROLES}
        args["client"] = args["client"] + ["-netdev", "user,id=other"]
        with self.assertRaises(Refused):
            ops.boot(args, self.item, self.item.invocations(found), self.clock() + 100)
        for role in ROLES:
            self.assertEqual(os.listdir(self.path / "runtime" / NONCE / role / "control"), [])

    def test_credential_shaped_argv_environment_and_output_fail_closed(self):
        ops = self.ops()
        token = "123456789:" + "A" * 35
        with self.assertRaises(Refused):
            ops._exec(["systemctl", "show", token], 100)
        with patch.object(vm_native, "_ENV", {"PATH": "/usr/bin", "BOT_TOKEN": "x"}), self.assertRaises(Refused):
            ops._exec(["systemctl", "show"], 100)
        self.host.stdout[("systemctl", "show")] = f"leak={token}\n"
        with self.assertRaises(Refused):
            ops._exec(["systemctl", "show", "x"], 100)
        self.assertEqual(len(self.host.calls), 1)   # only the output case reached the runner

    def test_nonzero_exit_runner_error_and_deadline_fail_closed(self):
        ops = self.ops()
        self.host.fail.add(("systemctl", "show"))
        with self.assertRaises(Refused):
            ops._exec(["systemctl", "show", "x"], 100)
        with self.assertRaises(Refused):
            ops._exec(["true"], self.clock() - 1)
        boom = Mock(run=Mock(side_effect=OSError("secret path /x")))
        with self.assertRaises(Refused) as caught:
            vm_native.NativeVmOps(boom, **self._options())._exec(["true"], 100)
        self.assertNotIn("secret", str(caught.exception))
        slow = Mock(run=Mock(side_effect=lambda *a, **k: setattr(self.clock, "now", 500) or vm_native.Completed(0, "")))
        with self.assertRaises(Refused):
            vm_native.NativeVmOps(slow, **self._options())._exec(["true"], 100)

    def _options(self):
        base = self.ops()
        return dict(runtime_fd=self.runtime_fd, runtime_root=str(self.path / "runtime"), owner_uid=self.uid,
                    role_ids=base.role_ids, repo=self.path / "repo", monotonic=self.clock, sleep=self.clock.sleep,
                    owner_sources_opener=Mock())

    def test_unexpected_unit_property_fails_live_verification(self):
        ops, found = self.up()
        proof = probe.ProbePass(digest(probe.probe_plan(self.item, found)), NONCE,
                                tuple(self.item.invocations(found).items()), 20, ())
        self.assertTrue(ops.verify_live(self.guest, self.item, proof, self.clock() + 50))
        for key, value in (("IPAddressAllow", f"{PINS['app']}/32 8.8.8.8/32"), ("NoNewPrivileges", "no"),
                           ("MemorySwapMax", "infinity"), ("InvocationID", "7" * 32), ("ActiveState", "activating"),
                           ("ControlGroup", "/system.slice/other.service")):
            with self.subTest(key=key):
                unit = f"dincharya-l2-app@{NONCE}.service"
                self.host.override[(unit, key)] = value
                with self.assertRaises(Refused):
                    ops.verify_live(self.guest, self.item, proof, self.clock() + 50)
                del self.host.override[(unit, key)]
        # a foreign process in the role cgroup, or a QEMU command line that differs, is refused
        group = self.cgroup / "system.slice" / f"dincharya-l2-app@{NONCE}.service" / "cgroup.procs"
        (self.proc / "5000").mkdir()
        (self.proc / "5000" / "cmdline").write_bytes(b"/bin/sh\0")
        group.write_text(f"{PIDS['app']}\n5000\n")
        with self.assertRaises(Refused):
            ops.verify_live(self.guest, self.item, proof, self.clock() + 50)
        group.write_text(f"{PIDS['app']}\n")
        cmd = self.proc / str(PIDS["app"]) / "cmdline"
        cmd.write_bytes(cmd.read_bytes().replace(b"restrict=on", b"restrict=off"))
        with self.assertRaises(Refused):
            ops.verify_live(self.guest, self.item, proof, self.clock() + 50)

    def test_probe_requires_exact_spec_and_canonical_report(self):
        ops, found = self.up(boot=False)
        spec = probe.probe_plan(self.item, found)
        self.host.probe_report = successful_probes(self.item, self.item.invocations(found))
        report = ops.probe(spec, self.clock() + 100)
        probe.verify_probes(self.item, found, report, now=self.clock())
        argv = [c[0] for c in self.host.calls if "--probe" in c[0]][0]
        self.assertEqual(argv, [plan.LAUNCHER, "--probe", "--run", NONCE, "--spec", digest(spec)])
        with self.assertRaises(Refused):
            ops.probe(dict(spec, run="EXECUTED"), self.clock() + 100)
        self.host.stdout[(plan.LAUNCHER, "--probe")] = '{"b": 1, "a": 2}\n'   # non-canonical JSON
        with self.assertRaises(Refused):
            ops.probe(spec, self.clock() + 100)

    def test_identity_preflight_and_clock_through_the_authenticated_channel(self):
        ops, _ = self.up()
        deadline = self.clock() + 50
        self.assertTrue(ops.preflight(self.guest, self.item, deadline))
        self.assertTrue(ops.postflight(self.guest, self.item, deadline))
        self.assertEqual(ops.guest_utc("app", {"wall": 1.5, "mono": 2.0}), 1.5)
        for bad in ({"wall": True}, {"wall": float("inf")}, None):
            with self.assertRaises(Refused):
                ops.guest_utc("app", bad)
        record = grant()["binding"]
        record["identities"] = {"bot_id": 999, "test_user_id": 102}
        wrong = Mock(binding=record)
        with self.assertRaises(Refused):
            ops.preflight(self.guest, wrong, deadline)

    def test_verified_source_deny_pins_database_and_storage(self):
        ops, _ = self.up(boot=False)
        binding = self.item.binding
        git = lambda *args: ("git", "-C", str(self.path / "repo"), *args)
        self.host.stdout[git("rev-parse", "HEAD")] = binding["candidate"] + "\n"
        self.host.stdout[git("rev-parse", "HEAD^{tree}")] = binding["tree"] + "\n"
        self.host.stdout[git("status", "--porcelain", "--untracked-files=all")] = ""
        self.assertEqual(ops.verified_source(self.item), self.path / "repo")
        self.host.stdout[git("status", "--porcelain", "--untracked-files=all")] = " M x\n"
        with self.assertRaises(Refused):
            ops.verified_source(self.item)
        with self.assertRaises(Refused):          # the typed cluster command needs a booted guest (see HostComplete tests)
            ops.database_id(self.item)
        self.assertEqual(ops.stop_path(self.item), f"{self.path}/STOP")
        # deny pins are pinned by the grant's artifact digest
        raw = json.dumps({"bot_ids": [1], "user_ids": [2]}).encode()
        record = grant()
        record["binding"]["artifacts"]["deny_pins"] = sha256(raw).hexdigest()
        record["binding"]["bundle"] = digest(record["binding"]["artifacts"])
        item = replace(self.item, _record=canonical(record))
        self.assertEqual(self.ops(read_bytes=lambda path: raw).deny_pins(item), {"bot_ids": [1], "user_ids": [2]})
        with self.assertRaises(Refused):
            self.ops(read_bytes=lambda path: raw + b" ").deny_pins(item)
        # storage attestation: host measured fields plus the exact launcher attestation
        (self.proc / "sys" / "kernel").mkdir(parents=True)
        (self.proc / "sys" / "fs").mkdir(parents=True)
        (self.proc / "sys/kernel/core_pattern").write_text("|/bin/false\n")
        (self.proc / "sys/fs/suid_dumpable").write_text("0\n")
        directory = self.media.open_role("app")
        self.addCleanup(os.close, directory)
        (self.proc / "self" / "fd").mkdir(parents=True)
        os.symlink(self.path / "runtime" / NONCE / "app", self.proc / "self" / "fd" / str(directory))
        ops2, _ = ops, None
        ops2._end = self.clock() + 100
        self.assertIs(ops2.verify_storage(directory, "app")["probe_guests_gone"], False)    # no probe removal witness: not proven
        ops2.probe_witness = {"app": {"role": "app", "present": True, "media": list(plan.MEDIA), "credential_zeroized": True,
                                      "binding_zeroized": True, "socket": "removed", "launch": "removed", "removed": True}}
        value = ops2.verify_storage(directory, "app")
        self.assertEqual(value, {"role": "app", "tmpfs": True, "mount_noswap": True, "host_swap_disabled": True,
                                 "guest_swap_disabled": True, "dumps_disabled": True, "snapshots_disabled": True,
                                 "role_isolated": True, "probe_guests_gone": True})
        self.host.stdout[("findmnt",)] = "ext4 rw\n"
        self.assertFalse(ops2.verify_storage(directory, "app")["tmpfs"])

    def test_host_fault_controls_read_back_their_effect(self):
        ops, _ = self.up(boot=False)
        control = ops.host_fault_control(self.item)
        unit = f"dincharya-l2-app@{NONCE}.service"
        end = self.clock() + 50
        self.assertTrue(control.pause(end) and control.resume(end))
        self.assertTrue(control.disconnect(end) and control.reconnect(end))
        self.assertIn(["systemctl", "freeze", "--", unit], [c[0] for c in self.host.calls])
        self.assertIn(["systemctl", "set-property", "--runtime", "--", unit, "IPAddressAllow="],
                      [c[0] for c in self.host.calls])
        self.host.override[(unit, "FreezerState")] = "running"
        self.assertFalse(control.pause(end))
        self.host.override[(unit, "IPAddressDeny")] = ""
        self.assertFalse(control.disconnect(end))


class BindingAndTeardown(Base):
    def test_binding_is_private_precedes_launch_never_in_argv_and_is_zeroized_after_exit(self):
        written = []
        real = guest_main.write_binding

        def watch(path, role, nonce, secret):
            written.append(role)
            self.order.append(f"binding-{role}")
            return real(path, role, nonce, secret)

        with patch.object(guest_main, "write_binding", watch):
            ops, found = self.up()
        self.assertEqual(written, list(ROLES))
        self.assertLess(max(i for i, v in enumerate(self.order) if v.startswith("binding-")),
                        min(i for i, v in enumerate(self.order) if v.startswith("dial-")))
        for role in ROLES:
            path = self.path / "runtime" / NONCE / role / plan.BINDING_FILE
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            document = json.loads(path.read_bytes())
            self.assertEqual(bytes.fromhex(document["key"]), channel.role_key(RUN_SECRET, NONCE, role))
            self.assertNotEqual(bytes.fromhex(document["key"]), RUN_SECRET)
            self.assertIn((str(path), self.uid, self.gid), self.chowned)
        blob = json.dumps(self.host.calls, default=str)
        self.assertNotIn(RUN_SECRET.hex(), blob)
        self.assertFalse(any("string=" in part for call in self.host.calls for part in call[0]))
        zeroized = []
        real_zero = cleanup.zeroize
        with patch.object(cleanup, "zeroize", lambda d, name: (zeroized.append(name), real_zero(d, name))):
            self.guest.close()
            readback = ops.stop(found, self.item.deadline)
        self.assertEqual(sorted(zeroized), ["binding.json"] * 2 + ["launch.json"] * 2)
        self.assertEqual(ops.binding_zeroized, {"app": True, "client": True})
        for role in ROLES:
            self.assertEqual(os.listdir(self.path / "runtime" / NONCE / role / "control"), ["agent.sock"])
        self.assertEqual(set(readback), set(ROLES))

    def test_ordered_teardown_and_clean_cleanup_profile_requires_every_witness(self):
        ops, found = self.up()
        self.guest.close()
        with self.locked() as store:
            recovery = cleanup.Recovery.begin(store, self.item)
            recovery.record_units(self.item.invocations(found))
            self.host.calls.clear()
            readback = ops.stop(self.item.invocations(found), self.item.deadline)
            verbs = [c[0][1] for c in self.host.calls]
            self.assertEqual(verbs, ["stop", "stop", "show", "show"])
            stops = [c[0][-1] for c in self.host.calls if c[0][1] == "stop"]
            self.assertEqual(stops, [f"dincharya-l2-client@{NONCE}.service", f"dincharya-l2-app@{NONCE}.service"])
            self.assertTrue(ops.collect_evidence(self.media, self.item, self.item.deadline))
            self.assertEqual(sorted(ops.evidence_digests), list(ROLES))
            record = ops.cleanup_record(recovery, self.media, readback, run="main")
            # TC03-B: every process witness holds, the media are removed and zeroized, but the combined G-1 witness is
            # incomplete (no guest teardown, fake artifacts), so the status is uncertain and the fence stays open.
            self.assertEqual(record["status"], "uncertain", record)
            self.assertFalse(record["recovery_closed"])
            self.assertEqual(record["reasons"], ["credential removal evidence incomplete"])
            self.assertTrue(all(row["unit_stopped"] and row["qemu_exited"] and row["connector_gone"]
                                for row in record["roles"].values()))
            with self.assertRaises(Refused):
                cleanup.require_clear(store)
        self.assertFalse((self.path / "runtime" / NONCE).exists())

    def test_cleanup_stays_uncertain_and_keeps_media_when_a_process_witness_is_missing(self):
        ops, found = self.up()
        self.guest.close()
        with self.locked() as store:
            recovery = cleanup.Recovery.begin(store, self.item)
            recovery.record_units(self.item.invocations(found))
            readback = ops.stop(self.item.invocations(found), self.item.deadline)
            # QEMU reappears (an unproven exit): the witness must say so and media must stay
            proc = self.proc / str(PIDS["app"])
            proc.mkdir()
            argv = plan.qemu_argv("app", nonce=NONCE, bundle=self.item.binding["bundle"], pin=PINS["app"])
            (proc / "cmdline").write_bytes(b"\0".join(part.encode() for part in argv) + b"\0")
            record = ops.cleanup_record(recovery, self.media, readback, run="main")
            self.assertEqual(record["status"], "uncertain")
            self.assertFalse(record["recovery_closed"])
            self.assertTrue((self.path / "runtime" / NONCE / "app" / "credential.raw").exists())
            with self.assertRaises(Refused):
                cleanup.require_clear(store)

    def test_failed_or_still_active_stop_keeps_media_binding_and_fence(self):
        for failure in ("exit", "active"):
            with self.subTest(failure=failure):
                self.setUp()
                ops, found = self.up()
                self.guest.close()
                ids = self.item.invocations(found)
                if failure == "exit":
                    self.host.fail.add(("systemctl", "stop"))
                else:
                    self.host.systemctl_real = self.host.systemctl
                    self.host.systemctl = lambda argv: (vm_native.Completed(0, "")
                                                        if argv[1] == "stop" else self.host.systemctl_real(argv))
                with self.locked() as store:
                    cleanup.Recovery.begin(store, self.item).record_units(ids)
                    with self.assertRaises(Refused):
                        ops.stop(ids, self.item.deadline)
                    self.assertTrue((self.path / "runtime" / NONCE / "app" / "credential.raw").exists())
                    for role in ROLES:
                        self.assertTrue((self.path / "runtime" / NONCE / role / plan.BINDING_FILE).exists())
                    with self.assertRaises(Refused):
                        cleanup.require_clear(store)

    def test_evidence_with_a_credential_shaped_value_is_refused(self):
        ops, found = self.up()
        evidence = self.path / "runtime" / NONCE / "app" / "evidence.raw"
        evidence.write_bytes(b"line https://api.telegram.org/bot123456789:" + b"A" * 35 + b"/getMe\n")
        with self.assertRaises(Refused):
            ops.collect_evidence(self.media, self.item, self.item.deadline)
        self.assertEqual(ops.evidence_digests, {})
        evidence.unlink()
        with self.assertRaises(Refused):
            ops.collect_evidence(self.media, self.item, self.item.deadline)


class Journey(Base):
    def run_journey(self, ops, *, drive=None):
        clocks = fault.Clocks(self.clock, sample=lambda: fault.HostSample(WALL, self.clock(), self.clock()))
        drive = drive or (lambda *a, **k: {"verdict": "FAKE"})
        with self.locked() as store, patch.object(vmhost, "inject", side_effect=lambda *a, **k: None), \
                patch.object(vmhost, "drive", side_effect=drive):
            try:
                return vmhost.OfflineJourney(ops, self.clock).run(store, self.item, RAW, clocks)
            finally:
                try:
                    cleanup.require_clear(store)
                    self.fence = "clear"
                except Refused:
                    self.fence = "open"

    def prepare(self):
        ops = self.ops()
        original = ops.reserve_units

        def reserve(admission, units, end):
            found = original(admission, units, end)
            for role in ROLES:
                self.socket_stub(role)
            self.host.probe_report = successful_probes(admission, admission.invocations(found))
            return found

        ops.reserve_units = reserve
        return ops

    def test_full_offline_journey_through_the_real_orchestrator(self):
        ops = self.prepare()
        with self.assertRaises(Refused) as refused:     # TC03-B: fake artifacts cannot prove G-1 complete
            self.run_journey(ops)
        self.assertIn("recovery fence stays open", str(refused.exception))
        self.assertEqual(self.fence, "open")
        self.assertFalse((self.path / "runtime" / NONCE).exists())
        self.assertEqual(ops.binding_zeroized, {"app": True, "client": True})
        self.assertIsInstance(ops, vmhost.NativeOps)

    def test_probe_mismatch_stops_before_boot_and_never_loads_credentials(self):
        ops = self.prepare()
        bad = ops.reserve_units

        def reserve(admission, units, end):
            found = bad(admission, units, end)
            self.host.probe_report = dict(self.host.probe_report, specification_sha256="0" * 64)
            return found

        ops.reserve_units = reserve
        with self.assertRaises(Refused):
            self.run_journey(ops)
        self.assertFalse(any("launch" in str(c[0]) for c in self.host.calls))
        self.assertIsNone(ops.guest)

    def test_stop_failure_inside_the_journey_leaves_media_and_fence(self):
        ops = self.prepare()
        self.host.fail.add(("systemctl", "stop"))
        with self.assertRaises(Refused):
            self.run_journey(ops)
        self.assertEqual(self.fence, "open")
        self.assertTrue((self.path / "runtime" / NONCE / "app" / "credential.raw").exists() or
                        (self.path / "runtime" / NONCE).exists())

    def test_drive_marks_native_ops_live_but_the_cli_stays_fenced(self):
        self.assertTrue(issubclass(vm_native.NativeVmOps, vmhost.NativeOps))
        with patch.object(vm_native, "NativeVmOps", side_effect=AssertionError("constructed")) as ctor, \
                redirect_stderr(io.StringIO()) as err:
            self.assertEqual(vmhost.main([]), vmhost.EXIT_BLOCKED)
            self.assertEqual(vmhost.main(["--approval", "x" * 64, "--run", NONCE]), vmhost.EXIT_BLOCKED)
        ctor.assert_not_called()
        self.assertIn("blocked", err.getvalue())
        source = Path(vmhost.__file__).read_text()
        self.assertNotIn("vm_native", source)
        for module in (guest_main, guest_native):
            self.assertNotIn("vm_native", Path(module.__file__).read_text())


class GuestFactory(unittest.TestCase):
    def setUp(self):
        self.stage = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.stage.chmod(0o700)

    def stage_files(self, role, mode=0o400):
        for name, _ in guest_native.FIELDS[role]:
            path = self.stage / name
            path.unlink(missing_ok=True)
            path.write_bytes(b"synthetic")
            path.chmod(mode)

    def adapters(self, **parts):
        class Client(UserClientAdapter):
            pass

        app = {name: Mock() for name in guest_native.APP_COMPONENTS}
        app["reader"].status.return_value = {"app": "running", "worker": "running", "cursor": 0, "updates": [], "sent": []}
        app["witness"].events.return_value = []
        app.update(parts)
        return Mock(app=Mock(return_value=app), client=Mock(return_value=Client()))

    def test_absent_modules_or_credentials_still_exit_69(self):
        self.assertIsNone(guest_main.native_handler("app"))
        self.assertIsNone(guest_native.handler_for("app", stage_dir=str(self.stage), loader=lambda: None))
        self.assertIsNone(guest_native.load_adapters(module="tools.uat.isolated.vm.no_such_adapters"))
        self.stage_files("app")
        self.assertIsNone(guest_native.handler_for("app", stage_dir=str(self.stage), loader=lambda: None))
        self.assertIsNone(guest_native.handler_for("client", stage_dir=str(self.stage), loader=lambda: self.adapters()))
        for mode in (0o440, 0o644):
            self.stage_files("app", mode)
            self.assertIsNone(guest_native.handler_for("app", stage_dir=str(self.stage), loader=lambda: self.adapters()))
        with tempfile.TemporaryDirectory() as directory:
            credentials = Path(directory)
            (credentials / plan.RUN_BINDING).write_bytes(guest_main.binding_document("app", NONCE, RUN_SECRET))
            (credentials / plan.RUN_BINDING).chmod(0o400)
            self.assertEqual(guest_main.main(["serve", "--role", "app"],
                                             environ={"CREDENTIALS_DIRECTORY": directory}), 69)

    def test_app_handler_wires_agent_controller_and_handoff_reader_without_telethon(self):
        self.stage_files("app")
        handler = guest_native.handler_for("app", stage_dir=str(self.stage), loader=lambda: self.adapters())
        from tools.uat.isolated.vm.app_agent import AppAgent
        from tools.uat.isolated.vm.fault_controller import HandoffStatusReader, WorkerFaultController
        self.assertIs(type(handler), AppAgent)
        self.assertIs(type(handler.reader), HandoffStatusReader)
        self.assertIs(type(handler.worker), WorkerFaultController)
        self.assertIs(handler.reader.controller, handler.worker)
        self.assertEqual(handler.handle("status", {}, timeout=5)["app"], "running")
        self.assertIn("wall", handler.handle("clock", {}, timeout=5))
        self.assertNotIn("telethon", sys.modules)

    def test_client_handler_is_the_oracle_client_agent_and_adapters_are_checked(self):
        self.stage_files("client")
        handler = guest_native.handler_for("client", stage_dir=str(self.stage), loader=lambda: self.adapters())
        self.assertIs(type(handler), agent_client.ClientAgent)
        self.assertEqual(handler.bot_username, BOT_USERNAME)
        broken = Mock(client=Mock(return_value=object()))
        self.assertIsNone(guest_native.handler_for("client", stage_dir=str(self.stage), loader=lambda: broken))
        partial = self.adapters()
        partial.app.return_value = {"reader": Mock()}
        self.stage_files("app")
        self.assertIsNone(guest_native.handler_for("app", stage_dir=str(self.stage), loader=lambda: partial))
        self.assertNotIn("telethon", sys.modules)


if __name__ == "__main__":
    unittest.main()
