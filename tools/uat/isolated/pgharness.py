"""PgHarness: the concrete real-persistence harness for the disposable PostgreSQL smoke.

It drives the ACTUAL dincharya LiveReview (daily_live), daily_review callback path, journal runtime binding and SQL
functions of the reviewed release over a bound disposable PostgreSQL, with an independent oracle connection (the
postgres administrator session, never the application's gateway). Follows tests/native_recovery_receipt.py
(functional(): non-fresh role path, SegmentedJournal, RuntimeCustody, Recorder, LiveReview) and
tests/experimental_unified/gateway_journey.py (roles via SET SESSION AUTHORIZATION, authority row).

Honest limits (not faked): reminder delivery has no injected clock in the worker, so deliver_due raises HarnessBlocked;
pause/resume need configure_conflict_router and are part of the functional-expansion draft; if the release schema refuses
the runtime binding, bind() raises HarnessBlocked and retains the failure context for smoke diagnostics.
"""
from contextlib import ExitStack
from datetime import datetime, timezone
import os
from pathlib import Path
from secrets import token_bytes, token_hex
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from . import lifecycle, oracle

ROLES = ("personal_gateway", "personal_worker", "personal_journal_attestor", "personal_operator")
IDENTITY_SQL = ("SELECT current_database(),(SELECT system_identifier::text FROM pg_control_system()),"
                "inet_server_addr() IS NULL,current_setting('unix_socket_directories'),current_setting('server_version_num')::int")


class IdentityMismatch(Exception):
    pass


def check_identity(row, expect_database, expect_sysid):
    """The in-container, connect-time identity proof: the host-observed system identifier must match."""
    database, sysid, no_tcp, sockdirs, version = row
    if (database, sysid, no_tcp, sockdirs) != (expect_database, expect_sysid, True, "/var/run/postgresql") or version != 170011:
        raise IdentityMismatch("connected cluster is not the observed disposable cluster")
    return True


class DurableTip:
    """Independent tip witness (same shape as tests/native_recovery_receipt.DurableFixtureTip)."""

    def __init__(self, folder):
        self.folder = Path(folder)

    def _write(self, head):
        from dincharya.lunar_persistence import canonical
        temp = self.folder / "head.tmp"
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as handle:
            handle.write(canonical(head))
        os.replace(temp, self.folder / "head.json")

    def initialize(self, head):
        self.folder.mkdir(mode=0o700)
        self._write(head)

    def read(self):
        import json
        return json.loads((self.folder / "head.json").read_text())

    def advance(self, expected, updated):
        if self.read() != expected:
            return False
        self._write(updated)
        return True


class PgHarness:
    evidence = "real-persistence"

    def __init__(self, socket, owner, bot, expect_database, expect_sysid, connect=None):
        self.socket, self.owner, self.bot = socket, owner, bot
        self.expect_database, self.expect_sysid = expect_database, expect_sysid
        self._connect = connect or self._psycopg_connect
        self.stack, self.n = ExitStack(), 40000
        self.review = self.recorder = self.admin = None

    def _psycopg_connect(self, role=None):
        import psycopg
        from psycopg import sql
        cn = self.stack.enter_context(psycopg.connect(host=self.socket, dbname=self.expect_database, user="postgres",
                                                      autocommit=True, connect_timeout=5))
        cn.execute("SET lock_timeout = '12s'")
        cn.execute("SET statement_timeout = '25s'")
        if role:
            cn.execute(sql.SQL("SET SESSION AUTHORIZATION {}").format(sql.Identifier(role)))
        return cn

    def bind(self):
        self.bind_stage = "connect-admin"
        self.admin = self._connect()
        self.bind_stage = "check-database-identity"
        check_identity(self.admin.execute(IDENTITY_SQL).fetchone(), self.expect_database, self.expect_sysid)
        self.bind_stage = "check-database-freshness"
        if self.admin.execute("SELECT EXISTS(SELECT FROM beta.authority) OR EXISTS(SELECT FROM beta.proposal)").fetchone() != (False,):
            raise IdentityMismatch("cluster is not fresh")
        self.bind_stage = "import-runtime"
        from dincharya.daily_live import LiveReview
        from dincharya.journal_runtime import RuntimeCustody, bind_runtime
        from dincharya.personal_recorded import Recorder
        from dincharya.segmented_journal import SegmentedJournal

        self.bind_stage = "seed-authority"
        epoch, = self.admin.execute("""INSERT INTO beta.authority(singleton,recipient,bot,enabled,lookback)
            VALUES(true,%s,%s,true,interval '5 minutes') RETURNING epoch""", (self.owner, self.bot)).fetchone()
        self.epoch = str(epoch)
        sessions = []
        for role in ROLES:
            self.bind_stage = f"connect-{role}"
            sessions.append(self._connect(role))
        gateway, worker, attestor, operator = sessions
        self.projector = worker
        for role, session in zip(ROLES[:2], (gateway, worker)):
            self.bind_stage = f"acquire-{role}"
            if session.execute("SELECT beta.acquire()").fetchone() != (True,):
                raise lifecycle.HarnessBlocked("gateway/worker ownership not acquired")
        self.bind_stage = "grant-journal-runtime"
        self.admin.execute("GRANT personal_journal_runtime TO personal_gateway,personal_worker,"
                           "personal_journal_attestor,personal_operator")
        self.bind_stage = "create-journal-scratch"
        self.temp = self.stack.enter_context(TemporaryDirectory())
        state = Path(self.temp)
        self.bind_stage = "create-segmented-journal"
        journal = self.stack.enter_context(SegmentedJournal.create(state / "journal", token_bytes(32), authority_epoch=str(epoch)))
        self.bind_stage = "initialize-independent-tip"
        tip = DurableTip(state / "tip")
        tip.initialize(journal.head)
        self.bind_stage = "construct-custody"
        custody = RuntimeCustody(journal, tip, attestor, operator,
                                 SimpleNamespace(record=lambda *_: None, authenticate=lambda *_: False))
        self.bind_stage = "construct-recorder"
        self.recorder = Recorder(self.owner, self.bot)
        self.bind_stage = "bind-journal-runtime"
        try:
            application = bind_runtime(gateway, worker, custody)
        except Exception as exc:  # the release schema refused the runtime binding: report it, do not continue
            raise lifecycle.HarnessBlocked(f"journal runtime not bindable ({type(exc).__name__})") from None
        self.bind_stage = "construct-live-review"
        approval = SimpleNamespace(owner=self.owner, bot=self.bot, profile="daily", start=0)
        self.review = LiveReview(gateway, token_hex(32), approval, self.recorder, lambda *_: None)
        self.review.journal_application = application
        self.bind_stage = "configure-conflict-router"
        self.review.configure_conflict_router()
        if getattr(self.review, "conflict_router", None) is None:
            raise lifecycle.HarnessBlocked("unified conflict router unavailable")
        self.journal, self.tip = journal, tip
        self.bind_stage = "snapshot-harness-baseline"
        self.baseline = self.oracle()
        return self

    def close(self):
        self.stack.close()

    # -- harness protocol ------------------------------------------------------------------------------------
    def oracle(self):
        return oracle.snapshot_connection(self.admin)

    def _dispatch(self, update, now):
        from dincharya.personal_recorded import dispatch_recorded
        return dispatch_recorded(self.review, update, now)

    def _text(self, text, now):
        self.n += 1
        return self._dispatch({"update_id": self.n, "message": {"text": text, "date": int(now),
                              "from": {"id": self.owner, "is_bot": False}, "chat": {"id": self.owner, "type": "private"}}},
                              datetime.fromtimestamp(now, timezone.utc))

    def _last(self):
        return self.recorder.messages[max(self.recorder.messages)]

    def preview(self, text, now):
        result = self._text(text, now)
        if result != "preview":
            raise AssertionError(f"dispatcher answered {result!r} instead of a preview")
        message = self._last()
        buttons = message["reply_markup"]["inline_keyboard"][0]
        confirm, cancel = buttons[0]["callback_data"], buttons[1]["callback_data"]
        return {"proposal": confirm.split("/", 1)[1], "message_id": message["message_id"], "confirm": confirm, "cancel": cancel}

    def press(self, data, message_id, now):
        self.n += 1
        message = self.recorder.messages.get(message_id) or {
            "message_id": message_id, "chat": {"id": self.owner, "type": "private"}, "from": {"id": self.bot, "is_bot": True}}
        return self._dispatch({"update_id": self.n, "callback_query": {
            "id": f"uat-{self.n}", "message": message, "data": data, "from": {"id": self.owner, "is_bot": False}}},
            datetime.fromtimestamp(now, timezone.utc))

    def rules(self, now):
        self._text("/rules", now)
        listing = {}
        for token, (message, _expiry, action, rule, _revision) in self.review.rule_actions.items():
            listing.setdefault(str(rule), {})[action] = (token, message)
        return listing

    def begin_modify(self, rule_id, now):
        token, message = self.rules(now)[rule_id]["modify"]
        self.press(token, message, now)
        return self._last()["text"]

    def cancel_confirmation(self, rule_id):
        message = self._last()
        return message["reply_markup"]["inline_keyboard"][0][0]["callback_data"], message["message_id"]

    def deliver_due(self, now):
        raise lifecycle.HarnessBlocked("the delivery worker has no injected clock: reminder timing is blocked "
                                       "(not simulated by editing slot due times)")

    def cleanup(self):
        raise lifecycle.HarnessBlocked("native cleanup belongs to the owned cluster launcher")
