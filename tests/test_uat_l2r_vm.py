"""Adversarial Profile B tests. All transports, unit readback and VM boots are fakes."""

from contextlib import contextmanager, redirect_stderr
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import Mock, patch

from tools.uat.isolated.telegram import vmhost
from tools.uat.isolated.vm import (COMMON_LOCK, ENVIRONMENT, MANIFEST, PROFILE, ROLES, Refused,
                                   canonical, digest)
from tools.uat.isolated.vm import admission, channel, cleanup, connector, custody, fault, identity, plan, probe

RAW = Path(MANIFEST).read_bytes()
PINS = {"app": "149.154.167.220", "client": "149.154.167.51"}
NONCE = "a" * 32
CHANNEL_KEY = bytes(range(32))
WALL = 2_000_000_000


def grant(run="main"):
    artifacts = {key: sha256(key.encode()).hexdigest() for key in plan.ARTIFACT_FILES}
    return {
        "version": 1, "not_before": WALL - 1, "expires_at": WALL + 6000, "rotated_at": WALL - 60,
        "binding": {
            "profile": PROFILE, "run": run, "candidate": "b" * 40, "tree": "c" * 40,
            "bundle": digest(artifacts), "artifacts": artifacts,
            "endpoints": {"bot_api_ipv4": PINS["app"], "mtproto_ipv4": PINS["client"],
                          "mtproto_dc": 2, "port": 443},
            "identities": {"bot_id": 101, "test_user_id": 102}, "limits": admission.limits_for(run),
            "template_sha256": plan.template_digest(PINS), "manifest_sha256": sha256(RAW).hexdigest(),
            "review_sha256": "d" * 64, "consumer_custody": "exclusive-after-rotation",
            "drain_start": False, "recovery": run == "fault-unknown",
        },
    }


def admitted(run="main"):
    raw = canonical(grant(run))
    return admission.Admission(sha256(raw).hexdigest(), NONCE, raw, 10,
                               10 + ENVIRONMENT["run_seconds"][run], "9" * 32)


def invocations(item):
    return {"owner": (f"dincharya-l2@{item.selector}.service", "9" * 32),
            **{role: (f"dincharya-l2-{role}@{item.nonce}.service", str(index) * 32)
               for index, role in enumerate(ROLES, 1)}}


def successful_probes(item, ids, *, started=11, finished=20):
    spec = probe.probe_plan(item, ids)
    result = {"specification_sha256": digest(spec), "preconditions": spec["preconditions"],
              "started": started, "finished": finished, "roles": {}}
    for role in ROLES:
        target = (PINS[role], 443)
        streams = lambda pairs: [
            {"connection": index + 1, "target": target, "opened": start, "closed": end}
            for index, start, end in pairs
        ]
        unit, invocation = ids[role]
        result["roles"][role] = {
            "unit": unit, "invocation": invocation, "cgroup": f"/system.slice/{unit}",
            "readback": probe._required_unit(item, role, PINS[role]),
            "kvm_api": 12, "booted": True, "credentials_absent": True, "excess_stream_denied": True, "bpf": {"ingress": 14, "egress": 15},
            "connections": {"allowed": streams([(0, 0, 1)]), "repeated": streams([(1, 1, 2), (2, 2, 3)]),
                            "concurrent": streams([(3, 5, 7), (4, 6, 8)])},
            "denials": {scope: dict.fromkeys(paths, "verified-denied")
                        for scope, paths in spec["roles"][role]["denied_paths"].items()},
        }
    return result


def stopped(ids):
    return {role: {"unit": ids[role][0], "invocation": ids[role][1], "state": "inactive",
                   "restart_disabled": True, "pending_job": False, "populated": False,
                   "recursive_members": [], "media_handles": []} for role in ROLES}


class PlanAndIdentity(unittest.TestCase):
    def test_canonical_qemu_per_role_and_one_connector(self):
        item = admitted()
        args = []
        for role in ROLES:
            kwargs = {"nonce": item.nonce, "bundle": item.binding["bundle"], "pin": PINS[role]}
            argv = plan.qemu_argv(role, **kwargs)
            args.append(argv)
            self.assertIn("-accel", argv)
            self.assertIn("kvm", argv)
            self.assertIn("host", argv)
            self.assertIn("base=utc,clock=host,driftfix=none", argv)
            net = argv[argv.index("-netdev") + 1]
            self.assertEqual(argv.count("-netdev"), 1)
            self.assertEqual(net.count("guestfwd="), 1)
            self.assertIn("restrict=on", net)
            self.assertIn(f"-cmd:{plan.CONNECTOR} {PINS[role]}", net)
            self.assertNotIn("chardev:", net)
            self.assertNotIn("-incoming", argv)
            blocks = {row["node-name"]: row for row in
                      [json.loads(argv[index + 1]) for index, key in enumerate(argv) if key == "-blockdev"]}
            self.assertTrue(blocks["input"]["read-only"])
            self.assertTrue(blocks["credential"]["read-only"])
            self.assertEqual(blocks["overlay"]["backing"], "base")
            self.assertIsNone(blocks["base"]["backing"])
            for bad in (argv + ["-netdev", "user,id=other"], [v.replace("restrict=on", "restrict=off") for v in argv]):
                with self.assertRaises(Refused):
                    plan.validate_argv(bad, role, **kwargs)
        self.assertNotEqual(args[0], args[1])
        for pin in ("api.telegram.org", "127.0.0.1", "9.9.9.9,proxy=on", "224.0.0.1", "::1"):
            with self.subTest(pin=pin), self.assertRaises(Refused):
                plan.qemu_argv("app", nonce=NONCE, bundle=item.binding["bundle"], pin=pin)

    def test_template_binds_static_units_and_role_ips(self):
        units = plan.render_units(PINS)
        self.assertEqual(units, plan.render_units(dict(reversed(list(PINS.items())))))
        self.assertNotEqual(plan.template_digest(PINS), plan.template_digest(dict(zip(ROLES, reversed(list(PINS.values()))))))
        require_strings = ("ProtectSystem=strict", "DevicePolicy=closed", "KillMode=control-group",
                           "RuntimeMaxSec=5400", "FileDescriptorStoreMax=0", "LimitCORE=0")
        for unit in units.values():
            for value in require_strings:
                self.assertIn(value, unit)
        for role in ROLES:
            unit = units[f"dincharya-l2-{role}@.service"]
            self.assertIn(f"User=dincharya-l2-{role}", unit)
            self.assertIn(f"IPAddressAllow={PINS[role]}/32", unit)
            self.assertIn("DeviceAllow=/dev/kvm rw", unit)
        self.assertIn("RestrictAddressFamilies=AF_UNIX\n", units["dincharya-l2@.service"])

    def test_overlay_refuses_external_storage_and_changed_backing(self):
        bundle = admitted().binding["bundle"]
        base = plan.artifact_paths(bundle)["base_qcow2"]
        overlay = f"{plan.runtime_path(NONCE, 'app')}/root.qcow2"
        chain = [{"filename": overlay, "format": "qcow2", "backing-filename": base,
                  "full-backing-filename": base, "backing-filename-format": "qcow2"},
                 {"filename": base, "format": "qcow2"}]
        args = {"nonce": NONCE, "role": "app", "bundle": bundle}
        plan.validate_qcow_chain(chain, **args)
        for bad in (chain[:1], [chain[0], chain[1] | {"backing-filename": "/var/elsewhere"}],
                    [chain[0] | {"format-specific": {"data": {"data-file": "external"}}}, chain[1]]):
            with self.assertRaises(Refused):
                plan.validate_qcow_chain(bad, **args)

    def test_verified_export_and_image_readback_bind_exact_bytes(self):
        files = {MANIFEST: identity.Entry(False, RAW), "src/main.py": identity.Entry(True, b"test")}
        tree = identity.git_tree(files)
        raw_commit = f"tree {tree}\n\nExample\n".encode()
        commit = identity._git_object(b"commit", raw_commit).hex()
        good = (commit, tree, raw_commit, files)
        image, pins = identity.assemble_input(*good, build_ext4=lambda inputs: b"fake-ext4",
                                              read_ext4=lambda data, flags: files)
        self.assertEqual(pins["input_image_sha256"], sha256(image).hexdigest())
        binding = pins | {"artifacts": {"input_image": pins["input_image_sha256"]}}
        identity.verify_guest_input(binding, files, mount_options=identity.MOUNT_OPTIONS, block_read_only=True)
        bad = files | {"src/main.py": identity.Entry(True, b"evil")}
        with self.assertRaises(Refused):
            identity.verify_export(*good[:-1], bad)
        with self.assertRaises(Refused):
            identity.assemble_input(*good, build_ext4=lambda inputs: b"fake-ext4",
                                    read_ext4=lambda data, flags: bad)
        with self.assertRaises(Refused):
            identity.verify_guest_input(binding, files, mount_options=(*identity.MOUNT_OPTIONS, "rw"),
                                        block_read_only=True)

    def test_manifest_budget_and_unconditional_cli_fence(self):
        meta = vmhost.offline_plan(RAW)
        self.assertEqual(meta["execution"], "BLOCKED")
        self.assertEqual(meta["limits"]["expiry_wait_seconds"], 960)
        self.assertGreater(meta["limits"]["run_seconds"]["main"], 960)
        modified = json.loads(RAW)
        modified["environment"]["run_seconds"]["main"] = 900
        with self.assertRaises(Refused):
            vmhost.load_budgets(canonical(modified))
        with patch.object(vmhost, "offline_plan", side_effect=AssertionError), redirect_stderr(io.StringIO()):
            self.assertEqual(vmhost.main(["--approval", "f" * 64]), 65)


class OwnerStorage(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path.cwd(), prefix=".l2r-test-")
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        for name in ("pending", "consumed", "recovery", "runtime"):
            (self.path / name).mkdir(mode=0o700)
        (self.path / COMMON_LOCK).touch(mode=0o600)
        self.fd = os.open(self.path, admission._DIR)
        self.addCleanup(os.close, self.fd)
        self.uid = os.geteuid()
        self.item = admitted()
        self.ids = invocations(self.item)

    def locked(self):
        return admission.lock_store_fd(self.fd, uid=self.uid)

    def pending(self, raw):
        selector = sha256(raw).hexdigest()
        target = self.path / "pending" / f"{selector}.json"
        target.write_bytes(raw)
        target.chmod(0o600)
        return selector, target

    def consume(self, store, selector, expected):
        return store.consume(selector, expected, "9" * 32, wall=lambda: WALL, monotonic=lambda: 10,
                             artifacts=lambda binding: None, nonce_factory=lambda: NONCE)

    def media(self):
        runtime = self.path / "runtime"
        (runtime / NONCE).mkdir(mode=0o700)
        for role in ROLES:
            path = runtime / NONCE / role
            path.mkdir(mode=0o700)
            path.chmod(0o2700)
        fd = os.open(runtime, admission._DIR)
        self.addCleanup(os.close, fd)
        return cleanup.RunMedia(fd, NONCE, uid=self.uid)

    def test_exact_record_one_shot_selector_and_shared_lock(self):
        raw = canonical(grant())
        selector, pending = self.pending(raw)
        with self.locked() as store:
            with self.assertRaises(Refused):
                with self.locked():
                    self.fail("a second profile acquired the same inode")
            self.assertEqual(self.consume(store, selector, grant()["binding"]), self.item)
            self.assertFalse(pending.exists())
            self.assertEqual((self.path / "consumed" / pending.name).read_bytes(), raw)
            self.pending(raw)
            with self.assertRaises(Refused):
                self.consume(store, selector, grant()["binding"])

    def test_wrong_grants_fail_before_artifact_verification(self):
        for edit in ({"expires_at": WALL + 100}, {"expires_at": WALL - 1}, {"profile": "vm-timeshift"},
                     {"identities": {"bot_id": 101, "test_user_id": 101}}, {"tree": "x" * 40},
                     {"review_sha256": ""}, {"limits": {"runtime_seconds": 960}}):
            row = grant()
            for key, value in edit.items():
                (row if key == "expires_at" else row["binding"])[key] = value
            selector, _ = self.pending(canonical(row))
            verify = Mock()
            with self.locked() as store, self.assertRaises(Refused):
                store.consume(selector, grant()["binding"], "9" * 32, artifacts=verify, wall=lambda: WALL)
            verify.assert_not_called()
        verify = Mock()
        with self.locked() as store, self.assertRaises(OSError):
            store.consume("1" * 64, grant()["binding"], "9" * 32, artifacts=verify)
        verify.assert_not_called()

    def test_admission_rejects_symlink_and_unstable_owner_record(self):
        raw = canonical(grant())
        selector, path = self.pending(raw)
        path.chmod(0o644)
        with self.locked() as store, self.assertRaises(Refused):
            self.consume(store, selector, grant()["binding"])
        path.rename(self.path / "other")
        path.symlink_to(self.path / "other")
        with self.locked() as store, self.assertRaises(OSError):
            self.consume(store, selector, grant()["binding"])

    def test_boundary_probes_require_effective_filters_and_distinct_streams(self):
        report = successful_probes(self.item, self.ids)
        proof = probe.verify_probes(self.item, self.ids, report, now=21)
        self.assertEqual(proof.nonce, NONCE)
        for edit in (
            lambda app: app["bpf"].pop("egress"),
            lambda app: app["readback"]["inherited_sockets"].append(3),
            lambda app: app["denials"]["host-unit"].pop("cross-role"),
            lambda app: app["denials"]["guest"].update(dns="timeout"),
            lambda app: app["connections"]["concurrent"][1].update(opened=7),
            lambda app: app["connections"]["concurrent"][1].update(connection=4),
            lambda app: app["connections"]["allowed"][0].update(target=(PINS["client"], 443)),
            lambda app: app.update(cgroup="/already-running"),
            lambda app: app.update(kvm_api=11),
        ):
            changed = deepcopy(report)
            edit(changed["roles"]["app"])
            with self.assertRaises(Refused):
                probe.verify_probes(self.item, self.ids, changed, now=21)
        with self.assertRaises(Refused):
            probe.verify_probes(self.item, self.ids, report, now=100)
        report["preconditions"]["profile_a_lock_contends"] = False
        with self.assertRaises(Refused):
            probe.verify_probes(self.item, self.ids, report, now=21)

    def test_credentials_open_only_after_probes_and_exact_role_storage(self):
        media = self.media()
        storage = {"tmpfs": True, "mount_noswap": True, "host_swap_disabled": True, "guest_swap_disabled": True,
                   "dumps_disabled": True, "snapshots_disabled": True, "role_isolated": True,
                   "probe_guests_gone": True}
        payload = b"synthetic credential fixture"
        src = self.path / "source-fixture"
        src.write_bytes(payload)
        src.chmod(0o600)
        role_calls = []

        @contextmanager
        def sources(role):
            role_calls.append(role)
            fd = os.open(src, os.O_RDONLY | os.O_CLOEXEC)
            try:
                yield {"bot-token": fd}
            finally:
                os.close(fd)

        for role in ROLES:      # the disposable media precede credential population (TC03-A1 T-03)
            for name in ("root.qcow2", "evidence.raw"):
                media_file = self.path / "runtime" / NONCE / role / name
                media_file.write_bytes(b"\0" * 64)
                media_file.chmod(0o660)
        with self.locked() as store:
            recovery = cleanup.Recovery.begin(store, self.item)
            recovery.record_units(self.ids)
            proof = probe.verify_probes(self.item, self.ids, successful_probes(self.item, self.ids), now=21)
            for bad_proof, bad_storage in ((None, storage), (proof, storage | {"mount_noswap": False})):
                with self.assertRaises(Refused):
                    custody.inject(self.item, recovery, media, self.ids, bad_proof, sources,
                                   lambda fd, role: bad_storage | {"role": role}, role="app", now=21)
            self.assertEqual(role_calls, [])
            with self.assertRaises(Refused):
                custody.inject(self.item, recovery, media, self.ids, proof, sources,
                               lambda fd, role: storage | {"role": role}, role="client", now=21)
            self.assertFalse((self.path / "runtime" / NONCE / "client" / "credential.raw").exists())
            custody.inject(self.item, recovery, media, self.ids, proof, sources,
                           lambda fd, role: storage | {"role": role}, role="app", now=21)
            written = self.path / "runtime" / NONCE / "app" / "credential.raw"
            self.assertEqual(written.stat().st_mode & 0o777, 0o440)
            self.assertEqual(written.stat().st_size, custody.CREDENTIAL_DISK_BYTES)
            self.assertEqual(written.read_bytes()[16:16 + len(payload)], payload)
            self.assertEqual(custody.redact_bot_api("https://api.telegram.org/bot123%3Ahidden/getMe"),
                             "https://api.telegram.org/bot<redacted>/getMe")

    def test_cleanup_requires_both_qemu_and_connector_exit_and_fences_later_runs(self):
        media = self.media()
        paths = [self.path / "runtime" / NONCE / role / "credential.raw" for role in ROLES]
        for path in paths:
            path.write_bytes(b"x" * 16)       # a medium with no bytes cannot be zeroized (TC03-B)
            path.chmod(0o600)
        with self.locked() as store:
            recovery = cleanup.Recovery.begin(store, self.item)
            with self.assertRaises(FileExistsError):
                cleanup.Recovery.begin(store, self.item)
            # An exclusive creation refuses to overwrite the first record.
            recovery.record_units(self.ids)
            alive = stopped(self.ids)
            alive["client"]["recursive_members"] = [44]
            with self.assertRaises(Refused):
                recovery.finish(alive, media)
            with self.assertRaises(Refused):
                cleanup.require_clear(store)
            self.assertTrue(all(path.exists() for path in paths))
            recovery.finish(stopped(self.ids), media, lambda: True)      # TC03-A2: the combined evidence is mandatory
            self.assertTrue(all(not path.exists() for path in paths))
            cleanup.require_clear(store)

    def test_role_directory_replacement_and_symlink_media_fail_closed(self):
        media = self.media()
        fd = media.open_role("app")
        self.addCleanup(os.close, fd)
        path = self.path / "runtime" / NONCE / "app"
        path.rename(path.with_name("relocated"))
        path.mkdir(mode=0o700)
        with self.assertRaises(Refused):
            media.verify_role("app", fd)
        path.with_name("relocated").rmdir()
        outside = self.path / "outside"
        outside.write_bytes(b"retain")
        (path / "credential.raw").symlink_to(outside)
        with self.locked() as store:
            recovery = cleanup.Recovery.begin(store, self.item)
            recovery.record_units(self.ids)
            with self.assertRaises(Refused):
                recovery.finish(stopped(self.ids), media)
            with self.assertRaises(Refused):
                cleanup.require_clear(store)
        self.assertEqual(outside.read_bytes(), b"retain")

    @staticmethod
    def cleanup_through(ops):
        """The journey now closes through `ops.cleanup_record`; the mock does what the native one does at its core:
        the real `Recovery.finish` (media removal and the recovery fence), then a clean structured record."""
        def record(recovery, media, readback, *, run):
            recovery.finish(readback, media, lambda: True)
            return {"status": "clean", "recovery_closed": True, "profile": run}
        ops.cleanup_record.side_effect = record

    def test_orchestrator_orders_probe_custody_live_drive_and_teardown(self):
        media = self.media()
        guest = Mock()
        ops = Mock()
        ops.media.return_value = media
        ops.reserve_units.return_value = self.ids
        ops.probe.return_value = successful_probes(self.item, self.ids)
        ops.boot.return_value = guest
        ops.verify_live.return_value = True
        ops.preflight.return_value = ops.postflight.return_value = ops.collect_evidence.return_value = True
        ops.guest_utc.return_value = WALL
        ops.stop.return_value = stopped(self.ids)
        self.cleanup_through(ops)
        clock = lambda: 21
        clocks = fault.Clocks(clock, sample=lambda: fault.HostSample(WALL, clock(), clock()))
        def oracle_drive(adapter, *args):
            self.assertIs(adapter, ops)
            ops.oracle_drive()
            return {"verdict": "FAKE"}

        with (self.locked() as store,
              patch.object(vmhost, "inject", side_effect=lambda *a, **k: ops.inject(k["role"])),
              patch.object(vmhost, "drive", side_effect=oracle_drive)):
            result = vmhost.OfflineJourney(ops, clock).run(store, self.item, RAW, clocks)
            cleanup.require_clear(store)
        self.assertEqual(result, {"verdict": "FAKE"})
        self.assertEqual([call[0] for call in ops.mock_calls],
                         ["media", "reserve_units", "probe", "prepare_media", "inject", "inject", "boot", "verify_live",
                          "boot().call", "guest_utc", "boot().call", "guest_utc", "preflight", "oracle_drive",
                          "boot().call", "guest_utc", "boot().call", "guest_utc", "postflight",
                          "boot().close", "stop", "collect_evidence", "cleanup_record"])
        guest.close.assert_called_once()

    def test_orchestrator_probe_failure_prevents_credential_access_and_live_boot(self):
        ops = Mock()
        ops.media.return_value = self.media()
        ops.reserve_units.return_value = self.ids
        ops.probe.return_value = {}
        ops.stop.return_value = stopped(self.ids)
        self.cleanup_through(ops)
        clock = lambda: 21
        clocks = fault.Clocks(clock, sample=lambda: fault.HostSample(WALL, clock(), clock()))
        with self.locked() as store, patch.object(vmhost, "inject") as inject:
            with self.assertRaises(Refused):
                vmhost.OfflineJourney(ops, clock).run(store, self.item, RAW, clocks)
            cleanup.require_clear(store)
        inject.assert_not_called()
        ops.owner_sources.assert_not_called()
        ops.boot.assert_not_called()
        ops.stop.assert_called_once()


class FakeStream:
    def __init__(self, frame):
        self.reply, self.sent, self.closed = bytearray(frame), [], False
        self.timeouts = []

    def settimeout(self, value):
        self.timeouts.append(value)

    def sendall(self, wire):
        self.sent.append(wire)

    def recv(self, cap):
        chunk = bytes(self.reply[:cap])
        del self.reply[:cap]
        return chunk

    def close(self):
        self.closed = True


class ChannelAndConnector(unittest.TestCase):
    def codec(self, role="app", nonce=NONCE):
        return channel.Frames(channel.role_key(CHANNEL_KEY, nonce, role), nonce, role)

    def port(self, reply, clock=lambda: 10):
        stream = FakeStream(reply)
        validator = Mock(spec=channel.Validator)
        validator.validate_request.return_value = None
        validator.validate_result.side_effect = lambda role, command, result: result
        dial = Mock(return_value=stream)
        port = channel.GuestPort(nonce=NONCE, key=CHANNEL_KEY, dial=dial, validator=validator, deadline=90,
                                 monotonic=clock)
        return port, stream, validator, dial

    def test_channel_authenticates_both_directions_and_validates_schema(self):
        encoded = self.codec().encode("response", 1, "status", {"seen": True})
        port, stream, validator, dial = self.port(encoded)
        self.assertEqual(port.call("app", "status", {}, 35), {"seen": True})
        self.assertEqual(self.codec().read(stream.sent[0], "request", 1), ("status", {"args": {}, "timeout_s": 25}))
        self.assertTrue(all(0 < timeout <= 25 for timeout in stream.timeouts))
        validator.validate_request.assert_called_once_with("app", "status", {})
        validator.validate_result.assert_called_once_with("app", "status", {"seen": True})
        dial.assert_called_once_with(NONCE, "app", 25)

    def test_channel_rejects_replay_role_direction_and_command_substitution(self):
        for bad in (
            self.codec().encode("response", 2, "status", {}),
            self.codec("client").encode("response", 1, "status", {}),
            self.codec(nonce="2" * 32).encode("response", 1, "status", {}),
            self.codec().encode("request", 1, "status", {}),
            self.codec().encode("response", 1, "clock", {}),
        ):
            port, stream, validator, _ = self.port(bad)
            with self.assertRaises(Refused):
                port.call("app", "status", {}, 30)
            self.assertTrue(stream.closed)
            validator.validate_result.assert_not_called()

        frame = self.codec().encode("response", 1, "status", {})
        port, stream, _, dial = self.port(frame)
        port.call("app", "status", {}, 30)
        stream.reply.extend(frame)
        with self.assertRaises(Refused):
            port.call("app", "status", {}, 30)
        with self.assertRaises(Refused):
            port.call("app", "status", {}, 30)
        dial.assert_called_once()

    def test_channel_rejects_bad_mac_invalid_json_oversized_frames_and_late_result(self):
        frame = self.codec().encode("response", 1, "status", {})
        for bad in (frame.replace(b"status", b"broken"), b" " * channel.FRAME_BYTES, b"\xff\n", frame + frame):
            port, stream, _, _ = self.port(bad)
            with self.assertRaises(Refused):
                port.call("app", "status", {}, 30)
            self.assertTrue(stream.closed)
        port, stream, validator, _ = self.port(frame)
        validator.validate_result.side_effect = None
        validator.validate_result.return_value = False
        with self.assertRaises(Refused):
            port.call("app", "status", {}, 30)
        self.assertTrue(stream.closed)
        port, stream, _, dial = self.port(frame, clock=lambda: 35)
        with self.assertRaises(Refused):
            port.call("app", "status", {}, 30)
        dial.assert_not_called()

        class Clock:
            now = 10

            def __call__(self):
                return self.now

        clock = Clock()
        port, stream, validator, _ = self.port(frame, clock=clock)
        validator.validate_result.side_effect = lambda *args: setattr(clock, "now", 31)
        with self.assertRaises(Refused):
            port.call("app", "status", {}, 30)

    def test_connector_dials_only_numeric_pin_and_caps_both_directions(self):
        peer = Mock()
        peer.fileno.return_value = 5
        peer.recv.side_effect = [b"xy", b""]
        peer.send.return_value = 2
        context = Mock()
        context.__enter__ = Mock(return_value=peer)
        context.__exit__ = Mock(return_value=False)
        factory = Mock(return_value=context)
        wait = Mock(side_effect=[([0], [], []), ([], [5], []), ([5], [], []),
                                 ([], [1], []), ([0, 5], [], [])])
        with patch.object(connector.os, "read", side_effect=[b"ab", b""]), \
             patch.object(connector.os, "write", return_value=2) as write, \
             patch.object(connector.os, "set_blocking"), \
             patch.object(socket, "getaddrinfo", side_effect=AssertionError("DNS attempted")):
            count = connector.relay(PINS["app"], socket_factory=factory, wait=wait, clock=lambda: 10,
                                    cap=4, seconds=5)
        self.assertEqual(count, 4)
        self.assertEqual(write.call_args.args[0], 1)
        factory.assert_called_once_with(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP)
        peer.connect.assert_called_once_with((PINS["app"], 443))
        fresh = Mock()
        with self.assertRaises(Refused):
            connector.relay("telegram.invalid", socket_factory=fresh)
        fresh.assert_not_called()

        for wait, incoming in ((lambda *args: ([0], [], []), b"abc"), (lambda *args: ([], [], []), b"")):
            with patch.object(connector.os, "read", return_value=incoming), \
                 patch.object(connector.os, "set_blocking"), self.assertRaises(Refused):
                connector.relay(PINS["app"], socket_factory=factory, wait=wait, clock=lambda: 10, cap=2)


    def test_connector_stream_slots_refuse_excess_and_release_after_exit(self):
        with tempfile.TemporaryDirectory() as root:
            for slot in ("stream-0", "stream-1"):
                (Path(root) / slot).touch(mode=0o600)
            with connector.connector_slot(root, owner=os.getuid()), connector.connector_slot(root, owner=os.getuid()):
                with self.assertRaisesRegex(ValueError, "cap reached"):
                    with connector.connector_slot(root, owner=os.getuid()):
                        self.fail("third stream admitted")
            with connector.connector_slot(root, owner=os.getuid()):
                pass


class FaultAndClock(unittest.TestCase):
    def setUp(self):
        self.now = 50
        self.utc_skew = 0
        self.suspend = 0
        self.item = admitted("fault-unknown")
        self.target = fault.WorkerTarget("9977766", 4, 2, "aabb-2255", 103, 1281)
        self.handoff = fault.Handoff(self.target, "e" * 32, True, True, False)
        self.kill = fault.Kill(self.handoff, True, self.target.database, True, False)
        self.receipt = fault.Recovered(self.target, self.handoff.witness_id, self.target.database, True, True)
        self.adapter = Mock(spec=fault.FaultWire)
        self.adapter.args.side_effect = lambda command, **kwargs: kwargs
        self.adapter.handoff.side_effect = [None, self.handoff]
        self.adapter.kill.side_effect = lambda response: self.kill
        self.adapter.recovered.side_effect = lambda response: self.receipt
        self.adapter.client_witness.return_value = 441
        self.calls = []
        self.clock = fault.Clocks(self.monotonic, self.sample)
        self.port = Mock()
        self.port.call.side_effect = self.call
        self.worker = fault.WorkerFault(self.item, self.port, self.adapter, self.clock,
                                        lambda role, response: response["utc"], pause=self.pause)

    def monotonic(self):
        return self.now

    def sample(self):
        return fault.HostSample(WALL + self.now, self.now, self.now + self.suspend)

    def pause(self, seconds):
        self.now += seconds

    def call(self, role, command, args, deadline):
        self.calls.append((role, command, args))
        if command == "kill-worker":
            self.now += 0.25
        return {"utc": WALL + self.now + self.utc_skew}

    def test_kill_after_exact_handoff_recover_same_db_and_observe_from_verified_kill(self):
        observation = self.worker.kill_worker(self.target)
        self.assertGreater(observation.verified_kill, observation.kill_started)
        self.assertEqual(observation.observe_until, observation.verified_kill + 180)
        self.assertEqual(observation.client_cursor, 441)
        events = [(role, command) for role, command, _ in self.calls]
        self.assertEqual(events, [("app", "clock"), ("client", "clock"), ("client", "fetch"),
                                  ("app", "arm-fault"), ("app", "status"), ("app", "status"),
                                  ("app", "kill-worker"), ("app", "clock"), ("client", "clock")])
        with self.assertRaises(Refused):
            self.worker.recover(observation)
        self.now = observation.observe_until
        done = self.worker.recover(observation)
        self.assertEqual(done, self.now + 180)
        with self.assertRaises(Refused):
            self.worker.finish_observation(lambda *args: True)
        self.now = done
        with self.assertRaises(fault.Inconclusive):
            self.worker.finish_observation(lambda *args: False)
        self.assertFalse(self.worker.complete)

    def test_wrong_lease_or_completed_settlement_never_kills(self):
        self.adapter.handoff.side_effect = [replace(self.handoff, target=replace(self.target, attempt=3))]
        with self.assertRaises(fault.Inconclusive):
            self.worker.kill_worker(self.target)
        self.assertNotIn("kill-worker", [command for _, command, _ in self.calls])
        self.setUp()
        self.adapter.handoff.side_effect = [replace(self.handoff, durable_settlement=True)]
        with self.assertRaises(fault.Inconclusive):
            self.worker.kill_worker(self.target)
        self.assertNotIn("kill-worker", [command for _, command, _ in self.calls])

    def test_unverified_process_death_or_database_replacement_fences_recovery(self):
        self.kill = replace(self.kill, exact_process_gone=False)
        with self.assertRaises(fault.Inconclusive):
            self.worker.kill_worker(self.target)
        self.assertIsNone(self.worker.observation)
        self.setUp()
        observation = self.worker.kill_worker(self.target)
        self.now = observation.observe_until
        self.receipt = replace(self.receipt, database="92888")
        with self.assertRaises(fault.Inconclusive):
            self.worker.recover(observation)
        self.assertIsNone(self.worker.post_until)
        with self.assertRaises(Refused):
            self.worker.recover(observation)

    def test_guest_clock_skew_or_host_suspend_is_inconclusive(self):
        for skew, suspend in ((3, 0), (0, 3)):
            self.setUp()
            self.utc_skew = skew
            self.suspend = suspend
            with self.assertRaises(fault.Inconclusive):
                self.worker.kill_worker(self.target)
            self.assertNotIn("arm-fault", [command for _, command, _ in self.calls])
            self.assertTrue(self.clock.failed)


class AdapterIntegration(unittest.TestCase):
    def test_framed_app_and_client_drive_lookup_preview_and_approval(self):
        from tests import test_uat_isolated_telegram_e2e as base
        from tools.uat.isolated import lunar_fixture
        from tools.uat.isolated.telegram import agent_client, l2r_protocol
        from tools.uat.isolated.vm import app_agent

        clock = base.Clock()
        class ApprovalWorld(base.FakeWorld):
            def click(self, message_id, data, timeout):
                result = super().click(message_id, data, timeout)
                marker = self.db["journal_operation"][-1]
                proposal, = [row for row in self.db["proposal"] if row["id"] == marker["subject"]]
                preview, = [row for row in self.db["ui_call"]
                            if row["proposal"] == proposal["id"] and row["method"] == "sendMessage"]
                receipt = f"preview-v1:{preview['id']}:{preview['chat']}:{preview['message']}"
                marker.update(outcome=proposal["state"], request=str(proposal["request_id"]),
                              revision=str(proposal["revision"]), receipt_sha256=sha256(receipt.encode()).hexdigest())
                return result

        world = ApprovalWorld(clock)
        clocks = fault.Clocks(lambda: clock.mono, sample=lambda: fault.HostSample(clock.wall, clock.mono, clock.mono))

        class Reader:
            def read(self, statement, deadline):
                self_test.assertEqual(statement, "snapshot")
                return world.snapshot()

            def status(self, deadline):
                return {"app": "running", "worker": "running", "cursor": world.cursor, **world.facts()}

        self_test = self
        handlers = {
            "app": app_agent.AppAgent(reader=Reader(), worker=None, wall=lambda: clock.wall, monotonic=clocks.monotonic),
            "client": agent_client.ClientAgent(world, bot_username=base.PINS.bot_username,
                                               wall=lambda: clock.wall, monotonic=clocks.monotonic),
        }
        dispatched = []
        dispatchers = {role: channel.GuestDispatcher(
            channel.Frames(channel.role_key(CHANNEL_KEY, NONCE, role), NONCE, role), handler
        ) for role, handler in handlers.items()}

        class Loopback(FakeStream):
            def __init__(self, role):
                super().__init__(b"")
                self.role = role

            def sendall(self, frame):
                dispatched.append(self.role)
                self.reply.extend(dispatchers[self.role].exchange(frame))

        port = channel.GuestPort(nonce=NONCE, key=CHANNEL_KEY, dial=lambda nonce, role, timeout: Loopback(role),
                                 validator=l2r_protocol.ChannelValidator(), deadline=5000,
                                 monotonic=clocks.monotonic)
        record = grant()["binding"]
        record["identities"] = {"bot_id": base.PINS.bot_id, "test_user_id": base.PINS.user_id}
        item = Mock(binding=record, nonce=NONCE, selector="a" * 64)
        ops = Mock()
        ops.application_stack.return_value = base.FakeStack()
        ops.deny_pins.return_value = base.DENY
        ops.stop_path.return_value = base.tmpdir(self) / "STOP"
        ops.sleep = clock.sleep
        built = {case["id"]: case for case in base.MINI["cases"]}
        manifest = {**base.MINI, "cases": [built["M-BIND"], built["M-APPROVE"]],
                    "runs": {"main": ["M-BIND", "M-APPROVE"]}}
        with patch.object(lunar_fixture, "expected_inputs",
                          return_value={"expected_first_dates": {}}):
            summary = vmhost.drive(ops, port, item, manifest, clocks, 5000)
        self.assertEqual([row["state"] for row in summary["results"]], ["FAKE-PASS"] * 2, summary["results"])
        self.assertEqual(summary["updates"], [500, 501, 502])
        self.assertEqual(len(world.db["journal_operation"]), 1)
        self.assertEqual(summary["results"][1]["steps"][1]["edits"], ["receipt-confirmed"])
        self.assertEqual(set(dispatched), {"app", "client"})
        self.assertEqual(summary["binding"]["approval_digest"], item.selector)


class AppEvidenceTests(unittest.TestCase):
    def test_snapshot_requires_separate_sql_identity_and_authenticated_tip(self):
        from contextlib import nullcontext
        from tools.uat.isolated.vm import app_evidence
        from tests import test_uat_isolated_telegram_e2e as base

        sql = Mock(autocommit=True)
        sql.info = Mock(user="evidence_observer", host="/run/l2r-pg", dbname="dincharya_personal_candidate")
        sql.transaction.return_value = nullcontext()
        snapshot = base.empty_snapshot()
        sql.execute.return_value.fetchone.side_effect = [("123", "evidence_observer", "on"), (snapshot,)]
        custody = Mock(return_value=nullcontext(("journal", b"synthetic key", {"sequence": 1})))
        reader = app_evidence.AppEvidence(sql, database_id="123", login="evidence_observer",
                                          socket_dir="/run/l2r-pg", custody=custody, transport_facts=Mock(),
                                          monotonic=lambda: 1)
        checked = Mock(history_status="trusted_tip_match", records=[])
        with patch.object(app_evidence.AuthorityJournal, "read", return_value=checked):
            self.assertEqual(reader.read("snapshot", 10), snapshot)
        self.assertIn("REPEATABLE READ READ ONLY", sql.execute.call_args_list[0].args[0])
        self.assertEqual(sql.execute.call_args.args[0], app_evidence.READS["snapshot"])
        snapshot["journal_operation"] = [{"operation": "synthetic", "intent_sha256": "0" * 64}]
        with self.assertRaisesRegex(Refused, "different journal intent"):
            app_evidence.check_journal(snapshot, checked)
        checked.history_status = "authenticated_local"
        with self.assertRaisesRegex(Refused, "independent exact tip"):
            app_evidence.check_journal(snapshot, checked)


    def test_file_journal_commit_must_match_the_independent_sql_marker(self):
        from dincharya.authority_journal import AuthorityJournal, TrustedHeadError, record_bytes
        from tests import test_uat_isolated_telegram_e2e as base
        from tools.uat.isolated.vm import app_evidence

        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "journal"
            with AuthorityJournal.create(path, CHANNEL_KEY) as journal:
                intent = journal.begin("approval_consumption",
                                       {"proposal_id": "55555555-5555-4555-8555-555555555555",
                                        "revision": 1, "decision": "accept"},
                                       {"request_id": 500, "receipt_sha256": "1" * 64})
                pending_tip = journal.head
                journal.finish(intent["operation_id"], "commit")
                committed_tip = journal.head
            snapshot = base.empty_snapshot()
            snapshot["journal_operation"] = [{"operation": intent["operation_id"], "event": intent["event"],
                                               "intent_sha256": sha256(record_bytes(intent)).hexdigest()}]
            check = AuthorityJournal.read(path, CHANNEL_KEY, trusted_head=committed_tip)
            app_evidence.check_journal(snapshot, check)
            with self.assertRaises(TrustedHeadError):
                AuthorityJournal.read(path, CHANNEL_KEY, trusted_head=pending_tip)
            snapshot["journal_operation"][0]["intent_sha256"] = "0" * 64
            with self.assertRaisesRegex(Refused, "different journal intent"):
                app_evidence.check_journal(snapshot, check)


if __name__ == "__main__":
    unittest.main()
