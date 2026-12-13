"""Bounded real civil journeys using the accepted isolated smoke harness."""

import argparse
from calendar import monthrange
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

MANIFEST = Path(__file__).with_name(environment.CIVIL_MANIFEST)
LEGACY_TABLES = oracle.SMOKE_TABLES | {
    "override_offer": "id", "override_pair": ("offer", "ord"), "override_disclosure_delivery": "offer",
}
TABLES = LEGACY_TABLES | {"gregorian_occurrence_edit": "proposal"}
JOURNAL_ROWS = {"journal_intent": 1, "journal_operation": 1}
OUTCOMES = ("pass", "expected-clarification", "unsupported", "fail", "blocked", "not-run")
WORKER_AUTHORITY_BLOCKER = (
    "The fresh worker profile has no reviewed archive restore or finalized daily cutover. "
    "The current harness already holds the runtime sessions that the cutover executor requires closed."
)


class ProductFailure(Exception):
    """A product failure observed after the case verified its integrity assertions."""

    def __init__(self, reason, proof):
        super().__init__(reason)
        self.proof = proof


class WorkerAuthorityBlocked(lifecycle.HarnessBlocked):
    pass


@dataclass(frozen=True)
class Schedule:
    title: str
    start: datetime
    frequency: str = "once"
    duration: int | None = None
    offsets: tuple = ()
    expected_dates: tuple | None = None

    def starts(self, last_day):
        if self.expected_dates is not None:
            return {datetime.combine(day,self.start.timetz()) for day in self.expected_dates if day<=last_day}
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
    if (data.get("version") != 2 or [(r["id"], r["expect"]) for r in selected["cases"]] != expected(profile)
            or selected["requires"] != {key: list(REQUIRES[key]) for key, _, _ in PROFILES[profile] if key in REQUIRES}):
        raise ValueError("functional manifest differs from mandatory cases")
    return selected


def expected(profile):
    return [(key, expect) for key, _, expect in PROFILES[profile]]


def complete(report):
    return (report["child_cleanup"] == "closed"
            and [(r["id"], r["outcome"]) for r in report["results"]] == expected(report["profile"]))


def skip_reason(case_id, passed, stopped):
    if stopped:
        return f"stopped after {stopped}"
    missing = [key for key in REQUIRES.get(case_id, ()) if key not in passed]
    return f"prerequisite unsuccessful: {', '.join(missing)}" if missing else None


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
    stopped, passed = None, set()
    for (case_id, expect), row in zip(mandatory, rows):
        outcome = row.get("outcome")
        reason, kind, proof = row.get("reason"), row.get("failure_kind"), row.get("proof")
        skipped = skip_reason(case_id, passed, stopped)
        allowed = {"not-run"} if skipped else {expect, "fail", "blocked"}
        target.refuse(not isinstance(outcome, str) or outcome not in allowed or not isinstance(reason, str)
                      or (skipped is not None and reason != skipped)
                      or (outcome == "not-run" and "proof" in row)
                      or (outcome in ("fail", "blocked") and not reason)
                      or (outcome == "fail" and kind not in ("product", "boundary"))
                      or (outcome != "fail" and "failure_kind" in row)
                      or (kind == "product" and case_id not in PRODUCT_FAILURE_CASES)
                      or ((outcome == expect or kind == "product") and (not isinstance(proof, dict) or not proof)),
                      "functional case outcome malformed")
        if case_id in ("CIV-CONFLICT-APPROVAL","CIV-GREGORIAN-CONFLICT") and (outcome == "pass" or kind == "product"):
            received = proof.get("ui_edit_state") == "received"
            methods = [["editMessageText"]] if received else [[], ["sendMessage"]]
            target.refuse(proof.get("database_decision") != "active" or proof.get("journal_phase") != "commit"
                          or proof.get("ui_edit_state") not in ("received", "reserved")
                          or proof.get("approval_response") not in methods
                          or (received and (not isinstance(proof.get("ui_edit"), str) or not proof["ui_edit"]
                              or type(proof.get("ui_edit_message")) is not int or proof["ui_edit_message"] <= 0
                              or proof["ui_edit_message"] != proof.get("preview_message")
                              or proof.get("acknowledgement_matches") is not (outcome == "pass")))
                          or (outcome == "pass" and not received),
                          "conflict approval evidence disagrees with the journey outcome")
        if outcome == expect:
            passed.add(case_id)
        elif outcome == "blocked" or kind == "boundary":
            stopped = case_id
    target.refuse(report.get("counts") != counts(rows), "functional case counts differ")
    target.refuse(rows[0]["outcome"] == "pass" and report["child_cleanup"] == "not-opened",
                  "bound functional sessions lack cleanup evidence")
    return report


class CivilFunctional(CivilSmoke):
    tables = TABLES
    empty_tables = TABLES.keys()

    def __init__(self, harness):
        super().__init__(harness)
        self.h.bind_stage = "functional-clock-and-preconditions"
        assert self.tables.keys() <= self.state.keys() and all(not self.state[table] for table in self.empty_tables)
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

    def delta(self, additions, updates=None, *, substep):
        self.same_database_day()
        after = self.snapshot()
        for table, count in additions.items():
            assert table in self.tables and type(count) is int and count >= 0, "invalid SQL insert expectation"
        for table, changes in (updates or {}).items():
            assert table in self.tables and changes.keys() <= self.state[table].keys(), "invalid SQL update identity"
        inserted = oracle.smoke_delta(self.state, after, additions, updates, self.tables, substep=substep)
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
        actual = tuple(self.h.recorder.calls[before:])
        assert methods is None or actual == methods, "unexpected response method"
        message = max(self.h.recorder.messages) if actual == ("sendMessage",) else origin
        return request, message, self.h.recorder.messages.get(message)

    def journal_heads(self):
        head, tip = self.h.journal.head, self.h.tip.read()
        assert head == tip, "journal and independent tip disagree"
        return head, tip

    def read_reply(self, text, *, offline_only=False, substep="read-reply"):
        request, origin, reply = self.exchange(("sendMessage",), text=text, offline_only=offline_only)
        self.receipt(self.delta({"ui_call": 1}, substep=substep), origin, "sendMessage", request=request)
        return origin, reply

    def local_start(self, hour, minute=0, day=None):
        return datetime.combine(day or self.day, time(hour, minute), IST)

    def check_draft(self, row, request, spec):
        _fields(row, request_id=request, epoch=self.h.epoch, state="pending", revision=1, title=spec.title,
                frequency=spec.frequency, starts=spec.start.date().isoformat(), at_time=spec.start.strftime("%H:%M:%S"),
                duration_minutes=spec.duration, offsets=list(spec.offsets))

    def draft(self, text, spec, *, target_rule=None, action=None, at=None, substep=None):
        req, origin, reply = self.exchange(("sendMessage",), text=text, at=at)
        additions = {"proposal": 1, "ui_call": 1}
        if target_rule is not None:
            additions["ui_change"] = 1
        # Replacement goes through LiveReview.reserve_preview and binds the
        # resolved preference snapshot. Direct cancellation skips that route.
        binds_preferences = target_rule is None or action == "replace"
        if binds_preferences:
            additions["proposal_preference"] = 1
        step = substep or {None: "create-preview", "replace": "replacement-preview", "cancel": "cancel-preview"}[action]
        rows = self.delta(additions, substep=step)
        (row,) = rows["proposal"]
        self.check_draft(row, req, spec)
        assert exact_pair(controls(reply)) == row["id"], "callback does not name the pending proposal"
        assert spec.title in reply["text"], "preview title differs"
        if binds_preferences:
            (pref,) = rows["proposal_preference"]
            _fields(pref, proposal=row["id"], epoch=self.h.epoch, revision=0)
        if target_rule is None:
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

    def approve(self, draft, *, previous=None, previous_proof=None, outcome="active", substep=None):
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
        step = substep or {"active": "create-confirm", "replaced": "replacement-confirm", "removed": "cancel-confirm"}[outcome]
        rows = self.delta(additions, updates, substep=step)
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
        first_day = self.today if self.now.astimezone(IST).time()<time(9) else self.day
        days = tuple(first_day+timedelta(days=n) for n in range((self.last_day-first_day).days+1)
                     if (first_day+timedelta(days=n)).day==5)
        spec = Schedule("rent review UAT",self.local_start(9,day=days[0]),"gregorian",expected_dates=days)
        draft = self.draft("Schedule rent review UAT on the 5th of every month at 9 AM",spec)
        rule=self.state["proposal"][draft.rule]["gregorian"]
        assert rule["anchor"]==first_day.isoformat() and rule["unit"]=="month" and rule["month_days"]==[5]
        return self.approve(draft)

    def gregorian_interval(self):
        anchor=self.day
        monday=anchor-timedelta(days=anchor.weekday())
        days=tuple(anchor+timedelta(days=n) for n in range((self.last_day-anchor).days+1)
                   if (anchor+timedelta(days=n)).weekday() in (0,4) and ((anchor-monday).days+n)//7%3==0)
        spec=Schedule("UAT Interval",self.local_start(22,day=days[0]),"gregorian",offsets=(0,20),expected_dates=days)
        draft=self.draft(f"Schedule UAT Interval every 3 weeks on Monday and Friday at 22:00; starting {anchor}; at start and 20 minutes before",spec)
        stored=self.state["proposal"][draft.rule]["gregorian"]
        assert stored["anchor"]==anchor.isoformat() and stored["weekdays"]==[0,4] and stored["interval"]==3
        return self.approve(draft)

    def gregorian_policy(self):
        anchor=next(self.day+timedelta(days=n) for n in range(62) if (self.day+timedelta(days=n)).day==31)
        months=[divmod(anchor.year*12+anchor.month-1+n,12) for n in range(4)]
        days=tuple(anchor.replace(year=y,month=m+1,day=monthrange(y,m+1)[1]) for y,m in months)
        spec=Schedule("UAT Clamp",self.local_start(22,40,day=anchor),"gregorian",expected_dates=days)
        draft=self.draft(f"Schedule UAT Clamp monthly on day 31 and last calendar day at 22:40; starting {anchor}; "
                         "clamp to month end; for 4 occurrences; none",spec)
        stored=self.state["proposal"][draft.rule]["gregorian"]
        assert stored["count"]==4 and stored["invalid_date"]=="clamp" and stored["last_day"] is True
        return self.approve(draft)

    def gregorian_skip_invalid(self):
        start = self.day.replace(day=1)
        days = []
        for offset in range(12):
            year, month_index = divmod(start.year * 12 + start.month - 1 + offset, 12)
            if monthrange(year, month_index + 1)[1] == 31:
                days.append(start.replace(year=year, month=month_index + 1, day=31))
            if len(days) == 4:
                break
        anchor = days[0]
        spec = Schedule("UAT Skip Short Months", self.local_start(3, 10, anchor), "gregorian",
                        offsets=(0, 15), expected_dates=tuple(days))
        draft = self.draft(f"Schedule {spec.title} monthly on the 31st at 03:10; starting {anchor}; "
                           "skip invalid dates; for 4 occurrences; at start and 15 minutes before", spec)
        stored = self.state["proposal"][draft.rule]["gregorian"]
        _fields(stored, anchor=anchor.isoformat(), unit="month", interval=1, month_days=[31],
                invalid_date="skip", count=4)
        return self.approve(draft)

    def gregorian_ordinal_weekday(self):
        # Anchor on the first of the next month so the second Tuesday is still future.
        anchor = (self.day.replace(day=1) + timedelta(days=32)).replace(day=1)
        days = []
        for offset in range(4):
            year, month_index = divmod(anchor.year * 12 + anchor.month - 1 + offset, 12)
            first = anchor.replace(year=year, month=month_index + 1)
            days.append(first + timedelta(days=7 + (1 - first.weekday()) % 7))
        spec = Schedule("UAT Ordinal Weekday", self.local_start(4, 20, days[0]), "gregorian",
                        offsets=(0, 20), expected_dates=tuple(days))
        draft = self.draft(f"Schedule {spec.title} on the second Tuesday of every month at 04:20; "
                           f"starting {anchor}; for 4 occurrences; at start and 20 minutes before", spec)
        stored = self.state["proposal"][draft.rule]["gregorian"]
        _fields(stored, anchor=anchor.isoformat(), unit="month", interval=1, ordinal_weekdays=[[2, 1]], count=4)
        return self.approve(draft)

    def gregorian_upgrade(self):
        rows=self.h.admin.execute("SELECT label,digest,verified FROM uat_recurrence_upgrade.witness ORDER BY label").fetchall()
        assert [label for label,_,_ in rows]==["lunar_schedule","occurrence","proposal","slot"]
        assert all(verified and len(digest)==64 for _,digest,verified in rows)
        assert self.h.admin.execute("SELECT count(*) FROM beta.proposal WHERE request_id IN (987001,987002)").fetchone()==(0,)
        assert self.h.admin.execute("""SELECT
          has_function_privilege('personal_gateway','beta.ui_decide(bigint,bigint,uuid,bigint,boolean)','EXECUTE'),
          has_function_privilege('personal_gateway','beta.ui_decide_v2(bigint,bigint,uuid,bigint,boolean)','EXECUTE'),
          has_table_privilege('personal_gateway','beta.gregorian_occurrence_edit','INSERT'),
          has_table_privilege('personal_backup','beta.gregorian_occurrence_edit','SELECT')""").fetchone()==(
            False,False,False,True)
        return {"legacy_fingerprints":{label:digest for label,digest,_ in rows}}

    def gregorian_exceptions(self):
        days=tuple(self.day+timedelta(days=n) for n in (0,2,4,6))
        spec=Schedule("UAT Occurrence Edit",self.local_start(23,20),"gregorian",offsets=(0,),expected_dates=days)
        draft=self.draft(f"Schedule UAT Occurrence Edit every 2 days at 23:20; starting {self.day}; "
                         "for 4 occurrences; at start",spec)
        granted=self.approve(draft)
        old={datetime.fromisoformat(row["starts"]).astimezone(IST).date():row["id"]
             for row in self.state["occurrence"].values() if row["rule"]==draft.rule}
        old_slots={s["occurrence"]:s["id"] for s in self.state["slot"].values() if s["occurrence"] in old.values()}
        destination=self.day+timedelta(days=3)
        partner_day=self.day+timedelta(days=5)
        partner=self.draft(f"Schedule UAT Move Partner on {partner_day} at 23:50; none",
                           Schedule("UAT Move Partner",self.local_start(23,50,day=partner_day)))
        self.approve(partner)
        heads=self.journal_heads()
        _,reply=self.read_reply(f"/move-occurrence {draft.rule} {days[1]} 23:20 {days[2]} 23:20",
                               substep="same-series-collision")
        assert "already belongs to another identity" in reply["text"] and self.journal_heads()==heads
        _,reply=self.read_reply(f"/move-occurrence {draft.rule} {days[1]} 23:20 {partner_day} 23:50",
                               substep="other-series-collision")
        assert "conflicts with an active occurrence" in reply["text"] and self.journal_heads()==heads

        def prepare(text,source,revision,action,generation=1):
            request,origin,reply=self.exchange(("sendMessage",),text=text)
            rows=self.delta({"proposal":1,"ui_call":1,"ui_change":1,"gregorian_occurrence_edit":1},
                            substep="occurrence-edit-preview")
            (change,)=rows["ui_change"]
            (edit,)=rows["gregorian_occurrence_edit"]
            token=exact_pair(controls(reply))
            _fields(change,proposal=token,target=draft.rule,revision=revision,action=action,outcome=None)
            _fields(edit,proposal=token,original=source,source=source,source_generation=generation,
                    operation=None,replacement=None)
            ticket=self.receipt(rows,origin,"sendMessage",proposal=token)
            assert f"Rule revision {revision} · occurrence generation {generation}" in reply["text"]
            return request,origin,ticket,token

        def apply(preview,state,source,revision,extra=None,*,confirm=True):
            request,origin,ticket,token=preview
            sequence=self.h.journal.head["sequence"]
            action="confirm" if confirm else "cancel"
            _,_,reply=self.exchange(("editMessageText",),data=f"{action}/{token}",origin=origin)
            after=self.snapshot()
            (operation,)=set(after["journal_operation"])-set(self.state["journal_operation"])
            updates={"ui_change":{token:{"outcome":state}},"proposal":{token:{"state":"expired"}}}
            additions={"ui_call":1,**JOURNAL_ROWS}
            new_id=None
            if source is not None:
                edits={"operation":operation}
                if extra is not None:
                    (new_id,)=set(after["occurrence"])-set(self.state["occurrence"])
                    edits["replacement"]=new_id
                    additions.update(occurrence=1,slot=1)
                updates["proposal"]={token:{"state":"cancelled"},draft.rule:{"revision":revision+1}}
                updates.update(occurrence={source:{"enabled":False}},slot={old_slots[source]:{"state":"cancelled"}},
                               gregorian_occurrence_edit={token:edits})
            rows=self.delta(additions,updates,substep="occurrence-edit-confirm")
            self.receipt(rows,origin,"editMessageText",proposal=token)
            if confirm:
                self.journal(rows,token,origin,ticket,request,state,sequence+2)
            else:
                (intent,)=rows["journal_intent"]
                (marker,)=rows["journal_operation"]
                _fields(intent,event="approval_consumption",epoch=self.h.epoch,operation=operation)
                _fields(marker,operation=operation,outcome=state)
                expected={"object":{"proposal_id":token,"revision":1,"decision":"reject"},
                          "evidence":{"request_id":request,"receipt_sha256":sha256(
                              f"preview-v1:{ticket}:{self.h.owner}:{origin}".encode()).hexdigest()}}
                assert json.loads(intent["binding_text"])==expected
                initial,final=self.h.journal.operation(operation)
                _fields(initial,**expected)
                _fields(final,phase="commit")
                assert self.journal_heads()[0]["sequence"]==sequence+2
            assert not controls(reply)
            label={"expired":"Preview expired","occurrence_skipped":"Occurrence skipped","occurrence_moved":"Occurrence moved",
                   "kept":"Change declined · original kept"}[state]
            assert reply["text"].startswith(f"{label} · {spec.title}\n")
            if extra is not None:
                self.check_materialization(rows,Preview(draft.rule,request,origin,ticket,
                    Schedule(spec.title,extra,offsets=(0,))))
            return {"operation":operation,"source":source,"replacement":new_id}

        refused=prepare(f"/skip-occurrence {draft.rule} {days[0]} 23:20",old[days[0]],1,"skip_occurrence")
        kept=apply(refused,"kept",None,1,confirm=False)
        stale=prepare(f"/skip-occurrence {draft.rule} {days[3]} 23:20",old[days[3]],1,"skip_occurrence")
        move=prepare(f"/move-occurrence {draft.rule} {days[1]} 23:20 {destination} 23:50",old[days[1]],1,"move_occurrence")
        heads=self.journal_heads()
        for actor,origin in ((self.h.owner,stale[1]),(self.h.owner+1,move[1])):
            self.exchange((),data=f"confirm/{move[3]}",origin=origin,actor=actor)
            self.delta({},substep="occurrence-edit-foreign-or-wrong-origin")
        assert self.journal_heads()==heads
        moved=apply(move,"occurrence_moved",old[days[1]],1,self.local_start(23,50,day=destination))
        heads=self.journal_heads()
        self.exchange(("answerCallbackQuery",),data=f"confirm/{move[3]}",origin=move[1])
        self.delta({},substep="occurrence-edit-replay")
        assert self.journal_heads()==heads
        refused=apply(stale,"expired",None,2)
        skip=prepare(f"/skip-occurrence {draft.rule} {days[2]} 23:20",old[days[2]],2,"skip_occurrence")
        skipped=apply(skip,"occurrence_skipped",old[days[2]],2)
        surviving=set(granted["occurrences"])-{moved["source"],skipped["source"]}|{moved["replacement"]}
        slots={s["id"] for s in self.state["slot"].values() if s["occurrence"] in surviving}
        proof={"occurrences":sorted(surviving),"slots":sorted(slots)}
        pause=self.transition(draft,proof,"pause",3)
        resume=self.transition(draft,proof,"resume",4)
        for source in (moved["source"],skipped["source"]):
            assert self.state["occurrence"][source]["enabled"] is False
            assert self.state["slot"][old_slots[source]]["state"]=="cancelled"
        assert self.h.admin.execute("SELECT * FROM e0035_restore.gregorian_exception_violations('beta')").fetchall()==[]
        origin,button=self.rule_control(draft.rule,"modify")
        request,message,_=self.exchange(("sendMessage",),data=button,origin=origin)
        self.receipt(self.delta({"ui_call":1},substep="select-exception-series-modify"),message,"sendMessage",request=request)
        heads=self.journal_heads()
        _,reply=self.read_reply(f"Replace with Schedule UAT Incompatible every 8 days at 23:20; starting {self.day}; none",
                               substep="exception-series-replacement-refused")
        assert "needs cancellation" in reply["text"] and self.journal_heads()==heads

        # Model an already claimed synthetic reminder. The civil suite does not invoke actual delivery.
        claimed=prepare(f"/skip-occurrence {draft.rule} {days[0]} 23:20",old[days[0]],5,"skip_occurrence",2)
        slot_id=old_slots[old[days[0]]]
        lease, deadline=self.h.admin.execute("""UPDATE beta.slot SET state='sending',attempts=1,
          lease=gen_random_uuid(),deadline=clock_timestamp()+interval '2 minutes' WHERE id=%s AND state='pending'
          RETURNING lease::text,to_jsonb(deadline)#>>'{}'""",(slot_id,)).fetchone()
        self.delta({},{"slot":{slot_id:{"state":"sending","attempts":1,"lease":lease,"deadline":deadline}}},
                   substep="synthetic-lease-fixture")
        rejected_claim=apply(claimed,"expired",None,5)
        heads=self.journal_heads()
        _,reply=self.read_reply(f"/skip-occurrence {draft.rule} {days[0]} 23:20",substep="claimed-occurrence-refused")
        assert "reminder attempt already exists" in reply["text"] and self.journal_heads()==heads
        return {"schedule":granted,"move":moved,"skip":skipped,"stale":refused,"pause":pause,"resume":resume,
                "declined":kept,"reserved_slot_preserved":slot_id,"claimed_decision":rejected_claim}

    def gregorian_reprojection(self):
        anchor=self.last_day+timedelta(days=1)
        spec=Schedule("UAT Future Window",self.local_start(23,55,day=anchor),"gregorian",offsets=(0,),
                      expected_dates=(anchor,anchor+timedelta(days=5)))
        draft=self.draft(f"Schedule UAT Future Window every 5 days at 23:55; starting {anchor}; "
                         f"through {anchor+timedelta(days=5)}; at start",spec)
        scheduled=self.approve(draft)
        assert scheduled["occurrences"]==[] and scheduled["slots"]==[]
        dates=self.h.admin.execute("""SELECT e.cand_day FROM beta.proposal p
          CROSS JOIN LATERAL beta.civil_enumerate(p,NULL,%s) e WHERE p.id=%s""",
          (self.now+timedelta(days=6),draft.rule)).fetchall()
        assert dates==[(anchor,),(anchor+timedelta(days=5),)]
        # A deliberately unprojected, synthetic legacy-in-time fixture exercises real rolling materialization.
        # Its first nominal identity is already elapsed and still consumes the first count.
        start=self.today-timedelta(days=3)
        payload={"version":1,"anchor":start.isoformat(),"unit":"day","interval":5,"weekdays":[],"month_days":[],
                 "ordinal_weekdays":[],"last_day":False,"invalid_date":None,"until":None,"count":2}
        rule,=self.h.admin.execute("""INSERT INTO beta.proposal(request_id,epoch,expires,title,frequency,
          starts,at_time,offsets,duration_minutes,state,gregorian) VALUES
          (987003,%s,clock_timestamp()+interval '15 minutes','UAT Rolling Fixture','gregorian',
          %s,'23:59',ARRAY[0],30,'active',%s::jsonb) RETURNING id::text""",
          (self.h.epoch,start,json.dumps(payload))).fetchone()
        self.delta({"proposal":1},substep="synthetic-rolling-fixture")
        heads=self.journal_heads()
        self.h.projector.execute("SELECT beta.roll_forward()")
        rows=self.delta({"occurrence":1,"slot":1},substep="gregorian-positive-reprojection")
        fixture=Preview(rule,987003,0,"",Schedule("UAT Rolling Fixture",
                        self.local_start(23,59,day=start+timedelta(days=5)),duration=30,offsets=(0,)))
        rolled=self.check_materialization(rows,fixture)
        for _ in range(2):
            self.h.projector.execute("SELECT beta.roll_forward()")
            self.delta({},substep="gregorian-idempotent-reprojection")
        assert self.journal_heads()==heads
        cancel=self.draft(f"/cancel {rule}",Schedule(fixture.spec.title,self.local_start(23,59,day=start),offsets=(0,)),
                          target_rule=fixture,action="cancel",substep="started-gregorian-cancel-preview")
        removed=self.approve(cancel,previous=fixture,previous_proof=rolled,outcome="removed",substep="started-gregorian-cancel")
        origin,button=self.rule_control(draft.rule,"modify")
        request,message,_=self.exchange(("sendMessage",),data=button,origin=origin)
        self.receipt(self.delta({"ui_call":1},substep="select-gregorian-series-modify"),message,"sendMessage",request=request)
        first=next(self.day+timedelta(days=i) for i in range(32) if (self.day+timedelta(days=i)).day==16)
        year,month=divmod(first.year*12+first.month+1,12)
        replacement_spec=Schedule("UAT Updated Interval",self.local_start(23,58,day=first),"gregorian",
                                  expected_dates=(first,first.replace(year=year,month=month+1)))
        replacement=self.draft(f"Replace with Schedule UAT Updated Interval every 2 months at 23:58; starting {first}; "
                               "for 2 occurrences; none",replacement_spec,target_rule=draft,action="replace")
        changed=self.approve(replacement,previous=draft,previous_proof=scheduled,outcome="replaced")
        return {"schedule":scheduled,"shifted_projection_days":[day.isoformat() for day, in dates],
                "rolled_occurrences":rolled["occurrences"],"rolled_slots":rolled["slots"],"cancelled":removed,
                "replacement":changed}

    def range_offsets(self):
        spec = Schedule("UAT Range", self.local_start(13), duration=60, offsets=(0, 15))
        return self.approve(self.draft("Schedule UAT Range tomorrow from 1 PM to 2 PM; 15 minutes before and at start", spec))

    def relative_point(self):
        first = Schedule("UAT Point", self.local_start(16), offsets=())
        point = self.approve(self.draft("Schedule UAT Point tomorrow at 4 PM; none; point", first))
        second = Schedule("UAT Relative", self.local_start(0, 30))
        relative = self.approve(self.draft("Schedule UAT Relative in 90 minutes; none", second,
                                           at=self.local_start(23, day=self.today), substep="relative-preview"),
                                substep="relative-confirm")
        return {"point": point, "relative": relative}

    def clarify(self):
        heads = self.journal_heads()
        origin, reply = self.read_reply("Schedule UAT Study tomorrow")
        assert not controls(reply) and self.journal_heads() == heads, "clarification changed approval state"
        if "What time" not in reply["text"]:
            raise ProductFailure("missing clock question differs", {"reply_message": origin})
        return {"reply_message": origin}

    def rule_control(self, rule, action, *, paused=False):
        command = "/paused" if paused else "/rules"
        for page in (1, 2):  # This batch creates at most eight active rules before selecting any control.
            step = f"{'paused' if paused else 'rules'}-page-{page}"
            origin, reply = self.read_reply(command if page == 1 else f"{command} {page}", substep=step)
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
        self.receipt(self.delta({"ui_call": 1}, substep="select-modify"), message, "sendMessage", request=req)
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
        self.delta({}, substep=f"{action}-preview")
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
        (change,) = self.delta({"change_review": 1}, updates, substep=f"{action}-confirm")["change_review"]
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
        wrong_origin, _ = self.read_reply("/date", substep="wrong-origin-message")
        button = f"confirm/{draft.rule}"
        journal_head = self.h.journal.head
        wrong_id, _, _ = self.exchange((), data=button, origin=wrong_origin)
        self.delta({}, substep="wrong-origin-confirm")
        foreign_id, _, _ = self.exchange((), data=button, origin=draft.origin, actor=self.h.owner + 1)
        self.delta({}, substep="foreign-actor-confirm")
        assert self.h.journal.head == journal_head and self.h.tip.read() == journal_head
        proof = self.approve(draft)
        head = self.h.journal.head
        duplicate_id, _, _ = self.exchange(("answerCallbackQuery",), data=button, origin=draft.origin)
        self.delta({}, substep="duplicate-confirm")
        origin, token = self.rule_control(draft.rule, "modify")
        stale_id, _, _ = self.exchange((), data=token, origin=origin, at=self.now + timedelta(seconds=901))
        self.delta({}, substep="expired-modify-control")
        assert self.h.journal.head == head and self.h.tip.read() == head and self.h.review.rule_edit is None
        return proof | {"wrong_origin_request": wrong_id, "foreign_request": foreign_id,
                        "duplicate_request": duplicate_id, "stale_request": stale_id}

    def conflict_disclosure(self, *, gregorian=False):
        from dincharya.conflict_gateway_routing import parse_callback

        hour=21 if gregorian else 20
        partner_title="UAT Gregorian Partner" if gregorian else "UAT Partner"
        partner = self.draft(f"Schedule {partner_title} tomorrow at {hour}:00 for 30 minutes; none",
                             Schedule(partner_title, self.local_start(hour), duration=30))
        prior = self.approve(partner)
        spec = Schedule("UAT Conflict", self.local_start(20, 15), "weekly", 30, (0,))
        command = f"Schedule UAT Conflict every {self.day:%A} at 20:15 for 30 minutes; at start"
        if gregorian:
            expected=tuple(self.day+timedelta(days=n) for n in (0,9,18))
            spec=Schedule("UAT Gregorian Conflict",self.local_start(hour,15),"gregorian",30,(0,),expected)
            command=(f"Schedule UAT Gregorian Conflict every 9 days at {hour}:15 for 30 minutes; "
                     f"starting {self.day}; for 3 occurrences; at start")
        # Fix the parser time to the end of today, but keep real database
        # time for the subsequent live-offer expiry checks.
        heads = self.journal_heads()
        request, origin, reply = self.exchange(("sendMessage",), text=command,
                                               at=None if gregorian else self.local_start(23, 59, self.today))

        rows = self.delta({"proposal": 1, "ui_call": 1, "proposal_preference": 1,
                           "override_offer": 1, "override_pair": 1, "override_disclosure_delivery": 1},
                          substep="conflict-disclosure")
        (proposal,) = rows["proposal"]
        self.check_draft(proposal, request, spec)
        if gregorian:
            assert proposal["gregorian"]["interval"]==9 and proposal["gregorian"]["count"]==3
            assert f"Every 9 days, anchored {self.day}, for 3 scheduled occurrences" in reply["text"]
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
        assert self.journal_heads() == heads, "conflict disclosure changed journal state"
        proof = {"offer": offer["id"], "proposal": rule, "partner": prior, "pair": 1,
                 "disclosure_message": origin, "disclosure_receipt": ticket}
        if f'overlaps {partner_occurrence} "{partner.spec.title}" (rev 1)' not in reply["text"]:
            raise ProductFailure("conflict disclosure omitted the verified partner", proof)
        self.conflict = Preview(rule, request, origin, ticket, spec), offer
        return proof

    def gregorian_conflict(self):
        self.conflict_disclosure(gregorian=True)
        return self.conflict_approval()

    def conflict_approval(self):
        from dincharya.daily_review import reviewed_time

        draft, offer = self.conflict
        offer_id = offer["id"]
        callback = f"approve|{offer_id}|1"
        wrong, _ = self.read_reply("/date", substep="wrong-origin-message")
        heads = self.journal_heads()
        req, message, reply = self.exchange(("sendMessage",), data=callback, origin=wrong)
        self.receipt(self.delta({"ui_call": 1}, substep="wrong-origin-override"), message, "sendMessage", request=req)
        assert self.journal_heads() == heads, "wrong-origin conflict approval changed journal state"
        assert "That review is unavailable" in reply["text"]
        seq = heads[0]["sequence"]
        before = len(self.h.recorder.calls)
        req, message, reply = self.exchange(None, data=callback, origin=draft.origin)
        methods = tuple(self.h.recorder.calls[before:])
        assert methods in ((), ("editMessageText",), ("sendMessage",)), "unexpected conflict approval response"
        separate_reply = methods == ("sendMessage",)
        after = self.snapshot()
        intent_ids = after["journal_intent"].keys() - self.state["journal_intent"].keys()
        (operation,) = intent_ids
        committed_offer = after["override_offer"][offer_id]
        pair_key = (offer_id, 1)
        pair = after["override_pair"][pair_key]
        assert committed_offer["consumed_xid"].isdigit(), "override lacks a consuming transaction"
        rows = self.delta({"ui_call": 1 + separate_reply, **self.projection_size(draft), **JOURNAL_ROWS}, {
            "proposal": {draft.rule: {"state": "active"}},
            "override_offer": {offer_id: {"state": "consumed", "operation": operation,
                                          "consumed_xid": committed_offer["consumed_xid"]}},
            "override_pair": {pair_key: {"new_occurrence": pair["new_occurrence"], "new_generation": 1}},
        }, substep="conflict-confirm")
        proof = self.check_materialization(rows, draft, offer=offer_id, overlapping=draft.spec.start)
        (overridden,) = [row for row in rows["occurrence"] if row["override_offer"] == offer_id]
        assert pair["new_occurrence"] == overridden["id"]
        (edit,) = [row for row in rows["ui_call"] if row["method"] == "editMessageText"]
        acknowledged = False
        if methods == ("editMessageText",):
            self.receipt({"ui_call": [edit]}, draft.origin, "editMessageText", proposal=draft.rule)
            assert message == draft.origin, "conflict approval edited a different message"
            assert not controls(reply), "finished edit still exposes approval controls"
            timing = reviewed_time(draft.spec.start.date(), draft.spec.start.time(), draft.spec.duration)
            acknowledged = reply["text"] == (f"Confirmed · {draft.spec.title}\n{timing}\n"
                                              "The reviewed conflict override was applied.")
        else:
            _fields(edit, epoch=self.h.epoch, proposal=draft.rule, method="editMessageText", state="reserved",
                    chat=None, message=None, reply_update=None)
            if separate_reply:
                self.receipt({"ui_call": [r for r in rows["ui_call"] if r["id"] != edit["id"]]},
                             message, "sendMessage", request=req)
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
        self.delta({}, substep="conflict-replay")
        assert self.h.tip.read() == self.h.journal.head == head
        proof.update(offer=offer_id, journal_operation=operation, approval_request=req,
                     replay_request=replay, database_decision="active", journal_phase="commit",
                     ui_edit=edit["id"], ui_edit_state=edit["state"], ui_edit_message=edit["message"],
                     acknowledgement_matches=acknowledged, approval_response=list(methods))
        if edit["state"] == "reserved":
            reason = ("conflict approval left the UI edit reserved" if methods
                      else "conflict approval was silent and left the UI edit reserved")
            raise ProductFailure(reason, proof)
        if not acknowledged:
            raise ProductFailure("conflict approval edit did not acknowledge the committed override", proof)
        return proof

    def stale_approval(self):
        spec = Schedule("UAT Superseded", self.local_start(10, 45), offsets=(0,))
        original = self.draft("Schedule UAT Superseded tomorrow at 10:45; at start", spec)
        prior = self.approve(original)
        command = f"/cancel {original.rule}"
        stale = self.draft(command, spec, target_rule=original, action="cancel", substep="older-cancel-preview")
        winner = self.draft(command, spec, target_rule=original, action="cancel", substep="newer-cancel-preview")
        assert (stale.rule != winner.rule and stale.origin != winner.origin
                and self.state["ui_change"][stale.rule]["revision"] == 1), "approval previews are not distinct"
        removal = self.approve(winner, previous=original, previous_proof=prior, outcome="removed")
        _fields(self.state["proposal"][original.rule], state="cancelled", revision=2)
        pending = self.state["proposal"][stale.rule]
        _fields(pending, state="pending", revision=1)
        database_now, = self.h.admin.execute("SELECT clock_timestamp()").fetchone()
        assert datetime.fromisoformat(pending["expires"]) > database_now, "stale approval fixture expired by time"
        head, _ = self.journal_heads()
        request, _, reply = self.exchange(("editMessageText",), data=f"confirm/{stale.rule}", origin=stale.origin)
        rows = self.delta({"ui_call": 1, **JOURNAL_ROWS}, {
            "proposal": {stale.rule: {"state": "expired"}}, "ui_change": {stale.rule: {"outcome": "expired"}},
        }, substep="stale-cancel-confirm")
        edit = self.receipt(rows, stale.origin, "editMessageText", proposal=stale.rule)
        self.journal(rows, stale.rule, stale.origin, stale.ticket, stale.request, "expired", head["sequence"] + 2)
        assert not controls(reply), "expired edit still exposes approval controls"
        proof = {"original": prior, "cancellation": removal, "stale_proposal": stale.rule,
                 "stale_receipt": stale.ticket, "edit_receipt": edit, "callback_request": request,
                 "journal_operation": rows["journal_operation"][0]["operation"]}
        if not reply["text"].startswith(f"Preview expired · {spec.title}\n"):
            raise ProductFailure("stale approval did not display the verified expiry", proof)
        return proof


class WorkerHarness(pgharness.PgHarness):
    def _psycopg_connect(self, role=None):
        session = super()._psycopg_connect(role)
        if role == "personal_worker":
            self.worker = session
        elif role == "personal_operator":
            self.operator = session
        return session


class CivilWorker(CivilFunctional):
    tables = LEGACY_TABLES | {"journal_delivery_reservation": "operation", "journal_delivery_outcome": "operation",
                      "cutover_progress": "operation"}
    empty_tables = LEGACY_TABLES.keys() | {"journal_delivery_reservation", "journal_delivery_outcome"}

    def finalized_daily_binding(self):
        pending, operation = self.h.journal.cutover_state()
        assert not pending, "worker journal contains an unresolved cutover"
        if operation is None:
            raise WorkerAuthorityBlocked(WORKER_AUTHORITY_BLOCKER)
        from dincharya.planned_cutover import assert_daily_binding

        _, final = self.h.journal.operation(operation)
        _fields(final, event="planned_cutover", phase="commit", authority_epoch=self.h.epoch)
        pin = final["evidence"]["approval_sha256"]
        assert_daily_binding(self.h.review.conn, self.h.journal, pin)
        _fields(self.state["cutover_progress"][operation], operation=operation, started=False, cursor_id=0)
        return operation, pin

    def delivery(self):
        from dincharya.authority_journal import record_bytes
        from dincharya.journal_delivery import DeliveryEvidence, SyntheticTransportVerifier, evidence_digest
        from dincharya.journal_runtime import RuntimeCustody

        cutover, pin = self.finalized_daily_binding()
        starts = self.now.astimezone(IST).replace(second=0) + timedelta(minutes=3)
        due = starts - timedelta(minutes=1)
        if starts.date() != self.today:
            raise lifecycle.HarnessBlocked("delivery fixture needs three minutes before the IST date boundary")
        self.h.admin.execute("GRANT personal_journal_delivery_test TO personal_worker,personal_journal_attestor")

        def gate(operation):
            return self.h.review.conn.execute("SELECT beta.journal_live_gate(%s,%s,%s,'daily',%s,NULL)",
                                              (self.h.owner, self.h.bot, pin, operation)).fetchone()

        assert gate("start") == (0,), "synthetic worker authority did not open"
        self.delta({}, {"cutover_progress": {cutover: {"started": True}}}, substep="daily-gate-start")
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
        self.delta({}, substep="worker-before-due")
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
                          {"slot": {slots[1]: {"state": "sent", "attempts": 1, "chat": self.h.owner, "message": message}}},
                          substep="worker-delivery")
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
        self.delta({}, substep="worker-repeat")
        assert len(receipts) == 1 and self.h.tip.read() == self.h.journal.head == committed
        return proof | {"sent_slot": slots[1], "future_slot": slots[0], "operation": operation,
                        "recorded_message": message, "early_tick": "no-send", "repeat_tick": "no-send",
                        "transport": "in-memory recorder"}


CASES = (
    ("CIV-BIND", None, "pass"),
    ("CIV-DAILY", CivilFunctional.daily, "pass"),
    ("CIV-WEEKLY", CivilFunctional.weekly, "pass"),
    ("CIV-YEARLY", CivilFunctional.yearly, "pass"),
    ("CIV-MONTHLY", CivilFunctional.monthly, "pass"),
    ("CIV-GREGORIAN-INTERVAL", CivilFunctional.gregorian_interval, "pass"),
    ("CIV-GREGORIAN-POLICY", CivilFunctional.gregorian_policy, "pass"),
    ("CIV-GREGORIAN-UPGRADE", CivilFunctional.gregorian_upgrade, "pass"),
    ("CIV-GREGORIAN-EXCEPTIONS", CivilFunctional.gregorian_exceptions, "pass"),
    ("CIV-GREGORIAN-REPROJECTION", CivilFunctional.gregorian_reprojection, "pass"),
    ("CIV-GREGORIAN-CONFLICT", CivilFunctional.gregorian_conflict, "pass"),
    ("CIV-RANGE-OFFSETS", CivilFunctional.range_offsets, "pass"),
    ("CIV-RELATIVE-POINT", CivilFunctional.relative_point, "pass"),
    ("CIV-CLARIFY", CivilFunctional.clarify, "expected-clarification"),
    ("CIV-MODIFY-CANCEL", CivilFunctional.modify_cancel, "pass"),
    ("CIV-PAUSE-RESUME", CivilFunctional.pause_resume, "pass"),
    ("CIV-CALLBACKS", CivilFunctional.callbacks, "pass"),
    ("CIV-CONFLICT", CivilFunctional.conflict_disclosure, "pass"),
    ("CIV-CONFLICT-APPROVAL", CivilFunctional.conflict_approval, "pass"),
    ("CIV-STALE-APPROVAL", CivilFunctional.stale_approval, "pass"),
    ("CIV-GREGORIAN-SKIP-INVALID", CivilFunctional.gregorian_skip_invalid, "pass"),
    ("CIV-GREGORIAN-ORDINAL-WEEKDAY", CivilFunctional.gregorian_ordinal_weekday, "pass"),
)
PROFILES = {
    environment.FUNCTIONAL_MODE: CASES,
    environment.WORKER_MODE: (CASES[0], ("CIV-WORKER", CivilWorker.delivery, "pass")),
}
REQUIRES = {"CIV-CONFLICT-APPROVAL": ("CIV-CONFLICT",)}
PRODUCT_FAILURE_CASES = {"CIV-MONTHLY", "CIV-CLARIFY", "CIV-CONFLICT", "CIV-CONFLICT-APPROVAL", "CIV-STALE-APPROVAL",
                         "CIV-GREGORIAN-CONFLICT"}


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
        passed = {row["id"]}
        for row, (_, case, expect) in zip(rows[1:], cases[1:]):
            skipped = skip_reason(row["id"], passed, stopped=None)
            if skipped:
                row["reason"] = skipped
                continue
            suite.same_database_day()
            try:
                proof = case(suite)
            except ProductFailure as exc:
                if row["id"] not in PRODUCT_FAILURE_CASES or not isinstance(exc.proof, dict) or not exc.proof:
                    raise AssertionError("unexpected recoverable functional failure") from exc
                row.update(outcome="fail", failure_kind="product", reason=str(exc), proof=exc.proof)
            else:
                row.update(outcome=expect, proof=proof)
                passed.add(row["id"])
    except Exception as exc:
        diagnostic = _binding_diagnostic(getattr(harness, "bind_stage", stage) if row is rows[0] else row["id"], exc)
        if isinstance(exc, lifecycle.HarnessBlocked):
            reason = WORKER_AUTHORITY_BLOCKER if isinstance(exc, WorkerAuthorityBlocked) else diagnostic["exception"]
            row.update(outcome="blocked", reason=reason, diagnostic=diagnostic)
        else:
            if isinstance(exc, oracle.SqlDeltaMismatch):
                diagnostic.update(exception="SqlDeltaMismatch", sql_delta={"case": row["id"], **exc.evidence})
            row.update(outcome="fail", failure_kind="boundary", reason=diagnostic["exception"], diagnostic=diagnostic)
        stopped = False
        for result in rows:
            if stopped:
                result["reason"] = f"stopped after {row['id']}"
            stopped |= result is row
    finally:
        if harness is not None:
            try:
                harness.close()
                report["child_cleanup"] = "closed"
            except Exception:
                report["child_cleanup"] = "failed"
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
