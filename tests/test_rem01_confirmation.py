"""REM-01: one-off civil confirmation versus the slot rows PostgreSQL committed.

The unittest process only orchestrates Docker. It starts a fresh, networkless
PG17 container from the pinned project image, applies every personal migration,
seeds invented identities 101/102 and runs ``--phase`` inside the pinned
application image (which carries psycopg) over a private tmpfs socket volume.
The phase drives the ordinary owner flow: ``dispatch_recorded`` preview, then
``LiveReview.callback_update`` through the journal-backed ``JournalGateway``
into ``beta.journal_decide``. Telegram is the in-memory ``Recorder``; no bot,
credential, network or personal database is used.

PostgreSQL's clock cannot be pinned, so each 07:00 scenario uses an equivalent
relative start time (a later minute boundary) with offsets ``[60, 0]``:

* early     – approval about 90 minutes before start ("before 06:00").
* late      – approval about 30 minutes before start ("at 06:30").
* crossing  – preview while the 60-minute reminder is still due in the future,
              approval after that due time has passed ("05:55 → 06:05").

When Docker or either pinned image is unavailable the PostgreSQL cases are
skipped with an explicit UNVERIFIED reason.
"""
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import time
import unittest
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
PG_IMAGE = "sha256:ff87138949ad9a46f32ff23bd6852b52ce024a13dffe9b4087be98292cdd3b4f"
APP_IMAGE = "sha256:fff0b1b58321339ad0de04804548cb8ff14c9a929e6eead08ce3cd96535493ca"
DATABASE = "dincharya_personal_candidate"
LABEL = "org.dincharya.rem01-fixture"
OWNER, BOT = 101, 102
MARKER = "REM01_RESULT "
SEED = f"""
INSERT INTO beta.authority(singleton,recipient,bot,enabled,lookback)
 VALUES(true,{OWNER},{BOT},true,interval '5 minutes');
GRANT personal_journal_delivery_test TO personal_gateway,personal_journal_attestor;
"""


# ---------------------------------------------------------------- phase (in the app container)

def _phase():
    from types import SimpleNamespace
    from zoneinfo import ZoneInfo

    import psycopg
    from psycopg import sql

    from dincharya.authority_journal import AuthorityJournal
    from dincharya.daily_live import LiveReview
    from dincharya.journal_runtime import JournalGateway
    from dincharya.personal_recorded import Recorder, dispatch_recorded

    ist = ZoneInfo("Asia/Kolkata")

    class Tip:
        def __init__(self, head):
            self.head = head

        def read(self):
            return self.head.copy()

        def advance(self, expected, updated):
            if self.head != expected:
                return False
            self.head = updated.copy()
            return True

    def connect(stack, role=None):
        cn = stack.enter_context(psycopg.connect(host="/var/run/postgresql", dbname=DATABASE, user="postgres",
                                                 autocommit=True, connect_timeout=5))
        if role:
            cn.execute(sql.SQL("SET SESSION AUTHORIZATION {}").format(sql.Identifier(role)))
        return cn

    with ExitStack() as stack:
        admin = connect(stack)
        gateway = connect(stack, "personal_gateway")
        attestor = connect(stack, "personal_journal_attestor")
        epoch, = admin.execute("SELECT epoch FROM beta.authority").fetchone()
        # The live runner acquires gateway ownership on connect; LiveReview does not.
        if gateway.execute("SELECT beta.acquire()").fetchone() != (True,):
            raise RuntimeError("gateway ownership")
        journal =stack.enter_context(AuthorityJournal.create(Path("/fixture/journal"), os.urandom(32),
                                                              authority_epoch=str(epoch)))
        journal.bind_tip_custodian(Tip(journal.head))
        recorder = Recorder(OWNER, BOT)
        review = LiveReview(gateway, "synthetic rem01 fixture signer only",
                            SimpleNamespace(owner=OWNER, bot=BOT, profile="daily"), recorder, lambda *_: None)
        review.journal_application = JournalGateway(journal, attestor, gateway)

        def db_now():
            return admin.execute("SELECT clock_timestamp()").fetchone()[0]

        def boundary(after):
            start = after.replace(second=0, microsecond=0) + timedelta(minutes=1)
            return start

        def preview(request, start):
            local = start.astimezone(ist)
            text = f"Schedule Walk {request} on {local:%Y-%m-%d} at {local:%H:%M}; 60 minutes before and at start"
            now = datetime.now(timezone.utc)
            result = dispatch_recorded(review, dict(update_id=request, message={
                "text": text, "date": int(now.timestamp()), "from": {"id": OWNER, "is_bot": False},
                "chat": {"id": OWNER, "type": "private"}}), now)
            message = recorder.messages[max(recorder.messages)]
            return dict(request=request, start=start, text=text, result=result, message=message,
                        preview_at=db_now())

        def callback(request, message, sender=OWNER):
            return dict(id=f"rem01-{request}", message=message, **{"from": {"id": sender, "is_bot": False}},
                        data=message["reply_markup"]["inline_keyboard"][0][0]["callback_data"])

        def approve(case):
            message = case["message"]
            before = journal.head["sequence"]
            approved_at = db_now()
            outcome = review.callback_update(case["request"] + 100, callback(case["request"], message),
                                             datetime.now(timezone.utc))
            proposal = message["reply_markup"]["inline_keyboard"][0][0]["callback_data"].split("/")[1]
            slots = admin.execute(
                """SELECT s.minutes,s.due,s.state FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence
                   WHERE o.rule=%s ORDER BY s.minutes DESC""", (proposal,)).fetchall()
            state, offsets, starts = admin.execute(
                "SELECT state,offsets,(starts+at_time) AT TIME ZONE 'Asia/Kolkata' FROM beta.proposal WHERE id=%s",
                (proposal,)).fetchone()
            return dict(
                preview_text=message["text"], preview_lead_s=(case["start"] - case["preview_at"]).total_seconds(),
                approval_lead_s=(case["start"] - approved_at).total_seconds(), outcome=outcome,
                confirmation=recorder.messages[message["message_id"]]["text"],
                confirmation_markup=recorder.messages[message["message_id"]]["reply_markup"],
                journal_records=journal.head["sequence"] - before, proposal_state=state, offsets=offsets,
                starts=starts.isoformat(), slot_rows=[[m, d.isoformat(), s] for m, d, s in slots],
                elapsed_slot_rows=sum(d <= approved_at for _, d, _ in slots))

        now = db_now()
        crossing = preview(23003, boundary(now + timedelta(minutes=60, seconds=3)))
        early = preview(23001, boundary(now + timedelta(minutes=90)))
        late = preview(23002, boundary(now + timedelta(minutes=30)))
        results = dict(early=approve(early), late=approve(late))
        due = crossing["start"] - timedelta(minutes=60)
        while db_now() <= due + timedelta(seconds=1):
            time.sleep(0.25)
        results["crossing"] = approve(crossing)

        # Replay and authorization of the same committed decision.
        message = early["message"]
        before = journal.head["sequence"]
        replay = review.callback_update(23201, callback(23001, message), datetime.now(timezone.utc))
        foreign = review.callback_update(23202, callback(23001, message, sender=905), datetime.now(timezone.utc))
        results["replay"] = dict(outcome=replay, foreign=foreign, journal_records=journal.head["sequence"] - before,
                                 slot_total=admin.execute("SELECT count(*) FROM beta.slot").fetchone()[0],
                                 sent=admin.execute("SELECT count(*) FROM beta.slot WHERE state<>'pending'").fetchone()[0],
                                 attempts=admin.execute("SELECT count(*) FROM beta.attempt").fetchone()[0],
                                 transport=list(recorder.calls), chats=sorted({m["chat"]["id"] for m in recorder.messages.values()}))
    print(MARKER + json.dumps(results, sort_keys=True, default=str), flush=True)


# ---------------------------------------------------------------- disposable orchestration

def _docker(*args, check=True, **kw):
    return subprocess.run(["docker", *args], check=check, capture_output=True, text=True, timeout=300, **kw)


def _blocker():
    if shutil.which("docker") is None:
        return "docker CLI is unavailable"
    try:
        for image in (PG_IMAGE, APP_IMAGE):
            if _docker("image", "inspect", "--format", "{{.Id}}", image, check=False).stdout.strip() != image:
                return f"pinned image {image[:19]} is not present locally"
    except (OSError, subprocess.SubprocessError) as exc:
        return f"docker is unusable: {type(exc).__name__}"
    return None


class DisposablePG17:
    def __init__(self):
        self.mark = secrets.token_hex(12)
        self.volume = f"dincharya-rem01-{self.mark}"
        self.container = None
        self.volume_created = False

    def __enter__(self):
        try:
            self._start()
        except BaseException:
            self.__exit__(None, None, None)
            raise
        return self

    def _start(self):
        _docker("volume", "create", "--label", f"{LABEL}={self.mark}", "--opt", "type=tmpfs", "--opt", "device=tmpfs",
                "--opt", "o=size=32m,nosuid,nodev,noexec", self.volume)
        self.volume_created = True
        self.container = _docker(
            "run", "--network", "none", "--pull", "never", "-d", "--label", f"{LABEL}={self.mark}",
            "--tmpfs", "/var/lib/postgresql/data", "--mount", f"type=volume,src={self.volume},dst=/var/run/postgresql",
            "-e", "POSTGRES_PASSWORD", "-e", f"POSTGRES_DB={DATABASE}", PG_IMAGE, "-c", "listen_addresses=",
            env={**os.environ, "POSTGRES_PASSWORD": secrets.token_hex(32)}).stdout.strip()
        for _ in range(90):
            if (_docker("exec", self.container, "cat", "/proc/1/comm", check=False).stdout.strip() == "postgres"
                    and self.psql("SELECT 1", check=False).returncode == 0):
                break
            time.sleep(0.5)
        else:
            raise RuntimeError("disposable PG17 did not become ready")
        migrations = sorted((ROOT / "database/personal").glob("00[0-9][0-9]_*.sql"))
        assert [p.name[:4] for p in migrations] == [f"{n:04}" for n in range(1, len(migrations) + 1)]
        for path in migrations:
            result = self.psql(path.read_text(), check=False)
            if result.returncode:
                raise RuntimeError(f"migration {path.name} failed: {result.stderr[-400:]}")
        self.psql(SEED)
        self.migrations = len(migrations)

    def psql(self, script, check=True):
        return _docker("exec", "-i", self.container, "psql", "-XqAt", "-v", "ON_ERROR_STOP=1", "-U", "postgres",
                       "-d", DATABASE, "-f", "-", input=script, check=check)

    def phase(self):
        result = _docker(
            "run", "--rm", "--network", "none", "--pull", "never", "--read-only", "--user", "0:0",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--label", f"{LABEL}={self.mark}",
            "--tmpfs", "/fixture:mode=0700", "--mount", f"type=volume,src={self.volume},dst=/var/run/postgresql",
            "--mount", f"type=bind,src={ROOT},dst=/repo,readonly", "-w", "/repo",
            "-e", "PYTHONPATH=/repo", "-e", "PYTHONDONTWRITEBYTECODE=1",
            "--entrypoint", "python", APP_IMAGE, "-B", "tests/test_rem01_confirmation.py", "--phase", check=False)
        lines = [line for line in result.stdout.splitlines() if line.startswith(MARKER)]
        if result.returncode or len(lines) != 1:
            raise RuntimeError(f"phase failed rc={result.returncode}: {result.stderr[-2000:]}")
        return json.loads(lines[0][len(MARKER):])

    def __exit__(self, *exc):
        if self.container:
            if _docker("inspect", "-f", f'{{{{index .Config.Labels "{LABEL}"}}}}', self.container,
                       check=False).stdout.strip() == self.mark:
                _docker("rm", "-fv", self.container, check=False)
        if self.volume_created:
            if _docker("volume", "inspect", "-f", f'{{{{index .Labels "{LABEL}"}}}}', self.volume,
                       check=False).stdout.strip() == self.mark:
                _docker("volume", "rm", self.volume, check=False)
        return False


# ---------------------------------------------------------------- tests

class ConfirmationAgainstPostgresTest(unittest.TestCase):
    """Compare each owner confirmation with the rows PostgreSQL actually committed."""

    @classmethod
    def setUpClass(cls):
        blocker = _blocker()
        if blocker:
            raise unittest.SkipTest(f"UNVERIFIED: real disposable PG17 path cannot run: {blocker}")
        with DisposablePG17() as pg:
            cls.migrations = pg.migrations
            cls.observed = pg.phase()
        if os.environ.get("REM01_SHOW"):
            print(json.dumps(cls.observed, indent=1, sort_keys=True), file=sys.stderr)

    def scenario(self, name):
        return self.observed[name]

    def test_early_approval_saves_and_reports_both_reminders(self):
        case = self.scenario("early")
        self.assertGreater(case["approval_lead_s"], 3600)
        self.assertEqual(case["outcome"], "Already confirmed. To change it, request a new review.")
        self.assertEqual((case["proposal_state"], case["offsets"]), ("active", [0, 60]))
        self.assertEqual([(m, s) for m, _, s in case["slot_rows"]], [(60, "pending"), (0, "pending")])
        self.assertEqual(case["elapsed_slot_rows"], 0)
        self.assertEqual(case["journal_records"], 2)
        self.assertTrue(case["confirmation"].startswith("Confirmed · Walk 23001\n"))
        self.assertTrue(case["confirmation"].endswith("\nReminders: at start, 60 min before"))
        self.assertNotIn("passed", case["confirmation"])
        self.assertEqual(case["confirmation_markup"], {"inline_keyboard": []})

    def test_late_approval_saves_start_only_and_reports_elapsed_offset(self):
        case = self.scenario("late")
        self.assertLess(case["approval_lead_s"], 3600)
        self.assertEqual((case["proposal_state"], case["offsets"]), ("active", [0, 60]))
        self.assertEqual([(m, s) for m, _, s in case["slot_rows"]], [(0, "pending")])
        self.assertEqual(case["elapsed_slot_rows"], 0)
        self.assertTrue(case["confirmation"].endswith(
            "\nReminders: at start\nAlready passed, not sent: 60 min before"))

    def test_preview_before_and_approval_after_due_reports_actual_outcome(self):
        case = self.scenario("crossing")
        self.assertGreater(case["preview_lead_s"], 3600)
        self.assertLess(case["approval_lead_s"], 3600)
        self.assertIn("Reminders: at start, 60 min before", case["preview_text"])
        self.assertEqual([(m, s) for m, _, s in case["slot_rows"]], [(0, "pending")])
        self.assertEqual(case["elapsed_slot_rows"], 0)
        self.assertTrue(case["confirmation"].endswith(
            "\nReminders: at start\nAlready passed, not sent: 60 min before"))

    def test_replay_and_foreign_sender_change_nothing(self):
        replay = self.scenario("replay")
        self.assertEqual(replay["outcome"], "Already confirmed. To change it, request a new review.")
        self.assertEqual(replay["foreign"], "denied")
        self.assertEqual(replay["journal_records"], 0)
        self.assertEqual((replay["slot_total"], replay["sent"], replay["attempts"]), (4, 0, 0))
        self.assertEqual(replay["chats"], [OWNER])
        self.assertEqual(replay["transport"], ["sendMessage"] * 3 + ["editMessageText"] * 3 + ["answerCallbackQuery"])


class ConfirmationRenderingTest(unittest.TestCase):
    """Offline guard: the reminder line follows the committed rows, not the preview."""

    def review(self, decision, reminders, personal=True):
        from dincharya.daily_review import Review

        class Personal(Review):
            decision_reminders = True

        conn = Mock(autocommit=True)
        calls = []

        def execute(statement, params=None):
            calls.append(statement)
            result = Mock()
            if "current_database" in statement:
                result.fetchone.return_value = Review.database_identity
            elif "ui_decide" in statement:
                result.fetchone.return_value = decision
            elif "ui_decision_reminders" in statement:
                result.fetchall.return_value = reminders
            elif "ui_finish" in statement:
                result.fetchone.return_value = (True,)
            else:
                raise AssertionError(statement)
            return result

        conn.execute.side_effect = execute
        sent = []

        def record(method, body):
            sent.append((method, body))
            return {"ok": True, "result": True if method == "answerCallbackQuery" else dict(
                message_id=body.get("message_id", 7), chat=dict(id=OWNER, type="private"),
                text=body["text"], **{"from": dict(id=BOT, is_bot=True)})}

        review = (Personal if personal else Review)(conn, "k" * 32, OWNER, BOT, record)
        query = {"id": "q", "from": {"id": OWNER, "is_bot": False}, "data": "confirm/" + "1" * 8 + "-1111-4111-8111-" + "1" * 12,
                 "message": {"message_id": 7, "chat": {"id": OWNER, "type": "private"}, "from": {"id": BOT, "is_bot": True}}}
        return review.callback(query), sent, calls

    def test_rows_drive_saved_and_elapsed_lines(self):
        from datetime import date, time as clock
        decision = ("active", "editMessageText", "t", "Walk", date(2027, 1, 2), clock(7))
        _, sent, _ = self.review(decision, [(0, True), (60, False)])
        self.assertEqual(sent[0][1]["text"], "Confirmed · Walk\n02 Jan 2027 · 07:00 AM IST\n"
                                             "Reminders: at start\nAlready passed, not sent: 60 min before")
        _, sent, _ = self.review(decision, [(0, False), (60, False)])
        self.assertTrue(sent[0][1]["text"].endswith("\nReminders: none\nAlready passed, not sent: at start, 60 min before"))

    def test_recurring_rules_and_rehearsal_schema_keep_existing_text(self):
        from datetime import date, time as clock
        decision = ("active", "editMessageText", "t", "Walk", date(2027, 1, 2), clock(7))
        _, sent, _ = self.review(decision, [])
        self.assertEqual(sent[0][1]["text"], "Confirmed · Walk\n02 Jan 2027 · 07:00 AM IST")
        _, sent, calls = self.review(decision, [(0, True)], personal=False)
        self.assertEqual(sent[0][1]["text"], "Confirmed · Walk\n02 Jan 2027 · 07:00 AM IST")
        self.assertFalse(any("ui_decision_reminders" in c for c in calls))

    def test_non_confirmation_outcomes_do_not_query_reminders(self):
        from datetime import date, time as clock
        for decision in (("expired", "editMessageText", "t", "Walk", date(2027, 1, 2), clock(7)),
                         ("active", "answerCallbackQuery", "t", "Walk", date(2027, 1, 2), clock(7))):
            _, sent, calls = self.review(decision, [])
            self.assertFalse(any("ui_decision_reminders" in c for c in calls))
            self.assertNotIn("Reminders", sent[0][1]["text"])


if __name__ == "__main__":
    if sys.argv[1:] == ["--phase"]:
        _phase()
    else:
        unittest.main()
