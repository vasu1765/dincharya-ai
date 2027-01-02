"""Regular operation: STOP, maintenance, restarts and the end of the approval, with a fake installation and clock."""
from datetime import datetime
import errno
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/personal-operate.py"
M = runpy.run_path(str(SCRIPT), run_name="operate_test")
M["operate"].__globals__["STATE"] = Path("/nonexistent")       # never the real private state folder
IST, Halt = M["IST"], M["Halt"]
T0 = datetime(2026, 12, 26, 22, 0, tzinfo=IST).timestamp()


class Child:
    def __init__(self, it, lives):
        self.it, self.dies, self.returncode = it, it.now + lives, None

    def poll(self):
        if self.returncode is None and (self.it.stop.exists() or self.it.now >= self.dies):
            self.returncode = 0 if self.it.stop.exists() else self.it.code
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
        self.uncertain, self.stopping, self.background, self.offline = 0, False, False, 0
        self.told, self.notices, self.failing = [], [], None
        self.docker, self.notes = T0, []            # when Docker is up
        self.copying = threading.Lock()
        self.root, self.asked = Path(self.dir.name) / "operator", False
        self.code, self.began = 1, T0               # how a runtime ends by itself

    def approval(self): return T0 - 60, self.ends
    def scrubbed(self): return self.last
    def start_db(self): self.log.append("db")
    def ready(self): return self.now >= self.docker
    db_up = ready
    def online(self): return self.now >= self.offline
    def app_on(self): return self.serves
    def note(self, state, reason=None): self.notes.append((state, reason))
    def put_stop(self): self.stop.touch()

    def health(self):
        running = self.child is not None and self.child.poll() is None
        return dict(poller=running, worker=running, uncertain=self.uncertain, ui_unsettled=0)

    def maintain(self):
        assert self.stop.exists() and not self.health()["worker"]
        self.last = self.now
        self.log.append(f"maintain {datetime.fromtimestamp(self.now, IST):%d %H:%M}")

    def restore_check(self): return 5, 2
    def tell(self, text): self.told.append(text)
    def notify(self, problem, text): self.notices.append((problem, text))
    def publish(self): self.log += ["publish"] * self.publishes
    publishes = False
    def copy_backup(self): self.log += ["copy"] * self.copies
    copies = False
    def app_service(self, action): self.log += ["service " + action] * self.serves
    serves = False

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

    def test_a_held_delivery_does_not_end_operation_or_maintenance(self):
        it = Fake(lives=[120], ends=T0 + 86400)
        it.uncertain = 1
        self.operate(it)
        self.assertEqual(it.log, ["db", "run", "run", "maintain 27 03:30", "run"])

    def test_the_runtime_starts_within_seconds_of_the_connection_also_after_several_outages(self):
        """The waits after an exit are for a Telegram that does not answer, not for a lost connection."""
        it = Fake(lives=[90, 90, 90], ends=T0 + 7200, scrub_age=600)
        it.code, starts, back = 75, [], []
        launch = it.launch

        def started():
            starts.append(it.now)
            it.offline = it.now + 90 + 70           # away when this runtime ends
            back.append(it.offline)
            return launch()

        it.launch = started
        it.pause = lambda seconds: setattr(it, "now", it.now + seconds)
        self.operate(it)
        self.assertEqual(len(starts), 4)
        self.assertLessEqual(max(start - at for start, at in zip(starts[1:], back)), 5)

    def test_telegram_away_is_waited_for_without_an_end(self):
        it = Fake(lives=[60] * 30, ends=T0 + 86400, scrub_age=600)
        it.code, waits, pause = 75, [], it.pause
        it.pause = lambda seconds: (waits.append(it.now), pause(seconds))
        self.operate(it)
        self.assertEqual(it.log.count("run"), 32)               # 30, one more, and one after the maintenance
        self.assertIn(("waiting for Telegram", None), it.notes)
        self.assertFalse([p for p, _ in it.notices if not p.startswith("approval")])

    def test_a_stop_placed_by_someone_else_is_not_lifted(self):
        it = Fake()
        pause = it.pause

        def tick(seconds):
            pause(seconds)
            it.stop.touch()

        it.pause = tick
        with self.assertRaisesRegex(Halt, "STOP was put in place"):
            self.operate(it)
        self.assertEqual(it.log, ["db", "run"])
        self.assertTrue(it.stop.exists())

    def test_with_the_app_the_bot_also_starts_without_internet(self):
        """The app changes schedules then. A bot that cannot stay without Telegram is not started over and over."""
        for lives, runs in (([], 1), ([1], 2)):
            it = Fake(lives=lives, ends=T0 + 7200)
            it.serves, it.offline, it.code = True, T0 + 3000, M["NO_TELEGRAM"]
            self.operate(it)
            self.assertEqual(it.log.count("run"), runs)
            self.assertNotEqual(it.notes[0][0], "waiting for the internet")
        it = Fake(ends=T0 + 7200)
        it.offline = T0 + 3000
        self.operate(it)
        self.assertEqual(it.notes[0][0], "waiting for the internet")

    def test_a_stop_placed_just_before_maintenance_stays(self):
        it = Fake()
        pause = it.pause

        def tick(seconds):
            pause(seconds)
            if it.now >= M["next_maintenance"](T0) and it.child is not None:
                it.stop.touch()

        it.pause = tick
        with self.assertRaisesRegex(Halt, "STOP was put in place"):
            self.operate(it)
        self.assertEqual(it.log.count("run"), 1)

    def test_an_internet_outage_is_not_a_failure(self):
        it = Fake(lives=[120], ends=T0 + 7200, scrub_age=600)
        it.offline = T0 + 1200                      # away at the start
        launch = it.launch

        def drop():
            if it.log.count("run") == 0:
                it.offline = it.now + 3000          # and again when the first runtime ends
            return launch()

        it.launch = drop
        self.operate(it)
        self.assertEqual(it.log, ["db", "run", "run"])
        self.assertEqual([n[0] for n in it.notes], ["waiting for the internet", "running", "waiting after a failure",
                                                    "waiting for the internet", "running"])

    def test_a_runtime_left_over_is_stopped_or_ends_operation(self):
        for obeys in (True, False):
            it, left = Fake(ends=T0 + 7200, scrub_age=600), [1]
            health = it.health
            it.health = lambda: dict(health(), worker=True) if left else health()
            it.stop_leftover = lambda: (it.log.append("leftover"), obeys and left.clear())
            with mock.patch.object(M["time"], "sleep"):
                if obeys:
                    self.operate(it)
                    self.assertEqual(it.log, ["db", "leftover", "run"])
                else:
                    with self.assertRaisesRegex(Halt, "still running"):
                        self.operate(it)
                    self.assertEqual(it.log, ["db", "leftover"])

    def test_refuses_outside_the_approval(self):
        it = Fake(ends=T0 - 1)
        with self.assertRaisesRegex(Halt, "not open"):
            self.operate(it)
        self.assertEqual(it.log, [])

    def test_start_puts_stop_back_when_interrupted(self):
        it = Fake()
        it.work, it.config = Path(it.dir.name), dict(revision="a" * 40)
        g = M["main"].__globals__

        def install():
            self.assertTrue((it.work / "operation.lock").exists())      # the lock comes before the configuration
            return it

        def interrupted(_it):
            it.stop.unlink()
            raise Halt("stopped by you")

        with mock.patch.dict(g, STATE=it.work, Installation=install, operate=interrupted, say=lambda text: None), \
                mock.patch("builtins.print"), mock.patch.object(g["signal"], "signal"):
            self.assertEqual(M["start"](ask=lambda text: "start"), 1)
            self.assertTrue(it.stop.exists())
            with self.assertRaises(SystemExit):
                M["start"](ask=lambda text: "no")


class State(unittest.TestCase):
    """A private state folder; Windows and the installation are stand-ins."""

    def setUp(self):
        self.it = Fake(ends=T0 + 7200, scrub_age=600)
        self.addCleanup(self.it.dir.cleanup)
        self.state = Path(self.it.dir.name)
        (self.state / "operator").mkdir()
        self.it.stop.unlink()
        self.it.stop = self.stop = self.state / "operator/STOP"
        self.it.config = dict(revision="a" * 40)
        self.g, self.windows, self.said = M["main"].__globals__, [], []
        for patch in (mock.patch.dict(self.g, STATE=self.state, Installation=lambda renewing=False: self.it, say=self.said.append,
                                      windows=self.windows.append),
                      mock.patch.dict(os.environ, WSL_DISTRO_NAME="Distro"), mock.patch.object(self.g["signal"], "signal"),
                      mock.patch.object(self.g["os"], "dup2"), mock.patch("builtins.print")):
            patch.start()
            self.addCleanup(patch.stop)

    def wanted(self):
        return M["autostart"]()

    def boot(self):
        """What a Windows login does, on the fake clock."""
        real = self.g["background"]
        with mock.patch.dict(self.g, background=lambda it: real(it, lambda: it.now, it.pause)):
            try:
                return M["run"]()
            finally:
                if getattr(self.it, "lock", None):          # the process ends
                    self.it.lock.close()


class RestoreCheckTests(State):
    """The weekly proof that the backup restores: on its own schedule, apart from the renewal, and never in the way of reminders."""
    def operate(self, it):
        with mock.patch.dict(M["operate"].__globals__, say=lambda text: None):
            M["operate"](it, clock=lambda: it.now, pause=it.pause)

    def checks(self, it, fails=()):
        nights = []

        def check():
            assert it.stop.exists() and not it.health()["worker"]
            nights.append(datetime.fromtimestamp(it.now, IST).day)
            if len(nights) in fails:
                raise subprocess.CalledProcessError(1, "secret")
            return 5, 2

        it.restore_check = check
        self.operate(it)
        return nights

    def record(self): return json.loads((self.state / "restore-check.json").read_bytes())

    def test_once_a_week_through_a_whole_approval(self):
        it = Fake(ends=T0 + 35 * 86400)
        self.assertEqual(self.checks(it), [27, 3, 10, 17, 24])
        self.assertEqual(sum(x.startswith("maintain") for x in it.log), 35)
        self.assertEqual(self.record()["rows"], 5)
        self.assertEqual(len(it.told), 5)                       # the last five nights: the approval ends soon

    def test_a_failure_is_told_repeated_nightly_and_holds_nothing_back(self):
        it = Fake(ends=T0 + 10 * 86400)
        self.assertEqual(self.checks(it, fails=(1, 2)), [27, 28, 29, 5])
        self.assertEqual(it.log.count("run"), 11)
        self.assertEqual(sum("restored failed" in x for x in it.told), 2)
        self.assertNotIn("problem", self.record())

    def test_backups_are_private_whatever_the_login_shell_uses(self):
        it, seen = object.__new__(M["Installation"]), []
        it._restore_check = lambda *_: seen.append(os.umask(0o077))
        previous = os.umask(0o022)
        try:
            it.restore_check()
            self.assertEqual((seen, os.umask(0o022)), ([0o077], 0o022))
        finally:
            os.umask(previous)

    def test_a_failure_keeps_the_last_success(self):
        passed = T0 - 8 * 86400
        (self.state / "restore-check.json").write_text(json.dumps(dict(at=passed, passed=passed, rows=1, tables=1)))
        self.checks(Fake(ends=T0 + 86400), fails=(1,))
        self.assertEqual((self.record()["passed"], self.record()["problem"]), (passed, "CalledProcessError"))


class BackgroundTests(State):
    def test_nothing_runs_unless_enabled(self):
        for state in ("off", "halted", "renewing"):
            M["set_autostart"](state)
            self.assertEqual(self.boot(), 0)
            self.assertEqual((self.it.log, self.wanted()), ([], state))
            self.assertTrue(self.stop.exists())             # also when a power loss left it absent
            self.stop.unlink()

    def test_after_a_power_loss_stop_comes_back_before_docker_and_operation_resumes(self):
        M["set_autostart"]("on")
        self.it.docker = T0 + 1500                          # a late Docker Desktop
        ready = self.it.ready

        def checked():
            self.assertTrue(self.stop.exists())
            return ready()

        self.it.ready = checked
        self.assertEqual(self.boot(), 0)
        self.assertEqual(self.it.log, ["db", "run"])
        self.assertGreaterEqual(self.it.now, self.it.ends)
        self.assertTrue(self.stop.exists())
        self.assertEqual(self.wanted(), "on")
        self.assertRegex(self.it.notes[-1][1], "approval has ended")

    def test_docker_never_starts(self):
        M["set_autostart"]("on")
        self.it.docker, self.it.ends = T0 * 2, T0 + 5 * 3600
        self.assertEqual(self.boot(), 0)
        self.assertLess(self.it.now - T0, 3700)
        self.assertEqual((self.it.log, self.wanted()), ([], "on"))          # the next login tries again
        self.assertRegex(self.it.notes[-1][1], "within an hour")
        self.it.docker = T0
        self.boot()
        self.assertEqual(self.it.log, ["db", "run"])

    def test_a_stop_nobody_asked_for_is_told_to_the_owner(self):
        class Real(Fake):                       # as the installation has it: `halted` also reads as stopping
            stopping = property(lambda it: M["autostart"]() != "on", lambda it, value: None)

        M["set_autostart"]("on")
        self.it.__class__, self.it.lives = Real, [60] * 9
        self.boot()
        self.assertEqual(self.wanted(), "halted")
        self.assertIn("The bot has stopped: the runtime keeps stopping", self.it.told[-1])
        (problem, text), = [n for n in self.it.notices if n[0].startswith("stop")]
        self.assertEqual(problem, f"stop {T0}")
        self.assertIn("The bot has stopped: the runtime keeps stopping", text)
        self.assertIn("run enable", text)

    def test_the_end_of_the_approval_and_docker_away_are_told_in_telegram(self):
        M["set_autostart"]("on")
        self.it.docker = T0 * 2
        self.it.ends = T0 + 5 * 3600
        self.boot()
        self.assertEqual([p for p, _ in self.it.notices], [f"stop {T0}"])
        self.assertIn("Docker", self.it.notices[0][1])
        self.it.docker, self.it.notices = T0, []
        for _login in range(2):
            self.boot()                         # Installation.notify sends one problem once
        self.assertEqual({p for p, _ in self.it.notices}, {f"approval {self.it.ends}", f"ended {self.it.ends}"})
        self.assertIn("Run renew", self.it.notices[-1][1])

    def test_a_stop_by_hand_is_not_told_in_telegram(self):
        M["set_autostart"]("on")
        launch = self.it.launch
        self.it.ends = T0 + 86400 * 20

        def launched():
            child = launch()
            self.stop.touch()
            return child

        self.it.launch = launched
        self.assertEqual(self.boot(), 1)
        self.assertRegex(self.it.notes[-1][1], "STOP was put in place")
        self.assertEqual(self.it.notices, [])

    def test_an_installation_that_cannot_be_read_is_told_in_telegram(self):
        M["set_autostart"]("on")
        (self.state / "operator/approval.json").write_text(json.dumps(dict(owner=101)))
        (self.state / "operator/bot.key").write_text("invented-token\n")
        sent = []
        with mock.patch.dict(self.g, Installation=mock.Mock(side_effect=Halt("no completed release")),
                             telegram=lambda token, owner, text: sent.append((owner, text)) or True):
            self.assertEqual(M["run"](), 1)
        self.assertEqual(self.wanted(), "halted")
        (owner, text), = sent
        self.assertEqual(owner, 101)
        self.assertIn("no completed release", text)

    def test_a_shutdown_is_not_told(self):
        M["set_autostart"]("on")
        self.it.launch = lambda: self.fail("it must not start")
        self.it.stopping = True
        self.boot()
        self.assertEqual(self.it.told, [])

    def test_a_halt_is_not_retried_by_the_next_login(self):
        def refused():
            self.it.start_db = mock.Mock(side_effect=Halt("the database did not become healthy"))

        def failing():
            self.it.lives = [60] * 9

        for arrange, reason, runs in ((failing, "keeps stopping", 5), (refused, "did not become healthy", 0)):
            self.it.log, self.it.now, self.it.child = [], T0, None
            M["set_autostart"]("on")
            arrange()
            self.assertEqual(self.boot(), 1)
            self.assertRegex(self.it.notes[-1][1], reason)
            for _login in range(2):
                self.assertEqual(self.boot(), 0)
            self.assertEqual((self.it.log.count("run"), self.wanted()), (runs, "halted"))
            self.assertTrue(self.stop.exists())

    def test_a_halt_in_a_terminal_is_not_retried_either(self):
        M["set_autostart"]("on")
        with mock.patch.dict(self.g, operate=mock.Mock(side_effect=Halt("a runtime is still running"))):
            self.assertEqual(M["start"](ask=lambda text: "start"), 1)
        self.assertEqual(self.wanted(), "halted")

    def test_docker_restarting_is_waited_for_and_any_other_error_halts(self):
        for outage in (True, False):
            self.it.log, self.it.now, self.it.lives, self.it.child, self.it.docker = [], T0, [60], None, T0
            M["set_autostart"]("on")
            health, broken = Fake.health, [1]

            def failing():
                if self.it.log.count("run") == 1 and broken:
                    broken.clear()
                    if outage:
                        self.it.docker = self.it.now + 600
                    raise subprocess.CalledProcessError(1, "docker")
                return health(self.it)

            self.it.health = failing
            self.assertEqual(self.boot(), 0 if outage else 1)
            self.assertEqual(self.it.log, ["db", "run", "db", "run"] if outage else ["db", "run"])
            self.assertEqual(self.wanted(), "on" if outage else "halted")
            self.assertTrue(self.stop.exists())

    def test_endless_outages_end(self):
        M["set_autostart"]("on")
        self.it.ends = T0 + 86400
        self.it.health = mock.Mock(side_effect=subprocess.CalledProcessError(1, "docker"))
        self.it.db_up = lambda: False
        self.assertEqual(self.boot(), 1)
        self.assertEqual((self.it.health.call_count, self.wanted()), (5, "halted"))

    def test_a_shutdown_resumes_at_the_next_login(self):
        M["set_autostart"]("on")
        pause = self.it.pause

        def tick(seconds):
            pause(seconds)
            self.it.stopping = True

        self.it.pause = tick
        self.assertEqual(self.boot(), 1)
        self.assertTrue(self.stop.exists())
        self.it.pause, self.it.stopping = pause, False
        self.assertEqual(self.boot(), 0)
        self.assertEqual((self.it.log.count("run"), self.wanted()), (2, "on"))

    def test_a_second_instance_is_refused(self):
        M["set_autostart"]("on")
        lock = M["take_lock"]()
        with mock.patch.object(self.g["time"], "monotonic", side_effect=range(0, 10**6, 20)):
            self.assertEqual(self.boot(), 1)
            for command in ("start", "enable"):
                with self.assertRaises(SystemExit):
                    M[command](ask=lambda text: self.fail("asked"))
        self.assertEqual(self.it.log, [])
        lock.close()

    def test_enable_needs_the_word_and_an_open_approval(self):
        now = time.time()
        self.it.approval = lambda: (now - 60, now + 600)
        with self.assertRaises(SystemExit):
            M["enable"](ask=lambda text: "yes")
        self.it.approval = lambda: (now - 600, now - 60)
        with self.assertRaisesRegex(Halt, "run renew"):
            M["enable"](ask=lambda text: self.fail("asked"))
        self.assertEqual((self.windows, self.wanted()), ([], "off"))

    def test_enable_starts_it_as_a_login_does_and_undoes_itself_if_windows_does_not(self):
        now = time.time()
        self.it.approval = lambda: (now - 60, now + 600)

        def windows(script):
            self.windows.append(script)
            if "Start-Process" in script:
                M["take_lock"](0).close()                   # free for the background run
                self.assertEqual(self.wanted(), "on")
                M["write_json"]("operation-status.json", dict(state="running", at=time.time() + 1))

        with mock.patch.dict(self.g, windows=windows), mock.patch.object(self.g["time"], "sleep"):
            self.assertEqual(M["enable"](ask=lambda text: "enable"), 0)
        self.assertEqual((self.state / "autostart/personal-operate.py").read_bytes(), SCRIPT.read_bytes())
        self.assertIn(f"-d Distro --cd ~ -- {sys.executable} -B {self.state}/autostart/personal-operate.py run'", self.windows[0])
        M["set_autostart"]("off")
        with mock.patch.dict(self.g, windows=mock.Mock(side_effect=Halt("no"))), self.assertRaises(Halt):
            M["enable"](ask=lambda text: "enable")
        self.assertEqual(self.wanted(), "off")
        self.assertTrue(self.stop.exists())

    def test_disable_during_the_restart_after_a_renewal_wins(self):
        M["set_autostart"]("renewing")
        lock = M["take_lock"](0)

        def windows(script):
            self.assertNotIn("Start-Process", script)
            M["set_autostart"]("off")                       # typed in another terminal meanwhile

        with mock.patch.dict(self.g, windows=windows):
            self.assertFalse(M["go_on"](lock, "renewing"))
        lock.close()
        self.assertEqual(self.wanted(), "off")

    def renew(self, renewed, word="renew"):
        with mock.patch.dict(self.g, renew=renewed), mock.patch.object(self.g["os"], "umask"):
            return M["renewal"](ask=lambda text: word)

    def test_renew_goes_on_by_itself_only_when_it_was_enabled(self):
        for before, after, resumed in (("on", "on", 1), ("renewing", "on", 1), ("halted", "halted", 0), ("off", "off", 0)):
            M["set_autostart"](before)

            def renewed(_it, unlock):
                self.assertNotEqual(self.wanted(), "on")    # a login meanwhile starts nothing
                self.assertIsNone(M["take_lock"](0))

            def go_on(_lock, wanted):
                if M["autostart"]() == wanted:
                    self.windows.append("go")
                    M["set_autostart"]("on")
                    return True

            with mock.patch.dict(self.g, go_on=go_on):
                self.assertEqual(self.renew(renewed), 0)
            self.assertEqual((self.wanted(), len(self.windows)), (after, resumed))
            self.windows.clear()

    def test_renew_without_the_word_changes_nothing_and_a_failed_one_stays_stopped(self):
        M["set_autostart"]("on")
        with self.assertRaises(SystemExit):
            self.renew(lambda it, unlock: self.fail("renewed"), word="yes")
        self.assertEqual(self.wanted(), "on")
        self.assertFalse(self.stop.exists())                # a running operation is not touched
        self.assertEqual(self.renew(mock.Mock(side_effect=Halt("no"))), 1)
        self.assertEqual((self.wanted(), self.windows), ("renewing", []))
        self.assertTrue(self.stop.exists())

    def test_a_halt_while_renew_waits_is_kept(self):
        M["set_autostart"]("on")
        take = M["take_lock"]

        def halted(*a, **kw):
            M["set_autostart"]("halted")
            return take(*a, **kw)

        with mock.patch.dict(self.g, take_lock=halted):
            self.assertEqual(self.renew(lambda it, unlock: None), 0)
        self.assertEqual((self.wanted(), self.windows), ("halted", []))


class Direct:
    """A thread that has finished when it was started."""
    def __init__(self, target, args, daemon):
        self.start = lambda: target(*args)


class TelegramNotices(unittest.TestCase):
    """What needs the owner is told in Telegram once per problem. Neither it nor the facts for /status can hold up the bot."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.state = Path(self.dir.name)
        self.said, self.sent = [], []
        patch = mock.patch.dict(M["operate"].__globals__, STATE=self.state, say=self.said.append,
                                telegram=lambda token, owner, text: self.sent.append((token, owner, text)) or True,
                                threading=types.SimpleNamespace(Thread=Direct, Lock=threading.Lock))
        patch.start()
        self.addCleanup(patch.stop)
        self.g = M["operate"].__globals__

    def installation(self):
        it = object.__new__(M["Installation"])
        it.root = self.state / "operator"
        it.root.mkdir(exist_ok=True)
        (it.root / "approval.json").write_text(json.dumps(dict(owner=101)))
        (it.root / "bot.key").write_text("invented-token\n")
        it.scrubbed, it.copying = lambda: T0, threading.Lock()
        return it

    def test_once_per_problem_also_after_a_restart(self):
        for _start in range(2):
            self.installation().notify("approval 1", "ends")
        self.assertEqual(self.sent, [("invented-token", 101, "ends")])
        self.installation().notify("approval 2", "ends again")
        self.assertEqual(len(self.sent), 2)

    def test_not_sent_is_tried_again_and_an_unknown_outcome_is_not(self):
        with mock.patch.dict(self.g, telegram=lambda *a: False):
            self.installation().notify("a", "text")
        self.installation().notify("a", "text")
        self.assertEqual(len(self.sent), 1)
        with mock.patch.dict(self.g, telegram=mock.Mock(side_effect=TimeoutError("invented-token"))):
            self.installation().notify("b", "text")
        self.installation().notify("b", "text")
        self.assertEqual(len(self.sent), 1)
        self.assertNotIn("invented-token", " ".join(self.said))

    def test_a_message_certainly_not_sent_waits_also_while_halted(self):
        with mock.patch.dict(self.g, telegram=lambda *a: False):
            self.installation().notify("stop 1", "The bot has stopped.")
            self.assertFalse(M["send_waiting"](self.state / "operator"))
        M["set_autostart"]("halted")
        answers, waits = [False, False, True], []
        with mock.patch.dict(self.g, telegram=lambda token, owner, text: self.sent.append(text) or answers.pop(0)), \
                mock.patch.object(self.g["time"], "sleep", waits.append):
            M["wait_to_tell"]()
        self.assertEqual((len(self.sent), len(waits)), (3, 2))
        self.assertRegex(self.sent[-1], r"^\d\d \w{3} \d\d:\d\d: The bot has stopped\.$")
        self.assertTrue(M["send_waiting"](self.state / "operator"))
        self.assertEqual(len(self.sent), 3)

    def test_an_unknown_outcome_of_a_waiting_message_is_not_repeated(self):
        with mock.patch.dict(self.g, telegram=lambda *a: False):
            self.installation().notify("stop 1", "x")
        with mock.patch.dict(self.g, telegram=mock.Mock(side_effect=TimeoutError)):
            self.assertTrue(M["send_waiting"](self.state / "operator"))
        self.assertTrue(M["send_waiting"](self.state / "operator"))
        self.assertEqual(self.sent, [])

    def test_a_choice_of_the_owner_ends_the_waiting(self):
        with mock.patch.dict(self.g, telegram=lambda *a: False):
            self.installation().notify("stop 1", "x")
            M["set_autostart"]("halted")
            with mock.patch.object(self.g["time"], "sleep", lambda _: M["set_autostart"]("off")):
                M["wait_to_tell"]()

    def test_the_next_start_sends_what_waits(self):
        it = self.installation()
        with mock.patch.dict(self.g, telegram=lambda *a: False):
            it.notify("stop 1", "x")
        it.copy_backup = mock.Mock()
        M["tell_problems"](it, T0, T0 + 86400 * 20)
        self.assertEqual(len(self.sent), 1)

    def test_nothing_is_sent_that_cannot_be_recorded(self):
        with mock.patch.dict(self.g, write_json=mock.Mock(side_effect=OSError)):
            self.installation().notify("a", "text")
        self.assertEqual(self.sent, [])

    def test_what_telegram_certainly_did_not_take(self):
        def outcome(status=200, **errors):
            with mock.patch("http.client.HTTPSConnection") as opened:
                line = opened.return_value
                line.getresponse.return_value.status = status
                for name, error in errors.items():
                    getattr(line, name).side_effect = error
                return M["telegram"]("t", 101, "text")

        for error in (socket.gaierror(), ConnectionRefusedError(), OSError(errno.ENETUNREACH, "x"), OSError(errno.EHOSTUNREACH, "x"),
                      TimeoutError(), TimeoutError(errno.ETIMEDOUT, "x")):
            self.assertIs(outcome(connect=error), False)
        self.assertIs(outcome(429), False)
        self.assertIs(outcome(), True)
        for case in (dict(status=502), dict(request=TimeoutError()), dict(request=OSError(errno.ENETUNREACH, "x")),
                     dict(getresponse=TimeoutError()), dict(getresponse=ConnectionResetError())):
            with self.assertRaises(OSError):
                outcome(**case)

    def test_at_night_it_makes_no_sound(self):
        for hour, silent in ((3, True), (9, False)):
            with mock.patch("http.client.HTTPSConnection") as opened, \
                    mock.patch.object(self.g["time"], "time", return_value=datetime(2026, 12, 27, hour, 33, tzinfo=IST).timestamp()):
                opened.return_value.getresponse.return_value.status = 200
                self.assertTrue(M["telegram"]("t", 101, "text"))
            self.assertEqual(json.loads(opened.return_value.request.call_args.args[2]), dict(chat_id=101, text="text", disable_notification=silent))

    def operate(self, it):
        M["operate"](it, clock=lambda: it.now, pause=it.pause)

    def test_the_approval_and_a_failed_restore_check_are_told_beside_the_running_bot(self):
        it = Fake(ends=T0 + 86400 * 6, scrub_age=600)
        it.notify = lambda problem, text: (it.notices.append((problem, text)), self.assertFalse(it.stop.exists()))
        it.restore_check = mock.Mock(side_effect=ValueError)
        self.operate(it)
        self.assertEqual({p for p, _ in it.notices}, {f"approval {it.ends}", "restore check since None"})
        self.assertIn("Run renew", dict(it.notices)[f"approval {it.ends}"])
        self.assertGreater(it.log.count("run"), 4)

    def test_nothing_is_told_when_all_is_well(self):
        it = Fake(ends=T0 + 86400 * 20, scrub_age=600)
        launch = it.launch
        it.launch = lambda: (setattr(it, "stopping", len(it.log) > 8), launch())[1]
        with self.assertRaises(Halt):
            self.operate(it)
        self.assertEqual((it.notices, it.failing), ([], None))

    def test_a_failed_maintenance_is_told_after_the_stop(self):
        for asked in (False, True):
            it = Fake(scrub_age=20 * 3600)

            def maintain():
                it.stopping = asked
                raise ValueError

            it.maintain, it.asked = maintain, False
            with mock.patch.object(M["signal"], "signal"):
                self.assertEqual(M["supervise"](it, self.operate), 1)
            self.assertEqual([p for p, _ in it.notices], [] if asked else [f"maintenance since {it.last}"])
            self.assertTrue(it.stop.exists())
            self.assertNotIn("run", it.log)

    def test_a_recovered_maintenance_is_not_told_after_a_later_stop(self):
        """Docker went away after the maintenance was recorded. The next attempt finds it done; then the runtime keeps stopping."""
        it = Fake(scrub_age=20 * 3600, lives=[60] * 9, ends=T0 + 86400 * 20)
        done, broken = it.maintain, [1]

        def maintain():
            done()
            if broken.pop():
                it.docker = it.now + 600
                raise ValueError

        it.maintain = maintain
        work = lambda it: M["background"](it, clock=lambda: it.now, pause=it.pause)
        with mock.patch.object(M["signal"], "signal"):
            self.assertEqual(M["supervise"](it, work), 1)
        self.assertEqual((it.log.count("run"), [p for p, _ in it.notices]), (5, [f"stop {T0}"]))

    def test_the_facts_for_status_are_written_before_every_start(self):
        it = Fake(lives=[120], ends=T0 + 7200, scrub_age=600)
        it.publishes = True
        self.operate(it)
        self.assertEqual(it.log, ["db", "publish", "run", "publish", "run"])

    def test_the_facts_and_a_disk_that_refuses_them(self):
        it = self.installation()
        M["write_json"]("restore-check.json", dict(at=T0, passed=T0 - 9, problem="ValueError"))
        it.publish()
        path = it.root / "host-status.json"
        self.assertEqual(json.loads(path.read_bytes()), dict(maintenance=T0, check=T0, passed=T0 - 9))
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        with mock.patch.object(self.g["os"], "replace", side_effect=OSError):
            it.publish()
        self.assertIn("not written: OSError", self.said[-1])


class BackupCopyTests(unittest.TestCase):
    """The copy outside the laptop: only when the owner set it up, once per nightly backup, beside the running bot."""
    setUp, installation, operate = TelegramNotices.setUp, TelegramNotices.installation, TelegramNotices.operate

    def installed(self, setup=True):
        it = self.installation()
        it.work = self.state / "work"
        (it.work / "daily-backups").mkdir(parents=True, exist_ok=True)
        if setup:
            M["write_json"]("backup-copy.json", dict(folder="f" * 20, config="/c", rclone="/r"))
        return it

    def archive(self, it, name, at):
        path = it.work / "daily-backups" / (name * 64 + ".cms")
        path.write_bytes(b"x")
        os.utime(path, (at, at))
        return path

    def copy(self, it, **outcome):
        with mock.patch.object(self.g["subprocess"], "run", **outcome) as run:
            it.copy_backup()
        return [call.args[0] for call in run.call_args_list]

    def test_off_without_the_setup_and_without_a_backup(self):
        it = self.installed(setup=False)
        self.archive(it, "a", T0)
        self.assertEqual(self.copy(it), [])
        self.assertEqual(self.copy(self.installed()) != [], True)
        (it.work / "daily-backups" / ("a" * 64 + ".cms")).unlink()
        (self.state / "backup-copy-status.json").unlink()
        self.assertEqual(self.copy(it), [])

    def test_the_newest_backup_once(self):
        it = self.installed()
        self.archive(it, "a", T0 - 86400)
        new = self.archive(it, "b", T0)
        self.assertEqual(self.copy(it), [[sys.executable, "-B", "scripts/daily-drive-upload.py", str(new), "--config", "/c",
                                          "--folder", "f" * 20, "--rclone", "/r"]])
        self.assertEqual(self.copy(it), [])
        done = json.loads((self.state / "backup-copy-status.json").read_bytes())
        self.assertEqual(done["at"], done["passed"])
        self.assertEqual(json.loads((it.root / "host-status.json").read_bytes())["copy"], dict(at=done["at"], passed=done["at"]))
        self.assertEqual(self.sent, [])

    def test_a_failure_is_told_once_and_the_next_night_tries_again(self):
        it = self.installed()
        for night, name in enumerate("abc"):
            self.archive(it, name, T0 + night)
            wrong = subprocess.CalledProcessError(1, "invented-secret") if night < 2 else None
            self.assertEqual(len(self.copy(it, side_effect=wrong)), 1)
            self.assertEqual(self.copy(it), [])
        self.assertEqual(len(self.sent), 1)
        self.assertIn("copy of your backup outside the laptop failed", self.sent[0][2])
        self.assertNotIn("invented-secret", " ".join(self.said))
        self.archive(it, "d", T0 + 9)
        self.copy(it, side_effect=OSError)
        self.assertEqual(len(self.sent), 2)                     # a new problem after a success

    def test_a_broken_setup_or_disk_stops_nothing(self):
        it = self.installed()
        self.archive(it, "a", T0)
        M["write_json"]("backup-copy.json", dict(folder="f"))
        self.assertEqual(self.copy(it), [])
        self.assertEqual(len(self.sent), 1)
        with mock.patch.dict(self.g, write_json=mock.Mock(side_effect=OSError)):
            it.copy_backup()

    def test_it_follows_the_start_of_the_bot(self):
        it = Fake(ends=T0 + 7200, scrub_age=20 * 3600)
        it.copies = it.publishes = True
        self.operate(it)
        self.assertEqual(it.log, ["db", "maintain 26 22:00", "publish", "run", "copy"])

    def test_a_start_without_internet_does_not_use_up_the_one_try(self):
        """Review M12: with the app on, the bot starts before the Wi-Fi is back. The copy of last night must still be made."""
        it = Fake(ends=T0 + 7200, scrub_age=20 * 3600)
        it.serves, it.offline, copied = True, T0 + 600, []
        it.copy_backup = lambda: copied.append(it.online())
        self.operate(it)
        self.assertTrue(copied and all(copied), f"copies tried with a connection: {copied}")


# The real program and real processes; only the installation is a stand-in: a shell that runs until STOP.
STAND_IN = """
import json, runpy, subprocess, sys, time
M = runpy.run_path(sys.argv[1], run_name="stand_in"); g = M["main"].__globals__
class Stand(M["Installation"]):
    def __init__(self, renewing=False):
        self.root = g["STATE"] / "operator"; self.stop = self.root / "STOP"; self.config = dict(revision="a" * 40)
        self.child, self.lock, self.background, self.asked, self.began = None, None, False, False, time.time()
        self.failing, self.copying = None, g["threading"].Lock()
    def approval(self): return time.time() - 60, time.time() + 86400 * 3
    def scrubbed(self): return time.time()
    def start_db(self): pass
    def db_up(self): return True
    def online(self): return True
    def health(self): return dict(poller=False, worker=False, uncertain=0, ui_unsettled=0)
    def notify(self, problem, text): pass
    def launch(self):
        self.child = subprocess.Popen(["bash", "-c", 'echo x >> "$1/launches"; until [ -e "$1/STOP" ]; do sleep 0.1; done', "-",
                                       str(self.root)], start_new_session=True, pass_fds=(self.lock.fileno(),))
        return self.child
g.update(Installation=Stand, windows=lambda script: None)
sys.exit(M["main"](sys.argv[2:]))
"""


class ProcessTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.state = Path(self.dir.name) / ".local/state/dincharya-personal"
        (self.state / "operator").mkdir(parents=True)
        self.stop, self.env = self.state / "operator/STOP", dict(os.environ, HOME=self.dir.name, PYTHONDONTWRITEBYTECODE="1")
        self.command = [sys.executable, "-B", "-c", STAND_IN, str(SCRIPT)]
        self.addCleanup(self.stop.touch)                    # whatever failed, the stand-in runtime ends

    def do(self, command):
        return subprocess.run([*self.command, command], env=self.env, capture_output=True, text=True, timeout=30)

    def until(self, true):
        end = time.monotonic() + 20
        while not true():
            if time.monotonic() > end:
                self.fail((self.state / "operation-background.log").read_text())
            time.sleep(0.05)

    def status(self):
        path = self.state / "operation-status.json"
        return json.loads(path.read_bytes()) if path.exists() else {}

    def detached(self):
        """The launching shell ends at once, as wslg.exe has no terminal."""
        before = self.status().get("pid")
        subprocess.run(["setsid", "bash", "-c", '"$@" run </dev/null &', "-", *self.command], env=self.env, check=True, timeout=10)
        self.until(lambda: self.status().get("state") == "running" and self.status()["pid"] != before)
        self.assertFalse(self.stop.exists())
        return self.status()["pid"]

    def test_detached_run_sigterm_resume_and_disable(self):
        (self.state / "autostart.json").write_text(json.dumps(dict(state="on")))
        pid = self.detached()
        self.assertIn("in the background", self.do("status").stdout)
        self.assertNotEqual(self.do("run").returncode, 0)                   # a second one
        os.kill(pid, signal.SIGTERM)
        self.until(lambda: self.status()["state"] == "stopped")
        self.assertTrue(self.stop.exists())
        self.assertIn("on; starts at every Windows login", self.do("status").stdout)
        self.detached()                                                     # the next login
        done = self.do("disable")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(self.stop.exists())
        self.assertEqual(self.do("run").returncode, 0)
        self.assertIn("Background: off", self.do("status").stdout)
        self.assertEqual((self.state / "operator/launches").read_text().count("x"), 2)

    def test_a_supervisor_killed_outright_leaves_a_runtime_that_disable_ends(self):
        (self.state / "autostart.json").write_text(json.dumps(dict(state="on")))
        os.kill(self.detached(), signal.SIGKILL)
        self.until(lambda: "left over" in self.do("status").stdout)
        self.assertEqual(self.do("disable").returncode, 0)
        self.assertTrue(self.stop.exists())
        self.assertIn("without a normal stop", self.do("status").stdout)


class AppServiceTests(unittest.TestCase):
    """The service for the phone beside the bot: a fault there is never one of the bot."""
    setUp, installation, operate = TelegramNotices.setUp, TelegramNotices.installation, TelegramNotices.operate

    def installed(self, script, enabled=True):
        it = self.installation()
        it.release, it.lock = self.state / "release", None
        (it.release / "scripts").mkdir(parents=True)
        (it.release / "scripts/personal-api.py").write_text(script)
        if enabled is not None:
            (self.state / "api").mkdir()
        if enabled:
            (self.state / "api/enabled").touch()
        return it

    def log(self):
        return (self.state / "api/service.log").read_text()

    def until_logged(self, text):
        end = time.monotonic() + 20
        while text not in self.log():
            self.assertLess(time.monotonic(), end)
            time.sleep(0.05)

    def test_it_starts_after_the_database_and_before_the_bot(self):
        it = Fake(lives=[120], ends=T0 + 7200, scrub_age=600)
        it.serves = True
        self.operate(it)
        self.assertEqual(it.log, ["db", "service start", "run", "run"])

    def test_a_start_that_hangs_delays_nothing_and_keeps_the_lock(self):
        it = self.installed("import sys, time; print(sys.argv[1:], flush=True); time.sleep(3)")
        it.lock = self.g["take_lock"](0)
        began = time.monotonic()
        it.app_service("start")
        self.assertLess(time.monotonic() - began, 2)
        self.until_logged("['start', '--auto']")
        it.lock.close()
        self.assertIsNone(self.g["take_lock"](0))           # so disable and renew stop the service only after this start
        lock = self.g["take_lock"](20)
        self.assertIsNotNone(lock)
        lock.close()

    def test_switched_off_or_an_earlier_release_starts_nothing(self):
        it = self.installed("raise SystemExit(1)", enabled=False)
        it.app_service("start")
        self.assertFalse((self.state / "api/service.log").exists())
        (self.state / "api/enabled").touch()
        (it.release / "scripts/personal-api.py").unlink()
        it.app_service("start")
        it.app_service("stop")
        self.assertFalse((self.state / "api/service.log").exists())
        self.assertEqual(self.said, [])

    def test_stop_waits_also_when_switched_off_and_a_fault_is_only_said(self):
        it = self.installed("import time; time.sleep(0.5); print('done')", enabled=False)
        it.app_service("stop")
        self.assertEqual(self.log(), "done\n")
        (it.release / "scripts/personal-api.py").write_text("raise SystemExit(1)")
        it.app_service("stop")
        self.assertIn("did not stop", self.said[-1])
        with mock.patch.object(self.g["subprocess"], "Popen", side_effect=OSError):
            it.app_service("stop")
        self.assertIn("The bot is not affected", self.said[-1])

    def test_disable_stops_it_before_the_database_is_looked_at(self):
        it = Fake()
        it.serves, it.db_up = True, lambda: it.log.append("db?")
        (self.state / "operator").mkdir()
        with mock.patch.dict(self.g, Installation=lambda: it, windows=lambda script: None), mock.patch("builtins.print"):
            self.assertEqual(M["disable"](), 0)
        self.assertEqual(it.log, ["service stop", "db?"])

    def test_the_service_gets_the_facts_and_the_end_of_the_approval(self):
        it = self.installed("")
        (self.state / "operator").mkdir(exist_ok=True)
        (self.state / "operator/approval.json").write_text(json.dumps(dict(end=T0 + 5)))
        it.publish()
        path = self.state / "api/host-status.json"
        self.assertEqual(json.loads(path.read_bytes()), dict(maintenance=T0, check=None, passed=None, approval_end=T0 + 5))
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)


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

    def plan(self):
        return M["renewal_plan"](self.it, self.tool)

    def test_only_a_begun_cutover_is_continued(self):
        path, digest, begun = self.plan()
        self.assertEqual((path.parent, begun), (self.work(1), False))
        self.progress(1, ["PREFLIGHT", "NEW-BACKUP"])
        self.assertEqual(self.plan()[0].parent, self.work(2))                   # the bot may have been used since: a new backup
        for done, started in ((["NEW-RESTORE"], "CUTOVER"), (["CUTOVER"], None)):
            self.progress(2, done, started)
            self.assertEqual((self.plan()[0].parent, self.plan()[2]), (self.work(2), True))
        self.progress(2, ["CUTOVER", "PARK"])
        self.assertEqual(self.plan()[0].parent, self.work(3))                   # finished: the next renewal

    def test_an_undone_cutover_leads_to_a_new_renewal(self):
        """Works with the installed release's session too: only its window and its next cutover are replaced."""
        self.plan()
        self.progress(1, ["NEW-RESTORE"], "CUTOVER")
        self.it.root.mkdir()
        (self.it.root / "approval.json").write_text(json.dumps(dict(end=T0)))
        self.it.approval = self.it.put_stop = lambda: None
        seen, test = [], self
        self.it.app_service, self.it.start_db = seen.append, lambda: seen.append("db")

        class Session:
            def __init__(self, plan, digest, ask, unlock):
                self.n, self.lock = plan["n"], mock.Mock()

            def window(self):
                seen.append("window")

            def new_cutover(self):
                seen.append("cutover")

            def execute(self):
                seen.append(self.n)
                self.window()
                if self.n == 1:
                    test.progress(1, ["NEW-RESTORE"])       # cancelled: nothing is started any more
                self.new_cutover()

        tool = dict(self.tool, Session=Session, approved=lambda path, digest: json.loads(path.read_bytes()))
        with mock.patch.dict(M["renew"].__globals__, park=lambda it: None, say=lambda text: None), \
                mock.patch.object(M["runpy"], "run_path", lambda *a, **k: tool):
            M["renew"](self.it, unlock=None)
        self.assertEqual(seen, ["stop", "db", 1, 2, "window", "cutover"])    # the app's service ends before the database is needed

    def test_nothing_starts_after_an_upgrade_stopped_in_the_middle(self):
        work = self.state / "m2-release-new"
        work.mkdir()
        for state, refused in ((dict(started="MIGRATE"), True), (dict(started=None, rolling_back=True), True),
                               (dict(started="MIGRATE", rolled_back=True), False), (dict(started=None), False)):
            (work / "progress.json").write_text(json.dumps(state))
            if refused:
                with self.assertRaisesRegex(Halt, "upgrade stopped"):
                    M["refuse_unfinished_upgrade"]()
            else:
                M["refuse_unfinished_upgrade"]()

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
        self.assertEqual(self.plan()[0], path)

    def test_an_interrupted_plan_file_does_not_block_the_next_renewal(self):
        self.work(1).mkdir()
        (self.work(1) / "renewal-plan.tmp").write_text("")
        self.assertEqual(self.plan()[0].parent, self.work(2))

    def test_start_waits_for_a_renewal_about_to_open(self):
        it = Fake(ends=T0 + 7200, scrub_age=600)
        it.approval = lambda: (T0 + 600, T0 + 7200)
        with mock.patch.dict(M["operate"].__globals__, say=lambda text: None):
            M["operate"](it, clock=lambda: it.now, pause=it.pause)
        self.assertEqual(it.log, ["db", "run"])


if __name__ == "__main__":
    unittest.main()
