"""scripts/upgrade-session.py: approval and refusal checks. The full session runs in the L3-UPGRADE-SESSION case."""
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import tempfile
import time
import unittest
from unittest import mock

from dincharya.authority_journal import canonical

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/upgrade-session.py"
U = runpy.run_path(str(SCRIPT), run_name="upgrade_session_test")


class UpgradeSession(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name).resolve()
        for name in ("operator", "tip"):
            (self.dir / name).mkdir(mode=0o700)
        self.write("operator/STOP", b"")
        self.write("tip/head.json", b'{"sequence":1}')
        now = int(time.time())
        self.plan = dict(version=1, scope=U["SCOPE"], revision="a" * 40, host="h", opens=now - 5, expires=now + 600, epoch="e",
                         steps=[list(s) for s in U["STEPS"]], rollback=U["ROLLBACK"],
                         target=dict(container="c" * 64, work=str(self.dir / "work"), operator_root=str(self.dir / "operator"),
                                     tip=str(self.dir / "tip"), snapshot="s"))

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, data):
        path = self.dir / name
        path.write_bytes(data)
        os.chmod(path, 0o600)
        return path

    def approved(self, **changes):
        raw = canonical(dict(self.plan, **changes))
        return U["approved"](self.write("plan.json", raw), sha256(raw).hexdigest())

    def session(self):
        return U["Session"](self.plan, "d" * 64, ask=lambda _: "no", out=lambda *a, **k: None)

    def test_only_the_exact_unexpired_plan_of_this_procedure_is_accepted(self):
        self.assertEqual(self.approved()["revision"], "a" * 40)
        now = int(time.time())
        for changes, reason in ((dict(expires=now - 1), "window"), (dict(opens=now + 60), "window"),
                                (dict(expires=now + U["MAX_WINDOW"] + 60), "window"),
                                (dict(steps=self.plan["steps"][:-1]), "steps"), (dict(rollback="other"), "steps")):
            with self.subTest(changes=list(changes)), self.assertRaisesRegex(U["Stop"], reason):
                self.approved(**changes)
        with self.assertRaisesRegex(U["Stop"], "exact plan"):
            U["approved"](self.dir / "plan.json", "0" * 64)

    def test_steps_run_once_in_order_and_resume_after_a_failure(self):
        seen, s = [], self.session()
        s.start_db = lambda: None
        for step, method in s.TABLE.items():
            setattr(s, method, lambda step=step: seen.append(step) or {})
        s.migrate = lambda: (_ for _ in ()).throw(U["Stop"]("declined before the first write"))
        with self.assertRaisesRegex(U["Stop"], "declined"):
            s.execute()
        s.migrate = lambda: seen.append("MIGRATE") or {}
        s.execute()
        self.assertEqual(seen, U["ORDER"])

    def test_a_code_only_plan_runs_without_any_migration_step(self):
        steps = [list(s) for s in U["CODE_STEPS"]]
        self.plan.update(scope=U["CODE_SCOPE"], steps=steps, rollback=U["CODE_ROLLBACK"])
        self.assertEqual(self.approved()["scope"], U["CODE_SCOPE"])
        with self.assertRaisesRegex(U["Stop"], "steps"):     # neither procedure accepts the other's steps
            self.approved(scope=U["SCOPE"])
        with self.assertRaisesRegex(U["Stop"], "steps"):
            self.approved(scope="another")
        seen, s = [], self.session()
        s.start_db = lambda: None
        for step, method in s.TABLE.items():
            setattr(s, method, lambda step=step: seen.append(step) or {})
        s.execute()
        self.assertEqual(seen, ["PREFLIGHT", "START-DB", "SCRUB", "NEW-BACKUP", "NEW-RESTORE", "CUTOVER", "PARK"])
        with self.assertRaisesRegex(U["Stop"], "nothing to roll back"):
            s.rollback()

    def installed(self, suffix="", approval=b"now", record=None, **state):
        """A completed session directory of the installed release (or of one of its renewals)."""
        work, custody = self.dir / f"state/m2-release-{U['INSTALLED']}{suffix}", self.dir / f"chain/renewal{suffix}/launch-custody"
        for folder in (work, custody, self.dir / "state/operator"):
            folder.mkdir(parents=True, mode=0o700, exist_ok=True)
        for folder in (self.dir / "state", self.dir / "chain", custody.parent):
            folder.chmod(0o700)
        launch = suffix.encode() + b"{}"
        pins = dict(revision=U["INSTALLED"] + "0" * 28, operator_root=str(self.dir / "operator"), db_container="c", recipient_pem="p",
                    recipient_sha256="q", recovery_key="r", recovery_key_sha256="s", custody_sha256=sha256(launch).hexdigest(),
                    env_file=str(custody.parent / "compose.env"))
        progress = dict(done=["CUTOVER", "PARK"], results=dict(PARK=dict(custody_sha256=pins["custody_sha256"]),
                                                               CUTOVER=dict(approval_sha256=sha256(approval).hexdigest())))
        if record:
            progress["done"].append("MIGRATE")
            progress["results"]["MIGRATE"] = dict(record=str(record))
        progress.update(state)
        relative = work.relative_to(self.dir)
        self.write(f"{relative}/progress.json", canonical(progress))
        self.write(f"{relative}/l3-config.json", canonical(pins))
        self.write(str((custody / "launch.json").relative_to(self.dir)), launch)
        return work, custody

    def test_the_target_comes_from_the_session_that_wrote_the_approval(self):
        space = U["personal_target"].__globals__
        old = self.write("old.json", canonical(dict(database="personal")))
        with mock.patch.dict(space, STATE=self.dir / "state", CHAIN=self.dir / "chain", run=lambda *argv: "b" * 40):
            self.installed(approval=b"earlier", record=old)
            _, custody = self.installed("-renewal-1")
            self.write("state/operator/approval.json", b"now")
            target = U["personal_target"]()
            self.assertEqual((target["migration"], target["custody_source"]), (str(old), str(custody)))
            newer = self.write("newer.json", canonical(dict(database="personal")))
            os.utime(newer, (time.time() + 60,) * 2)
            self.installed("-renewal-0", approval=b"other", record=newer)
            self.assertEqual(U["migration_record"](), str(newer))
            self.installed("-renewal-0", approval=b"other", record=newer, rolled_back=True)
            self.assertEqual(U["migration_record"](), str(old))
            self.installed("-renewal-1", done=["CUTOVER"])
            with self.assertRaisesRegex(U["Stop"], "not complete"):
                U["personal_target"]()
            self.installed("-renewal-1")
            self.write(str((custody / "launch.json").relative_to(self.dir)), b"{ }")
            with self.assertRaisesRegex(U["Stop"], "launch differs"):
                U["personal_target"]()
            self.write("state/operator/approval.json", b"unknown")
            with self.assertRaisesRegex(U["Stop"], "no completed session"):
                U["personal_target"]()

    def test_upgrade_needs_the_word_and_a_stopped_bot_and_keeps_its_plan(self):
        space, runs = U["upgrade"].__globals__, []
        (self.dir / "state").mkdir(mode=0o700)
        target = dict(self.plan["target"], work=str(self.dir / "state/work"))

        class Fake:
            def __init__(self, plan, pin, **kw): runs.append((pin, kw["ask"]("x\nType migrate to continue: ")))
            def execute(self): pass

        def render(target, hours, scope):
            self.plan["expires"] += 1           # another rendering would have another digest
            return canonical(dict(self.plan, scope=scope, target=target, steps=[list(s) for s in U["LEARNING_STEPS"]]))

        with mock.patch.dict(space, STATE=self.dir / "state", personal_target=lambda: target, render=render, Session=Fake), mock.patch("builtins.print"):
            with self.assertRaisesRegex(U["Stop"], "not started"):
                U["upgrade"](ask=lambda _: "yes")
            for _ in range(2):
                U["upgrade"](ask=lambda _: "upgrade")
            self.assertEqual((len(set(runs)), runs[0][1]), (1, "migrate"))
            auto = self.write("state/autostart.json", b"{}")
            with self.assertRaisesRegex(U["Stop"], "background run"):
                U["upgrade"](ask=lambda _: "upgrade")
            auto.unlink()
            (self.dir / "operator/STOP").unlink()
            with self.assertRaisesRegex(U["Stop"], "STOP is not in place"):
                U["upgrade"](ask=lambda _: "upgrade")

    def test_a_database_change_is_never_code_only(self):
        space = U["changed_files"].__globals__
        self.write("operator/approval.json", canonical(dict(revision="a" * 40)))
        for names, accepted in (("dincharya/a.py\nscripts/b.py", True), ("dincharya/a.py\ndatabase/x.sql", False)):
            with mock.patch.dict(space, run=lambda *argv: names if "a" * 40 in argv else self.fail(argv)):
                if accepted:
                    self.assertEqual(U["changed_files"](self.dir / "operator"), ["dincharya/a.py", "scripts/b.py"])
                else:
                    with self.assertRaisesRegex(U["Stop"], "not code-only"):
                        U["changed_files"](self.dir / "operator")

    def test_a_started_migration_an_interrupted_rollback_and_missing_stop_all_refuse(self):
        s = self.session()
        s.state["started"] = "MIGRATE"
        with self.assertRaisesRegex(U["Stop"], "run rollback"):
            s.execute()
        s.state.update(started=None, rolling_back=True)
        with self.assertRaisesRegex(U["Stop"], "run rollback again"):
            s.execute()
        s.state["rolling_back"] = False
        (self.dir / "operator/STOP").unlink()
        with self.assertRaises(OSError):
            s.execute()

    def test_rollback_needs_a_snapshot_and_an_unmoved_journal(self):
        s = self.session()
        with self.assertRaisesRegex(U["Stop"], "nothing to roll back"):
            s.rollback()
        s.state.update(done=["SNAPSHOT"], head=s.journal_head())
        self.write("tip/head.json", b'{"sequence":2}')
        with self.assertRaisesRegex(U["Stop"], "cutover has started"):
            s.rollback()

    def test_one_session_at_a_time_and_no_foreign_directory(self):
        s = self.session()
        with self.assertRaisesRegex(U["Stop"], "another upgrade session"):
            self.session()
        s.save()
        s.lock.close()
        with self.assertRaisesRegex(U["Stop"], "different plan"):
            U["Session"](self.plan, "e" * 64)

    def test_the_script_has_no_way_to_remove_stop(self):
        source = SCRIPT.read_text()
        self.assertNotRegex(source, r'STOP["\')]*\)?\.unlink|remove\([^)]*STOP')
        self.assertIn('DINCHARYA_MODEL_MODE="mock"', source)


if __name__ == "__main__":
    unittest.main()
