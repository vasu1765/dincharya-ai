"""WORKER-RECOVERY-04: real processes and files offline; fakes only at the database boundary. No Docker, no PostgreSQL."""
import io
import os
from pathlib import Path
import signal
import sys
from tempfile import TemporaryDirectory
import textwrap
import unittest
from unittest import mock

from tools.uat.isolated import __main__ as launcher, environment, native_worker, native_functional, restart_adapters as ra
from tools.uat.isolated.lifecycle import HarnessBlocked

CAND = "a" * 40
PINS = {"worker_archive_sha256": "1" * 64, "worker_history_sha256": "2" * 64}
CHILD = textwrap.dedent("""
    import os, sys, time
    print("ready", os.getpid() + 1000, flush=True)
    time.sleep(60)
""")
SILENT = "import time; time.sleep(60)"


class Session:
    def __init__(self, identity=("personal_worker", "personal_worker"), acquired=True):
        self.identity, self.acquired, self.calls = identity, acquired, []

    def execute(self, sql, *a):
        self.calls.append(sql)
        value = {"SELECT session_user,current_user": self.identity, "SELECT beta.acquire()": (self.acquired,),
                 "SELECT pg_backend_pid()": (4242,)}[sql]
        return mock.Mock(fetchone=lambda: value)


class ProcessTests(unittest.TestCase):
    def test_spawn_kill_wait_with_a_real_process(self):
        worker = ra.spawn_worker([sys.executable, "-c", CHILD])
        try:
            self.assertEqual(worker.backend_pid, worker.pid + 1000)
            self.assertIsNone(worker.wait(0.05))  # still running
            worker.kill()
            self.assertEqual(worker.wait(5), -signal.SIGKILL)
        finally:
            worker.process.kill()
            worker.process.wait()

    def test_a_child_that_never_reports_ready_is_killed_and_blocks(self):
        started = []
        real = ra.subprocess.Popen

        def popen(*a, **k):
            started.append(real(*a, **k))
            return started[-1]

        with self.assertRaises(HarnessBlocked):
            ra.spawn_worker([sys.executable, "-c", SILENT], ready_wait=0.3, popen=popen)
        self.assertIsNotNone(started[0].returncode)

    def test_a_child_with_the_wrong_first_line_is_killed(self):
        started = []
        real = ra.subprocess.Popen
        with self.assertRaises(HarnessBlocked):
            ra.spawn_worker([sys.executable, "-c", "print('nope', flush=True); import time; time.sleep(60)"],
                            popen=lambda *a, **k: started.append(real(*a, **k)) or started[-1])
        self.assertIsNotNone(started[0].returncode)

    def test_child_main_acquires_as_worker_reports_backend_and_holds(self):
        out, held, seen = io.StringIO(), [], []

        def connect(host, dbname):
            seen.append((host, dbname))
            return Session()

        ra.child_main("/sock", "db", connect=connect, hold=lambda: held.append(1), out=out)
        self.assertEqual((out.getvalue(), held, seen), ("ready 4242\n", [1], [("/sock", "db")]))

    def test_child_main_refuses_another_role_or_unacquired_ownership(self):
        for session in (Session(identity=("postgres", "postgres")), Session(acquired=False)):
            out = io.StringIO()
            with self.assertRaises(SystemExit):
                ra.child_main("/s", "d", connect=lambda *_: session, hold=lambda: None, out=out)
            self.assertEqual(out.getvalue(), "")

    def test_real_child_entry_point_rejects_bad_usage(self):
        import subprocess
        proc = subprocess.run([sys.executable, "-B", "-m", ra.MODULE, "child"], capture_output=True, text=True,
                              cwd=Path(ra.__file__).parents[3])
        self.assertNotEqual(proc.returncode, 0)

    def test_wait_released_polls_then_blocks(self):
        class Admin:
            def __init__(self, rows):
                self.rows = list(rows)

            def execute(self, sql):
                return mock.Mock(fetchall=lambda: self.rows.pop(0) if len(self.rows) > 1 else self.rows[0])

        ra.wait_released(Admin([[(1,)], []]), sleeper=lambda _: None)
        ticks = iter(range(100))
        with self.assertRaises(HarnessBlocked):
            ra.wait_released(Admin([[(1,)]]), 3, clock=lambda: next(ticks), sleeper=lambda _: None)


class EndToEndTests(unittest.TestCase):
    """run_restart over a real journal/tip/vault in a temp dir and REAL child processes; only SQL is faked."""

    def test_run_restart_kills_a_real_process_and_respawns_against_the_same_state(self):
        from contextlib import ExitStack
        from copy import deepcopy
        from types import SimpleNamespace
        from tests.test_uat_worker_restart import Fixture

        fixture = Fixture(self)
        children = []

        class Admin:
            def execute(self, sql, *a):
                alive = [c for c in children if c.process.poll() is None]
                return mock.Mock(fetchall=lambda: [(alive[-1].backend_pid,)] if alive else [])

        h = SimpleNamespace(admin=Admin(), snapshot=lambda: deepcopy(fixture.rows), journal=fixture.journal,
                            journal_path=fixture.root / "journal", journal_key=fixture.key, tip=fixture.tip,
                            receipts=fixture.receipts, worker_session=ExitStack(), socket="/s", expect_database="d")
        suite = SimpleNamespace(h=h, reminders=SimpleNamespace(calls=[]))

        def spawn():
            children.append(ra.spawn_worker([sys.executable, "-c", CHILD]))
            return children[-1]

        # the first worker is started by run_restart through the injected spawn; receipts use the vault fixture
        real_build = ra.build_probe

        def build_probe(suite_, spawn_):
            probe = real_build(suite_, spawn_)
            probe.receipt_claims = [(fixture.claim, fixture.operation, fixture.evidence)]
            return probe

        with mock.patch.object(ra, "build_probe", build_probe):
            proof = ra.run_restart(suite, spawn=spawn)
        self.assertEqual(len(children), 2)
        self.assertNotEqual(children[0].pid, children[1].pid)
        self.assertEqual(children[0].process.returncode, -signal.SIGKILL)
        self.assertIsNotNone(children[1].process.returncode)  # cleaned up, no stray process
        self.assertEqual((proof["killed_pid"], proof["respawned_pid"]), (children[0].pid, children[1].pid))
        # Process evidence alone cannot qualify an actual post-reopen claim.
        with self.assertRaisesRegex(Exception, "worker proof commitments differ"):
            native_worker.validate_proof("WORKER-RESTART", proof, None, None, None)


class WiringTests(unittest.TestCase):
    def test_restart_profile_is_a_standard_worker_mode_with_its_own_manifest_and_proofs(self):
        mode = environment.WORKER_RESTART_MODE
        self.assertIn(mode, environment.WORKER_MODES)
        self.assertIn(mode, environment.NATIVE_MODES)
        self.assertEqual([k for k, _, _ in native_worker.PROFILES[mode]],
                         ["WORKER-BIND", "WORKER-MISSED", "WORKER-UNKNOWN", "WORKER-RESTART"])
        self.assertEqual(native_functional.manifest(mode)["cases"][-1]["id"], "WORKER-RESTART")
        plan = environment.build_plan(mode=mode, **PINS)
        self.assertEqual(plan["mode"], mode)
        self.assertIsNone(environment.gate({environment.ALLOW_ENV: environment.ALLOW_VALUE,
                                            environment.GATE_ENV: environment.approval_digest(plan, CAND)}, plan, CAND))
        step = next(s for s in plan["steps"] if s["id"] == f"harness-{mode}")
        self.assertIn(mode, step["argv"])
        # existing worker plans are unchanged by the new mode
        self.assertNotEqual(environment.approval_digest(plan, CAND),
                            environment.approval_digest(environment.build_plan(mode=environment.WORKER_UNKNOWN_MODE, **PINS), CAND))

    def test_restart_proof_commitments_are_enforced(self):
        proof = {"state": "uncertain", "post_reopen_tick_fenced": True, "restart_transport_calls": 0, "worker_killed": True, "worker_pid_replaced": True,
                 "backend_replaced": True, "journal_head_matches_tip": True, "receipt_custody_unchanged": True,
                 "no_resend": True, "reconciliation": "held-without-positive-receipt", "killed_pid": 5, "respawned_pid": 6}
        native_worker.validate_proof("WORKER-RESTART", proof, None, None, None)
        for key, bad in (("no_resend", False), ("state", "sent"), ("restart_transport_calls", 1), ("killed_pid", 0)):
            with self.subTest(key), self.assertRaises(Exception):
                native_worker.validate_proof("WORKER-RESTART", proof | {key: bad}, None, None, None)

    def run_launcher(self, environ, consumed):
        with mock.patch.dict(os.environ, environ, clear=False), \
                mock.patch.object(environment, "execute", side_effect=AssertionError("must not reach Docker")) as execute, \
                mock.patch.object(launcher.tgt, "check_environment"), \
                mock.patch.object(launcher, "_scratch", side_effect=RuntimeError("stop before docker")):
            try:
                code = launcher.native_run(CAND, environment.WORKER_RESTART_MODE, worker_archive=Path("/x"),
                                           worker_pins=PINS, consumed=consumed)
            except RuntimeError:
                code = "reached-scratch"
            return code, execute.called

    def test_launcher_requires_the_approval_and_consumes_it_once_before_any_side_effect(self):
        plan = environment.build_plan(mode=environment.WORKER_RESTART_MODE, **PINS)
        good = {environment.ALLOW_ENV: environment.ALLOW_VALUE, environment.GATE_ENV: environment.approval_digest(plan, CAND)}
        with TemporaryDirectory() as marker:
            marker = Path(marker)
            self.assertEqual(self.run_launcher({environment.ALLOW_ENV: "", environment.GATE_ENV: "0" * 64}, marker)[0],
                             environment.EXIT_REFUSED)
            self.assertEqual(list(marker.iterdir()), [])
            self.assertEqual(self.run_launcher(good, marker), ("reached-scratch", False))
            self.assertEqual([p.name for p in marker.iterdir()], [f"{good[environment.GATE_ENV]}.consumed"])
            self.assertEqual(self.run_launcher(good, marker), (environment.EXIT_REFUSED, False))  # single use

    def test_other_worker_modes_do_not_consume(self):
        with TemporaryDirectory() as marker:
            plan = environment.build_plan(mode=environment.WORKER_UNKNOWN_MODE, **PINS)
            good = {environment.ALLOW_ENV: environment.ALLOW_VALUE, environment.GATE_ENV: environment.approval_digest(plan, CAND)}
            with mock.patch.dict(os.environ, good), mock.patch.object(launcher.tgt, "check_environment"), \
                    mock.patch.object(launcher, "_scratch", side_effect=RuntimeError):
                with self.assertRaises(RuntimeError):
                    launcher.native_run(CAND, environment.WORKER_UNKNOWN_MODE, worker_archive=Path("/x"),
                                        worker_pins=PINS, consumed=Path(marker))
            self.assertEqual(list(Path(marker).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
