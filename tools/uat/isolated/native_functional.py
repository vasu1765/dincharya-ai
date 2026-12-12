"""Bounded real civil journeys using the accepted isolated smoke harness."""

import argparse
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
from secrets import token_bytes
from time import monotonic, sleep
from types import SimpleNamespace

from dincharya.daily_review import IST
from dincharya.lunar_service import sign

from . import environment, lifecycle, oracle, pgharness, target
from .native_smoke import CivilSmoke, SOCKET, _binding_diagnostic, _fields
from .telegram.logic import exact_pair

MANIFEST = Path(__file__).with_name("civil-functional-manifest.json")
TABLES = oracle.SMOKE_TABLES | {
    "override_offer": "id", "override_pair": ("offer", "ord"), "override_disclosure_delivery": "offer",
}
JOURNAL_ROWS = {"journal_intent": 1, "journal_operation": 1}
OUTCOMES = ("pass", "expected-clarification", "unsupported", "fail", "blocked", "not-run")


@dataclass(frozen=True)
class Schedule:
    title: str
    start: datetime
    frequency: str = "once"
    duration: int | None = None
    offsets: tuple = ()

    def starts(self, last_day):
        if self.frequency == "once":
            return {self.start}
        if self.frequency == "yearly":
            return {self.start.replace(year=year) for year in range(self.start.year, last_day.year + 1)
                    if self.start.date().replace(year=year) <= last_day}
        step = 1 if self.frequency == "daily" else 7
        return {self.start + timedelta(days=n)
                for n in range(0, (last_day - self.start.date()).days + 1, step)}


@dataclass(frozen=True)
class Preview:
    rule: str
    request: int
    origin: int
    ticket: str
    spec: Schedule


def controls(reply):
    return [b["callback_data"] for row in reply["reply_markup"].get("inline_keyboard", []) for b in row]


def counts(rows):
    totals = Counter(row["outcome"] for row in rows)
    return {key: totals[key] for key in OUTCOMES}


def manifest(profile):
    data = json.loads(MANIFEST.read_text())
    selected = data[profile]
    if [(r["id"], r["expect"]) for r in selected["cases"]] != expected(profile):
        raise ValueError("functional manifest differs from mandatory cases")
    return selected


def expected(profile):
    return [(key, expect) for key, _, expect in PROFILES[profile]]


def complete(report):
    return (report["child_cleanup"] == "closed"
            and [(r["id"], r["outcome"]) for r in report["results"]] == expected(report["profile"]))


def validate_report(raw, nonce, system_identifier, profile):
    try:
        report = json.loads(raw)
    except (TypeError, ValueError) as exc:
        raise target.TargetRefused("child emitted no structured functional evidence") from exc
    mandatory = expected(profile)
    target.refuse(not isinstance(report, dict) or report.get("profile") != profile
                  or report.get("nonce") != nonce or report.get("system_identifier") != system_identifier
                  or report.get("evidence") != "real-persistence" or report.get("deferred") != manifest(profile)["deferred"],
                  "functional evidence binding mismatch")
    rows = report.get("results")
    target.refuse(not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows)
                  or [row.get("id") for row in rows] != [key for key, _ in mandatory],
                  "functional mandatory case evidence incomplete")
    target.refuse(report.get("child_cleanup") not in ("closed", "failed", "not-opened"), "functional cleanup missing")
    stopped = False
    for (_, expect), row in zip(mandatory, rows):
        outcome = row.get("outcome")
        allowed = {"not-run"} if stopped else {expect, "fail", "blocked"}
        target.refuse(not isinstance(outcome, str) or outcome not in allowed or not isinstance(row.get("reason"), str)
                      or (outcome == expect and (not isinstance(row.get("proof"), dict) or not row["proof"])),
                      "functional case outcome malformed")
        stopped |= outcome != expect
    target.refuse(report.get("counts") != counts(rows), "functional case counts differ")
    target.refuse(not stopped and report["child_cleanup"] != "closed", "functional child cleanup failed")
    return report


class CivilFunctional(CivilSmoke):
    tables = TABLES

    def __init__(self, harness):
        super().__init__(harness)
        self.h.bind_stage = "functional-clock-and-preconditions"
        assert self.tables.keys() <= self.state.keys() and all(not self.state[table] for table in self.tables)
        self.now, = self.h.admin.execute("SELECT date_trunc('second', clock_timestamp())").fetchone()
        self.today = self.now.astimezone(IST).date()
        self.day = self.today + timedelta(days=1)
        self.last_day = self.today + timedelta(days=400)
        self.same_database_day()

    def same_database_day(self):
        day, = self.h.admin.execute("SELECT (clock_timestamp() AT TIME ZONE 'Asia/Kolkata')::date").fetchone()
        if day != self.today:
            raise lifecycle.HarnessBlocked("disposable cluster crossed the IST date boundary")

    def snapshot(self):
        return oracle.smoke_snapshot(self.h.admin, self.tables)

    def delta(self, additions, updates=None):
        self.same_database_day()
        after = self.snapshot()
        for table, count in additions.items():
            assert table in self.tables and type(count) is int and count >= 0, "invalid SQL insert expectation"
        for table, changes in (updates or {}).items():
            assert table in self.tables and changes.keys() <= self.state[table].keys(), "invalid SQL update identity"
        inserted = oracle.smoke_delta(self.state, after, additions, updates, self.tables)
        self.state = after
        return inserted

    def exchange(self, methods, *, text=None, data=None, origin=None, actor=None, at=None, offline_only=False):
        from dincharya.daily_live import dispatch

        self.h.n += 1
        request = self.h.n
        at = at or self.now
        sender = {"id": self.h.owner if actor is None else actor, "is_bot": False}
        if text is not None:
            update = {"message": {"text": text, "date": int(at.timestamp()), "from": sender,
                                  "chat": {"id": self.h.owner, "type": "private"}}}
        else:
            update = {"callback_query": {"id": f"uat-{request}", "message": self.h.recorder.messages[origin],
                                         "data": data, "from": sender}}

        seen = []

        def relay(value, signature):
            assert signature == sign(self.h.review.key, "command", value), "dispatcher signature mismatch"
            seen.append(value["nonce"])

        def model(*_):
            raise AssertionError("deterministic case offered to a model")

        before = len(self.h.recorder.calls)
        dispatch(self.h.review, self.transport, {"update_id": request, **update}, at, relay,
                 None if offline_only else SimpleNamespace(offer=model))
        assert seen == ([str(request)] if sender["id"] == self.h.owner else []), "unexpected signed intake"
        assert self.h.recorder.calls[before:] == list(methods), "unexpected response method"
        message = max(self.h.recorder.messages) if methods == ("sendMessage",) else origin
        return request, message, self.h.recorder.messages.get(message)

    def read_reply(self, text, *, offline_only=False):
        request, origin, reply = self.exchange(("sendMessage",), text=text, offline_only=offline_only)
        self.receipt(self.delta({"ui_call": 1}), origin, "sendMessage", request=request)
        return origin, reply

    def local_start(self, hour, minute=0, day=None):
        return datetime.combine(day or self.day, time(hour, minute), IST)

    def check_draft(self, row, request, spec):
        _fields(row, request_id=request, epoch=self.h.epoch, state="pending", revision=1, title=spec.title,
                frequency=spec.frequency, starts=spec.start.date().isoformat(), at_time=spec.start.strftime("%H:%M:%S"),
                duration_minutes=spec.duration, offsets=list(spec.offsets))

    def draft(self, text, spec, *, target_rule=None, action=None, at=None):
        req, origin, reply = self.exchange(("sendMessage",), text=text, at=at)
        extra = {"proposal_preference": 1} if target_rule is None else {"ui_change": 1}
        rows = self.delta({"proposal": 1, "ui_call": 1, **extra})
        (row,) = rows["proposal"]
        self.check_draft(row, req, spec)
        assert exact_pair(controls(reply)) == row["id"], "callback does not name the pending proposal"
        assert spec.title in reply["text"], "preview title differs"
        if target_rule is None:
            (pref,) = rows["proposal_preference"]
            _fields(pref, proposal=row["id"], epoch=self.h.epoch, revision=0)
            assert spec.start.strftime("%d %b %Y") in reply["text"], "preview date differs"
        else:
            (change,) = rows["ui_change"]
            _fields(change, proposal=row["id"], target=target_rule.rule, revision=1, action=action, outcome=None)
        ticket = self.receipt(rows, origin, "sendMessage", proposal=row["id"])
        return Preview(row["id"], req, origin, ticket, spec)

    def check_materialization(self, rows, draft, *, offer=None, overlapping=None):
        expected = draft.spec.starts(self.last_day)
        actual = {datetime.fromisoformat(row["starts"]): row for row in rows["occurrence"]}
        assert actual.keys() == expected, "projected civil start set differs"
        expected_slots = set()
        for start, row in actual.items():
            override = offer if start == overlapping else None
            _fields(row, rule=draft.rule, enabled=True, generation=1, override_offer=override,
                    duration_minutes=draft.spec.duration)
            end = start + timedelta(minutes=draft.spec.duration) if draft.spec.duration else None
            assert (datetime.fromisoformat(row["ends"]) if row["ends"] else None) == end, "projected end differs"
            expected_slots.update((row["id"], offset, start - timedelta(minutes=offset)) for offset in draft.spec.offsets)
        assert {(s["occurrence"], s["minutes"], datetime.fromisoformat(s["due"])) for s in rows["slot"]} == expected_slots
        for slot in rows["slot"]:
            _fields(slot, state="pending", attempts=0, chat=None, message=None, lease=None, deadline=None, retry_after=None)
        return {"rule": draft.rule, "preview_message": draft.origin, "preview_receipt": draft.ticket,
                "occurrences": sorted(row["id"] for row in rows["occurrence"]),
                "slots": sorted(row["id"] for row in rows["slot"])}

    def projection_size(self, draft):
        n = len(draft.spec.starts(self.last_day))
        return {"occurrence": n, "slot": n * len(draft.spec.offsets)}

    def deactivate(self, draft, proof, outcome, revision):
        return {"proposal": {draft.rule: {"state": outcome, "revision": revision}},
                "occurrence": {ident: {"enabled": False} for ident in proof["occurrences"]},
                "slot": {ident: {"state": "cancelled"} for ident in proof["slots"]}}

    def approve(self, draft, *, previous=None, previous_proof=None, outcome="active"):
        seq = self.h.journal.head["sequence"]
        _, _, reply = self.exchange(("editMessageText",), data=f"confirm/{draft.rule}", origin=draft.origin)
        additions = {"ui_call": 1, **JOURNAL_ROWS}
        updates = {"proposal": {draft.rule: {"state": "cancelled" if outcome == "removed" else "active"}}}
        if outcome != "removed":
            additions.update(self.projection_size(draft))
        if previous is not None:
            additions["change_review"] = 1
            prior = self.deactivate(previous, previous_proof, "cancelled", 2)
            updates["proposal"].update(prior.pop("proposal"))
            updates.update(prior, ui_change={draft.rule: {"outcome": outcome}})
        rows = self.delta(additions, updates)
        if previous is not None:
            (change,) = rows["change_review"]
            _fields(change, request_id=draft.request, rule=previous.rule, epoch=self.h.epoch,
                    revision=1, action="cancel", result="cancelled")
        self.receipt(rows, draft.origin, "editMessageText", proposal=draft.rule)
        self.journal(rows, draft.rule, draft.origin, draft.ticket, draft.request, outcome, seq + 2)
        label = {"active": "Confirmed", "removed": "Future schedule cancelled", "replaced": "Replacement confirmed"}[outcome]
        assert reply["text"].startswith(f"{label} · {draft.spec.title}\n") and not controls(reply)
        proof = (self.check_materialization(rows, draft) if outcome != "removed"
                 else {"target": previous.rule, "proposal": draft.rule, "preview_receipt": draft.ticket})
        proof["journal_operation"] = rows["journal_operation"][0]["operation"]
        return proof

    def daily(self):
        spec = Schedule("UAT Reading", self.local_start(0), "daily")
        return self.approve(self.draft("Schedule UAT Reading every day at 00:00; none", spec))

    def weekly(self):
        friday = self.day + timedelta(days=(4 - self.day.weekday()) % 7)
        spec = Schedule("UAT Walk", self.local_start(0, 10, friday), "weekly")
        # Setting the application clock to the end of the same IST day makes
        # today's Friday ineligible even when today's run starts before 00:10.
        at = self.local_start(23, 59, self.today)
        return self.approve(self.draft("Schedule UAT Walk every Friday at 00:10; none", spec, at=at))

    def yearly(self):
        day = self.day + timedelta(days=self.day.month == 2 and self.day.day == 29)
        spec = Schedule("UAT Checkpoint", self.local_start(18, day=day), "yearly")
        return self.approve(self.draft(f"Schedule UAT Checkpoint every year on {day:%m-%d} at 18:00; none", spec))

    def monthly(self):
        origin, reply = self.read_reply("Schedule rent review UAT on the 5th of every month at 9 AM", offline_only=True)
        expected = "Ask for one clear Delhi Panchang date or event time before scheduling this tithi."
        assert not controls(reply) and reply["text"] == expected, "unsupported monthly response differs from baseline"
        return {"reply_message": origin, "mode": "deterministic-only", "observed_reply": expected}

    def range_offsets(self):
        spec = Schedule("UAT Range", self.local_start(13), duration=60, offsets=(0, 15))
        return self.approve(self.draft("Schedule UAT Range tomorrow from 1 PM to 2 PM; 15 minutes before and at start", spec))

    def relative_point(self):
        first = Schedule("UAT Point", self.local_start(16), offsets=())
        point = self.approve(self.draft("Schedule UAT Point tomorrow at 4 PM; none; point", first))
        second = Schedule("UAT Relative", self.local_start(0, 30))
        relative = self.approve(self.draft("Schedule UAT Relative in 90 minutes; none", second,
                                           at=self.local_start(23, day=self.today)))
        return {"point": point, "relative": relative}

    def clarify(self):
        origin, reply = self.read_reply("Schedule UAT Study tomorrow")
        assert not controls(reply) and "What time" in reply["text"], "missing clock question differs"
        return {"reply_message": origin}

    def rule_control(self, rule, action, *, paused=False):
        command = "/paused" if paused else "/rules"
        for page in (1, 2):  # This batch creates at most eight active rules before selecting any control.
            origin, reply = self.read_reply(command if page == 1 else f"{command} {page}")
            for token in controls(reply):
                bound_origin, _, operation, rule_id, revision = self.h.review.rule_actions[token]
                assert bound_origin == origin, "rule page origin differs"
                if str(rule_id) == rule and operation == action:
                    assert revision == self.state["proposal"][rule]["revision"], "rule page revision differs"
                    return origin, token
        raise AssertionError("exact rule control absent")

    def modify_cancel(self):
        original = self.draft("Schedule UAT Original tomorrow at 07:00 for 30 minutes; at start",
                              Schedule("UAT Original", self.local_start(7), duration=30, offsets=(0,)))
        prior = self.approve(original)
        origin, button = self.rule_control(original.rule, "modify")
        req, message, reply = self.exchange(("sendMessage",), data=button, origin=origin)
        self.receipt(self.delta({"ui_call": 1}), message, "sendMessage", request=req)
        assert "Replace with Schedule" in reply["text"] and not controls(reply)
        spec = Schedule("UAT Changed", self.local_start(7, 45), duration=45, offsets=(0,))
        changed = self.draft("Replace with Schedule UAT Changed tomorrow at 07:45 for 45 minutes; at start",
                             spec, target_rule=original, action="replace")
        replacement = self.approve(changed, previous=original, previous_proof=prior, outcome="replaced")
        cancel = self.draft(f"/cancel {changed.rule}", spec, target_rule=changed, action="cancel")
        removal = self.approve(cancel, previous=changed, previous_proof=replacement, outcome="removed")
        return {"original": prior, "replacement": replacement, "cancellation": removal}

    def transition(self, draft, proof, action, revision):
        origin, token = self.rule_control(draft.rule, action, paused=action == "resume")
        _, origin, reply = self.exchange(("sendMessage",), data=token, origin=origin)
        self.delta({})
        (button,) = controls(reply)
        assert reply["text"] == f"Confirm {action} of this schedule" and button.startswith(
            {"pause": "rtp|", "resume": "rtr|"}[action])
        req, _, _ = self.exchange((), data=button, origin=origin)
        if action == "pause":
            state = "paused"
            updates = self.deactivate(draft, proof, state, revision + 1)
        else:
            state = "active"
            updates = {"proposal": {draft.rule: {"state": state, "revision": revision + 1}},
                       "occurrence": {key: {"enabled": True, "generation": 2} for key in proof["occurrences"]},
                       "slot": {key: {"state": "pending"} for key in proof["slots"]}}
        (change,) = self.delta({"change_review": 1}, updates)["change_review"]
        _fields(change, request_id=req, rule=draft.rule, epoch=self.h.epoch, action=action, revision=revision, result=state)
        assert self.h.tip.read() == self.h.journal.head
        return {"review": change["id"], "request": req, "message": origin}

    def pause_resume(self):
        draft = self.draft("Schedule UAT Transition tomorrow at 07:30; at start",
                           Schedule("UAT Transition", self.local_start(7, 30), offsets=(0,)))
        proof = self.approve(draft)
        return {"schedule": proof, "pause": self.transition(draft, proof, "pause", 1),
                "resume": self.transition(draft, proof, "resume", 2)}

    def callbacks(self):
        draft = self.draft("Schedule UAT Callback tomorrow at 08:00; at start",
                           Schedule("UAT Callback", self.local_start(8), offsets=(0,)))
        wrong_origin, _ = self.read_reply("/date")
        button = f"confirm/{draft.rule}"
        journal_head = self.h.journal.head
        wrong_id, _, _ = self.exchange((), data=button, origin=wrong_origin)
        self.delta({})
        foreign_id, _, _ = self.exchange((), data=button, origin=draft.origin, actor=self.h.owner + 1)
        self.delta({})
        assert self.h.journal.head == journal_head and self.h.tip.read() == journal_head
        proof = self.approve(draft)
        head = self.h.journal.head
        duplicate_id, _, _ = self.exchange(("answerCallbackQuery",), data=button, origin=draft.origin)
        self.delta({})
        origin, token = self.rule_control(draft.rule, "modify")
        stale_id, _, _ = self.exchange((), data=token, origin=origin, at=self.now + timedelta(seconds=901))
        self.delta({})
        assert self.h.journal.head == head and self.h.tip.read() == head and self.h.review.rule_edit is None
        return proof | {"wrong_origin_request": wrong_id, "foreign_request": foreign_id,
                        "duplicate_request": duplicate_id, "stale_request": stale_id}

    def conflict_disclosure(self):
        from dincharya.conflict_gateway_routing import parse_callback

        partner = self.draft("Schedule UAT Partner tomorrow at 20:00 for 30 minutes; none",
                             Schedule("UAT Partner", self.local_start(20), duration=30))
        prior = self.approve(partner)
        spec = Schedule("UAT Conflict", self.local_start(20, 15), "weekly", 30, (0,))
        command = f"Schedule UAT Conflict every {self.day:%A} at 20:15 for 30 minutes; at start"
        # Fix the parser time to the end of today, but keep real database
        # time for the subsequent live-offer expiry checks.
        request, origin, reply = self.exchange(("sendMessage",), text=command, at=self.local_start(23, 59, self.today))

        rows = self.delta({"proposal": 1, "ui_call": 1, "proposal_preference": 1,
                           "override_offer": 1, "override_pair": 1, "override_disclosure_delivery": 1})
        (proposal,) = rows["proposal"]
        self.check_draft(proposal, request, spec)
        rule = proposal["id"]
        (pref,) = rows["proposal_preference"]
        _fields(pref, proposal=rule, epoch=self.h.epoch, revision=0)
        ticket = self.receipt(rows, origin, "sendMessage", proposal=rule)
        (offer,) = rows["override_offer"]
        _fields(offer, proposal=rule, proposal_revision=1, epoch=self.h.epoch, preview_call=ticket,
                state="offered", pair_count=1, operation=None, consumed_xid=None)
        bound = {(action, key, page) for action, key, page in map(parse_callback, controls(reply))}
        assert bound == {(action, offer["id"], 1) for action in ("approve", "inspect", "cancel")}
        partner_occurrence, = prior["occurrences"]
        (pair,) = rows["override_pair"]
        _fields(pair, offer=offer["id"], ord=1, new_rule=rule, new_duration_minutes=30, new_offsets=[0],
                partner_rule=partner.rule, partner_occurrence=partner_occurrence, partner_generation=1,
                partner_revision=1, partner_duration_minutes=30, partner_offsets=[],
                partner_title_sha=sha256(partner.spec.title.encode()).hexdigest(),
                new_occurrence=None, new_generation=None)
        for key, start in (("new_starts", spec.start), ("partner_starts", partner.spec.start)):
            assert datetime.fromisoformat(pair[key]) == start
            assert datetime.fromisoformat(pair[key.replace("starts", "ends")]) == start + timedelta(minutes=30)
        (delivery,) = rows["override_disclosure_delivery"]
        _fields(delivery, offer=offer["id"], version=3)
        _fields(delivery["state"], owner_id=self.h.owner, bot_id=self.h.bot, epoch=self.h.epoch,
                offer_id=offer["id"], proposal_id=rule, proposal_revision=1, digest=offer["digest"],
                conflict_count=1, page_count=1, page_message_ids={"1": origin},
                page_attempts={"1": 1}, page_ack_attempts={"1": 1},
                page_digests={"1": sha256(reply["text"].encode()).hexdigest()})
        assert f'overlaps {partner_occurrence} "{partner.spec.title}" (rev 1)' in reply["text"]
        self.conflict = Preview(rule, request, origin, ticket, spec), offer
        return {"offer": offer["id"], "proposal": rule, "partner": prior, "pair": 1,
                "disclosure_message": origin, "disclosure_receipt": ticket}

    def conflict_approval(self):
        draft, offer = self.conflict
        offer_id = offer["id"]
        callback = f"approve|{offer_id}|1"
        wrong, _ = self.read_reply("/date")
        req, message, reply = self.exchange(("sendMessage",), data=callback, origin=wrong)
        self.receipt(self.delta({"ui_call": 1}), message, "sendMessage", request=req)
        assert "That review is unavailable" in reply["text"]
        seq = self.h.journal.head["sequence"]
        # The current series route does not emit the reserved edit itself.
        # Check the decision and approval receipt without requiring new UI behavior.
        req, _, _ = self.exchange((), data=callback, origin=draft.origin)
        after = self.snapshot()
        intent_ids = after["journal_intent"].keys() - self.state["journal_intent"].keys()
        (operation,) = intent_ids
        committed_offer = after["override_offer"][offer_id]
        pair_key = (offer_id, 1)
        pair = after["override_pair"][pair_key]
        assert committed_offer["consumed_xid"].isdigit(), "override lacks a consuming transaction"
        rows = self.delta({"ui_call": 1, **self.projection_size(draft), **JOURNAL_ROWS}, {
            "proposal": {draft.rule: {"state": "active"}},
            "override_offer": {offer_id: {"state": "consumed", "operation": operation,
                                          "consumed_xid": committed_offer["consumed_xid"]}},
            "override_pair": {pair_key: {"new_occurrence": pair["new_occurrence"], "new_generation": 1}},
        })
        proof = self.check_materialization(rows, draft, offer=offer_id, overlapping=draft.spec.start)
        (overridden,) = [row for row in rows["occurrence"] if row["override_offer"] == offer_id]
        assert pair["new_occurrence"] == overridden["id"]
        (edit,) = rows["ui_call"]
        _fields(edit, epoch=self.h.epoch, proposal=draft.rule, method="editMessageText", state="reserved",
                chat=None, message=None, reply_update=None)
        (intent,) = rows["journal_intent"]
        (marker,) = rows["journal_operation"]
        _fields(intent, operation=operation, event="approval_consumption", epoch=self.h.epoch)
        _fields(marker, operation=operation, outcome="active")
        digest = sha256(f"override-v2:{draft.ticket}:{self.h.owner}:{draft.origin}:{offer_id}:{offer['digest']}".encode()).hexdigest()
        binding = {"object": {"proposal_id": draft.rule, "decision": "accept", "revision": 1},
                   "evidence": {"request_id": draft.request, "receipt_sha256": digest}}
        assert json.loads(intent["binding_text"]) == binding
        initial, final = self.h.journal.operation(operation)
        _fields(initial, **binding)
        _fields(final, phase="commit")
        head = self.h.journal.head
        assert self.h.tip.read() == head and head["sequence"] == seq + 2
        replay, _, _ = self.exchange((), data=callback, origin=draft.origin)
        self.delta({})
        assert self.h.tip.read() == self.h.journal.head == head
        return proof | {"offer": offer_id, "journal_operation": operation, "approval_request": req,
                        "replay_request": replay, "reserved_edit": edit["id"]}


class WorkerHarness(pgharness.PgHarness):
    def _psycopg_connect(self, role=None):
        session = super()._psycopg_connect(role)
        if role == "personal_worker":
            self.worker = session
        elif role == "personal_operator":
            self.operator = session
        return session


class CivilWorker(CivilFunctional):
    tables = TABLES | {"journal_delivery_reservation": "operation", "journal_delivery_outcome": "operation",
                      "live_release": "epoch"}

    def delivery(self):
        from dincharya.authority_journal import record_bytes
        from dincharya.journal_delivery import DeliveryEvidence, SyntheticTransportVerifier, evidence_digest
        from dincharya.journal_runtime import RuntimeCustody

        starts = (self.now.astimezone(IST).replace(second=0) + timedelta(minutes=3))
        due = starts - timedelta(minutes=1)
        if starts.date() != self.today:
            raise lifecycle.HarnessBlocked("delivery fixture needs three minutes before the IST date boundary")
        pin = sha256(b"UAT-FUNCTIONAL-01 synthetic worker fixture").hexdigest()
        self.h.admin.execute("GRANT personal_journal_delivery_test TO personal_worker,personal_journal_attestor")
        self.h.admin.execute("""INSERT INTO beta.live_release(epoch,digest,profile,opens,closes)
            VALUES (%s,%s,'daily',clock_timestamp(),clock_timestamp()+interval '4 minutes')""", (self.h.epoch, pin))
        (release,) = self.delta({"live_release": 1})["live_release"]
        _fields(release, epoch=self.h.epoch, digest=pin, profile="daily", started=False, attempts=0, reminders=0, cursor_id=0)

        def gate(operation):
            return self.h.review.conn.execute("SELECT beta.journal_live_gate(%s,%s,%s,'daily',%s,NULL)",
                                              (self.h.owner, self.h.bot, pin, operation)).fetchone()

        assert gate("start") == (0,), "synthetic worker authority did not open"
        self.delta({}, {"live_release": {self.h.epoch: {"started": True}}})
        spec = Schedule("UAT Delivery", starts, offsets=(0, 1))
        draft = self.draft(f"Schedule UAT Delivery on {starts:%Y-%m-%d} at {starts:%H:%M}; at start and 1 minute before", spec)
        proof = self.approve(draft)
        assert self.h.worker.execute("SELECT beta.recording_ready()").fetchone() == (True,)
        slots = {self.state["slot"][key]["minutes"]: key for key in proof["slots"]}
        assert slots.keys() == {0, 1}
        receipts = []

        class Receipts(SyntheticTransportVerifier):
            def record(self, claim, operation, payload):
                receipt = DeliveryEvidence("sent", payload, self.tag(claim, operation, "sent", payload))
                receipts.append(receipt)
                return receipt

        verifier = Receipts(token_bytes(32))
        custody = RuntimeCustody(self.h.journal, self.h.tip, self.h.review.journal_application.operations.attestor,
                                 self.h.operator, verifier)
        observed = {}

        def transport(method, body):
            assert not observed and gate("reminder") == (0,), "duplicate or unapproved worker send"
            snapshot = self.snapshot()
            (reservation,) = snapshot["journal_delivery_reservation"].values()
            lease = reservation["lease"]
            operation = reservation["operation"]
            slot = snapshot["slot"][slots[1]]
            instant = starts.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            intent, latest = self.h.journal.operation(operation)
            _fields(latest, phase="intent")
            _fields(intent, event="reminder", object={"rule_id": draft.rule, "occurrence_start": instant,
                    "offset_minutes": 1, "attempt_lease": lease, "attempt_number": 1}, evidence={})
            _fields(reservation, epoch=self.h.epoch, rule=draft.rule, minutes=1, attempt=1,
                    intent_sha256=sha256(record_bytes(intent)).hexdigest())
            assert datetime.fromisoformat(reservation["starts"]) == starts
            _fields(slot, state="sending", lease=lease, attempts=1, chat=None, message=None)
            assert self.h.tip.read() == self.h.journal.head
            assert method == "sendMessage" and body == {
                "chat_id": self.h.owner, "text": f"UAT Delivery · {starts:%d %b %Y, %I:%M %p} IST"}
            response = self.h.recorder(method, body)
            observed.update(operation=operation, message=response["result"]["message_id"])
            return response

        tick = custody.worker(self.h.worker, transport, self.h.owner, self.h.bot)
        now, = self.h.admin.execute("SELECT clock_timestamp()").fetchone()
        if (due - now).total_seconds() < 15:
            raise lifecycle.HarnessBlocked("not enough lead time for the independently verified early worker tick")
        head = self.h.journal.head
        tick()
        self.delta({})
        assert not observed and not receipts and self.h.tip.read() == self.h.journal.head == head
        deadline = monotonic() + 130
        while now < due:
            if monotonic() >= deadline:
                raise lifecycle.HarnessBlocked("worker fixture due time exceeded the wait budget")
            sleep(min(1, (due - now).total_seconds()))
            now, = self.h.admin.execute("SELECT clock_timestamp()").fetchone()
        if (starts - now).total_seconds() < 15:
            raise lifecycle.HarnessBlocked("too little time remains before the second reminder")
        assert gate("check") == (0,), "synthetic worker authority closed"
        tick()
        (receipt,) = receipts
        operation, message = observed["operation"], observed["message"]
        rows = self.delta({"journal_delivery_reservation": 1, "journal_delivery_outcome": 1},
                          {"slot": {slots[1]: {"state": "sent", "attempts": 1, "chat": self.h.owner, "message": message}}})
        (outcome,) = rows["journal_delivery_outcome"]
        _fields(outcome, operation=operation, outcome="sent", chat=self.h.owner, message=message,
                receipt_sha256=evidence_digest(receipt))
        _, final = self.h.journal.operation(operation)
        _fields(final, phase="outcome", evidence={"outcome": "sent", "receipt_sha256": evidence_digest(receipt)})
        committed = self.h.journal.head
        assert self.h.tip.read() == committed and committed["sequence"] == head["sequence"] + 2
        now, = self.h.admin.execute("SELECT clock_timestamp()").fetchone()
        if (starts - now).total_seconds() < 10:
            raise lifecycle.HarnessBlocked("too little time remains for the no-repeat tick")
        tick()
        self.delta({})
        assert len(receipts) == 1 and self.h.tip.read() == self.h.journal.head == committed
        return proof | {"sent_slot": slots[1], "future_slot": slots[0], "operation": operation,
                        "recorded_message": message, "early_tick": "no-send", "repeat_tick": "no-send",
                        "transport": "in-memory recorder"}


CASES = (
    ("CIV-BIND", None, "pass"),
    ("CIV-DAILY", CivilFunctional.daily, "pass"),
    ("CIV-WEEKLY", CivilFunctional.weekly, "pass"),
    ("CIV-YEARLY", CivilFunctional.yearly, "pass"),
    ("CIV-MONTHLY", CivilFunctional.monthly, "unsupported"),
    ("CIV-RANGE-OFFSETS", CivilFunctional.range_offsets, "pass"),
    ("CIV-RELATIVE-POINT", CivilFunctional.relative_point, "pass"),
    ("CIV-CLARIFY", CivilFunctional.clarify, "expected-clarification"),
    ("CIV-MODIFY-CANCEL", CivilFunctional.modify_cancel, "pass"),
    ("CIV-PAUSE-RESUME", CivilFunctional.pause_resume, "pass"),
    ("CIV-CALLBACKS", CivilFunctional.callbacks, "pass"),
    ("CIV-CONFLICT", CivilFunctional.conflict_disclosure, "pass"),
    ("CIV-CONFLICT-APPROVAL", CivilFunctional.conflict_approval, "pass"),
)
PROFILES = {
    environment.FUNCTIONAL_MODE: CASES,
    environment.WORKER_MODE: (CASES[0], ("CIV-WORKER", CivilWorker.delivery, "pass")),
}


def run(args, harness_factory=None):
    profile = args.mode
    data, cases = manifest(profile), PROFILES[profile]
    worker = profile == environment.WORKER_MODE
    rows = [{"id": key, "outcome": "not-run", "reason": ""} for key, _, _ in cases]
    report = {"profile": profile, "evidence": "fake-harness" if harness_factory is not None else "real-persistence",
              "nonce": args.nonce, "system_identifier": args.expect_system_identifier,
              "deferred": data["deferred"], "results": rows, "child_cleanup": "not-opened"}
    stage = "check-driver-version"
    row, harness = rows[0], None
    try:
        if harness_factory is None and version("psycopg") != "3.2.13":
            raise lifecycle.HarnessBlocked("reviewed psycopg version unavailable")
        stage = "construct-harness"
        factory = harness_factory or (WorkerHarness if worker else pgharness.PgHarness)
        harness = factory(SOCKET, args.owner_id, args.bot_id, args.expect_database, args.expect_system_identifier)
        harness.bind()
        suite = (CivilWorker if worker else CivilFunctional)(harness)
        row.update(outcome="pass", proof={"epoch": harness.epoch, "ist_date": suite.today.isoformat()})
        for row, (_, case, expect) in zip(rows[1:], cases[1:]):
            suite.same_database_day()
            row.update(outcome=expect, proof=case(suite))
    except Exception as exc:
        diagnostic = _binding_diagnostic(getattr(harness, "bind_stage", stage) if row is rows[0] else row["id"], exc)
        row.update(outcome="blocked" if isinstance(exc, lifecycle.HarnessBlocked) else "fail",
                   reason=diagnostic["exception"], diagnostic=diagnostic)
    finally:
        if harness is not None:
            try:
                harness.close()
                report["child_cleanup"] = "closed"
            except Exception:
                report["child_cleanup"] = "failed"
                if row["outcome"] not in ("fail", "blocked"):
                    row.update(outcome="fail", reason="child session cleanup failed")
    return report | {"counts": counts(rows)}


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=environment.FUNCTIONAL_MODES)
    parser.add_argument("--nonce", required=True)
    parser.add_argument("--expect-database", choices=(target.DB_NAME,), required=True)
    parser.add_argument("--expect-system-identifier", required=True)
    parser.add_argument("--owner-id", type=int, choices=(target.SYNTHETIC_OWNER,), required=True)
    parser.add_argument("--bot-id", type=int, choices=(target.SYNTHETIC_BOT,), required=True)
    args = parser.parse_args(argv)
    if not target.NONCE.fullmatch(args.nonce) or not target.SYSTEM_ID.fullmatch(args.expect_system_identifier):
        parser.error("invalid synthetic cluster binding")
    report = run(args)
    print(json.dumps(report))
    return 0 if complete(report) else 1


if __name__ == "__main__":
    raise SystemExit(main())
