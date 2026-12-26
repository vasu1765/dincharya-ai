"""Fixed synthetic civil journey through the real daily dispatcher and PostgreSQL."""
import argparse
import builtins
from datetime import datetime, time, timedelta, timezone
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
import re
from traceback import walk_tb
from types import SimpleNamespace

from dincharya.daily_review import IST
from dincharya.lunar_service import sign

from . import lifecycle, oracle, pgharness, target
from .telegram.logic import exact_pair

SOCKET = "/var/run/postgresql"
TITLE = "UAT smoke"
IDS = ("LIFECYCLE-bind", "LIFECYCLE-preview-no-mutation", "LIFECYCLE-confirm-exact-uuid",
       "LIFECYCLE-read-rules", "LIFECYCLE-cancel-preview", "LIFECYCLE-cancel-via-rules",
       "LIFECYCLE-read-cancelled")
BLOCKED = {"reminder-timing": "worker delivery is outside the civil smoke",
           "calendar": "qualification and publication are outside the civil smoke"}
SOURCE_ROOT = Path(__file__).resolve().parents[3]
SAFE_BIND_DETAILS = frozenset({
    "reviewed psycopg version unavailable",
    "cluster is not fresh",
    "connected cluster is not the observed disposable cluster",
    "gateway/worker ownership not acquired",
    "Journal operation requires an idle autocommit connection",
    "Journal runtime role or enabled epoch mismatch",
    "Runtime sessions do not share the same PostgreSQL instance",
    "Recovery schema requires explicitly provisioned runtime custody",
    "Scoped rehearsal connection required",
    "unified conflict router unavailable",
    "smoke tables were not fresh",
})


def _binding_diagnostic(stage, error):
    # Keep the blocked outcome and locate the exception that prevented runtime binding.
    if stage == "bind-journal-runtime" and isinstance(error, lifecycle.HarnessBlocked):
        error = error.__context__ or error
    cls = type(error)
    sqlstate = getattr(error, "sqlstate", None)
    diagnostic = {"stage": stage, "exception": "Exception"}
    if isinstance(sqlstate, str) and re.fullmatch(r"[A-Z0-9]{5}", sqlstate):
        diagnostic.update(exception="DatabaseError", sqlstate=sqlstate)
    if getattr(builtins, cls.__name__, None) is cls or cls in (pgharness.IdentityMismatch, lifecycle.HarnessBlocked):
        diagnostic["exception"] = cls.__name__
    # Exception messages, traceback text, frame locals and absolute paths may contain private data.
    if len(error.args) == 1 and type(error.args[0]) is str and error.args[0] in SAFE_BIND_DETAILS:
        diagnostic["detail"] = error.args[0]
    for frame, line in walk_tb(error.__traceback__):
        filename = Path(frame.f_code.co_filename)
        if filename.is_relative_to(SOURCE_ROOT):
            relative = filename.relative_to(SOURCE_ROOT)
            if relative.parts[:1] == ("dincharya",) or relative.parts[:3] == ("tools", "uat", "isolated"):
                diagnostic["source"] = {"file": relative.as_posix(), "line": line, "function": frame.f_code.co_name}
    return diagnostic


def validate_report(raw, nonce, system_identifier):
    try:
        report = json.loads(raw)
    except (ValueError, TypeError) as exc:
        raise target.TargetRefused("child emitted no structured evidence") from exc
    target.refuse(not isinstance(report, dict) or report.get("nonce") != nonce
                  or report.get("system_identifier") != system_identifier or report.get("evidence") != "real-persistence"
                  or report.get("blocked_scope") != BLOCKED, "child evidence binding mismatch")
    rows = report.get("results")
    target.refuse(not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows)
                  or tuple(row.get("id") for row in rows) != IDS, "child mandatory step evidence incomplete")
    target.refuse(report.get("child_cleanup") not in ("closed", "failed", "not-opened"), "child cleanup evidence missing")
    failed = False
    for row in rows:
        outcome = row.get("outcome")
        target.refuse(outcome not in ("pass", "fail", "blocked", "not-run")
                      or (failed and outcome != "not-run") or (not failed and outcome == "not-run")
                      or not isinstance(row.get("reason"), str), "child step outcome malformed")
        failed |= outcome != "pass"
    target.refuse(not failed and report["child_cleanup"] != "closed", "child cleanup did not pass")
    return report


def _fields(row, **expected):
    assert all(name in row and row[name] == value for name, value in expected.items()), "SQL identity or state mismatch"


class CivilSmoke:
    def __init__(self, harness):
        self.h = harness
        self.now = datetime.now(timezone.utc)
        self.day = self.now.astimezone(IST).date() + timedelta(days=1)
        self.start = datetime.combine(self.day, time(9), IST)
        self.transport = SimpleNamespace(approval=SimpleNamespace(owner=harness.owner, bot=harness.bot,
                                                                  profile="daily", start=0), callback_id=None)
        harness.bind_stage = "snapshot-civil-baseline"
        self.state = self.snapshot()
        harness.bind_stage = "check-civil-freshness"
        assert all(not self.state[table] for table in oracle.SMOKE_TABLES), "smoke tables were not fresh"

    def snapshot(self):
        return oracle.smoke_snapshot(self.h.admin)

    def delta(self, additions, updates=None):
        after = self.snapshot()
        inserted = oracle.smoke_delta(self.state, after, additions, updates)
        self.state = after
        return inserted

    def send(self, method, *, text=None, data=None, origin=None):
        from dincharya.daily_live import dispatch

        self.h.n += 1
        req = self.h.n
        actor = {"id": self.h.owner, "is_bot": False}
        if text is not None:
            update = {"message": {"text": text, "date": int(self.now.timestamp()), "from": actor,
                                  "chat": {"id": self.h.owner, "type": "private"}}}
        else:
            update = {"callback_query": {"id": f"uat-{req}", "message": self.h.recorder.messages[origin],
                                         "data": data, "from": actor}}

        def relay(value, signature):
            assert signature == sign(self.h.review.key, "command", value), "dispatcher signature mismatch"
            seen.append(value["nonce"])

        def unexpected_model(*_args):
            raise AssertionError("deterministic civil request invoked the model")

        seen = []
        before = len(self.h.recorder.calls)
        dispatch(self.h.review, self.transport, {"update_id": req, **update}, self.now, relay,
                 SimpleNamespace(offer=unexpected_model))
        assert seen == [str(req)] and self.h.recorder.calls[before:] == [method], "unexpected dispatcher receipt"
        message = origin if method == "editMessageText" else max(self.h.recorder.messages)
        return req, message, self.h.recorder.messages[message]

    def proposal(self, reply, added, request):
        buttons = [b["callback_data"] for row in reply["reply_markup"]["inline_keyboard"] for b in row]
        proposal = exact_pair(buttons)
        assert proposal is not None, "preview controls do not bind to one UUID"
        (row,) = added["proposal"]
        _fields(row, id=proposal, request_id=request, epoch=self.h.epoch, state="pending", revision=1,
                title=TITLE, frequency="once", starts=self.day.isoformat(), at_time="09:00:00",
                duration_minutes=30, offsets=[0, 15])
        return proposal

    def receipt(self, rows, message, method, *, proposal=None, request=None):
        (row,) = rows["ui_call"]
        _fields(row, epoch=self.h.epoch, chat=self.h.owner, message=message, state="received",
                method=method, proposal=proposal, reply_update=request)
        return row["id"]

    def journal(self, added, proposal, origin, ticket, request, outcome, sequence):
        (intent,) = added["journal_intent"]
        (marker,) = added["journal_operation"]
        receipt_digest = sha256(f"preview-v1:{ticket}:{self.h.owner}:{origin}".encode()).hexdigest()
        expected = {"object": {"proposal_id": proposal, "revision": 1, "decision": "accept"},
                    "evidence": {"request_id": request, "receipt_sha256": receipt_digest}}
        _fields(intent, event="approval_consumption", epoch=self.h.epoch)
        assert json.loads(intent["binding_text"]) == expected, "journal intent has a foreign proposal or receipt"
        _fields(marker, operation=intent["operation"], outcome=outcome)
        original, final = self.h.journal.operation(intent["operation"])
        _fields(original, **expected)
        _fields(final, phase="commit")
        assert self.h.tip.read() == self.h.journal.head and self.h.journal.head["sequence"] == sequence, "journal tip mismatch"

    def preview(self):
        self.req, self.origin, reply = self.send("sendMessage", text=
            "Schedule UAT smoke tomorrow from 09:00 to 09:30; at start and 15 minutes before")
        rows = self.delta({"proposal": 1, "ui_call": 1, "proposal_preference": 1})
        self.rule = self.proposal(reply, rows, self.req)
        self.ticket = self.receipt(rows, self.origin, "sendMessage", proposal=self.rule)
        (pref,) = rows["proposal_preference"]
        _fields(pref, proposal=self.rule, epoch=self.h.epoch, revision=0)
        assert TITLE in reply["text"] and self.day.strftime("%d %b %Y") in reply["text"], "civil preview text mismatch"

    def confirm(self):
        _, _, reply = self.send("editMessageText", data=f"confirm/{self.rule}", origin=self.origin)
        rows = self.delta({"occurrence": 1, "slot": 2, "ui_call": 1, "journal_intent": 1, "journal_operation": 1},
                          {"proposal": {self.rule: {"state": "active"}}})
        self.receipt(rows, self.origin, "editMessageText", proposal=self.rule)
        self.journal(rows, self.rule, self.origin, self.ticket, self.req, "active", 2)
        (event,) = rows["occurrence"]
        _fields(event, rule=self.rule, enabled=True, generation=1, override_offer=None, duration_minutes=30)
        assert datetime.fromisoformat(event["starts"]) == self.start, "occurrence time mismatch"
        assert datetime.fromisoformat(event["ends"]) == self.start + timedelta(minutes=30), "occurrence end mismatch"
        self.event = event["id"]
        self.slots = {slot["id"] for slot in rows["slot"]}
        assert {slot["minutes"] for slot in rows["slot"]} == {0, 15}, "reminder offsets mismatch"
        for slot in rows["slot"]:
            _fields(slot, occurrence=self.event, state="pending", attempts=0, chat=None, message=None,
                    lease=None, deadline=None, retry_after=None)
            assert datetime.fromisoformat(slot["due"]) == self.start - timedelta(minutes=slot["minutes"]), "slot due time mismatch"
        assert reply["text"].startswith(f"Confirmed · {TITLE}\n") and "Reminders: at start, 15 min before" in reply["text"], "confirmation text mismatch"

    def read(self):
        req, self.list_origin, reply = self.send("sendMessage", text="/rules")
        self.receipt(self.delta({"ui_call": 1}), self.list_origin, "sendMessage", request=req)
        (controls,) = reply["reply_markup"]["inline_keyboard"]
        actions = {}
        for button in controls:
            token = button["callback_data"]
            origin, _, action, rule, revision = self.h.review.rule_actions[token]
            assert origin == self.list_origin and str(rule) == self.rule and revision == 1, "rule list action is foreign"
            assert button["text"] == f"{action.title()} 1", "rule list control label mismatch"
            actions[action] = token
        assert len(controls) == len(actions) == 3 and set(actions) == {"modify", "cancel", "pause"}, "rule controls mismatch"
        assert f"1. {TITLE} · Once at 09:00 · 30 min · Next {self.day:%d %b %Y}, 09:00" in reply["text"], "rendered rule mismatch"
        self.cancel_control = actions["cancel"]

    def cancel_preview(self):
        self.cancel_req, self.cancel_origin, reply = self.send("sendMessage", data=self.cancel_control, origin=self.list_origin)
        rows = self.delta({"proposal": 1, "ui_call": 1, "ui_change": 1})
        self.cancel_id = self.proposal(reply, rows, self.cancel_req)
        self.cancel_ticket = self.receipt(rows, self.cancel_origin, "sendMessage", proposal=self.cancel_id)
        (change,) = rows["ui_change"]
        _fields(change, proposal=self.cancel_id, target=self.rule, revision=1, action="cancel", outcome=None)
        assert reply["text"] == f"Cancel future occurrences of {TITLE}?", "cancel preview text mismatch"

    def cancel(self):
        _, _, reply = self.send("editMessageText", data=f"confirm/{self.cancel_id}", origin=self.cancel_origin)
        rows = self.delta({"change_review": 1, "ui_call": 1, "journal_intent": 1, "journal_operation": 1},
                          {"proposal": {self.rule: {"state": "cancelled", "revision": 2},
                                        self.cancel_id: {"state": "cancelled"}},
                           "occurrence": {self.event: {"enabled": False}},
                           "slot": {slot: {"state": "cancelled"} for slot in self.slots},
                           "ui_change": {self.cancel_id: {"outcome": "removed"}}})
        (change,) = rows["change_review"]
        _fields(change, request_id=self.cancel_req, rule=self.rule, epoch=self.h.epoch, revision=1, action="cancel",
                result="cancelled")
        self.receipt(rows, self.cancel_origin, "editMessageText", proposal=self.cancel_id)
        self.journal(rows, self.cancel_id, self.cancel_origin, self.cancel_ticket, self.cancel_req, "removed", 4)
        assert reply["text"].startswith(f"Future schedule cancelled · {TITLE}\n"), "cancellation text mismatch"

    def read_cancelled(self):
        req, origin, reply = self.send("sendMessage", text="/rules")
        self.receipt(self.delta({"ui_call": 1}), origin, "sendMessage", request=req)
        assert reply["text"] == "No active rules on this page." and not reply["reply_markup"], "cancelled rule remains visible"


def run_smoke(args, harness_factory=None):
    harness = None
    rows = [{"id": step, "outcome": "not-run", "reason": ""} for step in IDS]
    report = {"evidence": "real-persistence" if harness_factory is None else "fake-harness", "nonce": args.nonce,
              "system_identifier": args.expect_system_identifier, "results": rows, "blocked_scope": BLOCKED}
    index = 0
    bind_stage = "check-driver-version"
    report["child_cleanup"] = "not-opened"
    try:
        factory = harness_factory or pgharness.PgHarness
        if harness_factory is None and version("psycopg") != "3.2.13":
            raise lifecycle.HarnessBlocked("reviewed psycopg version unavailable")
        bind_stage = "construct-harness"
        harness = factory(SOCKET, args.owner_id, args.bot_id, args.expect_database, args.expect_system_identifier)
        bind_stage = "bind-harness"
        harness.bind()
        harness.bind_stage = "initialize-civil-smoke"
        smoke = CivilSmoke(harness)
        rows[0]["outcome"] = "pass"
        steps = (smoke.preview, smoke.confirm, smoke.read, smoke.cancel_preview, smoke.cancel, smoke.read_cancelled)
        for index, step in enumerate(steps, 1):
            step()
            rows[index]["outcome"] = "pass"
    except Exception as exc:
        row = rows[index]
        if index == 0:
            stage = getattr(harness, "bind_stage", bind_stage)
            diagnostic = _binding_diagnostic(stage, exc)
            row["diagnostic"] = diagnostic
            reason = diagnostic["exception"]
        else:
            sqlstate = getattr(exc, "sqlstate", None)
            reason = type(exc).__name__
            if isinstance(sqlstate, str) and len(sqlstate) == 5 and sqlstate.isalnum():
                reason += f" SQLSTATE={sqlstate}"
        if isinstance(exc, lifecycle.HarnessBlocked):
            row.update(outcome="blocked", reason="required runtime boundary unavailable")
        else:
            row.update(outcome="fail", reason=reason)
    finally:
        if harness is not None:
            try:
                harness.close()
                report["child_cleanup"] = "closed"
            except Exception:
                report["child_cleanup"] = "failed"
                if rows[index]["outcome"] == "pass":
                    rows[index].update(outcome="fail", reason="child session cleanup failed")
    return report


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=("smoke",))
    p.add_argument("--nonce", required=True)
    p.add_argument("--expect-database", choices=(target.DB_NAME,), required=True)
    p.add_argument("--expect-system-identifier", required=True)
    p.add_argument("--owner-id", type=int, choices=(target.SYNTHETIC_OWNER,), required=True)
    p.add_argument("--bot-id", type=int, choices=(target.SYNTHETIC_BOT,), required=True)
    args = p.parse_args(argv)
    if not target.NONCE.fullmatch(args.nonce) or not target.SYSTEM_ID.fullmatch(args.expect_system_identifier):
        p.error("invalid synthetic cluster binding")
    out = run_smoke(args)
    print(json.dumps(out))
    return 0 if all(row["outcome"] == "pass" for row in out["results"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
