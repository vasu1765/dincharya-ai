"""M2 completion native verification: one disposable PG17 owner-flow run over the release schema.

Reuses the REM-01 disposable orchestration (networkless pinned PG17, pinned application image, invented identities
101/102, in-memory Telegram ``Recorder``, journal-backed ``JournalGateway``). Nothing touches a personal database,
credential, bot or network. ``M2C_RELEASE_CHAIN=1`` also applies the pinned e0034 and e0035 release migrations after
0001..0033, so the conflict router attaches. Without it, the production 0001..0033 schema is exercised.

Scenarios: a four-digit duration and natural reminder wording (SCH-03/04, REM-05), reminder slots across one-off, daily, weekly
and annual recurrence (REM-01, REM-04), preference precedence (PREF-01/03/06/07, REM-07), /abort and context safety
(NLP-03, NLP-09, UX-10, SEC-04), the lunar approval contract (a contradictory answer saves nothing), and conflict
router attachment on the release chain. Skipped as UNVERIFIED when
Docker or a pinned image is unavailable. Execution needs separate authorization.

``M2C_UPGRADE=1`` is the populated upgrade instead: the same owner flows populate a 0001..0033 database, every beta
table is fingerprinted over its 0033 columns, the pinned e0034/e0035 chain is installed on top, and the fingerprints
must be unchanged (rules, occurrences, reminder slots, preferences, journal intents and operations). It does not replace
the restored schema-0032 release rehearsal.
"""
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rem01_confirmation_native as base  # noqa: E402

MARKER = "M2C_RESULT "
OWNER, BOT = base.OWNER, base.BOT
RELEASE_CHAIN = os.environ.get("M2C_RELEASE_CHAIN") == "1"
UPGRADE = os.environ.get("M2C_UPGRADE") == "1"
# Tables the populated phase must have written, so an empty table cannot pass as preserved.
POPULATED = ("authority", "journal_intent", "journal_operation", "occurrence", "preference_head",
             "preference_revision", "proposal", "slot")
IDENTIFIER = __import__("re").compile(r"[a-z_][a-z0-9_]*")
PINS = base.SOURCE / "database/experimental/stage1/archive_lifecycle/MIGRATION_PINS.txt"
UNIFIED = base.SOURCE / "database/experimental/unified"


def _phase(socket_dir="/var/run/postgresql", *, journal_dir=Path("/fixture/journal")):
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
        cn = stack.enter_context(psycopg.connect(host=socket_dir, dbname=base.DATABASE, user="postgres",
                                                 autocommit=True, connect_timeout=5))
        if role:
            cn.execute(sql.SQL("SET SESSION AUTHORIZATION {}").format(sql.Identifier(role)))
        return cn

    results = {}
    with ExitStack() as stack:
        admin = connect(stack)
        gateway = connect(stack, "personal_gateway")
        attestor = connect(stack, "personal_journal_attestor")
        epoch, = admin.execute("SELECT epoch FROM beta.authority").fetchone()
        if gateway.execute("SELECT beta.acquire()").fetchone() != (True,):
            raise RuntimeError("gateway ownership")
        journal = stack.enter_context(AuthorityJournal.create(journal_dir, os.urandom(32), authority_epoch=str(epoch)))
        journal.bind_tip_custodian(Tip(journal.head))
        recorder = Recorder(OWNER, BOT)
        review = LiveReview(gateway, "synthetic m2 completion fixture signer only",
                            SimpleNamespace(owner=OWNER, bot=BOT, profile="daily"), recorder, lambda *_: None)
        review.journal_application = JournalGateway(journal, attestor, gateway)
        configure = getattr(review, "configure_conflict_router", None)
        if configure is not None:
            configure()
        results["conflict_router"] = getattr(review, "conflict_router", None) is not None

        def db_now():
            return admin.execute("SELECT clock_timestamp()").fetchone()[0]

        def count(table):
            return admin.execute(sql.SQL("SELECT count(*) FROM beta.{}").format(sql.Identifier(table))).fetchone()[0]

        def say(request, text):
            now = datetime.now(timezone.utc)
            before = max(recorder.messages, default=0)
            result = dispatch_recorded(review, dict(update_id=request, message={
                "text": text, "date": int(now.timestamp()), "from": {"id": OWNER, "is_bot": False},
                "chat": {"id": OWNER, "type": "private"}}), now)
            latest = max(recorder.messages, default=0)
            return result, (recorder.messages[latest] if latest > before else None)

        def press(request, message):
            data = message["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
            query = dict(id=f"m2c-{request}", message=message, data=data, **{"from": {"id": OWNER, "is_bot": False}})
            return review.callback_update(request, query, datetime.now(timezone.utc)), data.split("/")[-1]

        def proposal(token, approved_at=None):
            state, offsets, frequency, duration = admin.execute(
                "SELECT state,offsets,frequency,duration_minutes FROM beta.proposal WHERE id=%s", (token,)).fetchone()
            rows = admin.execute(
                """SELECT o.id,o.starts,coalesce(array_agg(s.minutes ORDER BY s.minutes)
                          FILTER (WHERE s.minutes IS NOT NULL),'{}')
                   FROM beta.occurrence o LEFT JOIN beta.slot s ON s.occurrence=o.id
                   WHERE o.rule=%s GROUP BY o.id,o.starts ORDER BY o.starts""", (token,)).fetchall()
            # Occurrences far enough ahead that no offset had elapsed at approval must carry every offset.
            lead = timedelta(minutes=max(offsets or [0]) + 2)
            clear = [list(minutes) for _, starts, minutes in rows if approved_at and starts - lead > approved_at]
            return dict(state=state, offsets=offsets, frequency=frequency, duration=duration,
                        occurrences=len(rows), clear_slot_sets=clear)

        def schedule(request, text):
            result, preview = say(request, text)
            if preview is None or not preview.get("reply_markup", {}).get("inline_keyboard"):
                return dict(result=str(result), preview=preview and preview.get("text"))
            approved_at = db_now()
            outcome, token = press(request + 100, preview)
            return dict(result=str(result), outcome=outcome, preview=preview["text"], **proposal(token, approved_at))

        start = (db_now() + timedelta(days=3)).astimezone(ist)
        day = f"{start:%Y-%m-%d}"
        # SCH-03/SCH-04 and REM-05: a four-digit duration and natural reminder wording persist exactly. The block sits
        # alone on its own day, clear of the daily 06:30, weekly and annual fixtures below.
        isolated = f"{start + timedelta(days=5):%Y-%m-%d}"
        results["duration_long"] = schedule(31001, f"Schedule Study on {isolated} at 06:40 for 1000 minutes; at the start")
        results["advance"] = schedule(31002, f"Schedule Call on {day} at 18:20; 1 hour in advance")
        results["invalid"] = {text: str(say(31010 + n, text)[0]) for n, text in enumerate((
            f"Schedule Bad on {day} at 25:00", f"Schedule Bad on {day} at 18:20 for 1441 minutes"))}
        results["invalid_proposals"] = admin.execute(
            "SELECT count(*) FROM beta.proposal WHERE title ILIKE 'bad%'").fetchone()[0]
        # REM-01/REM-04: every projected occurrence carries the same reminder set across recurrence types.
        results["daily"] = schedule(31003, "Schedule Walk every day at 06:30; 15 minutes before and at start")
        results["weekly"] = schedule(31004, f"Schedule Study every {start:%A} at 16:30; 1 hour before")
        results["annual"] = schedule(31005, f"Schedule Anniversary every year on {start:%m-%d} at 07:00; none")
        # PREF/REM-07: a saved default applies only when the request has no explicit reminders.
        _, pref = say(31006, "/settings set reminder_offsets 30 min before")
        results["preference_outcome"] = press(31106, pref)[0] if pref and pref.get("reply_markup") else None
        results["default_applied"] = schedule(31007, f"Schedule Read on {day} at 20:00")
        results["explicit_wins"] = schedule(31008, f"Schedule Nap on {day} at 14:00; none")
        # NLP-03/NLP-09/UX-10/SEC-04: /abort and stale clarifications never mutate or merge.
        snapshot = {table: count(table) for table in ("proposal", "occurrence", "slot")}
        _, shown = say(31009, f"Schedule Tea on {day} at 17:00; at start")
        after_preview = count("proposal")
        abort_reply, _ = say(31011, "/abort")
        results["abort"] = dict(reply=str(abort_reply), proposals_before=snapshot["proposal"],
                                after_preview=after_preview, after_abort=count("proposal"),
                                slots_unchanged=count("slot") == snapshot["slot"])
        if shown and shown.get("reply_markup"):
            outcome, token = press(31111, shown)
            results["abort"]["preview_still_approvable"] = dict(outcome=outcome, **proposal(token))
        say(31012, "Schedule yoga every Krishna Dashami")
        opened = getattr(review, "pending_lunar_natural", None) is not None
        before = count("proposal")
        dentist = schedule(31013, f"Schedule Dentist on {day} at 17:30")
        results["context_switch"] = dict(lunar_question_opened=opened, new_proposals=count("proposal") - before,
                                         dentist=dentist, lunar_titles=admin.execute(
                                             "SELECT count(*) FROM beta.proposal WHERE title ILIKE '%%dentist%%' "
                                             "AND frequency<>'once'").fetchone()[0])
        # Approval contract: a contradictory answer to the real approval question clarifies and saves nothing.
        say(31014, "Schedule meditation every Krishna Dashami at 7 AM")
        asked = getattr(review, "pending_lunar_natural", None) is not None
        saved = {table: count(table) for table in ("proposal", "occurrence", "slot")}
        contradictory, _ = say(31015, "automatic; scratch that")
        results["approval_contract"] = dict(
            question_opened=asked, reply=str(contradictory), question_cleared=review.pending_lunar_natural is None,
            unchanged=saved == {table: count(table) for table in ("proposal", "occurrence", "slot")})
        results["postgres_version"], = admin.execute("SHOW server_version").fetchone()
    print(MARKER + json.dumps(results, sort_keys=True, default=str), flush=True)


def release_chain():
    """The pinned e0034 then e0035 files, in order, each matching its digest (checked before Docker starts)."""
    import hashlib

    ordered = []
    for line in PINS.read_text().splitlines():
        if line.strip() and not line.startswith("#"):
            _, kind, digest, name = line.split("\t")
            if kind == "experimental":
                ordered.append((base.SOURCE / "database/experimental/stage1/migration" / name, digest))
    for line in (UNIFIED / "MANIFEST.sha256").read_text().splitlines():
        digest, name = line.split("  ", 1)
        ordered.append((UNIFIED / name, digest))
    expected = [f"e0034_{n:02d}" for n in range(10)] + [f"e0035_{n:02d}" for n in range(10)]
    if [path.name[:8] for path, _ in ordered] != expected:
        raise RuntimeError("release chain pins are not e0034_00..09 then e0035_00..09")
    for path, digest in ordered:
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise RuntimeError(f"release migration changed: {path.name}")
    return [path for path, _ in ordered]


def fingerprint_sql(columns):
    """One query: per table, row count and an order-independent digest over the given columns only."""
    parts = []
    for table in sorted(columns):
        names = columns[table]
        if not IDENTIFIER.fullmatch(table) or not names or not all(IDENTIFIER.fullmatch(c) for c in names):
            raise ValueError(f"unexpected identifier in {table}")
        row = ",".join(f'"{c}"' for c in names)
        parts.append(f"SELECT '{table}',count(*),md5(coalesce(string_agg(r,E'\\n' ORDER BY r),'')) "
                     f'FROM (SELECT ROW({row})::text AS r FROM beta."{table}") s')
    return "\nUNION ALL\n".join(parts) + ";"


def check_modes():
    if RELEASE_CHAIN and UPGRADE:
        raise RuntimeError("M2C_RELEASE_CHAIN and M2C_UPGRADE are separate runs")


class CompletionPG17(base.DisposablePG17):
    def _start(self):
        super()._start()
        if RELEASE_CHAIN:
            self.install_release_chain()

    def install_release_chain(self):
        for path in release_chain():
            self.apply(path)

    def columns(self):
        out = self.psql("SELECT c.table_name||' '||string_agg(c.column_name,' ' ORDER BY c.ordinal_position) "
                        "FROM information_schema.columns c JOIN information_schema.tables t USING (table_schema,table_name) "
                        "WHERE c.table_schema='beta' AND t.table_type='BASE TABLE' GROUP BY c.table_name;").stdout
        return {name: cols for name, *cols in (line.split() for line in out.splitlines() if line.strip())}

    def fingerprint(self, columns):
        out = self.psql(fingerprint_sql(columns)).stdout
        return {name: [int(rows), digest] for name, rows, digest in (line.split("|") for line in out.splitlines() if line)}

    def apply(self, path):
        result = self.psql(path.read_text(), check=False)
        if result.returncode:
            raise RuntimeError(f"migration {path.name} failed: {result.stderr[-400:]}")

    def phase(self):
        here = Path(__file__).resolve()
        result = base._docker(
            "run", "--rm", "--network", "none", "--pull", "never", "--read-only", "--user", "0:0", *base.LIMITS,
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--label", f"{base.LABEL}={self.mark}",
            "--tmpfs", "/fixture:mode=0700", "--mount", f"type=volume,src={self.volume},dst=/var/run/postgresql",
            "--mount", f"type=bind,src={base.SOURCE},dst=/repo,readonly", "-w", "/repo",
            "-e", "PYTHONPATH=/repo", "-e", "PYTHONDONTWRITEBYTECODE=1", "--entrypoint", "python", base.APP_IMAGE,
            "-B", f"/repo/{here.relative_to(base.ROOT)}", "--phase", check=False)
        lines = [line for line in result.stdout.splitlines() if line.startswith(MARKER)]
        if result.returncode or len(lines) != 1:
            raise RuntimeError(f"phase failed rc={result.returncode}: {result.stderr[-2000:]}")
        return json.loads(lines[0][len(MARKER):])


class CompletionAgainstPostgresTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        check_modes()
        if UPGRADE:
            raise unittest.SkipTest("M2C_UPGRADE=1 runs PopulatedUpgradeTest only")
        if RELEASE_CHAIN:
            release_chain()  # verify pins before any container starts
        blocker = base._blocker()
        if blocker:
            raise unittest.SkipTest(f"UNVERIFIED: real disposable PG17 path cannot run: {blocker}")
        with CompletionPG17() as pg:
            cls.observed = pg.phase()
        if os.environ.get("M2C_SHOW"):
            print(json.dumps(cls.observed, indent=1, sort_keys=True), file=sys.stderr)

    def active(self, name, frequency):
        case = self.observed[name]
        self.assertEqual((case.get("state"), case.get("frequency")), ("active", frequency), case)
        return case

    def test_duration_and_natural_wording_persist(self):
        self.assertEqual((self.active("duration_long", "once")["duration"], self.observed["duration_long"]["offsets"]),
                         (1000, [0]))
        self.assertEqual(self.active("advance", "once")["offsets"], [60])

    def test_invalid_time_and_duration_never_reach_the_database(self):
        self.assertEqual(self.observed["invalid_proposals"], 0)
        self.assertIn("Give a duration from one minute to 24 hours.", self.observed["invalid"].values())

    def test_reminder_slots_consistent_across_recurrence(self):
        for name, frequency, offsets in (("daily", "daily", [0, 15]), ("weekly", "weekly", [60]),
                                         ("annual", "yearly", [])):
            with self.subTest(name=name):
                case = self.active(name, frequency)
                self.assertEqual(case["offsets"], offsets)
                self.assertGreaterEqual(len(case["clear_slot_sets"]), 1)
                self.assertEqual(case["clear_slot_sets"], [offsets] * len(case["clear_slot_sets"]))

    def test_preference_default_and_explicit_precedence(self):
        self.assertEqual(self.active("default_applied", "once")["offsets"], [30])
        self.assertEqual(self.active("explicit_wins", "once")["offsets"], [])

    def test_abort_changes_nothing_saved_and_keeps_shown_preview(self):
        abort = self.observed["abort"]
        self.assertTrue(abort["reply"].startswith("Cancelled the unfinished request."))
        self.assertEqual(abort["after_abort"], abort["after_preview"])
        self.assertTrue(abort["slots_unchanged"])
        self.assertEqual(abort["preview_still_approvable"]["state"], "active")

    def test_stale_lunar_clarification_never_merges_into_civil_request(self):
        switch = self.observed["context_switch"]
        self.assertTrue(switch["lunar_question_opened"])
        self.assertEqual((switch["new_proposals"], switch["lunar_titles"]), (1, 0))
        self.assertEqual((switch["dentist"]["state"], switch["dentist"]["frequency"]), ("active", "once"))

    def test_contradictory_approval_answer_clarifies_without_saving(self):
        case = self.observed["approval_contract"]
        self.assertTrue(case["question_opened"], case)
        self.assertTrue(case["reply"].startswith("Reply first only or automatic."), case)
        self.assertTrue(case["question_cleared"] and case["unchanged"], case)

    def test_conflict_router_attaches_only_on_release_chain(self):
        self.assertEqual(self.observed["conflict_router"], RELEASE_CHAIN)


class PopulatedUpgradeTest(unittest.TestCase):
    """A populated 0033 database keeps every pre-existing row across the e0034/e0035 installation."""

    @classmethod
    def setUpClass(cls):
        check_modes()
        if not UPGRADE:
            raise unittest.SkipTest("populated upgrade runs only with M2C_UPGRADE=1")
        release_chain()  # verify pins before any container starts
        blocker = base._blocker()
        if blocker:
            raise unittest.SkipTest(f"UNVERIFIED: real disposable PG17 path cannot run: {blocker}")
        with CompletionPG17() as pg:
            if pg.migrations != 33:
                raise RuntimeError("the populated upgrade starts from schema 0033")
            cls.populated = pg.phase()
            cls.columns = pg.columns()
            cls.before = pg.fingerprint(cls.columns)
            pg.install_release_chain()
            cls.after = pg.fingerprint(cls.columns)
            cls.new_columns, = pg.psql("SELECT count(*) FILTER (WHERE generation<>1 OR override_offer IS NOT NULL) "
                                       "FROM beta.occurrence;").stdout.split()
            cls.invalid_constraints = pg.psql(
                "SELECT count(*) FROM pg_constraint WHERE connamespace='beta'::regnamespace AND NOT convalidated;"
            ).stdout.split()
        print("M2C_UPGRADE " + json.dumps(dict(before=cls.before, after=cls.after), sort_keys=True), file=sys.stderr)

    def test_population_reached_the_tables_under_test(self):
        self.assertEqual(self.populated["daily"].get("state"), "active", self.populated["daily"])
        for table in POPULATED:
            with self.subTest(table=table):
                self.assertGreater(self.before[table][0], 0)

    def test_every_preexisting_row_is_preserved(self):
        self.assertEqual(sorted(self.after), sorted(self.before))
        for table in sorted(self.before):
            with self.subTest(table=table):
                self.assertEqual(self.after[table], self.before[table])

    def test_added_columns_default_and_constraints_validate(self):
        self.assertEqual(self.new_columns, "0")
        self.assertEqual(self.invalid_constraints, ["0"])


if __name__ == "__main__":
    if sys.argv[1:] == ["--phase"]:
        _phase()
    else:
        unittest.main()
