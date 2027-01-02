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

INSTALLED = "0123456789ab"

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
        work, custody = self.dir / f"state/m2-release-{INSTALLED}{suffix}", self.dir / f"chain/renewal{suffix}/launch-custody"
        for folder in (work, custody, self.dir / "state/operator"):
            folder.mkdir(parents=True, mode=0o700, exist_ok=True)
        for folder in (self.dir / "state", self.dir / "chain", custody.parent):
            folder.chmod(0o700)
        launch = suffix.encode() + b"{}"
        pins = dict(revision=INSTALLED + "0" * 28, operator_root=str(self.dir / "operator"), db_container="c", recipient_pem="p",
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

    def test_the_plan_lists_whole_file_names(self):
        # Plain names in a code-only plan, [name, digest] pairs in a plan with a database step.
        for files in (["scripts/a.py", "dincharya/b.py"], [["scripts/a.py", "1" * 64], ["dincharya/b.py", "2" * 64]]):
            self.assertEqual(U["file_names"](files), ["scripts/a.py", "dincharya/b.py"])

    def test_the_operation_lock_needs_a_stopped_bot(self):
        with mock.patch.dict(U["operation_lock"].__globals__, STATE=self.dir):
            held = U["operation_lock"]()
            with self.assertRaisesRegex(U["Stop"], "is running"):
                U["operation_lock"]()
            held.close()
            auto = self.write("autostart.json", b"{}")
            with self.assertRaisesRegex(U["Stop"], "background run"):
                U["operation_lock"]()
            auto.unlink()
            (self.dir / "operator/STOP").unlink()
            with self.assertRaisesRegex(U["Stop"], "STOP is not in place"):
                U["operation_lock"]()

    def test_the_running_service_of_the_app_is_refused_with_the_command_that_stops_it(self):
        space, ran = U["Session"].source_checks.__globals__, []
        session = mock.Mock(plan=dict(revision="a" * 40), t=dict(operator_root="operator"))
        for found in ("b" * 12, ""):
            def run(*argv, **_):
                ran.append(argv)
                return found if argv[:2] == ("docker", "ps") else ""
            with mock.patch.dict(space, run=run):
                if found:
                    with self.assertRaisesRegex(U["Stop"], r"scripts/personal-api\.py stop"):
                        U["Session"].source_checks(session)
                    self.assertEqual(len(ran), 1)                    # before anything else
                else:
                    U["Session"].source_checks(session)
                    self.assertEqual(ran[-1][0], "bash")
        self.assertIn("label=com.docker.compose.project=dincharya-api", ran[0])

    def test_the_migration_record_chooses_the_step_from_milestone_10_or_from_r1(self):
        stages = U["release"]()["STAGES"]
        for installed, scope, files in ((9, "M10_M11_SCOPE", ["e0048_00", "e0049_00"]), (10, "M11_SCOPE", ["e0049_00"]),
                                        (11, "M12_SCOPE", ["e0050_00"]), (12, "M12_SCOPE", ["e0050_00"])):
            record = self.write("migration.json", canonical(dict(scope=stages[installed].migration)))
            self.assertEqual(U["upgrade_scope"](dict(migration=str(record))), U[scope])
            stage = stages[U["STAGE"][U[scope]]]
            self.assertEqual([name[:8] for name, _, _ in stage.chain(U["REPO"])][:len(files)], files)
            self.assertTrue(stage.schema.startswith(stages[installed].result.rstrip(";")))
            text = " ".join(text for _, text in U["PROCEDURES"][U[scope]][0])
            self.assertTrue(all(name in text or "database/experimental/m12" in text for name in files))

    def test_an_interrupted_upgrade_starts_again_until_its_cutover(self):
        space, revision, made, changed = U["next_attempt"].__globals__, "b" * 40, [], [True]

        def target(number):
            return dict(operator_root="", work=str(self.dir / f"m2-release-{'b' * 12}{f'-attempt-{number}' if number > 1 else ''}"))

        def render(target, hours, scope, migrated):
            made.append((scope == U["CODE_SCOPE"], migrated))
            return b"{}"

        def ends(number, done=(), started=None, **state):
            work = Path(target(number)["work"])
            self.write(f"{work.name}/progress.json", canonical(dict(state, done=list(done), started=started, results={})))
            return work / "session-plan.json"

        with mock.patch.dict(space, STATE=self.dir, personal_target=target, render=render, database_changed=lambda _: changed[0],
                             upgrade_scope=lambda _: U["M10_M11_SCOPE"]):
            plan = lambda: U["next_attempt"](revision)[0]
            self.assertEqual(plan().parent.name, "m2-release-" + "b" * 12)
            ends(1, ["BACKUP"])                                  # nothing changed yet: afresh, with the migration
            self.assertEqual((plan().parent.name[-9:], made[-1]), ("attempt-2", (False, False)))
            with self.assertRaisesRegex(U["Stop"], "nothing to roll back"):
                U["rollback_plan"](revision)
            second = ends(2, ["BACKUP"], "MIGRATE")
            with self.assertRaisesRegex(U["Stop"], "run rollback, then upgrade"):
                plan()
            self.assertEqual(U["rollback_plan"](revision), second)
            ends(2, ["BACKUP"], "MIGRATE", rolling_back=True)
            with self.assertRaisesRegex(U["Stop"], "run rollback again"):
                plan()
            ends(2, ["BACKUP"], "MIGRATE", rolled_back=True)
            self.assertEqual((plan().parent.name[-9:], made[-1]), ("attempt-3", (False, False)))
            third = ends(3, ["BACKUP", "MIGRATE"])               # migrated: only the rest, from a new backup
            self.assertEqual((plan().parent.name[-9:], made[-1]), ("attempt-4", (True, True)))
            self.assertEqual(U["rollback_plan"](revision), third)
            for done, started in (((), "CUTOVER"), (("CUTOVER",), None)):
                fourth = ends(4, done, started)
                self.assertEqual(U["next_attempt"](revision), (fourth, True))                 # the same plan goes on
            changed[0] = False                                    # a release without database files is code only
            ends(4, ["BACKUP"])
            self.assertEqual((plan().parent.name[-9:], made[-1]), ("attempt-5", (True, True)))
            ends(3, ["BACKUP"])
            self.assertEqual((plan(), made[-1])[1], (True, False))
            ends(5, ["CUTOVER", "PARK"])
            with self.assertRaisesRegex(U["Stop"], "already installed"):
                plan()

    def test_a_late_plan_is_accepted_only_to_finish_or_go_back(self):
        old = dict(self.plan, opens=self.plan["opens"] - 9000, expires=self.plan["opens"] - 10)
        raw = canonical(old)
        path = self.write("plan.json", raw)
        self.assertEqual(U["approved"](path, sha256(raw).hexdigest(), late=True)["opens"], old["opens"])
        with self.assertRaisesRegex(U["Stop"], "window"):
            U["approved"](path, sha256(raw).hexdigest())

    def test_an_undone_cutover_leads_to_a_new_attempt(self):
        plans, seen = iter([(self.write("one", b"1"), True), (self.write("two", b"2"), False)]), []

        class Fake:
            def __init__(self, plan, pin, **kw): self.plan, self.lock = plan, mock.Mock()
            def window(self): seen.append("window")
            def new_cutover(self): seen.append("cutover")
            def execute(self): self.window(); self.new_cutover()

        with mock.patch.dict(U["upgrade"].__globals__, next_attempt=lambda revision: next(plans), Session=Fake,
                             approved=lambda path, pin, late: seen.append((path.name, late))), mock.patch("builtins.print"):
            U["upgrade"](ask=lambda _: "upgrade")
        self.assertEqual(seen, [("one", True), ("two", False), "window", "cutover"])

    def test_upgrade_needs_the_word(self):
        with mock.patch.dict(U["upgrade"].__globals__, next_attempt=lambda revision: self.fail("planned")), mock.patch("builtins.print"):
            with self.assertRaisesRegex(U["Stop"], "not started"):
                U["upgrade"](ask=lambda _: "yes")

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
        with self.assertRaisesRegex(U["Stop"], "cutover started after"):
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
