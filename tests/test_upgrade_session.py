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

    def test_the_code_only_target_is_bound_to_the_completed_installed_session(self):
        space, old = U["personal_target"].__globals__, U["INSTALLED"]
        work, custody = f"state/m2-release-{old}", f"chain/renewal-{old}/launch-custody"
        for folder in (work, custody):
            (self.dir / folder).mkdir(parents=True, mode=0o700)
        revision = old + "0" * 28
        approval, launch = canonical(dict(revision=revision)), b"{}"
        self.write("operator/approval.json", approval)
        self.write(custody + "/launch.json", launch)
        record = self.write("migration.json", canonical(dict(revision=revision, database="personal")))
        pins = dict(revision=revision, operator_root=str(self.dir / "operator"), db_container="c", recipient_pem="p", recipient_sha256="q",
                    recovery_key="r", recovery_key_sha256="s", custody_sha256=sha256(launch).hexdigest())
        state = dict(done=U["ORDER"], results=dict(MIGRATE=dict(record=str(record)), PARK=dict(custody_sha256=pins["custody_sha256"]),
                                                   CUTOVER=dict(approval_sha256=sha256(approval).hexdigest())))
        files = {work + "/progress.json": canonical(state), work + "/l3-config.json": canonical(pins)}
        with mock.patch.dict(space, STATE=self.dir / "state", CHAIN=self.dir / "chain", run=lambda *argv: "b" * 40):
            for name, changed, reason in (
                    (None, None, None),
                    (work + "/progress.json", canonical(dict(state, done=U["ORDER"][:-1])), "no completed session"),
                    ("operator/approval.json", canonical(dict(revision=revision, other=1)), "differs from the completed"),
                    (custody + "/launch.json", b"{ }", "differs from the completed"),
                    ("migration.json", canonical(dict(revision="d" * 40, database="personal")), "migration record")):
                with self.subTest(name=name):
                    for path, data in files.items():
                        self.write(path, data)
                    self.write("operator/approval.json", approval)
                    self.write(custody + "/launch.json", launch)
                    if name is None:
                        target = U["personal_target"]()
                        self.assertEqual((target["migration"], target["custody_source"]), (str(record), str(self.dir / custody)))
                        self.assertNotIn("snapshot", target)
                        continue
                    self.write(name, changed)
                    with self.assertRaisesRegex(U["Stop"], reason):
                        U["personal_target"]()

    def test_a_database_change_is_never_code_only(self):
        space = U["changed_files"].__globals__
        for names, accepted in (("dincharya/a.py\nscripts/b.py", True), ("dincharya/a.py\ndatabase/x.sql", False)):
            with mock.patch.dict(space, run=lambda *argv: names):
                if accepted:
                    self.assertEqual(U["changed_files"](), ["dincharya/a.py", "scripts/b.py"])
                else:
                    with self.assertRaisesRegex(U["Stop"], "not code-only"):
                        U["changed_files"]()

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
