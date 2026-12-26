"""Regular operation: STOP, maintenance, restarts and the end of the approval, with a fake installation and clock."""
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import runpy
import tempfile
import types
import unittest
from unittest import mock

M = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/personal-operate.py"), run_name="operate_test")
IST, Halt = M["IST"], M["Halt"]
T0 = datetime(2026, 12, 26, 22, 0, tzinfo=IST).timestamp()


class Child:
    def __init__(self, it, lives):
        self.it, self.dies, self.returncode = it, it.now + lives, None

    def poll(self):
        if self.returncode is None and (self.it.stop.exists() or self.it.now >= self.dies):
            self.returncode = 0 if self.it.stop.exists() else 1
        return self.returncode

    def wait(self, _timeout):
        return self.poll()


class Fake:
    """Time jumps a minute per pause so a week takes no time."""

    def __init__(self, lives=(), ends=T0 + 86400 * 2, scrub_age=9 * 3600):
        self.dir = tempfile.TemporaryDirectory()
        self.stop = Path(self.dir.name) / "STOP"
        self.stop.touch()
        self.now, self.ends, self.last = T0, ends, T0 - scrub_age
        self.lives, self.child, self.log = list(lives), None, []
        self.uncertain, self.stopping = 0, False

    def approval(self): return T0 - 60, self.ends
    def scrubbed(self): return self.last
    def start_db(self): self.log.append("db")
    def put_stop(self): self.stop.touch()

    def health(self):
        running = self.child is not None and self.child.poll() is None
        return dict(poller=running, worker=running, uncertain=self.uncertain, ui_unsettled=0)

    def maintain(self):
        assert self.stop.exists() and not self.health()["worker"]
        self.last = self.now
        self.log.append(f"maintain {datetime.fromtimestamp(self.now, IST):%d %H:%M}")

    def launch(self):
        assert not self.stop.exists()
        self.log.append("run")
        self.child = Child(self, self.lives.pop(0) if self.lives else 10**9)
        return self.child

    def pause(self, seconds): self.now += max(seconds, 60)


class PersonalOperateTests(unittest.TestCase):
    def operate(self, it):
        with mock.patch.dict(M["operate"].__globals__, say=lambda text: None):
            M["operate"](it, clock=lambda: it.now, pause=it.pause)

    def test_nightly_maintenance_and_the_end_of_the_approval(self):
        it = Fake()                        # 22:00, last check 13:00 the same day
        self.operate(it)
        self.assertEqual(it.log, ["db", "run", "maintain 27 03:30", "run", "maintain 28 03:30", "run"])
        self.assertTrue(it.stop.exists())
        self.assertIsNone(it.child)

    def test_a_missed_night_is_made_up_before_the_start(self):
        it = Fake(ends=T0 + 7200, scrub_age=20 * 3600)
        self.operate(it)
        self.assertEqual(it.log, ["db", "maintain 26 22:00", "run"])

    def test_a_failed_runtime_restarts(self):
        it = Fake(lives=[120], ends=T0 + 7200, scrub_age=600)
        self.operate(it)
        self.assertEqual(it.log, ["db", "run", "run"])

    def test_a_retry_across_half_past_three_still_maintains_once(self):
        it = Fake(lives=[60], ends=T0 + 86400)
        it.now = T0 + 5.5 * 3600 - 90      # 03:28:30, checked at 03:05
        it.last = it.now - 1410
        self.operate(it)
        self.assertEqual([x[:11] for x in it.log], ["db", "run", "maintain 27", "run"])

    def test_maintenance_that_outlasts_the_approval_starts_nothing(self):
        it = Fake(ends=T0 + 5.5 * 3600 + 60)
        maintain = it.maintain

        def slow():
            maintain()
            it.now += 120

        it.maintain = slow
        self.operate(it)
        self.assertEqual(it.log, ["db", "run", "maintain 27 03:30"])
        self.assertTrue(it.stop.exists())

    def test_the_runtime_keeps_the_lock_after_its_supervisor(self):
        with tempfile.TemporaryDirectory() as tmp:
            it = object.__new__(M["Installation"])
            it.work, it.config = Path(tmp), dict(revision="a" * 40, env_file="e", custody_sha256="c")
            it.lock = open(Path(tmp) / "lock", "w")
            with mock.patch.object(M["subprocess"], "Popen") as popen:
                it.launch()
            self.assertEqual(popen.call_args.kwargs["pass_fds"], (it.lock.fileno(),))
            it.lock.close()

    def test_ctrl_c_ends_a_run_and_a_retry_wait_with_stop_in_place(self):
        for lives in ([], [60]):
            it = Fake(lives=lives)
            began, pause = it.now, it.pause

            def tick(seconds):
                pause(seconds)
                it.stopping = it.now - began >= 120

            it.pause = tick
            with self.assertRaisesRegex(Halt, "stopped by you"):
                self.operate(it)
            self.assertEqual(it.log.count("run"), 1)
            self.assertTrue(it.stop.exists())

    def test_stops_when_the_runtime_keeps_failing(self):
        it = Fake(lives=[60] * 9)
        with self.assertRaisesRegex(Halt, "keeps stopping"):
            self.operate(it)
        self.assertEqual(it.log.count("run"), 5)
        self.assertTrue(it.stop.exists())

    def test_never_restarts_over_an_uncertain_delivery(self):
        it = Fake(lives=[120])
        launch = it.launch

        def once():
            it.uncertain = 1
            return launch()

        it.launch = once
        with self.assertRaisesRegex(Halt, "needs inspection"):
            self.operate(it)
        self.assertEqual(it.log.count("run"), 1)
        self.assertTrue(it.stop.exists())

    def test_refuses_outside_the_approval(self):
        it = Fake(ends=T0 - 1)
        with self.assertRaisesRegex(Halt, "not open"):
            self.operate(it)
        self.assertEqual(it.log, [])

    def test_main_puts_stop_back_when_interrupted(self):
        it = Fake()
        it.work, it.config = Path(it.dir.name), dict(revision="a" * 40)
        it.stop.unlink()
        g = M["main"].__globals__

        def install(renewing):
            self.assertTrue((it.work / "operation.lock").exists())      # the lock comes before the configuration
            return it

        with mock.patch.dict(g, STATE=it.work, Installation=install, operate=mock.Mock(side_effect=Halt("stopped by you")),
                             say=lambda text: None), mock.patch("builtins.input", return_value="start"), \
                mock.patch("builtins.print"), mock.patch.object(g["signal"], "signal"):
            self.assertEqual(M["main"](["start"]), 1)
        self.assertTrue(it.stop.exists())
        with mock.patch.dict(g, STATE=it.work, Installation=install), mock.patch("builtins.input", return_value="no"), \
                mock.patch("builtins.print"), self.assertRaises(SystemExit):
            M["main"](["start"])


class RenewalTests(unittest.TestCase):
    """Which session renews, resumes or is refused. The session itself runs in the disposable case L3-RENEWAL."""
    REV = "a" * 40

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.state = Path(self.dir.name)
        self.it = types.SimpleNamespace(config=dict(revision=self.REV), root=self.state / "operator", release=self.state / "release")
        patch = mock.patch.dict(M["renewal_plan"].__globals__, STATE=self.state, renewal_target=lambda it, tool, number: number)
        patch.start()
        self.addCleanup(patch.stop)
        self.tool = dict(CODE_SCOPE="code", render=lambda target, hours, scope: json.dumps(dict(n=target, expires=T0 + hours * 3600)).encode())

    def work(self, n):
        return self.state / f"m2-release-{self.REV[:12]}-renewal-{n}"

    def progress(self, n, done=(), started=None):
        (self.work(n) / "progress.json").write_text(json.dumps(dict(done=list(done), started=started)))

    def plan(self, now=T0):
        return M["renewal_plan"](self.it, self.tool, now)

    def test_new_resumed_finished_and_expired(self):
        path, digest = self.plan()
        self.assertEqual(path.parent, self.work(1))
        self.progress(1, ["PREFLIGHT"])
        self.assertEqual(self.plan(T0 + 3600), (path, digest))                  # an interruption continues the same plan
        self.progress(1, ["CUTOVER", "PARK"])
        self.assertEqual(self.plan()[0].parent, self.work(2))                   # finished: the next renewal
        self.progress(2, ["NEW-BACKUP"])
        self.assertEqual(self.plan(T0 + 25 * 3600)[0].parent, self.work(3))     # expired before the cutover: start afresh

    def test_an_expired_cutover_needs_inspection(self):
        self.plan()
        for done, started in ((["NEW-RESTORE"], "CUTOVER"), (["CUTOVER"], None)):
            self.progress(1, done, started)
            with self.assertRaises(Halt):
                self.plan(T0 + 25 * 3600)

    def test_operation_uses_the_session_that_wrote_the_approval(self):
        self.it.root.mkdir()
        for n, approval in ((1, b"old"), (2, b"new")):
            launch = self.state / f"renewal-{n}/launch-custody"
            launch.mkdir(parents=True)
            (launch / "launch.json").write_text(json.dumps(dict(approval_sha256=sha256(approval).hexdigest())))
            self.work(n).mkdir()
            (self.work(n) / "l3-config.json").write_text(json.dumps(dict(env_file=str(launch.parent / "compose.env"))))
        (self.it.root / "approval.json").write_bytes(b"new")
        self.assertEqual(M["current_session"](self.REV)[0], self.work(2))
        (self.it.root / "approval.json").write_bytes(b"other")
        with self.assertRaises(Halt):
            M["current_session"](self.REV)

    def test_a_renewal_interrupted_while_parking_can_only_be_continued(self):
        self.it.root.mkdir()
        (self.it.root / "approval.json").write_bytes(b"new")       # written by PARK before its own configuration
        base, launch = self.state / f"m2-release-{self.REV[:12]}", self.state / "first/launch-custody"
        launch.mkdir(parents=True)
        (launch / "launch.json").write_text(json.dumps(dict(approval_sha256=sha256(b"old").hexdigest())))
        base.mkdir()
        (base / "l3-config.json").write_text(json.dumps(dict(env_file=str(launch.parent / "compose.env"))))
        path = self.plan()[0]
        self.progress(1, ["CUTOVER"], "PARK")
        with self.assertRaisesRegex(Halt, "run renew again"):
            M["current_session"](self.REV)
        self.assertEqual(M["current_session"](self.REV, True)[0], base)
        self.assertEqual(self.plan(T0 + 60)[0], path)

    def test_an_interrupted_plan_file_does_not_block_the_next_renewal(self):
        self.work(1).mkdir()
        (self.work(1) / "renewal-plan.tmp").write_text("")
        self.assertEqual(self.plan()[0].parent, self.work(2))

    def test_renew_needs_the_typed_word(self):
        log = []
        it = types.SimpleNamespace(release=self.state, approval=lambda: log.append("approval"), put_stop=lambda: log.append("stop"),
                                   start_db=lambda: log.append("db"))
        with mock.patch.dict(M["renew"].__globals__, park=lambda it: log.append("park"), renewal_plan=lambda *a: self.fail("planned")), \
                mock.patch.object(runpy, "run_path", return_value=self.tool), self.assertRaises(Halt):
            M["renew"](it, unlock=None, ask=lambda text: "yes")
        self.assertEqual(log, ["approval", "stop", "db", "park"])

    def test_start_waits_for_a_renewal_about_to_open(self):
        it = Fake(ends=T0 + 7200, scrub_age=600)
        it.approval = lambda: (T0 + 600, T0 + 7200)
        with mock.patch.dict(M["operate"].__globals__, say=lambda text: None):
            M["operate"](it, clock=lambda: it.now, pause=it.pause)
        self.assertEqual(it.log, ["db", "run"])


if __name__ == "__main__":
    unittest.main()
