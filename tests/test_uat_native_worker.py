"""Offline worker acceptance using fake SQL and real journal and custody code."""
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from importlib.util import find_spec
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from uuid import UUID, uuid4

from dincharya.authority_journal import InvalidTransition
from dincharya.beta_preview import preview
from dincharya.daily_review import IST
from dataclasses import replace
from dincharya.journal_delivery import DeliveryEvidence, JournalDelivery, evidence_digest
from dincharya.journal_delivery_pg import PostgresJournalDelivery, ReviewedPostgresReceipt
from dincharya.journal_runtime import RuntimeCustody
from dincharya.personal_recorded import Recorder
from tools.uat.isolated import environment as env, lifecycle, native_functional as functional
from tools.uat.isolated import native_worker as worker, oracle, pgharness, target, worker_source
from uat_isolated_fakes import FakeDocker, SYSID as LAUNCHER_SYSID, socket_lstat

HISTORY, REV, SYSID = "b" * 64, "c" * 40, "1234567890123"
ARCHIVE = b"\x30synthetic DER fixture"
ARCHIVE_DIGEST = sha256(ARCHIVE).hexdigest()
RAW_PIN = "a" * 64
NOW = datetime(2026, 12, 13, 6, tzinfo=timezone.utc)


def cursor(*rows):
    return SimpleNamespace(fetchall=lambda: list(rows), fetchone=lambda: rows[0] if rows else None)


def fixture_toc(*, final_schema=True):
    tables = ["authority", "live_release", "proposal", "occurrence", "slot"]
    if final_schema:
        tables.append("gregorian_occurrence_edit")
    entries = [f"{i}; 0 {i} TABLE DATA beta {name} personal_executor"
               for i, name in enumerate(tables, 1)]
    return "\n".join([
        "; Selected TOC Entries:",
        "100; 0 0 ENCODING - ENCODING ",
        "101; 0 0 STDSTRINGS - STDSTRINGS ",
        "102; 0 0 SEARCHPATH - SEARCHPATH ",
        *entries,
        "20; 0 0 SEQUENCE SET beta occurrence_id_seq personal_executor",
        "21; 0 0 SEQUENCE SET beta slot_id_seq personal_executor",
        "",
    ])


def new_harness(connect=None, archive=ARCHIVE):
    h = worker.WorkerHarness(env.SOCKET, target.SYNTHETIC_OWNER, target.SYNTHETIC_BOT, env.DB, SYSID,
                             archive=archive, raw_archive_sha256=RAW_PIN, history_sha256=HISTORY,
                             candidate=REV, connect=connect)
    return h


class FixturePlanTests(unittest.TestCase):
    def plan(self, **pins):
        return env.build_plan(mode=env.WORKER_MODE, **pins)

    def test_archive_and_history_pins_independently_bind_plan_and_approval(self):
        blocked = self.plan()
        plan = self.plan(worker_archive_sha256=ARCHIVE_DIGEST, worker_history_sha256=HISTORY)
        different = self.plan(worker_archive_sha256=ARCHIVE_DIGEST, worker_history_sha256="a" * 64)
        self.assertIn("fixture_blocker", blocked)
        self.assertNotIn("fixture_blocker", plan)
        self.assertNotEqual(env.approval_digest(plan, REV), env.approval_digest(different, REV))
        self.assertNotEqual(env.plan_digest(blocked), env.plan_digest(plan))
        steps = [step["id"] for step in plan["steps"]]
        ordered = ["migrate-lunar-e0037_00_lunar_profile_windows.sql", "worker-archive-decrypt",
                   "worker-archive-toc", "worker-archive-restore", "start-app"]
        self.assertEqual(sorted(ordered, key=steps.index), ordered)
        self.assertEqual(plan["bounds"], env.BOUNDS)
        self.assertEqual(plan["mandatory_cases"], functional.manifest(env.WORKER_MODE)["cases"])
        manifest = functional.MANIFEST.with_name("worker-functional-manifest.json")
        self.assertEqual(plan["case_manifest_sha256"], sha256(manifest.read_bytes()).hexdigest())

    def test_absent_mismatched_or_unsafe_archive_never_calls_runner(self):
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            archive = folder / env.WORKER_ARCHIVE_NAME
            expected = b"PGDMP synthetic pinned contents"
            pin = sha256(expected).hexdigest()
            plan = self.plan(worker_archive_sha256=pin, worker_history_sha256=HISTORY)
            flags = {env.ALLOW_ENV: env.ALLOW_VALUE, env.GATE_ENV: env.approval_digest(plan, REV)}
            run = Mock()
            with self.assertRaises(OSError):
                env.read_worker_input(archive, pin)
            archive.write_bytes(expected + b"x")
            archive.chmod(0o600)
            code, report = env.execute(plan, flags, target=object(), run=run, candidate=REV, worker_archive=archive)
            self.assertEqual(code, env.EXIT_REFUSED)
            self.assertIn("archive", report["refused"])
            run.assert_not_called()
            archive.write_bytes(expected)
            self.assertEqual(env.read_worker_input(archive, pin), expected)
            archive.chmod(0o644)
            with self.assertRaises(target.TargetRefused):
                env.read_worker_input(archive, pin)
            archive.rename(folder / "other")
            archive.symlink_to(folder / "other")
            with self.assertRaises(OSError):
                env.read_worker_input(archive, pin)

    def test_missing_pins_refuse_even_with_matching_blocked_plan_digest(self):
        plan = self.plan()
        flags = {env.ALLOW_ENV: env.ALLOW_VALUE, env.GATE_ENV: env.approval_digest(plan, REV)}
        self.assertIn("synthetic", env.gate(flags, plan, REV))

    def test_launcher_restores_only_verified_roundtrip_and_passes_the_same_cms_to_child(self):
        raw = b"PGDMP synthetic launcher input"
        plan = self.plan(worker_archive_sha256=sha256(raw).hexdigest(), worker_history_sha256=HISTORY)
        flags = {env.ALLOW_ENV: env.ALLOW_VALUE, env.GATE_ENV: env.approval_digest(plan, REV)}
        for defect, version in ((None, "OpenSSL 3.0.0"), ("old-toc", "OpenSSL 3.0.0"),
                                ("tamper", "OpenSSL 3.0.0"), (None, "OpenSSL 1.1.1"), (None, "LibreSSL 3.8.2")):
            supported = version.startswith("OpenSSL 3.")
            expected_success = supported and defect is None
            with self.subTest(defect=defect, version=version), TemporaryDirectory() as temporary:
                base = Path(temporary)
                archive = base / env.WORKER_ARCHIVE_NAME
                archive.write_bytes(raw)
                archive.chmod(0o600)
                nonce = "d" * 16
                root = base / f"uat-isolated-{nonce}"
                root.mkdir(mode=0o700)
                bound = target.Target.create(root, nonce, env=flags)
                bound.socket_dir.mkdir(mode=0o700)
                bound.state_dir.mkdir(mode=0o700)
                docker = FakeDocker(bound, REV)
                listed = []
                restore_and_child = []

                def run(argv, *, timeout, stdin=None):
                    if argv == [env.OPENSSL, "version"]:
                        return 0, version
                    if argv[:3] == [env.OPENSSL, "cms", "-encrypt"]:
                        self.assertEqual(Path(argv[argv.index("-in") + 1]).read_bytes(), raw)
                        Path(argv[argv.index("-out") + 1]).write_bytes(ARCHIVE)
                    elif argv[:3] == [env.OPENSSL, "cms", "-decrypt"]:
                        self.assertEqual(Path(argv[argv.index("-in") + 1]).read_bytes(), ARCHIVE)
                        Path(argv[argv.index("-out") + 1]).write_bytes(raw + (b"x" if defect == "tamper" else b""))
                    elif "pg_restore" in argv and "--list" in argv:
                        self.assertFalse((bound.state_dir / "fixture.key").exists())
                        listed.append(stdin)
                        return 0, fixture_toc(final_schema=defect != "old-toc")
                    elif "pg_restore" in argv or env.WORKER_MODE in argv:
                        self.assertFalse((bound.state_dir / "fixture.key").exists())
                        restore_and_child.append(stdin)
                    return docker(argv, timeout=timeout, stdin=stdin)

                def export(_repo, _rev, destination, *_args):
                    destination.mkdir(mode=0o755)
                    for step in plan["steps"]:
                        if name := step.get("stdin_file"):
                            path = destination / name
                            path.parent.mkdir(exist_ok=True, parents=True)
                            path.write_bytes((env.REPO / name).read_bytes())
                    name = "tools/uat/isolated/worker-functional-manifest.json"
                    path = destination / name
                    path.parent.mkdir(exist_ok=True, parents=True)
                    path.write_bytes((env.REPO / name).read_bytes())
                    return "d" * 64

                with patch.object(env, "export_source", export), patch.object(env, "build_plan", return_value=plan), \
                        patch.object(functional, "validate_report", return_value={"fixture": True}) as validate, \
                        patch.object(functional, "complete", return_value=True):
                    code, summary = env.execute(plan, flags, bound, run, candidate=REV,
                                                lstat=socket_lstat, worker_archive=archive)
                self.assertEqual(code, 0 if expected_success else 1, summary)
                self.assertTrue(summary["cleanup"]["clean"])
                self.assertEqual(listed, [raw] if supported and defect != "tamper" else [])
                self.assertEqual(restore_and_child, [raw, ARCHIVE] if expected_success else [])
                self.assertFalse((bound.state_dir / "fixture.key").exists())
                if not supported:
                    self.assertFalse(any(argv[:2] == ["docker", "create"] for argv, _ in docker.calls))
                if expected_success:
                    self.assertEqual(validate.call_args.kwargs["worker_archive_sha256"], ARCHIVE_DIGEST)
                    self.assertEqual(validate.call_args.kwargs["worker_raw_archive_sha256"], sha256(raw).hexdigest())


class WorkerSourceTests(unittest.TestCase):
    def test_dump_excludes_every_migration_insert_target_and_reuses_chain(self):
        plan = env.build_plan(mode=env.WORKER_SOURCE_MODE)
        migrations = [step for step in plan["steps"] if step["id"].startswith("migrate-")]
        self.assertEqual(len(migrations), 56)
        self.assertEqual([Path(step["stdin_file"]).name for step in migrations[-3:]], [
            "e0036_00_gregorian_recurrence.sql", "e0036_01_occurrence_exceptions.sql",
            "e0037_00_lunar_profile_windows.sql",
        ])
        # Ignore quoted function definitions, but inspect DO blocks that actually run.
        # The pinned chain uses INSERT (including INSERT ... SELECT backfills), with
        # no COPY, MERGE, or CTAS seed statements.
        sql_token = re.compile(r"--[^\n]*|/\*.*?\*/|'(?:''|[^'])*'|"
                               r"(?P<do>\bDO\s+)?(?P<tag>\$\w*\$)(?P<body>.*?)(?P=tag)", re.S | re.I)

        def executable_sql(sql):
            return sql_token.sub(lambda token: executable_sql(token["body"]) if token["do"] else " ", sql)

        inserted = set()
        for step in migrations:
            sql = executable_sql((env.REPO / step["stdin_file"]).read_text())
            self.assertNotRegex(sql, re.compile(r"\b(?:COPY|MERGE\s+INTO)\b|CREATE\s+TABLE[^;]+\bAS\s+SELECT", re.I))
            inserted.update(re.findall(r"\bINSERT\s+INTO\s+([\w.]+)", sql, re.I))
        dump = next(step["argv"] for step in plan["steps"] if step["id"] == "worker-source-dump")
        excluded = {arg.split("=", 1)[1] for arg in dump if arg.startswith("--exclude-table-data=")}
        self.assertEqual(excluded, inserted)
        self.assertEqual(excluded, set(plan["excluded_table_data"]))
        self.assertIn("--data-only", dump)
        self.assertIn("--schema=beta", dump)
        self.assertNotIn("start-app", [step["id"] for step in plan["steps"]])

    def test_each_worker_grant_binds_its_manifest_and_one_fencing_case_at_most(self):
        source = env.build_plan(mode=env.WORKER_SOURCE_MODE)
        plans = [source]
        for mode in env.WORKER_MODES:
            plan = env.build_plan(mode=mode, worker_archive_sha256=RAW_PIN, worker_history_sha256=HISTORY)
            cases = functional.manifest(mode)["cases"]
            self.assertEqual(plan["mandatory_cases"], cases)
            self.assertLessEqual(sum(row["id"] in ("WORKER-PRE-SEND", "WORKER-UNKNOWN") for row in cases), 1)
            plans.append(plan)
        for granted in plans:
            flags = {env.ALLOW_ENV: env.ALLOW_VALUE, env.GATE_ENV: env.approval_digest(granted, REV)}
            for plan in plans:
                self.assertEqual(env.gate(flags, plan, REV) is None, granted is plan)

    def test_source_publishes_four_hashed_outputs_only_after_cleanup(self):
        plan = env.build_plan(mode=env.WORKER_SOURCE_MODE)
        flags = {env.ALLOW_ENV: env.ALLOW_VALUE, env.GATE_ENV: env.approval_digest(plan, REV)}
        archive = b"PGDMP\x00\xff synthetic source dump"
        toc = fixture_toc()
        rendered_sql = b"--\n-- PostgreSQL database dump\n--\nCOPY beta.slot (id) FROM stdin;\n1\n\\.\n"
        for defect in (None, "migration-rows", "toc", "metadata", "baseline", "sql-command", "sql-bytes", "cleanup"):
            with self.subTest(defect=defect), TemporaryDirectory() as temporary:
                base = Path(temporary)
                out = base / "review"
                out.mkdir(mode=0o700)
                nonce = "d" * 16
                root = base / f"uat-isolated-{nonce}"
                root.mkdir(mode=0o700)
                bound = target.Target.create(root, nonce, env=flags)
                bound.socket_dir.mkdir(mode=0o700)
                bound.state_dir.mkdir(mode=0o700)
                docker = FakeDocker(bound, REV, rm_rc=defect == "cleanup")
                baseline = {"database": env.DB, "database_oid": "16384", "system": LAUNCHER_SYSID,
                            "epoch": "8aac5f5b-b9e1-4bdd-af63-95d80e3656cf", "owner": target.SYNTHETIC_OWNER,
                            "bot": target.SYNTHETIC_BOT, "cursor": 0, "history_sha256": HISTORY,
                            "prior_digest": sha256(b"UAT worker source legacy daily release").hexdigest()}
                guard_passed = False

                def run(argv, *, timeout, stdin=None, binary=False):
                    nonlocal guard_passed
                    self.assertFalse(list(out.iterdir()))
                    if "DO $worker_source$" in argv[-1]:
                        sql = argv[-1]
                        self.assertIn("n.nspname = 'beta'", sql)
                        self.assertIn("SELECT EXISTS (SELECT FROM %I.%I)", sql)
                        self.assertEqual(set(re.findall(r"'((?:beta\.)\w+)'", sql)),
                                         set(plan["excluded_table_data"]))
                        guard_passed = defect != "migration-rows"
                        return (0 if guard_passed else 1), ""
                    if stdin and stdin.startswith(b"-- Synthetic archive source only."):
                        self.assertTrue(guard_passed)
                    if "rolcanlogin" in argv[-1]:
                        return 0, "t"
                    if "SELECT beta.cutover_baseline()" in argv:
                        self.assertIn("personal_backup", argv)
                        return 0, json.dumps(baseline | ({"system": "0"} if defect == "baseline" else {}))
                    if "pg_dump" in argv:
                        self.assertTrue(binary)
                        return 0, archive
                    if "pg_restore" in argv:
                        self.assertEqual(stdin, archive)
                        if "--list" in argv:
                            self.assertFalse(binary)
                            extra = {"toc": "8; 0 8 TABLE DATA beta lunar_reference personal_executor\n",
                                     "metadata": "8; 0 0 SEARCHPATH - other_object \n"}
                            return 0, toc + extra.get(defect, "")
                        self.assertTrue(binary)
                        self.assertEqual(argv[-4:], ["--data-only", "--no-owner", "--no-privileges", "--file=-"])
                        return (1 if defect == "sql-command" else 0), b"" if defect == "sql-bytes" else rendered_sql
                    return docker(argv, timeout=timeout, stdin=stdin)

                def export(_repo, _rev, destination, *_args):
                    for step in plan["steps"]:
                        if name := step.get("stdin_file"):
                            path = destination / name
                            path.parent.mkdir(exist_ok=True, parents=True)
                            path.write_bytes((env.REPO / name).read_bytes())
                    return "d" * 64

                with patch.object(env, "export_source", export), patch.object(env, "build_plan", return_value=plan):
                    code, summary = env.execute(plan, flags, bound, run, candidate=REV, lstat=socket_lstat,
                                                worker_source_out=out)
                self.assertEqual(code, 1 if defect else 0, summary)
                self.assertEqual(summary["cleanup"]["clean"], defect != "cleanup")
                if defect:
                    self.assertFalse(list(out.iterdir()))
                else:
                    seed = (env.REPO / worker_source.SEED).read_bytes()
                    self.assertTrue(any(data == seed for _, data in docker.calls))
                    self.assertEqual((out / env.WORKER_ARCHIVE_NAME).read_bytes(), archive)
                    self.assertEqual(json.loads((out / worker_source.BASELINE_NAME).read_text()), baseline)
                    self.assertEqual((out / worker_source.TOC_NAME).read_text(), toc)
                    self.assertEqual((out / worker_source.SQL_NAME).read_bytes(), rendered_sql)
                    self.assertEqual(summary["worker_source"]["history_sha256"], HISTORY)
                    self.assertEqual(set(summary["worker_source"]["files_sha256"]), set(plan["outputs"]))
                    self.assertNotIn("COPY beta.slot", json.dumps(summary))
                    for file in out.iterdir():
                        self.assertEqual(file.stat().st_mode & 0o777, 0o600)
                        self.assertEqual(summary["worker_source"]["files_sha256"][file.name],
                                         sha256(file.read_bytes()).hexdigest())

    def test_output_refuses_git_unsafe_nonempty_and_symlink_paths(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            output = base / "output"
            output.mkdir(mode=0o700)
            worker_source.check_output(output, env.REPO)
            output.chmod(0o755)
            with self.assertRaises(target.TargetRefused):
                worker_source.check_output(output, env.REPO)
            output.chmod(0o700)
            (output / "existing").touch()
            with self.assertRaises(target.TargetRefused):
                worker_source.check_output(output, env.REPO)
            link = base / "link"
            link.symlink_to(output)
            with self.assertRaises(OSError):
                worker_source.check_output(link, env.REPO)
            (base / ".git").mkdir()
            (base / ".git" / "HEAD").touch()
            with self.assertRaises(target.TargetRefused):
                worker_source.check_output(output, env.REPO)


class CutoverSql:
    """Fake SQL responses to the real PlannedCutover and worker startup calls."""

    def __init__(self, *, runtime_open=False, bad_history=False, omit_final=False):
        self.live = {"personal_worker"} if runtime_open else set()
        self.events = []
        self.omit_final = omit_final
        self.h = new_harness(self.connect)
        self.epoch, rule = str(uuid4()), str(uuid4())
        self.baseline = {"database": env.DB, "database_oid": "17", "system": SYSID, "epoch": self.epoch,
                         "owner": self.h.owner, "bot": self.h.bot, "cursor": 0, "prior_digest": "e" * 64,
                         "history_sha256": "d" * 64 if bad_history else HISTORY}
        self.rows = {name: {} for name in worker.TABLES}
        local = datetime.now(IST).replace(second=0, microsecond=0) - timedelta(days=1)
        self.rows["proposal"][rule] = dict(id=rule, title=worker.ARCHIVED_TITLE, epoch=self.epoch, frequency="once",
            state="active", revision=1, offsets=[0], duration_minutes=None, starts=local.date().isoformat(),
            at_time=local.time().isoformat(), request_id=1)
        starts = local.astimezone(timezone.utc).isoformat()
        self.rows["occurrence"][1] = dict(id=1, rule=rule, enabled=True, generation=1, starts=starts, duration_minutes=None)
        self.rows["slot"][1] = dict(id=1, occurrence=1, minutes=0, state="pending", due=starts, attempts=0,
                                   retry_after=None, lease=None, deadline=None, chat=None, message=None)
        self.h.snapshot = lambda: deepcopy(self.rows)
        self.h.provision_logins = Mock()
        self.h.wait_until = Mock()

    @contextmanager
    def connect(self, role):
        self.events.append(("open", role))
        self.live.add(role)
        conn = SimpleNamespace(autocommit=True, info=SimpleNamespace(transaction_status=0),
                               execute=lambda sql, args=(): self.execute(role, sql, args))
        try:
            yield conn
        finally:
            self.events.append(("close", role))
            self.live.remove(role)

    def execute(self, role, sql, args):
        if sql == pgharness.IDENTITY_SQL:
            return cursor((env.DB, SYSID, True, env.SOCKET, 170011))
        if "pg_stat_activity" in sql:
            return cursor((not (self.live & set(worker.RUNTIME_ROLES)),))
        if sql == "SELECT clock_timestamp()":
            return cursor((datetime.now(timezone.utc),))
        if "beta.cutover_baseline()" in sql:
            self.events.append(("baseline", role))
            return cursor((self.baseline,))
        if "to_regprocedure" in sql:
            return cursor((True,))
        if "replacement_stream_binding" in sql:
            return cursor((True,))
        if "beta.review_cutover" in sql:
            operation, raw, plan_sha, intent_sha = args
            operation = str(operation)
            self.events.append(("prepare", role))
            self.rows["cutover_review"][operation] = dict(operation=operation, plan=json.loads(raw), plan_sha=plan_sha,
                                                          intent_sha=intent_sha)
            return cursor()
        if "beta.commit_cutover" in sql:
            self.events.append(("commit", role, self.live.copy()))
            operation = str(args[0])
            plan = self.rows["cutover_review"][operation]["plan"]
            self.rows["cutover_release"][operation] = dict(operation=operation, epoch=self.epoch,
                prior_digest=self.baseline["prior_digest"], digest=plan["approval_sha256"],
                archive_sha256=plan["archive_sha256"], initial_cursor=0, generation=1,
                opens=datetime.fromtimestamp(plan["opens"], timezone.utc).isoformat(),
                closes=datetime.fromtimestamp(plan["closes"], timezone.utc).isoformat())
            return cursor()
        if "FROM beta.cutover_release r" in sql:
            self.events.append(("observe-commit", role))
            return cursor((self.rows["cutover_release"][str(args[0])]["digest"], False))
        if "beta.cutover_committed" in sql:
            return cursor((str(args[0]) in self.rows["cutover_release"],))
        if "beta.finalize_cutover" in sql:
            self.events.append(("finalize", role))
            operation = str(args[0])
            if not self.omit_final:
                self.rows["cutover_final"][operation] = dict(operation=operation, final_sha=args[3])
                self.rows["cutover_progress"][operation] = dict(operation=operation, started=False, cursor_id=0)
            return cursor()
        if "beta.acquire" in sql or "beta.recording_ready" in sql:
            return cursor((True,))
        if sql.startswith("GRANT "):
            return cursor()
        if "beta.journal_live_gate" in sql:
            self.rows["cutover_progress"][self.h.operation]["started"] = True
            return cursor((0,))
        raise AssertionError(f"unexpected fake cutover SQL: {sql}")


class WorkerOrderingTests(unittest.TestCase):
    @unittest.skipUnless(find_spec("httpx"), "released daily startup requires httpx")
    def test_real_cutover_is_observed_and_finalized_before_runtime_sessions(self):
        fixture = CutoverSql()
        self.addCleanup(fixture.h.close)
        self.addCleanup(patch.stopall)
        binding = patch("dincharya.planned_cutover.assert_daily_binding",
                        side_effect=lambda *_: fixture.events.append(("assert-bound",))).start()
        bind = patch.object(worker, "bind_runtime", side_effect=lambda *_: fixture.events.append(("bind",))).start()
        patch("dincharya.daily_live.LiveReview").start()
        proof = fixture.h.bind()
        self.assertTrue(proof["runtime_sessions_closed_at_commit"])
        self.assertEqual(proof["archive_sha256"], ARCHIVE_DIGEST)
        self.assertEqual(proof["raw_archive_sha256"], RAW_PIN)
        self.assertEqual([event for event in fixture.events if event[0] == "baseline"],
                         [("baseline", "personal_backup"), ("baseline", "personal_cutover_reviewer")])
        commit, = [event for event in fixture.events if event[0] == "commit"]
        self.assertEqual(commit[1], "personal_cutover_executor")
        self.assertFalse(commit[2] & set(worker.RUNTIME_ROLES))
        self.assertLess(fixture.events.index(("observe-commit", "postgres")),
                        fixture.events.index(("finalize", "personal_cutover_reviewer")))
        self.assertLess(fixture.events.index(("finalize", "personal_cutover_reviewer")),
                        fixture.events.index(("open", "personal_gateway")))
        self.assertLess(fixture.events.index(("assert-bound",)), fixture.events.index(("bind",)))
        binding.assert_called_once()
        bind.assert_called_once()

    @unittest.skipUnless(find_spec("httpx"), "released daily startup requires httpx")
    def test_bad_archive_history_open_runtime_and_missing_final_refuse_before_runtime_bind(self):
        for kwargs in ({"runtime_open": True}, {"bad_history": True}, {"omit_final": True}):
            with self.subTest(kwargs=kwargs):
                fixture = CutoverSql(**kwargs)
                with patch.object(worker, "bind_runtime") as bind:
                    try:
                        with self.assertRaises(AssertionError):
                            fixture.h.bind()
                        bind.assert_not_called()
                        self.assertNotIn(("open", "personal_gateway"), fixture.events)
                    finally:
                        fixture.h.close()

    @unittest.skipUnless(find_spec("httpx"), "released daily startup requires httpx")
    def test_daily_binding_refusal_keeps_worker_closed(self):
        h = new_harness(Mock())
        self.addCleanup(h.close)
        h.gateway, h.journal, h.pin = Mock(), Mock(), "a" * 64
        with patch("dincharya.planned_cutover.assert_daily_binding", side_effect=InvalidTransition), \
                patch.object(worker, "bind_runtime") as bind:
            with self.assertRaises(InvalidTransition):
                h.open_worker()
            h.connect.assert_not_called()
            bind.assert_not_called()

    def test_no_archive_refuses_before_any_connection(self):
        h = new_harness(Mock(), archive=None)
        self.addCleanup(h.close)
        with self.assertRaises(lifecycle.HarnessBlocked):
            h.bind()
        h.connect.assert_not_called()


class FakeSqlError(Exception):
    sqlstate = "P0001"


class WorkerPersistence:
    """Model only the reviewed SQL contract. No database or network is opened."""

    def __init__(self, profile):
        h = self.h = new_harness()
        h.epoch = str(uuid4())
        h.archive_sha256 = ARCHIVE_DIGEST
        h.create_custody(h.epoch)
        h.approval = SimpleNamespace(owner=h.owner, bot=h.bot, profile="daily", start=0)
        self.now = NOW
        self.rows = {name: {} for name in worker.TABLES}
        self.rows["unrelated"] = "unchanged"
        h.snapshot = lambda: deepcopy(self.rows)
        h.database_now = lambda: self.now
        h.wait_until = self.wait
        h.gate = lambda _: (0,)
        h.missed = 1
        h.admin = self.connection("admin")
        h.attestor = self.connection("attestor")
        h.operator = self.connection("operator")
        h.worker = self.connection("worker")
        h.custody = RuntimeCustody(h.journal, h.tip, h.attestor, h.operator, h.receipts)
        h.ready = self.ready
        h.restart_worker = self.restart
        h.connect = self.connect
        self.first, self.second = self.now + timedelta(minutes=1), self.now + timedelta(minutes=2)
        self.add(1, self.now - timedelta(minutes=6), "Missed", 0)
        if profile == env.WORKER_MODE:
            self.add(2, self.first + timedelta(minutes=6), "Delivery", 6)
            self.add(3, self.first + timedelta(minutes=6), "Delivery", 0, same_occurrence=2)
            self.add(4, self.first, "Cancelled", 0, state="cancelled")
            self.add(5, self.first, "Stale", 0, state="cancelled")
            self.add(6, self.first + timedelta(minutes=10), "Replacement", 0)
            self.add(8, self.second + timedelta(minutes=2), "Interrupted", 2)
        else:
            self.add(9, self.second, "Fenced", 0)
        self.restarts = 0
        self.suite = worker.CivilWorker(h, profile)
        self.suite.prepare = self.prepare

    def prepare(self):
        s = self.suite
        s.due, s.interrupt_due = self.first, self.second
        if s.profile != env.WORKER_MODE:
            s.due, s.fenced = self.second, 9
            return
        s.sent, s.future, s.interrupted = 2, 3, 8
        s.cancelled, s.stale = (self.rule(4), 4), (self.rule(5), 5)
        s.replacement = self.rule(6)

    def rule(self, occurrence):
        return self.rows["occurrence"][occurrence]["rule"]

    def add(self, ident, starts, title, minutes, *, state="pending", same_occurrence=None):
        occurrence = same_occurrence or ident
        if same_occurrence is None:
            rule = str(uuid4())
            enabled = state != "cancelled"
            self.rows["proposal"][rule] = dict(id=rule, title=title, state="active" if enabled else state,
                                               revision=1 if enabled else 2)
            self.rows["occurrence"][occurrence] = dict(id=occurrence, rule=rule, starts=starts.isoformat(), enabled=enabled)
        self.rows["slot"][ident] = dict(id=ident, starts=starts.isoformat(), occurrence=occurrence, minutes=minutes,
            due=(starts - timedelta(minutes=minutes)).isoformat(), attempts=0, state=state, lease=None, deadline=None,
            retry_after=None, chat=None, message=None)

    def wait(self, until, bounds):
        assert 0 <= (until - self.now).total_seconds() <= bounds
        self.now = until

    def ready(self):
        return all(row["state"] != "uncertain" for row in self.rows["slot"].values())

    def restart(self):
        self.restarts += 1
        self.h.worker = self.connection("worker")

    @contextmanager
    def connect(self, role):
        assert role == "personal_worker"
        yield self.connection("competing")

    def connection(self, role):
        return SimpleNamespace(autocommit=True, info=SimpleNamespace(transaction_status=0),
                               execute=lambda sql, args=(): self.execute(role, sql, args))

    def find(self, rule, starts, minutes):
        return next(slot for slot in self.rows["slot"].values()
                    if self.rule(slot["occurrence"]) == str(rule) and slot["minutes"] == minutes
                    and datetime.fromisoformat(slot["starts"]) == datetime.fromisoformat(starts))

    def execute(self, role, sql, params):
        if sql == worker.LOCK_SQL:
            assert role == "admin"
            return cursor((99,))
        if "beta.acquire" in sql:
            assert role == "competing"
            return cursor((False,))
        if "beta.journal_test_claim" in sql:
            assert role == "worker"
            if not self.ready():
                raise FakeSqlError
            candidates = []
            for slot in self.rows["slot"].values():
                due = datetime.fromisoformat(slot["due"])
                if slot["state"] == "sending":
                    return cursor()
                if slot["state"] == "pending":
                    if due < self.now - timedelta(minutes=5):
                        slot["state"] = "cancelled"
                    elif due <= self.now and (not slot["retry_after"]
                            or datetime.fromisoformat(slot["retry_after"]) <= self.now):
                        candidates.append(slot)
            if not candidates:
                return cursor()
            slot = min(candidates, key=lambda row: (row["due"], row["id"]))
            slot.update(state="sending", attempts=slot["attempts"] + 1, lease=str(uuid4()),
                        deadline=(self.now + timedelta(minutes=2)).isoformat())
            return cursor((self.h.epoch, self.rule(slot["occurrence"]), datetime.fromisoformat(slot["starts"]),
                           slot["minutes"], slot["lease"], slot["attempts"]))
        if "beta.journal_test_reserve" in sql:
            assert role == "attestor"
            operation, epoch, rule, starts, minutes, lease, attempt, digest = params
            slot = self.find(rule, starts, minutes)
            assert (slot["lease"], slot["attempts"], slot["state"]) == (lease, attempt, "sending")
            self.rows[worker.RESERVATION][operation] = dict(operation=operation, epoch=epoch, rule=rule,
                starts=starts, minutes=minutes, lease=lease, attempt=attempt, intent_sha256=digest)
            return cursor((True,))
        if "beta.journal_reminder_body" in sql:
            assert role == "worker"
            epoch, rule, starts, minutes, lease = params
            slot = self.find(rule, starts, minutes)
            assert (epoch, slot["lease"]) == (self.h.epoch, lease)
            return cursor((self.h.owner, self.rows["proposal"][rule]["title"]))
        if "beta.journal_test_attest_outcome" in sql:
            assert role == "attestor"
            operation, epoch, outcome, receipt_sha256, chat, message = params
            assert epoch == self.h.epoch
            row = dict(operation=operation, outcome=outcome, receipt_sha256=receipt_sha256, chat=chat, message=message)
            assert self.rows[worker.OUTCOME].setdefault(operation, row) == row
            return cursor((None,))
        if "beta.journal_test_finish" in sql:
            assert role == "worker"
            (operation,) = params
            reservation, evidence = self.rows[worker.RESERVATION][operation], self.rows[worker.OUTCOME][operation]
            slot = self.find(reservation["rule"], reservation["starts"], reservation["minutes"])
            assert slot["lease"] == reservation["lease"]
            state = evidence["outcome"]
            token, chat, message = slot["lease"], evidence["chat"], evidence["message"]
            slot.update(state=state, retry_after=None, lease=None, deadline=None, chat=chat, message=message)
            self.rows["attempt"][token] = dict(token=token, slot_id=slot["id"], outcome=state, chat=chat, message=message)
            return cursor((True,))
        raise AssertionError(f"unexpected worker fake SQL: {sql}")


class PrepareDispatch:
    """Fake signed-review endpoint behind the real dispatch and prepare paths."""

    def __init__(self, model):
        self.model, self.h, self.rows = model, model.h, model.rows
        self.h.recorder = Recorder(self.h.owner, self.h.bot)
        self.h.review = self
        self.key = "s" * 32
        self.rule_actions = {}
        self.previews = {}
        self.replacement = None
        self.inputs = []

    def emit(self, method, text, *, request=None, proposal=None, origin=None, buttons=()):
        ticket = str(uuid4())
        body = {"chat_id": self.h.owner, "text": text,
                "reply_markup": {"inline_keyboard": [[{"callback_data": button} for button in buttons]]}}
        if origin is not None:
            body["message_id"] = origin
        message = self.h.recorder(method, body)["result"]["message_id"]
        self.rows["ui_call"][ticket] = dict(id=ticket, epoch=self.h.epoch, chat=self.h.owner, message=message,
                                           state="received", method=method, proposal=proposal, reply_update=request)
        return message, ticket

    def draft(self, update, now, target_rule=None, action=None):
        request = update["update_id"]
        ident = str(uuid4())
        if action == "cancel":
            old = self.rows["proposal"][target_rule]
            title, day, clock, offsets = (old[key] for key in ("title", "starts", "at_time", "offsets"))
        else:
            parsed = preview(update, self.h.owner, now)
            activity = parsed["activity"]
            title, day, clock, offsets = (activity["title"], activity["recurrence_rule"]["start_date"],
                                          activity["start_time"] + ":00", parsed["offset_minutes"])
            self.rows["proposal_preference"][ident] = dict(proposal=ident, epoch=self.h.epoch, revision=0)
        self.rows["proposal"][ident] = dict(id=ident, request_id=request, epoch=self.h.epoch, state="pending",
                                           revision=1, title=title, frequency="once", starts=day, at_time=clock,
                                           duration_minutes=None, offsets=offsets)
        if action:
            self.rows["ui_change"][ident] = dict(proposal=ident, target=target_rule, revision=1,
                                                action=action, outcome=None)
        label = datetime.fromisoformat(day).strftime("%d %b %Y")
        self.previews[ident] = self.emit("sendMessage", f"{title} · {label}", proposal=ident,
                                         buttons=(f"confirm/{ident}", f"cancel/{ident}"))

    def confirm(self, ident, origin):
        proposal = self.rows["proposal"][ident]
        preview_origin, ticket = self.previews.pop(ident)
        assert preview_origin == origin
        change = self.rows["ui_change"].get(ident)
        outcome, label = "active", "Confirmed"
        if change:
            old = change["target"]
            outcome, label = (("removed", "Future schedule cancelled") if change["action"] == "cancel"
                              else ("replaced", "Replacement confirmed"))
            change["outcome"] = outcome
            self.rows["proposal"][old].update(revision=2, state="cancelled")
            for occurrence in self.rows["occurrence"].values():
                if occurrence["rule"] == old:
                    occurrence["enabled"] = False
                    for slot in self.rows["slot"].values():
                        if slot["occurrence"] == occurrence["id"]:
                            slot["state"] = "cancelled"
            request = proposal["request_id"]
            self.rows["change_review"][request] = dict(request_id=request, rule=old, epoch=self.h.epoch,
                                                       revision=1, action="cancel", result="cancelled")
        proposal["state"] = "cancelled" if outcome == "removed" else "active"
        if outcome != "removed":
            start = datetime.fromisoformat(proposal["starts"] + "T" + proposal["at_time"]).replace(tzinfo=IST)
            occurrence_id = len(self.rows["occurrence"]) + 1
            self.rows["occurrence"][occurrence_id] = dict(id=occurrence_id, rule=ident, starts=start.isoformat(),
                enabled=True, generation=1, override_offer=None, ends=None, duration_minutes=None)
            for offset in proposal["offsets"]:
                slot_id = len(self.rows["slot"]) + 1
                self.rows["slot"][slot_id] = dict(id=slot_id, occurrence=occurrence_id, minutes=offset,
                    due=(start - timedelta(minutes=offset)).isoformat(), state="pending", attempts=0,
                    chat=None, message=None, lease=None, deadline=None, retry_after=None)
        subject = dict(proposal_id=ident, revision=1, decision="accept")
        witness = dict(request_id=proposal["request_id"],
                       receipt_sha256=sha256(f"preview-v1:{ticket}:{self.h.owner}:{origin}".encode()).hexdigest())
        operation = self.h.journal.begin("approval_consumption", subject, witness)["operation_id"]
        self.h.journal.finish(operation, "commit")
        self.rows["journal_intent"][operation] = dict(operation=operation, event="approval_consumption",
            epoch=self.h.epoch, binding_text=json.dumps(dict(object=subject, evidence=witness)))
        self.rows["journal_operation"][operation] = dict(operation=operation, outcome=outcome)
        self.emit("editMessageText", f"{label} · {proposal['title']}\nFixture", proposal=ident, origin=origin)

    def handle(self, signed, signature, now):
        assert signature == functional.sign(self.key, "command", signed)
        update = signed["command"]["update"]
        request = update["update_id"]
        if message := update.get("message"):
            text = message["text"]
            self.inputs.append(text)
            if text == "/rules":
                superseded, = (ident for ident, rule in self.rows["proposal"].items()
                               if rule["title"] == "UAT Worker Superseded")
                origin, _ = self.emit("sendMessage", "Active rules", request=request, buttons=("edit-control",))
                self.rule_actions["edit-control"] = (origin, None, "modify", superseded, 1)
            elif text.startswith("/cancel "):
                self.draft(update, now, text.split()[1], "cancel")
            elif text.startswith("Replace with "):
                assert self.replacement
                parsed_update = update | {"message": message | {"text": text.removeprefix("Replace with ")}}
                self.draft(parsed_update, now, self.replacement, "replace")
            else:
                self.draft(update, now)
        else:
            callback = update["callback_query"]
            data, origin = callback["data"], callback["message"]["message_id"]
            self.inputs.append(data.split("/")[0])
            if data == "edit-control":
                bound, _, _, self.replacement, _ = self.rule_actions.pop(data)
                assert origin == bound
                self.emit("sendMessage", "Replace with Schedule", request=request)
            else:
                assert data.startswith("confirm/")
                self.confirm(data.removeprefix("confirm/"), origin)

    def model_candidate(self, *_):
        return None


@unittest.skipUnless(find_spec("httpx"), "released dispatcher requires httpx")
class WorkerPrepareTests(unittest.TestCase):
    def setup_dispatch(self, profile):
        model = WorkerPersistence(profile)
        self.addCleanup(model.h.close)
        for name in worker.TABLES:
            model.rows[name].clear()
        dispatch = PrepareDispatch(model)
        suite = worker.CivilWorker(model.h, profile)
        model.now += timedelta(seconds=65)  # Cross a minute after suite construction.
        return model, dispatch, suite

    def test_prepare_through_dispatch_binds_exact_due_slots_and_revisions(self):
        model, dispatch, suite = self.setup_dispatch(env.WORKER_MODE)
        suite.prepare()
        due = NOW + timedelta(minutes=3)
        self.assertEqual(suite.due, due)
        self.assertEqual(suite.interrupt_due, due + timedelta(minutes=1))
        slots = model.rows["slot"]
        for slot, instant in ((suite.sent, due), (suite.future, due + timedelta(minutes=6)),
                              (suite.cancelled[1], due), (suite.stale[1], due),
                              (suite.interrupted, suite.interrupt_due)):
            self.assertEqual(datetime.fromisoformat(slots[slot]["due"]), instant)
        self.assertEqual([slots[slot]["state"] for slot in (suite.cancelled[1], suite.stale[1])],
                         ["cancelled", "cancelled"])
        self.assertEqual(model.rows["proposal"][suite.replacement]["state"], "active")
        self.assertEqual(dispatch.inputs.count("confirm"), 6)
        self.assertIn("edit-control", dispatch.inputs)
        self.assertIn(f"/cancel {suite.cancelled[0]}", dispatch.inputs)

    def test_fencing_prepare_creates_one_fault_slot_and_low_budget_sends_nothing(self):
        for profile in (env.WORKER_PRE_SEND_MODE, env.WORKER_UNKNOWN_MODE):
            with self.subTest(profile=profile):
                model, dispatch, suite = self.setup_dispatch(profile)
                with patch.object(model.h, "child_deadline", worker.monotonic() + 30):
                    with self.assertRaisesRegex(lifecycle.HarnessBlocked, "child budget"):
                        suite.prepare()
                self.assertEqual(dispatch.inputs, [])
                suite.prepare()
                slot, = model.rows["slot"].values()
                self.assertEqual(slot["id"], suite.fenced)
                self.assertEqual(datetime.fromisoformat(slot["due"]), NOW + timedelta(minutes=3))
                self.assertEqual(len(dispatch.inputs), 2)


class WorkerCaseTests(unittest.TestCase):
    def model(self, profile=env.WORKER_MODE):
        model = WorkerPersistence(profile)
        self.addCleanup(model.h.close)
        return model

    def execute_cases(self, model):
        suite = model.suite
        rows = [{"id": "WORKER-BIND", "outcome": "pass", "reason": "", "proof": {
                 "epoch": model.h.epoch, "operation": str(uuid4()), "approval_sha256": "e" * 64,
                 "archive_sha256": ARCHIVE_DIGEST, "raw_archive_sha256": RAW_PIN,
                 "history_sha256": HISTORY, "plan_sha256": "f" * 64, "runtime_sessions_closed_at_commit": True}}]
        for ident, case, expected in worker.PROFILES[suite.profile][1:]:
            self.assertEqual(expected, "pass")
            rows.append(dict(id=ident, outcome=expected, reason="", proof=case(suite)))
        return rows

    def test_restart_requires_fenced_product_tick_after_journal_reopen(self):
        from tools.uat.isolated import restart_adapters

        model = self.model(env.WORKER_RESTART_MODE)
        h = model.h
        h.open_worker = model.restart
        original = h.journal
        with patch.object(restart_adapters, "run_restart", return_value={}), \
                patch.object(restart_adapters, "wait_released"):
            report = self.execute_cases(model)
        self.assertIsNot(h.journal, original)
        self.assertIs(h.journal, h.custody.journal)
        self.assertTrue(report[-1]["proof"]["post_reopen_tick_fenced"])
        self.assertEqual(model.rows["slot"][9]["state"], "uncertain")
        self.assertEqual(len(model.suite.reminders.calls), 1)

    def test_expiry_refuses_invalid_archive_before_recovery_fence(self):
        h = Mock()
        h.archive_sha256 = ARCHIVE_DIGEST
        h.admin.execute.return_value = cursor((1,))
        with self.assertRaisesRegex(AssertionError, "pre-fence validation failed"):
            worker.CivilWorker.settle_receipt(SimpleNamespace(h=h), str(uuid4()), None, 1)
        self.assertEqual(h.admin.execute.call_count, 1)
        self.assertIn("record_validation", h.admin.execute.call_args.args[0])
        h.journal.renew_epoch.assert_not_called()

    def test_native_expiry_profile_reopens_custody_sweeps_and_settles_without_replay(self):
        model = RecoveryPersistence(env.WORKER_EXPIRY_MODE)
        h = model.h
        self.addCleanup(h.close)
        h.worker_session = Mock()
        h.gateway = Mock()
        h.open_worker = model.restart
        h.archive_checkpoint = sha256(worker.record_bytes(
            h.journal.checkpoint(str(uuid4()), HISTORY, h.archive_sha256))).hexdigest()
        original = h.journal

        validated = []

        def admin(statement, args=()):
            if "e0034_restore.record_validation('beta','pre_fence',%s,%s,current_database())" in statement:
                self.assertEqual(args[0], h.archive_sha256)
                self.assertFalse(validated)
                validated.append(args)
                return cursor((0,))
            if "e0034_restore.fence_with_validation('beta',%s,%s,current_database())" in statement:
                self.assertEqual(validated, [args])
                model.fence_restore()
                return cursor()
            if statement == "SELECT epoch,enabled FROM beta.authority":
                return cursor((model.authority_epoch, model.authority_enabled))
            if "beta.recovered_delivery_resolution" in statement:
                permit, operation = args
                self.assertEqual(model.resolution_rows, [dict(permit=permit, operation=operation, slot=9)])
                row = model.rows["slot"][9]
                values = tuple(row[k] for k in ("state", "chat", "message", "attempts", "lease", "deadline"))
                return SimpleNamespace(fetchall=lambda: [values])
            raise AssertionError(statement)

        h.admin = SimpleNamespace(execute=admin)
        report = self.execute_cases(model)
        proof = report[-1]["proof"]
        self.assertEqual(len(validated), 1)
        self.assertIsNot(h.journal, original)
        self.assertIs(h.journal, h.custody.journal)
        self.assertEqual((model.restarts, len(model.suite.reminders.calls)), (1, 1))
        self.assertEqual(model.rows["attempt"][proof["lease"]]["outcome"], "uncertain")
        self.assertEqual(model.rows["slot"][9]["state"], "sent")
        worker.validate_proof("WORKER-EXPIRY", proof, None, None, None)
        for key, bad in (("expired_lease_quarantined", False), ("restart_transport_calls", 1),
                         ("receipt_sha256", ""), ("permit", ""), ("attempt", 2)):
            with self.subTest(key=key), self.assertRaises(Exception):
                worker.validate_proof("WORKER-EXPIRY", proof | {key: bad}, None, None, None)

    def test_every_case_matches_sql_journal_transport_and_receipt_contract(self):
        for profile, sends, receipts in ((env.WORKER_MODE, 2, 2), (env.WORKER_PRE_SEND_MODE, 0, 0),
                                         (env.WORKER_UNKNOWN_MODE, 1, 0)):
            with self.subTest(profile=profile):
                model = self.model(profile)
                with patch.object(RuntimeCustody, "worker", wraps=model.h.custody.worker) as released:
                    rows = self.execute_cases(model)
                report = {"profile": profile, "nonce": "a" * 16, "system_identifier": SYSID,
                          "evidence": "real-persistence", "child_cleanup": "closed", "results": rows,
                          "deferred": functional.manifest(profile)["deferred"], "counts": functional.counts(rows)}
                checked = functional.validate_report(json.dumps(report), report["nonce"], SYSID, profile,
                                                     worker_archive_sha256=ARCHIVE_DIGEST,
                                                     worker_raw_archive_sha256=RAW_PIN, worker_history_sha256=HISTORY)
                self.assertTrue(functional.complete(checked))
                self.assertEqual(model.restarts, 1)
                self.assertEqual(len(model.suite.saved_receipts), receipts)
                self.assertEqual(len(model.suite.reminders.calls), sends)
                if profile == env.WORKER_MODE:
                    self.assertEqual(model.rows["slot"][3]["state"], "pending")
                else:
                    self.assertEqual(released.call_count, 3)  # missed, fault, restarted claim denial
                    self.assertEqual(model.rows["slot"][9]["state"], "uncertain")
                    self.assertIsNone(model.rows["slot"][9]["retry_after"])
                    self.assertFalse(model.ready())

    def test_oracles_refuse_wrong_rows_and_changed_unrelated_rows(self):
        for profile, index, mutation in (
            (env.WORKER_MODE, 1, lambda rows: rows["slot"][1].update(state="sent")),
            (env.WORKER_MODE, 2, lambda rows: rows["slot"][3].update(attempts=1)),
            (env.WORKER_MODE, 3, lambda rows: rows[worker.RESERVATION].clear()),
            (env.WORKER_MODE, 4, lambda rows: rows["proposal"].clear()),
            (env.WORKER_MODE, 5, lambda rows: rows["slot"][8].update(attempts=2)),
            (env.WORKER_PRE_SEND_MODE, 2, lambda rows: rows["slot"][9].update(attempts=2)),
            (env.WORKER_UNKNOWN_MODE, 2, lambda rows: rows.update(unrelated="changed")),
        ):
            cases = worker.PROFILES[profile]
            with self.subTest(case=cases[index][0]):
                model = self.model(profile)
                for _, case, _ in cases[1:index]:
                    case(model.suite)
                step = cases[index][1]
                with self.assertRaises((oracle.SqlDeltaMismatch, AssertionError)):
                    snapshot = model.h.snapshot

                    def perturbed():
                        rows = snapshot()
                        mutation(rows)
                        return rows

                    with patch.object(model.h, "snapshot", perturbed):
                        step(model.suite)

    def test_host_refuses_mislabeled_fault_missing_identity_or_disagreeing_duplicate(self):
        for profile, ident, patch_fields in (
            (env.WORKER_PRE_SEND_MODE, "WORKER-PRE-SEND", {"fault": "unlabeled"}),
            (env.WORKER_PRE_SEND_MODE, "WORKER-PRE-SEND", {"recording_ready": True}),
            (env.WORKER_UNKNOWN_MODE, "WORKER-UNKNOWN", {"lease": None}),
            (env.WORKER_MODE, "WORKER-INTERRUPTED", {"lease_still_live": False}),
            (env.WORKER_MODE, "WORKER-INTERRUPTED", {"restart_transport_calls": 1}),
            (env.WORKER_MODE, "WORKER-DUPLICATE", {"operation": str(uuid4())}),
            (env.WORKER_MODE, "WORKER-BIND", {"raw_archive_sha256": "9" * 64}),
            (env.WORKER_MODE, "WORKER-BIND", {"archive_sha256": "9" * 64}),
        ):
            rows = self.execute_cases(self.model(profile))
            next(row["proof"] for row in rows if row["id"] == ident).update(patch_fields)
            with self.subTest(case=ident), self.assertRaises(target.TargetRefused):
                for row in rows:
                    worker.validate_proof(row["id"], row["proof"], ARCHIVE_DIGEST, RAW_PIN, HISTORY)
                worker.validate_relationships(rows)

    def test_expired_interrupted_lease_refuses_harness_finish(self):
        model = self.model()
        suite = model.suite
        suite.missed()
        suite.delivery()
        no_send = suite.no_send

        def expire_after_no_send(step, **window):
            no_send(step, **window)
            model.now = datetime.fromisoformat(model.rows["slot"][8]["deadline"])

        with patch.object(suite, "no_send", expire_after_no_send), self.assertRaisesRegex(AssertionError, "expired"):
            suite.interruption()
        self.assertEqual(model.rows["slot"][8]["state"], "sending")
        self.assertEqual(len(model.rows["attempt"]), 1)

    def test_no_send_checks_work_past_the_send_window(self):
        model = self.model()
        suite = model.suite
        suite.missed()
        suite.delivery()
        model.now = model.first + timedelta(seconds=worker.FINISH_BUDGET + 1)
        self.assertEqual(suite.duplicate()["transport_calls"], 0)
        self.assertEqual(suite.cancelled_stale()["transport_calls"], 0)

        for mode, case in ((env.WORKER_PRE_SEND_MODE, "pre_send"), (env.WORKER_UNKNOWN_MODE, "unknown_outcome")):
            with self.subTest(mode=mode):
                model = self.model(mode)
                model.suite.missed()

                def delayed_restart():
                    model.restart()
                    model.now += timedelta(seconds=worker.FINISH_BUDGET + 1)

                model.h.restart_worker = delayed_restart
                proof = getattr(model.suite, case)()
                self.assertEqual(proof["state"], "uncertain")
                self.assertEqual(model.restarts, 1)

    def test_tick_refuses_too_early_too_close_to_next_due_and_low_budget(self):
        model = self.model()
        suite = model.suite
        record = Mock()
        for window in ({"due": model.first}, {"before": model.now + timedelta(seconds=14)}):
            with self.subTest(window=window), self.assertRaises(lifecycle.HarnessBlocked):
                suite.tick(record, **window)
        model.h.child_deadline = worker.monotonic()
        with self.assertRaisesRegex(lifecycle.HarnessBlocked, "child budget"):
            suite.tick(record)
        record.assert_not_called()
        self.assertEqual(model.rows[worker.RESERVATION], {})

    def test_dispatch_fixture_phrases_keep_exact_offsets(self):
        for phrase, offsets in (("at start and 6 minutes before", [0, 6]), ("2 minutes before", [2])):
            text = f"Schedule UAT Worker Delivery on 2026-12-13 at 12:30; {phrase}"
            owner = target.SYNTHETIC_OWNER
            result = preview({"message": {"text": text, "from": {"id": owner, "is_bot": False},
                                          "chat": {"id": owner, "type": "private"}}}, owner, NOW)
            self.assertEqual(result["offset_minutes"], offsets)


class ExpiryFakeSqlError(FakeSqlError):
    sqlstate = "42501"


class UniqueViolation(FakeSqlError):
    sqlstate = "23505"


class CheckViolation(FakeSqlError):
    sqlstate = "23514"


HEX64 = re.compile(r"[0-9a-f]{64}")
MIGRATIONS = Path(__file__).parent.parent / "database" / "personal"


def table_ddl(migration, table):
    """Parse the real CREATE TABLE text: unique keys, hex64 columns, BETWEEN ranges and foreign keys.

    The recovery model takes its key and CHECK definitions from this parse, not from hand-copied assumptions."""
    text = (MIGRATIONS / migration).read_text()
    start = text.index(f"CREATE TABLE beta.{table}")
    first = text.index("(", start)
    depth, parts, current = 0, [], ""
    for char in text[first:]:
        if char == "(":
            depth += 1
            if depth == 1:
                continue
        elif char == ")":
            depth -= 1
            if depth == 0:
                break
        if char == "," and depth == 1:
            parts.append(current)
            current = ""
        else:
            current += char
    parts.append(current)
    unique, hexes, ranges, refs = [], [], {}, {}
    for part in (" ".join(p.split()) for p in parts):
        table_level = re.match(r"UNIQUE ?\(([^)]*)\)", part)
        column = re.match(r"(\w+) ", part)
        if table_level:
            unique.append(tuple(c.strip() for c in table_level.group(1).split(",")))
        elif column and not part.startswith(("CHECK", "FOREIGN")):
            if "PRIMARY KEY" in part or re.search(r"\bUNIQUE\b", part):
                unique.append((column.group(1),))
            if "REFERENCES" in part:
                refs[column.group(1)] = re.search(r"REFERENCES beta\.(\w+)", part).group(1)
        for col in re.findall(r"CHECK ?\((\w+) ?~ ?'\^\[0-9a-f\]\{64\}\$'\)", part):
            hexes.append(col)
        for col, lo, hi in re.findall(r"CHECK ?\((\w+) BETWEEN (\d+) AND (\d+)\)", part):
            ranges[col] = (int(lo), int(hi))
    return dict(unique=unique, hex=hexes, ranges=ranges, refs=refs)


DDL = {"reservation": table_ddl("0021_synthetic_journal_delivery.sql", "journal_delivery_reservation"),
       "outcome": table_ddl("0021_synthetic_journal_delivery.sql", "journal_delivery_outcome"),
       "evidence": table_ddl("0023_reviewed_delivery_recovery.sql", "recovered_delivery_evidence"),
       "permit": table_ddl("0023_reviewed_delivery_recovery.sql", "recovered_delivery_permit"),
       "resolution": table_ddl("0023_reviewed_delivery_recovery.sql", "recovered_delivery_resolution"),
       "slot": table_ddl("0001_civil.sql", "slot")}


class ForeignKeyViolation(FakeSqlError):
    sqlstate = "23503"


class NoDataFound(FakeSqlError):
    sqlstate = "P0002"  # SELECT ... INTO STRICT found no row


def canonical_uuid(value):
    """uuid parameters are parsed by PostgreSQL, so case and braces never change identity or the binding text."""
    return str(UUID(str(value)))


def instant(value):
    """timestamptz equality is by instant. Naive text depends on the session TimeZone and is not modelled."""
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    assert value.tzinfo is not None, "naive timestamp text is session-TimeZone dependent and not modelled"
    return value.astimezone(timezone.utc)


def canonical_instant(value):
    """0023 recovery_receipt_binding: to_char(starts AT TIME ZONE 'UTC','YYYY-MM-DD\"T\"HH24:MI:SS.US\"Z\"')."""
    return instant(value).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


NORMAL = {"starts": instant, "operation": canonical_uuid, "epoch": canonical_uuid, "rule": canonical_uuid,
          "lease": canonical_uuid, "permit": canonical_uuid}


class RecoveryPersistence(WorkerPersistence):
    """WorkerPersistence plus the reviewed lease-expiry sweep and receipt-permit SQL contract.

    Modelled from database/personal/0004 (recording_claim), 0003/0004 (readiness), 0001 (finish, attempt trigger),
    0020 (fence_restore), 0021 (journal wrappers) and 0023 (attest/review/apply recovery receipt). Unique keys, hex
    CHECKs and BETWEEN ranges are parsed from the migration text (`DDL`). The W test classes and SourcePinTests pin the
    remaining hand-modelled guards. No database is opened; native confirmation needs a separate exact grant.
    """

    def __init__(self, profile):
        super().__init__(profile)
        self.authority_enabled = True
        self.authority_epoch = self.h.epoch
        self.fences = {}  # 0020 recovery_epoch_fence: renewed epoch -> prior epoch
        self.evidence, self.permits, self.resolutions, self.sql_log, self.order = {}, {}, {}, [], []
        self.resolution_rows = []

    def ready(self):
        """0004 recording_ready(): beta.health().enabled AND uncertain=0 (0003 health). A fenced epoch is never ready."""
        return self.authority_enabled and super().ready()

    def row_key(self, row, columns):
        return tuple(NORMAL.get(c, lambda v: v)(row[c]) if row.get(c) is not None else None for c in columns)

    def unique_conflict(self, table, row, others):
        for key in DDL[table]["unique"]:
            mine = self.row_key(row, key)
            if None not in mine and any(mine == self.row_key(o, key) for o in others if all(c in o for c in key)):
                return True
        return False

    def check(self, table, row):
        """Column CHECKs parsed from the migration: hex64 text and BETWEEN ranges."""
        for column in DDL[table]["hex"]:
            if not HEX64.fullmatch(str(row[column])):
                self.deny(CheckViolation)
        for column, (low, high) in DDL[table]["ranges"].items():
            if column in row and not low <= row[column] <= high:
                self.deny(CheckViolation)

    def close_sending(self, slot, state):
        """0001 log_closed_attempt: sending -> anything inserts attempt(token=OLD.lease, outcome=NEW.state)."""
        token = slot["lease"]
        if token in self.rows["attempt"]:
            self.deny(UniqueViolation)  # attempt.token PRIMARY KEY
        slot["state"] = state
        self.rows["attempt"][token] = dict(token=token, slot_id=slot["id"], outcome=state, chat=slot["chat"],
                                           message=slot["message"])
        slot.update(lease=None, deadline=None)

    def fence_restore(self):
        """0020 beta.fence_restore: new disabled epoch, fence row, open sends uncertain, pending cancelled,
        future occurrences disabled.

        The journal is then presented under the renewed epoch, because the reviewed Python reads the epoch
        for the SQL calls from the verified journal head."""
        renewed = str(uuid4())
        self.fences[renewed] = self.authority_epoch
        self.authority_enabled, self.authority_epoch = False, renewed
        for slot in self.rows["slot"].values():
            if slot["state"] == "sending":
                self.close_sending(slot, "uncertain")
            elif slot["state"] == "pending":
                slot["state"] = "cancelled"
        for occurrence in self.rows["occurrence"].values():
            if occurrence["enabled"] and datetime.fromisoformat(occurrence["starts"]) > self.now:
                occurrence["enabled"] = False
        journal, hold = self.h.journal, self.h.journal.hold_authority_tip

        @contextmanager
        def renewed_head(**kwargs):
            with hold(**kwargs) as head:
                yield dict(head, authority_epoch=renewed)

        journal.hold_authority_tip = renewed_head
        return renewed

    def binding(self, e):
        """0023 recovery_receipt_binding: concat_ws('|', ..., canonical UTC microsecond starts, ...)."""
        text = "|".join(str(v) for v in (canonical_uuid(e["operation"]), canonical_uuid(e["epoch"]),
                                         canonical_uuid(e["rule"]), canonical_instant(e["starts"]), e["minutes"],
                                         e["journal_tip"], e["outcome_sha256"], e["receipt_sha256"], e["chat"],
                                         e["message"]))
        return sha256(("recovery-receipt-v1|" + text).encode()).hexdigest()

    def deny(self, error=ExpiryFakeSqlError):
        raise error

    def fenced_disabled(self, epoch):
        """EXISTS(authority JOIN recovery_epoch_fence USING(epoch) WHERE a.epoch=ep AND NOT a.enabled)."""
        return epoch == self.authority_epoch and epoch in self.fences and not self.authority_enabled

    def execute(self, role, sql, params):
        for name in ("journal_test_claim", "journal_test_finish", "attest_recovery_receipt",
                     "review_recovery_receipt", "apply_recovery_receipt"):
            if name in sql:
                self.sql_log.append(name)
        if "beta.journal_test_claim" in sql:
            # 0004 recording_claim order: recording_ready(), advisory lock, sweep, RETURN if swept or sending, claim.
            self.order.append("ready")
            if not self.ready():
                raise FakeSqlError  # 'recording requires inspection'
            self.order.append("sweep")
            swept = False
            for slot in self.rows["slot"].values():
                if slot["state"] == "sending" and datetime.fromisoformat(slot["deadline"]) <= self.now:
                    self.close_sending(slot, "uncertain")
                    swept = True
            if swept:
                return cursor()  # no error and no claim on the sweeping call; the next call is fenced
            self.order.append("claim")
        elif "beta.journal_test_reserve" in sql:
            return self.reserve(role, params)
        elif "beta.journal_test_attest_outcome" in sql:
            return self.attest_outcome(role, params)
        elif "beta.journal_test_finish" in sql:
            return self.finish(role, params)
        elif "beta.journal_test_quarantine" in sql:
            return self.quarantine(role, params)
        elif "beta.attest_recovery_receipt" in sql:
            return self.attest(role, params)
        elif "beta.review_recovery_receipt" in sql:
            return self.review(role, params)
        elif "beta.apply_recovery_receipt" in sql:
            return self.apply(role, params)
        return super().execute(role, sql, params)

    def slot_at(self, rule, starts, minutes):
        return next((s for s in self.rows["slot"].values() if self.rule(s["occurrence"]) == canonical_uuid(rule)
                     and s["minutes"] == minutes and instant(s["starts"]) == instant(starts)), None)

    def reserve(self, role, params):
        """0021 journal_test_reserve: false unless the exact live lease; then CHECKs; ON CONFLICT DO NOTHING on every key."""
        assert role == "attestor"
        operation, epoch, rule, starts, minutes, lease, attempt, digest = params
        slot = self.slot_at(rule, starts, minutes)
        live = (slot is not None and self.authority_enabled and canonical_uuid(epoch) == self.authority_epoch
                and (slot["lease"], slot["attempts"], slot["state"]) == (canonical_uuid(lease), attempt, "sending")
                and datetime.fromisoformat(slot["deadline"]) > self.now)
        if not live:
            return cursor((False,))
        row = dict(operation=operation, epoch=epoch, rule=rule, starts=starts, minutes=minutes, lease=lease,
                   attempt=attempt, intent_sha256=digest)
        self.check("reservation", row)  # CHECKs run before the conflict arbitration
        if self.unique_conflict("reservation", row, self.rows[worker.RESERVATION].values()):
            return cursor((False,))
        self.rows[worker.RESERVATION][canonical_uuid(operation)] = dict(
            row, operation=canonical_uuid(operation), epoch=canonical_uuid(epoch), rule=canonical_uuid(rule),
            lease=canonical_uuid(lease))
        return cursor((True,))

    def attest_outcome(self, role, params):
        """0021 journal_test_attest_outcome: enabled authority at the reservation epoch, CHECKs, FK, idempotent insert."""
        assert role == "attestor"
        operation, epoch, verdict, receipt, chat, message = params
        operation, epoch = canonical_uuid(operation), canonical_uuid(epoch)
        reservation = self.rows[worker.RESERVATION].get(operation)
        if not (reservation and self.authority_enabled and reservation["epoch"] == epoch == self.authority_epoch):
            self.deny()  # 'exact journal delivery reservation required'
        row = dict(operation=operation, outcome=verdict, receipt_sha256=receipt, chat=chat, message=message)
        self.check("outcome", row)
        sent = verdict == "sent" and chat is not None and message is not None and message > 0
        unsent = verdict in ("rejected", "uncertain") and chat is None and message is None
        if verdict not in ("sent", "rejected", "uncertain") or not (sent or unsent):
            self.deny(CheckViolation)
        if operation not in self.rows[worker.OUTCOME]:  # ON CONFLICT DO NOTHING (operation PRIMARY KEY)
            if chat is not None and chat != self.h.owner:
                self.deny(ForeignKeyViolation)  # chat REFERENCES authority(recipient)
            self.rows[worker.OUTCOME][operation] = row
        if self.rows[worker.OUTCOME][operation] != row:
            raise FakeSqlError  # 'conflicting durable delivery outcome', no ERRCODE: P0001
        return cursor((None,))

    def finish(self, role, params):
        """0021 journal_test_finish -> 0001 finish."""
        assert role == "worker"
        (operation,) = params
        operation = canonical_uuid(operation)
        reservation, outcome = self.rows[worker.RESERVATION].get(operation), self.rows[worker.OUTCOME].get(operation)
        slot = (self.slot_at(reservation["rule"], reservation["starts"], reservation["minutes"])
                if reservation and outcome else None)
        if not (slot and self.authority_enabled and reservation["epoch"] == self.authority_epoch
                and slot["attempts"] == reservation["attempt"] and slot["lease"] == reservation["lease"]):
            self.deny(NoDataFound)  # SELECT ... INTO STRICT, a.enabled, s.lease=r.lease
        if slot["state"] != "sending" or not self.now < datetime.fromisoformat(slot["deadline"]):
            return cursor((False,))  # 0001:207 UPDATE ... AND state='sending' AND deadline>clock_timestamp()
        verdict, retry = outcome["outcome"], None
        if verdict == "rejected":  # not_accepted
            state = "dead" if slot["attempts"] >= 5 else "pending"
            # 0001:206 computes retry_after for every not_accepted result, also when the slot becomes dead.
            # 0001:206 computes retry_after for every not_accepted result, also when the slot becomes dead.
            retry = (self.now + timedelta(seconds=30 * (1 << (slot["attempts"] - 1)))).isoformat()
        else:
            state = verdict
        paired = dict(chat=outcome["chat"], message=outcome["message"])
        if self.unique_conflict("slot", paired, [s for s in self.rows["slot"].values() if s is not slot]):
            self.deny(UniqueViolation)
        slot.update(retry_after=retry, **paired)
        self.close_sending(slot, state)
        return cursor((True,))

    def quarantine(self, role, params):
        """0021 journal_test_quarantine: exact live lease, EXISTS(authority WHERE epoch=ep) (enabled or not)."""
        assert role == "worker"
        epoch, lease = (canonical_uuid(v) for v in params)
        found = False
        for slot in self.rows["slot"].values():
            if slot["state"] == "sending" and slot["lease"] == lease and epoch == self.authority_epoch:
                self.close_sending(slot, "uncertain")
                found = True
        return cursor((found,))

    def attest(self, role, params):
        op, epoch, rule, starts, minutes, tip, outcome_sha, receipt_sha, chat, message = params
        op, epoch, rule = canonical_uuid(op), canonical_uuid(epoch), canonical_uuid(rule)
        if role != "attestor" or not self.fenced_disabled(epoch) or chat != self.h.owner:
            self.deny()
        row = dict(operation=op, epoch=epoch, rule=rule, starts=instant(starts), minutes=minutes, journal_tip=tip,
                   outcome_sha256=outcome_sha, receipt_sha256=receipt_sha, chat=chat, message=message)
        self.check("evidence", row)
        if message <= 0:
            self.deny(CheckViolation)
        if op not in self.evidence:  # INSERT ... ON CONFLICT(operation) DO NOTHING; other keys still raise
            if self.unique_conflict("evidence", row, self.evidence.values()):
                self.deny(UniqueViolation)
            self.evidence[op] = row
        if self.evidence[op] != row:
            self.deny()  # 'conflicting recovered delivery evidence'
        return cursor((self.binding(row),))

    def review(self, role, params):
        permit, op, epoch, binding, review, expires = params
        permit, op, epoch = canonical_uuid(permit), canonical_uuid(op), canonical_uuid(epoch)
        e = self.evidence.get(op)
        if (role != "operator" or e is None or self.authority_enabled or epoch != self.authority_epoch
                or e["epoch"] != epoch or not self.now < expires <= self.now + timedelta(hours=1)
                or self.binding(e) != binding or op in self.resolutions):
            self.deny()
        row = dict(permit=permit, operation=op, review_sha256=review, binding_sha256=binding, expires=expires)
        self.check("permit", row)
        if self.unique_conflict("permit", row, self.permits.values()):
            self.deny(UniqueViolation)  # permit PK and review_sha256 UNIQUE
        self.permits[permit] = row
        return cursor((None,))

    def apply(self, role, params):
        permit, op, epoch, rule, starts, minutes, tip, receipt_sha = params
        permit, op, epoch, rule = canonical_uuid(permit), canonical_uuid(op), canonical_uuid(epoch), canonical_uuid(rule)
        p, e = self.permits.get(permit), self.evidence.get(op)
        if (role != "operator" or p is None or e is None or p["operation"] != op or self.authority_enabled
                or epoch != self.authority_epoch or e["epoch"] != epoch
                or (e["rule"], e["starts"], e["minutes"], e["journal_tip"], e["receipt_sha256"])
                != (rule, instant(starts), minutes, tip, receipt_sha)
                or self.binding(e) != p["binding_sha256"] or p["expires"] <= self.now or op in self.resolutions):
            self.deny()
        slot = self.slot_at(rule, starts, minutes)
        if slot is None or slot["state"] not in ("cancelled", "uncertain"):
            self.deny()
        resolution = dict(permit=permit, operation=op, slot=slot["id"])
        paired = dict(chat=e["chat"], message=e["message"])
        if (self.unique_conflict("resolution", resolution, self.resolution_rows) or self.unique_conflict(
                "slot", paired, [s for s in self.rows["slot"].values() if s is not slot])):
            self.deny(UniqueViolation)  # resolution permit/operation/slot UNIQUE, slot UNIQUE(chat,message)
        self.resolution_rows.append(resolution)
        self.resolutions[op] = slot["id"]
        slot.update(state="sent", lease=None, deadline=None, **paired)  # uncertain/cancelled -> sent: no attempt row
        return cursor((True,))


class ExpiredLeaseRecoveryTests(unittest.TestCase):
    """Offline recovery-readiness contract for a lease that expires after durable sent evidence."""

    def model(self, profile=env.WORKER_MODE):
        model = RecoveryPersistence(profile)
        self.addCleanup(model.h.close)
        return model

    def expired_interruption(self, model):
        """Interrupt before SQL finish, then let the two-minute lease run out. Returns the captured evidence."""
        suite, seen = model.suite, {}
        authenticate = suite.authenticate_sent

        def capture(reservation, message):
            result = authenticate(reservation, message)
            seen.update(reservation=reservation, message=message, claim=result[0], evidence=result[1])
            return result

        suite.authenticate_sent = capture
        suite.missed()
        suite.delivery()
        no_send = suite.no_send

        def expire(step, **window):
            no_send(step, **window)
            model.now = datetime.fromisoformat(model.rows["slot"][8]["deadline"])

        with patch.object(suite, "no_send", expire), self.assertRaisesRegex(AssertionError, "expired"):
            suite.interruption()
        self.assertEqual(model.rows["slot"][8]["state"], "sending")
        return seen

    def swept_and_fenced(self, model, calls=None):
        """Restart; the sweeping claim returns no work and no error, every later claim is refused (0004 order)."""
        model.restart()
        calls = [] if calls is None else calls
        model.suite.tick(lambda *args: calls.append(args))
        self.assertEqual(model.rows["slot"][8]["state"], "uncertain")
        self.assertEqual(calls, [])
        with self.assertRaises(FakeSqlError) as caught:
            model.suite.tick(lambda *args: calls.append(args))
        self.assertEqual((caught.exception.sqlstate, calls), ("P0001", []))

    def reviewed(self, model):
        h = model.h
        delivery = JournalDelivery(h.journal, PostgresJournalDelivery(h.attestor, h.worker),
                                   lambda *_: self.fail("recovery must never call the transport"), h.receipts)
        return delivery, ReviewedPostgresReceipt(h.journal, h.attestor, h.operator)

    def test_expiry_becomes_uncertain_on_next_claim_and_is_never_replayed(self):
        model = self.model()
        seen = self.expired_interruption(model)
        sends, tip = len(model.suite.reminders.calls), model.suite.journal_heads()[0]
        reservations = deepcopy(model.rows[worker.RESERVATION])
        calls = []
        self.swept_and_fenced(model, calls)
        slot = model.rows["slot"][8]
        self.assertEqual((slot["state"], slot["lease"], slot["deadline"], slot["attempts"]), ("uncertain", None, None, 1))
        self.assertFalse(model.ready())
        with self.assertRaises(FakeSqlError):  # still fenced on every later tick
            model.suite.tick(lambda *args: calls.append(args))
        self.assertEqual(calls, [])
        self.assertEqual(len(model.suite.reminders.calls), sends)
        self.assertEqual(model.rows[worker.RESERVATION], reservations)
        self.assertEqual(model.suite.journal_heads()[0], tip)
        self.assertIn(seen["reservation"]["operation"], model.rows[worker.OUTCOME])

    def test_harness_style_finish_after_expiry_fails_closed(self):
        model = self.model()
        seen = self.expired_interruption(model)
        self.swept_and_fenced(model)
        operation, delivery = seen["reservation"]["operation"], self.reviewed(model)[0]
        with self.assertRaises(FakeSqlError):
            delivery.store.finish(seen["claim"], operation, "sent", evidence_digest(seen["evidence"]), seen["evidence"])
        self.assertEqual(model.rows["slot"][8]["state"], "uncertain")
        # the earlier WORKER-DUE attempt plus the sweep's own 'uncertain' row (0001 log_closed_attempt on sending->uncertain)
        self.assertEqual(sorted(a["outcome"] for a in model.rows["attempt"].values()), ["sent", "uncertain"])

    def test_live_authority_refuses_receipt_attestation_so_recovery_is_not_autonomous(self):
        model = self.model()
        seen = self.expired_interruption(model)
        self.swept_and_fenced(model)
        delivery, receipt = self.reviewed(model)
        with self.assertRaises(FakeSqlError):  # product requires a disabled, fenced recovery epoch
            receipt.attest(delivery, seen["reservation"]["operation"], seen["evidence"])
        self.assertEqual(model.evidence, {})
        self.assertEqual(model.rows["slot"][8]["state"], "uncertain")
        with self.assertRaises(InvalidTransition):  # the Python store has no direct reconciliation either
            delivery.store.reconcile_sent(seen["claim"].identity, seen["reservation"]["operation"], seen["evidence"])

    def settle(self, model, seen, *, permit=None):
        model.fence_restore()
        delivery, receipt = self.reviewed(model)
        operation, evidence = seen["reservation"]["operation"], seen["evidence"]
        binding = receipt.attest(delivery, operation, evidence)
        permit = permit or str(uuid4())
        receipt.review(permit, operation, binding, "9" * 64, model.now + timedelta(minutes=30))
        return delivery, receipt, operation, evidence, binding, permit

    def test_reviewed_receipt_permit_settles_exact_slot_without_resend_and_is_idempotent(self):
        model = self.model()
        seen = self.expired_interruption(model)
        self.swept_and_fenced(model)
        sends, tip = len(model.suite.reminders.calls), model.suite.journal_heads()[0]
        delivery, receipt, operation, evidence, binding, permit = self.settle(model, seen)
        others = deepcopy(model.rows["slot"])  # after the 0020 fence cancelled the pending slots
        self.assertIs(receipt.consume(permit, delivery, operation, evidence), True)
        slot = model.rows["slot"][8]
        self.assertEqual((slot["state"], slot["chat"], slot["message"]), ("sent", model.h.owner, seen["message"]))
        self.assertEqual(model.rows["slot"][8]["lease"], None)
        for ident, before in others.items():  # no other slot changes
            if ident != 8:
                self.assertEqual(model.rows["slot"][ident], before)
        self.assertEqual(len(model.suite.reminders.calls), sends)
        self.assertEqual(model.suite.journal_heads()[0], tip)  # recovery appends no journal record
        self.assertEqual(model.suite.saved_receipts[operation], evidence)
        model.suite.check_receipt_inventory()
        # Repeats: attestation is idempotent, but a consumed permit and a second review are refused.
        self.assertEqual(receipt.attest(delivery, operation, evidence), binding)
        with self.assertRaises(FakeSqlError):
            receipt.consume(permit, delivery, operation, evidence)
        with self.assertRaises(FakeSqlError):
            receipt.review(str(uuid4()), operation, binding, "9" * 64, model.now + timedelta(minutes=30))
        self.assertEqual(model.rows["slot"][8], slot)
        self.assertEqual(model.resolutions, {operation: 8})

    def test_recovery_refuses_tampered_foreign_or_unknown_evidence_before_any_sql(self):
        model = self.model()
        seen = self.expired_interruption(model)
        self.swept_and_fenced(model)
        model.fence_restore()
        delivery, receipt = self.reviewed(model)
        operation, evidence = seen["reservation"]["operation"], seen["evidence"]
        other = self.model()
        other_seen = self.expired_interruption(other)
        foreign, foreign_operation = other_seen["evidence"], other_seen["reservation"]["operation"]
        tampered = replace(evidence, payload=evidence.payload + b" ")
        cases = (("tampered payload", operation, tampered), ("evidence of another cluster", operation, foreign),
                 ("another cluster's operation", foreign_operation, foreign),
                 ("unknown operation", str(uuid4()), evidence))
        for label, op, ev in cases:
            with self.subTest(label), self.assertRaises(Exception) as caught:
                receipt.attest(delivery, op, ev)
            self.assertNotIsInstance(caught.exception, FakeSqlError)
        # A verifier bound to a different journal is refused, as is a shared attestor and operator connection.
        wrong_journal = JournalDelivery(other.h.journal, PostgresJournalDelivery(other.h.attestor, other.h.worker),
                                        lambda *_: None, other.h.receipts)
        with self.assertRaisesRegex(InvalidTransition, "different journal"):
            receipt.attest(wrong_journal, operation, evidence)
        with self.assertRaises(ValueError):
            ReviewedPostgresReceipt(model.h.journal, model.h.attestor, model.h.attestor)
        self.assertEqual(model.sql_log.count("attest_recovery_receipt"), 0)
        self.assertEqual((model.evidence, model.permits, model.rows["slot"][8]["state"]), ({}, {}, "uncertain"))
        self.assertEqual(len(model.suite.reminders.calls), 2)

    def test_permit_for_another_operation_expired_unreviewed_or_overlong_is_refused(self):
        model = self.model()
        seen = self.expired_interruption(model)
        self.swept_and_fenced(model)
        delivery, receipt, operation, evidence, binding, permit = self.settle(model, seen)
        with self.assertRaises(FakeSqlError):  # unreviewed permit
            receipt.consume(str(uuid4()), delivery, operation, evidence)
        with self.assertRaises(FakeSqlError):  # review window may not exceed one hour
            receipt.review(str(uuid4()), operation, binding, "9" * 64, model.now + timedelta(hours=1, seconds=1))
        with self.assertRaises(FakeSqlError):  # wrong binding
            receipt.review(str(uuid4()), operation, "0" * 64, "9" * 64, model.now + timedelta(minutes=5))
        model.now += timedelta(minutes=31)
        with self.assertRaises(FakeSqlError):  # permit expired before apply
            receipt.consume(permit, delivery, operation, evidence)
        self.assertEqual(model.rows["slot"][8]["state"], "uncertain")
        self.assertEqual(model.resolutions, {})
        # Quarantine decision: no consumed permit means the slot stays uncertain, never pending or replayed.
        self.assertFalse(model.ready())
        self.assertEqual(len(model.suite.reminders.calls), 2)

    def test_uncertain_attempt_without_sent_outcome_is_quarantined_not_reconcilable(self):
        for profile, case in ((env.WORKER_PRE_SEND_MODE, "pre_send"), (env.WORKER_UNKNOWN_MODE, "unknown_outcome")):
            with self.subTest(profile=profile):
                model = self.model(profile)
                model.suite.missed()
                proof = getattr(model.suite, case)()
                model.fence_restore()
                delivery, receipt = self.reviewed(model)
                sends = len(model.suite.reminders.calls)
                for evidence in (None, DeliveryEvidence("sent", b'{"chat":1,"message":1}', "0" * 64)):
                    with self.assertRaisesRegex(InvalidTransition, "No independently reconcilable sent outcome"):
                        receipt.attest(delivery, proof["operation"], evidence)
                self.assertEqual((model.sql_log.count("attest_recovery_receipt"), model.rows["slot"][9]["state"]),
                                 (0, "uncertain"))
                self.assertEqual(len(model.suite.reminders.calls), sends)

    # ---- WORKER-RECOVERY-OFFLINE-02: model-fidelity regressions (W-01..W-03) --------------------------------

    def quarantined(self, model, sends):
        """Quarantine and no-resend invariants that every refused recovery step must preserve."""
        self.assertEqual(model.rows["slot"][8]["state"], "uncertain")
        self.assertEqual(model.resolutions, {})
        self.assertEqual(len(model.suite.reminders.calls), sends)
        self.assertFalse(model.ready())

    def call(self, model, role, name, params):
        return model.execute(role, f"SELECT beta.{name}", params)

    def test_w01_sweeping_claim_checks_readiness_then_sweeps_and_returns_no_work(self):
        model = self.model()
        self.expired_interruption(model)
        model.restart()
        model.order.clear()
        model.suite.tick(lambda *args: self.fail("the sweeping claim must not send"))  # no error (0004:33 RETURN)
        self.assertEqual(model.order, ["ready", "sweep"])  # 0004:28 ready check precedes the 0004:30 sweep
        self.assertEqual(model.rows["slot"][8]["state"], "uncertain")
        with self.assertRaises(FakeSqlError) as caught:
            model.suite.tick(lambda *args: self.fail("fenced"))
        self.assertEqual((caught.exception.sqlstate, model.order), ("P0001", ["ready", "sweep", "ready"]))
        self.assertEqual(len(model.suite.reminders.calls), 2)

    def test_w02_attestation_needs_a_renewed_fenced_epoch_not_merely_a_disabled_authority(self):
        model = self.model()
        seen = self.expired_interruption(model)
        self.swept_and_fenced(model)
        sends, reservation_epoch = len(model.suite.reminders.calls), model.h.epoch
        model.authority_enabled = False  # disabled, but no recovery_epoch_fence row (0020:34) exists
        delivery, receipt = self.reviewed(model)
        with self.assertRaises(FakeSqlError):
            receipt.attest(delivery, seen["reservation"]["operation"], seen["evidence"])
        self.assertEqual((model.evidence, model.fences), ({}, {}))
        renewed = model.fence_restore()
        self.assertNotEqual(renewed, reservation_epoch)
        self.assertEqual(model.fences, {renewed: reservation_epoch})
        binding = receipt.attest(delivery, seen["reservation"]["operation"], seen["evidence"])
        self.assertEqual(model.evidence[seen["reservation"]["operation"]]["epoch"], renewed)
        self.assertNotEqual(model.rows[worker.RESERVATION][seen["reservation"]["operation"]]["epoch"], renewed)
        stale = (str(uuid4()), seen["reservation"]["operation"], reservation_epoch, binding, "9" * 64,
                 model.now + timedelta(minutes=5))
        with self.assertRaises(FakeSqlError):  # review under the superseded reservation epoch (0023:75)
            self.call(model, "operator", "review_recovery_receipt(...)", stale)
        self.assertEqual(model.permits, {})
        self.quarantined(model, sends)

    def test_w02_fence_restore_quarantines_an_open_send_and_cancels_pending_with_no_resend(self):
        model = self.model()
        self.expired_interruption(model)  # slot 8 is still 'sending' with an expired lease, slots 3 and 6 pending
        sends = len(model.suite.reminders.calls)
        model.fence_restore()  # 0020:37-38: sending -> uncertain, pending -> cancelled
        slots = model.rows["slot"]
        self.assertEqual((slots[8]["state"], slots[8]["lease"], slots[3]["state"], slots[6]["state"]),
                         ("uncertain", None, "cancelled", "cancelled"))
        model.restart()
        with self.assertRaises(FakeSqlError):
            model.suite.tick(lambda *args: self.fail("no send"))
        self.quarantined(model, sends)

    def test_w03_binding_and_instant_equality_use_utc_microsecond_canonical_timestamps(self):
        model = self.model()
        seen = self.expired_interruption(model)
        self.swept_and_fenced(model)
        epoch = model.fence_restore()
        rule, tip, outcome, receipt = str(uuid4()), "1" * 64, "2" * 64, "3" * 64
        for text in ("2026-12-13T11:37:00.250000+05:30", "2026-12-13T06:07:00.250000+00:00",
                     datetime(2026, 12, 13, 6, 7, 0, 250000, tzinfo=timezone.utc)):
            op = str(uuid4())
            got = self.call(model, "attestor", "attest_recovery_receipt(...)",
                            (op, epoch, rule, text, 0, tip, outcome, receipt, model.h.owner, 77)).fetchone()[0]
            literal = f"recovery-receipt-v1|{op}|{epoch}|{rule}|2026-12-13T06:07:00.250000Z|0|{tip}|{outcome}|{receipt}|{model.h.owner}|77"
            self.assertEqual(got, sha256(literal.encode()).hexdigest())
            del model.evidence[op]  # same instant, so a second row would trip UNIQUE(rule,starts,minutes)
        whole = self.call(model, "attestor", "attest_recovery_receipt(...)",
                          (str(uuid4()), epoch, str(uuid4()), "2026-12-13T11:37:00+05:30", 5, tip, "4" * 64, receipt,
                           model.h.owner, 78)).fetchone()[0]
        self.assertEqual(len(whole), 64)
        # apply matches the slot and evidence by instant, so an IST rendering of the same instant is accepted
        delivery, rec, operation, evidence, binding, permit = self.settle_fenced(model, seen)
        shifted = datetime.fromisoformat(seen["claim"].identity[1]).astimezone(IST).isoformat()
        self.assertNotEqual(shifted, seen["claim"].identity[1])
        applied = self.call(model, "operator", "apply_recovery_receipt(...)",
                            (permit, operation, model.authority_epoch, seen["claim"].identity[0], shifted,
                             seen["claim"].identity[2], model.suite.journal_heads()[0]["record_digest"],
                             evidence_digest(evidence)))
        self.assertEqual(applied.fetchone(), (True,))
        self.assertEqual(model.rows["slot"][8]["state"], "sent")

    def settle_fenced(self, model, seen):
        """Fence, then attest and review through the reviewed Python."""
        return self.settle(model, seen)

    def test_w03_unique_keys_refuse_duplicate_slot_outcome_review_permit_and_message(self):
        model = self.model()
        seen = self.expired_interruption(model)
        self.swept_and_fenced(model)
        sends = len(model.suite.reminders.calls)
        delivery, receipt, operation, evidence, binding, permit = self.settle(model, seen)
        epoch, owner = model.authority_epoch, model.h.owner
        rule, start, minutes = seen["claim"].identity
        other_zone = datetime.fromisoformat(start).astimezone(IST).isoformat()
        attest = lambda op, outcome, rule_=rule, starts=start, msg=900: self.call(
            model, "attestor", "attest_recovery_receipt(...)",
            (op, epoch, rule_, starts, minutes, "1" * 64, outcome, "3" * 64, owner, msg))
        with self.assertRaises(UniqueViolation):  # evidence UNIQUE(rule,starts,minutes), by instant (0023:19)
            attest(str(uuid4()), "5" * 64, starts=other_zone)
        with self.assertRaises(UniqueViolation):  # evidence outcome_sha256 UNIQUE (0023:15)
            attest(str(uuid4()), model.evidence[operation]["outcome_sha256"], rule_=str(uuid4()))
        self.assertEqual(len(model.evidence), 1)
        e = model.evidence[operation]
        again = self.call(model, "attestor", "attest_recovery_receipt(...)",  # idempotent, even re-expressed in IST
                          (operation, e["epoch"], e["rule"], other_zone, e["minutes"], e["journal_tip"], e["outcome_sha256"],
                           e["receipt_sha256"], e["chat"], e["message"]))
        with self.assertRaises(FakeSqlError):  # same operation with different content is a conflict, not a key error
            attest(operation, "6" * 64)
        self.assertEqual(again.fetchone()[0], binding)
        permit_args = lambda p, review: (p, operation, epoch, binding, review, model.now + timedelta(minutes=5))
        with self.assertRaises(UniqueViolation):  # review_sha256 UNIQUE (0023:24)
            self.call(model, "operator", "review_recovery_receipt(...)", permit_args(str(uuid4()), "9" * 64))
        with self.assertRaises(UniqueViolation):  # permit PRIMARY KEY
            self.call(model, "operator", "review_recovery_receipt(...)", permit_args(permit, "8" * 64))
        self.assertEqual(len(model.permits), 1)
        # slot UNIQUE(chat,message) (0001:54): the receipt message already belongs to another slot
        model.rows["slot"][2]["message"] = evidence_message = model.evidence[operation]["message"]
        with self.assertRaises(UniqueViolation):
            receipt.consume(permit, delivery, operation, evidence)
        model.rows["slot"][2]["message"] = evidence_message + 1000
        self.quarantined(model, sends)
        self.assertIs(receipt.consume(permit, delivery, operation, evidence), True)  # nothing was consumed by refusals
        self.assertEqual(model.resolutions, {operation: 8})

    def test_w03_check_constraints_refuse_malformed_evidence(self):
        model = self.model()
        seen = self.expired_interruption(model)
        self.swept_and_fenced(model)
        epoch = model.fence_restore()
        base = [str(uuid4()), epoch, str(uuid4()), "2026-12-13T06:00:00+00:00", 0, "1" * 64, "2" * 64, "3" * 64,
                model.h.owner, 5]
        for index, bad in ((5, "XYZ"), (6, "A" * 64), (7, "3" * 63), (4, 10081), (9, 0)):
            params = list(base)
            params[index] = bad
            with self.subTest(index=index), self.assertRaises(CheckViolation):
                self.call(model, "attestor", "attest_recovery_receipt(...)", tuple(params))
        self.assertEqual(model.evidence, {})
        self.quarantined(model, len(model.suite.reminders.calls))

    def test_w03_reservation_unique_keys_and_live_lease_requirement(self):
        model = self.model()
        seen = self.expired_interruption(model)
        rule, start, minutes = seen["claim"].identity
        reservation = model.rows[worker.RESERVATION][seen["reservation"]["operation"]]
        model.now -= timedelta(seconds=1)  # lease is live again for the reserve call only
        epoch, lease, attempt = reservation["epoch"], reservation["lease"], reservation["attempt"]

        def reserve(op, lease_=lease, digest=None, starts=start):
            return self.call(model, "attestor", "journal_test_reserve(...)",
                             (op, epoch, rule, starts, minutes, lease_, attempt,
                              digest or sha256(op.encode()).hexdigest())).fetchone()[0]

        before = deepcopy(model.rows[worker.RESERVATION])
        self.assertFalse(reserve(seen["reservation"]["operation"]))  # ON CONFLICT DO NOTHING: FOUND is false
        self.assertFalse(reserve(str(uuid4())))  # UNIQUE(lease) and UNIQUE(rule,starts,minutes,attempt) (0021:11,18)
        self.assertFalse(reserve(str(uuid4()), starts=datetime.fromisoformat(start).astimezone(IST).isoformat()))
        self.assertFalse(reserve(str(uuid4()), digest=reservation["intent_sha256"]))  # UNIQUE(intent_sha256)
        self.assertEqual(model.rows[worker.RESERVATION], before)
        model.now += timedelta(seconds=1)  # the same lease at its deadline is no longer reservable (0021:64)
        self.assertFalse(reserve(str(uuid4()), lease_=str(uuid4())))

    # ---- WORKER-RECOVERY-OFFLINE-03: counterexamples re-derived from the migration SQL text -------------------------

    def claimed(self, model):
        """Claim slot 2 through the 0004/0021 claim path as the worker. Returns (claim row, operation)."""
        model.now = model.first
        row = self.call(model, "worker", "journal_test_claim()", ()).fetchone()
        self.assertIsNotNone(row)
        return row

    def reserved(self, model, row, digest=None):
        epoch, rule, starts, minutes, lease, attempt = row
        operation = str(uuid4())
        self.assertEqual(self.call(model, "attestor", "journal_test_reserve(...)",
                                   (operation, epoch, rule, starts, minutes, lease, attempt,
                                    digest or sha256(operation.encode()).hexdigest())).fetchone(), (True,))
        return operation

    def attest_outcome(self, model, row, operation, verdict, chat, message, *, epoch=None, receipt="a" * 64):
        return self.call(model, "attestor", "journal_test_attest_outcome(...)",
                         (operation, epoch or row[0], verdict, receipt, chat, message))

    def test_w02_claim_after_fence_is_refused_even_when_no_slot_is_uncertain(self):
        # 0004:28 recording_ready() -> beta.health().enabled; 0020:36 fence_restore sets enabled=false.
        model = self.model()
        model.fence_restore()
        self.assertFalse(any(s["state"] == "uncertain" for s in model.rows["slot"].values()))
        for _ in range(2):
            with self.assertRaises(FakeSqlError) as caught:
                self.call(model, "worker", "journal_test_claim()", ())
            self.assertEqual(caught.exception.sqlstate, "P0001")
        self.assertFalse(model.ready())
        self.assertEqual(model.rows["attempt"].keys() & {s["lease"] for s in model.rows["slot"].values()}, set())

    def test_w02_fence_disables_future_occurrences_and_logs_the_closed_attempt(self):
        # 0020:40 occurrence.enabled=false for future starts; 0001:191-198 log_closed_attempt fires on sending->uncertain.
        model = self.model()
        row = self.claimed(model)
        lease = row[4]
        future = {i for i, o in model.rows["occurrence"].items() if datetime.fromisoformat(o["starts"]) > model.now}
        self.assertTrue(future)
        model.fence_restore()
        self.assertTrue(all(not model.rows["occurrence"][i]["enabled"] for i in future))
        self.assertEqual(model.rows["attempt"][lease]["outcome"], "uncertain")
        self.assertEqual((model.rows["attempt"][lease]["chat"], model.rows["attempt"][lease]["message"]), (None, None))

    def test_w01_w02_expiry_sweep_logs_one_uncertain_attempt_for_the_expired_lease(self):
        # 0001:191-198 trigger WHEN OLD.state='sending' AND NEW.state<>'sending' inserts attempt(token=OLD.lease).
        model = self.model()
        seen = self.expired_interruption(model)
        lease, before = model.rows[worker.RESERVATION][seen["reservation"]["operation"]]["lease"], len(model.rows["attempt"])
        self.assertNotIn(lease, model.rows["attempt"])
        model.restart()
        model.suite.tick(lambda *args: self.fail("the sweeping claim must not send"))
        self.assertEqual(len(model.rows["attempt"]), before + 1)
        self.assertEqual((model.rows["attempt"][lease]["slot_id"], model.rows["attempt"][lease]["outcome"]), (8, "uncertain"))
        with self.assertRaises(FakeSqlError):
            model.suite.tick(lambda *args: self.fail("fenced"))
        self.assertEqual(len(model.rows["attempt"]), before + 1)

    def test_w02_outcome_attestation_requires_the_enabled_reservation_epoch(self):
        # 0021:77-80 requires reservation JOIN authority ON a.epoch=r.epoch WHERE a.enabled; after 0020 neither holds.
        model = self.model()
        row = self.claimed(model)
        operation = self.reserved(model, row)
        self.attest_outcome(model, row, operation, "sent", model.h.owner, 41)
        outcomes = deepcopy(model.rows[worker.OUTCOME])
        with self.assertRaises(FakeSqlError) as unknown:  # no reservation row at all
            self.attest_outcome(model, row, str(uuid4()), "uncertain", None, None)
        self.assertEqual(unknown.exception.sqlstate, "42501")
        with self.assertRaises(FakeSqlError) as wrong:  # live authority, other epoch
            self.attest_outcome(model, row, operation, "sent", model.h.owner, 41, epoch=str(uuid4()))
        self.assertEqual(wrong.exception.sqlstate, "42501")
        renewed = model.fence_restore()
        for epoch in (row[0], renewed):  # reservation epoch is superseded; renewed epoch has no reservation and is disabled
            with self.assertRaises(FakeSqlError) as fenced:
                self.attest_outcome(model, row, operation, "sent", model.h.owner, 41, epoch=epoch)
            self.assertEqual(fenced.exception.sqlstate, "42501")
        self.assertEqual(model.rows[worker.OUTCOME], outcomes)

    def test_w03_outcome_checks_foreign_key_and_conflict_are_sql_errors_not_python_asserts(self):
        # 0021:20-30: outcome IN (sent,rejected,uncertain); receipt hex64; chat REFERENCES authority(recipient);
        # sent <=> chat and message>0; ON CONFLICT DO NOTHING then 'conflicting durable delivery outcome' (P0001).
        model = self.model()
        row = self.claimed(model)
        operation, owner = self.reserved(model, row), model.h.owner
        for label, args, error in (("unknown verdict", ("accepted", None, None), CheckViolation),
                                   ("sent without message", ("sent", owner, None), CheckViolation),
                                   ("sent with zero message", ("sent", owner, 0), CheckViolation),
                                   ("sent without chat", ("sent", None, 5), CheckViolation),
                                   ("rejected with a chat", ("rejected", owner, 5), CheckViolation),
                                   ("uncertain with a message", ("uncertain", None, 5), CheckViolation),
                                   ("bad receipt digest", ("sent", owner, 5, "XYZ"), CheckViolation)):
            with self.subTest(label), self.assertRaises(error):
                self.attest_outcome(model, row, operation, *args[:3], **({"receipt": args[3]} if len(args) > 3 else {}))
        with self.assertRaises(FakeSqlError) as foreign:  # chat REFERENCES authority(recipient)
            self.attest_outcome(model, row, operation, "sent", owner + 1, 5)
        self.assertEqual(foreign.exception.sqlstate, "23503")
        self.assertEqual(model.rows[worker.OUTCOME], {})
        self.attest_outcome(model, row, operation, "sent", owner, 5)
        self.attest_outcome(model, row, operation, "sent", owner, 5)  # identical retry is idempotent
        with self.assertRaises(FakeSqlError) as conflict:
            self.attest_outcome(model, row, operation, "uncertain", None, None)
        self.assertEqual(conflict.exception.sqlstate, "P0001")
        self.assertEqual(len(model.rows[worker.OUTCOME]), 1)

    def test_w03_finish_at_or_after_the_deadline_returns_false_and_settles_nothing(self):
        # 0021:96 journal_test_finish calls 0001:199 finish, whose UPDATE requires deadline>clock_timestamp() (0001:207).
        model = self.model()
        seen = self.expired_interruption(model)  # lease intact, state sending, now == deadline, not yet swept
        slot, operation = model.rows["slot"][8], seen["reservation"]["operation"]
        self.assertEqual((slot["state"], model.now), ("sending", datetime.fromisoformat(slot["deadline"])))
        attempts = deepcopy(model.rows["attempt"])
        self.assertEqual(self.call(model, "worker", "journal_test_finish(...)", (operation,)).fetchone(), (False,))
        self.assertEqual((slot["state"], slot["chat"], slot["message"]), ("sending", None, None))
        self.assertEqual(model.rows["attempt"], attempts)

    def test_w03_rejected_outcome_returns_to_pending_with_backoff_then_dead_on_the_fifth_attempt(self):
        # 0001:204-206: not_accepted -> pending (attempts<5) with retry_after=now+30*2^(attempts-1)s, else dead; chat/message NULL.
        model = self.model()
        row = self.claimed(model)
        operation = self.reserved(model, row)
        self.attest_outcome(model, row, operation, "rejected", None, None)
        self.assertEqual(self.call(model, "worker", "journal_test_finish(...)", (operation,)).fetchone(), (True,))
        slot = model.rows["slot"][2]
        self.assertEqual((slot["state"], slot["lease"], slot["chat"], slot["message"], slot["attempts"]),
                         ("pending", None, None, None, 1))
        self.assertEqual(datetime.fromisoformat(slot["retry_after"]), model.now + timedelta(seconds=30))
        self.assertEqual(model.rows["attempt"][row[4]]["outcome"], "pending")
        slot.update(attempts=5, state="sending", lease=(lease := str(uuid4())),
                    deadline=(model.now + timedelta(minutes=1)).isoformat())
        second = self.reserved(model, (row[0], row[1], row[2], row[3], lease, 5))
        self.attest_outcome(model, row, second, "rejected", None, None)
        self.assertEqual(self.call(model, "worker", "journal_test_finish(...)", (second,)).fetchone(), (True,))
        # The SQL CASE ignores the dead branch: attempt 5 keeps retry_after = now + 30*2^4 = 480 s (not NULL).
        self.assertEqual(slot["state"], "dead")
        self.assertEqual(datetime.fromisoformat(slot["retry_after"]), model.now + timedelta(seconds=480))

    def test_w03_uuid_arguments_are_canonical_so_case_does_not_change_binding_or_arbitration(self):
        # uuid parameters are parsed, not compared as text: 0023:44-46 hashes the lowercase canonical text.
        model = self.model()
        self.expired_interruption(model)
        epoch = model.fence_restore()
        op, rule = str(uuid4()), str(uuid4())
        args = lambda o, e, r: (o, e, r, "2026-12-13T06:00:00+00:00", 0, "1" * 64, "2" * 64, "3" * 64, model.h.owner, 5)
        lower = self.call(model, "attestor", "attest_recovery_receipt(...)", args(op, epoch, rule)).fetchone()[0]
        upper = self.call(model, "attestor", "attest_recovery_receipt(...)",
                          args(op.upper(), epoch.upper(), rule.upper())).fetchone()[0]
        self.assertEqual(upper, lower)
        self.assertEqual(list(model.evidence), [op])

    def test_w02_quarantine_marks_only_the_exact_live_lease_and_logs_the_attempt(self):
        # 0021:105-116: UPDATE ... WHERE state='sending' AND lease=lease_arg AND EXISTS(authority WHERE epoch=ep); FOUND.
        model = self.model()
        row = self.claimed(model)
        lease = row[4]
        self.assertEqual(self.call(model, "worker", "journal_test_quarantine(...)", (str(uuid4()), lease)).fetchone(), (False,))
        self.assertEqual(self.call(model, "worker", "journal_test_quarantine(...)", (row[0], str(uuid4()))).fetchone(), (False,))
        self.assertEqual(model.rows["slot"][2]["state"], "sending")
        self.assertEqual(self.call(model, "worker", "journal_test_quarantine(...)", (row[0], lease)).fetchone(), (True,))
        self.assertEqual((model.rows["slot"][2]["state"], model.rows["slot"][2]["lease"]), ("uncertain", None))
        self.assertEqual(model.rows["attempt"][lease]["outcome"], "uncertain")
        self.assertEqual(self.call(model, "worker", "journal_test_quarantine(...)", (row[0], lease)).fetchone(), (False,))
        self.assertFalse(model.ready())

    def test_w03_reserve_refuses_invalid_intent_hash_and_every_other_0021_check(self):
        # Reviewer W-03: the model accepted intent_sha256="invalid-hash". 0021:17 CHECK(intent_sha256~'^[0-9a-f]{64}$'),
        # 0021:15 minutes BETWEEN 0 AND 10080, 0021:16 attempt BETWEEN 1 AND 5. The live-lease guard (0021:64) still comes first.
        model = self.model()
        row = self.claimed(model)
        epoch, rule, starts, minutes, lease, attempt = row
        base = [str(uuid4()), epoch, rule, starts, minutes, lease, attempt, "a" * 64]
        for label, index, bad in (("invalid-hash", 7, "invalid-hash"), ("uppercase", 7, "A" * 64),
                                  ("short", 7, "a" * 63), ("long", 7, "a" * 65), ("empty", 7, "")):
            params = list(base)
            params[index] = bad
            with self.subTest(label), self.assertRaises(CheckViolation):
                self.call(model, "attestor", "journal_test_reserve(...)", tuple(params))
        self.assertEqual(model.rows[worker.RESERVATION], {})
        slot = model.rows["slot"][2]
        slot["attempts"] = 6  # an attempt number outside 1..5 is refused by CHECK, not silently stored
        with self.assertRaises(CheckViolation):
            self.call(model, "attestor", "journal_test_reserve(...)", (base[0], epoch, rule, starts, minutes, lease, 6, "a" * 64))
        slot["attempts"] = attempt
        # a non-live lease still returns false before any CHECK is evaluated (0021:64 precedes the INSERT)
        self.assertEqual(self.call(model, "attestor", "journal_test_reserve(...)",
                                   (base[0], epoch, rule, starts, minutes, str(uuid4()), attempt, "invalid-hash")).fetchone(),
                         (False,))
        self.assertEqual(self.call(model, "attestor", "journal_test_reserve(...)", tuple(base)).fetchone(), (True,))

    def test_w03_outcome_and_evidence_hex_columns_and_ranges_follow_the_migration_text(self):
        # Every hex64 column and BETWEEN range in 0021/0023 is parsed from the SQL; each one refuses a malformed value.
        self.assertEqual(
            {name: sorted(ddl["hex"]) for name, ddl in DDL.items()},
            {"reservation": ["intent_sha256"], "outcome": ["receipt_sha256"],
             "evidence": ["journal_tip", "outcome_sha256", "receipt_sha256"],
             "permit": ["binding_sha256", "review_sha256"], "resolution": [], "slot": []})
        self.assertEqual((DDL["reservation"]["ranges"], DDL["evidence"]["ranges"]),
                         ({"minutes": (0, 10080), "attempt": (1, 5)}, {"minutes": (0, 10080)}))
        model = self.model()
        row = self.claimed(model)
        operation = self.reserved(model, row)
        with self.assertRaises(CheckViolation):
            self.attest_outcome(model, row, operation, "sent", model.h.owner, 5, receipt="invalid-hash")
        epoch = model.fence_restore()
        good = [str(uuid4()), epoch, str(uuid4()), "2026-12-13T06:00:00+00:00", 0, "1" * 64, "2" * 64, "3" * 64,
                model.h.owner, 5]
        for index in (5, 6, 7):
            params = list(good)
            params[index] = "invalid-hash"
            with self.assertRaises(CheckViolation):
                self.call(model, "attestor", "attest_recovery_receipt(...)", tuple(params))
        for index, bad in ((4, -1), (4, 10081), (9, 0), (9, -3)):
            params = list(good)
            params[index] = bad
            with self.assertRaises(CheckViolation):
                self.call(model, "attestor", "attest_recovery_receipt(...)", tuple(params))
        self.assertEqual(model.evidence, {})
        binding = self.call(model, "attestor", "attest_recovery_receipt(...)", tuple(good)).fetchone()[0]
        with self.assertRaises(CheckViolation):  # permit review_sha256 CHECK (0023:24)
            self.call(model, "operator", "review_recovery_receipt(...)",
                      (str(uuid4()), good[0], epoch, binding, "invalid-hash", model.now + timedelta(minutes=5)))
        self.assertEqual(model.permits, {})


class SourcePinTests(unittest.TestCase):
    """The recovery model above relies on these exact reviewed SQL guards; fail if they drift."""

    def sql(self, name):
        return (Path(__file__).parent.parent / "database" / "personal" / name).read_text()

    def test_reviewed_sql_guards_behind_the_recovery_model(self):
        sweep = "UPDATE beta.slot SET state='uncertain',lease=NULL,deadline=NULL WHERE state='sending' AND deadline<=clock_timestamp();"
        self.assertIn(sweep, self.sql("0017_lunar_scope_hardening.sql"))
        journal = self.sql("0021_synthetic_journal_delivery.sql")
        self.assertIn("s.attempts=r.attempt AND s.lease=r.lease", journal)
        self.assertIn("SELECT s.id,r.lease,v.outcome,v.chat,v.message INTO STRICT target", journal)
        recovery = self.sql("0023_reviewed_delivery_recovery.sql")
        for guard in ("NOT a.enabled", "s.state IN ('cancelled','uncertain')", "interval '1 hour'",
                      "p.expires>clock_timestamp()", "invalid or consumed recovery receipt permit",
                      "session_user<>'personal_operator'", "session_user<>'personal_journal_attestor'"):
            self.assertIn(guard, recovery)

    def test_w01_w03_pins_for_sweep_order_fence_epoch_canonical_time_and_unique_keys(self):
        recording = self.sql("0004_recording_budget.sql")
        order = [recording.index(t) for t in ("IF NOT beta.recording_ready()", "pg_advisory_xact_lock(18890421)",
                                              "UPDATE beta.slot SET state='uncertain'", "IF FOUND OR EXISTS(SELECT FROM beta.slot WHERE state='sending') THEN RETURN",
                                              "beta.claim_notice()")]
        self.assertEqual(order, sorted(order))
        self.assertIn("recording_claim()", self.sql("0021_synthetic_journal_delivery.sql"))
        fence = self.sql("0020_authority_restore_fence.sql")
        for text in ("INSERT INTO beta.recovery_epoch_fence(epoch,prior_epoch) VALUES(renewed,prior)",
                     "UPDATE beta.authority SET enabled=false,epoch=renewed",
                     "UPDATE beta.slot SET state='uncertain',lease=NULL,deadline=NULL WHERE state='sending'",
                     "UPDATE beta.slot SET state='cancelled' WHERE state='pending'",
                     "restored authority requires reviewed recovery activation"):
            self.assertIn(text, fence)
        recovery = self.sql("0023_reviewed_delivery_recovery.sql")
        for text in ("JOIN beta.recovery_epoch_fence f USING(epoch)", "a.recipient=chat_arg",
                     """to_char(e.starts AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.US"Z"')""",
                     "outcome_sha256 text NOT NULL UNIQUE", "UNIQUE(rule,starts,minutes)",
                     "review_sha256 text NOT NULL UNIQUE", "permit uuid PRIMARY KEY",
                     "operation uuid UNIQUE NOT NULL", "slot bigint UNIQUE NOT NULL",
                     "ON CONFLICT(operation) DO NOTHING"):
            self.assertIn(text, recovery)
        reservation = self.sql("0021_synthetic_journal_delivery.sql")
        for text in ("lease uuid NOT NULL UNIQUE", "intent_sha256 text NOT NULL UNIQUE",
                     "UNIQUE(rule,starts,minutes,attempt)", "s.deadline>clock_timestamp()", "ON CONFLICT DO NOTHING"):
            self.assertIn(text, reservation)
        self.assertIn("UNIQUE(occurrence,minutes), UNIQUE(chat,message)", self.sql("0001_civil.sql"))

    def test_w02_w03_pins_for_readiness_attempt_log_finish_deadline_outcome_checks_and_parsed_ddl(self):
        civil = self.sql("0001_civil.sql")
        for text in ("WHEN (OLD.state='sending' AND NEW.state<>'sending') EXECUTE FUNCTION beta.log_attempt()",
                     "WHERE id=slot_id AND lease=token AND state='sending' AND deadline>clock_timestamp()",
                     "CASE WHEN attempts>=5 THEN 'dead' ELSE 'pending' END",
                     "now()+make_interval(secs=>30*(1<<(attempts-1)))"):
            self.assertIn(text, civil)
        self.assertIn("SELECT coalesce((SELECT a.enabled FROM beta.authority a),false)", self.sql("0003_recovery.sql"))
        self.assertIn("beta.owned('personal_worker') AND h.enabled AND h.poller AND h.worker",
                      self.sql("0004_recording_budget.sql"))
        journal = self.sql("0021_synthetic_journal_delivery.sql")
        for text in ("outcome text NOT NULL CHECK(outcome IN ('sent','rejected','uncertain'))",
                     "chat bigint REFERENCES beta.authority(recipient)",
                     "CHECK((outcome='sent' AND chat IS NOT NULL AND message IS NOT NULL AND message>0)",
                     "OR (outcome<>'sent' AND chat IS NULL AND message IS NULL))",
                     "WHERE a.enabled AND r.epoch=ep AND r.operation=op",
                     "RAISE EXCEPTION 'conflicting durable delivery outcome'",
                     "SELECT FROM beta.authority a WHERE a.epoch=ep",
                     "CASE WHEN target.outcome='rejected' THEN 'not_accepted'"):
            self.assertIn(text, journal)
        self.assertIn("UPDATE beta.occurrence SET enabled=false WHERE enabled AND starts>clock_timestamp()",
                      self.sql("0020_authority_restore_fence.sql"))
        # the parser must really read the DDL (an empty parse would make every model constraint vacuous)
        self.assertEqual(sorted(DDL["reservation"]["unique"]),
                         sorted([("operation",), ("lease",), ("intent_sha256",), ("rule", "starts", "minutes", "attempt")]))
        self.assertEqual(sorted(DDL["evidence"]["unique"]),
                         sorted([("operation",), ("outcome_sha256",), ("rule", "starts", "minutes")]))
        self.assertEqual(sorted(DDL["permit"]["unique"]), [("permit",), ("review_sha256",)])
        self.assertEqual(sorted(DDL["resolution"]["unique"]), [("operation",), ("permit",), ("slot",)])
        self.assertIn(("chat", "message"), DDL["slot"]["unique"])

