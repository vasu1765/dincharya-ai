"""The Android scripts without a phone or an SDK. Real Windows calls run only with DINCHARYA_WINDOWS_TESTS=1."""
import contextlib
from datetime import datetime, timedelta
import importlib
import io
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

TOOLS = Path(__file__).resolve().parents[1] / "android-tools"
sys.path.insert(0, str(TOOLS))
try:
    winrun, preflight, build, install, screenshot, logs, e2e, gallery, pictures, start_window, ring, longrun = (
        importlib.import_module(n) for n in ("winrun", "preflight", "build", "install", "screenshot", "logs", "e2e", "gallery", "pictures", "start_window", "ring", "longrun"))
finally:
    sys.path.remove(str(TOOLS))

WINDOWS = os.environ.get("DINCHARYA_WINDOWS_TESTS") == "1"
GOOD = {"disk": 200, "commit": 8000, "free": 3000}


def quiet(call, *args):
    with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(out):
        return winrun.main_guard(lambda: call(*args)), out.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.dir = Path(holder.name)
        self.root = winrun.Root(self.dir, r"C:\x\dincharya-android")

    def patch(self, target, name, value):
        patcher = mock.patch.object(target, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)


class AppId(Base):
    def test_every_script_refuses_another_app_before_it_calls_windows(self):
        self.patch(winrun, "run_bounded", mock.Mock(side_effect=AssertionError("Windows was called")))
        for module, args in ((build, ["apk"]), (install, []), (screenshot, []), (logs, []), (gallery, []), (pictures, []), (start_window, []), (ring, []), (e2e, ["--backend", "x"])):
            for other in ("app.dincharya", winrun.PERSONAL, winrun.TEST_APP, "app.dincharya.test ", "com.example", ""):
                with self.subTest(module=module.__name__, other=other):
                    code, out = quiet(module.main, [*args, "--app-id", other])
                    self.assertEqual((code, "only app.dincharya.test" in out), (2, True))

    def test_the_package_comes_from_the_apk(self):
        apk = self.dir / "app-lab.apk"
        tool = self.dir / "sdk/build-tools/36.0.0/aapt2.exe"
        tool.parent.mkdir(parents=True)
        tool.touch()
        self.patch(winrun, "windows_path", str)
        for name, fine in (("app.dincharya.test", True), ("app.dincharya.dev", False), ("app.dincharya.test.test", False)):
            text = f"package: name='{name}' versionCode='1'\r\napplication-label:'x'\r\n".encode()
            self.patch(winrun, "run_bounded", mock.Mock(return_value=(0, text)))
            with self.subTest(name=name):
                if fine:
                    install.verify(self.root, apk, winrun.APP)
                else:
                    self.assertRaises(winrun.Refused, install.verify, self.root, apk, winrun.APP)


    def test_no_command_to_the_phone_names_the_personal_app(self):
        phone = winrun.Phone.__new__(winrun.Phone)
        self.patch(winrun, "run_bounded", mock.Mock(side_effect=AssertionError("adb was called")))
        for command in (("uninstall", winrun.PERSONAL), ("shell", "run-as " + winrun.PERSONAL + " ls"), ("shell", "pm", "clear", winrun.PERSONAL)):
            with self.subTest(command=command):
                self.assertRaises(winrun.Refused, phone.adb, *command)


class DeviceCases(Base):
    def setUp(self):
        super().setUp()
        self.patch(time, "sleep", lambda _: None)

    def test_missing_sleep_evidence_still_wakes_the_phone(self):
        for status in ("", "mWakefulness=Awake", "mWakefulness=Unknown", "mWakefulness=Asleep"):
            lab = mock.Mock()
            lab.shell.side_effect = ["100", "", status, ""]
            lab.lines.return_value = ""
            with self.subTest(status=status), self.assertRaises(winrun.Refused):
                longrun.screen(lab, None)
            self.assertEqual(lab.shell.call_args, mock.call("input", "keyevent", "WAKEUP"))

    def test_doze_needs_three_screen_off_answers(self):
        row = dict(what="look", doze="yes", first="Connected", screen="off", ms="50")
        self.assertTrue(longrun.verdict("doze", [row] * 3, None)[0])
        self.assertFalse(longrun.verdict("doze", [row, row, dict(row, screen="on")], None)[0])

    def test_never_turn_on_wifi_or_turn_off_airplane_mode_for_the_owner(self):
        for state in (["1"], ["0", "0"], [""]):
            lab = mock.Mock()
            lab.shell.side_effect = state
            with self.subTest(state=state), self.assertRaises(winrun.Refused):
                longrun.airplane(lab, None)
            lab.background.assert_not_called()

    def test_a_case_that_does_not_prove_its_state_fails_and_the_phone_is_cleaned(self):
        now = datetime(2030, 1, 1, tzinfo=ring.IST)
        due = now + timedelta(seconds=100)
        good = "mWakefulness=Dozing pid= deep=IDLE"
        for case, line, code in (("killed", good, 0), ("killed", "mWakefulness=Asleep pid=111 deep=ACTIVE", 1), ("killed", "", 1),
                                 ("off", "mWakefulness=Awake pid= deep=IDLE", 1), ("doze", "mWakefulness=Asleep pid= deep=ACTIVE", 1),
                                 ("doze", good, 0), ("background", "mWakefulness=Awake pid=111 deep=ACTIVE", 0)):
            lab = mock.Mock()
            lab.now.return_value = now
            lab.prepare.return_value = {"900": due}
            lab.saved.return_value = dict(receipts=[dict(what="Shown", at=str(due), reminder=dict(id="900", due=str(due)))])
            noted = "".join(f"{int(now.timestamp()) + n} {words}\n" for n, words in ((50, good), (90, line)) if line)
            lab.shell.side_effect = lambda text, **_: noted if text.startswith("cat ") else "Now forced in to deep idle mode"
            self.patch(ring, "Lab", mock.Mock(return_value=lab))
            self.patch(ring.time, "sleep", mock.Mock())
            with self.subTest(case=case, line=line):
                self.assertEqual(quiet(ring.main, ["--case", case])[0], code)
                lab.clean.assert_called_once()

    def test_nothing_is_changed_without_a_watcher_on_the_phone(self):
        lab = mock.Mock()
        lab.now.return_value = datetime(2030, 1, 1, tzinfo=ring.IST)
        lab.prepare.return_value = {"900": lab.now() + timedelta(hours=1)}
        lab.watch.side_effect = winrun.Refused("no watcher")
        self.patch(ring, "Lab", mock.Mock(return_value=lab))
        self.assertEqual(quiet(ring.main, ["--case", "doze"])[0], 2)
        self.assertNotIn("force-idle", str(lab.mock_calls))

    def test_a_restart_counts_only_when_a_reminder_came_due_while_the_phone_was_off(self):
        start = datetime(2030, 1, 1, tzinfo=ring.IST)
        due = {key: start + timedelta(seconds=30 * n) for n, key in enumerate(ring.AROUND)}
        rows = [dict(id=key, due=str(at)) for key, at in due.items()]

        def saved(*late, alarms=(ring.AFTER,)):
            return dict(alarms=list(alarms), reminders=rows[len(late):], receipts=[
                dict(what="Shown", at=str(due[row["id"]] + timedelta(seconds=s)), reminder=row) for row, s in zip(rows, late)])
        at = start.timestamp()
        self.assertTrue(ring.restarted(saved(70, 40, 10), at + 20, at + 90)[0])
        self.assertTrue(ring.restarted(saved(0, 40, 10), at + 20, at + 90)[0])           # one rang before the restart
        self.assertIs(ring.restarted(saved(0, 0, 0), at + 200, at + 300)[0], False)     # all before it
        self.assertIs(ring.restarted(saved(0, 0, 0), at - 20, at + 90)[0], False)       # all after it, by their own alarms
        self.assertIs(ring.restarted(saved(70, 40, 10, alarms=()), at + 20, at + 90)[0], False)
        self.assertIsNone(ring.restarted(saved(70), at + 20, at + 90)[0])                # too early to say
        self.assertIs(ring.restarted(saved(70), at + 20, at + 400)[0], False)
        self.assertIs(ring.restarted({}, at + 20, at + 90)[0], False)

    def test_restart_preparation_failure_also_cleans_the_lab(self):
        lab = mock.Mock()
        lab.prepare.side_effect = winrun.Refused("no alarms")
        self.patch(ring, "Lab", mock.Mock(return_value=lab))
        self.assertEqual(quiet(ring.main, ["before-restart"])[0], 2)
        lab.clean.assert_called_once()

    def test_wifi_needs_a_successful_probe_after_switching_back(self):
        self.assertFalse(longrun.verdict("wifi", [], 25)[0])
        self.assertTrue(longrun.verdict("wifi", [dict(what="link", state="PhoneOffline", net="none", at=0), dict(what="link", state="Connected", net="wifi", at=1), dict(what="look", state="Connected", net="wifi", at=2)], 25)[0])

    def test_revoke_only_a_temporary_lab_grant(self):
        for marker in ("temporary", ""):
            lab = ring.Lab.__new__(ring.Lab)
            lab.serial = None
            self.patch(ring.longrun, "Lab", mock.Mock())
            lab.shell = mock.Mock()
            lab.inside = mock.Mock(return_value=marker)
            lab.clean()
            self.assertEqual(mock.call(f"pm revoke {ring.PERMISSION}") in lab.shell.call_args_list, bool(marker))


class Ending(Base):
    def test_idle_run_can_end_a_script_and_its_cleaning_still_runs(self):
        # idle-run.sh starts its job in the background: SIGINT is ignored there, and SIGTERM would end Python at once
        code = (f"import sys, time; sys.path.insert(0, {str(TOOLS)!r}); import winrun\n"
                "def work():\n    print('started', flush=True)\n    try: time.sleep(20)\n    finally: print('cleaned', flush=True)\n"
                "sys.exit(winrun.main_guard(work))")
        for name in ("SIGINT", "SIGTERM"):
            with self.subTest(name=name), subprocess.Popen([sys.executable, "-B", "-c", code], stdout=subprocess.PIPE, text=True,
                                                           preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_IGN)) as job:
                self.addCleanup(job.kill)
                job.stdout.readline()
                job.send_signal(getattr(signal, name))
                try:
                    out, _ = job.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    job.kill()
                    self.fail("the signal was ignored")
                self.assertEqual((job.returncode, "cleaned" in out), (130, True))


class Install(Base):
    def install(self, *args, built=None):
        for name, _ in install.FILES + install.PERSONAL:
            (self.dir / "src" / name).parent.mkdir(parents=True, exist_ok=True)
            (self.dir / "src" / name).touch()
        if built:
            (self.dir / build.built_file(built)).write_text(built + " " + "c" * 40 + "\n")
        fake = mock.Mock(text=mock.Mock(return_value="Success\nStatus: ok\n"))
        self.patch(winrun, "Phone", mock.Mock(return_value=fake))
        self.patch(winrun.Root, "find", mock.Mock(return_value=self.root))
        self.patch(install, "verify", mock.Mock())
        self.patch(winrun, "windows_path", str)
        return fake, *quiet(install.main, list(args))

    def test_the_test_package_belongs_to_the_last_build(self):
        fake, code, _ = self.install("--tests", built="apk")
        self.assertEqual((code, fake.text.call_count), (2, 0))
        fake, code, text = self.install("--tests", "--start", built="test-apk")
        self.assertEqual((code, fake.text.call_count, "cccc" in text, "started" in text), (0, 3, True, True))


    def test_the_personal_app_is_only_updated(self):
        for other in ("--remove", "--tests", "--start"):
            fake, code, _ = self.install("--personal", other, built="personal")
            self.assertEqual((code, fake.text.call_count, fake.adb.call_count), (2, 0, 0))
        fake, code, _ = self.install("--personal", built="personal")
        (command,), (verified,) = fake.text.call_args_list, install.verify.call_args_list
        self.assertEqual((code, command.args[:5], verified.args[2]), (0, ("install", "--user", "0", "-r", "-t"), winrun.PERSONAL))
        self.assertTrue(command.args[5].endswith("app-debug.apk"))
        fake.adb.assert_not_called()

    def test_a_lab_build_is_no_personal_build(self):
        fake, code, _ = self.install("--personal", built="apk")
        self.assertEqual((code, fake.text.call_count), (2, 0))


class Device(Base):
    def test_exactly_one_allowed_phone(self):
        text = "List of devices attached\r\nAAA111\tdevice\r\nBBB222\tunauthorized\r\n\r\n"
        both = winrun.parse_devices(text)
        self.assertEqual(both, [("AAA111", "device"), ("BBB222", "unauthorized")])
        self.assertEqual(winrun.choose_device(both, "AAA111"), "AAA111")
        for devices, serial in (([], None), (both, None), (both, "BBB222"), (both, "CCC"), ([("AAA111", "offline")], None)):
            with self.subTest(devices=devices, serial=serial), self.assertRaises(winrun.Refused) as caught:
                winrun.choose_device(devices, serial)
            self.assertNotIn("111", str(caught.exception))

    def test_front_app(self):
        line = "  topResumedActivity=ActivityRecord{1a2b u0 %s/.MainActivity t12}\n"
        self.assertEqual(winrun.resumed_package(line % "app.dincharya.test"), winrun.APP)
        self.assertEqual(winrun.resumed_package(line % "com.bank"), "com.bank")
        self.assertIsNone(winrun.resumed_package("nothing"))

    def phone(self, fronts, picture=b"\x89PNG\r\n\x1a\nx"):
        fake = mock.Mock()
        fake.text.side_effect = [f"topResumedActivity=ActivityRecord{{1 u0 {p}/.A t1}}" for p in fronts]
        fake.adb.return_value = picture
        self.patch(winrun, "Phone", mock.Mock(return_value=fake))
        self.patch(winrun.Root, "find", mock.Mock(return_value=self.root))
        return fake

    def test_no_picture_of_another_app(self):
        fake = self.phone(["com.bank"])
        self.assertEqual(quiet(screenshot.main, ["--out", str(self.dir / "o")])[0], 2)
        fake.adb.assert_not_called()
        self.phone([winrun.APP, "com.bank"])
        self.assertEqual(quiet(screenshot.main, ["--out", str(self.dir / "o")])[0], 2)
        self.assertEqual(list((self.dir / "o").iterdir()), [])

    def test_a_private_picture_outside_the_repository(self):
        self.phone([winrun.APP] * 2)
        self.assertEqual(quiet(screenshot.main, ["--out", str(self.dir / "o")])[0], 0)
        made, = (self.dir / "o").iterdir()
        self.assertEqual(made.stat().st_mode & 0o777, 0o600)
        self.assertEqual(quiet(screenshot.main, ["--out", str(winrun.REPO / "docs")])[0], 2)

    def test_logs_only_by_process_number(self):
        fake = self.phone([])
        fake.pid.return_value = None
        self.assertEqual(quiet(logs.main, [])[0], 2)
        fake.text.assert_not_called()
        fake.pid.return_value = "4242"
        fake.text.side_effect = None
        fake.text.return_value = "one\ntwo\nthree"
        self.assertEqual(quiet(logs.main, ["--lines", "2"]), (0, "two\nthree\n"))
        fake.text.return_value = "\n".join(f"01-01 10:00:00.000 {row}" for row in (
            "D/SamsungThing( 42): a", "I/Dincharya( 42): b", "W/Other( 42): c", "E/AndroidRuntime( 42): d"))
        self.assertEqual([line.split(" ")[-1] for line in quiet(logs.main, [])[1].splitlines()], ["b", "c", "d"])
        self.assertEqual(len(quiet(logs.main, ["--all"])[1].splitlines()), 4)
        self.assertIn("--pid=4242", fake.text.call_args.args)
        self.assertEqual(quiet(logs.main, ["--lines", "0"])[0], 2)


class Build(Base):
    def test_only_named_debug_work(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            build.main(["assembleRelease"])
        self.assertFalse([t for t, _ in build.WORK.values() if "elease" in t or "connected" in t])

    def test_needs_the_shared_lock(self):
        self.patch(winrun, "under_idle_run", lambda: False)
        code, out = quiet(build.main, ["apk"])
        self.assertEqual((code, "idle-run.sh" in out), (2, True))

    def test_finds_idle_run_among_the_parents(self):
        script = self.dir / "idle-run.sh"
        script.write_text('#!/bin/bash\n"$@" & wait $!\n')
        code = f"import sys; sys.path.insert(0, {str(TOOLS)!r}); import winrun; print(winrun.under_idle_run())"
        command = [sys.executable, "-B", "-c", code]
        run = lambda c: subprocess.run(c, capture_output=True, text=True, timeout=20).stdout.strip()
        self.assertEqual(run(["bash", str(script), *command]), "True")
        self.assertEqual(run(["bash", "-c", '"$@"; true', "x", *command]), str(winrun.under_idle_run()))

    def test_uncommitted_changes_matter_only_without_a_named_revision(self):
        answers = {"status": b" M android/x\n", "rev-parse": b"c" * 40 + b"\n"}
        listed = {"c" * 40 + ":android": b"app/a.kt\0", "tests/fixtures/api-v1": b"tests/fixtures/api-v1/health.json\0"}
        self.patch(build, "git", lambda *a: answers.get(a[0]) or listed[a[-1]])
        self.assertRaises(winrun.Refused, build.committed_files, None)
        self.assertEqual(build.committed_files("abc"), ("c" * 40, ["app/a.kt", "fixtures/api-v1/health.json"]))

    def test_stale_files(self):
        self.assertEqual(build.stale(["a", "b/c"], ["a"]), ["b/c"])
        for name in ("../x", "/etc/x"):
            self.assertRaises(winrun.Refused, build.stale, [name], [])

    def test_copy_removes_old_source_and_keeps_build_results(self):
        src = self.dir / "src"
        (src / "build").mkdir(parents=True)
        for name in ("old.kt", "keep.kt", "build/result"):
            (src / name).write_text("x")
        (self.dir / "src.files").write_text("old.kt\nkeep.kt\n")
        git = mock.Mock(return_value=b"tar")
        self.patch(build, "git", git)
        self.patch(winrun, "powershell", mock.Mock(return_value=(0, "")))
        build.copy_source(self.root, "c" * 40, ["keep.kt", "fixtures/api-v1/health.json"])
        self.assertEqual(git.call_args.args[2:], ("--prefix=fixtures/api-v1/", "c" * 40 + ":tests/fixtures/api-v1"))
        self.assertEqual(sorted(p.name for p in src.rglob("*") if p.is_file()), ["keep.kt", "result"])
        self.assertFalse((self.dir / "src.tar").exists())

    def test_gallery_names_new_and_changed_pictures_and_drops_old_ones(self):
        drawn, repo, out = self.dir / "src" / build.RECORDED, self.dir / "repo", self.dir / "out"
        for folder, files in ((drawn, {"a": b"1", "b": b"2", "c": b"3"}), (repo / build.GOLDEN, {"a": b"1", "b": b"x"}), (out, {"old": b"0"})):
            folder.mkdir(parents=True)
            for name, data in files.items():
                (folder / f"{name}.png").write_bytes(data)
        self.patch(winrun, "REPO", repo)
        self.patch(winrun, "output_folder", Path)
        self.patch(build, "run", mock.Mock(return_value=(0, "c" * 40, self.root)))
        code, text = quiet(gallery.main, ["--out", str(out)])
        self.assertEqual((code, [line.split()[0] for line in text.splitlines()[:3]]), (0, ["same", "CHANGED", "new"]))
        self.assertEqual(sorted(p.name for p in out.iterdir()), ["a.png", "b.png", "c.png"])
        self.assertEqual((repo / build.GOLDEN / "b.png").read_bytes(), b"x")

    def test_one_at_a_time(self):
        self.patch(winrun.tempfile, "gettempdir", lambda: str(self.dir))     # a real build may hold the real lock
        with winrun.build_lock():
            with self.assertRaises(winrun.Refused), winrun.build_lock():
                pass


GOOD_BACKEND = {"data": {"release": "test-" + "r" * 12}}


class EndToEnd(Base):
    def backend(self, mode=0o600, **change):
        path = self.dir / "b.json"
        path.write_text(json.dumps({"port": 45000, "token": "t" * 32, "release": "test-" + "r" * 12, **change}))
        path.chmod(mode)
        return str(path)

    def test_backend_file(self):
        self.assertEqual(e2e.read_backend(self.backend())[0], 45000)
        for change in ({"mode": 0o644}, {"port": 80}, {"port": 8787}, {"token": "a b"}, {"release": "0123456789ab"}, {"port": None}):
            with self.subTest(change=change):
                self.assertRaises(winrun.Refused, e2e.read_backend, self.backend(**change))

    def test_the_text_decides_about_success(self):
        self.assertEqual(e2e.result("x\n\nOK (3 tests)\n"), (3, True))
        self.assertEqual(e2e.result("OK (1 test)\n"), (1, True))
        for text in ("OK (0 tests)\n", "FAILURES!!!\nTests run: 3,  Failures: 1", "INSTRUMENTATION_FAILED: x", "Process crashed.", ""):
            self.assertFalse(e2e.result(text)[1])

    def phone(self, output, there=""):
        """A phone that runs the job it gets and then has its output in the file."""
        self.ran = []

        def text(*args, **_):
            if args[0] == "reverse":
                return there
            if args[:2] == ("exec-out", "cat"):
                if isinstance(output, Exception):
                    raise output
                return output + e2e.END + "\n"
            self.ran.append(args[1])
            return ""
        fake = mock.Mock()
        fake.text.side_effect = text
        self.patch(winrun, "Phone", mock.Mock(return_value=fake))
        self.patch(winrun.Root, "find", mock.Mock(return_value=self.root))
        self.patch(e2e.time, "sleep", lambda _: None)
        return fake

    def test_without_a_backend_nothing_is_forwarded(self):
        fake = self.phone("OK (1 test)\n")
        self.assertEqual(quiet(e2e.main, [])[0], 0)
        self.assertIn("app.dincharya.StartTest", self.ran[0])
        self.assertEqual([c.args[0] for c in fake.adb.call_args_list], ["shell"])

    def run_e2e(self, answer, output, *more, there=""):
        fake = self.phone(output, there)
        self.patch(winrun, "run_bounded", mock.Mock(return_value=(0, json.dumps(answer).encode())))
        return fake, *quiet(e2e.main, ["--backend", self.backend(), *more])

    def test_personal_service_is_refused_before_the_phone(self):
        for answer in ({"error": {"code": "unauthorized"}}, {"data": {"release": "0123456789ab"}}, {"data": None}, [], "x"):
            code = self.run_e2e(answer, "")[1]
            self.assertEqual(code, 2)
            winrun.Phone.assert_not_called()

    def test_the_forwarding_is_always_removed_and_the_token_hidden(self):
        for output, expected in (("t" * 32 + "\nOK (2 tests)\n", 0), ("FAILURES!!!", 1)):
            fake, code, text = self.run_e2e(GOOD_BACKEND, output)
            self.assertEqual(code, expected)
            self.assertNotIn("t" * 32, text)
            calls = [call.args for call in fake.adb.call_args_list]
            self.assertEqual((calls[0], calls[-1]), (("reverse", "tcp:45000", "tcp:45000"), ("reverse", "--remove", "tcp:45000")))

    def test_a_phone_that_does_not_come_back_ends_at_the_time_limit(self):
        clock = iter(range(0, 100_000, 50))
        self.patch(e2e.time, "monotonic", lambda: next(clock))
        fake, code, _ = self.run_e2e(GOOD_BACKEND, winrun.Refused("no phone"))
        self.assertEqual((code, fake.adb.call_args.args[:2]), (124, ("reverse", "--remove")))

    def test_an_address_needs_no_forwarding_and_is_not_printed(self):
        file = self.dir / "address"
        file.write_text("https://laptop.invented.example\n")
        file.chmod(0o600)
        fake, code, text = self.run_e2e(GOOD_BACKEND, "at laptop.invented.example\nOK (2 tests)\n", "--address-file", str(file))
        self.assertEqual((code, "invented.example" in text, "-e address https://laptop.invented.example" in self.ran[0]), (0, False, True))
        self.assertFalse([call for call in fake.adb.call_args_list if "reverse" in call.args])
        file.chmod(0o644)
        self.assertEqual(quiet(e2e.main, ["--backend", self.backend(), "--address-file", str(file)])[0], 2)

    def test_every_journey_is_a_job_of_the_phone_in_a_new_process(self):
        code = self.run_e2e(GOOD_BACKEND, "FAILURES!!!")[1]
        self.assertEqual((code, [name in line for name, line in zip(e2e.JOURNEYS, self.ran)], len(self.ran)), (1, [True] * 4, 4))
        for name, line in zip(e2e.JOURNEYS, self.ran):
            self.assertIn("nohup setsid", line)
            self.assertIn(f"am force-stop --user 0 {winrun.APP}", line)
            self.assertNotIn(winrun.PERSONAL, line)
            self.assertEqual(("pm grant" in line, "pm revoke" in line), (name == e2e.REMINDERS,) * 2)         # it is taken back on the phone

    def test_the_phone_is_free_again_in_time_and_the_last_class_always_cleans_up(self):
        self.patch(winrun, "run_bounded", mock.Mock(return_value=(0, json.dumps(GOOD_BACKEND).encode())))
        self.phone("OK (2 tests)\n")
        for minutes, wanted in ((15, [0, 1, 2, 3]), (6, [0, 2, 3]), (1, [3])):                   # the reminders need six minutes of their own
            self.ran.clear()
            rows = e2e.run(e2e.JOURNEYS, self.backend(), None, 600, minutes=minutes)
            self.assertEqual([e2e.JOURNEYS[n] in line for n, line in zip(wanted, self.ran)], [True] * len(wanted))
            self.assertEqual([n for n, row in enumerate(rows) if row[3]], wanted)

    def test_the_reminder_journey_preserves_an_existing_permission(self):
        line = e2e.job(e2e.REMINDERS, [], 60)
        self.assertIn("granted=true*) ;;", line)
        self.assertIn("granted=false*) pm grant", line)
        self.assertIn("trap 'pm revoke", line)
        self.assertIn("EXIT", line)

    def test_a_locked_phone_is_named_and_a_forwarding_from_before_stays(self):
        fake, code, text = self.run_e2e(GOOD_BACKEND, "x: PHONE IS LOCKED\nFAILURES!!!", there="ABC tcp:45000 tcp:45000\n")
        self.assertEqual(code, 2)
        self.assertIn("unlock it", text)
        self.assertFalse([c for c in fake.adb.call_args_list if c.args[0] == "reverse"])

    def test_arguments(self):
        for extra in (["--class", "x; rm"], ["--class", "com.bank.Test"], ["--timeout", "9999"]):
            self.assertEqual(quiet(e2e.main, ["--backend", "x", *extra])[0], 2)


class Pictures(Base):
    def test_only_pictures_of_the_test_leave_the_phone_and_go_from_it(self):
        fake = mock.Mock()
        fake.adb.side_effect = lambda *args, **_: (b"today-dark-hi-200.png\n../x.png\nother.png\n" if "ls" in args else pictures.PNG + b"x")
        self.assertEqual(pictures.take(fake, self.dir), ["today-dark-hi-200.png"])
        self.assertEqual((self.dir / "today-dark-hi-200.png").stat().st_mode & 0o777, 0o600)
        calls = [call.args for call in fake.adb.call_args_list]
        self.assertTrue(all(call[:5] == ("exec-out", "run-as", winrun.APP, "--user", "0") for call in calls))
        self.assertEqual((len(calls), calls[-1][5:]), (3, ("rm", "-r", "files/pictures")))

    def test_what_is_left_on_the_phone_is_named(self):
        for answers, wanted in ((["", ""], pictures.CLEAN), (["granted=true", "Alarm{1 app.dincharya.test}"], "LEFT: permission for notifications, LEFT: alarms")):
            self.assertEqual(pictures.leftovers(mock.Mock(shell=mock.Mock(side_effect=answers))), wanted)

    def test_it_waits_its_turn(self):
        self.patch(winrun, "under_idle_run", lambda: False)
        self.assertEqual(quiet(pictures.main, [])[0], 2)


class StartWindow(Base):
    def test_a_flash_of_the_other_theme_is_found(self):
        rows = start_window.frames("1798750000000 aa bb cc ff\nnoise\n1798750000120 f4 f6 f4 ff\n1798750000300 10 18 17 ff\n")
        self.assertEqual(rows[1:], [(120, (0xF4, 0xF6, 0xF4)), (300, (0x10, 0x18, 0x17))])
        self.assertEqual(start_window.wrong(rows, "Dark"), rows[1:2])
        self.assertEqual(start_window.wrong(rows, "Light"), rows[2:])


class Preflight(Base):
    def test_names_what_is_missing(self):
        rows = preflight.check(self.root, GOOD, "not checked")
        missing = " ".join(text for level, text in rows if level == "MISSING")
        for word in ("JDK 21", "command-line tools", "platform-tools", "android-37.0", "36.0.0", "licence"):
            self.assertIn(word, missing)

    def test_says_what_to_do_with_the_phone(self):
        for devices, word in (("", "Build number"), ("AAA111\tunauthorized\n", "press Allow"), ("AAA111\toffline\n", "connect it again")):
            self.patch(winrun, "run_bounded", mock.Mock(return_value=(0, ("List\n" + devices).encode())))
            self.patch(winrun.Root, "tool", mock.Mock(return_value="adb"))
            with self.subTest(word=word):
                self.assertIn(word, " ".join(preflight.steps(preflight.phone_state(self.root))))
        for level, state in (("25", "too old"), ("36", "ready"), ("", "too old")):
            self.patch(winrun, "Phone", mock.Mock(return_value=mock.Mock(text=mock.Mock(return_value=level + "\n"))))
            self.assertIn(state, preflight.phone_state(self.root))
        self.assertEqual(preflight.steps("ready"), [])

    def test_complete_and_low_memory(self):
        for name in ("sdk/cmdline-tools/latest/bin/sdkmanager.bat", "sdk/platform-tools/adb.exe", "sdk/platforms/android-37.0/android.jar",
                     "sdk/build-tools/36.0.0/aapt2.exe", "sdk/licenses/android-sdk-license", "repo/android/gradlew.bat"):
            (self.dir / name).parent.mkdir(parents=True, exist_ok=True)
            (self.dir / name).touch()
        (self.dir / "jdk").mkdir()
        (self.dir / "jdk/release").write_text('JAVA_VERSION="21.0.13.1"\n')
        self.patch(winrun, "REPO", self.dir / "repo")
        levels = lambda **facts: [l for l, _ in preflight.check(self.root, {**GOOD, **facts}, "ready")]
        self.assertEqual(set(levels()), {"OK"})
        self.assertEqual(levels(free=800).count("NOTE"), 1)
        self.assertEqual(levels(commit=1000).count("MISSING"), 1)


@unittest.skipUnless(WINDOWS, "starts real Windows programs; set DINCHARYA_WINDOWS_TESTS=1")
class RealWindows(Base):
    def test_text_and_exit_code(self):
        code, out = winrun.powershell("""Write-Output ('a"b ' + 'c''d $x ' + [char]0x0905); exit 3""", 30)
        self.assertEqual((code, out.strip()), (3, "a\"b c'd $x \u0905"))

    def test_bounded_command(self):
        code, temp = winrun.powershell("[IO.Path]::GetTempPath()", 30)
        win = temp.strip() + "dincharya m11 'test"
        path = Path(subprocess.run(["wslpath", "-u", win], capture_output=True, text=True, check=True).stdout.strip())
        (path / "src").mkdir(parents=True)
        self.addCleanup(winrun.powershell, f"Remove-Item -LiteralPath {winrun.quote(win)} -Recurse -Force", 30)
        root = winrun.Root(path, win)
        code, out = winrun.run_in_src(root, "echo %JAVA_HOME%", "a.log", 20)
        self.assertEqual((code, out.strip()), (0, win + "\\jdk"))
        self.assertEqual(winrun.run_in_src(root, "exit 300", "b.log", 20)[0], 1)
        listed = [n.decode() for n in subprocess.run(["git", "-C", str(winrun.REPO), "ls-tree", "-r", "-z", "--name-only", "HEAD:tools/l2test"],
                                                     capture_output=True, check=True).stdout.split(b"\0")[:-1]]
        tar = subprocess.run(["git", "-C", str(winrun.REPO), "archive", "--format=tar", "HEAD:tools/l2test"], capture_output=True, check=True).stdout
        with mock.patch.object(build, "git", return_value=tar):
            build.copy_source(root, "c" * 40, listed)
        self.assertEqual(sorted(p.name for p in (path / "src").iterdir()), sorted(listed))
        mark = str(20000 + os.getpid() % 9999)
        started = time.monotonic()
        self.assertEqual(winrun.run_in_src(root, f"ping -n 60 -w {mark} 127.0.0.1", "c.log", 3)[0], winrun.TIMED_OUT)
        self.assertLess(time.monotonic() - started, 30)
        left = winrun.powershell(f"@(Get-CimInstance Win32_Process -Filter \"Name='PING.EXE'\" | Where-Object {{ $_.CommandLine -like '*{mark}*' }}).Count", 30)[1]
        self.assertEqual(left.strip(), "0")


if __name__ == "__main__":
    unittest.main()
