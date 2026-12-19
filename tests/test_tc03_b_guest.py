"""TC03-B: guest-side G-1 regression tests and the credential_removal join.

Real temporary files and directories, real os.stat, real /proc entries of harmless child processes started by the test
(exposed through a proc-root directory of symlinks to /proc/<pid>), and real mountinfo parsing of a file the test writes.
No network, systemd, QEMU or credential is used; every credential-shaped value below is invented.
"""
import hashlib
import inspect
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from tests.test_uat_l2r_host_complete import good_guests, good_host
from tools.uat.isolated.vm import botapi_forwarder, credential_removal, guest_guard, guest_witness
from tools.uat.isolated.vm.custody import FIELDS
from tools.uat.isolated.vm.guest_witness import GuardedTeardown, GuestTeardown

INVENTED = b"invented-material-not-a-real-credential"


class Tmp(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path.cwd(), prefix=".tc03b-")
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        for name in ("stage", "tmp", "persist", "proc", "sys/kernel", "sys/fs"):
            (self.path / name).mkdir(parents=True)
        (self.path / "sys/kernel/core_pattern").write_text("|/bin/false\n")
        (self.path / "sys/fs/suid_dumpable").write_text("0\n")
        (self.path / "swaps").write_text("Filename\tType\tSize\tUsed\tPriority\n")

    def mounts(self, memory=(), read_only=(), root_options="rw"):
        """A real mountinfo file: `/` on ext4 and each given directory as tmpfs (or a read-only bind)."""
        rows = [f"1 0 8:1 / / {root_options} - ext4 /dev/sda1 rw"]
        for index, directory in enumerate(memory):
            rows.append(f"{10 + index} 1 0:{20 + index} / {directory} rw - tmpfs tmpfs rw")
        for index, directory in enumerate(read_only):
            rows.append(f"{40 + index} 1 8:1 /x {directory} ro - ext4 /dev/sda1 ro")
        (self.path / "mountinfo").write_text("\n".join(rows) + "\n")
        return self.path / "mountinfo"

    def stage(self, role, data=INVENTED):
        for name, _ in FIELDS[role]:
            (self.path / "stage" / name).write_bytes(data)
            os.chmod(self.path / "stage" / name, 0o400)

    def teardown(self, stop=lambda: True, **kwargs):
        options = dict(stage_dir=self.path / "stage", stop=stop, proc_root=self.path / "proc", sys_root=self.path / "sys",
                       tmpfs_roots=(str(self.path / "tmp"),), persistent_roots=(str(self.path / "persist"),),
                       getrlimit=lambda which: (0, 0), self_pid=-1, swaps=self.path / "swaps")
        options.update(kwargs)
        accepted = inspect.signature(GuestTeardown).parameters      # lets the same tests run against the 70ec901 baseline
        return GuestTeardown(**{key: value for key, value in options.items() if key in accepted})


class G107RenamedCopiesAndStorageProof(Tmp):
    def test_the_reviewed_counterexample_renamed_copy_is_not_removed(self):
        """Independent review: `renamed-copy.bin` with invented credential material produced {removed, scanned 2}."""
        (self.path / "tmp" / "renamed-copy.bin").write_bytes(INVENTED)
        item = self.teardown().temporary_storage()
        self.assertEqual(item["state"], "uncertain", item)

    def test_a_memory_backed_empty_root_with_swap_off_is_removed_with_positive_scan(self):
        mounts = self.mounts(memory=(self.path / "tmp", self.path / "stage"), read_only=(self.path / "persist",))
        item = self.teardown(mountinfo=mounts).temporary_storage()
        self.assertEqual(item["state"], "removed", item)
        self.assertGreaterEqual(item["scanned"], 2)

    def test_the_renamed_copy_is_unexplained_even_on_a_memory_file_system(self):
        mounts = self.mounts(memory=(self.path / "tmp", self.path / "stage"))
        (self.path / "tmp" / "renamed-copy.bin").write_bytes(INVENTED)
        self.assertEqual(self.teardown(mountinfo=mounts).temporary_storage()["state"], "uncertain")

    def test_a_root_that_is_not_memory_backed_or_with_active_swap_is_uncertain(self):
        mounts = self.mounts(memory=(self.path / "stage",))                # /tmp root is ordinary storage
        self.assertEqual(self.teardown(mountinfo=mounts).temporary_storage()["state"], "uncertain")
        mounts = self.mounts(memory=(self.path / "tmp", self.path / "stage"))
        (self.path / "swaps").write_text("Filename\tType\tSize\tUsed\tPriority\n/dev/vda2\tpartition\t100\t0\t-2\n")
        self.assertEqual(self.teardown(mountinfo=mounts).temporary_storage()["state"], "uncertain")
        (self.path / "swaps").unlink()
        self.assertEqual(self.teardown(mountinfo=mounts).temporary_storage()["state"], "uncertain")
        self.assertEqual(self.teardown(mountinfo=self.path / "missing").temporary_storage(),
                         {"state": "uncertain", "scanned": 0})

    def test_a_session_file_with_any_name_in_a_writable_root_is_unexplained(self):
        for name in ("renamed-session.bin", "x.session", "notes.txt"):
            with self.subTest(name=name):
                target = self.path / "tmp" / name
                target.write_bytes(INVENTED)
                mounts = self.mounts(memory=(self.path / "tmp",), read_only=(self.path / "persist",))
                self.assertEqual(self.teardown(mountinfo=mounts).session_persistence()["state"], "uncertain")
                target.unlink()
        mounts = self.mounts(memory=(self.path / "tmp",), read_only=(self.path / "persist",))
        self.assertEqual(self.teardown(mountinfo=mounts).session_persistence()["state"], "removed")

    def test_persistent_copies_need_read_only_or_memory_roots_not_a_name_scan(self):
        (self.path / "persist" / "renamed.bin").write_bytes(INVENTED)
        mounts = self.mounts(read_only=(self.path / "persist",), root_options="ro")
        self.assertEqual(self.teardown(mountinfo=mounts).persistent_copies()["state"], "uncertain")  # content on the root
        (self.path / "persist" / "renamed.bin").unlink()
        self.assertEqual(self.teardown(mountinfo=mounts).persistent_copies()["state"], "removed")
        writable = self.mounts()                       # ordinary writable root file system and persistent root
        self.assertEqual(self.teardown(mountinfo=writable).persistent_copies()["state"], "uncertain")


class G108WipeRecords(Tmp):
    def test_an_absent_staged_field_is_not_a_removal(self):
        item = self.teardown().credential_files("client")        # nothing staged: absence alone
        self.assertEqual(item["state"], "uncertain")

    def test_every_field_gets_a_verified_zero_readback_record(self):
        self.stage("client")
        teardown = self.teardown()
        item = teardown.credential_files("client")
        self.assertEqual(item, {"state": "removed", "scanned": 2})
        self.assertEqual([r["name"] for r in teardown.wipes], [n for n, _ in FIELDS["client"]])
        for record in teardown.wipes:
            self.assertEqual(record["size"], len(INVENTED))
            self.assertEqual(record["readback_sha256"], hashlib.sha256(b"\0" * len(INVENTED)).hexdigest())
            self.assertTrue(guest_witness.valid_wipe(record, record["name"]))
        self.assertEqual(os.listdir(self.path / "stage"), [])

    def test_an_extra_copy_in_the_stage_directory_keeps_the_item_uncertain(self):
        self.stage("app")
        (self.path / "stage" / "renamed-copy.bin").write_bytes(INVENTED)
        self.assertEqual(self.teardown().credential_files("app")["state"], "uncertain")

    def test_forged_or_missing_wipe_records_from_the_guard_are_not_accepted(self):
        good = {"name": "bot-token", "size": 10, "readback_sha256": hashlib.sha256(b"\0" * 10).hexdigest()}
        self.assertTrue(guest_witness.valid_wipe(good, "bot-token"))
        for bad in (dict(good, size=11), dict(good, readback_sha256="0" * 64), dict(good, name="x"), dict(good, size=0),
                    {**good, "extra": 1}, None):
            self.assertFalse(guest_witness.valid_wipe(bad, "bot-token"))

        class Guard:
            def __init__(self, wipes):
                self.wipes = wipes

            def call(self, command):
                item = {"state": "removed", "scanned": 1}
                if command == "unstage":
                    return {"credential_files": item, "wipes": self.wipes}
                return {"items": {name: dict(item) for name in guest_witness.TEARDOWN_ITEMS}}

        proven = GuardedTeardown(Guard([good]), lambda: True).run("app")["items"]["credential_files"]
        self.assertEqual(proven, {"state": "removed", "scanned": 1})
        for wipes in (None, [], [dict(good, readback_sha256="0" * 64)]):
            item = GuardedTeardown(Guard(wipes), lambda: True).run("app")["items"]["credential_files"]
            self.assertEqual(item, {"state": "uncertain", "scanned": 0})


class G109ProcessEvidence(Tmp):
    def proc_view(self, *pids):
        for pid in pids:
            os.symlink(f"/proc/{pid}", self.path / "proc" / str(pid))

    def child(self, hold=None):
        code = "import sys,time\nf=open(sys.argv[1],'rb') if len(sys.argv)>1 else None\nprint('up',flush=True)\ntime.sleep(60)"
        child = subprocess.Popen([sys.executable, "-c", code, *([str(hold)] if hold else [])], stdout=subprocess.PIPE)
        self.addCleanup(child.wait)
        self.addCleanup(child.kill)
        self.addCleanup(child.stdout.close)
        child.stdout.readline()
        return child

    def test_a_real_process_holding_a_staged_file_is_uncertain_and_a_bystander_is_not(self):
        self.stage("app")
        staged = self.path / "stage" / "bot-token"
        holder = self.child(hold=staged)
        self.proc_view(holder.pid)
        self.assertEqual(self.teardown().processes()["state"], "uncertain")
        holder.kill()
        holder.wait()
        os.unlink(self.path / "proc" / str(holder.pid))
        bystander = self.child()
        self.proc_view(bystander.pid)
        item = self.teardown().processes()
        self.assertEqual(item["state"], "removed", item)

    def test_a_live_consumer_uid_process_is_uncertain_and_the_forwarder_uid_is_a_consumer(self):
        child = self.child()
        self.proc_view(child.pid)
        self.assertEqual(self.teardown(consumer_uids=(os.getuid(),)).processes()["state"], "uncertain")
        names = {"a": 1001, "b": 1002, guest_witness.FORWARDER_USER: 1003}

        class Entry:
            def __init__(self, uid):
                self.pw_uid = uid

        uids = guest_witness.consumer_uids(("a", "b"), getpwnam=lambda name: Entry(names[name]))
        self.assertIn(1003, uids)
        self.assertEqual(guest_witness.FORWARDER_USER, botapi_forwarder.FORWARDER_USER)

    def test_an_unreadable_descriptor_table_of_any_uid_is_unverified(self):
        if os.geteuid() == 0:
            self.skipTest("directory permissions do not bind root")
        base = self.path / "proc" / "777"
        (base / "fd").mkdir(parents=True)
        (base / "status").write_text("Name:\tx\nUid:\t1234\t1234\t1234\t1234\n")
        (base / "cmdline").write_bytes(b"/usr/bin/other\0")
        (base / "fd").chmod(0)
        self.addCleanup((base / "fd").chmod, 0o700)
        self.assertEqual(self.teardown().processes()["state"], "uncertain")

    def test_a_stop_that_answers_nothing_is_not_a_stop(self):
        self.assertFalse(self.teardown(stop=lambda: None).run("app")["stopped"])
        self.assertFalse(self.teardown(stop=lambda: False).run("app")["stopped"])
        self.assertTrue(self.teardown(stop=lambda: True).run("app")["stopped"])

    def test_the_guard_stops_the_forwarder_before_the_wipe_for_the_application_role_only(self):
        calls = []

        def runner(argv, *, timeout):
            calls.append(list(argv))
            return 0, ""

        for role, expected in (("app", True), ("client", False)):
            calls.clear()
            guard = guest_guard.Guard(role, stage_dir=self.path / "stage", agent_uid=os.getuid() + 1, runner=runner,
                                      proc_root=self.path / "proc")
            result = guard._unstage({"cmd": "unstage"}, -1)
            stops = [c for c in calls if c[1:2] == ["stop"]]
            self.assertEqual(bool(stops), expected)
            if expected:
                self.assertEqual(stops[0][2:], list(guest_guard.FORWARDER_UNITS))
                self.assertIs(result["forwarder_stopped"], True)
            self.assertIn("wipes", result)


class G110CoreDumpsAndHistoricalProtection(Tmp):
    def limits(self, text):
        base = self.path / "proc" / "55"
        base.mkdir(exist_ok=True)
        (base / "limits").write_text(text)

    GOOD = "Limit Soft Limit Hard Limit Units\nMax core file size        0                    0                    bytes\n"

    def test_settings_alone_without_per_unit_evidence_do_not_prove_historical_protection(self):
        self.limits(self.GOOD)
        item = self.teardown(self_pid=55, consumer_units=(), unit_show=None).core_dumps()
        self.assertEqual(item["state"], "uncertain")

    def test_every_consumer_unit_must_read_back_limitcore_zero(self):
        self.limits(self.GOOD)
        shown = {"dincharya-l2-agent.service": "0", "dincharya-l2-worker.service": "0",
                 "dincharya-l2-botapi.service": "0"}
        item = self.teardown(self_pid=55, unit_show=lambda unit: {"LimitCORE": shown[unit]}).core_dumps()
        self.assertEqual(item["state"], "removed", item)
        for unit in shown:
            with self.subTest(unit=unit):
                altered = dict(shown, **{unit: "infinity"})
                self.assertEqual(self.teardown(self_pid=55, unit_show=lambda u: {"LimitCORE": altered[u]})
                                 .core_dumps()["state"], "uncertain")

        def broken(unit):
            raise OSError

        self.assertEqual(self.teardown(self_pid=55, unit_show=broken).core_dumps()["state"], "uncertain")

    def test_the_requesting_agents_own_limit_is_read_from_proc_and_unreadable_is_unverified(self):
        self.limits(self.GOOD.replace("0                    0", "unlimited            unlimited"))
        self.assertEqual(self.teardown(self_pid=55, unit_show=lambda u: {"LimitCORE": "0"}).core_dumps()["state"],
                         "uncertain")
        self.assertEqual(self.teardown(self_pid=56, unit_show=lambda u: {"LimitCORE": "0"}).core_dumps()["state"],
                         "uncertain")


class G111JoinRequiresTheNewFacts(unittest.TestCase):
    def check(self, host=None, guests=None):
        return credential_removal.evaluate(host or good_host(), guests or good_guests())

    def test_the_corrected_fixture_is_removed(self):
        self.assertEqual(self.check()["status"], "removed", self.check()["reasons"])

    def test_each_new_positive_fact_is_required(self):
        damage = {
            "credential_media": [lambda f: f["roles"]["app"]["launch.json"].update(wipe_size=0),
                                 lambda f: f["roles"]["app"]["credential.raw"].update(readback_zero_sha256="0" * 64),
                                 lambda f: f["roles"]["client"]["binding.json"].pop("wipe_size")],
            "persistent_copies": [lambda f: f.update(swap_off=None), lambda f: f.update(swap_off=False)],
            "temp_storage": [lambda f: f.update(private_tmp_confined=False)],
            "processes": [lambda f: f["roles"]["app"].update(cgroup_walk_complete=False)],
        }
        for name, mutators in damage.items():
            for index, mutate in enumerate(mutators):
                with self.subTest(name=name, index=index):
                    host = good_host()
                    mutate(host["witnesses"][name]["facts"])
                    self.assertEqual(self.check(host)["status"], "uncertain")

    def test_guest_credential_files_must_carry_exactly_one_verified_record_per_field(self):
        for role, count in (("app", 1), ("client", 2)):
            for scanned in (count - 1, count + 1, 3 if count == 1 else 1):
                with self.subTest(role=role, scanned=scanned):
                    guests = good_guests()
                    guests[role]["teardown"]["items"]["credential_files"] = {"state": "removed", "scanned": scanned}
                    self.assertEqual(self.check(guests=guests)["status"], "uncertain")


if __name__ == "__main__":
    unittest.main()
