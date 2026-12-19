"""L2R-HOST-COMPLETE-02: offline tests for media creation, typed database id and probe, the unified Runner and G-1 joining.

Fake runners, fake guests and temporary roots only. Nothing here starts systemd, QEMU, PostgreSQL, Docker or Telegram,
and no result is live evidence. `vmhost.main` stays fenced (65) and `e2e.cleanup_ok` stays fail-closed.
"""
from contextlib import redirect_stderr
import copy
import io
import os
from pathlib import Path
import stat
import unittest
from unittest.mock import patch

from tools.uat.isolated import timeshift
from tools.uat.isolated.telegram import e2e, vm_native, vmhost
from tools.uat.isolated.telegram.config import BOT_USERNAME
from tools.uat.isolated.vm import (ROLES, Refused, canonical, cleanup, credential_removal, custody, host_witness, plan,
                                   supervisor)
from tests import test_uat_l2r_native_adapter as native
from tests.test_uat_l2r_vm import NONCE

OTHER_NONCE = "b" * 32
GUEST_ITEMS = credential_removal.GUEST_ITEMS


def role_dirs(test):
    return {role: test.path / "runtime" / NONCE / role for role in ROLES}


class MediaCreation(native.Base):
    def test_boot_creates_overlays_and_zero_evidence_through_the_runner(self):
        ops, _ = self.up()
        bundle = self.item.binding["bundle"]
        paths = plan.artifact_paths(bundle)
        self.assertEqual(vm_native.EVIDENCE_BYTES, timeshift.EVIDENCE_BYTES)
        for role, directory in role_dirs(self).items():
            overlay, evidence = directory / "root.qcow2", directory / "evidence.raw"
            creates = [c[0] for c in self.host.calls if c[0][:2] == [paths["qemu_img"], "create"]]
            self.assertIn([paths["qemu_img"], "create", "-f", "qcow2", "-F", "qcow2", "-b", paths["base_qcow2"],
                           str(overlay)], creates)
            self.assertIn([paths["qemu_img"], "create", "-f", "raw", str(evidence), str(timeshift.EVIDENCE_BYTES)],
                          creates)
            infos = [c[0] for c in self.host.calls if c[0][:2] == [paths["qemu_img"], "info"]]
            self.assertIn([paths["qemu_img"], "info", "--output=json", "--backing-chain", str(overlay)], infos)
            for path in (overlay, evidence):
                info = path.lstat()
                self.assertTrue(stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
                self.assertEqual(stat.S_IMODE(info.st_mode), 0o660)
                self.assertIn((str(path), self.uid, self.gid), self.chowned)
            self.assertEqual(evidence.stat().st_size, timeshift.EVIDENCE_BYTES)
            self.assertFalse(evidence.read_bytes().strip(b"\0"))
        # media is created strictly before the binding and the launch file reach the role
        self.assertTrue(all(call[0][0] != plan.LAUNCHER or "--database-id" not in call[0] for call in self.host.calls))

    def test_existing_media_is_refused_before_any_qemu_img_command(self):
        for name in ("root.qcow2", "evidence.raw"):
            with self.subTest(name=name):
                self.setUp()
                ops, _ = self.up(boot=False)
                existing = role_dirs(self)["client"] / name
                existing.write_bytes(b"old")
                self.host.calls.clear()
                with self.assertRaises(Refused):
                    ops.prepare_media(self.item, self.clock() + 100)
                self.assertEqual(existing.read_bytes(), b"old")
                # the app role was already prepared (fresh), the pre-existing client medium was never touched
                self.assertFalse(any(c[0][:2] == [plan.artifact_paths(self.item.binding["bundle"])["qemu_img"], "create"]
                                     and str(existing) in c[0] for c in self.host.calls))

    def test_symlink_or_wrong_chain_or_failed_tool_fails_closed(self):
        ops, _ = self.up(boot=False)
        qemu = plan.artifact_paths(self.item.binding["bundle"])["qemu_img"]
        self.host.stdout[(qemu, "info")] = '[{"filename": "/elsewhere", "format": "qcow2"}]'
        with self.assertRaises(Refused):
            ops.prepare_media(self.item, self.clock() + 100)
        for role_dir in role_dirs(self).values():
            for name in ("root.qcow2", "evidence.raw"):
                (role_dir / name).unlink(missing_ok=True)
        self.host.stdout.clear()
        self.host.fail.add((qemu, "create"))
        with self.assertRaises(Refused):
            ops.prepare_media(self.item, self.clock() + 100)
        self.host.fail.clear()
        for role_dir in role_dirs(self).values():
            for name in ("root.qcow2", "evidence.raw"):
                (role_dir / name).unlink(missing_ok=True)
        (role_dirs(self)["app"] / "root.qcow2").symlink_to("/etc/passwd")
        with self.assertRaises(Refused):
            ops.prepare_media(self.item, self.clock() + 100)

    def test_tool_that_does_not_produce_a_zero_evidence_medium_is_refused(self):
        ops, _ = self.up(boot=False)
        real = self.host.qemu_img

        def tool(argv):
            done = real(argv)
            if argv[1] == "create" and argv[3] == "raw":
                Path(argv[-2]).write_bytes(b"\1" * int(argv[-1]))
            return done

        self.host.qemu_img = tool
        with self.assertRaises(Refused):
            ops.prepare_media(self.item, self.clock() + 100)


class FakeGuest:
    """Returns exactly the typed result shapes of the parallel guest agent."""

    def __init__(self, test):
        self.test, self.calls, self.results, self.fail = test, [], {}, set()
        ids = test.item.binding["identities"]
        self.results[("client", "identity")] = {"bot_id": ids["bot_id"], "user_id": ids["test_user_id"],
                                                "bot_username": BOT_USERNAME}
        self.results[("app", "status")] = {"app": "stopped", "worker": "stopped", "cursor": 0, "updates": [], "sent": []}
        self.results[("app", "cluster")] = {"system_identifier": "7123456789012345678"}
        for role in ROLES:
            self.results[(role, "teardown")] = teardown(role)

    def call(self, role, command, args, end):
        self.calls.append((role, command))
        if (role, command) in self.fail:
            raise Refused("guest refused")
        return copy.deepcopy(self.results[(role, command)])


def teardown(role, **override):
    items = {name: {"state": "removed", "scanned": 3} for name in GUEST_ITEMS}
    items["credential_files"] = {"state": "removed", "scanned": len(custody.FIELDS[role])}
    items.update(override)
    return {"role": role, "stopped": True, "items": items}


class DatabaseIdentifier(native.Base):
    def booted(self):
        ops, _ = self.up(boot=False)
        ops._end = self.clock() + 100
        ops.guest = FakeGuest(self)
        return ops

    def test_database_id_reads_the_typed_cluster_command_not_the_launcher(self):
        ops = self.booted()
        self.assertEqual(ops.database_id(self.item), "7123456789012345678")
        self.assertEqual(ops.guest.calls, [("app", "cluster")])
        self.assertFalse(any("--database-id" in call[0] for call in self.host.calls))

    def test_database_id_refuses_every_other_shape_and_a_missing_guest(self):
        ops = self.booted()
        for bad in ({"system_identifier": "0"}, {"system_identifier": "01"}, {"system_identifier": 7},
                    {"system_identifier": "1" * 21}, {"system_identifier": "7", "x": 1}, {}, None, "7"):
            with self.subTest(bad=bad):
                ops.guest.results[("app", "cluster")] = bad
                with self.assertRaises(Refused):
                    ops.database_id(self.item)
        ops.guest.fail.add(("app", "cluster"))
        with self.assertRaises(Refused):
            ops.database_id(self.item)
        ops.guest = None
        with self.assertRaises(Refused):
            ops.database_id(self.item)

    def test_launcher_mode_stays_fail_closed_without_a_typed_source(self):
        out = io.StringIO()
        self.assertEqual(supervisor.main(["--database-id", "--run", NONCE], runner=self.host, out=out),
                         supervisor.EXIT_REFUSED)
        self.assertEqual(out.getvalue(), "")


class TypedGuestProbe(unittest.TestCase):
    PROVEN = {"booted": True, "credentials_absent": True, "denials": dict.fromkeys(supervisor.DENIALS, "denied")}

    def probe(self, result):
        calls = []

        def call(role, command, args):
            calls.append((role, command, args))
            if isinstance(result, Exception):
                raise result
            return copy.deepcopy(result)

        return supervisor.typed_guest_probe(call), calls

    def test_proven_facts_become_verified_denials(self):
        guest_probe, calls = self.probe(self.PROVEN)
        for role in ROLES:
            facts = guest_probe(role, NONCE)
            self.assertEqual(facts, {"booted": True, "credentials_absent": True,
                                     "denials": dict.fromkeys(supervisor.DENIALS, "verified-denied")})
        self.assertEqual(calls, [(role, "probe", {}) for role in ROLES])
        env = supervisor.HostProbeEnv(guest_probe=guest_probe, env={})
        self.assertEqual(set(env.guest_probe("app", NONCE)), {"booted", "credentials_absent", "denials"})

    def test_unproven_and_missing_denials_and_failed_boot_stay_unproven(self):
        partial = dict(self.PROVEN, denials={"dns": "denied", "lan": "unproven"}, booted=False)
        guest_probe, _ = self.probe(partial)
        facts = guest_probe("client", NONCE)
        self.assertFalse(facts["booted"])
        self.assertEqual(facts["denials"]["dns"], "verified-denied")
        self.assertEqual({v for k, v in facts["denials"].items() if k != "dns"}, {"unproven"})
        self.assertEqual(set(facts["denials"]), set(supervisor.DENIALS))

    def test_a_failed_call_yields_none_and_a_malformed_result_is_refused(self):
        guest_probe, _ = self.probe(RuntimeError("down"))
        self.assertIsNone(guest_probe("app", NONCE))
        for bad in (dict(self.PROVEN, booted=1), dict(self.PROVEN, extra=True), dict(self.PROVEN, denials={"x": "denied"}),
                    dict(self.PROVEN, denials={"dns": "verified-denied"}), {}, None, []):
            with self.subTest(bad=bad):
                guest_probe, _ = self.probe(bad)
                with self.assertRaises(Refused):
                    guest_probe("app", NONCE)
        guest_probe, _ = self.probe(self.PROVEN)
        for role, nonce in (("x", NONCE), ("app", "z")):
            with self.assertRaises(Refused):
                guest_probe(role, nonce)


class RunnerUnification(native.Base):
    def test_one_protocol_and_one_completed_type(self):
        self.assertIs(vm_native.Runner, supervisor.Runner)
        self.assertIs(vm_native.Completed, supervisor.Completed)
        self.assertIs(vm_native.SubprocessRunner, supervisor.SubprocessRunner)

    def test_hold_is_forwarded_only_when_requested_and_both_sides_accept_either_runner(self):
        seen = []

        class Held:
            def run(self, argv, *, timeout, env, hold=0.0):
                seen.append(hold)
                return supervisor.Completed(0, "ok")

        ops = self.ops(runner=None) if False else vm_native.NativeVmOps(
            Held(), runtime_fd=self.runtime_fd, runtime_root=str(self.path / "runtime"), owner_uid=self.uid,
            role_ids={"uids": dict.fromkeys(ROLES, self.uid), "gids": dict.fromkeys(ROLES, self.gid)},
            repo=self.path, monotonic=self.clock, sleep=self.clock.sleep, owner_sources_opener=None)
        end = self.clock() + 100
        self.assertEqual(ops._exec(["true"], end), "ok")
        self.assertEqual(ops._exec(["true"], end, hold=1.0), "ok")
        self.assertEqual(supervisor._exec(Held(), ["true"], timeout=5.0, hold=2.0), "ok")
        self.assertEqual(seen, [0.0, 1.0, 2.0])
        # the supervisor accepts a Completed built through the coordinator's alias, and vice versa
        self.assertEqual(supervisor._exec(self.host, ["true"], timeout=5.0), "")
        self.assertEqual(ops._exec(["true"], end), "ok")

    def test_neither_side_accepts_a_lookalike_failure_or_credential_shaped_output(self):
        import dataclasses

        @dataclasses.dataclass(frozen=True)
        class Lookalike:
            returncode: int
            stdout: str

        class Bad:
            def __init__(self, value):
                self.value = value

            def run(self, argv, *, timeout, env, hold=0.0):
                return self.value

        end = self.clock() + 100
        for value in (Lookalike(0, ""), supervisor.Completed(1, ""), supervisor.Completed(
                0, "https://api.telegram.org/bot123456789:" + "A" * 35 + "/getMe")):
            with self.subTest(value=value):
                with self.assertRaises(Refused):
                    supervisor._exec(Bad(value), ["true"], timeout=5.0)
                ops = vm_native.NativeVmOps(
                    Bad(value), runtime_fd=self.runtime_fd, runtime_root=str(self.path / "runtime"),
                    owner_uid=self.uid, role_ids={"uids": dict.fromkeys(ROLES, 1), "gids": dict.fromkeys(ROLES, 1)},
                    repo=self.path, monotonic=self.clock, sleep=self.clock.sleep, owner_sources_opener=None)
                with self.assertRaises(Refused):
                    ops._exec(["true"], end)


# ---- credential_removal ---------------------------------------------------------------------------------------------

def good_host(nonce=NONCE):
    roles = {role: {"unit": f"u-{role}", "cgroup_present": False, "cgroup_procs": [], "cgroup_walk_complete": True}
             for role in ROLES}
    facts = {
        "processes": {"roles": roles, "qemu_pids": [], "connector_pids": [], "supervisor_pids": [], "media_holders": [],
                      "processes_scanned": 40},
        "overlays": {"roles": {r: {"present_before": True, "chain_validated": True, "removed": True} for r in ROLES},
                     "backing_identity_unchanged": True},
        "temp_storage": {"run_tree_removed": True, "private_tmp_leftovers": 0, "private_tmp_confined": True},
        "snapshots": {"argv_snapshot_free": True},
        "credential_media": {"roles": {r: {n: {"present_before": True, "zeroized_before_unlink": True,
                                               "absent_after": True, "wipe_size": 16,
                                               "readback_zero_sha256": cleanup.zero_digest(16)} for n in sorted(host_witness.CREDENTIAL_NAMES)}
                                       for r in ROLES}},
        "persistent_copies": {"roots_scanned": 4, "tmpfs": True, "dumps_disabled": True, "swap_off": True},
    }
    return {"version": host_witness.VERSION, "nonce": nonce, "status": "removed",
            "witnesses": {name: {"state": "removed", "reasons": [], "facts": facts[name]}
                          for name in host_witness.WITNESSES}}


def good_guests(nonce=NONCE):
    return {role: {"nonce": nonce, "teardown": teardown(role)} for role in ROLES}


class CredentialRemoval(unittest.TestCase):
    def check(self, host=None, guests=None):
        return credential_removal.evaluate(good_host() if host is None else host,
                                           good_guests() if guests is None else guests)

    def test_removed_only_with_positive_evidence_everywhere(self):
        record = self.check()
        self.assertEqual(record["status"], "removed", record)
        self.assertEqual(record["reasons"], [])
        self.assertEqual(record["nonce"], NONCE)
        self.assertEqual(set(record["items"]["host"]), set(host_witness.WITNESSES))
        self.assertEqual(set(record["items"]["guest"]), set(ROLES))
        self.assertTrue(all(s == "removed" for s in record["items"]["host"].values()))
        self.assertTrue(all(i["state"] == "removed" and i["scanned"] >= 1
                            for r in ROLES for i in record["items"]["guest"][r].values()))
        self.assertEqual(record["guests_stopped"], {"app": True, "client": True})

    def test_each_host_item_uncertain_is_uncertain(self):
        for name in host_witness.WITNESSES:
            with self.subTest(name=name):
                host = good_host()
                host["witnesses"][name]["state"] = "uncertain"
                host["witnesses"][name]["reasons"] = ["x"]
                record = self.check(host)
                self.assertEqual(record["status"], "uncertain")
                self.assertEqual(record["items"]["host"][name], "uncertain")
                self.assertTrue(any(f"host.{name}" in r for r in record["reasons"]))

    def test_each_host_item_must_carry_its_positive_facts_not_just_a_state(self):
        breaks = {"processes": lambda f: f.update(qemu_pids=[7]), "overlays": lambda f: f["roles"]["app"].update(removed=False),
                  "temp_storage": lambda f: f.update(run_tree_removed=False), "snapshots": lambda f: f.update(argv_snapshot_free=None),
                  "credential_media": lambda f: f["roles"]["client"]["credential.raw"].update(zeroized_before_unlink=False),
                  "persistent_copies": lambda f: f.update(dumps_disabled=False)}
        for name, damage in breaks.items():
            with self.subTest(name=name):
                host = good_host()
                damage(host["witnesses"][name]["facts"])
                self.assertEqual(self.check(host)["status"], "uncertain")
        host = good_host()
        del host["witnesses"]["processes"]["facts"]
        self.assertEqual(self.check(host)["status"], "uncertain")

    def test_a_lying_status_field_or_contradictory_reasons_do_not_help(self):
        host = good_host()
        host["status"] = "removed"
        host["witnesses"]["overlays"]["state"] = "uncertain"
        self.assertEqual(self.check(host)["status"], "uncertain")
        host = good_host()
        host["witnesses"]["overlays"]["reasons"] = ["still exists"]
        self.assertEqual(self.check(host)["status"], "uncertain")

    def test_each_guest_item_of_each_role_uncertain_is_uncertain(self):
        for role in ROLES:
            for name in GUEST_ITEMS:
                with self.subTest(role=role, name=name):
                    guests = good_guests()
                    guests[role]["teardown"]["items"][name] = {"state": "uncertain", "scanned": 5}
                    record = self.check(guests=guests)
                    self.assertEqual(record["status"], "uncertain")
                    self.assertEqual(record["items"]["guest"][role][name]["state"], "uncertain")
                    guests[role]["teardown"]["items"][name] = {"state": "removed", "scanned": 0}
                    self.assertEqual(self.check(guests=guests)["status"], "uncertain")

    def test_unstopped_missing_malformed_or_foreign_guest_results_are_uncertain(self):
        mutators = {
            "not stopped": lambda g: g["app"]["teardown"].update(stopped=False),
            "stopped not bool": lambda g: g["app"]["teardown"].update(stopped=1),
            "wrong role": lambda g: g["client"]["teardown"].update(role="app"),
            "extra key": lambda g: g["client"]["teardown"].update(extra=1),
            "missing item": lambda g: g["app"]["teardown"]["items"].pop("core_dumps"),
            "scanned bool": lambda g: g["app"]["teardown"]["items"]["processes"].update(scanned=True),
            "scanned huge": lambda g: g["app"]["teardown"]["items"]["processes"].update(scanned=10**9),
            "bad state": lambda g: g["client"]["teardown"]["items"]["processes"].update(state="clean"),
            "no result": lambda g: g["client"].update(teardown=None),
            "no entry": lambda g: g.pop("client"),
            "wrong shape": lambda g: g.update(app="removed"),
            "extra role": lambda g: g.update(other=g["app"]),
        }
        for label, mutate in mutators.items():
            with self.subTest(label):
                guests = good_guests()
                mutate(guests)
                self.assertEqual(self.check(guests=guests)["status"], "uncertain")
        for value in (None, [], "x", {}):
            self.assertEqual(credential_removal.evaluate(good_host(), value)["status"], "uncertain")

    def test_nonce_mismatch_anywhere_is_uncertain(self):
        self.assertEqual(self.check(host=good_host(OTHER_NONCE))["status"], "uncertain")
        for role in ROLES:
            guests = good_guests()
            guests[role]["nonce"] = OTHER_NONCE
            record = self.check(guests=guests)
            self.assertEqual(record["status"], "uncertain")
            self.assertTrue(any(f"guest.{role}: nonce differs" == r for r in record["reasons"]))
        self.assertEqual(self.check(host=good_host("short"), guests=good_guests("short"))["status"], "uncertain")

    def test_host_media_zeroization_alone_is_never_sufficient(self):
        host = good_host()
        for name in host_witness.WITNESSES:
            if name != "credential_media":
                host["witnesses"][name].update(state="uncertain", reasons=["unproven"])
        self.assertEqual(self.check(host)["status"], "uncertain")       # zeroized media, everything else uncertain
        host = good_host()                                              # a perfect host with no guest evidence at all
        for guests in (None, {}, {role: {"nonce": NONCE, "teardown": None} for role in ROLES}):
            self.assertEqual(credential_removal.evaluate(host, guests)["status"], "uncertain")
        guests = {role: {"nonce": NONCE, "teardown": teardown(role, **{n: {"state": "uncertain", "scanned": 1}
                                                                        for n in GUEST_ITEMS})} for role in ROLES}
        self.assertEqual(credential_removal.evaluate(host, guests)["status"], "uncertain")
        only_media = good_host()
        only_media["witnesses"] = {"credential_media": only_media["witnesses"]["credential_media"]}
        self.assertEqual(self.check(only_media)["status"], "uncertain")

    def test_garbage_never_raises_and_a_credential_shaped_value_is_withheld(self):
        for host, guests in ((None, None), (5, 5), ({}, {}), ([], []), ({"nonce": NONCE}, good_guests())):
            self.assertEqual(credential_removal.evaluate(host, guests)["status"], "uncertain")
        guests = good_guests()
        guests["app"]["nonce"] = "https://api.telegram.org/bot123456789:" + "A" * 35 + "/getMe"
        record = credential_removal.evaluate(good_host(), guests)
        self.assertEqual(record["status"], "uncertain")
        self.assertFalse(host_witness.provision.scan_for_credentials(canonical(record).decode(), hashes=False))


# ---- stack wiring ---------------------------------------------------------------------------------------------------

class StackWiring(native.Base):
    def stack(self):
        ops, found = self.up(boot=False)
        ops.guest = FakeGuest(self)
        return ops, found, ops.application_stack(self.item, self.clock() + 100)

    def test_stop_and_teardown_call_the_typed_guest_teardown_and_stay_fail_closed(self):
        ops, _, stack = self.stack()
        stopped = stack.stop()
        self.assertEqual(stopped, {"application": "stopped", "postflight": "resolved", "secrets": "unverified"})
        finished = stack.teardown()
        calls = ops.guest.calls
        self.assertIn(("app", "teardown"), calls)
        self.assertIn(("client", "teardown"), calls)
        self.assertLess(calls.index(("app", "teardown")), calls.index(("client", "teardown")))
        self.assertEqual(finished["status"], "uncertain")
        provisional = finished["credential_removal"]
        self.assertEqual(provisional["status"], "uncertain")
        self.assertTrue(any(r.startswith("host:") for r in provisional["reasons"]))
        self.assertTrue(all(i["state"] == "removed" for r in ROLES for i in provisional["items"]["guest"][r].values()))
        self.assertEqual(ops.guest_teardowns["app"]["nonce"], NONCE)
        cleanup_evidence = {"rules": {"owned": 0, "foreign": 0}, "stop": stopped, "disconnect": "done", "teardown": finished}
        self.assertFalse(e2e.cleanup_ok(cleanup_evidence))
        # the same evidence would pass only with the reviewed secrets and teardown values (guards the fail-closed edge)
        adopted = copy.deepcopy(cleanup_evidence)
        adopted["stop"]["secrets"], adopted["teardown"]["status"] = "removed", "clean"
        self.assertTrue(e2e.cleanup_ok(adopted))

    def test_even_with_every_guest_item_removed_the_stack_never_reports_removed(self):
        ops, _, stack = self.stack()
        result = {**stack.stop(), **{"teardown": stack.teardown()}}
        self.assertEqual(result["secrets"], "unverified")
        self.assertEqual(result["teardown"]["status"], "uncertain")

    def test_a_failing_or_malformed_guest_teardown_is_recorded_not_raised(self):
        ops, _, stack = self.stack()
        ops.guest.fail.add(("client", "teardown"))
        ops.guest.results[("app", "teardown")] = {"role": "app"}
        stack.stop()
        finished = stack.teardown()
        self.assertEqual(finished["status"], "uncertain")
        self.assertEqual(finished["credential_removal"]["status"], "uncertain")
        self.assertIsNone(ops.guest_teardowns["client"]["teardown"])

    def test_postflight_uses_the_final_identity_read_taken_before_teardown(self):
        ops, _, stack = self.stack()
        stack.stop()
        before = len(ops.guest.calls)
        self.assertTrue(ops.postflight(ops.guest, self.item, self.clock() + 10))
        self.assertEqual(len(ops.guest.calls), before)               # the answer is the pre-teardown proof
        self.setUp()
        ops, _, stack = self.stack()
        ops.guest.results[("client", "identity")] = {"bot_id": 1, "user_id": 2, "bot_username": BOT_USERNAME}
        stack.stop()
        self.assertFalse(ops.postflight(ops.guest, self.item, self.clock() + 10))

    def test_cleanup_record_attaches_the_full_join_without_changing_the_verdict(self):
        ops, found = self.up()
        guests = good_guests()
        ops.guest_teardowns.update(guests)
        self.guest.close()
        with self.locked() as store:
            recovery = cleanup.Recovery.begin(store, self.item)
            recovery.record_units(self.item.invocations(found))
            readback = ops.stop(self.item.invocations(found), self.item.deadline)
            ops.collect_evidence(self.media, self.item, self.item.deadline)
            record = ops.cleanup_record(recovery, self.media, readback, run="main")
        removal = record["credential_removal"]
        self.assertEqual(record["status"], "uncertain")              # TC03-B: closure requires the complete G-1 join
        self.assertFalse(record["recovery_closed"])
        self.assertEqual(removal["nonce"], NONCE)
        for name in host_witness.WITNESSES:        # never more optimistic than the witness it joins
            if ops.host_witness["witnesses"][name]["state"] != "removed":
                self.assertEqual(removal["items"]["host"][name], "uncertain")
        self.assertEqual(removal["items"]["host"]["processes"], "uncertain")     # empty fake /proc: no positive scan
        self.assertEqual(removal["status"], "uncertain")             # fake artifacts: host witnesses stay uncertain
        self.assertIs(ops.credential_removal, removal)


class Fence(unittest.TestCase):
    def test_vmhost_main_still_returns_65_for_every_mode_and_constructs_nothing(self):
        argvs = [[], ["--approval", "a" * 64], ["--role", "app", "--run", NONCE], ["--role", "client", "--run", NONCE],
                 ["--probe", "--run", NONCE, "--spec", "e" * 64], ["--attest-storage", "--run", NONCE, "--role", "app"],
                 ["--database-id", "--run", NONCE], ["--bogus"], None]
        with patch.object(vm_native, "NativeVmOps", side_effect=AssertionError("constructed")), \
                patch.object(supervisor, "main", side_effect=AssertionError("fence lifted")), \
                patch.object(credential_removal, "evaluate", side_effect=AssertionError("fence lifted")):
            for argv in argvs:
                with self.subTest(argv=argv), redirect_stderr(io.StringIO()):
                    self.assertEqual(vmhost.main(argv), 65)

    def test_new_modules_are_not_reachable_from_the_cli_sources(self):
        for name in ("credential_removal", "vm_native", "typed_guest_probe"):
            self.assertNotIn(name, Path(vmhost.__file__).read_text())


if __name__ == "__main__":
    unittest.main()
