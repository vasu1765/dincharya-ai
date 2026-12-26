"""TC03-A1 T-03 (attested disposable media precede credential injection) and T-04 (stage unit arguments vs the real parser).

Offline and local only: temporary directories, the real custody/guest_main/supervisor/vmhost parsers, no VM, systemd or network.
"""

import contextlib
import io
import os
from pathlib import Path
import shlex
import struct
import tempfile
import unittest
from unittest.mock import Mock, patch

from tools.uat.isolated.telegram import vm_native, vmhost
from tools.uat.isolated.vm import ROLES, Refused, cleanup, custody, fault, guest_guard, guest_main, plan, provision, supervisor
from tests import test_uat_l2r_vm as vmtests
from tests.test_uat_l2r_provisioning import config as identity_config
from tests.test_uat_l2r_vm import NONCE, PINS, stopped, successful_probes

STORAGE = {"tmpfs": True, "mount_noswap": True, "host_swap_disabled": True, "guest_swap_disabled": True,
           "dumps_disabled": True, "snapshots_disabled": True, "role_isolated": True, "probe_guests_gone": True}


class MediaBeforeCredentials(unittest.TestCase):
    def setUp(self):
        self.base = vmtests.OwnerStorage("test_credentials_open_only_after_probes_and_exact_role_storage")
        self.base.setUp()
        self.addCleanup(self.base.doCleanups)
        self.item, self.ids, self.path = self.base.item, self.base.ids, self.base.path
        self.media = self.base.media()
        self.opened = []
        source = self.path / "source-fixture"
        source.write_bytes(b"synthetic credential fixture")
        source.chmod(0o600)

        @contextlib.contextmanager
        def sources(role):
            self.opened.append(role)
            fd = os.open(source, os.O_RDONLY | os.O_CLOEXEC)
            try:
                yield {"bot-token": fd}
            finally:
                os.close(fd)

        self.sources = sources

    @contextlib.contextmanager
    def session(self):
        with self.base.locked() as store:
            recovery = cleanup.Recovery.begin(store, self.item)
            recovery.record_units(self.ids)
            proof = vmtests.probe.verify_probes(self.item, self.ids, successful_probes(self.item, self.ids), now=21)
            yield lambda role="app": custody.inject(self.item, recovery, self.media, self.ids, proof, self.sources,
                                                    lambda fd, r: STORAGE | {"role": r}, role=role, now=21)

    def inject(self, role="app"):
        with self.session() as run:
            run(role)

    def prepare(self, role, *, overlay=True, evidence=True, mode=0o660):
        directory = self.path / "runtime" / NONCE / role
        for name, wanted in (("root.qcow2", overlay), ("evidence.raw", evidence)):
            if wanted:
                (directory / name).write_bytes(b"\0" * 4096)
                (directory / name).chmod(mode)

    def test_injection_refuses_when_the_disposable_media_were_not_prepared(self):
        with self.assertRaises(Refused):
            self.inject()
        self.assertEqual(self.opened, [])                                   # no owner credential descriptor was opened
        self.assertFalse((self.path / "runtime" / NONCE / "app" / "credential.raw").exists())

    def test_injection_refuses_a_partial_or_unsafe_media_set(self):
        directory = self.path / "runtime" / NONCE / "app"
        with self.session() as run:
            for kwargs in ({"overlay": False}, {"evidence": False}, {"mode": 0o666}, {"mode": 0o600}):
                with self.subTest(kwargs=kwargs):
                    for name in ("root.qcow2", "evidence.raw"):
                        (directory / name).unlink(missing_ok=True)
                    self.prepare("app", **kwargs)
                    with self.assertRaises(Refused):
                        run()
                    self.assertEqual(self.opened, [])
            for name in ("root.qcow2", "evidence.raw"):
                (directory / name).unlink(missing_ok=True)
            (directory / "root.qcow2").symlink_to("/etc/passwd")
            (directory / "evidence.raw").write_bytes(b"\0" * 64)
            (directory / "evidence.raw").chmod(0o660)
            with self.assertRaises(Refused):
                run()
            self.assertEqual(self.opened, [])

    def test_injection_proceeds_once_the_media_exist(self):
        self.prepare("app")
        self.inject()
        self.assertEqual(self.opened, ["app"])
        self.assertTrue((self.path / "runtime" / NONCE / "app" / "credential.raw").exists())

    def test_orchestrator_prepares_media_after_the_probe_and_before_any_injection(self):
        guest = Mock()
        ops = Mock()
        ops.media.return_value = self.media
        ops.reserve_units.return_value = self.ids
        ops.probe.return_value = successful_probes(self.item, self.ids)
        ops.boot.return_value = guest
        ops.verify_live.return_value = True
        ops.preflight.return_value = ops.postflight.return_value = ops.collect_evidence.return_value = True
        ops.guest_utc.return_value = vmtests.WALL
        ops.stop.return_value = stopped(self.ids)

        def record(recovery, media, readback, *, run):
            recovery.finish(readback, media, lambda: True)
            return {"status": "clean", "recovery_closed": True, "profile": run}

        ops.cleanup_record.side_effect = record
        clock = lambda: 21
        clocks = fault.Clocks(clock, sample=lambda: fault.HostSample(vmtests.WALL, clock(), clock()))
        with (self.base.locked() as store,
              patch.object(vmhost, "inject", side_effect=lambda *a, **k: ops.inject(k["role"])),
              patch.object(vmhost, "drive", return_value={"verdict": "FAKE"})):
            vmhost.OfflineJourney(ops, clock).run(store, self.item, vmtests.RAW, clocks)
        names = [call[0] for call in ops.mock_calls]
        self.assertEqual(names.count("prepare_media"), 1)
        self.assertLess(names.index("probe"), names.index("prepare_media"))
        self.assertLess(names.index("prepare_media"), names.index("inject"))
        self.assertLess(names.index("inject"), names.index("boot"))

    def test_native_boot_requires_media_prepared_by_the_orchestrator(self):
        from tests import test_uat_l2r_native_adapter as native
        case = native.ArgvAndReadback("test_boot_validates_canonical_qemu_and_launch_file_is_exact")
        case.setUp()
        self.addCleanup(case.doCleanups)
        ops, found = case.up(boot=False)
        args = {role: plan.qemu_argv(role, nonce=NONCE, bundle=case.item.binding["bundle"], pin=PINS[role])
                for role in ROLES}
        with self.assertRaises(Refused):
            ops.boot(args, case.item, case.item.invocations(found), case.clock() + 100)
        for role in ROLES:
            self.assertEqual(set(os.listdir(case.path / "runtime" / NONCE / role / "control")) - {"agent.sock"}, set())
        ops.prepare_media(case.item, case.clock() + 100)
        for role in ROLES:
            self.assertEqual(vm_native.MEDIA_MODE, (case.path / "runtime" / NONCE / role / "root.qcow2").stat().st_mode & 0o777)
        self.assertIsNotNone(ops.boot(args, case.item, case.item.invocations(found), case.clock() + 100))


def exec_lines(text, key="ExecStart="):
    return [shlex.split(line[len(key):]) for line in text.splitlines() if line.startswith(key)]


class StageArgumentsMatchTheParsers(unittest.TestCase):
    def setUp(self):
        self.config = identity_config()

    def unit(self, role, name):
        return next(f.content for f in provision.guest_files(role, self.config) if f.path.endswith(name))

    def test_stage_unit_arguments_are_accepted_by_the_real_stage_parser(self):
        for role in ROLES:
            (argv,) = exec_lines(self.unit(role, "dincharya-l2-credential-stage.service"))
            self.assertTrue(argv[0].endswith("/bin/l2r-agent"))
            seen = {}
            with tempfile.TemporaryDirectory() as tmp:
                device = Path(tmp, "device")
                payload = {"app": [b"123456:bot-token-fixture"], "client": [b"s" * 8, b"api"]}[role]
                body = custody._MAGIC + struct.pack(">I", len(payload)) + b"".join(struct.pack(">I", len(p)) for p in payload)
                device.write_bytes((body + b"".join(payload)).ljust(custody.CREDENTIAL_DISK_BYTES, b"\0"))
                stage = Path(tmp, "stage")
                stage.mkdir()
                entry = type("E", (), {"pw_uid": 4242, "pw_gid": 4343})
                with patch.object(guest_main, "read_device", wraps=guest_main.read_device) as _:
                    code = guest_main.stage_main(argv[1:], device=str(device), stage_dir=str(stage),
                                                 chown=lambda fd, uid, gid: seen.update({"o": (uid, gid)}),
                                                 getpwnam=lambda name: seen.update({"name": name}) or entry,
                                                 getpwuid=lambda uid: entry)
            self.assertEqual(code, 0, argv)
            self.assertEqual(seen["o"], (4242, 4343))
            self.assertEqual(seen["name"], guest_main.STAGE_CONSUMERS[role])

    def test_exact_rendered_stage_argument_is_not_a_usage_error(self):
        """Review counterexample T-04: `--owner dincharya-l2-worker` returned exit 64 before any device access."""
        entry = type("E", (), {"pw_uid": 4242, "pw_gid": 4343})
        with patch("pwd.getpwnam", return_value=entry), patch("pwd.getpwuid", return_value=entry):
            code = guest_main.stage_main(["stage", "--role", "app", "--owner", "dincharya-l2-worker"],
                                         device="/nonexistent/device", stage_dir="/nonexistent/stage")
        self.assertEqual(code, 69)            # past the parser: the (absent) device is what fails

    def test_stage_owner_is_the_role_consumer_account_and_no_other(self):
        self.assertEqual(guest_main.STAGE_CONSUMERS, {"app": provision.WORKER_USER, "client": provision.AGENT_USER})
        for role in ROLES:
            other = provision.AGENT_USER if role == "app" else provision.WORKER_USER
            for owner in (other, "root", "0", "dincharya-l2-botapi", "$USER"):
                self.assertEqual(guest_main.stage_main(["stage", "--role", role, "--owner", owner]), 64)

    def test_every_rendered_guest_exec_line_is_accepted_by_its_real_entry_point(self):
        for role in ROLES:
            files = provision.guest_files(role, self.config)
            for spec in files:
                if not spec.path.endswith((".service", ".service")):
                    continue
                for line in exec_lines(spec.content) + exec_lines(spec.content, "ExecStartPre="):
                    program, args = line[0], line[1:]
                    if program.endswith("l2r-agent") and args[0] == "serve":
                        code = guest_main.main(args, environ={}, handler_factory=lambda r: None)
                        self.assertEqual(code, 65, (role, args))                # parsed; stopped at the missing run binding
                    elif program.endswith("l2r-agent"):
                        self.assertNotEqual(guest_main.stage_main(args, device="/nonexistent/none", stage_dir="/nonexistent/s",
                                                                   getpwnam=lambda n: type("E", (), {"pw_uid": 5, "pw_gid": 5})),
                                            64, (role, args))
                    elif program.endswith("l2r-guard"):
                        self.assertEqual(guest_guard.main(args, getpwnam=Mock(side_effect=KeyError)), 69, (role, args))
                    elif program.endswith("l2r-botapi"):
                        from tools.uat.isolated.vm import botapi_forwarder as fwd
                        with patch.object(fwd, "generate_identity") as gen:
                            self.assertEqual(fwd.main(args, environ={}), 0 if args == ["prepare"] else 64)
                            self.assertEqual(gen.call_count, 1 if args == ["prepare"] else 0)
                    elif program == "/usr/bin/mount":        # the reviewed read-only-root unit (TC03-A2 B-3)
                        self.assertEqual(args, ["-o", "remount,ro", "/"])
                    else:
                        self.fail(f"unclassified guest ExecStart {line}")

    def test_every_rendered_host_exec_line_is_classified_by_the_real_host_parsers(self):
        units = plan.render_units(self.config.endpoint_pins())
        modes = []
        for name, text in units.items():
            for argv in exec_lines(text):
                self.assertEqual(argv[0], plan.LAUNCHER)
                args = [a.replace("%i", NONCE) for a in argv[1:]]
                mode = vmhost._mode(args)
                self.assertIn(mode, ("approval", "role"), (name, args))
                modes.append(mode)
                if mode == "role":
                    self.assertEqual(supervisor.parse(args)[0], "role")
        self.assertEqual(sorted(modes), ["approval", "role", "role"])


if __name__ == "__main__":
    unittest.main()
