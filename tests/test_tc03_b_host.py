"""TC03-B (G-1 credential-removal contract corrections): host-side regression tests.

Each test uses real temporary files, a real run tree, real os.stat and real directory permissions; `execute` is the same
injected qemu-img/findmnt/systemctl stand-in the existing witness tests use. Nothing here starts QEMU, systemd, Docker,
PostgreSQL or Telegram. `vmhost.main` stays fenced (65) and `e2e.cleanup_ok` is untouched.
"""
import os
import stat
import sys
import unittest
from unittest.mock import patch

from tests import test_uat_l2r_native_adapter as native
from tests import test_uat_l2r_supervisor as sup
from tests.test_uat_l2r_vm import NONCE, PINS
from tools.uat.isolated.telegram import vm_native
from tools.uat.isolated.vm import ROLES, Refused, cleanup, host_witness, plan


class HostCase(sup.Witnesses):
    """The shared real-run-tree fixture of the existing witness tests (their own test methods are not re-run here)."""

    def setUp(self):
        super().setUp()
        (self.path / "proc" / "swaps").unlink(missing_ok=True)            # the base fixture models a hardened host; start from "unproven"

    def observe(self):
        """The legacy observation: planned argv only, no launched argv, no units (what 70ec901's tests used)."""
        return host_witness.observe(nonce=NONCE, bundle=self.bundle, execute=self.execute, policy=self.policy,
                                    qemu_argv=self.argvs)

    def swaps(self, text="Filename\t\t\t\tType\t\tSize\t\tUsed\t\tPriority\n"):
        (self.path / "proc" / "swaps").write_text(text)

    def real_wipes(self, names=None):
        """Wipe records made by the real `cleanup.zeroize` on copies of every credential medium before removal."""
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


for _name in [n for n in dir(sup.Witnesses) if n.startswith("test_")]:
    setattr(HostCase, _name, None)          # inherited tests belong to test_uat_l2r_supervisor


class G101AbsenceIsNotAWipeRecord(HostCase):
    """G1-01: absence before observation was accepted as successful zeroization without any wipe record."""

    def test_media_absent_before_observation_are_not_proven_zeroized(self):
        for role in ROLES:
            (self.path / "runtime" / NONCE / role / "credential.raw").unlink()
            (self.control(role) / "binding.json").unlink()
            (self.control(role) / "launch.json").unlink()
        record = self.collect(self.clean(), zeroized=["app", "client"], binding_zeroized={"app": True, "client": True})
        self.assertEqual(self.states(record)["credential_media"], "uncertain")

    def test_boolean_claims_without_a_record_are_not_evidence_even_when_files_existed(self):
        observed = self.observe()
        self.remove_tree()
        record = self.collect(observed, zeroized=["app", "client"], binding_zeroized={"app": True, "client": True})
        self.assertEqual(self.states(record)["credential_media"], "uncertain")

    def test_real_wipe_records_make_every_medium_removed_and_forged_ones_do_not(self):
        wipes = self.real_wipes()
        self.assertEqual(len(wipes), 6)
        observed = self.observe()
        self.remove_tree()
        record = self.collect(observed, wipes=wipes)
        self.assertEqual(self.states(record)["credential_media"], "removed", record["witnesses"]["credential_media"])
        entry = record["witnesses"]["credential_media"]["facts"]["roles"]["app"]["credential.raw"]
        self.assertEqual(entry["wipe_size"], 16)
        for label, damage in {"digest": lambda r: r.update(readback_sha256="0" * 64),
                              "size": lambda r: r.update(size=r["size"] + 1),
                              "inode": lambda r: r.update(inode=[1, 2]),
                              "name": lambda r: r.update(name="x"),
                              "extra": lambda r: r.update(extra=1)}.items():
            with self.subTest(label):
                forged = {key: dict(value) for key, value in wipes.items()}
                damage(forged["app/credential.raw"])
                self.assertEqual(self.states(self.collect(observed, wipes=forged))["credential_media"], "uncertain")
        missing = dict(wipes)
        del missing["client/launch.json"]
        self.assertEqual(self.states(self.collect(observed, wipes=missing))["credential_media"], "uncertain")

    def test_a_medium_with_no_bytes_cannot_be_zeroized_vacuously(self):
        empty = self.path / "runtime" / NONCE / "app" / "empty.bin"
        empty.write_bytes(b"")
        fd = os.open(empty.parent, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, fd)
        with self.assertRaises(Refused):
            cleanup.zeroize(fd, "empty.bin")


class G102ProcessEvidence(HostCase):
    """G1-02: unreadable cgroup subtree, wrong-invocation readback and interpreter-backed processes."""

    def test_an_unreadable_cgroup_subtree_is_unverified_not_empty(self):
        if os.geteuid() == 0:
            self.skipTest("directory permissions do not bind root")
        observed = self.clean()
        group = self.path / "cgroup" / "system.slice" / self.ids["app"][0]
        hidden = group / "child"
        hidden.mkdir(parents=True)
        (hidden / "cgroup.procs").write_text("4242\n")
        hidden.chmod(0)
        self.addCleanup(hidden.chmod, 0o700)
        record = self.collect(observed)
        self.assertEqual(self.states(record)["processes"], "uncertain")

    def test_a_stop_readback_for_another_invocation_does_not_prove_this_role_stopped(self):
        observed = self.clean()
        wrong = sup.stopped(self.ids)
        wrong["app"] = dict(wrong["app"], invocation="f" * 32)
        self.assertEqual(self.states(self.collect(observed, readback=wrong))["processes"], "uncertain")
        leaky = sup.stopped(self.ids)
        leaky["client"] = dict(leaky["client"], media_handles=[77])
        self.assertEqual(self.states(self.collect(observed, readback=leaky))["processes"], "uncertain")

    def test_an_interpreter_backed_connector_is_classified_by_its_script_path_not_argv0(self):
        observed = self.clean()
        proc = self.path / "proc" / "4101"
        (proc / "fd").mkdir(parents=True)
        (proc / "cmdline").write_bytes(b"\0".join([sys.executable.encode(), plan.CONNECTOR.encode(), NONCE.encode()]) + b"\0")
        record = self.collect(observed)
        self.assertEqual(record["witnesses"]["processes"]["facts"]["connector_pids"], [4101])
        (proc / "cmdline").write_bytes(b"\0".join([b"/usr/bin/python3", plan.LAUNCHER.encode(), NONCE.encode()]) + b"\0")
        record = self.collect(observed)
        self.assertEqual(record["witnesses"]["processes"]["facts"]["supervisor_pids"], [4101])
        self.assertEqual(self.states(record)["processes"], "uncertain")


class G103SnapshotsFromTheLaunchedArgv(HostCase):
    """G1-03: snapshot freedom was derived from the coordinator's own planned argv, not from what ran."""

    def test_planned_argv_alone_is_not_evidence(self):
        record = self.collect(self.clean())              # `observe` here passes only the planned argv
        self.assertEqual(self.states(record)["snapshots"], "uncertain")

    def test_the_argv_actually_launched_must_equal_the_plan_and_be_snapshot_free(self):
        launched = {role: list(argv) for role, argv in self.argvs.items()}
        self.swaps()
        observed = host_witness.observe(nonce=NONCE, bundle=self.bundle, execute=self.execute, policy=self.policy,
                                        qemu_argv=self.argvs, launched_argv=launched)
        self.remove_tree()
        self.assertEqual(self.states(self.collect(observed))["snapshots"], "removed")
        launched["app"] = [*launched["app"], "-snapshot"]
        observed = host_witness.observe(nonce=NONCE, bundle=self.bundle, execute=self.execute, policy=self.policy,
                                        qemu_argv=self.argvs, launched_argv=launched)
        self.assertEqual(self.states(self.collect(observed))["snapshots"], "uncertain")
        launched["app"] = list(self.argvs["app"])
        launched["client"] = launched["client"][:-1]
        observed = host_witness.observe(nonce=NONCE, bundle=self.bundle, execute=self.execute, policy=self.policy,
                                        qemu_argv=self.argvs, launched_argv=launched)
        self.assertEqual(self.states(self.collect(observed))["snapshots"], "uncertain")


class G104StorageBoundary(HostCase):
    """G1-04: tmpfs without swap evidence, name-based crash scan and an unproven private tmp."""

    def test_a_tmpfs_run_tree_without_swap_evidence_is_not_memory_confined(self):
        observed = self.clean()
        self.assertEqual(self.states(self.collect(observed))["persistent_copies"], "uncertain")   # no swap readback at all
        self.setUp()
        self.swaps("Filename Type Size Used Priority\n/dev/sda2 partition 100 0 -2\n")           # swap is active
        self.assertEqual(self.states(self.collect(self.clean()))["persistent_copies"], "uncertain")

    def test_swap_off_or_a_noswap_mount_makes_the_tree_memory_confined(self):
        self.swaps()
        observed = self.clean()
        record = self.collect(observed)
        self.assertEqual(self.states(record)["persistent_copies"], "removed", record["witnesses"]["persistent_copies"])
        self.assertTrue(record["witnesses"]["persistent_copies"]["facts"]["swap_off"])

    def test_a_crash_artefact_is_a_new_entry_not_a_name_pattern(self):
        self.swaps()
        crash = self.path / "crash"
        crash.mkdir()
        (crash / "preexisting.dump").write_bytes(b"")
        observed = self.clean()
        self.assertEqual(self.states(self.collect(observed))["persistent_copies"], "removed")
        (crash / "renamed-copy.bin").write_bytes(b"invented")        # NOT named core*/qemu*/nonce: still a new entry
        self.assertEqual(self.states(self.collect(observed))["persistent_copies"], "uncertain")

    def test_a_credential_named_file_under_an_owned_root_is_no_longer_the_test(self):
        self.swaps()
        observed = self.clean()
        (self.path / "pending" / "credential.raw").write_bytes(b"copy")     # a name scan would flag this; identity does not
        record = self.collect(observed)
        self.assertEqual(self.states(record)["persistent_copies"], "removed")

    def test_private_tmp_confinement_must_be_read_back_from_the_units(self):
        self.swaps()
        observed = self.clean()
        self.assertEqual(self.states(self.collect(observed))["temp_storage"], "uncertain")
        real = self.execute

        def show(argv):
            return "PrivateTmp=yes\n" if argv[:2] == ["systemctl", "show"] else real(argv)

        self.execute = show
        self.setUp()
        self.execute = show
        observed = host_witness.observe(nonce=NONCE, bundle=self.bundle, execute=show, policy=self.policy,
                                        qemu_argv=self.argvs, units=self.item.invocations(self.ids))
        self.remove_tree()
        self.assertEqual(self.states(self.collect(observed))["temp_storage"], "removed")


class G105RecoveryClosureOrder(native.Base):
    """G1-05: the durable recovery fence closed before the combined host + guest witness was evaluated."""

    def stopped_run(self, store, found):
        recovery = sup.cleanup.Recovery.begin(store, self.item)
        recovery.record_units(self.item.invocations(found))
        readback = self.nops.stop(self.item.invocations(found), self.item.deadline)
        self.nops.collect_evidence(self.media, self.item, self.item.deadline)
        return recovery, readback

    def test_no_guest_evidence_leaves_the_fence_open_and_the_record_uncertain(self):
        self.nops, found = self.up()
        self.guest.close()
        with self.locked() as store:
            recovery, readback = self.stopped_run(store, found)
            record = self.nops.cleanup_record(recovery, self.media, readback, run="main")
            self.assertEqual(record["credential_removal"]["status"], "uncertain")
            self.assertEqual(record["status"], "uncertain", record)
            self.assertFalse(record["recovery_closed"])
            self.assertIn("credential removal evidence incomplete", record["reasons"])
            with self.assertRaises(Refused):
                cleanup.require_clear(store)
            names = os.listdir(self.path / "recovery")
            self.assertFalse([n for n in names if n.endswith(".closed")], names)

    def test_the_gate_runs_after_removal_and_before_the_closing_record(self):
        self.nops, found = self.up()
        self.guest.close()
        seen = []
        with self.locked() as store:
            recovery, readback = self.stopped_run(store, found)

            def gate():
                seen.append((self.media.residue(), [n for n in os.listdir(self.path / "recovery") if n.endswith(".closed")]))
                return False

            with self.assertRaises(Refused):
                recovery.finish(readback, self.media, gate)
            self.assertEqual(seen, [([], [])])           # media gone, nothing closed yet
            self.assertFalse([n for n in os.listdir(self.path / "recovery") if n.endswith(".closed")])

    def test_a_gate_that_raises_or_answers_anything_but_true_keeps_the_fence_open(self):
        for answer in (None, 1, "yes", RuntimeError("boom")):
            with self.subTest(answer=answer):
                self.setUp()
                self.nops, found = self.up()
                self.guest.close()
                with self.locked() as store:
                    recovery, readback = self.stopped_run(store, found)

                    def gate(answer=answer):
                        if isinstance(answer, Exception):
                            raise answer
                        return answer

                    with self.assertRaises(Refused):
                        recovery.finish(readback, self.media, gate)
                    self.assertFalse([n for n in os.listdir(self.path / "recovery") if n.endswith(".closed")])

    def test_a_true_gate_closes_the_fence(self):
        self.nops, found = self.up()
        self.guest.close()
        with self.locked() as store:
            recovery, readback = self.stopped_run(store, found)
            recovery.finish(readback, self.media, lambda: True)
            cleanup.require_clear(store)


class G106Scrub(native.Base):
    def test_scrub_keeps_a_wipe_record_and_the_launched_argv_per_role(self):
        ops, found = self.up()
        self.guest.close()
        ops.stop(self.item.invocations(found), self.item.deadline)
        self.assertEqual(set(ops.wipe_records), {f"{r}/{n}" for r in ROLES for n in ("binding.json", "launch.json")})
        for key, record in ops.wipe_records.items():
            self.assertEqual(record["name"], key.split("/")[1])
            self.assertEqual(record["readback_sha256"], record["zero_sha256"])
            self.assertGreater(record["size"], 0)


if __name__ == "__main__":
    unittest.main()
