"""TC03-A2 (Telegram integrity findings T-06..T-09): regression tests.

Real child processes, real pidfds, real unix sockets, real /proc and real temporary file trees are used wherever that is safe
offline. Nothing starts QEMU, systemd, Docker, PostgreSQL, Telegram or a network connection, and no credential is used.
`vmhost.gate` stays fenced (65) and `e2e.cleanup_ok` / `l2r_acceptance` are untouched.
"""
import hashlib
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from tests import test_uat_l2r_native_adapter as native
from tests import test_uat_l2r_provisioning as prov
from tests.test_uat_l2r_vm import NONCE, PINS
from tools.uat.isolated.telegram import userclient, vm_native, vmhost
from tools.uat.isolated.vm import ROLES, Refused, cleanup, fault_controller, guest_adapters, guest_guard, plan, provision, supervisor
from tools.uat.isolated.vm import proc_identity
from tools.uat.isolated.telegram.l2r_protocol import GuestOutcome

IS_ROOT = os.geteuid() == 0
SLEEP = [sys.executable, "-c", "import time; time.sleep(120)"]


def spawn(*extra):
    child = subprocess.Popen([*SLEEP, *extra], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:                    # wait for exec so /proc/<pid>/cmdline is the final argv
        try:
            if Path(f"/proc/{child.pid}/cmdline").read_bytes().startswith(sys.executable.encode()):
                break
        except OSError:
            pass
        time.sleep(0.01)
    return child


def reap(*children):
    for child in children:
        if child.poll() is None:
            child.kill()
        child.wait(5)


# ---------------------------------------------------------------------------------------------------------------------
# T-06a: exact-process termination through a pidfd
# ---------------------------------------------------------------------------------------------------------------------
class SystemdFake:
    """`systemctl show` of the worker unit reports `main`; AFTER reporting it the unit's main process is replaced by `next`
    (a worker restart between the guard's check and its kill). `systemctl kill` is what systemd does: SIGKILL its CURRENT
    main process."""

    def __init__(self, main, replacement=None):
        self.main, self.replacement, self.calls = main, replacement, []

    def __call__(self, argv, *, timeout):
        self.calls.append(list(argv))
        if argv[1] == "show":
            out = f"MainPID={self.main.pid}\nActiveState=active\n"
            if self.replacement is not None:
                self.main, self.replacement = self.replacement, None
            return 0, out
        if argv[1] == "kill":
            os.kill(self.main.pid, signal.SIGKILL)
            return 0, ""
        return 0, ""


def ticks(pid):
    return guest_guard.start_ticks("/proc", pid)


def guard(runner, **over):
    args = dict(stage_dir=tempfile.gettempdir(), agent_uid=os.getuid(), runner=runner, proc_root="/proc",
                sleep=lambda _s: time.sleep(0.01))
    return guest_guard.Guard("app", **(args | over))


class T06aExactProcessKill(unittest.TestCase):
    def setUp(self):
        self.target, self.decoy = spawn(), spawn()
        self.addCleanup(reap, self.target, self.decoy)

    def test_a_worker_replacement_between_the_check_and_the_kill_cannot_kill_another_process(self):
        systemd = SystemdFake(self.target, replacement=self.decoy)
        result = guard(systemd)._kill_worker({"pid": self.target.pid, "start_ticks": ticks(self.target.pid)}, 1)
        self.assertEqual(result, {"gone": True})
        self.assertEqual(self.target.wait(5), -signal.SIGKILL)         # the exact leased process died ...
        self.assertIsNone(self.decoy.poll())                           # ... and the replacement did not
        self.assertNotIn("kill", [call[1] for call in systemd.calls])  # the signal never went through `systemctl kill`

    def test_a_reused_pid_or_wrong_start_ticks_refuse_and_nothing_is_signalled(self):
        systemd = SystemdFake(self.target)
        with self.assertRaises(Refused):
            guard(systemd)._kill_worker({"pid": self.target.pid, "start_ticks": ticks(self.target.pid) + 1}, 1)
        # pid reuse between the unit readback and the pidfd: the pidfd refers to ANOTHER process than the verified pid
        swapped = guard(systemd, pidfd_open=lambda pid: os.pidfd_open(self.decoy.pid))
        with self.assertRaises(Refused):
            swapped._kill_worker({"pid": self.target.pid, "start_ticks": ticks(self.target.pid)}, 1)
        self.assertIsNone(self.target.poll())
        self.assertIsNone(self.decoy.poll())

    def test_a_pidfd_for_an_exited_process_is_refused_not_trusted(self):
        dead = spawn()
        fd = os.pidfd_open(dead.pid)
        self.addCleanup(lambda: os.close(fd) if fd >= 0 else None)
        recorded = ticks(dead.pid)
        dead.kill()
        dead.wait(5)                                                  # reaped: the pid number is free for reuse
        systemd = SystemdFake(dead)
        with self.assertRaises(Refused):
            guard(systemd, pidfd_open=lambda pid: os.dup(fd))._kill_worker({"pid": dead.pid, "start_ticks": recorded}, 1)

    def test_gone_is_reported_only_after_the_pidfd_shows_exit(self):
        silent = guard(SystemdFake(self.target), pidfd_send_signal=lambda fd, sig: None)     # the signal is lost
        with patched(guest_guard, "GONE_WAIT_S", 0.2):
            result = silent._kill_worker({"pid": self.target.pid, "start_ticks": ticks(self.target.pid)}, 1)
        self.assertEqual(result, {"gone": False})
        self.assertIsNone(self.target.poll())

    def test_the_command_surface_through_handle_needs_the_bound_peer(self):
        systemd = SystemdFake(self.target)
        g = guard(systemd, peer_binding=Allow())
        reply = g.handle(json.dumps({"cmd": "kill-worker", "pid": self.target.pid,
                                     "start_ticks": ticks(self.target.pid)}).encode(), os.getuid(), os.getpid())
        self.assertEqual(reply, {"ok": True, "result": {"gone": True}})
        self.assertNotIn("kill", [call[1] for call in systemd.calls])
        self.assertEqual(guest_guard.systemctl_argv("show")[:2], [guest_guard.SYSTEMCTL, "show"])
        with self.assertRaises(Refused):
            guest_guard.systemctl_argv("kill")


class Allow:
    def check(self, pid):
        return True


class patched:
    def __init__(self, module, name, value):
        self.module, self.name, self.value = module, name, value

    def __enter__(self):
        self.old = getattr(self.module, self.name)
        setattr(self.module, self.name, self.value)

    def __exit__(self, *exc):
        setattr(self.module, self.name, self.old)


# ---------------------------------------------------------------------------------------------------------------------
# T-06b: the privileged request is bound to the exact authorized agent invocation
# ---------------------------------------------------------------------------------------------------------------------
CLIENT = ("import socket, sys\n"
          "s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)\n"
          "s.connect(sys.argv[1])\n"
          "s.sendall(b'{\"cmd\":\"worker-state\"}\\n')\n"
          "print(s.recv(4096).decode().strip(), flush=True)\n")


class T06bAgentInvocationBinding(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix=".a2-")
        self.addCleanup(temp.cleanup)
        self.path = os.path.join(temp.name, "g.sock")
        self.server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.server.bind(self.path)
        self.server.listen(4)
        self.server.settimeout(10)
        self.addCleanup(self.server.close)

    def request(self, tag, binding, *, main=None, group=None, unit_invocation="a" * 32):
        """A real child process connects over a real unix socket; the guard serves it with SO_PEERCRED."""
        child = subprocess.Popen([sys.executable, "-c", CLIENT, self.path, tag], stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, text=True)
        self.addCleanup(reap, child)
        conn, _ = self.server.accept()
        reported = {"main": child.pid if main is None else main(child.pid)}

        def runner(argv, *, timeout):
            if AGENT in argv:
                cgroup = Path(f"/proc/{child.pid}/cgroup").read_text().strip()[3:] if group is None else group
                return 0, (f"MainPID={reported['main']}\nActiveState=active\nInvocationID={unit_invocation}\n"
                           f"ControlGroup={cgroup}\n")
            return 0, "MainPID=0\nActiveState=inactive\n"

        g = guest_guard.Guard("app", stage_dir=tempfile.gettempdir(), agent_uid=os.getuid(), runner=runner,
                              proc_root="/proc", peer_binding=binding(runner, child))
        guest_guard.serve_connection(g, conn)
        out, _ = child.communicate(timeout=10)
        return json.loads(out)

    @staticmethod
    def binding(tag="agent", **over):
        def make(runner, child):
            argv = [sys.executable, "-c", CLIENT, None, tag]
            return Late(runner, argv, **over)
        return make

    def test_the_exact_agent_invocation_is_admitted(self):
        self.assertEqual(self.request("agent", self.binding())["ok"], True)

    def test_a_same_uid_process_that_is_not_the_agent_is_refused(self):
        self.assertEqual(self.request("imposter", self.binding("agent")), {"ok": False, "error": "refused"})

    def test_the_agent_command_line_from_another_process_is_refused_when_it_is_not_the_units_main_pid(self):
        self.assertEqual(self.request("agent", self.binding(), main=lambda pid: pid + 1), {"ok": False, "error": "refused"})

    def test_a_cgroup_outside_the_agent_unit_is_refused(self):
        self.assertEqual(self.request("agent", self.binding(), group="/system.slice/other.service"),
                         {"ok": False, "error": "refused"})

    def test_a_recorded_invocation_or_start_ticks_must_match(self):
        self.assertEqual(self.request("agent", self.binding(invocation="b" * 32)), {"ok": False, "error": "refused"})
        self.assertEqual(self.request("agent", self.binding(start_ticks=1)), {"ok": False, "error": "refused"})

    def test_a_guard_without_a_peer_binding_refuses_everything(self):
        g = guest_guard.Guard("app", stage_dir=tempfile.gettempdir(), agent_uid=os.getuid(), runner=lambda a, **k: (0, ""))
        self.assertEqual(g.handle(b'{"cmd":"worker-state"}', os.getuid(), os.getpid()), {"ok": False, "error": "refused"})

    def test_binding_defaults_match_the_provisioned_agent_unit(self):
        self.assertEqual(guest_guard.AGENT_LAUNCHER, f"{provision.GUEST_ROOT}/bin/l2r-agent")
        self.assertEqual(guest_guard.AGENT_UNIT, "dincharya-l2-agent.service")
        self.assertEqual(guest_guard.AgentBinding("app").argv,
                         ["/usr/bin/python3", "-I", f"{provision.GUEST_ROOT}/bin/l2r-agent", "serve", "--role", "app"])
        spec = {f.path: f for f in provision.guest_files("app", __import__("tests.test_uat_l2r_guest_adapters", fromlist=["x"]).provision_config())}
        self.assertIn(f"ExecStart={provision.GUEST_ROOT}/bin/l2r-agent serve --role app",
                      spec["/etc/systemd/system/dincharya-l2-agent.service"].content)


AGENT = "dincharya-l2-agent.service"


def Late(runner, argv, **over):
    """An `AgentBinding` whose argv names the unix socket path chosen by the test (known only after `setUp`)."""
    class Bound(guest_guard.AgentBinding):
        def __init__(self):
            super().__init__("app", runner=runner, argv=argv, interpreter=sys.executable, **over)

        def check(self, pid):
            self.argv[3] = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")[3].decode()
            return super().check(pid)
    return Bound()


# ---------------------------------------------------------------------------------------------------------------------
# T-07a / T-07b: the armed send is THE intended notification; the barrier is released only after confirmed death
# ---------------------------------------------------------------------------------------------------------------------
OP, LEASE, RULE = "22222222-2222-4222-8222-222222222222", "33333333-3333-4333-8333-333333333333", "11111111-1111-4111-8111-111111111111"
CHAT, TEXT = 4242, "reminder: stretch"


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def reservation(**over):
    row = {"database": "7000000000000000001", "slot": 5, "attempt": 1, "operation": OP, "lease_token": LEASE,
           "lease": {"slot": 5, "attempts": 1, "state": "sending", "attempt_rows": 1, "attempt_tokens": [LEASE],
                     "operations": [OP], "reservations": 1, "reservation_ops": [OP]},
           "intent_sha256": "e" * 64, "transport": {"chat_id": CHAT, "text_sha256": sha(TEXT)}}
    return row | over


class T07aTransportIdentity(unittest.TestCase):
    def witness(self, **over):
        witness = guest_adapters.GuestTransportWitness(lambda rule: reservation(**over), wall=time.time)
        witness.arm(RULE)
        return witness

    def send(self, witness, chat, text, message_id=900):
        witness.observe_request("sendMessage", chat, text)
        return witness.observe_response(message_id, 1_700_000_000.0)

    def test_an_unrelated_send_is_forwarded_and_recorded_never_held(self):
        witness = self.witness()
        for chat, text in ((CHAT + 1, TEXT), (CHAT, "something else"), (CHAT + 1, "something else")):
            self.assertFalse(self.send(witness, chat, text), (chat, text))
        self.assertEqual(witness.events(), [])                           # no fault window was opened
        self.assertEqual(len(witness.sent_facts()), 3)                   # every forwarded send is recorded
        self.assertIsNone(witness.sent_fact())

    def test_only_the_exact_chat_and_text_of_the_armed_occurrence_is_held(self):
        witness = self.witness()
        self.assertFalse(self.send(witness, CHAT, "unrelated", 1))
        self.assertTrue(self.send(witness, CHAT, TEXT, 2))
        self.assertEqual([e["kind"] for e in witness.events()], ["send-begin", "transport-ack", "barrier-held"])
        self.assertEqual(witness.sent_fact()["message_id"], 2)
        self.assertFalse(self.send(witness, CHAT, TEXT, 3))              # one hold per run

    def test_a_reservation_without_a_case_specific_intent_never_holds(self):
        for transport in (None, {"chat_id": CHAT}, {"chat_id": CHAT, "text_sha256": sha(TEXT), "extra": 1}):
            witness = self.witness(transport=transport)
            self.assertFalse(self.send(witness, CHAT, TEXT), transport)
            self.assertEqual(witness.events(), [])

    def test_a_method_other_than_send_message_is_never_the_armed_notification(self):
        witness = self.witness()
        witness.observe_request("editMessageText", CHAT, TEXT)
        self.assertFalse(witness.observe_response(5, 1.0))

    def test_the_intent_comes_from_an_injected_source_and_defaults_to_none(self):
        class Reader:
            def snapshot(self, deadline):
                raise AssertionError("not used")
        self.assertIsNone(guest_adapters.SnapshotReservations(Reader(), None).intent)
        seen = []
        source = lambda rule, row: seen.append((rule, row)) or {"chat_id": CHAT, "text_sha256": sha(TEXT)}
        self.assertIs(guest_adapters.SnapshotReservations(Reader(), None, intent=source).intent, source)


class FakeWitness:
    def __init__(self):
        self.released, self.kinds = 0, []

    def arm(self, rule):
        pass

    def events(self):
        return [{"seq": i, "kind": k, "operation": OP, "attempt": 1, "lease_token": LEASE, "pid": 0, "start_ticks": 0,
                 "wall": 100.0 + i} for i, k in enumerate(["send-begin", "transport-ack", "barrier-held", *self.kinds], 1)]

    def record(self, kind, **kw):
        self.kinds.append(kind)

    def sent_fact(self):
        return None

    def release(self):
        self.released += 1


class FakeProcess:
    def __init__(self, *, gone, still_current=False):
        self.gone, self.still_current, self.alive = gone, still_current, True

    def current(self):
        if not self.alive and not self.still_current:
            raise GuestOutcome("refused")
        return {"pid": 4242, "start_ticks": 777}

    def kill(self, pid, ticks):
        self.alive = not self.gone
        return {"gone": self.gone, "wall": 105.0}


class T07bDeathBeforeRelease(unittest.TestCase):
    def controller(self, process):
        self.witness, self.fenced = FakeWitness(), []
        cluster = type("C", (), {"identity": lambda s: {"system_id": "1", "postmaster_pid": 1, "postmaster_start_ticks": 1}})()
        reservations = type("R", (), {"reservation": lambda s, rule: reservation()})()
        fencer = type("F", (), {"quarantine": lambda s, h: self.fenced.append(h) or {"quarantined": True, "worker_fenced": True}})()
        c = fault_controller.WorkerFaultController(self.witness, process, cluster, reservations, fencer,
                                                   mono=lambda: 1.0, wall=lambda: 2.0)
        c.handle("arm-fault", {"kind": "kill-application", "rule": RULE}, 0)
        handoff = c.handoff()
        c.handle("kill-worker", {"rule": RULE, "witness_id": handoff["witness_id"]}, 0)
        return c

    def test_a_failed_kill_result_never_releases_the_barrier_or_fences(self):
        c = self.controller(FakeProcess(gone=False))
        with self.assertRaises(GuestOutcome):
            c.handle("recover", {"kind": "kill-application", "rule": RULE, "grant_sha256": "a" * 64}, 0)
        self.assertEqual((self.witness.released, self.fenced), (0, []))

    def test_a_killed_worker_that_is_still_the_current_instance_never_releases(self):
        c = self.controller(FakeProcess(gone=True, still_current=True))
        with self.assertRaises(GuestOutcome):
            c.handle("recover", {"kind": "kill-application", "rule": RULE, "grant_sha256": "a" * 64}, 0)
        self.assertEqual((self.witness.released, self.fenced), (0, []))

    def test_a_confirmed_death_releases_exactly_once_then_fences(self):
        c = self.controller(FakeProcess(gone=True))
        result = c.handle("recover", {"kind": "kill-application", "rule": RULE, "grant_sha256": "a" * 64}, 0)
        self.assertTrue(result["verified"])
        self.assertEqual((self.witness.released, len(self.fenced)), (1, 1))
        with self.assertRaises(GuestOutcome):
            c.handle("recover", {"kind": "kill-application", "rule": RULE, "grant_sha256": "a" * 64}, 0)


# ---------------------------------------------------------------------------------------------------------------------
# T-08a: interpreter-backed process identification (one shared classifier)
# ---------------------------------------------------------------------------------------------------------------------
INTERPRETED = "\0".join(["/usr/bin/python3", "-I", plan.CONNECTOR, PINS["app"], NONCE, "app"]) + "\0"


class Roots:
    def __init__(self, proc):
        self.proc = str(proc)


class T08aInterpreterBackedProcesses(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix=".a2-")
        self.addCleanup(temp.cleanup)
        self.proc = Path(temp.name)

    def process(self, pid, cmdline):
        (self.proc / str(pid)).mkdir()
        (self.proc / str(pid) / "cmdline").write_bytes(cmdline.encode())

    def test_the_shared_classifier_reads_the_script_not_argv0(self):
        argv = proc_identity.split(INTERPRETED.encode())
        self.assertEqual(proc_identity.program(argv), plan.CONNECTOR)
        self.assertTrue(proc_identity.is_program(argv, plan.CONNECTOR))
        self.assertFalse(proc_identity.is_program(argv, plan.LAUNCHER))
        self.assertEqual(proc_identity.kind(argv, connector=plan.CONNECTOR, launcher=plan.LAUNCHER), "connector")
        self.assertEqual(proc_identity.program(["/usr/bin/python3", "-I", "-B", "-c", "x"]), "x")   # not a trusted path
        self.assertEqual(proc_identity.program([plan.LAUNCHER, "--run", NONCE]), plan.LAUNCHER)
        self.assertEqual(proc_identity.program([]), "")

    def test_a_running_interpreter_backed_connector_is_not_gone(self):
        self.assertTrue(supervisor._scan_gone(Roots(self.proc), NONCE))
        self.process(31, INTERPRETED)
        self.assertFalse(supervisor._scan_gone(Roots(self.proc), NONCE))

    def test_a_direct_qemu_is_still_not_gone(self):
        self.process(32, "\0".join(["/opt/x/qemu-system-x86_64", "-name", NONCE]) + "\0")
        self.assertFalse(supervisor._scan_gone(Roots(self.proc), NONCE))

    @unittest.skipIf(IS_ROOT, "permissions are not enforced for root")
    def test_an_unreadable_process_entry_is_unverified_not_gone(self):
        self.process(33, "unrelated\0")
        (self.proc / "33" / "cmdline").chmod(0)
        self.addCleanup((self.proc / "33" / "cmdline").chmod, 0o600)
        self.assertFalse(supervisor._scan_gone(Roots(self.proc), NONCE))


class T08aNativeProcessWitness(native.Base):
    def stopped_run(self, store, found):
        recovery = cleanup.Recovery.begin(store, self.item)
        recovery.record_units(self.item.invocations(found))
        readback = self.nops.stop(self.item.invocations(found), self.item.deadline)
        self.nops.collect_evidence(self.media, self.item, self.item.deadline)
        return recovery, readback

    def test_an_interpreter_backed_connector_keeps_the_media_and_the_fence(self):
        self.nops, found = self.up()
        self.guest.close()
        with self.locked() as store:
            recovery, readback = self.stopped_run(store, found)
            (self.proc / "7777").mkdir()
            (self.proc / "7777" / "cmdline").write_bytes(INTERPRETED.encode())
            record = self.nops.cleanup_record(recovery, self.media, readback, run="main")
            self.assertFalse(record["roles"]["app"]["connector_gone"], record["roles"])
            self.assertIn("app owned process or connector exit unproven", record["reasons"])
            self.assertTrue((self.path / "runtime" / NONCE / "app" / "credential.raw").exists())
            self.assertFalse(record["recovery_closed"])

    def test_live_verification_accepts_the_reviewed_interpreter_backed_members_only(self):
        from tools.uat.isolated.vm import probe
        from tools.uat.isolated.vm import digest
        ops, found = self.up()
        proof = probe.ProbePass(digest(probe.probe_plan(self.item, found)), NONCE,
                                tuple(self.item.invocations(found).items()), 20, ())
        group = self.cgroup / "system.slice" / f"dincharya-l2-app@{NONCE}.service" / "cgroup.procs"
        launcher = "\0".join(["/usr/bin/python3", "-I", plan.LAUNCHER, "--role", "app", "--run", NONCE]) + "\0"
        for pid, text in ((5001, INTERPRETED), (5002, launcher)):
            (self.proc / str(pid)).mkdir()
            (self.proc / str(pid) / "cmdline").write_bytes(text.encode())
        group.write_text(f"{native.PIDS['app']}\n5001\n5002\n")
        self.assertTrue(ops.verify_live(self.guest, self.item, proof, self.clock() + 50))
        evil = "\0".join(["/usr/bin/python3", "-I", "/tmp/evil.py", plan.CONNECTOR]) + "\0"     # script path elsewhere
        (self.proc / "5001" / "cmdline").write_bytes(evil.encode())
        with self.assertRaises(Refused):
            ops.verify_live(self.guest, self.item, proof, self.clock() + 50)


# ---------------------------------------------------------------------------------------------------------------------
# T-08b: effective unit, full ExecStart argv and installed launcher bytes
# ---------------------------------------------------------------------------------------------------------------------
INSTANCE = "5" * 32


def host_show(role, **over):
    """A complete, correct host-unit readback (instantiated unit) with overrides; `None` removes a property."""
    cfg = prov.config()
    state = dict(line.split("=", 1) for line in prov.show_for(role, cfg).splitlines())
    state |= {"Id": f"dincharya-l2-{role}@{INSTANCE}.service",
              "ExecStart": f"{{ path={plan.LAUNCHER} ; argv[]={plan.LAUNCHER} --role {role} --run {INSTANCE} ; ignore_errors=no }}",
              "Environment": "", "EnvironmentFiles": "", "DropInPaths": "",
              "FragmentPath": f"/etc/systemd/system/dincharya-l2-{role}@.service"}
    state |= over
    return "".join(f"{k}={v}\n" for k, v in state.items() if v is not None), cfg.endpoint_pins()


class T08bEffectiveUnit(unittest.TestCase):
    def refused(self, **over):
        text, pins = host_show("app", **over)
        with self.assertRaises(Refused, msg=over):
            provision.verify_unit_readback("app", text, pins)

    def test_the_exact_reviewed_unit_passes(self):
        text, pins = host_show("app")
        provision.verify_unit_readback("app", text, pins)

    def test_a_role_substring_in_another_command_is_not_the_reviewed_execstart(self):
        self.refused(ExecStart="{ path=/bin/sh ; argv[]=/bin/sh -c evil --role app ; ignore_errors=no }")
        self.refused(ExecStart=f"{{ path={plan.LAUNCHER} ; argv[]={plan.LAUNCHER} --role app --run {INSTANCE} --extra ; x=y }}")
        self.refused(ExecStart=f"{{ path={plan.LAUNCHER} ; argv[]={plan.LAUNCHER} --role client --run {INSTANCE} ; x=y }}")
        self.refused(ExecStart=f"{{ path={plan.LAUNCHER} ; argv[]={plan.LAUNCHER} --role app --run {'6' * 32} ; x=y }}")
        self.refused(ExecStart=f"{{ path=/bin/sh ; argv[]={plan.LAUNCHER} --role app --run {INSTANCE} ; x=y }}")
        two = f"{{ path={plan.LAUNCHER} ; argv[]={plan.LAUNCHER} --role app --run {INSTANCE} }}"
        self.refused(ExecStart=two + " " + two)

    def test_hidden_effective_configuration_is_refused(self):
        self.refused(ExecStartPre="{ path=/bin/true ; argv[]=/bin/true }")
        self.refused(ExecStartPost="{ path=/bin/true ; argv[]=/bin/true }")
        self.refused(Environment="LD_PRELOAD=/tmp/x.so")
        self.refused(EnvironmentFiles="/etc/evil.env (ignore_errors=no)")
        self.refused(DropInPaths="/etc/systemd/system/dincharya-l2-app@.service.d/x.conf")
        self.refused(FragmentPath="/usr/lib/systemd/system/dincharya-l2-app@.service")
        for missing in ("Environment", "EnvironmentFiles", "DropInPaths", "FragmentPath", "Id"):
            self.refused(**{missing: None})


class T08bInstalledLauncher(native.Base):
    def reader(self, tamper=None):
        files = {plan.LAUNCHER: provision.host_launcher("tools.uat.isolated.telegram.vmhost"),
                 plan.CONNECTOR: provision.host_launcher("tools.uat.isolated.vm.connector")}

        def read(path):
            text = files[path]
            return (tamper if tamper and path == tamper[0] else (path, text))[1].encode()
        return read

    def proof(self, ops, found):
        from tools.uat.isolated.vm import probe, digest
        return probe.ProbePass(digest(probe.probe_plan(self.item, found)), NONCE,
                               tuple(self.item.invocations(found).items()), 20, ())

    def test_installed_launcher_bytes_must_equal_the_rendered_launcher(self):
        ops, found = self.up()
        proof = self.proof(ops, found)
        ops._read = self.reader()
        self.assertTrue(ops.verify_live(self.guest, self.item, proof, self.clock() + 50))
        for path in (plan.LAUNCHER, plan.CONNECTOR):
            tampered = provision.host_launcher("tools.uat.isolated.vm.connector") + "import os\n"
            ops._read = self.reader((path, tampered))
            with self.assertRaises(Refused, msg=path):
                ops.verify_live(self.guest, self.item, proof, self.clock() + 50)

    def test_unreadable_or_non_bytes_installed_launchers_are_refused(self):
        def missing(path):
            raise FileNotFoundError(path)
        with self.assertRaises(Refused):
            provision.verify_installed_launchers(missing)
        with self.assertRaises(Refused):
            provision.verify_installed_launchers(lambda path: "text")
        self.assertTrue(provision.verify_installed_launchers(self.reader()))


# ---------------------------------------------------------------------------------------------------------------------
# T-08c: inaccessible entries are unverified
# ---------------------------------------------------------------------------------------------------------------------
@unittest.skipIf(IS_ROOT, "permissions are not enforced for root")
class T08cInaccessibleEntries(native.Base):
    def test_an_unreadable_cgroup_subtree_is_not_an_empty_membership(self):
        ops = self.ops()
        base = self.cgroup / "system.slice" / "u.service"
        (base / "child").mkdir(parents=True)
        (base / "cgroup.procs").write_text("11\n")
        (base / "child" / "cgroup.procs").write_text("12\n")
        self.assertEqual(ops._members("/system.slice/u.service"), [11, 12])
        (base / "child").chmod(0)
        self.addCleanup((base / "child").chmod, 0o700)
        with self.assertRaises(Refused):
            ops._members("/system.slice/u.service")
        self.assertEqual(proc_identity.cgroup_members(base), ([11], True))

    def test_an_unreadable_descriptor_table_is_an_unverified_holder(self):
        ops = self.ops()
        (self.proc / "88" / "fd").mkdir(parents=True)
        (self.proc / "88" / "fd").chmod(0)
        self.addCleanup((self.proc / "88" / "fd").chmod, 0o700)
        self.assertEqual(ops._handles(NONCE, "app"), [-88])

    def test_an_unreadable_probe_process_entry_is_not_absence(self):
        ops, _ = self.up(boot=False)
        (self.proc / "90").mkdir()
        (self.proc / "90" / "cmdline").write_bytes(b"x\0")
        (self.proc / "90" / "cmdline").chmod(0)
        self.addCleanup((self.proc / "90" / "cmdline").chmod, 0o600)
        with self.assertRaises(Refused):
            ops.remove_probe_guests(self.clock() + 10)

    def test_an_unreadable_worker_stat_is_alive_unverified_not_gone(self):
        proc = Path(tempfile.mkdtemp(prefix=".a2-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(proc, ignore_errors=True))
        (proc / "4242").mkdir()
        (proc / "4242" / "stat").write_text("4242 (x) S " + " ".join(["1"] * 18) + " 777 0\n")
        worker = guest_adapters.GuardedWorker(None, proc_root=proc)
        worker.identity = (4242, 777)
        self.assertTrue(worker.alive())
        (proc / "4242" / "stat").chmod(0)
        try:
            self.assertTrue(worker.alive())                # unreadable is NOT proof of death
        finally:
            (proc / "4242" / "stat").chmod(0o600)
        (proc / "4242" / "stat").unlink()
        (proc / "4242").rmdir()
        self.assertFalse(worker.alive())                   # positively absent


# ---------------------------------------------------------------------------------------------------------------------
# T-09: no path closes the recovery fence without the combined evidence
# ---------------------------------------------------------------------------------------------------------------------
class T09FenceClosure(prov.VerifiedCleanup):
    def closed(self):
        return [n for n in os.listdir(self.path / "recovery") if n.endswith(".closed")]

    def test_a_bare_finish_without_evidence_removes_media_but_never_closes(self):
        with self.locked() as store:
            recovery, media = self.prepared(store)
            with self.assertRaises(Refused):
                recovery.finish(prov.stopped(self.ids), media)
            self.assertEqual(self.closed(), [])
            self.assertFalse((self.path / "runtime" / NONCE / "app" / "credential.raw").exists())
            with self.assertRaises(Refused):
                cleanup.require_clear(store)

    def test_the_orchestrator_fallback_without_cleanup_record_cannot_close(self):
        class Ops:                      # no `cleanup_record`
            pass
        with self.locked() as store:
            recovery, media = self.prepared(store)
            with self.assertRaises(Refused):
                vmhost.OfflineJourney._close(object.__new__(vmhost.OfflineJourney), Ops(), recovery, media, prov.stopped(self.ids), "main")
            self.assertEqual(self.closed(), [])

    def test_owner_confirmed_cleanup_of_an_interrupted_run_keeps_admission_blocked(self):
        runtime = os.open(self.path / "runtime", prov.admission._DIR)
        self.addCleanup(os.close, runtime)
        with self.locked() as store:
            self.prepared(store)
            record = cleanup.owner_confirm_cleanup(store, runtime, NONCE, prov.stopped(self.ids), self.witnesses(), uid=self.uid)
            self.assertEqual(record["status"], "owner-confirmed-interrupted", record)
            self.assertFalse(record["recovery_closed"])
            self.assertEqual(self.closed(), [])
            self.assertFalse((self.path / "runtime" / NONCE / "app" / "credential.raw").exists())    # media were removed
            with self.assertRaises(Refused):
                cleanup.startup_gate(store, runtime)
            again = cleanup.owner_confirm_cleanup(store, runtime, NONCE, prov.stopped(self.ids), self.witnesses(), uid=self.uid)
            self.assertFalse(again["recovery_closed"])
            self.assertEqual(self.closed(), [])

    def test_owner_confirmed_cleanup_closes_only_with_the_complete_combined_evidence(self):
        runtime = os.open(self.path / "runtime", prov.admission._DIR)
        self.addCleanup(os.close, runtime)
        with self.locked() as store:
            self.prepared(store)
            for answer in (lambda: False, lambda: None, lambda: 1, lambda: 1 / 0):
                record = cleanup.owner_confirm_cleanup(store, runtime, NONCE, prov.stopped(self.ids), self.witnesses(),
                                                       uid=self.uid, evidence=answer)
                self.assertFalse(record["recovery_closed"])
                self.assertEqual(self.closed(), [])
            record = cleanup.owner_confirm_cleanup(store, runtime, NONCE, prov.stopped(self.ids), self.witnesses(),
                                                   uid=self.uid, evidence=lambda: True)
            self.assertEqual((record["status"], record["recovery_closed"]), ("clean", True))
            self.assertEqual(len(self.closed()), 1)
            self.assertEqual(sum(map(len, cleanup.startup_gate(store, runtime).values())), 0)

    def test_an_unproven_process_witness_never_reaches_the_evidence_or_the_media(self):
        runtime = os.open(self.path / "runtime", prov.admission._DIR)
        self.addCleanup(os.close, runtime)
        with self.locked() as store:
            self.prepared(store)
            called = []
            record = cleanup.owner_confirm_cleanup(store, runtime, NONCE, prov.stopped(self.ids),
                                                   self.witnesses(app={"connector_procs": [9]}), uid=self.uid,
                                                   evidence=lambda: called.append(1) or True)
            self.assertEqual((record["status"], called), ("uncertain", []))
            self.assertTrue((self.path / "runtime" / NONCE / "app" / "credential.raw").exists())


for _name in [n for n in dir(prov.VerifiedCleanup) if n.startswith("test_") and n not in vars(T09FenceClosure)]:
    setattr(T09FenceClosure, _name, None)         # the inherited fixture tests run in their own module


# ---------------------------------------------------------------------------------------------------------------------
# Hand-offs: teardown marker, client disconnect proof, guest image
# ---------------------------------------------------------------------------------------------------------------------
class HandoffMarker(unittest.TestCase):
    def test_the_guard_teardown_names_the_live_worker_module(self):
        g = guest_guard.Guard("app", stage_dir=tempfile.gettempdir(), agent_uid=os.getuid(), runner=lambda a, **k: (0, ""))
        self.assertEqual(g._teardown(1).markers, ("dincharya.daily_live",))
        self.assertEqual(guest_adapters.WORKER_MARKER, "dincharya.daily_live")


class FakeTelethon:
    def __init__(self, *, connected_after=False, raises=False):
        self.connected_after, self.raises, self.calls = connected_after, raises, 0

    async def disconnect(self):
        self.calls += 1
        if self.raises:
            raise OSError("boom")

    def is_connected(self):
        return self.connected_after


class ClientDisconnectProof(unittest.TestCase):
    def client(self, fake):
        import asyncio
        client = object.__new__(userclient.TelethonUserClient)
        client.client, client.loop = fake, asyncio.new_event_loop()
        self.addCleanup(lambda: client.loop is not None and not client.loop.is_closed() and client.loop.close())
        return client

    def test_disconnect_is_true_only_after_the_client_is_verified_disconnected_and_the_loop_closed(self):
        client = self.client(FakeTelethon())
        loop = client.loop
        self.assertIs(client.disconnect(), True)
        self.assertTrue(loop.is_closed())
        self.assertIs(client.disconnect(), True)                      # nothing left to close

    def test_a_client_that_still_reports_connected_or_whose_disconnect_raises_is_not_proven(self):
        for fake in (FakeTelethon(connected_after=True), FakeTelethon(raises=True)):
            client = self.client(fake)
            self.assertIs(client.disconnect(), False)
            self.assertIsNotNone(client.loop)                         # handles are kept so the teardown can retry
            self.assertFalse(client.loop.is_closed())

    def test_a_client_that_never_connected_has_nothing_to_close(self):
        client = object.__new__(userclient.TelethonUserClient)
        client.client = client.loop = None
        self.assertIs(client.disconnect(), True)

    def test_telethon_is_not_imported(self):
        self.assertNotIn("telethon", sys.modules)


MOUNTINFO = (
    "20 1 8:1 / / ro,relatime - ext4 /dev/vda1 rw\n"
    "30 20 0:25 / /var/tmp rw,nosuid,nodev,noexec - tmpfs tmpfs rw\n"
    "31 20 0:26 / /var/lib/dincharya-l2 rw,nosuid,nodev,noexec - tmpfs tmpfs rw\n"
    "32 20 0:27 / /var/log rw,nosuid,nodev,noexec - tmpfs tmpfs rw\n")


class GuestImage(unittest.TestCase):
    def setUp(self):
        from tests import test_uat_l2r_guest_adapters as ga
        self.cfg = ga.provision_config()

    def test_the_image_mounts_every_persistent_root_in_memory_and_makes_root_read_only(self):
        from tools.uat.isolated.vm import guest_witness
        self.assertEqual(provision.PERSISTENT_ROOTS, guest_witness.PERSISTENT_ROOTS)
        files = {f.path: f for f in provision.guest_files("app", self.cfg)}
        for path in provision.PERSISTENT_ROOTS:
            unit = files[f"/etc/systemd/system/{provision.mount_unit_name(path)}"].content
            self.assertIn("What=tmpfs", unit)
            self.assertIn(f"Where={path}", unit)
            self.assertIn(provision.mount_unit_name(path), provision.guest_enable("app"))
        self.assertIn("ExecStart=/usr/bin/mount -o remount,ro /", files["/etc/systemd/system/dincharya-l2-rootro.service"].content)
        self.assertIn(provision.ROOT_RO_UNIT, provision.guest_enable("client"))
        self.assertEqual(provision.mount_unit_name("/var/lib/dincharya-l2"), "var-lib-dincharya\\x2dl2.mount")

    def test_the_run_names_the_units_create_equal_the_allow_list_the_witness_needs(self):
        from tools.uat.isolated.vm import guest_witness
        self.assertEqual(provision.run_names("app", self.cfg), set(guest_witness.RUN_ALLOW))
        self.assertTrue(provision.run_names("client", self.cfg) < set(guest_witness.RUN_ALLOW))
        for role in ROLES:
            self.assertTrue(provision.verify_g1_image(role, self.cfg, MOUNTINFO))

    def test_readback_refuses_a_writable_persistent_root_or_root(self):
        for bad in (MOUNTINFO.replace("/var/tmp rw,nosuid,nodev,noexec - tmpfs tmpfs rw", "/var/tmp rw - ext4 /dev/vda2 rw"),
                    MOUNTINFO.replace("/var/log rw,nosuid,nodev,noexec - tmpfs tmpfs rw", "/var/log rw - ext4 /dev/vda3 rw"),
                    MOUNTINFO.replace(" ro,relatime", " rw,relatime"),
                    "\n".join(MOUNTINFO.splitlines()[:3]) + "\n", "garbage"):
            with self.subTest(bad=bad[:60]), self.assertRaises(Refused):
                provision.verify_g1_image("app", self.cfg, bad)


if __name__ == "__main__":
    unittest.main()
