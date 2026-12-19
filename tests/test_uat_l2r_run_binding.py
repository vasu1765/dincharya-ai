"""Per-run channel binding delivery (TEST-INFRA-COMPLETION-02 Track C integration).

The C1 hand-back found no reviewed path for the nonce and HMAC channel key to
reach a guest. The binding (role, nonce, role-derived key) is written by the
host to a private file and delivered by QEMU fw_cfg as a systemd credential.
It never appears on argv, in the environment or on the Telegram credential disk.
Offline only: no QEMU, systemd or guest is started.
"""
import io
import json
import os
from pathlib import Path
import tempfile
import unittest

from tools.uat.isolated.vm import ROLES, Refused, admission, canonical, channel, guest_main, plan, provision
from tests import test_uat_l2r_vm as vmtests
from tests.test_uat_l2r_vm import NONCE, PINS, WALL, admitted, grant

RUN_MASTER = bytes(range(32))


class Handler:
    def handle(self, command, args, *, timeout):
        return {"wall": 1.0, "mono": 2.0}


class RunBinding(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def credential(self, role, data=None, mode=0o400):
        directory = self.root / ("creds-" + role)
        directory.mkdir(exist_ok=True)
        path = directory / plan.RUN_BINDING
        if path.exists():
            path.chmod(0o600)
            path.unlink()
        path.write_bytes(data if data is not None else guest_main.binding_document(role, NONCE, RUN_MASTER))
        path.chmod(mode)
        return str(directory)

    def test_each_guest_receives_only_its_role_derived_key(self):
        documents = {role: json.loads(guest_main.binding_document(role, NONCE, RUN_MASTER)) for role in ROLES}
        for role, value in documents.items():
            self.assertEqual(set(value), guest_main.BINDING_FIELDS)
            self.assertEqual(bytes.fromhex(value["key"]), channel.role_key(RUN_MASTER, NONCE, role))
            self.assertNotEqual(bytes.fromhex(value["key"]), RUN_MASTER)
            self.assertNotIn(RUN_MASTER.hex(), json.dumps(value))
        self.assertNotEqual(documents["app"]["key"], documents["client"]["key"])

    def test_host_file_is_exclusive_and_private(self):
        path = self.root / "binding.json"
        guest_main.write_binding(path, "app", NONCE, RUN_MASTER)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        with self.assertRaises(FileExistsError):
            guest_main.write_binding(path, "app", NONCE, RUN_MASTER)
        link = self.root / "link.json"
        link.symlink_to(self.root / "elsewhere")
        with self.assertRaises(OSError):
            guest_main.write_binding(link, "app", NONCE, RUN_MASTER)
        self.assertFalse((self.root / "elsewhere").exists())

    def test_guest_loads_and_serves_with_delivered_key_only(self):
        nonce, key = guest_main.load_binding(self.credential("app"), "app")
        self.assertEqual(nonce, NONCE)
        host = channel.Frames(channel.role_key(RUN_MASTER, NONCE, "app"), NONCE, "app")
        request = host.encode("request", 1, "clock", {"args": {}, "timeout_s": 5})
        sink = io.BytesIO()
        self.assertEqual(guest_main.serve_bound("app", nonce, key, Handler(), io.BytesIO(request), sink), 1)
        reply = host.read(sink.getvalue(), "response", 1, "clock")
        self.assertTrue(reply)
        # A frame keyed for the other role is refused and fences the stream.
        other = channel.Frames(channel.role_key(RUN_MASTER, NONCE, "client"), NONCE, "app")
        forged = other.encode("request", 1, "clock", {"args": {}, "timeout_s": 5})
        self.assertEqual(guest_main.serve_bound("app", nonce, key, Handler(), io.BytesIO(forged), io.BytesIO()), 0)

    def test_malformed_or_exposed_binding_refused(self):
        good = json.loads(guest_main.binding_document("app", NONCE, RUN_MASTER))
        cases = [json.dumps(dict(good, role="client")).encode(), json.dumps(dict(good, extra=1)).encode(),
                 json.dumps(dict(good, version=2)).encode(), json.dumps(dict(good, key="00")).encode(),
                 json.dumps(dict(good, nonce="x" * 32)).encode(), b"\xff", b"{" + b" " * 600 + b"}"]
        for data in cases:
            with self.subTest(data=data[:40]), self.assertRaises(Refused):
                guest_main.load_binding(self.credential("app", data), "app")
        with self.assertRaises(Refused):
            guest_main.load_binding(self.credential("app", mode=0o440), "app")
        directory = self.root / "symlinked"
        directory.mkdir()
        (directory / plan.RUN_BINDING).symlink_to(Path(self.credential("app")) / plan.RUN_BINDING)
        with self.assertRaises(Refused):
            guest_main.load_binding(str(directory), "app")
        for directory in ("", "relative"):
            with self.subTest(directory=directory), self.assertRaises(Refused):
                guest_main.load_binding(directory, "app")

    def test_main_fails_closed_without_binding_or_native_handler(self):
        self.assertEqual(guest_main.main([]), 64)
        self.assertEqual(guest_main.main(["serve", "--role", "other"]), 64)
        self.assertEqual(guest_main.main(["serve", "--role", "app"], environ={}), 65)
        self.assertEqual(guest_main.main(["serve", "--role", "app"],
                                         environ={"CREDENTIALS_DIRECTORY": self.credential("client")}), 65)
        self.assertEqual(guest_main.main(["serve", "--role", "app"],
                                         environ={"CREDENTIALS_DIRECTORY": self.credential("app")}), 69)

    def test_qemu_and_units_deliver_by_file_never_argv(self):
        item = admitted()
        for role in ROLES:
            argv = plan.qemu_argv(role, nonce=item.nonce, bundle=item.binding["bundle"], pin=PINS[role])
            index = argv.index("-fw_cfg")
            self.assertEqual(argv[index + 1], f"name={plan.FW_CFG_BINDING},"
                                              f"file={plan.runtime_path(item.nonce, role)}/{plan.BINDING_FILE}")
            self.assertEqual(argv.count("-fw_cfg"), 1)
            self.assertFalse(any("string=" in arg for arg in argv))
            provision.assert_host_clean({}, argv)
            self.assertNotIn(RUN_MASTER.hex(), " ".join(argv))
        self.assertTrue(plan.FW_CFG_BINDING.startswith("opt/io.systemd.credentials/"))
        steps = provision.zeroization_plan(NONCE)["app"]
        self.assertLess(steps.index("overwrite-zero-run-binding"), steps.index("unlink-run-binding"))
        self.assertLess(steps.index("verify-qemu-and-connector-exit"), steps.index("overwrite-zero-run-binding"))


class StartupGate(unittest.TestCase):
    """Interrupted-run residue blocks admission before the one-shot owner record is consumed."""

    setUp = vmtests.OwnerStorage.setUp
    locked = vmtests.OwnerStorage.locked
    pending = vmtests.OwnerStorage.pending

    def runtime(self):
        runtime = self.path / "runtime"
        runtime.mkdir(mode=0o700, exist_ok=True)
        fd = os.open(runtime, admission._DIR)
        self.addCleanup(os.close, fd)
        return runtime, fd

    def test_orphan_runtime_blocks_admission_and_keeps_record(self):
        raw = canonical(grant())
        selector, pending = self.pending(raw)
        runtime, fd = self.runtime()
        (runtime / ("e" * 32)).mkdir(mode=0o700)
        with self.locked() as store, self.assertRaises(Refused):
            admission.admit(store, fd, selector, grant()["binding"], "9" * 32, wall=lambda: WALL, monotonic=lambda: 10,
                            artifacts=lambda binding: None, nonce_factory=lambda: NONCE)
        self.assertTrue(pending.exists())

    def test_clean_runtime_admits_once(self):
        raw = canonical(grant())
        selector, pending = self.pending(raw)
        _, fd = self.runtime()
        with self.locked() as store:
            item = admission.admit(store, fd, selector, grant()["binding"], "9" * 32,
                                   wall=lambda: WALL, monotonic=lambda: 10,
                                   artifacts=lambda binding: None, nonce_factory=lambda: NONCE)
        self.assertEqual(item.nonce, NONCE)
        self.assertFalse(pending.exists())


if __name__ == "__main__":
    unittest.main()
