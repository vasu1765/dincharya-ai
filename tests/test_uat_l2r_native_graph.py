"""L2R-NATIVE-COMPLETE-03: the whole native operation graph, offline.

`NativeVmOps` runs through the REAL `vmhost.OfflineJourney.run` and the REAL `vmhost.drive` prologue, over a fake host Runner and
temporary roots. The guest side of the control channel is the REAL `AppAgent` / `ClientAgent` built by
`guest_native.build_handler` from the real `guest_adapters.Adapters` class with every external effect faked (psql runner, root
guard, Telegram user client, forwarder bridge, process table). So every typed request and every typed result is validated by the
production protocol code in both directions. Only the 24-case executor is replaced (by a driver that exercises each typed command
and runs the Executor's real cleanup order). Nothing here starts QEMU, systemd, PostgreSQL, Docker or Telegram, nothing is written
outside the temporary root and no report is persisted: no result of this module is live evidence.
"""
from contextlib import contextmanager, redirect_stderr
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from tools.uat.isolated.telegram import e2e, receipts, userclient, vm_native, vmhost
from tools.uat.isolated.telegram import l2r_protocol as proto
from tools.uat.isolated.telegram.config import BOT_USERNAME
from tools.uat.isolated.vm import (Refused, ENVIRONMENT, ROLES, admission, canonical, channel, cleanup, credential_removal, digest,
                                   fault, guest_adapters, guest_guard, guest_main, guest_native, plan, provision)
from tools.uat.isolated.vm.custody import FIELDS
from tests import test_uat_l2r_native_adapter as na
from tests.test_uat_l2r_guest_adapters import LEASE, OPERATION, RULE as FAULT_RULE, snapshot_with_reservation
from uuid import uuid4
from tools.uat.isolated.vm import fault_barrier
from tests.test_uat_l2r_vm import NONCE, PINS, RAW, WALL, grant, invocations, successful_probes

DATABASE = "7123456789012345678"
BOT, USER = 7000000101, 7000000102
RULE = "11111111-2222-4333-8444-555555555555"
WORKER = {"pid": 4242, "start_ticks": 777}
DOCUMENTED_ORDER = ["media", "reserve_units", "probe", "verify_storage", "owner_sources", "verify_storage",
                    "owner_sources", "boot", "verify_live", "guest_utc", "guest_utc", "preflight", "application_stack",
                    "deny_pins", "stop_path", "host_fault_control", "database_id", "verified_source", "guest_utc",
                    "guest_utc", "postflight", "stop", "collect_evidence", "cleanup_record"]


class Psql:
    """The fake `psql` runner: the system identifier, and the pinned read-only evidence statements."""

    def __init__(self):
        self.calls = []
        self.snapshot = None            # a full snapshot dict (fault profiles); None keeps the empty one

    def __call__(self, argv, *, input, timeout, env):
        self.calls.append(input)
        if input.startswith("SELECT system_identifier"):
            return guest_adapters.Completed(0, DATABASE + "\n")
        header = f"{DATABASE}|{provision.EVIDENCE_LOGIN}|on\n"
        if "conflict_router" in input:
            return guest_adapters.Completed(0, header + json.dumps({"conflict_router": True, "gregorian": True}))
        value = self.snapshot if self.snapshot is not None else {**{table: [] for table in receipts.TABLES}, "cursor": 7}
        return guest_adapters.Completed(0, header + json.dumps(value))


class Guard:
    """The fake root guard: the worker is a row in a fake `/proc`; every call is recorded."""

    def __init__(self, proc):
        self.proc, self.calls = Path(proc), []

    def _stat(self):
        return self.proc / str(WORKER["pid"]) / "stat"

    def call(self, command, **args):
        self.calls.append(command)
        done = {"state": "removed", "scanned": 5}
        if command == "start-worker":
            self._stat().parent.mkdir(exist_ok=True)
            fields = ["S"] + ["0"] * 18 + [str(WORKER["start_ticks"])] + ["0"] * 5
            self._stat().write_text(f"{WORKER['pid']} (python3) " + " ".join(fields) + "\n")
            return dict(WORKER)
        if command in ("kill-worker", "stop-worker"):
            self._stat().unlink(missing_ok=True)
            return {"gone": True} if command == "kill-worker" else {"stopped": True}
        if command == "unstage":
            return {"credential_files": done}
        if command == "witness":
            return {"items": {name: dict(done) for name in proto.TEARDOWN_ITEMS}}
        raise guest_guard.GuardError("refused")


class User(userclient.UserClientAdapter):
    """The fake Telegram user client (the only thing Telethon would be)."""

    def __init__(self):
        self.disconnected = False
        self.sends = []

    def connect(self, timeout):
        pass

    def me(self, timeout):
        return userclient.Account(USER, False)

    def resolve_bot(self, username, timeout):
        return userclient.Account(BOT, True, BOT_USERNAME)

    def _row(self, number):
        return userclient.Row(number, False, BOT, USER, float(WALL), "synthetic reply", (("Yes", "yes"),), None, None, False)

    def send_text(self, text, timeout):
        self.sends.append(text)
        return 11, float(WALL)

    def click(self, message_id, data, timeout):
        return "synthetic answer"

    def fetch(self, min_id, limit, timeout):
        return [self._row(min_id + 1)]

    def fetch_ids(self, ids, timeout):
        return [self._row(i) if i != 99 else None for i in ids]

    def disconnect(self):
        self.disconnected = True
        return True          # TC03-B: a stop is only a stop when the component says so (None is no answer)


class Net:
    def attempt(self, kind, target):
        return "denied"


class Adapters(guest_adapters.Adapters):
    def client(self, stage_dir):
        return self.user


class Recorder:
    """Sits between the real dispatcher and the real agent: it records, never alters."""

    def __init__(self, role, handler, log):
        self.role, self.handler, self.log = role, handler, log

    def handle(self, command, args, *, timeout):
        self.log.append((self.role, command))
        return self.handler.handle(command, args, timeout=timeout)


class Ops(vm_native.NativeVmOps):
    """Records every public method the journey and `drive` call, in call order, then delegates."""
    log = None


def _recorded(name):
    def method(self, *args, **kwargs):
        self.log.append(name)
        return getattr(vm_native.NativeVmOps, name)(self, *args, **kwargs)
    return method


for _name in set(DOCUMENTED_ORDER):
    setattr(Ops, _name, _recorded(_name))


def tree_state(root, skip):
    state = {}
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__") and not d.startswith(".l2r-sup-")      # test_uat_l2r_supervisor
                   and os.path.join(base, d) != skip]
        for name in files:
            path = os.path.join(base, name)
            try:
                info = os.lstat(path)
            except OSError:
                continue
            state[path] = (info.st_mtime_ns, info.st_size)
    return state


class GraphBase(na.Base):
    RUN = "main"

    def setUp(self):
        super().setUp()
        self.order, self.bindings = [], []
        self.guest_log, self.ops_log, self.summary, self.tokens = [], [], None, {}
        raw = json.dumps({"bot_ids": [1], "user_ids": [2]}).encode()
        record = grant(self.RUN)
        record["binding"]["artifacts"]["deny_pins"] = sha256(raw).hexdigest()
        record["binding"]["bundle"] = digest(record["binding"]["artifacts"])
        record["binding"]["identities"] = {"bot_id": BOT, "test_user_id": USER}      # the driver refuses fixture identities
        body = canonical(record)
        self.item = admission.Admission(sha256(body).hexdigest(), NONCE, body, 10, 10 + ENVIRONMENT["run_seconds"][self.RUN],
                                        "9" * 32)
        self.ids = invocations(self.item)
        self.host = na.FakeHost(self)
        self.deny_raw = raw
        git = lambda *args: ("git", "-C", str(self.path / "repo"), *args)
        binding = self.item.binding
        self.host.stdout[git("rev-parse", "HEAD")] = binding["candidate"] + "\n"
        self.host.stdout[git("rev-parse", "HEAD^{tree}")] = binding["tree"] + "\n"
        self.host.stdout[git("status", "--porcelain", "--untracked-files=all")] = ""
        (self.proc / "sys" / "kernel").mkdir(parents=True)
        (self.proc / "sys" / "fs").mkdir(parents=True)
        (self.proc / "sys/kernel/core_pattern").write_text("|/bin/false\n")
        (self.proc / "sys/fs/suid_dumpable").write_text("0\n")
        os.symlink("/proc/self", self.proc / "self")       # read-only readlink of the inject directory descriptor
        self.t0 = self.clock()
        self.wall = lambda: float(WALL) + (self.clock() - self.t0)      # guest and host wall advance with the one fake clock
        self.build_guests()

    # ---- the guest side: real agents over fake adapters ---------------------------------------------------------------
    def build_guests(self):
        self.gproc, self.stage = self.path / "guestproc", self.path / "stage"
        for directory in (self.gproc, self.stage):
            directory.mkdir(mode=0o700)
        (self.gproc / "1").mkdir()
        (self.gproc / "1" / "comm").write_text("systemd\n")
        (self.gproc / "uptime").write_text("12.5 3.0\n")
        self.pg = self.path / "pg"
        self.pg.mkdir()
        (self.pg / ".s.PGSQL.5432.lock").write_text("4321\n/data\n")          # the postmaster of the disposable cluster
        (self.gproc / "4321").mkdir()
        (self.gproc / "4321" / "stat").write_text("4321 (postgres) " + " ".join(["S"] + ["0"] * 18 + ["555"] + ["0"] * 5) + "\n")
        config = {"version": 1, "role": "app", "virtual": "10.0.2.100", "port": 443, "control_port": "c",
                  "credential_device": "d", "stage_dir": str(self.stage), "bot_id": BOT, "bot_username": BOT_USERNAME,
                  "bot_api_host": "api.telegram.org", "evidence_login": provision.EVIDENCE_LOGIN,
                  "evidence_socket_dir": str(self.pg), "evidence_database": "d"}
        (self.path / "agent.json").write_text(json.dumps(config))
        self.psql, self.guard, self.user, self.bridges = Psql(), Guard(self.gproc), User(), []
        self.adapters = Adapters(runner=self.psql, guard=self.guard, config_path=str(self.path / "agent.json"),
                                 proc_root=str(self.gproc), wall=self.wall, monotonic=lambda: 5.0,
                                 bridge_factory=lambda witness: self.bridges.append(witness) or "bridge",
                                 connect_worker=lambda: self.journal(), probe_net=Net(),
                                 transport_intent_factory=guest_adapters._production_intent)
        self.adapters.user = self.user
        self.handlers = {role: Recorder(role, guest_native.build_handler(role, self.adapters, stage_dir=str(self.stage),
                                                                         wall=self.wall, monotonic=lambda: 5.0),
                                        self.guest_log) for role in ROLES}

    def journal(self):
        raise AssertionError("no journal connection expected in this profile")

    def dial(self, nonce, role, timeout):
        """The in-guest end of the run's authenticated stream: the key comes ONLY from the binding file the host wrote
        (delivered as the systemd credential), and everything that must precede a launch is checked at the moment of dialing."""
        base = self.path / "runtime" / nonce / role
        self.order.append(f"dial-{role}")
        for name in (*plan.MEDIA[:1], plan.MEDIA[2], plan.BINDING_FILE, "control/launch.json"):
            self.assertTrue((base / name).exists(), f"{name} must exist before the guest is dialed")
        credentials = self.path / f"credentials-{role}"
        credentials.mkdir(exist_ok=True)
        target = credentials / plan.RUN_BINDING
        if not target.exists():
            target.write_bytes((base / plan.BINDING_FILE).read_bytes())
            target.chmod(0o400)
        bound_nonce, key = guest_main.load_binding(str(credentials), role)
        self.assertEqual(bound_nonce, nonce)
        dispatcher = self.dispatchers.setdefault(role, channel.GuestDispatcher(channel.Frames(key, nonce, role),
                                                                                self.handlers[role]))

        class Loop:
            def __init__(inner):
                inner.reply, inner.closed = bytearray(), False

            def settimeout(inner, value):
                pass

            def sendall(inner, frame):
                inner.reply.extend(dispatcher.exchange(frame))

            def recv(inner, cap):
                chunk = bytes(inner.reply[:cap])
                del inner.reply[:cap]
                return chunk

            def close(inner):
                inner.closed = True

        return Loop()

    @contextmanager
    def opener(self, role):
        files, fds = {}, []
        try:
            for name, limit in FIELDS[role]:
                path = self.path / f"owner-{role}-{name}"
                path.write_bytes(f"synthetic-owner-fixture-{role}-{name}".encode())
                path.chmod(0o600)
                fds.append(os.open(path, os.O_RDONLY | os.O_CLOEXEC))
                files[name] = fds[-1]
            yield files
        finally:
            for fd in fds:
                os.close(fd)

    def graph_ops(self):
        options = dict(runtime_fd=self.runtime_fd, runtime_root=str(self.path / "runtime"), owner_uid=self.uid,
                       role_ids={"uids": dict.fromkeys(ROLES, self.uid), "gids": dict.fromkeys(ROLES, self.gid)},
                       repo=self.path / "repo", store_root=str(self.path), monotonic=self.clock, sleep=self.clock.sleep,
                       secret_factory=lambda: na.RUN_SECRET, chown=lambda p, u, g: self.chowned.append((str(p), u, g)),
                       owner_sources_opener=self.opener, read_bytes=lambda path: (provision.host_launcher(provision.HOST_LAUNCHERS[path]).encode()
                                                                if path in provision.HOST_LAUNCHERS else self.deny_raw),
                       cgroup_root=str(self.cgroup), proc_root=str(self.proc), dial=self.dial)
        ops = Ops(self.host, **options)
        ops.log = self.ops_log
        original = ops.reserve_units

        def reserve(admission_, units, end):
            found = original(admission_, units, end)
            for role in ROLES:
                self.socket_stub(role)
            self.host.probe_report = successful_probes(admission_, admission_.invocations(found))
            return found

        ops.reserve_units = reserve
        return ops

    def driven(self, result):
        self.driven_result = result
        return result

    # ---- the driver standing in for the 24-case executor ---------------------------------------------------------------
    def run_graph(self, driver=None):
        self.driver = driver or self.exercise
        return self._run_graph()

    def exercise(self, ports, manifest, repo, *, clocks, sleep):
        """Every typed command, then the Executor's own cleanup order (`finish`) and summary."""
        self.assertEqual(repo, self.path / "repo")
        call = lambda role, command, args={}: ports.call(role, command, args, 10)
        self.assertEqual(call("app", "cluster"), {"system_identifier": DATABASE})        # also read by the drive prologue
        for role in ROLES:
            self.assertEqual(set(call(role, "clock")), {"wall", "mono"})
            probed = call(role, "probe")
            self.assertEqual(set(probed["denials"]), set(proto.PROBE_DENIALS))
            self.assertTrue(all(value in proto.PROBE_STATES for value in probed["denials"].values()))
        self.assertEqual(call("app", "status")["app"], "running")
        self.assertEqual(call("app", "snapshot-sql", {"statement": "snapshot"})["value"]["cursor"], 7)
        self.assertEqual(call("app", "snapshot-sql", {"statement": "routes"})["value"],
                         {"conflict_router": True, "gregorian": True})
        with self.assertRaises(userclient.DriverRefused):      # the production source derives no exact identity: arming refused
            call("app", "arm-fault", {"kind": "kill-application", "rule": RULE, "chat": USER})
        with self.assertRaises(userclient.DriverRefused):      # no transport handoff exists: refused, never guessed
            call("app", "kill-worker", {"rule": RULE})
        with self.assertRaises(userclient.DriverRefused):
            call("app", "recover", {"kind": "kill-application", "rule": RULE, "grant_sha256": "e" * 64})
        self.assertEqual(call("client", "identity"), {"user_id": USER, "bot_id": BOT, "bot_username": BOT_USERNAME})
        self.assertEqual(call("client", "send", {"text": "synthetic text"})["message_id"], 11)
        self.assertEqual(call("client", "press", {"message_id": 11, "data": "yes"}),
                         {"answer": "synthetic answer", "platform_refused": False})
        self.assertEqual([r["id"] for r in call("client", "fetch", {"min_id": 3, "limit": 5})["rows"]], [4])
        self.assertEqual([r and r["id"] for r in call("client", "fetch", {"ids": [5, 99], "limit": 2})["rows"]], [5, None])
        self.assertTrue(ports.faults.control.pause(clocks.monotonic() + 30))      # host controls read their effect back
        self.assertTrue(ports.faults.control.resume(clocks.monotonic() + 30))
        executor = e2e.Executor(manifest, ports, ports.pins, tag="L2" + NONCE[:6], clock=lambda: clocks.sample().utc,
                                monotonic=ports.clock, sleep=sleep, deadline=ports.deadline, binding={}, expected_dates={})
        executor.finish()              # rules, stop, disconnect, teardown: the order `e2e` itself uses
        self.summary = executor.summary("main")
        self.tokens["live"] = ports.token
        return {"verdict": "GRAPH"}

    def _run_graph(self):
        ops = self.graph = self.graph_ops()
        clocks = fault.Clocks(self.clock, sample=lambda: fault.HostSample(self.wall(), self.clock(), self.clock()))
        self.journey = vmhost.OfflineJourney(ops, self.clock)
        original_binding = guest_main.write_binding

        def watch(path, role, nonce, secret):
            kind = "probe-binding" if f"/{plan.PROBE_DIR}/" in str(path) else "binding"
            if kind == "binding":
                self.order.append(f"binding-{role}")
            self.host.events.append(f"{kind}-{role}")
            self.bindings.append((kind, role, str(path), bytes(secret)))
            return original_binding(path, role, nonce, secret)

        with self.locked() as store, patch.object(
                vmhost.VmPorts, "execute", new=lambda ports, manifest, repo, *, clocks, sleep: self.driven(
                    self.driver(ports, manifest, repo, clocks=clocks, sleep=sleep))), \
                patch.object(guest_main, "write_binding", watch):
            try:
                try:
                    self.result = self.journey.run(store, self.item, RAW, clocks)
                except Refused as error:
                    # TC03-B: the offline artifacts can never prove G-1 complete, so the combined witness refuses to close
                    # the recovery fence; the driven journey result is still what the graph tests inspect.
                    self.close_refusal, self.result = str(error), self.driven_result
            finally:
                try:
                    cleanup.require_clear(store)
                    self.fence = "clear"
                except Exception:
                    self.fence = "open"
        return ops


class Graph(GraphBase):
    def test_graph_runs_in_the_documented_order_and_exercises_every_typed_command(self):
        before = tree_state(Path.cwd(), str(self.path))
        ops = self.run_graph()
        self.assertEqual(self.result, {"verdict": "GRAPH"})
        self.assertEqual(self.ops_log, DOCUMENTED_ORDER)
        self.assertEqual({(role, command) for role, command in self.guest_log},
                         {(role, command) for role, commands in proto.COMMANDS.items() for command in commands})
        # exactly the journey's own ops were called: nothing the journey never uses was needed
        self.assertTrue(isinstance(ops, vmhost.NativeOps) and self.tokens["live"] is vmhost.LIVE_TOKEN)
        self.assertEqual(self.fence, "open")            # TC03-B: no complete G-1 evidence, the fence stays open
        self.assertIn("recovery fence stays open", self.close_refusal)
        self.assertFalse((self.path / "runtime" / NONCE).exists())
        self.assertEqual(tree_state(Path.cwd(), str(self.path)), before)      # nothing outside the temporary root, no report

    def test_media_and_binding_precede_launch_and_dial(self):
        self.run_graph()
        events = self.host.events
        created = [i for i, text in enumerate(events) if " create " in f" {text} "]
        bound = [i for i, text in enumerate(events) if text.startswith("binding-")]
        probe_bound = [i for i, text in enumerate(events) if text.startswith("probe-binding-")]
        self.assertEqual(len(created), 4 + 6)       # real boot: overlay and evidence per role; probe: overlay, blank credential, evidence
        self.assertEqual([events[i] for i in bound], ["binding-app", "binding-client"])
        self.assertEqual([events[i] for i in probe_bound], ["probe-binding-app", "probe-binding-client"])
        launched = events.index(f"{plan.LAUNCHER} --probe --run")
        probe_created = [i for i in created if i < launched]
        self.assertEqual(len(probe_created), 6)                         # each probe guest's media precede its own binding
        self.assertTrue(probe_created[2] < probe_bound[0] < probe_created[3] < probe_bound[1] and
                        max(probe_created) < launched and max(probe_bound) < launched)
        real_created = [i for i in created if i > launched]
        self.assertEqual(len(real_created), 4)
        self.assertLess(max(created), min(bound))                      # every medium (probe and real) precedes the real bindings
        self.assertLess(max(real_created), min(bound))                  # real media prepared, then bindings, then launch
        self.assertEqual(self.order[:2], ["binding-app", "binding-client"])
        self.assertEqual(sorted(self.order[2:4]), ["dial-app", "dial-client"])   # `dial` itself asserts launch.json exists

    def test_teardown_calls_both_guests_and_cleanup_record_attaches_the_join(self):
        ops = self.run_graph()
        order = self.guest_log
        stop_at = order.index(("app", "teardown"))
        self.assertLess(order.index(("client", "identity"), stop_at - 3), stop_at)       # final identity before teardown
        self.assertLess(stop_at, order.index(("client", "teardown")))
        self.assertEqual(sorted(ops.guest_teardowns), ["app", "client"])
        for role in ROLES:
            row = ops.guest_teardowns[role]
            self.assertEqual(row["nonce"], NONCE)
            self.assertEqual(row["teardown"]["role"], role)
            self.assertIs(row["teardown"]["stopped"], True)
        self.assertEqual(self.guard.calls[:1], ["start-worker"])
        self.assertTrue({"stop-worker", "unstage", "witness"} <= set(self.guard.calls))
        self.assertTrue(self.user.disconnected)
        record = ops.last_cleanup
        self.assertEqual((record["status"], record["recovery_closed"]), ("uncertain", False))
        self.assertIn("credential removal evidence incomplete", record["reasons"])
        self.assertIs(record["credential_removal"], ops.credential_removal)
        self.assertEqual(record["credential_removal"]["version"], 1)
        self.assertEqual(set(record["credential_removal"]["items"]["guest"]), set(ROLES))
        self.assertEqual(record["host_witness"]["nonce"], NONCE)
        self.assertEqual(record["credential_removal"], credential_removal.evaluate(record["host_witness"],
                                                                                    dict(ops.guest_teardowns)))

    def test_probe_guests_are_removed_with_witnesses_before_the_real_boot_and_attested_from_that_evidence(self):
        ops = self.run_graph()
        self.assertEqual(set(ops.probe_witness), set(ROLES))
        for role in ROLES:
            row = ops.probe_witness[role]
            self.assertEqual((row["present"], row["removed"], row["credential_zeroized"], row["binding_zeroized"]),
                             (True, True, True, True))
            self.assertEqual(sorted(row["media"]), sorted(plan.MEDIA))
            self.assertEqual((row["launch"], row["socket"]), ("removed", "absent"))
        self.assertEqual(self.graph.last_cleanup["probe_witness"], ops.probe_witness)
        # the order: probe prepared and removed (probe_witness set) strictly before the real `boot`
        self.assertLess(self.ops_log.index("probe"), self.ops_log.index("verify_storage"))
        self.assertLess(self.ops_log.index("verify_storage"), self.ops_log.index("boot"))
        # the probe guests' keys are not the real boot's: each binding was written for its own path
        kinds = [(kind, role) for kind, role, _, _ in self.bindings]
        self.assertEqual(kinds, [("probe-binding", "app"), ("probe-binding", "client"), ("binding", "app"),
                                 ("binding", "client")])

    def test_a_refused_probe_keeps_its_media_until_the_final_removal_and_never_reaches_the_real_boot(self):
        self.host.fail = {(plan.LAUNCHER, "--probe")}
        with self.assertRaises(Exception) as caught:
            self.run_graph()
        if isinstance(caught.exception, unittest.SkipTest):      # a genuinely socket-less sandbox: skip, never mask
            raise caught.exception
        self.assertNotIn("boot", self.ops_log)
        self.assertEqual(self.ops_log[:3], ["media", "reserve_units", "probe"])
        self.assertEqual(self.graph.last_cleanup["probe_witness"].keys(), set(ROLES))      # removed only by the final cleanup
        for role in ROLES:
            self.assertTrue(self.graph.last_cleanup["probe_witness"][role]["removed"])

    def test_verdict_stays_incomplete_and_cleanup_fails_only_on_secrets_and_teardown(self):
        self.run_graph()
        summary = self.summary
        cleanup_value = summary["cleanup"]
        self.assertEqual(summary["run_verdict"], "INCOMPLETE")
        self.assertFalse(e2e.cleanup_ok(cleanup_value))
        # every other condition `cleanup_ok` evaluates holds; the two that fail are the reviewed G-1 ones
        self.assertEqual(cleanup_value["rules"], {"owned": 0, "foreign": 0})
        self.assertEqual(cleanup_value["stop"], {"application": "stopped", "postflight": "resolved", "secrets": "unverified"})
        self.assertEqual(cleanup_value["disconnect"], "done")
        self.assertEqual(cleanup_value["teardown"]["status"], "uncertain")
        passing = {**cleanup_value, "stop": {**cleanup_value["stop"], "secrets": "removed"},
                   "teardown": {**cleanup_value["teardown"], "status": "clean"}}
        self.assertTrue(e2e.cleanup_ok(passing))           # and ONLY those two keys were between it and a clean cleanup
        for name in ("rules", "disconnect"):
            self.assertFalse(str(cleanup_value[name]).startswith("FAILED"))

    def test_fence_stays_every_mode_blocked(self):
        vectors = [[], ["--approval", "a" * 64], ["--role", "app", "--run", NONCE],
                   ["--probe", "--run", NONCE, "--spec", "e" * 64],
                   ["--attest-storage", "--run", NONCE, "--role", "client"], ["--database-id", "--run", NONCE], ["x"]]
        with patch.object(vm_native, "NativeVmOps", side_effect=AssertionError("constructed")), \
                redirect_stderr(io.StringIO()):
            for argv in vectors:
                self.assertEqual(vmhost.main(argv), vmhost.EXIT_BLOCKED, argv)

    def test_the_old_ordering_defect_would_have_reported_the_application_running(self):
        """Regression for the defect the graph exposed: `_GuestStack.stop` used to read the application status BEFORE its
        own teardown stopped the worker, so every native run reported `running` / `unresolved` for a reason unrelated to G-1."""
        self.run_graph()
        stops = [i for i, item in enumerate(self.guest_log) if item == ("app", "teardown")]
        statuses = [i for i, item in enumerate(self.guest_log) if item == ("app", "status")]
        self.assertLess(stops[0], max(statuses))


class Journal:
    """The fake worker-role journal connection behind `JournalFencer` (the reviewed quarantine statement only)."""

    class Info:
        transaction_status = 0

    autocommit, info, closed = True, Info(), False

    def __init__(self, calls):
        self.calls, self.row = calls, (str(uuid4()), "2026-12-10T12:00:00Z", 0)

    def execute(self, statement, args=()):
        self.calls.append((statement, args))
        answer = self.row if "journal_delivery_reservation" in statement else (True,)

        class Result:
            def fetchone(_):
                return answer
        return Result()

    def close(self):
        self.closed = True


UNKNOWN_TITLE = "L2 drum t7777"
UNKNOWN_TEXT = f"{UNKNOWN_TITLE} \u00b7 10 Dec 2026, 05:30 PM IST"       # the product worker's text for 2026-12-10 12:00 UTC


def unknown_pending_snapshot():
    """The snapshot at arm time: the confirmed rule, its conversation with the test user, one pending slot, no reservation."""
    snap = snapshot_with_reservation()
    snap["slot"][0].update(state="pending", attempts=0)
    snap["attempt"], snap["delivery_reservation"] = [], []
    snap["proposal"] = [{"id": FAULT_RULE, "request_id": 9, "title": UNKNOWN_TITLE, "state": "active", "frequency": "once",
                         "starts": "2026-12-10", "at_time": "17:30:00", "offsets": [0], "revision": 1}]
    snap["ui_call"] = [{"id": 1, "proposal": FAULT_RULE, "reply_update": 10, "method": "sendMessage", "state": "received",
                        "chat": USER, "message": 5}]
    return snap


class FaultGraph(GraphBase):
    """The two fault profiles through the native graph: a REAL transport handoff on the REAL `GuestTransportWitness` (a fake
    forwarder bridge produces the request and first-byte-response events), the REAL `AppAgent`/`WorkerFaultController`
    behind the REAL channel, and the REAL `VmFaults` / `fault_barrier` on the host. Only the Telegram user, psql, the root
    guard and the journal connection are fakes."""

    def setUp(self):
        super().setUp()
        self.journal_calls = []

    def journal(self):
        return Journal(self.journal_calls)

    def assert_only_g1_incomplete(self):
        summary = self.summary
        cleanup_value = summary["cleanup"]
        self.assertEqual(summary["run_verdict"], "INCOMPLETE")
        self.assertFalse(e2e.cleanup_ok(cleanup_value))
        self.assertEqual(cleanup_value["rules"], {"owned": 0, "foreign": 0})
        self.assertEqual(cleanup_value["stop"], {"application": "stopped", "postflight": "resolved", "secrets": "unverified"})
        self.assertEqual(cleanup_value["teardown"]["status"], "uncertain")
        passing = {**cleanup_value, "stop": {**cleanup_value["stop"], "secrets": "removed"},
                   "teardown": {**cleanup_value["teardown"], "status": "clean"}}
        self.assertTrue(e2e.cleanup_ok(passing))

    def finish(self, ports, manifest, clocks, sleep, run):
        self.psql.snapshot = None                      # the rule is gone from the (fake) database before the Executor cleans up
        executor = e2e.Executor(manifest, ports, ports.pins, tag="L2" + NONCE[:6], clock=lambda: clocks.sample().utc,
                                monotonic=ports.clock, sleep=sleep, deadline=ports.deadline, binding={}, expected_dates={})
        executor.finish()
        self.summary = executor.summary(run)
        self.tokens["live"] = ports.token

    # ---- fault-unknown: arm, real handoff, kill the exact worker, same-cluster recovery, no resend ------------------------
    def drive_unknown(self, ports, manifest, repo, *, clocks, sleep):
        self.psql.snapshot = unknown_pending_snapshot()          # armed from the pending slot, as the production source requires
        faults, fired = ports.faults, []
        original = faults.sleep

        def forwarder(seconds):
            """The Bot API forwarder's view of the worker's send: request, then the first upstream response byte."""
            if not fired:
                fired.append(True)
                witness = self.bridges[0]
                self.psql.snapshot = snapshot_with_reservation()             # the worker reserved the send
                self.psql.snapshot["slot"][0]["state"] = "sending"
                # an unrelated send (same chat, other text) is forwarded, never held
                witness.observe_request("sendMessage", USER, "unrelated")
                self.assertFalse(witness.observe_response(76, float(WALL)))
                witness.observe_request("sendMessage", USER, UNKNOWN_TEXT)
                self.assertTrue(witness.observe_response(77, float(WALL)))      # True = WITHHOLD (settlement barrier)
            original(seconds)

        faults.sleep = forwarder
        applied = faults.apply("kill-application", "L2-FAULT-UNKNOWN-OUTCOME",
                               {"rule": FAULT_RULE, "deadline": clocks.monotonic() + 500})
        self.assertTrue(applied["verified"] and fired)
        trail = faults.evidence()
        self.assertEqual([e["kind"] for e in trail["events"]], list(fault_barrier.ORDER))
        self.assertEqual(fault_barrier.require_unknown_window(trail["events"], trail["handoff"], trail["kill_wall"]),
                         fault_barrier.UNKNOWN_WINDOW)
        self.assertEqual((trail["handoff"]["operation"], trail["handoff"]["lease_token"]), (OPERATION, LEASE))
        self.assertEqual(self.guard.calls.count("kill-worker"), 1)
        with self.assertRaises(userclient.DriverRefused):       # the barrier is spent: a second kill is refused
            ports.call("app", "kill-worker", {"rule": FAULT_RULE, "witness_id": trail["handoff"]["witness_id"]}, 10)
        self.clock.sleep(ENVIRONMENT["unknown_observation_seconds"] + 1)      # the reviewed observation window elapses
        recovered = faults.recover("kill-application", {"rule": FAULT_RULE, "grant_sha256": ports.admission.selector})
        self.assertEqual(recovered, {"verified": True, "grant_sha256": ports.admission.selector})
        trail = faults.evidence()
        self.assertEqual(trail["cluster_at_kill"], trail["cluster_at_recover"])        # the SAME running cluster
        self.assertEqual(fault_barrier.require_same_cluster(trail["cluster_at_kill"], trail["cluster_at_recover"],
                                                            trail["handoff"]), True)
        # no resend, ever: one worker start, one held send, nothing forwarded, the user client never sent, only the
        # reviewed quarantine statements reached the journal
        witness = self.bridges[0]
        self.assertEqual(self.guard.calls.count("start-worker"), 1)
        self.assertEqual([e["kind"] for e in witness.events()], [*fault_barrier.ORDER, "barrier-released"])
        self.assertEqual([f["message_id"] for f in witness.sent_facts()], [76])      # only the unrelated send was forwarded
        self.assertEqual(witness.sent_fact()["message_id"], 77)
        self.assertEqual(witness.sent_fact()["text_sha256"], sha256(UNKNOWN_TEXT.encode()).hexdigest())
        self.assertEqual(self.user.sends, [])
        self.assertEqual([call[0] for call in self.journal_calls][-1], "SELECT beta.journal_test_quarantine(%s,%s)")
        self.assertTrue(all(("journal_delivery_reservation" in c[0] or "journal_test_quarantine" in c[0])
                            for c in self.journal_calls))
        self.assertEqual(ports.call("app", "status", {}, 10)["worker"], "killed")
        self.finish(ports, manifest, clocks, sleep, "fault-unknown")
        return {"verdict": "GRAPH"}

    def test_fault_unknown_outcome_profile_runs_end_to_end_and_stays_incomplete_only_on_g1(self):
        self.RUN = "fault-unknown"
        self.setUp()
        ops = self.run_graph(self.drive_unknown)
        self.assertEqual(self.result, {"verdict": "GRAPH"})
        self.assertEqual(self.item.binding["run"], "fault-unknown")
        self.assertIs(self.tokens["live"], vmhost.LIVE_TOKEN)
        self.assert_only_g1_incomplete()
        self.assertEqual(self.graph.last_cleanup["status"], "uncertain")
        self.assertEqual(self.ops_log, DOCUMENTED_ORDER)
        self.assertIn(("app", "kill-worker"), self.guest_log)
        self.assertIn(("app", "recover"), self.guest_log)

    # ---- fault-presend: egress disconnected, the send never reaches a first response byte ---------------------------------
    def drive_presend(self, ports, manifest, repo, *, clocks, sleep):
        pending = snapshot_with_reservation()
        pending["slot"][0]["state"] = "pending"
        self.psql.snapshot = pending
        faults = ports.faults
        applied = faults.apply("disconnect-egress", "L2-FAULT-PRESEND", {"rule": FAULT_RULE,
                                                                         "deadline": clocks.monotonic() + 500})
        self.assertTrue(applied["verified"])
        witness = self.bridges[0]
        witness.observe_request("sendMessage", USER, "reminder")        # unarmed: nothing is held, nothing acknowledged
        witness.observe_failure()                                        # no first response byte while egress is cut
        self.assertEqual((witness.events(), witness.sent_facts(), witness.sent_fact()), ([], [], None))
        retried = snapshot_with_reservation()                            # the worker reserved a NEW attempt, never delivered
        retried["slot"][0].update(state="pending", attempts=2)
        retried["attempt"].append({"token": str(uuid4()), "slot_id": 5, "outcome": None, "chat": None, "message": None})
        retried["delivery_reservation"].append(dict(retried["delivery_reservation"][0], operation=str(uuid4()),
                                                     attempt=2, lease=retried["attempt"][1]["token"]))
        self.psql.snapshot = retried
        result = receipts.fault_presend_outcome(receipts.parse_snapshot(ports.snapshot()), FAULT_RULE, applied["lease"])
        self.assertTrue(result["no_delivery"] and result["reserved_attempts"] == 1)
        self.assertEqual(faults.release("disconnect-egress"), {"verified": True})
        self.assertEqual(self.user.sends, [])
        self.assertEqual(self.guard.calls.count("kill-worker"), 0)       # a pre-send fault never kills the worker
        with self.assertRaises(userclient.DriverRefused):                # and never reaches the unknown-outcome seam
            ports.call("app", "kill-worker", {"rule": FAULT_RULE, "witness_id": "e" * 32}, 10)
        self.finish(ports, manifest, clocks, sleep, "fault-presend")
        return {"verdict": "GRAPH"}

    def test_fault_presend_profile_runs_end_to_end_and_stays_incomplete_only_on_g1(self):
        self.RUN = "fault-presend"
        self.setUp()
        self.run_graph(self.drive_presend)
        self.assertEqual(self.item.binding["run"], "fault-presend")
        self.assert_only_g1_incomplete()
        self.assertEqual(self.graph.last_cleanup["status"], "uncertain")
        self.assertEqual(self.ops_log, DOCUMENTED_ORDER)

    def test_fault_profiles_keep_the_fence(self):
        with patch.object(vm_native, "NativeVmOps", side_effect=AssertionError("constructed")), \
                redirect_stderr(io.StringIO()):
            self.assertEqual(vmhost.main(["--role", "app", "--run", NONCE]), vmhost.EXIT_BLOCKED)


if __name__ == "__main__":
    unittest.main()
