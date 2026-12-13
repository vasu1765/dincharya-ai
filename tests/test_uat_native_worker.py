"""Offline worker acceptance using fake SQL and real journal and custody code."""
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from importlib.util import find_spec
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from dincharya.authority_journal import InvalidTransition
from dincharya.beta_preview import preview
from dincharya.daily_review import IST
from dincharya.journal_runtime import RuntimeCustody
from tools.uat.isolated import environment as env, lifecycle, native_functional as functional
from tools.uat.isolated import native_worker as worker, oracle, pgharness, target
from uat_isolated_fakes import FakeDocker, socket_lstat

HISTORY, REV, SYSID = "b" * 64, "c" * 40, "1234567890123"
ARCHIVE = b"\x30synthetic DER fixture"
ARCHIVE_DIGEST = sha256(ARCHIVE).hexdigest()
NOW = datetime(2026, 12, 13, 6, tzinfo=timezone.utc)


def cursor(*rows):
    return SimpleNamespace(fetchall=lambda: list(rows), fetchone=lambda: rows[0] if rows else None)


def new_harness(connect=None, archive=ARCHIVE):
    h = worker.WorkerHarness(env.SOCKET, target.SYNTHETIC_OWNER, target.SYNTHETIC_BOT, env.DB, SYSID,
                             archive=archive, history_sha256=HISTORY, candidate=REV, connect=connect)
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
        self.assertLess(steps.index("worker-archive-decrypt"), steps.index("worker-archive-restore"))
        self.assertLess(steps.index("worker-archive-restore"), steps.index("start-app"))
        self.assertEqual([s for s in plan["steps"] if s["id"].startswith("migrate-")],
                         [s for s in env.build_plan()["steps"] if s["id"].startswith("migrate-")])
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
        for tamper in (False, True):
            with self.subTest(tamper=tamper), TemporaryDirectory() as temporary:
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
                restore_and_child = []

                def run(argv, *, timeout, stdin=None):
                    if argv[:3] == ["openssl", "cms", "-encrypt"]:
                        self.assertEqual(Path(argv[argv.index("-in") + 1]).read_bytes(), raw)
                        Path(argv[argv.index("-out") + 1]).write_bytes(ARCHIVE)
                    elif argv[:3] == ["openssl", "cms", "-decrypt"]:
                        self.assertEqual(Path(argv[argv.index("-in") + 1]).read_bytes(), ARCHIVE)
                        Path(argv[argv.index("-out") + 1]).write_bytes(raw + (b"x" if tamper else b""))
                    elif "pg_restore" in argv or env.WORKER_MODE in argv:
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
                self.assertEqual(code, 1 if tamper else 0, summary)
                self.assertTrue(summary["cleanup"]["clean"])
                self.assertEqual(restore_and_child, [] if tamper else [raw, ARCHIVE])
                if not tamper:
                    self.assertEqual(validate.call_args.kwargs["worker_archive_sha256"], ARCHIVE_DIGEST)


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

    def __init__(self):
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
        self.add(2, self.first + timedelta(minutes=6), "Delivery", 6)
        self.add(3, self.first + timedelta(minutes=6), "Delivery", 0, same_occurrence=2)
        self.add(4, self.first, "Cancelled", 0, state="cancelled")
        self.add(5, self.first, "Stale", 0, state="cancelled")
        self.add(6, self.first + timedelta(minutes=10), "Replacement", 0)
        self.add(7, self.second, "Rejected", 0)
        self.add(8, self.second + timedelta(minutes=2), "Interrupted", 2)
        self.add(9, self.second + timedelta(minutes=3), "Unknown", 3)
        self.restarts = 0
        self.suite = worker.CivilWorker(h)
        self.suite.prepare = self.prepare

    def prepare(self):
        s = self.suite
        s.due, s.fault_due = self.first, self.second
        s.sent, s.future, s.rejected, s.interrupted, s.unknown = 2, 3, 7, 8, 9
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
            state = evidence["outcome"] if evidence["outcome"] != "rejected" else "pending"
            retry = (self.now + timedelta(seconds=30)).isoformat() if state == "pending" else None
            token, chat, message = slot["lease"], evidence["chat"], evidence["message"]
            slot.update(state=state, retry_after=retry, lease=None, deadline=None, chat=chat, message=message)
            self.rows["attempt"][token] = dict(token=token, slot_id=slot["id"], outcome=state, chat=chat, message=message)
            return cursor((True,))
        raise AssertionError(f"unexpected worker fake SQL: {sql}")


class WorkerCaseTests(unittest.TestCase):
    def model(self):
        model = WorkerPersistence()
        self.addCleanup(model.h.close)
        return model

    def execute_cases(self, model):
        suite = model.suite
        rows = [{"id": "WORKER-BIND", "outcome": "pass", "reason": "", "proof": {
                 "epoch": model.h.epoch, "operation": str(uuid4()), "approval_sha256": "e" * 64,
                 "archive_sha256": ARCHIVE_DIGEST, "history_sha256": HISTORY, "plan_sha256": "f" * 64,
                 "runtime_sessions_closed_at_commit": True}}]
        for ident, case, expected in worker.CASES[1:]:
            self.assertEqual(expected, "pass")
            rows.append(dict(id=ident, outcome=expected, reason="", proof=case(suite)))
        return rows

    def test_every_case_matches_sql_journal_transport_and_receipt_contract(self):
        model = self.model()
        rows = self.execute_cases(model)
        report = {"profile": env.WORKER_MODE, "nonce": "a" * 16, "system_identifier": SYSID,
                  "evidence": "real-persistence", "child_cleanup": "closed", "results": rows,
                  "deferred": functional.manifest(env.WORKER_MODE)["deferred"], "counts": functional.counts(rows)}
        checked = functional.validate_report(json.dumps(report), report["nonce"], SYSID, env.WORKER_MODE,
                                             worker_archive_sha256=ARCHIVE_DIGEST, worker_history_sha256=HISTORY)
        self.assertTrue(functional.complete(checked))
        self.assertEqual(model.restarts, 2)
        self.assertEqual(len(model.suite.saved_receipts), 2)
        self.assertEqual(len(model.suite.reminders.calls), 3)
        self.assertEqual(model.rows["slot"][3]["state"], "pending")
        self.assertEqual(model.rows["slot"][7]["state"], "pending")
        self.assertEqual(model.rows["slot"][9]["state"], "uncertain")

    def test_oracles_refuse_wrong_rows_and_changed_unrelated_rows(self):
        for index, mutation in (
            (1, lambda rows: rows["slot"][1].update(state="sent")),
            (2, lambda rows: rows["slot"][3].update(attempts=1)),
            (3, lambda rows: rows[worker.RESERVATION].clear()),
            (4, lambda rows: rows["proposal"].clear()),
            (5, lambda rows: rows["slot"][7].update(attempts=2)),
            (6, lambda rows: rows["slot"][8].update(attempts=2)),
            (7, lambda rows: rows["slot"][9].update(attempts=2)),
            (7, lambda rows: rows.update(unrelated="changed")),
        ):
            with self.subTest(case=worker.CASES[index][0]):
                model = self.model()
                for _, case, _ in worker.CASES[1:index]:
                    case(model.suite)
                step = worker.CASES[index][1]
                with self.assertRaises((oracle.SqlDeltaMismatch, AssertionError)):
                    # Preserve the before image while perturbing the independent read.
                    snapshot = model.h.snapshot
                    def perturbed():
                        rows = snapshot()
                        mutation(rows)
                        return rows
                    with patch.object(model.h, "snapshot", perturbed):
                        step(model.suite)

    def test_host_refuses_mislabeled_fault_missing_identity_or_disagreeing_duplicate(self):
        rows = self.execute_cases(self.model())
        for ident, patch_fields in (("WORKER-PRE-SEND", {"fault": "unlabeled"}),
                                    ("WORKER-UNKNOWN", {"lease": None}),
                                    ("WORKER-INTERRUPTED", {"restart_transport_calls": 1}),
                                    ("WORKER-DUPLICATE", {"operation": str(uuid4())}),
                                    ("WORKER-BIND", {"archive_sha256": "9" * 64})):
            edited = deepcopy(rows)
            next(row["proof"] for row in edited if row["id"] == ident).update(patch_fields)
            with self.subTest(case=ident), self.assertRaises(target.TargetRefused):
                for row in edited:
                    worker.validate_proof(row["id"], row["proof"], ARCHIVE_DIGEST, HISTORY)
                worker.validate_relationships(edited)

    def test_dispatch_fixture_phrases_keep_exact_offsets(self):
        for phrase, offsets in (("at start and 6 minutes before", [0, 6]), ("2 minutes before", [2])):
            text = f"Schedule UAT Worker Delivery on 2026-12-13 at 12:30; {phrase}"
            owner = target.SYNTHETIC_OWNER
            result = preview({"message": {"text": text, "from": {"id": owner, "is_bot": False},
                                          "chat": {"id": owner, "type": "private"}}}, owner, NOW)
            self.assertEqual(result["offset_minutes"], offsets)
