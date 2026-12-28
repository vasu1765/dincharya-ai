"""Disposable qualified-lunar scenarios on the signed dispatcher and SQL oracle."""
import argparse
from datetime import date, datetime, time, timedelta, timezone
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
import re

from dincharya.daily_review import IST
from dincharya.journal_runtime import JournalLunarAdministration

from . import lifecycle, lunar_fixture as fixture, oracle, pgharness, target
from .native_functional import CivilFunctional, Preview, Schedule, TABLES, JOURNAL_ROWS, controls
from .native_smoke import SOCKET, _binding_diagnostic, _fields
from .telegram.logic import exact_pair

PROFILE = "lunar-functional"
REPO = Path(__file__).resolve().parents[3]
HISTORICAL = "What was the Tithi on 7 December 2023 at 4:30 AM in Delhi?"
BASIS_LOOKUP = "What was the Tithi on 10 January 2026{} in Delhi?"
ANNIVERSARY = "Remind me \"{}\" {} at {} AM; Purnimanta; ordinary; review"
SINGLE = PAIR = ("I have no checked dates for that lunar schedule, so nothing was saved. Try the other month naming "
                 "(Purnimanta or Amanta), ordinary months, or one Paksha.")
BEFORE = "Dates come from the reviewed astronomical calculation."
LUNAR_TABLES = {
    "lunar_schedule": "rule", "lunar_generic_rule": "rule", "lunar_rule_member": ("rule", "position"),
    "lunar_generic_occurrence": lambda row: (row["rule"], row["profile"], row["identity"]["lunation_cycle"]),
    "lunar_profile": "digest",
    "lunar_forecast": ("profile", "cycle"), "lunar_profile_scope": "profile",
    "lunar_qualification_grant": ("qualification_digest", "authorization_version"),
    "lunar_profile_withdrawal": "profile",
}


class LunarFunctional(CivilFunctional):
    tables = TABLES | LUNAR_TABLES
    empty_tables = tables.keys()
    allow_clock = staticmethod(fixture.allow_clock)
    clock_refusal = "outside the reviewed fixed lunar fixture clock window"

    def __init__(self, harness, index, files):
        super().__init__(harness)
        if not self.allow_clock(self.now.astimezone(IST)):
            raise lifecycle.HarnessBlocked(self.clock_refusal)
        self.index, self.files = index, files
        self.h.review.algorithm_provenance = True
        self.historical = json.loads(files["historical.json"])
        self.h.review.lookup = self.lookup
        self.h.review.anniversary = self.anniversary
        attestor, reviewer, publisher = (self.h._connect(role) for role in
            ("personal_journal_attestor", "personal_lunar_reviewer", "personal_lunar_publisher"))
        self.publisher = JournalLunarAdministration(self.h.journal, attestor, reviewer, publisher)

    def lookup(self, question, detailed):
        return self.historical["lookup"][question]

    def anniversary(self, rule, year):
        if rule["month"] == "margashirsha":
            key = str(year)
        else:
            key = f"{rule['month']}-{rule['birth_basis']}-{year}"
        return self.historical["annual"][key]

    def text(self, text, *, at=None):
        request, origin, reply = self.exchange(("sendMessage",), text=text, at=at)
        self.receipt(self.delta({"ui_call": 1}, substep="lunar-read-or-clarify"), origin, "sendMessage", request=request)
        # A question may offer answers. Nothing here may confirm, cancel or change a schedule.
        assert all(data.startswith("ask/") for data in controls(reply))
        return reply["text"]

    def ask_monthly(self, paksha="", *, title="UAT-M Yoga", clock="6 AM", convention="Purnimanta",
                    kind="ordinary", tithi="Ekadashi", at_start=False):
        clause = "15 minutes before, at start" if at_start else "15 minutes before"
        question = f"Schedule {title} every {paksha}{tithi} at {clock} for 1 hour; {convention}; {kind}; review; {clause}"
        assert "only the first date" in self.text(question).lower()

    def reject_monthly(self, paksha="", **options):
        self.ask_monthly(paksha, **options)
        assert self.text("automatic future occurrences") == (SINGLE if paksha else PAIR)

    def publication(self, name, *, authorize_only=False, have_grant=False):
        p, q = (self.files[f"{name}.{suffix}"] for suffix in ("profile","qualification"))
        pin, qual = fixture.digest(p), fixture.digest(q)
        data, grant = json.loads(p), json.loads(q)
        expected_size = len(data["forecasts"])
        if not have_grant:
            now, = self.h.admin.execute("SELECT clock_timestamp()").fetchone()
            expiry = (now.astimezone(timezone.utc) + timedelta(minutes=15)).strftime("%Y-%m-%dT%H:%M:%SZ")
            assert self.publisher.authorize(q.decode("ascii"), qual, 1, expiry) == 1
            rows = self.delta({"lunar_qualification_grant": 1, **JOURNAL_ROWS}, substep="lunar-exact-grant")
            self.check_publication_marker(rows, "grant_authorization", pin, qual)
            (binding,) = rows["lunar_qualification_grant"]
            _fields(binding, profile_digest=pin, qualification_digest=qual, authorization_version=1,
                    candidate_digest=grant["candidate_sha256"])
        if authorize_only:
            return pin

        self.publisher.publish(p.decode("ascii"), pin, qual, 1)
        rows = self.delta({"lunar_profile": 1, "lunar_profile_scope": 1, "lunar_forecast": expected_size,
                           **JOURNAL_ROWS}, substep="lunar-qualified-publication")
        self.check_publication_marker(rows, "profile_publication", pin, qual)
        (profile,) = rows["lunar_profile"]
        (scope,) = rows["lunar_profile_scope"]
        _fields(profile, digest=pin, first_day=data["first"], end_day=data["end"], **data["rule"])
        _fields(scope, profile=pin, scope="qualified")
        observed = {f["anchor"]: f for f in rows["lunar_forecast"]}
        assert len(observed) == expected_size
        for f in data["forecasts"]:
            record = observed[f["anchor"]]
            _fields(record, profile=pin, cycle=f["cycle"], selected_day=f["day"], disposition=f["status"],
                    margin_seconds=f["margin_seconds"])
            ordinal = data["rule"]["ordinal"]
            assert record["identity"] == {
                "version": 2, "convention": data["rule"]["convention"], "month": f["month"],
                "intercalation": f["intercalation"], "lunation_cycle": f["cycle"],
                "paksha": "shukla" if ordinal <= 15 else "krishna", "tithi": (ordinal-1)%15+1,
            }
        if name in fixture.incident_expectations():
            selected, withheld = fixture.incident_expectations()[name]
            assert tuple(sorted(f["selected_day"] for f in observed.values() if f["selected_day"])) == selected
            assert {day: f["disposition"] for day, f in observed.items() if not f["selected_day"]} == withheld
        return pin

    def check_publication_marker(self, rows, event, pin, qual):
        (intent,) = rows["journal_intent"]
        (marker,) = rows["journal_operation"]
        _fields(intent, event=event, epoch=self.h.epoch)
        _fields(marker, operation=intent["operation"], outcome="1" if event=="grant_authorization" else "published")
        initial, terminal = self.h.journal.operation(intent["operation"])
        _fields(initial, event=event, object={"profile_sha256": pin, "qualification_sha256": qual,
                                             "authorization_version": 1})
        _fields(terminal, phase="commit")
        self.journal_heads()

    def calendar_draft(self, text, spec, *, at=None, profiles=(), automatic=True, legacy=None, contains=()):
        before = self.journal_heads()
        request, origin, reply = self.exchange(("sendMessage",), text=text, at=at)
        extra = {"lunar_generic_rule": 1, "lunar_rule_member": len(profiles)} if profiles else {"lunar_schedule": 1}
        rows = self.delta({"proposal": 1, "ui_call": 1, "proposal_preference": 1, **extra}, substep="lunar-preview")
        (row,) = rows["proposal"]
        self.check_draft(row, request, spec)
        rule = row["id"]
        assert exact_pair(controls(reply)) == rule
        assert spec.title in reply["text"] and all(line in reply["text"] for line in contains)
        (pref,) = rows["proposal_preference"]
        _fields(pref, proposal=rule, epoch=self.h.epoch, revision=0)
        ticket = self.receipt(rows, origin, "sendMessage", proposal=rule)
        if profiles:
            (generic,) = rows["lunar_generic_rule"]
            _fields(generic, rule=rule, profile=profiles[0], automatic=automatic)
            members = sorted(rows["lunar_rule_member"], key=lambda member: member["position"])
            common_first = max(self.state["lunar_profile"][profile]["first_day"] for profile in profiles)
            common_end = min(self.state["lunar_profile"][profile]["end_day"] for profile in profiles)
            for position, (member, profile) in enumerate(zip(members, profiles, strict=True), 1):
                days = [f for f in self.state["lunar_forecast"].values() if f["profile"] == profile
                        and f["selected_day"] and common_first <= f["selected_day"] < common_end
                        and date.fromisoformat(f["selected_day"]) in spec.expected_dates]
                first = min(days, key=lambda f: f["selected_day"])
                _fields(member, rule=rule, position=position, profile=profile, first_identity=first["identity"])
            assert generic["first_identity"] == members[0]["first_identity"]
        else:
            (binding,) = rows["lunar_schedule"]
            _fields(binding, rule=rule, **legacy)
        assert before == self.journal_heads()
        return Preview(rule, request, origin, ticket, spec)

    def projection_size(self, draft):
        sizes = super().projection_size(draft)
        if draft.rule in self.state["lunar_generic_rule"]:
            sizes["lunar_generic_occurrence"] = sizes["occurrence"]
        return sizes

    def check_materialization(self, rows, draft, *, offer=None, overlapping=None):
        proof = super().check_materialization(rows, draft, offer=offer, overlapping=overlapping)
        if draft.rule in self.state["lunar_generic_rule"]:
            occurrences = {row["id"]: row for row in rows["occurrence"]}
            members = {row["profile"] for row in self.state["lunar_rule_member"].values() if row["rule"] == draft.rule}
            bindings = rows["lunar_generic_occurrence"]
            assert {row["occurrence"] for row in bindings} == set(occurrences)
            for row in bindings:
                assert row["profile"] in members
                occurrence = occurrences[row["occurrence"]]
                local_day = datetime.fromisoformat(occurrence["starts"]).astimezone(IST).date().isoformat()
                forecast = self.state["lunar_forecast"][(row["profile"], row["identity"]["lunation_cycle"])]
                _fields(row, rule=draft.rule, disposition="materialized", identity=forecast["identity"])
                _fields(forecast, selected_day=local_day)
            proof["lunar_profiles"] = sorted(members)
        return proof

    def spec(self, title, days, hour, duration=None, offsets=()):
        dates = tuple(map(date.fromisoformat, days))
        return Schedule(title, self.local_start(hour, day=min(dates)), duration=duration, offsets=offsets, expected_dates=dates)

    def no_publication(self):
        self.reject_monthly()
        self.reject_monthly("Shukla ")
        self.reject_monthly("Krishna ")
        pin = self.publication("incident/purnimanta-11", authorize_only=True)
        self.reject_monthly("Shukla ")
        self.reject_monthly()
        assert not self.state["lunar_profile"] and not self.state["proposal"]
        return {"grant_without_publication": pin}

    def historical_annual(self):
        at = datetime(2026, 12, 12, 9, tzinfo=IST)
        assert "At 04:30 AM: Krishna Dashami" in self.text(HISTORICAL, at=at).splitlines()
        legacy = {"lunar_key": "margashirsha-purnimanta-krishna-10", "month_kind": "ordinary",
                  "basis": "instant", "repeated": "review", "annual": True}
        annual = self.calendar_draft(ANNIVERSARY.format("UAT Annual", "every year", 7) + "; 15 minutes before",
            self.spec("UAT Annual", ("2027-11-23",), 7, offsets=(15,)), at=at,
            legacy=legacy, contains=("Every year", "The 2026 occurrence time has already passed.", "23 Nov 2027"))
        proof = self.approve(annual)
        assert "At 04:30 AM: Krishna Dashami" in self.text(HISTORICAL, at=at).splitlines()
        once = self.calendar_draft(ANNIVERSARY.format("UAT Once", "next year", 8) + "; none",
            self.spec("UAT Once", ("2027-11-23",), 8), at=at,
            legacy=legacy | {"annual": False}, contains=("2027 only",))
        return {"annual": proof, "once": self.approve(once)}

    def coverage_gap(self):
        shukla = self.publication("incident/purnimanta-11", have_grant=True)
        krishna = self.publication("forecast/purnimanta-26")
        self.reject_monthly()
        return {"qualified_nonoverlapping_profiles": [shukla, krishna]}

    def paired_profiles_at(self, day):
        cutoff = datetime.combine(date.fromisoformat(day), time(9), IST)
        return self.h.admin.execute("""SELECT * FROM beta.lunar_pair_profiles(
            'monthly',11,NULL,'purnimanta','ordinary','review','explicit_rule',%s,%s)""", (time(6), cutoff)).fetchall()

    def singles(self):
        self.amanta = self.publication("incident/amanta-11")
        self.shukla = self.index["files"]["incident/purnimanta-11.profile"]
        self.krishna = self.publication("incident/purnimanta-26")
        next_shukla = self.publication("forecast/purnimanta-11")
        self.reject_monthly("Shukla ", kind="Adhika")
        proofs = {}
        for paksha, convention, pin, days, hour in (
            ("Shukla ", "Purnimanta", self.shukla, fixture.MATERIALIZED_SHUKLA, 6),
            ("Krishna ", "Purnimanta", self.krishna, fixture.MATERIALIZED_KRISHNA, 6),
            ("Shukla ", "Amanta", self.amanta, fixture.MATERIALIZED_SHUKLA, 8),
        ):
            self.ask_monthly(paksha, clock=f"{hour} AM", convention=convention)
            draft = self.calendar_draft("automatic future occurrences", self.spec("UAT-M Yoga", days, hour, 60, (15,)),
                profiles=(pin,), contains=(convention.lower(), "60 min", BEFORE, "Profile ends 15 Mar 2027"))
            proofs[convention + paksha.strip()] = self.approve(draft)
        next_krishna = self.index["files"]["forecast/purnimanta-26.profile"]
        assert self.paired_profiles_at("2027-02-01") == [(self.shukla, self.krishna)]
        for cutoff in ("2027-02-03", "2027-02-18"):
            assert self.paired_profiles_at(cutoff) == [(next_shukla, next_krishna)]
        proofs["refresh_transition"] = [next_shukla, next_krishna]
        return proofs

    def pair_spec(self, hour, automatic, convention="Purnimanta"):
        self.ask_monthly(clock=time(hour).strftime("%I:%M %p"), at_start=True, convention=convention)
        days = fixture.MATERIALIZED_SHUKLA + fixture.MATERIALIZED_KRISHNA
        if not automatic:
            days = (fixture.MATERIALIZED_SHUKLA[0], fixture.MATERIALIZED_KRISHNA[0])
        return self.spec("UAT-M Yoga", days, hour, 60, (0, 15))

    def pair_draft(self, hour, automatic):
        spec = self.pair_spec(hour, automatic)
        return self.calendar_draft("automatic future occurrences" if automatic else "first",
            spec, profiles=(self.shukla, self.krishna), automatic=automatic,
            contains=("Shukla: 19 Jan 2027", "Krishna: 03 Jan 2027",
                      "Common coverage 04 Dec 2026 through 15 Mar 2027 · 1 withheld", BEFORE, "60 min", "15 min before"))

    def pair(self):
        first = self.pair_draft(10, False)
        first_proof = self.approve(first)
        draft = self.pair_draft(12, True)
        wrong, _ = self.read_reply("/date", substep="lunar-wrong-origin")
        button = f"confirm/{draft.rule}"
        heads = self.journal_heads()
        self.exchange((), data=button, origin=wrong)
        self.delta({}, substep="lunar-wrong-origin-confirm")
        self.exchange((), data=button, origin=draft.origin, actor=self.h.owner+1)
        self.delta({}, substep="lunar-foreign-confirm")
        assert self.journal_heads() == heads
        self.paired = draft
        self.paired_proof = self.approve(draft)
        heads = self.journal_heads()
        self.exchange(("answerCallbackQuery",), data=button, origin=draft.origin)
        self.delta({}, substep="lunar-pair-replay")
        assert self.journal_heads() == heads
        return {"first": first_proof, "automatic": self.paired_proof}

    def annual_basis(self):
        proofs = {}
        for basis, question, day in (
            ("instant", BASIS_LOOKUP.format(" at 12 PM"), "2027-01-29"),
            ("sunrise", BASIS_LOOKUP.format(""), "2027-01-28"),
        ):
            pin = self.publication(f"annual/{basis}")
            text = self.text(question)
            displayed = "At 12:00 PM: Krishna Ashtami" if basis == "instant" else "At sunrise: Krishna Saptami"
            assert displayed in text.splitlines()
            title = f"UAT {basis}"
            draft = self.calendar_draft(ANNIVERSARY.format(title, "every year", 9) + "; none",
                self.spec(title, (day,), 9), profiles=(pin,), contains=(basis, "annual", BEFORE))
            proofs[basis] = self.approve(draft)
        return proofs

    def adhika_bound(self):
        pin = self.publication("annual/adhika")
        matches = [f for f in self.state["lunar_forecast"].values() if f["profile"] == pin]
        assert [(f["selected_day"], f["identity"]["month"], f["identity"]["intercalation"]) for f in matches] == [
            ("2031-08-25", "bhadrapada", "adhika")]
        assert self.last_day < date(2031, 8, 25)
        matches_at = self.h.admin.execute("""SELECT w.digest,
                   beta.lunar_window_first(w.digest,w.first_day,w.end_day,%s,%s)
            FROM beta.lunar_lookup_windows('annual',7,'bhadrapada','amanta','adhika','review','explicit_rule',%s) w""",
            (time(9), datetime(2031,8,1,tzinfo=IST), datetime(2031,8,1,tzinfo=IST))).fetchall()
        assert matches_at == [(pin, date(2031, 8, 25))]
        assert "only the first date" in self.text(
            "Schedule UAT Adhika every year on Shukla Saptami Bhadrapada at 9 AM; Amanta; Adhika; review").lower()
        assert self.text("automatic future occurrences") == SINGLE
        return {"profile": pin, "bounded_selected_date": "2031-08-25"}

    def withheld(self):
        repeated = self.publication("forecast/purnimanta-13")
        guarded = self.publication("negative/guarded")
        krishna = self.index["files"]["forecast/purnimanta-26.profile"]
        statuses = {(f["profile"], f["disposition"], f["identity"]["month"]): f
                    for f in self.state["lunar_forecast"].values()}
        assert statuses[(krishna, "skipped", "shravana")]["selected_day"] is None
        repeated_rows = [f for f in self.state["lunar_forecast"].values() if f["profile"] == repeated
                         and f["disposition"] == "repeated" and f["identity"]["month"] == "shravana"]
        assert len(repeated_rows) == 1 and repeated_rows[0]["selected_day"] is None
        expected = json.loads(self.files["guard-expectation.json"])
        guard = next(f for f in self.state["lunar_forecast"].values()
                     if f["profile"] == guarded and f["anchor"] == expected["anchor"])
        _fields(guard, disposition="guarded", selected_day=None, margin_seconds=None)
        assert len(expected["selected"]) > 0
        assert {f["selected_day"] for f in self.state["lunar_forecast"].values()
                if f["profile"] == guarded and f["selected_day"]} == set(expected["selected"])
        draft = self.calendar_draft(f"/lunar-rule {guarded} auto 11:00 UAT Guarded Control; none; point",
            self.spec("UAT Guarded Control", expected["selected"], 11), profiles=(guarded,), contains=(BEFORE,))
        control = self.approve(draft)
        assert all(row["identity"] != guard["identity"] or row["profile"] != guarded
                   for row in self.state["lunar_generic_occurrence"].values())
        return {"guarded_profile": guarded, "repeated_profile": repeated, "skipped_profile": krishna, "control": control}

    def conflict_override(self):
        # The partner is civil. A lunar keyword in its title routes the duration request to clarification.
        # The partner shares the earliest future paired occurrence (Krishna, spec.start), the only overlapped start.
        day = min(map(date.fromisoformat, fixture.MATERIALIZED_SHUKLA + fixture.MATERIALIZED_KRISHNA))
        partner_spec = Schedule("UAT Overlap Partner", self.local_start(14, 30, day), duration=15)
        partner = self.draft(f"Schedule {partner_spec.title} on {day.isoformat()} at 14:30 for 15 minutes; none",
                             partner_spec, substep="lunar-override-partner-preview")
        prior = self.approve(partner, substep="lunar-override-partner-confirm")
        spec = self.pair_spec(14, True)
        heads = self.journal_heads()
        request, origin, reply = self.exchange(("sendMessage",), text="automatic future occurrences")
        rows = self.delta({"proposal": 1, "ui_call": 1, "proposal_preference": 1, "lunar_generic_rule": 1,
                          "lunar_rule_member": 2, "override_offer": 1, "override_pair": 1, "override_disclosure_delivery": 1},
                          substep="lunar-override-disclosure")
        (pending,) = rows["proposal"]
        self.check_draft(pending, request, spec)
        _fields(rows["proposal_preference"][0], proposal=pending["id"], epoch=self.h.epoch, revision=0)
        ticket = self.receipt(rows, origin, "sendMessage", proposal=pending["id"])
        draft = Preview(pending["id"], request, origin, ticket, spec)
        _fields(rows["lunar_generic_rule"][0], rule=draft.rule, profile=self.shukla, automatic=True)
        assert {m["profile"] for m in rows["lunar_rule_member"]} == {self.shukla, self.krishna}
        (offer,) = rows["override_offer"]
        (pair,) = rows["override_pair"]
        _fields(offer, proposal=draft.rule, state="offered", pair_count=1, preview_call=ticket)
        _fields(pair, offer=offer["id"], new_rule=draft.rule, partner_rule=partner.rule,
                partner_occurrence=prior["occurrences"][0], new_occurrence=None)
        (delivery,) = rows["override_disclosure_delivery"]
        _fields(delivery, offer=offer["id"], version=3)
        _fields(delivery["state"], page_message_ids={"1": origin},
                page_digests={"1": sha256(reply["text"].encode()).hexdigest()})
        assert partner_spec.title in reply["text"] and self.journal_heads() == heads
        callback = f"approve|{offer['id']}|1"
        assert callback in controls(reply)
        _, _, result = self.exchange(("editMessageText",), data=callback, origin=origin)
        after = self.snapshot()
        op = after["override_offer"][offer["id"]]["operation"]
        occurrence = after["override_pair"][(offer["id"], 1)]["new_occurrence"]
        rows = self.delta({"ui_call": 1, **JOURNAL_ROWS, **self.projection_size(draft)}, {
            "proposal": {draft.rule: {"state": "active"}},
            "override_offer": {offer["id"]: {"state": "consumed", "operation": op,
                "consumed_xid": after["override_offer"][offer["id"]]["consumed_xid"]}},
            "override_pair": {(offer["id"], 1): {"new_occurrence": occurrence, "new_generation": 1}},
        }, substep="lunar-override-confirm")
        self.receipt(rows, origin, "editMessageText", proposal=draft.rule)
        assert result["text"].endswith("Saved at the same time as the overlapping dates you reviewed.") and not controls(result)
        (intent,) = rows["journal_intent"]
        (marker,) = rows["journal_operation"]
        delivery = after["override_disclosure_delivery"][offer["id"]]["state"]
        assert delivery["page_message_ids"] == {"1": origin}
        review_ticket = after["override_offer"][offer["id"]]["preview_call"]
        binding = {"object": {"proposal_id": draft.rule, "decision": "accept", "revision": 1},
                   "evidence": {"request_id": draft.request, "receipt_sha256": sha256(
                       f"override-v2:{review_ticket}:{self.h.owner}:{origin}:{offer['id']}:{offer['digest']}".encode()
                       ).hexdigest()}}
        _fields(intent, operation=op, event="approval_consumption", epoch=self.h.epoch)
        _fields(marker, operation=op, outcome="active")
        assert json.loads(intent["binding_text"]) == binding
        original, final = self.h.journal.operation(op)
        _fields(original, **binding)
        _fields(final, phase="commit")
        assert self.journal_heads()[0]["sequence"] == heads[0]["sequence"]+2
        proof = self.check_materialization(rows, draft, offer=offer["id"], overlapping=draft.spec.start)
        (overridden,) = [row for row in rows["occurrence"] if row["override_offer"] == offer["id"]]
        assert occurrence == overridden["id"]
        heads = self.journal_heads()
        self.exchange((), data=callback, origin=origin)
        self.delta({}, substep="lunar-override-replay")
        assert self.journal_heads() == heads
        return proof | {"override": offer["id"], "operation": op, "disclosure_message": origin}

    def lifecycle(self):
        draft = self.paired
        assert "Cancel the existing lunar rule" in self.text(f"/modify {draft.rule}")
        origin, token = self.rule_control(draft.rule, "cancel")
        self.exchange((), data=token, origin=origin, at=self.now+timedelta(seconds=901))
        self.delta({}, substep="expired-lunar-rule-action")
        cancel = self.draft(f"/cancel {draft.rule}", draft.spec, target_rule=draft, action="cancel")
        removal = self.approve(cancel, previous=draft, previous_proof=self.paired_proof, outcome="removed")
        replacement = self.pair_draft(12, True)
        assert replacement.rule != draft.rule
        proof = self.approve(replacement)
        pause = self.transition(replacement, proof, "pause", 1)
        # The installed transition contract fences lunar resume.
        assert "no paused civil" in self.text("/paused").lower()
        assert self.h.review.conn.execute("SELECT * FROM beta.preview_rule_transition(%s,%s,%s,'resume')",
            (self.h.owner,self.h.bot,replacement.rule)).fetchone() == (
                "refused","lunar_resume_fenced",None,None,None,None)
        self.delta({}, substep="lunar-resume-refused")
        return {"cancelled": removal, "replacement": proof, "pause": pause, "resume_fenced": True}

    def ambiguity(self):
        second = self.publication("negative/overlap")
        self.reject_monthly("Shukla ")
        self.reject_monthly()
        return {"overlapping_profiles": [self.shukla, second]}

    def withdrew_member(self):
        krishna = self.publication("incident/amanta-26")
        spec = self.pair_spec(16, True, "Amanta")
        draft = self.calendar_draft("automatic future occurrences", spec, profiles=(self.amanta, krishna),
                                    contains=("Shukla: 19 Jan 2027", "Krishna: 03 Jan 2027", BEFORE))
        reason = sha256(b"disposable lunar functional withdrawal").hexdigest()
        assert self.publisher.withdraw(krishna, reason) is True
        rows = self.delta({"lunar_profile_withdrawal": 1, **JOURNAL_ROWS}, substep="withdraw-one-pair-member")
        _fields(rows["lunar_profile_withdrawal"][0], profile=krishna)
        (intent,) = rows["journal_intent"]
        _fields(intent, event="profile_withdrawal", epoch=self.h.epoch)
        _fields(rows["journal_operation"][0], operation=intent["operation"], outcome="withdrawn")
        origin, final = self.h.journal.operation(intent["operation"])
        _fields(origin, object={"profile_sha256": krishna}, evidence={"reason_sha256": reason})
        _fields(final, phase="commit")
        seq = self.journal_heads()[0]["sequence"]
        _, _, reply = self.exchange(("editMessageText",), data=f"confirm/{draft.rule}", origin=draft.origin)
        rows = self.delta({"ui_call": 1, **JOURNAL_ROWS}, {"proposal": {draft.rule: {"state": "expired"}}},
                          substep="withdrawn-pair-refused-atomically")
        ticket = self.receipt(rows, draft.origin, "editMessageText", proposal=draft.rule)
        self.journal(rows, draft.rule, draft.origin, draft.ticket, draft.request, "expired", seq+2)
        assert reply["text"].startswith("Preview expired") and not controls(reply)
        return {"proposal": draft.rule, "withdrawn_profile": krishna, "edit_receipt": ticket}


CASES = {
    "LUN-BIND": None,
    "LUN-NO-PUBLICATION": LunarFunctional.no_publication,
    "LUN-HISTORICAL-ANNUAL": LunarFunctional.historical_annual,
    "LUN-COVERAGE-GAP": LunarFunctional.coverage_gap,
    "LUN-PAN15-SINGLE": LunarFunctional.singles,
    "LUN-PAN15-PAIR": LunarFunctional.pair,
    "LUN-ANNUAL-BASIS": LunarFunctional.annual_basis,
    "LUN-ADHIKA-BOUND": LunarFunctional.adhika_bound,
    "LUN-WITHHELD": LunarFunctional.withheld,
    "LUN-CONFLICT-OVERRIDE": LunarFunctional.conflict_override,
    "LUN-LIFECYCLE": LunarFunctional.lifecycle,
    "LUN-AMBIGUOUS": LunarFunctional.ambiguity,
    "LUN-WITHDRAWN-PAIR": LunarFunctional.withdrew_member,
}

SQL_SUBSTEPS = frozenset({
    "lunar-read-or-clarify", "lunar-exact-grant", "lunar-qualified-publication", "lunar-preview",
    "create-confirm", "lunar-wrong-origin", "lunar-wrong-origin-confirm", "lunar-foreign-confirm", "lunar-pair-replay",
    "lunar-override-partner-preview", "lunar-override-partner-confirm", "lunar-override-disclosure",
    "lunar-override-confirm", "lunar-override-replay", "rules-page-1", "rules-page-2",
    "expired-lunar-rule-action", "cancel-preview", "cancel-confirm", "pause-preview", "pause-confirm",
    "lunar-resume-refused", "withdraw-one-pair-member", "withdrawn-pair-refused-atomically",
})


def _valid_counts(counts):
    return (isinstance(counts, dict) and counts.keys() == {"insert", "update", "delete"}
            and all(type(value) is int and value >= 0 for value in counts.values()))


def _validate_sql_diagnostic(row):
    diagnostic = row["diagnostic"]
    evidence = diagnostic.get("sql_delta")
    target.refuse(row["outcome"] != "fail" or diagnostic.get("exception") != "SqlDeltaMismatch"
                  or diagnostic.get("stage") != row["id"] or not isinstance(evidence, dict)
                  or evidence.keys() != {"case", "substep", "kind", "table", "expected", "observed"}
                  or evidence["case"] != row["id"] or not isinstance(evidence["substep"], str)
                  or evidence["substep"] not in SQL_SUBSTEPS, "invalid lunar SQL delta binding")
    kind, table, expected, observed = (evidence[key] for key in ("kind", "table", "expected", "observed"))
    if kind in ("insert-count", "existing-rows"):
        target.refuse(not isinstance(table, str) or table not in LunarFunctional.tables
                      or not _valid_counts(expected) or not _valid_counts(observed)
                      or (expected["insert"] != observed["insert"]) != (kind == "insert-count"),
                      "invalid keyed lunar SQL delta")
    elif kind == "table-inventory":
        target.refuse(any(value is not None for value in (table, expected, observed)),
                      "invalid lunar SQL inventory delta")
    elif kind == "unlisted-fingerprint":
        target.refuse(table is not None or observed is not None or not _valid_counts(expected)
                      or any(expected.values()), "invalid lunar SQL fingerprint delta")
    else:
        raise target.TargetRefused("unknown lunar SQL delta classification")


def validate_report(raw, nonce, system_identifier, plan):
    try:
        report = json.loads(raw)
    except (TypeError, ValueError) as error:
        raise target.TargetRefused("child emitted no structured lunar evidence") from error
    target.refuse(not isinstance(report, dict) or report.get("profile") != PROFILE or report.get("nonce") != nonce
                  or report.get("system_identifier") != system_identifier or report.get("evidence") != "real-persistence"
                  or report.get("fixture_index_sha256") != plan["fixture_index_sha256"],
                  "lunar functional report binding differs")
    rows = report.get("results")
    target.refuse(not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows)
                  or [row.get("id") for row in rows] != list(CASES),
                  "lunar mandatory evidence incomplete")
    stopped = False
    for row in rows:
        outcome = row.get("outcome")
        if stopped:
            target.refuse(outcome != "not-run" or "proof" in row or "diagnostic" in row,
                          "invalid post-failure lunar result")
        elif outcome == "pass":
            target.refuse(not isinstance(row.get("proof"), dict) or not row["proof"] or "diagnostic" in row,
                          "invalid lunar pass evidence")
        else:
            diagnostic = row.get("diagnostic")
            target.refuse(outcome not in ("fail", "blocked") or not isinstance(diagnostic, dict) or not diagnostic
                          or "proof" in row, "lunar failure unaccounted")
            if diagnostic.get("exception") == "SqlDeltaMismatch" or "sql_delta" in diagnostic:
                _validate_sql_diagnostic(row)
            stopped = True
    target.refuse(report.get("child_cleanup") not in ("closed", "failed", "not-opened"),
                  "lunar child cleanup missing")
    return report


def complete(report):
    return report["child_cleanup"] == "closed" and all(row["outcome"] == "pass" for row in report["results"])


def run(args):
    results = [{"id": case, "outcome": "not-run"} for case in CASES]
    report = {"profile": PROFILE, "nonce": args.nonce, "system_identifier": args.expect_system_identifier,
              "fixture_index_sha256": args.fixture_index_sha256, "evidence": "real-persistence",
              "results": results, "child_cleanup": "not-opened"}
    harness, row = None, results[0]
    try:
        manifest = fixture.load_manifest(REPO)
        assert manifest["mode"] == PROFILE and [(r["id"], r["expect"]) for r in manifest["cases"]] == [
            (case, "pass") for case in CASES]
        raw, index, files = fixture.load(REPO, manifest)
        if fixture.digest(raw) != args.fixture_index_sha256 or version("psycopg") != "3.2.13":
            raise lifecycle.HarnessBlocked("native lunar input or driver pin mismatch")
        harness = pgharness.PgHarness(SOCKET, args.owner_id, args.bot_id, args.expect_database, args.expect_system_identifier)
        harness.bind()
        suite = LunarFunctional(harness, index, files)
        row.update(outcome="pass", proof={"epoch": harness.epoch, "ist_date": suite.today.isoformat()})
        for row, case in zip(results[1:], list(CASES.values())[1:], strict=True):
            suite.same_database_day()
            row.update(outcome="pass", proof=case(suite))
    except Exception as exc:
        diagnostic = _binding_diagnostic(row["id"], exc)
        if isinstance(exc, oracle.SqlDeltaMismatch):
            diagnostic.update(exception="SqlDeltaMismatch", sql_delta={"case": row["id"], **exc.evidence})
        row.update(outcome="blocked" if isinstance(exc, lifecycle.HarnessBlocked) else "fail",
                   diagnostic=diagnostic)
    finally:
        if harness is not None:
            try:
                harness.close()
                report["child_cleanup"] = "closed"
            except Exception:
                report["child_cleanup"] = "failed"
    return report


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=(PROFILE,))
    parser.add_argument("--nonce", required=True)
    parser.add_argument("--expect-database", choices=(target.DB_NAME,), required=True)
    parser.add_argument("--expect-system-identifier", required=True)
    parser.add_argument("--owner-id", type=int, choices=(target.SYNTHETIC_OWNER,), required=True)
    parser.add_argument("--bot-id", type=int, choices=(target.SYNTHETIC_BOT,), required=True)
    parser.add_argument("--fixture-index-sha256", required=True)
    args = parser.parse_args(argv)
    if not target.NONCE.fullmatch(args.nonce) or not re.fullmatch(r"[0-9]{10,24}", args.expect_system_identifier):
        parser.error("synthetic cluster binding invalid")
    report = run(args)
    print(json.dumps(report, sort_keys=True))
    return 0 if complete(report) else 1


if __name__ == "__main__":
    raise SystemExit(main())
