"""L2R-GUEST-ADAPTERS-01: offline tests for the native guest adapters, the stage CLI and the G-1 teardown witness.

Every external effect (psql, the worker child, the journal connection, /proc, file systems) is a fake or a temporary
directory. Nothing here starts PostgreSQL, systemd, QEMU, Docker or Telegram, and no result is live evidence.
"""
import contextlib
import io
import json
import os
import shutil
from pathlib import Path
import sqlite3
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from tests import test_uat_isolated_telegram_e2e as base
from tools.uat.isolated.telegram import agent_client, l2r_protocol as proto, receipts
from tools.uat.isolated.telegram.l2r_protocol import ChannelValidator, GuestOutcome, ProtocolError
from tools.uat.isolated.telegram.userclient import TelethonUserClient, UserClientAdapter
from tools.uat.isolated.vm import (Refused, custody, fault_barrier, fault_controller, guest_adapters, guest_main,
                                   guest_native, guest_witness, provision)
from tools.uat.isolated.vm.app_agent import AppAgent

SECRET_BYTES = b"TOP-SECRET-SESSION-BYTES-0123456789"
API_HASH = "0123456789abcdef0123456789abcdef"
DATABASE = "9977766"
RULE = "11111111-1111-4111-8111-111111111111"
OPERATION = "22222222-2222-4222-8222-222222222222"
LEASE = "33333333-3333-4333-8333-333333333333"


def write(path, data=b"x", mode=0o400):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    if os.path.lexists(path):
        os.unlink(path)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    os.write(fd, data if isinstance(data, bytes) else data.encode())
    os.close(fd)
    os.chmod(path, mode)


def session_bytes(dc=2, address="149.154.167.51", key=None):
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE sessions (dc_id integer, server_address text, port integer, auth_key blob)")
    db.execute("INSERT INTO sessions VALUES (?,?,?,?)", (dc, address, 443, key or (SECRET_BYTES * 8)[:256]))
    raw = db.serialize()
    db.close()
    return bytes(raw)


def stage_client(stage, *, session=None, api=None):
    write(f"{stage}/mtproto-session", session if session is not None else session_bytes())
    write(f"{stage}/mtproto-api", api if api is not None else json.dumps({"api_id": 4242, "api_hash": API_HASH}))


CORE_LIMITS = "Limit Soft Limit Hard Limit Units\nMax core file size        0                    0                    bytes\n"


def make_proc(root, pid, *, uid=1000, cmdline="idle", kthread=False, targets=(), fd_readable=True, ticks=777):
    base_dir = Path(root) / str(pid)
    base_dir.mkdir(parents=True)
    (base_dir / "status").write_text(f"Name:\tx\nKthread:\t{int(kthread)}\nUid:\t{uid}\t{uid}\t{uid}\t{uid}\n")
    (base_dir / "cmdline").write_bytes(cmdline.replace(" ", "\0").encode())
    (base_dir / "stat").write_text(f"{pid} (na me) S " + " ".join(["1"] * 18) + f" {ticks} 0 0\n")
    if fd_readable:
        (base_dir / "fd").mkdir()
        for i, target in enumerate(targets):
            os.symlink(target, base_dir / "fd" / str(i))
    else:
        (base_dir / "fd").write_text("not a directory")        # listing raises: the fd table is unreadable


class Tree(unittest.TestCase):
    """A temporary guest: stage dir, tmpfs and persistent roots, /proc and /proc/sys."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.stage = str(self.root / "stage")
        self.proc = str(self.root / "proc")
        self.tmpfs, self.persist, self.sys = (str(self.root / n) for n in ("tmpfs", "persist", "sys"))
        for d in (self.stage, self.proc, self.tmpfs, self.persist):
            os.makedirs(d)
        write(f"{self.sys}/kernel/core_pattern", "|/bin/false\n", 0o644)
        write(f"{self.sys}/fs/suid_dumpable", "0\n", 0o644)
        make_proc(self.proc, os.getpid(), uid=os.getuid())
        (Path(self.proc) / str(os.getpid()) / "limits").write_text(CORE_LIMITS)
        # TC03-B storage evidence: a real mountinfo file (stage and tmpfs root memory-backed, persistent root read-only,
        # root file system read-only), swap off and a per-unit LimitCORE readback
        rows = ["1 0 8:1 / / ro - ext4 /dev/sda1 ro", f"10 1 0:20 / {self.stage} rw - tmpfs tmpfs rw",
                f"11 1 0:21 / {self.tmpfs} rw - tmpfs tmpfs rw", f"12 1 8:1 /p {self.persist} ro - ext4 /dev/sda1 ro"]
        write(f"{self.root}/mountinfo", "\n".join(rows) + "\n")
        write(f"{self.root}/swaps", "Filename\tType\tSize\tUsed\tPriority\n")
        self.stopped = []

    def storage_roots(self):
        return dict(tmpfs_roots=(self.tmpfs,), persistent_roots=(self.persist,), sys_root=self.sys,
                    getrlimit=lambda _w: (0, 0), mountinfo=f"{self.root}/mountinfo", swaps=f"{self.root}/swaps",
                    unit_show=lambda unit: {"LimitCORE": "0"})

    def witness(self, role="client", **over):
        args = dict(stage_dir=self.stage, stop=lambda: self.stopped.append(1) or True, markers=("dincharya.personal_service",),
                    consumer_uids=(4001, 4002), proc_root=self.proc, **self.storage_roots())
        return guest_witness.GuestTeardown(**(args | over))


class TeardownWitness(Tree):
    def test_positive_evidence_for_every_item_and_credentials_destroyed(self):
        stage_client(self.stage)
        seen = []
        real_unlink = os.unlink

        def spy(path, *a, **k):
            seen.append(Path(path).read_bytes())            # content is already overwritten when unlinked
            return real_unlink(path, *a, **k)

        with patch("tools.uat.isolated.vm.guest_witness.os.unlink", spy):
            result = self.witness().run("client")
        self.assertEqual(self.stopped, [1])
        self.assertTrue(result["stopped"])
        self.assertEqual(tuple(result["items"]), proto.TEARDOWN_ITEMS)
        for name, item in result["items"].items():
            self.assertEqual((name, item["state"]), (name, "removed"))
            self.assertGreaterEqual(item["scanned"], 1)
        self.assertEqual(os.listdir(self.stage), [])
        self.assertEqual(len(seen), 2)
        self.assertTrue(all(set(data) == {0} and data for data in seen) or all(not data for data in seen))
        ChannelValidator().validate_result("client", "teardown", result)
        self.assertNotIn(SECRET_BYTES.decode(), json.dumps(result))
        self.assertNotIn(API_HASH, json.dumps(result))

    def test_a_removed_stage_directory_is_not_a_removal_but_empty_memory_backed_roots_still_are(self):
        os.rmdir(self.stage)       # TC03-B: nothing proves a field was ever wiped; absence alone is uncertain
        result = self.witness("app").run("app")
        states = {name: item["state"] for name, item in result["items"].items()}
        self.assertEqual(states.pop("credential_files"), "uncertain")
        self.assertEqual(set(states.values()), {"removed"})
        ChannelValidator().validate_result("app", "teardown", result)

    def test_a_failed_stop_is_reported_not_hidden(self):
        result = self.witness(stop=lambda: False).run("client")
        self.assertFalse(result["stopped"])
        result = self.witness(stop=lambda: 1 / 0).run("client")
        self.assertFalse(result["stopped"])

    def item(self, name, role="client", **over):
        return self.witness(role, **over).run(role)["items"][name]["state"]

    def test_process_uncertain_paths(self):
        make_proc(self.proc, 50, uid=4001)                      # a leftover consumer-owned process
        self.assertEqual(self.item("processes"), "uncertain")
        os.rename(f"{self.proc}/50", f"{self.proc}/51")
        (Path(self.proc) / "51" / "status").write_text("Uid:\t99\t99\t99\t99\n")
        (Path(self.proc) / "51" / "cmdline").write_bytes(b"python\0-m\0dincharya.personal_service")
        self.assertEqual(self.item("processes"), "uncertain")  # worker marker
        (Path(self.proc) / "51" / "cmdline").write_bytes(b"sleep")
        self.assertEqual(self.item("processes"), "removed")    # unrelated process is fine
        os.symlink(f"{self.stage}/bot-token", f"{self.proc}/51/fd/0")
        self.assertEqual(self.item("processes"), "uncertain")  # holds a staged path
        os.unlink(f"{self.proc}/51/fd/0")
        os.symlink(f"{self.stage}/bot-token (deleted)", f"{self.proc}/51/fd/0")
        self.assertEqual(self.item("processes"), "uncertain")  # holds a deleted staged inode
        os.unlink(f"{self.proc}/51/fd/0")
        make_proc(self.proc, 60, uid=0, fd_readable=False)
        self.assertEqual(self.item("processes"), "uncertain")  # root process whose descriptors cannot be proven
        make_proc(self.proc, 61, uid=0, kthread=True, fd_readable=False)
        os.rename(f"{self.proc}/60", f"{self.proc}/60.gone")
        self.assertEqual(self.item("processes"), "removed")    # kernel threads are skipped; non-pid names ignored

    def test_process_scan_without_a_readable_process_table_is_uncertain(self):
        self.assertEqual(self.item("processes", proc_root=str(self.root / "missing")), "uncertain")
        self.assertEqual(self.witness(proc_root=str(self.root / "missing")).run("client")["items"]["processes"]["scanned"], 0)

    def test_the_agent_itself_holding_a_staged_file_is_uncertain(self):
        shutil_target = f"{self.stage}/mtproto-session"
        os.symlink(shutil_target, f"{self.proc}/{os.getpid()}/fd/3")
        self.assertEqual(self.item("processes"), "uncertain")

    def test_credential_file_uncertain_paths(self):
        stage_client(self.stage)
        with patch("tools.uat.isolated.vm.guest_witness.os.unlink", side_effect=PermissionError):
            self.assertEqual(self.item("credential_files"), "uncertain")
        self.assertTrue(os.path.exists(f"{self.stage}/mtproto-session"))   # was overwritten even though unlink failed
        self.assertEqual(Path(f"{self.stage}/mtproto-session").read_bytes().strip(b"\0"), b"")
        os.unlink(f"{self.stage}/mtproto-session")
        os.unlink(f"{self.stage}/mtproto-api")
        write(f"{self.stage}/unexpected", "x")
        self.assertEqual(self.item("credential_files"), "uncertain")      # leftover entry
        os.unlink(f"{self.stage}/unexpected")
        os.symlink("/etc/hostname", f"{self.stage}/mtproto-api")
        self.assertEqual(self.item("credential_files"), "uncertain")      # not a regular file: never followed
        self.assertTrue(os.path.islink(f"{self.stage}/mtproto-api"))

    def test_storage_proof_is_the_mount_table_swap_and_an_exact_inventory_not_file_names(self):
        self.assertEqual(self.item("temporary_storage"), "removed")
        for name in ("deep/er/bot-token", "deep/api_hash.txt", "renamed-copy.bin"):     # any name in a strict root
            write(f"{self.tmpfs}/{name}", "x")
            self.assertEqual(self.item("temporary_storage"), "uncertain", name)
            self.assertEqual(self.item("session_persistence"), "uncertain", name)
            shutil.rmtree(f"{self.tmpfs}/deep", ignore_errors=True)
            os.unlink(f"{self.tmpfs}/renamed-copy.bin") if name == "renamed-copy.bin" else None
        self.assertEqual(self.item("session_persistence"), "removed")
        write(f"{self.persist}/telegram.session", "x")             # a read-only mount that already holds a file
        self.assertEqual(self.item("persistent_copies"), "uncertain")
        self.assertEqual(self.item("session_persistence"), "uncertain")
        os.unlink(f"{self.persist}/telegram.session")
        self.assertEqual(self.item("persistent_copies"), "removed")
        write(f"{self.root}/swaps", "Filename\tType\tSize\tUsed\tPriority\n/dev/vda2\tpartition\t1\t0\t-2\n")
        self.assertEqual(self.item("temporary_storage"), "uncertain")
        write(f"{self.root}/swaps", "Filename\tType\tSize\tUsed\tPriority\n")
        write(f"{self.root}/mountinfo", "1 0 8:1 / / rw - ext4 /dev/sda1 rw\n")      # nothing is memory-backed or read-only
        for name in ("temporary_storage", "session_persistence", "persistent_copies"):
            self.assertEqual(self.item(name), "uncertain", name)

    def test_unreadable_or_oversized_roots_are_uncertain_not_clean(self):
        self.assertEqual(self.item("temporary_storage", tmpfs_roots=(self.tmpfs + "/nope",)), "removed")   # absent root
        write(f"{self.root}/file", "x")
        self.assertEqual(self.item("temporary_storage", tmpfs_roots=(f"{self.root}/file",)), "uncertain")
        with patch("tools.uat.isolated.vm.guest_witness.MAX_ENTRIES", 1):
            write(f"{self.tmpfs}/a", "x")
            self.assertEqual(self.item("temporary_storage"), "uncertain")
        with patch("tools.uat.isolated.vm.guest_witness.os.scandir", side_effect=PermissionError):
            self.assertEqual(self.item("persistent_copies"), "uncertain")
        self.assertEqual(self.item("temporary_storage", mountinfo=f"{self.root}/missing"), "uncertain")

    def test_core_dump_uncertain_paths(self):
        self.assertEqual(self.item("core_dumps"), "removed")
        self.assertEqual(self.item("core_dumps", getrlimit=lambda _w: (0, 10)), "uncertain")
        write(f"{self.sys}/kernel/core_pattern", "core\n", 0o644)
        self.assertEqual(self.item("core_dumps"), "uncertain")
        write(f"{self.sys}/kernel/core_pattern", "|/bin/false\n", 0o644)
        write(f"{self.sys}/fs/suid_dumpable", "2\n", 0o644)
        self.assertEqual(self.item("core_dumps"), "uncertain")
        self.assertEqual(self.item("core_dumps", sys_root=str(self.root / "missing")), "uncertain")
        self.assertEqual(self.item("core_dumps", unit_show=None), "uncertain")      # no per-unit historical evidence

    def test_consumer_uids_skip_unknown_names(self):
        class Entry:
            pw_uid = 7

        def lookup(name):
            if name == "known":
                return Entry
            raise KeyError(name)

        self.assertEqual(guest_witness.consumer_uids(("known", "unknown"), lookup), (7,))


class TeardownProtocol(unittest.TestCase):
    def good(self, role="app"):
        item = {"state": "removed", "scanned": 3}
        return {"role": role, "stopped": True, "items": {name: dict(item) for name in proto.TEARDOWN_ITEMS}}

    def test_both_schemas_accept_the_exact_command_and_nothing_extra(self):
        for role in ("app", "client"):
            request = proto.request(role, "teardown", {}, timeout_s=5)
            self.assertEqual(proto.validate_request(request)["command"], "teardown")
            ChannelValidator().validate_request(role, "teardown", {})
            self.assertEqual(ChannelValidator().validate_result(role, "teardown", self.good(role)), self.good(role))
            with self.assertRaises(ProtocolError):
                proto.request(role, "teardown", {"force": True}, timeout_s=5)

    def test_malformed_results_are_refused(self):
        def mutate(f):
            result = self.good()
            f(result)
            return result

        bad = [mutate(lambda r: r.update(role="client")),
               mutate(lambda r: r.update(stopped=1)),
               mutate(lambda r: r.update(extra=True)),
               mutate(lambda r: r.pop("stopped")),
               mutate(lambda r: r["items"].pop("core_dumps")),
               mutate(lambda r: r["items"].update(other={"state": "removed", "scanned": 1})),
               mutate(lambda r: r["items"]["processes"].update(state="clean")),
               mutate(lambda r: r["items"]["processes"].update(scanned=0)),                 # removed without evidence
               mutate(lambda r: r["items"]["processes"].update(scanned=True)),
               mutate(lambda r: r["items"]["processes"].update(scanned=-1)),
               mutate(lambda r: r["items"]["processes"].update(scanned=10**9)),
               mutate(lambda r: r["items"]["processes"].update(note="x")),
               mutate(lambda r: r["items"].update(processes="removed")),
               [], None, "removed"]
        for result in bad:
            with self.subTest(result), self.assertRaises(ProtocolError):
                ChannelValidator().validate_result("app", "teardown", result)
        uncertain = self.good()
        uncertain["items"]["processes"] = {"state": "uncertain", "scanned": 0}
        ChannelValidator().validate_result("app", "teardown", uncertain)
        with self.assertRaises(GuestOutcome):
            ChannelValidator().validate_result("app", "teardown", {"error": "uncertain"})


# --- app components -----------------------------------------------------------------------------------------------------------
CONFIG = {"version": 1, "role": "app", "virtual": "10.0.2.100", "port": 443, "control_port": "c", "credential_device": "d",
          "stage_dir": "/run/s", "bot_id": 1, "bot_username": "b", "bot_api_host": "api.telegram.org",
          "evidence_login": provision.EVIDENCE_LOGIN, "evidence_socket_dir": "/var/run/postgresql",
          "evidence_database": provision.EVIDENCE_DATABASE}


def snapshot_with_reservation(extra=None):
    snap = base.empty_snapshot(777)
    occurrence, slot = str(uuid4()), 5
    snap["occurrence"] = [{"id": occurrence, "rule": RULE, "starts": "2026-12-10 12:00:00+00", "enabled": True}]
    snap["slot"] = [{"id": slot, "occurrence": occurrence, "minutes": 0, "due": 1.0, "state": "sending", "attempts": 1,
                     "chat": base.USER, "message": None}]
    snap["attempt"] = [{"token": LEASE, "slot_id": slot, "outcome": None, "chat": base.USER, "message": None}]
    snap["delivery_reservation"] = [{"operation": OPERATION, "rule": RULE, "starts": "2026-12-10 12:00:00+00",
                                     "minutes": 0, "attempt": 1, "lease": LEASE, "intent_sha256": "a" * 64}]
    return snap | (extra or {})


class FakePsql:
    def __init__(self, snapshot=None, *, routes=None, identity=None, returncode=0, login=None):
        self.snapshot = base.empty_snapshot(9) if snapshot is None else snapshot
        self.routes = routes or {"conflict_router": True, "gregorian": True}
        self.identity = identity or DATABASE
        self.returncode, self.calls = returncode, []
        self.login = login or provision.EVIDENCE_LOGIN

    def __call__(self, argv, *, input, timeout, env):
        self.calls.append((list(argv), input, timeout, dict(env)))
        if self.returncode:
            return guest_adapters.Completed(self.returncode, "")
        if input.startswith("SELECT system_identifier"):
            return guest_adapters.Completed(0, self.identity + "\n")
        value = self.routes if "to_regprocedure" in input else self.snapshot
        text = json.dumps(value, indent=1)                       # multi-line like json_agg output
        return guest_adapters.Completed(0, f"{self.identity}|{self.login}|on\n{text}\n")


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


class AppConfigTree(Tree):
    def setUp(self):
        super().setUp()
        self.config_path = str(self.root / "agent.json")
        write(self.config_path, json.dumps(CONFIG), 0o644)
        self.config = guest_adapters.load_app_config(self.config_path)
        self.clock = Clock()
        self.psql = FakePsql()


class Reader(AppConfigTree):
    def cluster(self):
        lock_dir = self.root / "pg"
        lock_dir.mkdir(exist_ok=True)
        write(lock_dir / ".s.PGSQL.5432.lock", "4321\n/data\n", 0o644)
        if not (Path(self.proc) / "4321").exists():
            make_proc(self.proc, 4321, ticks=555)
        config = guest_adapters.AppConfig(self.config.login, str(lock_dir), self.config.database, self.config.bot_api_host)
        return guest_adapters.PostgresCluster(config, self.psql, proc_root=self.proc, monotonic=self.clock)

    def reader(self, **kw):
        return guest_adapters.EvidenceReader(self.config, self.psql, self.cluster(), guest_adapters.ReminderWorker(
            proc_root=self.proc), guest_adapters.GuestTransportWitness(lambda r: None), monotonic=self.clock, **kw)

    def test_config_is_validated(self):
        self.assertEqual(self.config.login, provision.EVIDENCE_LOGIN)
        for mutate in (lambda c: c.update(role="client"), lambda c: c.pop("bot_api_host"),
                       lambda c: c.update(evidence_socket_dir="relative"), lambda c: c.update(extra=1)):
            bad = dict(CONFIG)
            mutate(bad)
            write(self.config_path, json.dumps(bad), 0o644)
            with self.assertRaises(Refused):
                guest_adapters.load_app_config(self.config_path)
        with self.assertRaises(Refused):
            guest_adapters.load_app_config(str(self.root / "missing.json"))

    def test_reader_runs_only_pinned_statements_read_only_over_the_socket(self):
        reader = self.reader()
        value = reader.read("snapshot", 110.0)
        self.assertEqual(value["cursor"], 9)
        self.assertEqual(reader.read("routes", 110.0), {"conflict_router": True, "gregorian": True})
        argv, script, timeout, env = self.psql.calls[-1]
        self.assertEqual(argv, guest_adapters.psql_argv(self.config))
        self.assertEqual(argv[0], "/usr/bin/psql")
        self.assertNotIn("shell", " ".join(argv))
        self.assertIn(self.config.socket_dir, argv)
        self.assertIn("READ ONLY", script)
        self.assertEqual(set(env), {"PATH", "PGCONNECT_TIMEOUT", "PGAPPNAME"})            # no password in the environment
        self.assertTrue(all(a not in script for a in ("INSERT", "UPDATE ", "DELETE", "DROP")))
        for statement in ("SELECT 1", "", "snapshot; DROP TABLE x", None):
            with self.assertRaises(Refused):
                reader.read(statement, 110.0)

    def test_reader_refuses_wrong_boundary_failures_and_expired_deadline(self):
        for psql in (FakePsql(login="postgres"), FakePsql(returncode=1)):
            self.psql = psql
            with self.assertRaises((Refused, KeyError, ValueError)):
                self.reader().read("snapshot", 110.0)
        self.psql = FakePsql(snapshot={"cursor": 1})                                       # wrong snapshot shape
        with self.assertRaises(receipts.BindingFailed):
            self.reader().read("snapshot", 110.0)
        self.psql = FakePsql()
        with self.assertRaises(TimeoutError):
            self.reader().read("snapshot", 100.0)
        self.psql.identity = "5"                                                            # cluster id differs from the read
        reader = self.reader()
        real = self.psql.__call__

        def switching(argv, *, input, timeout, env):
            result = real(argv, input=input, timeout=timeout, env=env)
            if not input.startswith("SELECT system_identifier"):
                return guest_adapters.Completed(0, result.stdout.replace("5|", "6|", 1))
            return result

        reader.runner = switching
        with self.assertRaises(Refused):
            reader.read("snapshot", 110.0)

    def test_journal_check_is_applied_to_snapshots_when_custody_is_provided(self):
        seen = []
        self.reader(journal_check=seen.append).read("snapshot", 110.0)
        self.assertEqual(len(seen), 1)

    def test_status_reports_typed_facts(self):
        reader = self.reader()
        reader.witness.observe_update({"update_id": 5, "kind": "message", "from_id": 1, "chat_id": 1, "message_id": 2,
                                       "text": "hi", "date": 1.0, "data": None})
        status = reader.status(110.0)
        self.assertEqual(status["cursor"], 9)
        self.assertEqual((status["app"], status["worker"]), ("stopped", "stopped"))
        self.assertEqual(len(status["updates"]), 1)
        proto.validate_result("app", "status", status)

    def test_cluster_identity_and_refusals(self):
        cluster = self.cluster()
        self.assertEqual(cluster.identity(), {"system_id": DATABASE, "postmaster_pid": 4321, "postmaster_start_ticks": 555})
        os.unlink(Path(cluster.config.socket_dir) / ".s.PGSQL.5432.lock")
        with self.assertRaises(Refused):
            cluster.identity()
        write(Path(cluster.config.socket_dir) / ".s.PGSQL.5432.lock", "not-a-pid\n", 0o644)
        with self.assertRaises(Refused):
            cluster.identity()
        self.psql.identity = "abc"
        with self.assertRaises(Refused):
            cluster.system_id()

    def test_reservations_come_from_the_snapshot_and_refuse_ambiguity(self):
        self.psql = FakePsql(snapshot_with_reservation())
        reader = self.reader()
        reservations = guest_adapters.SnapshotReservations(reader, reader.cluster, monotonic=self.clock)
        found = reservations.reservation(RULE)
        self.assertEqual((found["database"], found["slot"], found["attempt"], found["operation"], found["lease_token"]),
                         (DATABASE, 5, 1, OPERATION, LEASE))
        proto.lease_fact(found["lease"])
        self.assertIsNone(reservations.reservation(str(uuid4())))
        two = snapshot_with_reservation()
        two["delivery_reservation"].append(dict(two["delivery_reservation"][0], operation=str(uuid4())))
        self.psql.snapshot = two
        self.assertIsNone(reservations.reservation(RULE))
        zero = snapshot_with_reservation()
        zero["slot"][0]["attempts"] = 0
        self.psql.snapshot = zero
        self.assertIsNone(reservations.reservation(RULE))


class WorkerAndWitness(AppConfigTree):
    def setUp(self):
        super().setUp()
        self.killed_signals = []
        self.child = None

    def spawn(self, argv, **kw):
        self.assertEqual(argv, list(guest_adapters.WORKER_ARGV))
        self.assertIs(kw["shell"], False)
        self.assertEqual(kw["stdout"], subprocess.DEVNULL)
        self.assertNotIn("TOKEN", "".join(kw["env"]))
        make_proc(self.proc, 4242, ticks=777)

        class Child:
            pid, returncode, stdin = 4242, None, io.BytesIO()

            def poll(inner):
                return inner.returncode

            def wait(inner, timeout=None):
                if inner.returncode is None:
                    raise subprocess.TimeoutExpired("w", timeout)
                return inner.returncode

        self.child = Child()
        return self.child

    def kill(self, pid, sig):
        self.killed_signals.append((pid, sig))
        if self.child.returncode is None and not getattr(self, "immortal", False):
            self.child.returncode = -int(sig)
            import shutil
            shutil.rmtree(f"{self.proc}/{pid}")

    def worker(self):
        return guest_adapters.ReminderWorker(spawn=self.spawn, kill=self.kill, proc_root=self.proc, wall=self.clock)

    def test_start_identity_kill_and_state(self):
        worker = self.worker()
        self.assertEqual(worker.worker_state(), "stopped")
        self.assertEqual(worker.start(), {"pid": 4242, "start_ticks": 777})
        with self.assertRaises(Refused):
            worker.start()
        self.assertEqual(worker.worker_state(), "running")
        for pid, ticks in ((1, 777), (4242, 1)):
            with self.assertRaises(GuestOutcome):
                worker.kill(pid, ticks)
        self.assertEqual(self.killed_signals, [])
        self.assertEqual(worker.kill(4242, 777), {"gone": True, "wall": 100.0})
        self.assertEqual(self.killed_signals[0][1].name, "SIGKILL")
        self.assertEqual((worker.worker_state(), worker.app_state()), ("killed", "killed"))
        with self.assertRaises(GuestOutcome):
            worker.current()
        with self.assertRaises(GuestOutcome):
            worker.kill(4242, 777)

    def test_a_worker_that_does_not_die_is_reported_not_gone(self):
        worker = self.worker()
        worker.start()
        self.immortal = True
        with patch("tools.uat.isolated.vm.guest_adapters.KILL_WAIT_S", 0.0):
            self.assertFalse(worker.kill(4242, 777)["gone"])
            self.assertFalse(worker.stop())

    def test_stop_terminates_then_closes(self):
        worker = self.worker()
        self.assertTrue(worker.stop())                          # never started: nothing to stop
        worker = self.worker()
        worker.start()
        self.assertTrue(worker.stop())
        self.assertEqual(self.killed_signals[0][1].name, "SIGTERM")
        self.assertEqual(worker.worker_state(), "stopped")

    def test_witness_and_controller_produce_the_exact_unknown_outcome_window(self):
        worker = self.worker()
        worker.start()
        reservation = {"database": DATABASE, "slot": 5, "attempt": 1, "operation": OPERATION, "lease_token": LEASE,
                       "lease": {"slot": 5, "attempts": 1, "state": "sending", "attempt_rows": 1, "attempt_tokens": [LEASE],
                                 "operations": [OPERATION], "reservations": 1, "reservation_ops": [OPERATION]},
                       "transport": {"chat_id": base.USER, "text_sha256": __import__("hashlib").sha256(b"reminder text").hexdigest()}}
        witness = guest_adapters.GuestTransportWitness(lambda rule: reservation, wall=self.clock)
        cluster = type("C", (), {"identity": lambda s: {"system_id": DATABASE, "postmaster_pid": 11,
                                                         "postmaster_start_ticks": 5}})()
        reservations = type("R", (), {"reservation": lambda s, rule: reservation})()
        fenced = []
        fencer = type("F", (), {"quarantine": lambda s, h: fenced.append(h) or {"quarantined": True, "worker_fenced": True}})()
        controller = fault_controller.WorkerFaultController(witness, worker, cluster, reservations, fencer,
                                                            mono=self.clock, wall=self.clock)
        self.assertIsNone(controller.handoff())
        controller.handle("arm-fault", {"kind": "kill-application", "rule": RULE}, 0)
        with self.assertRaises(Refused):
            witness.arm(RULE)
        witness.observe_request("sendMessage", base.USER, "reminder text")
        self.assertIsNone(controller.handoff())                                           # no acknowledgement yet
        self.assertTrue(witness.observe_response(901, 99.0))                              # response is withheld
        handoff = controller.handoff()
        self.assertTrue(handoff["settlement_barrier_held"] and handoff["worker_pid"] == 4242)
        self.assertEqual(witness.sent_fact()["message_id"], 901)
        self.assertEqual(witness.sent_facts(), [])
        with self.assertRaises(GuestOutcome):
            controller.handle("kill-worker", {"rule": RULE, "witness_id": "0" * 32}, 0)
        killed = controller.handle("kill-worker", {"rule": RULE, "witness_id": handoff["witness_id"]}, 0)
        self.assertTrue(killed["verified"])
        proto.validate_result("app", "kill-worker", killed)
        ChannelValidator().validate_result("app", "kill-worker", killed)
        fault_barrier.require_unknown_window(killed["witness"]["events"], handoff, killed["killed_wall"])
        recovered = controller.handle("recover", {"kind": "kill-application", "rule": RULE, "grant_sha256": "a" * 64}, 0)
        self.assertTrue(recovered["verified"])
        self.assertEqual(witness.events()[-1]["kind"], "barrier-released")
        self.assertTrue(witness.released)
        self.assertEqual(len(fenced), 1)

    def test_ordinary_sends_are_recorded_not_held_and_unreserved_sends_are_never_held(self):
        witness = guest_adapters.GuestTransportWitness(lambda rule: None, wall=self.clock)
        witness.observe_request("sendMessage", base.USER, "hello")
        self.assertFalse(witness.observe_response(5, 1.0))
        self.assertEqual(witness.sent_facts()[0]["text_sha256"], __import__("hashlib").sha256(b"hello").hexdigest())
        witness.arm(RULE)                                        # armed but no reservation exists: still forwarded
        witness.observe_request("sendMessage", base.USER, "other")
        self.assertFalse(witness.observe_response(6, 2.0))
        with self.assertRaises(Refused):
            witness.observe_response(7, 3.0)                     # a response needs its request
        with self.assertRaises(GuestOutcome):
            witness.record("kill-issued", pid=0, start_ticks=0, wall=1.0)
        witness.observe_update({"update_id": 5, "kind": "message", "from_id": 1, "chat_id": 1, "message_id": 2,
                                "text": "hi", "date": 1.0, "data": None})
        with self.assertRaises(Refused):
            witness.observe_update({"update_id": 5, "kind": "message", "from_id": 1, "chat_id": 1, "message_id": 2,
                                    "text": "hi", "date": 1.0, "data": None})
        with self.assertRaises(ProtocolError):
            witness.observe_update({"update_id": 6})

    def test_fencer_quarantines_through_the_reviewed_journal_store(self):
        calls = []

        class Info:
            transaction_status = 0

        class Connection:
            autocommit, info, closed = True, Info(), False

            def __init__(inner, row, answer):
                inner.row, inner.answer = row, answer

            def execute(inner, statement, args=()):
                calls.append((statement, args))
                answer = inner.row if "journal_delivery_reservation" in statement else inner.answer

                class Result:
                    def fetchone(_):
                        return answer
                return Result()

            def close(inner):
                inner.closed = True

        handoff = {"database": DATABASE, "rule": RULE, "slot": 5, "attempt": 1, "operation": OPERATION,
                   "worker_pid": 4242, "worker_start_ticks": 777, "lease_token": LEASE, "witness_id": "e" * 32,
                   "transport_handoff": True, "settlement_barrier_held": True, "durable_settlement": False}
        worker = self.worker()
        worker.start()
        epoch = str(uuid4())
        connection = Connection((epoch, "2026-12-10T12:00:00Z", 0), (True,))
        fencer = guest_adapters.JournalFencer(lambda: connection, worker)
        self.assertEqual(fencer.quarantine(handoff), {"quarantined": True, "worker_fenced": False})   # worker still alive
        self.assertEqual(calls[-1], ("SELECT beta.journal_test_quarantine(%s,%s)", (epoch, LEASE)))
        self.assertTrue(connection.closed)
        worker.stop()
        self.assertEqual(fencer.quarantine(handoff), {"quarantined": True, "worker_fenced": True})
        refused = Connection((epoch, "2026-12-10T12:00:00Z", 0), (False,))
        self.assertEqual(guest_adapters.JournalFencer(lambda: refused, worker).quarantine(handoff)["quarantined"], False)
        with self.assertRaises(Refused):
            guest_adapters.JournalFencer(lambda: Connection(None, (True,)), worker).quarantine(handoff)


# --- client adapter and the module surface --------------------------------------------------------------------------------------
class FakeClientAdapter(UserClientAdapter):
    def __init__(self):
        self.disconnected = 0

    def disconnect(self):
        self.disconnected += 1
        return True          # TC03-B: a stop is only a stop when the component says so (None is no answer)


class Surface(WorkerAndWitness):
    def adapters(self, **over):
        args = dict(runner=self.psql, spawn=self.spawn, kill=self.kill, config_path=self.config_path, proc_root=self.proc,
                    wall=self.clock, monotonic=self.clock, connect_worker=lambda: None,
                    getpwnam=lambda name: (_ for _ in ()).throw(KeyError(name)),
                    teardown_roots=self.storage_roots())
        return guest_adapters.Adapters(**(args | over))

    def stage_app(self):
        write(f"{self.stage}/bot-token", "123456:" + "A" * 35)

    def test_module_surface_and_constants_match_provisioning(self):
        self.assertTrue(callable(guest_adapters.ADAPTERS.app) and callable(guest_adapters.ADAPTERS.client)
                        and callable(guest_adapters.ADAPTERS.teardown))
        self.assertIs(guest_native.load_adapters(), guest_adapters.ADAPTERS)
        self.assertEqual(guest_adapters.GUEST_CONFIG, provision.GUEST_CONFIG)
        self.assertEqual((guest_adapters.AGENT_USER, guest_adapters.WORKER_USER), (provision.AGENT_USER, provision.WORKER_USER))
        self.assertEqual((guest_main.CREDENTIAL_DEVICE, guest_main.STAGE_DIRECTORY),
                         (provision.GUEST_CREDENTIAL_DEVICE, provision.STAGE_DIR))
        self.assertEqual(guest_native.STAGE_DIR, provision.STAGE_DIR)
        self.assertEqual(set(CONFIG), guest_adapters.APP_CONFIG_KEYS)
        self.assertEqual(set(provision.guest_files("app", provision_config()) and
                             json.loads(next(f for f in provision.guest_files("app", provision_config())
                                             if f.path == provision.GUEST_CONFIG).content)), guest_adapters.APP_CONFIG_KEYS)

    def test_app_components_are_exactly_the_reviewed_set_and_the_worker_is_started(self):
        parts = self.adapters().app(self.stage)
        self.assertEqual(set(parts), guest_native.APP_COMPONENTS)
        self.assertEqual(parts["process"].current()["pid"], 4242)
        self.assertEqual(self.psql.calls, [])                                               # constructing opens no database

    def test_a_worker_that_cannot_start_refuses_the_whole_handler(self):
        def failing(*a, **k):
            raise OSError("no")
        with self.assertRaises(Refused):
            self.adapters(spawn=failing).app(self.stage)
        self.stage_app()
        self.assertIsNone(guest_native.handler_for("app", stage_dir=self.stage, loader=lambda: self.adapters(spawn=failing)))

    def test_build_handler_accepts_both_roles_and_handler_for_returns_real_handlers(self):
        self.stage_app()
        app = guest_native.handler_for("app", stage_dir=self.stage, loader=self.adapters)
        self.assertIsInstance(app, AppAgent)
        self.assertGreater(app.handle("clock", {}, timeout=5)["wall"], 1e9)
        os.unlink(f"{self.stage}/bot-token")
        self.assertIsNone(guest_native.handler_for("app", stage_dir=self.stage, loader=self.adapters))   # not staged
        stage_client(self.stage)
        client = guest_native.handler_for("client", stage_dir=self.stage, loader=self.adapters)
        self.assertIsInstance(client, agent_client.ClientAgent)
        self.assertIsNone(guest_native.handler_for("client", stage_dir=self.stage, loader=lambda: None))   # adapters absent
        self.assertNotIn("telethon", sys.modules)

    def test_client_builds_the_reviewed_telethon_adapter_without_importing_telethon(self):
        stage_client(self.stage)
        adapter = self.adapters().client(self.stage)
        self.assertIsInstance(adapter, TelethonUserClient)
        self.assertIsNone(adapter.client)
        self.assertEqual((adapter.session.dc_id, adapter.session.server_address), (2, "149.154.167.51"))
        self.assertEqual(adapter.mtproto.api_id, 4242)
        self.assertNotIn(API_HASH, repr(adapter.mtproto))
        self.assertNotIn(API_HASH, repr(adapter.session))
        self.assertNotIn("telethon", sys.modules)

    def test_client_refuses_unsafe_or_malformed_material_without_echoing_it(self):
        cases = {"mode": lambda: os.chmod(f"{self.stage}/mtproto-api", 0o444),
                 "symlink": lambda: (os.unlink(f"{self.stage}/mtproto-api"), os.symlink("/etc/hostname", f"{self.stage}/mtproto-api")),
                 "api json": lambda: write(f"{self.stage}/mtproto-api", json.dumps({"api_id": 1, "api_hash": API_HASH.upper()})),
                 "api keys": lambda: write(f"{self.stage}/mtproto-api", json.dumps({"api_id": 1, "api_hash": API_HASH, "x": 1})),
                 "api text": lambda: write(f"{self.stage}/mtproto-api", SECRET_BYTES),
                 "not sqlite": lambda: write(f"{self.stage}/mtproto-session", SECRET_BYTES),
                 "bad dc": lambda: write(f"{self.stage}/mtproto-session", session_bytes(dc=9)),
                 "bad address": lambda: write(f"{self.stage}/mtproto-session", session_bytes(address="telegram.org")),
                 "short key": lambda: write(f"{self.stage}/mtproto-session", session_bytes(key=SECRET_BYTES)),
                 "empty": lambda: write(f"{self.stage}/mtproto-session", b""),
                 "missing": lambda: os.unlink(f"{self.stage}/mtproto-session")}
        for name, tamper in cases.items():
            with self.subTest(name):
                for entry in list(os.scandir(self.stage)):
                    os.unlink(entry.path)
                stage_client(self.stage)
                tamper()
                with self.assertRaises(Refused) as caught:
                    self.adapters().client(self.stage)
                text = str(caught.exception) + repr(caught.exception.args)
                for secret in (SECRET_BYTES.decode(), API_HASH, API_HASH.upper()):
                    self.assertNotIn(secret, text)

    def test_unapproved_endpoint_is_refused_by_the_reviewed_adapter(self):
        stage_client(self.stage, session=session_bytes(dc=2, address="1.2.3.4"))
        from tools.uat.isolated.telegram.userclient import DriverRefused
        with self.assertRaises(DriverRefused):
            self.adapters().client(self.stage)

    def test_teardown_through_both_handlers_is_typed_and_credential_free(self):
        self.stage_app()
        app = guest_native.handler_for("app", stage_dir=self.stage, loader=self.adapters)
        result = app.handle("teardown", {}, timeout=5)
        self.assertNotIn("error", result)
        self.assertTrue(result["stopped"])
        self.assertEqual({k: v["state"] for k, v in result["items"].items()},
                         {"processes": "removed", "credential_files": "removed", "temporary_storage": "removed",
                          "session_persistence": "removed", "persistent_copies": "removed", "core_dumps": "removed"})
        self.assertEqual(os.listdir(self.stage), [])
        self.assertNotIn("A" * 35, json.dumps(result))
        stage_client(self.stage)
        adapter = FakeClientAdapter()
        client = guest_native.build_handler("client", type("A", (), {"client": lambda s, d: adapter,
                                                                      "teardown": self.adapters().teardown})(),
                                            stage_dir=self.stage)
        result = client.handle("teardown", {}, timeout=5)
        self.assertEqual(adapter.disconnected, 1)
        self.assertTrue(result["stopped"])
        self.assertTrue(all(v["state"] == "removed" for v in result["items"].values()))
        self.assertEqual(client.handle_envelope(proto.request("client", "teardown", {}, timeout_s=5) | {"call": 3})
                         ["result"]["role"], "client")

    def test_teardown_is_refused_when_the_adapters_provide_no_witness(self):
        parts = self.adapters().app(self.stage)
        plain = type("A", (), {"app": lambda s, d: parts})()
        agent = guest_native.build_handler("app", plain, stage_dir=self.stage)
        self.assertEqual(agent.handle("teardown", {}, timeout=5), {"error": "refused"})
        client = guest_native.build_handler("client", type("A", (), {"client": lambda s, d: FakeClientAdapter()})(),
                                            stage_dir=self.stage)
        self.assertEqual(client.handle("teardown", {}, timeout=5), {"error": "refused"})

    def test_a_process_holding_the_stage_makes_the_handler_report_uncertain(self):
        self.stage_app()
        app = guest_native.handler_for("app", stage_dir=self.stage, loader=self.adapters)
        make_proc(self.proc, 77, uid=999, targets=(f"{self.stage}/bot-token",))
        self.assertEqual(app.handle("teardown", {}, timeout=5)["items"]["processes"]["state"], "uncertain")


def provision_config():
    from tools.uat.isolated.vm.provision import IdentityConfig
    return IdentityConfig(bot_id=1234567, bot_username="dincharya_test_bot", test_user_id=7654321, api_id=4242, mtproto_dc=2,
                          bot_api_host="api.telegram.org", bot_api_ipv4="149.154.167.220", mtproto_ipv4="149.154.167.51")


# --- stage CLI ---------------------------------------------------------------------------------------------------------------------
def disk(role, values):
    out = custody._MAGIC + struct.pack(">I", len(values))
    out += b"".join(struct.pack(">I", len(v)) for v in values)
    return (out + b"".join(values)).ljust(custody.CREDENTIAL_DISK_BYTES, b"\0")


class StageCli(Tree):
    class Entry:
        pw_gid = 4455

    def run_stage(self, argv, data, **kw):
        device = self.root / "device"
        if data is not None:
            write(device, data, 0o600)
        owners = []
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = guest_main.stage_main(argv, device=str(device), stage_dir=self.stage,
                                         chown=lambda fd, uid, gid: owners.append((uid, gid)),
                                         getpwuid=lambda uid: self.Entry)
        self.assertEqual((out.getvalue(), err.getvalue()), ("", ""))
        return code, owners

    def test_client_credentials_are_staged_as_private_files_and_only_names_are_reported(self):
        data = disk("client", [SECRET_BYTES, json.dumps({"api_id": 1, "api_hash": API_HASH}).encode()])
        code, owners = self.run_stage(["stage", "--role", "client", "--owner", "1234"], data)
        self.assertEqual(code, 0)
        self.assertEqual(sorted(os.listdir(self.stage)), ["mtproto-api", "mtproto-session"])
        self.assertEqual(Path(f"{self.stage}/mtproto-session").read_bytes(), SECRET_BYTES)
        self.assertEqual(os.stat(f"{self.stage}/mtproto-session").st_mode & 0o777, 0o400)
        self.assertEqual(owners, [(1234, 4455)] * 2)

    def test_blank_disk_is_a_normal_credential_free_boot(self):
        code, owners = self.run_stage(["stage", "--role", "app", "--owner", "1234"], b"\0" * 4096)
        self.assertEqual((code, owners, os.listdir(self.stage)), (0, [], []))

    def test_refusals_use_the_existing_exit_codes(self):
        data = disk("app", [b"123456:" + b"A" * 35])
        for argv in (["stage"], ["stage", "--role", "app"], ["stage", "--role", "other", "--owner", "1"],
                     ["stage", "--role", "app", "--owner", "0"], ["stage", "--role", "app", "--owner", "x"],
                     ["stage", "--role", "app", "--owner", "-1"], ["stage", "--role", "app", "--owner", "1", "x"],
                     ["stage", "--owner", "1", "--role", "app"]):
            with self.subTest(argv):
                self.assertEqual(self.run_stage(argv, data)[0], 64)
        self.assertEqual(os.listdir(self.stage), [])
        self.assertEqual(self.run_stage(["stage", "--role", "client", "--owner", "9"], data)[0], 65)      # other role's disk
        self.assertEqual(self.run_stage(["stage", "--role", "app", "--owner", "9"], b"junk" * 100)[0], 65)
        self.assertEqual(os.listdir(self.stage), [])

    def test_missing_device_or_stage_directory_is_unavailable(self):
        os.makedirs(self.root / "e", exist_ok=True)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(guest_main.stage_main(["stage", "--role", "app", "--owner", "9"], device=str(self.root / "none"),
                                                   stage_dir=self.stage, getpwuid=lambda uid: self.Entry), 69)
            write(self.root / "dev", disk("app", [b"123456:" + b"A" * 35]), 0o600)
            self.assertEqual(guest_main.stage_main(["stage", "--role", "app", "--owner", "9"], device=str(self.root / "dev"),
                                                   stage_dir=str(self.root / "missing"), getpwuid=lambda uid: self.Entry), 69)
            self.assertEqual(guest_main.stage_main(["stage", "--role", "app", "--owner", "9"], device=str(self.root / "dev"),
                                                   stage_dir=self.stage, getpwuid=lambda uid: (_ for _ in ()).throw(KeyError)), 69)
        self.assertEqual(out.getvalue(), "")

    def test_main_dispatches_stage_and_keeps_serve_exit_codes(self):
        self.assertEqual(guest_main.main(["stage", "--role", "app", "--owner", "1"], stager=lambda argv: 7), 7)
        self.assertEqual(guest_main.main(["stage"]), 64)
        for argv in ([], ["serve"], ["serve", "--role", "x"], ["serve", "--role"], ["other", "--role", "app"]):
            self.assertEqual(guest_main.main(argv), 64)
        self.assertEqual(guest_main.main(["serve", "--role", "app"], environ={}), 65)
        self.assertEqual(guest_main.main(["serve", "--role", "app"], environ={"CREDENTIALS_DIRECTORY": "/nonexistent"}), 65)


class NoCredentialLeak(unittest.TestCase):
    def test_telethon_is_never_imported_by_this_suite(self):
        self.assertNotIn("telethon", sys.modules)

    def test_no_credential_shaped_constants_in_the_new_modules(self):
        for module in (guest_adapters, guest_witness):
            text = Path(module.__file__).read_text()
            self.assertNotRegex(text, r"(?i)\b(secret|password|token|api_key)\s*=")


if __name__ == "__main__":
    unittest.main()
