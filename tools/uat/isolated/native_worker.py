"""Real-persistence Level 1 worker cases with synthetic-only transport."""
from dataclasses import replace
from contextlib import ExitStack, contextmanager
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
from secrets import token_bytes, token_hex
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from types import SimpleNamespace
from uuid import uuid4

from dincharya.authority_journal import InvalidTransition, _atomic_write, canonical, record_bytes
from dincharya.daily_review import IST
from dincharya.journal_delivery import DeliveryEvidence, JournalDelivery, evidence_digest
from dincharya.journal_delivery_pg import PostgresJournalDelivery, ReviewedPostgresReceipt
from dincharya.journal_runtime import RuntimeCustody, bind_runtime
from dincharya.operational_custody import FileHeadCustody, FileReceiptCustody, private_bytes
from dincharya.personal_recorded import Recorder
from dincharya.reminders import NotAccepted
from dincharya.segmented_journal import SegmentedJournal

from . import environment, lifecycle, oracle, pgharness, target
from .native_functional import CivilFunctional, Schedule, TABLES as CIVIL_TABLES, _fields

RUNTIME_ROLES = ("personal_gateway", "personal_worker")
CUTOVER_ROLES = ("personal_backup", "personal_cutover_reviewer", "personal_cutover_executor")
CUTOVER_TABLES = dict.fromkeys(("cutover_review", "cutover_release", "cutover_final", "cutover_progress",
                               "cutover_cancel"), "operation")
TABLES = CIVIL_TABLES | CUTOVER_TABLES | {
    "attempt": "token", "journal_delivery_reservation": "operation", "journal_delivery_outcome": "operation",
}
RESERVATION = "journal_delivery_reservation"
OUTCOME = "journal_delivery_outcome"
LOCK_SQL = """SELECT pid FROM pg_locks WHERE database=(SELECT oid FROM pg_database WHERE datname=current_database())
              AND locktype='advisory' AND classid=943821 AND objid=2 AND objsubid=2 AND granted"""
ARCHIVED_TITLE = "UAT Archived Missed"
TICK_MARGIN = 15
FINISH_BUDGET = 30
CHILD_STARTUP_MARGIN = 5
FAULTS = {
    "WORKER-PRE-SEND": "fault-injected-before-request",
    "WORKER-INTERRUPTED": "fault-injected-before-sql-finish",
    "WORKER-UNKNOWN": "fault-injected-after-request",
}


class WorkerHarness(pgharness.PgHarness):
    def __init__(self, *args, archive, raw_archive_sha256, history_sha256, candidate, connect=None):
        super().__init__(*args)
        self.archive, self.history_sha256, self.candidate = archive, history_sha256, candidate
        self.raw_archive_sha256 = raw_archive_sha256
        self.child_deadline = monotonic() + environment.BOUNDS["suite_timeout_s"] - CHILD_STARTUP_MARGIN
        self.connect = connect or self.direct_session

    def require_budget(self, seconds):
        if self.child_deadline - monotonic() < seconds:
            raise lifecycle.HarnessBlocked("insufficient worker child budget")

    @contextmanager
    def direct_session(self, role="postgres"):
        import psycopg

        with psycopg.connect(host=self.socket, dbname=self.expect_database, user=role,
                             autocommit=True, connect_timeout=5) as session:
            session.execute("SET lock_timeout = '12s'")
            session.execute("SET statement_timeout = '25s'")
            assert session.execute("SELECT session_user,current_user").fetchone() == (role, role)
            yield session

    def provision_logins(self, roles):
        from psycopg import sql

        for role in roles:
            self.admin.execute(sql.SQL("ALTER ROLE {} LOGIN").format(sql.Identifier(role)))

    def database_now(self):
        return self.admin.execute("SELECT clock_timestamp()").fetchone()[0]

    def wait_until(self, instant, limit):
        deadline = monotonic() + limit
        while True:
            remaining = (instant - self.database_now()).total_seconds()
            if remaining <= 0:
                return
            if monotonic() >= deadline:
                raise lifecycle.HarnessBlocked("worker real-clock wait exceeded its bound")
            sleep(min(1, remaining, max(0, deadline - monotonic())))

    def runtime_closed(self):
        return self.admin.execute(
            "SELECT NOT EXISTS(SELECT FROM pg_stat_activity WHERE datname=current_database() AND usename=ANY(%s))",
            (list(RUNTIME_ROLES),)).fetchone() == (True,)

    def snapshot(self):
        return oracle.smoke_snapshot(self.admin, TABLES)

    def restore_evidence(self, backup):
        baseline, = backup.execute("SELECT beta.cutover_baseline()").fetchone()
        _fields(baseline, database=self.expect_database, system=self.expect_sysid, owner=self.owner, bot=self.bot,
                history_sha256=self.history_sha256, cursor=0)
        self.history = self.snapshot()
        assert all(not self.history[name] for name in TABLES.keys() - {"proposal", "occurrence", "slot"}), (
            "restored worker fixture contains unexpected operational rows")
        (proposal,) = self.history["proposal"].values()
        (occurrence,) = self.history["occurrence"].values()
        (slot,) = self.history["slot"].values()
        start = datetime.fromisoformat(occurrence["starts"]).astimezone(IST)
        _fields(proposal, title=ARCHIVED_TITLE, epoch=baseline["epoch"], frequency="once", state="active",
                revision=1, offsets=[0], duration_minutes=None, starts=start.date().isoformat(),
                at_time=start.time().isoformat())
        assert 0 < proposal["request_id"] < self.n
        _fields(occurrence, rule=proposal["id"], enabled=True, generation=1, duration_minutes=None)
        _fields(slot, occurrence=occurrence["id"], minutes=0, due=occurrence["starts"], state="pending",
                attempts=0, retry_after=None, lease=None, deadline=None, chat=None, message=None)
        assert datetime.fromisoformat(slot["due"]) < self.database_now() - timedelta(minutes=5)
        self.missed = slot["id"]
        return baseline, canonical(dict(archive_sha256=self.archive_sha256,
                                        history_sha256=baseline["history_sha256"], restored=True))

    def create_custody(self, epoch):
        root = Path(self.stack.enter_context(TemporaryDirectory(prefix="uat-worker-")))
        parked, archives, tip_path, receipts = (root / name for name in ("parked", "archives", "tip", "receipts"))
        for path in (parked, archives, tip_path, receipts):
            path.mkdir(mode=0o700)
        _atomic_write(parked, "STOP", b"")
        _atomic_write(archives, f"{self.archive_sha256}.cms", self.archive)
        self.journal_path, self.journal_key = root / "journal", token_bytes(32)
        self.journal = self.stack.enter_context(SegmentedJournal.create(self.journal_path, self.journal_key,
                                                                        authority_epoch=epoch))
        _atomic_write(tip_path, "head.json", canonical(self.journal.head))
        _atomic_write(tip_path, "custody.lock", b"")
        self.tip = FileHeadCustody(tip_path)
        self.journal.bind_tip_custodian(self.tip)
        self.receipts = FileReceiptCustody(receipts, token_bytes(32))
        return parked, archives

    def commit_cutover(self, baseline, proof, parked, archives, reviewer, executor):
        from dincharya.daily_live import Approval
        from dincharya.planned_cutover import PlannedCutover, plan_bytes

        opens = int(self.database_now().timestamp()) + 21
        approval = canonical(dict(owner=self.owner, bot=self.bot, bot_username="WorkerFixtureBot",
                                  revision=self.candidate, host=environment.DAEMON_ID, profile="daily",
                                  start=opens, end=opens + 604800, commands=[]))
        raw = plan_bytes(baseline, approval, self.candidate, environment.DAEMON_ID,
                         self.archive_sha256, proof, opens - 1)
        cutover = PlannedCutover(self.journal, parked, archives, raw, sha256(raw).hexdigest(), str(uuid4()), proof)
        assert self.runtime_closed(), "runtime connections exist during cutover review"
        cutover.prepare(reviewer)
        assert self.runtime_closed(), "runtime connections exist during cutover commit"
        cutover.commit(executor)
        committed = self.admin.execute(
            "SELECT digest, EXISTS(SELECT FROM beta.cutover_final WHERE operation=r.operation) "
            "FROM beta.cutover_release r WHERE operation=%s", (cutover.operation,)).fetchone()
        assert committed == (cutover.plan["approval_sha256"], False), "independent SQL did not observe parked commit"
        cutover.finish(reviewer)

        self.operation, self.pin = str(cutover.operation), cutover.plan["approval_sha256"]
        rows = oracle.smoke_delta(self.history, self.snapshot(), dict.fromkeys(set(CUTOVER_TABLES) - {"cutover_cancel"}, 1),
                                  tables_to_read=TABLES, substep="worker-cutover")
        intent, final = self.journal.operation(self.operation)
        _fields(intent, event="planned_cutover", phase="intent", authority_epoch=self.epoch,
                object={"plan_sha256": cutover.digest}, evidence=cutover.evidence)
        _fields(final, phase="commit", evidence=cutover.evidence)
        _fields(rows["cutover_review"][0], operation=self.operation, plan=cutover.plan, plan_sha=cutover.digest,
                intent_sha=sha256(record_bytes(intent)).hexdigest())
        _fields(rows["cutover_release"][0], operation=self.operation, epoch=self.epoch, prior_digest=baseline["prior_digest"],
                digest=self.pin, archive_sha256=self.archive_sha256, initial_cursor=baseline["cursor"], generation=1)
        assert datetime.fromisoformat(rows["cutover_release"][0]["opens"]).timestamp() == opens
        assert datetime.fromisoformat(rows["cutover_release"][0]["closes"]).timestamp() == opens + 604800
        _fields(rows["cutover_final"][0], operation=self.operation, final_sha=sha256(record_bytes(final)).hexdigest())
        _fields(rows["cutover_progress"][0], operation=self.operation, started=False, cursor_id=0)
        assert self.tip.read() == self.journal.head and self.journal.cutover_state() == (None, self.operation)
        self.approval = Approval.read(approval, self.candidate, environment.DAEMON_ID, lambda: opens)
        return {"epoch": self.epoch, "operation": self.operation, "approval_sha256": self.pin,
                "archive_sha256": self.archive_sha256, "raw_archive_sha256": self.raw_archive_sha256,
                "history_sha256": self.history_sha256,
                "plan_sha256": cutover.digest, "runtime_sessions_closed_at_commit": True}

    def bind(self):
        self.bind_stage = "worker-archive-input"
        if not isinstance(self.archive, bytes) or not self.archive.startswith(b"\x30") or not (
                1 <= len(self.archive) <= environment.WORKER_ARCHIVE_LIMIT + 4096):
            raise lifecycle.HarnessBlocked("reviewed synthetic worker archive unavailable")
        self.archive_sha256 = sha256(self.archive).hexdigest()
        self.bind_stage = "worker-bind-admin"
        self.admin = self.stack.enter_context(self.connect("postgres"))
        pgharness.check_identity(self.admin.execute(pgharness.IDENTITY_SQL).fetchone(), self.expect_database,
                                self.expect_sysid)
        assert self.runtime_closed(), "runtime connections exist before independent restore inspection"
        self.bind_stage = "worker-restore-evidence"
        self.provision_logins(CUTOVER_ROLES)
        with ExitStack() as cutover_sessions:
            backup, reviewer, executor = (cutover_sessions.enter_context(self.connect(role)) for role in CUTOVER_ROLES)
            baseline, restore = self.restore_evidence(backup)
            self.epoch = baseline["epoch"]
            parked, archives = self.create_custody(self.epoch)
            checkpoint = self.journal.checkpoint(str(uuid4()), self.history_sha256, self.archive_sha256)
            self.archive_checkpoint = sha256(record_bytes(checkpoint)).hexdigest()
            self.bind_stage = "worker-planned-cutover"
            evidence = self.commit_cutover(baseline, restore, parked, archives, reviewer, executor)

        self.bind_stage = "worker-bind-runtime"
        self.provision_logins(pgharness.ROLES)
        self.admin.execute("GRANT personal_journal_runtime TO personal_gateway,personal_worker,"
                           "personal_journal_attestor,personal_operator")
        self.gateway = self.stack.enter_context(self.connect("personal_gateway"))
        self.attestor = self.stack.enter_context(self.connect("personal_journal_attestor"))
        self.operator = self.stack.enter_context(self.connect("personal_operator"))
        self.worker_session = self.stack.enter_context(ExitStack())
        self.custody = RuntimeCustody(self.journal, self.tip, self.attestor, self.operator, self.receipts, self.pin)
        assert self.gateway.execute("SELECT beta.acquire()").fetchone() == (True,)
        application = self.open_worker()
        self.recorder = Recorder(self.owner, self.bot)

        from dincharya.daily_live import LiveReview

        def record(method, body):
            assert self.gate(method) == (0,)
            return self.recorder(method, body)

        self.review = LiveReview(self.gateway, token_hex(32), self.approval, record, lambda *_: None)
        self.review.journal_application = application
        self.review.configure_conflict_router()
        assert self.review.conflict_router is not None
        self.wait_until(datetime.fromtimestamp(self.approval.start, timezone.utc), 25)
        initial = self.snapshot()
        assert self.gate("start") == (0,)
        oracle.smoke_delta(initial, self.snapshot(), {}, {"cutover_progress": {self.operation: {"started": True}}},
                           TABLES, substep="worker-daily-gate")
        assert self.ready()
        return evidence

    def open_worker(self):
        from dincharya.planned_cutover import assert_daily_binding

        assert_daily_binding(self.gateway, self.journal, self.pin)
        self.worker = self.worker_session.enter_context(self.connect("personal_worker"))
        assert self.worker.execute("SELECT beta.acquire()").fetchone() == (True,)
        return bind_runtime(self.gateway, self.worker, self.custody)

    def restart_worker(self):
        previous, = self.worker.execute("SELECT pg_backend_pid()").fetchone()
        self.worker_session.close()
        deadline = monotonic() + 5
        while self.admin.execute(LOCK_SQL).fetchall():
            if monotonic() >= deadline:
                raise lifecycle.HarnessBlocked("old worker still holds ownership after close")
            sleep(0.05)
        self.open_worker()
        assert self.worker.execute("SELECT pg_backend_pid()").fetchone()[0] != previous

    def reopen_custody(self):
        self.journal.close()
        self.journal = self.stack.enter_context(SegmentedJournal.open(
            self.journal_path, self.journal_key, trusted_head=self.tip.read()))
        self.journal.bind_tip_custodian(self.tip)
        self.custody = replace(self.custody, journal=self.journal)

    def ready(self):
        row = self.worker.execute("SELECT beta.recording_ready()").fetchone()
        assert row in ((True,), (False,))
        return row[0]

    def gate(self, operation):
        self.journal.require_authority_tip()
        return self.gateway.execute("SELECT beta.journal_live_gate(%s,%s,%s,'daily',%s,NULL)",
                                    (self.owner, self.bot, self.pin, operation)).fetchone()


class FinishInterrupted(BaseException):
    """One bounded process-interruption simulation, outside Exception handlers."""


class InterruptBeforeFinish:
    """Pass through a real worker connection until the final, exact SQL call."""

    def __init__(self, worker):
        self.worker = worker
        self.operation = None

    def __getattr__(self, name):
        return getattr(self.worker, name)

    def execute(self, sql, params):
        if sql == "SELECT beta.journal_test_finish(%s)":
            assert self.operation is None and len(params) == 1
            self.operation = params[0]
            raise FinishInterrupted
        return self.worker.execute(sql, params)


class CivilWorker(CivilFunctional):
    tables = TABLES

    def __init__(self, harness, profile=environment.WORKER_MODE):
        self.h = harness
        self.profile = profile
        self.state = self.snapshot()
        self.now = harness.database_now()
        self.today = self.now.astimezone(IST).date()
        self.last_day = self.today + timedelta(days=400)
        self.transport = SimpleNamespace(approval=harness.approval, callback_id=None)
        self.reminders = Recorder(harness.owner, harness.bot, allocate=self.next_message)
        self.message = 49999
        self.saved_receipts = {}

    def snapshot(self):
        return self.h.snapshot()

    def same_database_day(self):
        if self.h.database_now().astimezone(IST).date() != self.today:
            raise lifecycle.HarnessBlocked("disposable cluster crossed the IST date boundary")

    def next_message(self):
        self.message += 1
        return self.message

    def no_send(self, step, **window):
        head, _ = self.journal_heads()
        before = list(self.reminders.calls)
        calls = []

        def forbidden(*args):
            calls.append(args)
            raise AssertionError("unexpected worker transport")

        self.tick(forbidden, **window)
        self.delta({}, substep=step)
        assert not calls and list(self.reminders.calls) == before and self.journal_heads()[0] == head
        self.check_receipt_inventory()

    def missed(self):
        slot = self.state["slot"][self.h.missed]
        occurrence = self.state["occurrence"][slot["occurrence"]]
        assert datetime.fromisoformat(slot["due"]) < self.h.database_now() - timedelta(minutes=5)
        before, _ = self.journal_heads()
        calls = []
        self.tick(lambda *args: calls.append(args))
        self.delta({}, {"slot": {slot["id"]: {"state": "cancelled"}}}, substep="worker-missed-lookback")
        assert not calls and self.journal_heads()[0] == before
        self.check_receipt_inventory()
        return {"slot": slot["id"], "rule": occurrence["rule"], "occurrence": occurrence["id"],
                "state": "cancelled", "lookback_seconds": 300, "transport_calls": 0}

    def appointment(self, title, start, offsets):
        spec = Schedule(title, start, offsets=offsets)
        reminders = " and ".join("at start" if not offset else f"{offset} minutes before" for offset in offsets)
        draft = self.draft(f"Schedule {title} on {start:%Y-%m-%d} at {start:%H:%M}; {reminders}", spec)
        proof = self.approve(draft)
        return draft, proof, {self.state["slot"][ident]["minutes"]: ident for ident in proof["slots"]}

    def prepare(self):
        self.now = self.h.database_now()
        due = self.now.astimezone(IST).replace(second=0, microsecond=0) + timedelta(minutes=2)
        self.due = due
        self.interrupt_due = due + timedelta(minutes=1)
        last_due = self.interrupt_due if self.profile == environment.WORKER_MODE else due
        if self.profile == environment.WORKER_EXPIRY_MODE:
            last_due = due + timedelta(minutes=2)
        self.h.require_budget((last_due - self.now).total_seconds() + FINISH_BUDGET)
        if due.date() != self.today or (due + timedelta(minutes=10)).date() != self.today:
            raise lifecycle.HarnessBlocked("worker fixture needs time before the IST date boundary")
        if self.profile != environment.WORKER_MODE:
            title = ("UAT Worker Pre Send" if self.profile == environment.WORKER_PRE_SEND_MODE
                     else "UAT Worker Unknown")
            _, _, slots = self.appointment(title, due, (0,))
            self.fenced = slots[0]
            return
        _, _, slots = self.appointment("UAT Worker Delivery", due + timedelta(minutes=6), (0, 6))
        self.sent, self.future = slots[6], slots[0]
        cancel, prior, slots = self.appointment("UAT Worker Cancelled", due, (0,))
        removal = self.draft(f"/cancel {cancel.rule}", cancel.spec, target_rule=cancel, action="cancel")
        self.approve(removal, previous=cancel, previous_proof=prior, outcome="removed")
        self.cancelled = cancel.rule, slots[0]
        stale, prior, slots = self.appointment("UAT Worker Superseded", due + timedelta(minutes=2), (2,))
        origin, button = self.rule_control(stale.rule, "modify")
        req, message, reply = self.exchange(("sendMessage",), data=button, origin=origin)
        assert "Replace with Schedule" in reply["text"]
        self.receipt(self.delta({"ui_call": 1}, substep="worker-select-modify"), message, "sendMessage", request=req)
        moved = due + timedelta(minutes=10)
        spec = Schedule("UAT Worker Replacement", moved, offsets=(0,))
        changed = self.draft(f"Replace with Schedule {spec.title} on {moved:%Y-%m-%d} at {moved:%H:%M}; at start",
                             spec, target_rule=stale, action="replace")
        self.approve(changed, previous=stale, previous_proof=prior, outcome="replaced")
        self.stale = stale.rule, slots[2]
        self.replacement = changed.rule

        _, _, slots = self.appointment("UAT Worker Interrupt", self.interrupt_due + timedelta(minutes=2), (2,))
        self.interrupted = slots[2]

    def wait_for_due(self, due, limit):
        self.h.require_budget(max(0, (due - self.h.database_now()).total_seconds()) + FINISH_BUDGET)
        self.h.wait_until(due, limit)

    def require_tick_window(self, *, due=None, before=None):
        now = self.h.database_now()
        if due is not None and not due <= now < due + timedelta(seconds=FINISH_BUDGET):
            raise lifecycle.HarnessBlocked("worker tick is outside its due window")
        if before is not None and (before - now).total_seconds() < TICK_MARGIN:
            raise lifecycle.HarnessBlocked("insufficient margin before the next worker due boundary")

    def leased(self, slot_id, substep):
        after = self.snapshot()
        slot = after["slot"][slot_id]
        lease, deadline = slot["lease"], slot["deadline"]
        now = self.h.database_now()
        assert lease and 0 < (datetime.fromisoformat(deadline) - now).total_seconds() <= 120
        assert datetime.fromisoformat(slot["due"]) <= now
        (reservation,) = oracle.smoke_delta(self.state, after, {RESERVATION: 1},
            {"slot": {slot_id: {"state": "sending", "attempts": 1, "lease": lease, "deadline": deadline}}},
            TABLES, substep=substep)[RESERVATION]
        operation = reservation["operation"]
        occurrence = after["occurrence"][slot["occurrence"]]
        rule, start = occurrence["rule"], datetime.fromisoformat(occurrence["starts"])
        instant = start.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        intent, latest = self.h.journal.operation(operation)
        _fields(intent, operation_id=operation, event="reminder", phase="intent", authority_epoch=self.h.epoch,
                object=dict(rule_id=rule, occurrence_start=instant, offset_minutes=slot["minutes"],
                            attempt_lease=lease, attempt_number=1), evidence={})
        assert latest == intent and self.journal_heads()[0]["record_digest"] == sha256(record_bytes(intent)).hexdigest()
        _fields(reservation, lease=lease, epoch=self.h.epoch, rule=rule, minutes=slot["minutes"], attempt=1,
                intent_sha256=sha256(record_bytes(intent)).hexdigest())
        assert datetime.fromisoformat(reservation["starts"]) == start
        self.state = after
        return reservation, start, after["proposal"][rule]["title"]

    def transport_for(self, slot, seen, fault=None, compete=False, *, before_request=False):
        def record(method, body):
            assert not seen and self.h.gate("reminder") == (0,)
            try:
                reservation, start, title = self.leased(slot, "worker-transport-reservation")
            except oracle.SqlDeltaMismatch as exc:
                seen["oracle_failure"] = exc
                raise
            assert method == "sendMessage" and body == {
                "chat_id": self.h.owner, "text": f"{title} · {start.astimezone(IST):%d %b %Y, %I:%M %p} IST"}
            if compete:
                active, = self.h.admin.execute(LOCK_SQL).fetchall()
                with self.h.connect("personal_worker") as other:
                    assert other.execute("SELECT beta.acquire()").fetchone() == (False,)
                    assert self.h.admin.execute(LOCK_SQL).fetchall() == [active]
                seen["exclusive"] = True
            seen["reservation"] = reservation
            if before_request:
                raise fault
            reply = self.reminders(method, body)
            seen["message"] = reply["result"]["message_id"]
            if fault:
                raise fault
            return reply
        return record

    def tick(self, record, connection=None, *, due=None, before=None):
        self.h.require_budget(TICK_MARGIN)
        assert self.h.gate("check") == (0,)
        self.require_tick_window(due=due, before=before)
        self.h.require_budget(TICK_MARGIN)
        worker = self.h.worker if connection is None else connection
        self.h.custody.worker(worker, record, self.h.owner, self.h.bot)()

    def recorded_tick(self, slot, seen, *, fault=None, compete=False, connection=None, before_request=False, **window):
        try:
            self.tick(self.transport_for(slot, seen, fault, compete, before_request=before_request), connection, **window)
        finally:
            # The delivery coordinator conservatively absorbs transport exceptions.
            # Preserve an independent SQL mismatch for the sanitized case report.
            if failure := seen.get("oracle_failure"):
                raise failure from None

    def receipt_evidence(self, operation, message):
        vault = self.h.receipts.root
        saved = json.loads(private_bytes(vault, f"{operation}.json", 8192))
        payload = canonical({"chat": self.h.owner, "message": message})
        assert saved["payload"] == payload.hex()
        evidence = DeliveryEvidence("sent", payload, saved["tag"])
        self.saved_receipts[operation] = evidence
        return evidence

    def outcome(self, reservation, outcome, receipt_sha, chat=None, message=None):
        operation = reservation["operation"]
        _, final = self.h.journal.operation(operation)
        _fields(final, phase="outcome", event="reminder", authority_epoch=self.h.epoch,
                evidence={"outcome": outcome, "receipt_sha256": receipt_sha})
        assert self.journal_heads()[0]["record_digest"] == sha256(record_bytes(final)).hexdigest()
        return dict(operation=operation, outcome=outcome, chat=chat, message=message, receipt_sha256=receipt_sha)

    def check_receipt_inventory(self):
        assert {path.name for path in self.h.receipts.root.iterdir()} == {
            f"{operation}.json" for operation in self.saved_receipts}

    def finish(self, slot_id, reservation, outcome, receipt_sha, *, message=None, attested=False, sent_message=None):
        state = outcome
        chat = self.h.owner if message is not None else None
        if sent_message is not None:
            assert attested and outcome == "uncertain" and message is None
            expected = self.outcome(reservation, "sent", receipt_sha, self.h.owner, sent_message)
        else:
            expected = self.outcome(reservation, outcome, receipt_sha, chat, message)
        additions = {"attempt": 1}
        if not attested:
            additions[OUTCOME] = 1
        rows = self.delta(additions, {"slot": {slot_id: {"state": state, "lease": None, "deadline": None,
                           "chat": chat, "message": message, "retry_after": None}}}, substep=f"worker-finish-{outcome}")
        _fields(self.state[OUTCOME][reservation["operation"]], **expected)
        (closed,) = rows["attempt"]
        _fields(closed, token=reservation["lease"], slot_id=slot_id, outcome=state, chat=chat, message=message)
        self.check_receipt_inventory()
        proof = {"slot": slot_id, "rule": reservation["rule"], "operation": reservation["operation"],
                 "lease": reservation["lease"], "state": state, "attempt": reservation["attempt"]}
        return proof

    def authenticate_sent(self, reservation, message):
        operation = reservation["operation"]
        evidence = self.receipt_evidence(operation, message)
        driver = JournalDelivery(self.h.journal, PostgresJournalDelivery(self.h.attestor, self.h.worker),
                                 lambda *_: None, self.h.receipts)
        claim, _ = driver.verified_sent(operation, evidence)
        assert (claim.lease, claim.rule_id) == (reservation["lease"], reservation["rule"])
        return claim, evidence

    def delivery(self):
        self.prepare()
        self.no_send("worker-early", before=self.due)
        self.wait_for_due(self.due, 130)
        seen = {}
        future = self.state["slot"][self.future].copy()
        self.recorded_tick(self.sent, seen, compete=True, due=self.due, before=self.interrupt_due)
        self.sent_reservation = seen["reservation"]
        _, evidence = self.authenticate_sent(self.sent_reservation, seen["message"])
        proof = self.finish(self.sent, self.sent_reservation, "sent", evidence_digest(evidence), message=seen["message"])
        _fields(future, state="pending", attempts=0)
        assert self.state["slot"][self.future] == future
        self.exclusive = seen["exclusive"]
        return proof | {"early_no_send": True, "transport": "synthetic-in-memory", "message": seen["message"],
                        "receipt_sha256": evidence_digest(evidence), "future_slot": self.future}

    def duplicate(self):
        assert self.exclusive
        self.no_send("worker-repeat", before=self.interrupt_due)
        return {"slot": self.sent, "operation": self.sent_reservation["operation"], "transport_calls": 0,
                "competing_worker_lease_denied": True}

    def cancelled_stale(self):
        self.no_send("worker-cancelled-stale", before=self.interrupt_due)
        now = self.h.database_now()
        for rule, ident in (self.cancelled, self.stale):
            slot = self.state["slot"][ident]
            assert datetime.fromisoformat(slot["due"]) <= now < self.interrupt_due
            _fields(slot, state="cancelled", attempts=0, chat=None, message=None)
            _fields(self.state["occurrence"][slot["occurrence"]], rule=rule, enabled=False)
            _fields(self.state["proposal"][rule], revision=2, state="cancelled")
        _fields(self.state["proposal"][self.replacement], revision=1, state="active")
        return {"cancelled_rule": self.cancelled[0], "cancelled_slot": self.cancelled[1], "stale_rule": self.stale[0],
                "stale_slot": self.stale[1], "replacement_rule": self.replacement, "transport_calls": 0}

    def interruption(self):
        self.wait_for_due(self.interrupt_due, 65)
        seen = {}
        worker = InterruptBeforeFinish(self.h.worker)
        try:
            self.recorded_tick(self.interrupted, seen, connection=worker, due=self.interrupt_due)
        except FinishInterrupted:
            pass
        else:
            raise AssertionError("worker did not reach interrupted SQL finish")
        assert "reservation" in seen, "interruption occurred without an independently observed send"
        reservation, message = seen["reservation"], seen["message"]
        assert worker.operation == reservation["operation"]
        claim, evidence = self.authenticate_sent(reservation, message)
        digest = evidence_digest(evidence)
        expected = self.outcome(reservation, "sent", digest, self.h.owner, message)
        (attested,) = self.delta({OUTCOME: 1}, substep="worker-interrupted-before-finish")[OUTCOME]
        _fields(attested, **expected)
        self.h.restart_worker()
        assert self.h.ready()
        deadline = datetime.fromisoformat(self.state["slot"][self.interrupted]["deadline"])
        self.no_send("worker-interrupted-lease-no-resend", before=deadline)

        # The harness explicitly finishes the authenticated, still-live lease.
        self.h.require_budget(TICK_MARGIN)
        assert deadline > self.h.database_now(), "interrupted lease expired before harness finish"
        PostgresJournalDelivery(self.h.attestor, self.h.worker).finish(claim, worker.operation, "sent", digest, evidence)
        proof = self.finish(self.interrupted, reservation, "sent", digest, message=message, attested=True)
        return proof | {"fault": FAULTS["WORKER-INTERRUPTED"], "restart_transport_calls": 0,
                        "message": message, "receipt_sha256": digest, "reconciliation": "harness-exact-live-lease-finish", "lease_still_live": True}

    def restart_custody(self):
        """W-04: real worker process kill and respawn against the SAME cluster, after WORKER-UNKNOWN left a slot uncertain."""
        from . import restart_adapters

        proof = restart_adapters.run_restart(self)
        restart_adapters.wait_released(self.h.admin)
        self.h.reopen_custody()
        self.h.open_worker()
        self.check_quarantine()
        return proof | {"post_reopen_tick_fenced": True}

    def check_quarantine(self):
        assert not self.h.ready()
        head, _ = self.journal_heads()
        calls = []
        try:
            self.tick(lambda *args: calls.append(args))
        except Exception as exc:
            assert getattr(exc, "sqlstate", None) == "P0001", "restart did not hit recording inspection"
        else:
            raise AssertionError("worker claim succeeded in uncertain state")
        assert not calls and self.journal_heads()[0] == head
        self.delta({}, substep="worker-reopened-quarantine")
        self.check_receipt_inventory()

    def expiry(self):
        """Expire an interrupted synthetic send, then settle only the authenticated paired receipt."""
        self.prepare()
        self.wait_for_due(self.due, 130)
        seen = {}
        worker = InterruptBeforeFinish(self.h.worker)
        try:
            self.recorded_tick(self.fenced, seen, connection=worker, due=self.due)
        except FinishInterrupted:
            pass
        else:
            raise AssertionError("worker did not interrupt before SQL finish")
        reservation, message = seen["reservation"], seen["message"]
        operation = reservation["operation"]
        assert worker.operation == operation and len(self.reminders.calls) == 1
        _, original = self.authenticate_sent(reservation, message)
        digest = evidence_digest(original)
        expected = self.outcome(reservation, "sent", digest, self.h.owner, message)
        (attested,) = self.delta({OUTCOME: 1}, substep="worker-expiry-before-finish")[OUTCOME]
        _fields(attested, **expected)
        head, _ = self.journal_heads()
        deadline = datetime.fromisoformat(self.state["slot"][self.fenced]["deadline"])
        self.h.worker_session.close()
        self.h.reopen_custody()
        assert self.journal_heads()[0] == head
        self.h.wait_until(deadline, 125)
        self.h.open_worker()
        _, evidence = self.authenticate_sent(reservation, message)
        assert evidence == original and self.h.database_now() >= deadline and self.h.ready()
        calls = []
        self.tick(lambda *args: calls.append(args))
        assert not calls and self.journal_heads()[0] == head
        proof = self.finish(self.fenced, reservation, "uncertain", digest, attested=True,
                            sent_message=message)
        self.check_quarantine()
        permit = self.settle_receipt(operation, evidence, message)
        return proof | {"state": "sent", "expired_lease_quarantined": True,
                        "receipt_sha256": digest, "permit": permit, "message": message,
                        "transport_calls": 1, "restart_transport_calls": 0,
                        "reconciliation": "reviewed-receipt-disabled-epoch"}

    def settle_receipt(self, operation, evidence, message):
        # Exercise the reviewed recovery port on this synthetic, disabled cluster only.
        h = self.h
        h.worker_session.close()
        h.gateway.close()
        # The installed e0034 guard requires a fresh validation bound to this
        # database, archive and recovery operation, even on a synthetic cluster.
        recovery = str(uuid4())
        identity = (h.archive_sha256, recovery)
        violations, = h.admin.execute(
            "SELECT e0034_restore.record_validation('beta','pre_fence',%s,%s,current_database())",
            identity).fetchone()
        assert violations == 0, "worker pre-fence validation failed"
        h.admin.execute(
            "SELECT e0034_restore.fence_with_validation('beta',%s,%s,current_database())", identity)
        epoch, enabled = h.admin.execute("SELECT epoch,enabled FROM beta.authority").fetchone()
        assert not enabled and str(epoch) != h.epoch
        h.journal.renew_epoch(str(epoch), h.archive_sha256, h.archive_checkpoint, operation_id=recovery)
        reviewer = ReviewedPostgresReceipt(h.journal, h.attestor, h.operator)
        driver = JournalDelivery(h.journal, PostgresJournalDelivery(h.attestor, h.worker),
                                 lambda *_: None, h.receipts)
        binding = reviewer.attest(driver, operation, evidence)
        permit = str(uuid4())
        review = sha256(canonical(dict(operation=operation, binding=binding, synthetic=True))).hexdigest()
        reviewer.review(permit, operation, binding, review, h.database_now() + timedelta(minutes=5))
        assert reviewer.consume(permit, driver, operation, evidence) is True
        assert h.admin.execute(
            "SELECT s.state,s.chat,s.message,s.attempts,s.lease,s.deadline FROM beta.slot s "
            "JOIN beta.recovered_delivery_resolution r ON s.id=r.slot "
            "WHERE r.permit=%s AND r.operation=%s", (permit, operation)).fetchall() == [
                ("sent", h.owner, message, 1, None, None)]
        final = self.snapshot()
        assert final["attempt"] == self.state["attempt"] and final[RESERVATION] == self.state[RESERVATION]
        assert final[OUTCOME] == self.state[OUTCOME] and len(self.reminders.calls) == 1
        assert h.journal.head == h.tip.read() and h.journal.head["authority_epoch"] == str(epoch)
        self.check_receipt_inventory()
        return permit

    def pre_send(self):
        return self.fencing_case("WORKER-PRE-SEND", NotAccepted, before_request=True)

    def unknown_outcome(self):
        return self.fencing_case("WORKER-UNKNOWN", TimeoutError)

    def fencing_case(self, case, fault, *, before_request=False):
        self.prepare()
        self.wait_for_due(self.due, 130)
        seen = {}
        request_count = len(self.reminders.calls)
        try:
            self.recorded_tick(self.fenced, seen, fault=fault, before_request=before_request, due=self.due)
        except InvalidTransition as exc:
            assert str(exc) == "Journaled delivery requires inspection"
        else:
            raise AssertionError("transport exception did not fence delivery")
        reservation = seen["reservation"]
        transport_calls = len(self.reminders.calls) - request_count
        assert transport_calls == (0 if before_request else 1)
        assert ("message" in seen) is not before_request
        operation = reservation["operation"]
        digest = sha256(canonical(dict(operation=operation, outcome="uncertain"))).hexdigest()
        proof = self.finish(self.fenced, reservation, "uncertain", digest)
        assert not self.h.ready()
        before, _ = self.journal_heads()
        previous = (self.message, list(self.reminders.calls))
        self.h.restart_worker()
        self.check_quarantine()
        calls = []
        store = PostgresJournalDelivery(self.h.attestor, self.h.worker)
        delivery = JournalDelivery(self.h.journal, store, lambda *args: calls.append(args), self.h.receipts)
        try:
            ReviewedPostgresReceipt(self.h.journal, self.h.attestor, self.h.operator).attest(delivery, operation, None)
        except InvalidTransition as exc:
            assert str(exc) == "No independently reconcilable sent outcome"
        else:
            raise AssertionError("unknown attempt accepted for reviewed receipt reconciliation")
        self.delta({}, substep="worker-uncertain-restart-and-reconcile")
        self.check_receipt_inventory()
        assert not calls and previous == (self.message, list(self.reminders.calls)) and self.journal_heads()[0] == before
        proof.update(fault=FAULTS[case], transport_calls=transport_calls, recording_ready=False,
                     positive_receipt=False, restart_transport_calls=0,
                     reconciliation="held-without-positive-receipt")
        if not before_request:
            proof["attempted_message"] = seen["message"]
        return proof


BIND_AND_MISSED = (
    ("WORKER-BIND", None, "pass"),
    ("WORKER-MISSED", CivilWorker.missed, "pass"),
)
PROFILES = {
    environment.WORKER_MODE: BIND_AND_MISSED + (
        ("WORKER-DUE", CivilWorker.delivery, "pass"),
        ("WORKER-DUPLICATE", CivilWorker.duplicate, "pass"),
        ("WORKER-CANCELLED-STALE", CivilWorker.cancelled_stale, "pass"),
        ("WORKER-INTERRUPTED", CivilWorker.interruption, "pass"),
    ),
    environment.WORKER_PRE_SEND_MODE: BIND_AND_MISSED + (("WORKER-PRE-SEND", CivilWorker.pre_send, "pass"),),
    environment.WORKER_UNKNOWN_MODE: BIND_AND_MISSED + (("WORKER-UNKNOWN", CivilWorker.unknown_outcome, "pass"),),
    environment.WORKER_EXPIRY_MODE: BIND_AND_MISSED + (("WORKER-EXPIRY", CivilWorker.expiry, "pass"),),
    environment.WORKER_RESTART_MODE: BIND_AND_MISSED + (
        ("WORKER-UNKNOWN", CivilWorker.unknown_outcome, "pass"),
        ("WORKER-RESTART", CivilWorker.restart_custody, "pass"),
    ),
}


def validate_proof(case, proof, archive_pin, raw_pin, history_pin):
    fenced = {"state": "uncertain", "attempt": 1, "recording_ready": False, "positive_receipt": False,
              "restart_transport_calls": 0, "reconciliation": "held-without-positive-receipt"}
    commitments = {
        "WORKER-BIND": {"archive_sha256": archive_pin, "raw_archive_sha256": raw_pin, "history_sha256": history_pin,
                        "runtime_sessions_closed_at_commit": True},
        "WORKER-MISSED": {"state": "cancelled", "lookback_seconds": 300, "transport_calls": 0},
        "WORKER-DUE": {"state": "sent", "attempt": 1, "early_no_send": True, "transport": "synthetic-in-memory"},
        "WORKER-DUPLICATE": {"transport_calls": 0, "competing_worker_lease_denied": True},
        "WORKER-CANCELLED-STALE": {"transport_calls": 0},
        "WORKER-PRE-SEND": fenced | {"transport_calls": 0},
        "WORKER-INTERRUPTED": {"state": "sent", "attempt": 1, "restart_transport_calls": 0,
                               "reconciliation": "harness-exact-live-lease-finish", "lease_still_live": True},
        "WORKER-UNKNOWN": fenced | {"transport_calls": 1},
        "WORKER-EXPIRY": {"state": "sent", "attempt": 1, "expired_lease_quarantined": True,
                          "transport_calls": 1, "restart_transport_calls": 0,
                          "reconciliation": "reviewed-receipt-disabled-epoch"},
        "WORKER-RESTART": {"state": "uncertain", "post_reopen_tick_fenced": True, "restart_transport_calls": 0, "worker_killed": True,
                           "worker_pid_replaced": True, "backend_replaced": True, "journal_head_matches_tip": True,
                           "receipt_custody_unchanged": True, "no_resend": True,
                           "reconciliation": "held-without-positive-receipt"},
    }[case]
    if case in FAULTS:
        commitments["fault"] = FAULTS[case]
    target.refuse(any(type(proof.get(key)) is not type(value) or value is None or proof[key] != value
                      for key, value in commitments.items()), "worker proof commitments differ")
    fields = {
        "WORKER-BIND": ("epoch operation", "approval_sha256 archive_sha256 raw_archive_sha256 history_sha256 plan_sha256", ""),
        "WORKER-MISSED": ("rule", "", "slot occurrence"),
        "WORKER-DUE": ("rule operation lease", "receipt_sha256", "slot future_slot message"),
        "WORKER-DUPLICATE": ("operation", "", "slot"),
        "WORKER-CANCELLED-STALE": ("cancelled_rule stale_rule replacement_rule", "", "cancelled_slot stale_slot"),
        "WORKER-PRE-SEND": ("rule operation lease", "", "slot"),
        "WORKER-INTERRUPTED": ("rule operation lease", "receipt_sha256", "slot message"),
        "WORKER-UNKNOWN": ("rule operation lease", "", "slot attempted_message"),
        "WORKER-EXPIRY": ("rule operation lease permit", "receipt_sha256", "slot message"),
        "WORKER-RESTART": ("", "", "killed_pid respawned_pid"),
    }[case]
    uuids, digests, numbers = (names.split() for names in fields)
    for names, pattern in ((uuids, r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"), (digests, r"[0-9a-f]{64}")):
        target.refuse(any(not isinstance(proof.get(key), str) or not re.fullmatch(pattern, proof[key]) for key in names),
                      "worker proof identity missing")
    target.refuse(any(type(proof.get(key)) is not int or proof[key] <= 0 for key in numbers),
                  "worker proof numeric identity missing")


def validate_relationships(rows):
    proofs = {row["id"]: row["proof"] for row in rows if row["outcome"] == "pass"}
    due, duplicate = (proofs.get(case) for case in ("WORKER-DUE", "WORKER-DUPLICATE"))
    if duplicate:
        target.refuse(not due or any(due[key] != duplicate[key] for key in ("slot", "operation")),
                      "duplicate witness does not identify the sent slot")
    for keys in (("slot", "future_slot", "cancelled_slot", "stale_slot"),
                 ("rule", "cancelled_rule", "stale_rule", "replacement_rule"),
                 ("lease",), ("operation",), ("message", "attempted_message")):
        values = [proof[key] for case, proof in proofs.items() if case != "WORKER-DUPLICATE"
                  for key in keys if key in proof]
        target.refuse(len(values) != len(set(values)), "worker case identities overlap")
