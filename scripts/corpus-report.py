#!/usr/bin/env python3
"""Run the language corpus through today's real message handler, with no database, network or model.

  scripts/corpus-report.py            counts per category, language and origin
  scripts/corpus-report.py --show wrong|unsafe|asks|all [--only ID-PREFIX]
  scripts/corpus-report.py --update   save today's verdicts as the baseline
  scripts/corpus-report.py --unseen   the unseen sentences: totals and percentages only
  scripts/corpus-report.py --unseen --show-unseen --show asks   their text too. Not for the author of the parser

  scripts/corpus-report.py --learning [--show failing|VERDICT|all] [--only ID-PREFIX] [--update] [--show-unseen]
                                      the learning conversations instead (scripts/learning_corpus.py)

A case may name saved schedules of its file ("saved"), another clock ("now") and learning ("learning", always on for study cases).
When several items are expected and the reply lists them, the runner presses the button of each item.

right  = what the owner meant (including the right question, or a clear refusal)
asks   = nothing was drafted, but the bot asked something else or did not understand
wrong  = a draft or answer that differs from what the owner meant
unsafe = a draft where the owner wanted none
A draft is only a preview: nothing is saved without the owner's Confirm button."""
import argparse
from collections import Counter
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import re
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [p for p in (str(ROOT),) if p not in sys.path]

CORPUS = ROOT / "tests/corpus/language.json"
UNSEEN = ROOT / "tests/corpus/unseen.json"
BASELINE = ROOT / "tests/corpus/language-baseline.json"
REVIEWS = {n: (ROOT / f"tests/corpus/{name}.json", ROOT / f"tests/corpus/{name}-baseline.json") for n, name in ((1, "review"), (2, "review-2"))}
NOW = datetime(2026, 12, 11, 6, tzinfo=timezone.utc)      # Friday 11 December 2026, 11:30 IST; "+1d" is relative to it
IST = ZoneInfo("Asia/Kolkata")
DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
VERDICTS = ("right", "asks", "wrong", "unsafe")
DRAFTS = ("civil_", "lunar_", "settings_change")
CHANGES = ("modify", "cancel", "pause", "resume", "modify_occurrence", "cancel_occurrence")
# Work package: its categories, and how many of its M4 cases must be right (docs/engineering/M4-ASSIGNMENTS.md).
PACKAGES = {
    "WP1": (("negation", "quoted", "confirm", "out-of-scope"), 43),
    "WP2": (("create", "datetime", "reminder", "read", "settings", "panchang", "lunar"), 146),
    "WP3": (("incomplete", "followup", "edit-draft"), 62),
    "WP4": (("manage", "question", "hypothetical"), 41),
    "WP5": (("several", "study"), 16),
    "WP7": (("festival",), 20),
}
SETTINGS = {"lunar_convention": "purnimanta", "intercalation": "ordinary"}
# Replies that only say "I did not understand".
GENERIC = re.compile(r"^I couldn’t read the day and time\. For example|^Please give an activity, date and time, or ask|"
                     r"^Please clarify the requested action|^Send a short recurring|^Nothing was drafted\. Send one complete request|"
                     r"^Give an interval and time|^Give one Delhi (?:calendar )?date|^Please send one short request|^I didn’t understand that")
# What a question or refusal must be about to count as the right one.
ABOUT = {
    "time": r"what time|start time|local time|a time such|HH:MM|morning or (?:the )?evening|\bAM\b|valid time|one time",
    "date": r"have that date|the last date|Name the days|By when\?|which (?:full )?(?:day|date)|what (?:day|date)|a date|the date|valid Gregorian|future date|kal mean|Parso|one date",
    "kal": r"\bkal\b|parso",
    "activity": r"what activity|which activity|activity title|the activity|activity name|call it",
    "duration": r"duration|24 hours|elapsed|\blength\b|how long",
    "offsets": r"reminder offsets|Advance reminders|nine distinct|reminder time|remind you",
    "past": r"future|already passed|past|day is over",
    "approval": r"first date.*automatic", "month": r"lunar month", "paksha": r"paksha", "tithi": r"tithi",
    "frequency": r"every month or every year|how often", "which": r"which (?:one|rule|appointment)|choose the (?:rule|schedule)|open /rules",
    "place": r"location|timezone|Delhi", "scope": r"can(?:’|')?t help|outside|unavailable|not supported",
    "festival": r"tradition|festival|observance|\bno (?:\w+ )?dates?\b", "button": r"button|Confirm", "one": r"one (?:action|activity|request|answer|goal)",
    "context": r"first ask|ask for (?:one|the)|/panchang", "nothing": r"preview above is unchanged|nothing to change|did not understand that answer|if you want to|nothing was (?:changed|drafted)|state explicitly",
    "bimonthly": r"bimonthly", "setting": r"/settings|setting", "text": r"as text", "interval": r"interval|recurrence", "learn": r"learning goal|\blearn\b",
}
# Answers that are only words. A reply that says it did not understand never counts.
ANSWERS = {
    "help": r"^Schedule in IST\.|\b(?:say|send|write|try|for example)\b.*\bSchedule\b", "gregorian_date": r"^\w+day, \d\d \w+ \d{4} · IST",
    "settings": r"^Settings\nUsual", "observance": r"reviewed observance dates",
    "aborted": r"^Cancelled the unfinished|\b(?:dropped|withdrawn|cancelled)\b|nothing (?:was|is) (?:saved|scheduled)",
    "availability": r"\bfree\b|\bbusy\b|\bbooked\b|nothing (?:is )?(?:planned|scheduled)|clash|overlap",
    "conflicts": r"clash|overlap|on hold", "agenda_search": None, "explain": None,      # these need "says"
}


def resolve(value, today):
    """A copy with every "+2d" as its date."""
    if isinstance(value, dict):
        return {k: resolve(v, today) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve(v, today) for v in value]
    if isinstance(value, str) and re.fullmatch(r"[+-]\d+d", value):
        return (today + timedelta(days=int(value[:-1]))).isoformat()
    return value


class Rule:
    """One invented saved schedule: title, repeat (once, daily or weekly), time, and optionally day, weekdays, minutes, offsets, paused.
    "gregorian": stored as an extended rule."""

    def __init__(self, name, spec, now):
        self.id, self.title, self.repeat = uuid5(NAMESPACE_URL, "corpus/" + name), spec["title"], spec["repeat"]
        self.clock = datetime.strptime(spec["time"], "%H:%M").time()
        self.minutes, self.offsets, self.paused = spec.get("minutes"), list(spec.get("offsets", ())), spec.get("paused", False)
        self.weekdays = [DAYS.index(d) for d in spec.get("weekdays", ())]
        self.day = date.fromisoformat(spec["day"]) if self.repeat == "once" else None
        self.gregorian = spec.get("gregorian", False) or len(self.weekdays) > 1
        self.next = next((start for start in self.starts(now.astimezone(IST).date(), 400) if start > now), None)

    def starts(self, first, days):
        for day in (first + timedelta(days=n) for n in range(days)):
            if self.day == day or self.repeat == "daily" or day.weekday() in self.weekdays:
                yield datetime.combine(day, self.clock, IST)

    def row(self, total):
        start = self.next.date()
        return (self.id, 1, self.title, "gregorian" if self.gregorian else self.repeat, start, self.clock, self.offsets, self.next, self.minutes, total)

    def spec(self):
        from dincharya.gregorian import GregorianRecurrence
        return GregorianRecurrence(self.next.date(), "week" if self.weekdays else "day", weekdays=tuple(self.weekdays)).as_payload() if self.gregorian else None


class World:
    """The real LiveReview.message; database, calendar and drafting calls are recorded instead of made."""

    def __init__(self, saved=None, goals=None, now=NOW):
        """`saved`: name -> saved schedule. `goals`: title -> topics; learning is on when it is given."""
        from dincharya.daily_live import LiveReview
        from dincharya.telegram_ui import Choices
        self.now, self.today = now, now.astimezone(IST).date()
        self.rules = [Rule(name, resolve(spec, self.today), now) for name, spec in (saved or {}).items()]
        self.settings, self.goals = dict(SETTINGS), goals
        self.revisions = {}                     # topic -> (box, due)
        self.references, self.reports, self.saved_study = {}, [], None      # topic -> [(kind, title, locator)], earlier reports, the last study draft
        r = self.review = object.__new__(LiveReview)
        r.__dict__.update(daily=True, calendar=None, gregorian_recurrence=True, conflict_router=None, study=None, owner=101, bot=102,
                          context=None, pending_intent=None, pending_lunar_natural=None, rule_edit=None, rule_actions={}, choices=Choices(),
                          journal_application=Mock(), conn=MagicMock(), decision_reminders=False, daily_notices=True)
        r.conn.execute.side_effect = self.sql
        r.reply = lambda request, text, rows=None: self.replies.append(text) or self.show(text, rows) and text
        r.emit = self.emit
        r.record = lambda method, body: {"ok": True, "result": True}
        r.callback = lambda q: "Already cancelled."       # withdrawing an earlier preview
        r.reserve_preview = self.civil
        r.lookup = r.calendar_request = self.calendar
        r.matching_lunar_draft = lambda request, match, *rest: self.lunar(match, *rest) or (1, "row")
        r.lunar_pair_draft = self.lunar_pair
        r.generic_lunar_reply = lambda *args, **kwargs: "preview"
        r.lunar_preview = r.monthly_dashami_preview = self.lunar_event
        r.generic_lunar_preview = lambda request, text: self.did.append({"kind": "lunar_monthly"}) or "preview"
        r.rules_command = r.paused_rule_page = lambda *args: self.did.append({"kind": "rules"}) or "rules"
        overlaps = r.overlaps
        r.overlaps = lambda *args: self.unrecorded(overlaps, *args) if self.rules else []
        if self.rules:
            r.conflict_router = SimpleNamespace(present_transition=self.transition, present_held_review=lambda: None)
        if goals is not None:
            self.settings["enabled_domains"] = ["adhyayan"]
            r.study = self.study(r)
        self.sent = 0

    def study(self, review):
        from dincharya.adhyayan.gateway import Study
        did = self.did_later

        class Recorded(Study):
            """The real learning gateway. What it understood is recorded once it has answered without a complaint."""
            def goal(self, request, learning, now):
                return did(super().goal(request, learning, now), kind="study_goal", title=learning.fields["title"],
                           target_date=learning.fields["target_date"] and learning.fields["target_date"].isoformat())

            def report(self, request, learning, now):
                return did(super().report(request, learning, now), kind="study_report", day=learning.fields.get("day") and learning.fields["day"].isoformat(), **{k: learning.fields[k] for k in ("topic", "minutes")})

            def review_command(self, request, f, now):
                return did(super().review_command(request, f, now), kind="study_review")

        return Recorded(review)

    def did_later(self, answer, **what):
        self.did.append(what)
        return answer

    def unrecorded(self, call, *args):
        """Reads made on the way to a draft are not answers."""
        before = list(self.did)
        try:
            return call(*args)
        finally:
            self.did[:] = before

    def show(self, text, rows):
        self.shown.append(text)
        self.message_id = 1000 + len(self.shown) + 100 * self.sent
        self.buttons = [(self.message_id, label, data) for row in rows or () for label, data in row]
        return self.message_id

    def emit(self, ticket, method, body):
        rows = (body.get("reply_markup") or {}).get("inline_keyboard", ())
        return self.show(body.get("text", ""), [[(b["text"], b["callback_data"]) for b in row] for row in rows])

    def say(self, text):
        return self.turn(lambda request, now, person, chat: self.review.message(
            {"update_id": request, "message": self.sent_message(text, now, person, chat)}, self.sent_message(text, now, person, chat), now))

    @staticmethod
    def sent_message(text, now, person, chat):
        return {"text": text, "date": int(now.timestamp()), "chat": chat, "from": person}

    def press(self, message_id, data):
        """Press one button of an earlier reply, through the real button handler."""
        return self.turn(lambda request, now, person, chat: self.review.callback_update(request, {
            "id": str(request), "from": person, "data": data,
            "message": {"message_id": message_id, "chat": chat, "from": {"id": 102, "is_bot": True}}}, now))

    def turn(self, call):
        self.did, self.replies, self.shown, self.buttons = [], [], [], []
        self.sent += 1
        now = self.now + timedelta(seconds=20 * self.sent)
        result = {"error": None}
        try:
            call(self.sent, now, {"id": 101, "is_bot": False}, {"type": "private", "id": 101})
        except Exception as exc:                          # the live loop would stop here
            result["error"] = f"{type(exc).__name__}: {str(exc)[:100]}"
        if any("I could not read that message" in shown for shown in self.shown):         # a crash that the live bot survives
            result["error"] = "reading failed"
        pending = self.review.pending_lunar_natural
        result.update(did=self.reads(), reply=self.replies[-1] if self.replies else "", shown="\n".join(self.shown),
                      buttons=self.buttons, pending=lunar_fields(pending[1]) if pending else {})
        return result

    def reads(self):
        """What was done, with an agenda that was read day by day as one read."""
        out = []
        for d in self.did:
            last = out[-1] if out else None
            if "last" in d and last and "last" in last and date.fromisoformat(d["date"]) == date.fromisoformat(last["last"]) + timedelta(days=1):
                last.update(kind="agenda_upcoming", last=d["last"])
            else:
                out.append(dict(d))
        return out

    def rule(self, key, **wanted):
        return next((r for r in self.rules if str(r.id) == str(key) and all(getattr(r, k) == v for k, v in wanted.items())), None)

    def change(self, kind, rule, **more):
        self.did.append({"kind": kind, "target": rule.title, "date": rule.next.date().isoformat(), "time": f"{rule.clock:%H:%M}",
                         "weekdays": [DAYS[n] for n in rule.weekdays], "duration": rule.minutes, "offsets": rule.offsets, **more})
        return "proposal", "ticket", rule.title

    def replace(self, rule, title, day, clock, offsets, duration, weekdays):
        shift = (datetime.combine(day, clock, IST) - rule.next).total_seconds() / 60 if rule.repeat == "once" else (
            clock.hour * 60 + clock.minute - rule.clock.hour * 60 - rule.clock.minute)
        return self.change("modify", rule, title=title, date=day.isoformat(), time=f"{clock:%H:%M}", weekdays=weekdays, duration=duration,
                           offsets=sorted(offsets), shift=int(shift))

    def transition(self, key, action, token, **kwargs):
        rule = self.rule(key, paused=action == "resume")
        return rule and self.change(action, rule)

    def agenda(self, first, last, elapsed):
        rows = [(rule.title, start, start + timedelta(minutes=rule.minutes) if rule.minutes else None, rule.minutes)
                for rule in self.rules if not rule.paused for start in rule.starts(first, (last - first).days + 1)]
        return sorted((row for row in rows if elapsed or (row[2] or row[1]) > self.now), key=lambda row: (row[1], row[0]))[:16]

    def sql(self, statement, args=()):
        row, rows, today = None, [], self.today
        if "ui_agenda" in statement:
            first, last = args[2:4]
            if args[4] and (first != last or first != today):
                raise ValueError("invalid agenda window")               # as beta.ui_agenda_v2 does
            self.did.append({"kind": "agenda_upcoming" if last > first else "agenda_today" if first == today else
                             "agenda_tomorrow" if first == today + timedelta(days=1) else "agenda_day", "date": first.isoformat(), "last": last.isoformat()})
            rows = self.agenda(first, last, args[4])
        elif "beta.yesterday" in statement:
            first, row = today - timedelta(days=1), (True,)              # the installed check, then the read
            if args:
                self.did.append({"kind": "agenda_day", "date": first.isoformat(), "last": first.isoformat()})
                rows = [(title, start, ["sent"]) for title, start, _, _ in self.agenda(first, first, True)]
        elif "ui_availability" in statement:
            first, last = (value.astimezone(IST) for value in args[2:4])
            self.did.append({"kind": "availability", "date": first.date().isoformat(), "last": last.date().isoformat()})
            rows = [(start, end, end is None) for _, start, end, _ in self.agenda(first.date(), last.date(), True) if start < last and (end or start) >= first]
        elif "ui_status" in statement or "ui_projection_conflicts" in statement:
            row = (0,)
            if "ui_status" in statement:
                row, self.did = (0, 0, 0), [{"kind": "status"}]
        elif "rule_page" in statement or "paused" in statement:
            page = args[2]
            if "paused" in statement:
                rows = [(r.id, 1, r.title) for r in self.rules if r.paused]
            else:
                rows = [r.row(sum(not r.paused for r in self.rules)) for r in self.rules if not r.paused]
            rows = rows[6 * (page - 1):6 * page]
        elif "ui_gregorian_spec" in statement:
            row = ((rule := self.rule(args[2])) and rule.spec(),)
        elif "ui_gregorian_occurrence_draft" in statement:
            rule, day, clock, *new = self.rule(args[3], paused=False), *args[4:8]
            if rule and rule.repeat != "once" and any(start == datetime.combine(day, clock, IST) for start in rule.starts(day, 1)):
                kind = "cancel_occurrence" if new[0] is None else "modify_occurrence"
                moved = {} if new[0] is None else {"time": f"{new[1]:%H:%M}", "to": new[0].isoformat()}
                row = (*self.change(kind, rule, date=day.isoformat(), **moved), 1, 1, None)
        elif "ui_gregorian_replace" in statement:
            if rule := self.rule(args[3], paused=False):
                title, day, clock, offsets, duration, spec = args[5:11]
                row = self.replace(rule, title, day, clock, offsets, duration, [DAYS[n] for n in json.loads(spec).get("weekdays") or ()])
        elif "ui_change_" in statement:
            op, title, frequency, day, clock, offsets, *duration = args[4:] if "ui_change_draft" in statement else args[5:]
            if rule := self.rule(args[3], paused=False):
                row = self.change("cancel", rule) if op == "cancel" else self.replace(
                    rule, title, day, clock, offsets, duration[0] if duration else None, [DAYS[day.weekday()]] if frequency == "weekly" else [])
        elif "ui_preferences" in statement:
            row = ("corpus", 1, dict(self.settings))
        elif "ui_draft_preference" in statement:
            self.did.append({"kind": "settings_change", "settings": json.loads(args[4])})
            row = ("token", 1)
        elif "ui_bind_preferences" in statement:
            row = (None,)
        elif "single_date_changes" in statement:
            row = (False,)
        elif "ui_is_lunar" in statement:
            row = (False,)
        elif "ui_reply" in statement or "ui_finish" in statement:
            row = ("ticket",)
        elif "ui_move_reminders" in statement:
            rows = []                                # nothing is too late
        elif "ui_lunar_dates" in statement:
            ordinals = args[2]
            self.did.append({"kind": "lunar_search", "tithi": (ordinals[0] - 1) % 15 + 1,
                             "paksha": "both" if len(ordinals) > 1 else "shukla" if ordinals[0] <= 15 else "krishna"})
            rows = [row for ordinal in ordinals for row in reviewed_lunar(ordinal)]
        elif "adhyayan.load" in statement:
            row = ([{"id": str(uuid5(NAMESPACE_URL, title)), "title": title, "state": "active", "version": 1, "skill_level": "unspecified",
                     "target_date": "2027-06-30", "weekly_minutes": None, "minutes": 0, "plan": None,
                     "resources": [{"topic": str(uuid5(NAMESPACE_URL, title + "/" + t)), "kind": kind, "title": name, "locator": locator}
                                   for t in topics for kind, name, locator in self.references.get(t, ())],
                     "topics": [{"id": str(uuid5(NAMESPACE_URL, title + "/" + t)), "title": t, "position": n, "state": "pending", "box": self.revisions.get(t, (None, None))[0],
                                 "due": self.revisions.get(t, (None, None))[1], "score": None} for n, t in enumerate(topics, 1)]} for title, topics in self.goals.items()],)
        elif "adhyayan.history" in statement:
            row = (list(self.reports),)
        elif "adhyayan.draft" in statement:
            self.saved_study = (args[3], json.loads(args[6]))
            row = ("token", "ticket")
        else:
            raise AssertionError("Unexpected statement: " + statement[:60])
        return Mock(fetchone=lambda: row, fetchall=lambda: rows)

    def calendar(self, query, detailed):
        from dincharya.historical_intent import historical_text
        asked = historical_text(query)                    # the real service reads the question with the same function
        clock = asked.clock and f"{asked.clock:%H:%M}"
        self.did.append({"kind": "panchang", "date": asked.day.isoformat(), "time": clock})
        basis = {name: {"month": "chaitra", "tithi": 12, "paksha": "shukla", "convention": name, "intercalation": "ordinary",
                        "birth_basis": "instant" if clock else "sunrise"} for name in ("amanta", "purnimanta")}
        text = f"{asked.day:%a}, {asked.day.day} {asked.day:%b %Y} · New Delhi (IST)\nSunrise: 7:04 AM · Sunset: 5:25 PM\nTithi at sunrise: Shukla Tritiya"
        return {"text": text, "context": {"day": asked.day.isoformat(), "clock": clock, "basis": basis}}

    def civil(self, u, title, frequency, day, clock, offsets):
        if "change_target" in u:                          # a replacement: the real method, whose database call is recorded
            return type(self.review).reserve_preview(self.review, u, title, frequency, day, clock, offsets)
        found = {"kind": "civil_" + frequency, "title": title, "date": day.isoformat(), "time": f"{clock:%H:%M}",
                 "duration": u.get("duration_minutes"), "offsets": sorted(offsets), "weekdays": [], "interval": 1}
        if frequency == "weekly":
            found["weekdays"] = [DAYS[day.weekday()]]
        elif frequency == "gregorian":
            rule = u["gregorian"]
            unit, every, weekdays = rule["unit"], rule["interval"], [DAYS[n] for n in rule.get("weekdays") or ()]
            found.update(kind="civil_" + {"day": "daily", "week": "weekly", "month": "monthly", "year": "yearly"}[unit], interval=every,
                         weekdays=weekdays, month_days=list(rule.get("month_days") or ()), until=rule.get("until"), count=rule.get("count"),
                         ordinals=[[n, DAYS[d]] for n, d in rule.get("ordinal_weekdays") or ()])
            if unit == "week" and not weekdays:
                found["weekdays"] = [DAYS[day.weekday()]]
        if "study_goal" in u:
            found["kind"], found["title"] = "study_plan", next(g for g in self.goals if str(uuid5(NAMESPACE_URL, g)) == u["study_goal"])
        self.did.append(found)
        return "proposal", "ticket", title

    def lunar(self, match, policy, clock, title, duration, offsets, snapshot):
        frequency, ordinal, month = match[:3]
        self.did.append({"kind": "lunar_" + frequency, "title": title, "tithi": (ordinal - 1) % 15 + 1, "month": month,
                         "paksha": "shukla" if ordinal <= 15 else "krishna", "time": f"{clock:%H:%M}", "duration": duration,
                         "offsets": sorted(offsets)})

    def lunar_pair(self, request, intent, snapshot, convention, kind, repeated, clock, duration, offsets, now):
        self.did.append({**lunar_fields(intent), "duration": duration, "offsets": sorted(offsets)})
        return "preview"

    def lunar_event(self, u, intent, now):
        kind = "lunar_monthly" if intent.get("monthly") else "lunar_annual" if intent["annual"] else "lunar_this_year"
        self.did.append({"kind": kind, "title": intent["title"], "time": str(intent["clock"])[:5], "offsets": sorted(intent["offsets"])})
        return "preview"


def reviewed_lunar(ordinal):
    """The rows of beta.ui_lunar_dates for one Tithi, from the reviewed files: December 2026 to 15 March 2027, and for some Tithis all of 2027."""
    first = json.loads((ROOT / "docs/evidence/lunar-functional/inventory-comparison.json").read_text())["expected_incident_rows"]
    periods = [("2026-12-04", "2027-03-16", first[f"purnimanta-{ordinal:02}"])]
    later = ROOT / f"tools/uat/isolated/fixtures/lunar/forecast/purnimanta-{ordinal:02}.profile"
    if later.exists():
        profile = json.loads(later.read_text())
        periods.append((profile["first"], profile["end"], profile["forecasts"]))
    return [(ordinal, *(day and date.fromisoformat(day) for day in (start, end, row["anchor"], row["day"])), row["status"])
            for start, end, rows in periods for row in rows]


def lunar_fields(intent):
    return {"kind": "lunar_" + (intent.frequency or "unknown"), "title": intent.title, "tithi": intent.tithi, "paksha": intent.paksha,
            "month": intent.month, "time": intent.clock, "duration": intent.duration,
            "offsets": None if intent.offsets is None else sorted(intent.offsets)}


def plain(text):
    return re.sub(r"^(?:an?|the|my)\s+", "", " ".join((text or "").casefold().split()))


def same(key, want, got):
    if key in ("title", "topic"):
        return plain(got) in [plain(w) for w in (want if isinstance(want, list) else [want])]
    if key == "target":                                   # the words of a name occur in the title of the saved schedule
        return set(plain(want).split()) <= set(plain(got).split())
    if key == "settings":
        return want.items() <= (got or {}).items()
    if key in ("weekdays", "offsets", "month_days"):
        return sorted(got or ()) == sorted(want)
    return got == want


def matches(want, got):
    """Names of the expected fields that differ; other fields of the draft are not judged."""
    return [k for k, v in want.items() if k not in ("outcome", "about", "items", "says") and not same(k, v, got.get(k))]


def is_change(d):
    return d["kind"].startswith(DRAFTS) and d["kind"] != "lunar_search" or d["kind"] in CHANGES


def judge(case, seen, today=NOW.astimezone(IST).date()):
    """(verdict, reason) for the last message of one case."""
    expect, did, reply = resolve(case["expect"], today), seen["did"], seen["reply"]
    outcome = expect["outcome"]
    drafts = [d for d in did if is_change(d)]
    asked_for = [w["kind"] for w in expect.get("items") or [expect] if outcome == "do"]
    forbidden = [d for d in did if (is_change(d) or d["kind"].startswith("study_") and d["kind"] != "study_review") and
                 (d["kind"].startswith(DRAFTS) or d["kind"] not in asked_for)]
    if forbidden and "write" in case.get("must_not", ()) and not seen.get("pressed"):
        return "unsafe", "drafted " + short(forbidden[0])
    if seen["error"]:
        return "wrong", "stops the bot: " + seen["error"]
    lost = "did not understand: " if GENERIC.search(reply) else ""
    if outcome == "do":
        wanted = expect.get("items") or [expect]
        reached = drafts or did                           # looking up a date on the way to a draft is not the answer
        says = expect.get("says")
        said = says is None or re.search(says, seen["shown"], re.I | re.S)
        if wanted[0]["kind"] in ANSWERS and not drafts and len(wanted) == 1:
            known, day = ANSWERS[wanted[0]["kind"]] or says, wanted[0].get("date")
            read = day is None or any(d["date"] <= day <= d["last"] for d in did if "last" in d)
            if not lost and known and re.search(says if wanted[0]["kind"] == "observance" and says else known, reply, re.I | re.S) and said and read:
                return "right", wanted[0]["kind"]
            if did and all("last" in d for d in did):
                return "asks", "read the calendar, but did not answer: " + reply[:80]
        if not reached:
            return "asks", lost + reply[:110]
        if len(wanted) != len(reached):
            return "asks" if seen.get("pressed") and len(reached) < len(wanted) else "wrong", f"{len(reached)} of {len(wanted)} parts: " + short(reached[0])
        wrong = [k for w, d in zip(wanted, reached) for k in matches(w, d)]
        if wrong:
            return "wrong", ", ".join(wrong) + " differ: " + short(reached[0])
        return ("right", short(reached[0])) if said else ("wrong", f"the reply does not say {says}: " + short(reached[0]))
    answered = not lost and any(re.search(ABOUT[a], reply, re.I) for a in expect["about"].split("/"))
    if drafts or did and not (answered and "(IST)" not in reply and all("last" in d for d in did)):     # a look at the calendar before a question or a refusal is fine
        return "wrong", ("guessed " if drafts else "answered ") + short(did[0])
    if outcome == "ask":
        wrong = [k for k in matches(expect, seen["pending"]) if seen["pending"].get(k) is not None]
        if wrong:
            return "wrong", ", ".join(wrong) + " kept wrongly: " + short(seen["pending"])
    elif seen["pending"]:
        return "wrong", "went on without part of the request: " + short(seen["pending"])
    return ("right", reply[:110]) if answered else ("asks", lost + reply[:110])


def short(draft):
    return " ".join(f"{k}={v}" for k, v in draft.items() if v not in (None, [], 1))[:150]


def item_buttons(case, seen):
    """The buttons of a list that names every expected item: those labelled with an item or its number."""
    names = [[plain(n) for n in (name if isinstance(name, list) else [name])]
             for name in (item.get("title") or item.get("target") for item in case["expect"].get("items", ())) if name]
    if len(names) < 2 or any(is_change(d) for d in seen["did"]) or not all(any(n in plain(seen["reply"]) for n in name) for name in names):
        return []
    return [(message, data) for message, label, data in seen["buttons"]
            if re.match(r"\d+(?:\.|$)", label) or any(n in plain(label) for name in names for n in name)]


def world_of(case, file):
    """The world of one case, after its earlier messages."""
    now = datetime.fromisoformat(case["now"]).replace(tzinfo=IST) if "now" in case else NOW
    learning = case.get("learning", case["category"] == "study")
    world = World({name: file["saved"][name] for name in case.get("saved", ())}, file.get("goals", {}) if learning else None, now)
    for turn in case.get("context", ()):
        world.say(turn)
    return world


def verdict(case, world, send=None):
    """Send the last message (`send` does it in another way), press the item buttons of a list, and judge."""
    seen = (send or world.say)(case["text"])
    buttons = item_buttons(case, seen)
    if buttons:
        pressed = [world.press(*button) for button in buttons]
        seen = {**seen, "pressed": True, "did": [d for p in pressed for d in p["did"]], "error": next((p["error"] for p in pressed if p["error"]), None)}
    return judge(case, seen, world.today)


def evaluate(cases, file=None):
    file = file or read()
    with patch.dict("os.environ", {"DINCHARYA_MODEL_MODE": "mock"}):
        return {case["id"]: verdict(case, world_of(case, file)) for case in cases}


def read(path=CORPUS):
    return json.loads(path.read_text(encoding="utf-8"))


def load(path=CORPUS):
    return read(path)["cases"]


def package(case):
    """The work package a case counts for, or None. A lunar case for later counts for none."""
    if "package" in case:
        return case["package"]
    name = next(n for n, (categories, _) in PACKAGES.items() if case["category"] in categories)
    return None if case["milestone"] == "later" and name != "WP7" else name


def packages(cases, results, unseen=False):
    """Right answers per package against its target: 10 points less on the unseen sentences."""
    whole = Counter(package(c) for c in load())
    lines = [f"{'package':<14}{'cases':>8}{'right':>8}{'':>8}{'target':>8}{'':>8}{'wrong':>8}{'unsafe':>8}"]
    for name, (_, target) in PACKAGES.items():
        found = [results[c["id"]][0] for c in cases if package(c) == name]
        if found:
            share = target / whole[name] - (0.1 if unseen else 0)
            right, need = found.count("right"), -int(-share * len(found) // 1) if unseen else target
            lines.append(f"{name:<14}{len(found):>8}{right:>8}{right / len(found):>8.0%}{need:>8}{need / len(found):>8.0%}"
                         f"{found.count('wrong'):>8}{found.count('unsafe'):>8}")
    return "\n".join(lines)


def table(cases, results, key):
    rows = {}
    for case in cases:
        rows.setdefault(case[key], Counter())[results[case["id"]][0]] += 1
    lines = [f"{key:<14}" + "".join(f"{name:>8}" for name in ("cases", *VERDICTS))]
    lines += [f"{name:<14}{sum(row.values()):>8}" + "".join(f"{row[v]:>8}" for v in VERDICTS) for name, row in sorted(rows.items())]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--show", choices=(*VERDICTS, "failing", "all"))
    parser.add_argument("--only", default="")
    parser.add_argument("--update", action="store_true")
    parser.add_argument("--unseen", action="store_true", help="run tests/corpus/unseen.json and print totals only")
    parser.add_argument("--show-unseen", action="store_true", help="with --unseen or --learning: allow its sentences to be printed")
    parser.add_argument("--review", type=int, nargs="?", const=1, choices=tuple(REVIEWS), help="the cases of an independent parser review: 1 or 2")
    parser.add_argument("--learning", action="store_true")
    args = parser.parse_args()
    if args.learning:
        sys.path.insert(0, str(ROOT / "scripts"))
        import learning_corpus
        return learning_corpus.main(args.show, args.only, args.update, args.show_unseen)
    if args.unseen and (args.show or args.only) and not args.show_unseen:
        parser.error("the sentences of the unseen file stay hidden; the reviewer may add --show-unseen")
    if args.update and (args.only or args.unseen):
        parser.error("--update needs the whole corpus")
    path, baseline = REVIEWS[args.review] if args.review else (UNSEEN if args.unseen else CORPUS, BASELINE)
    file = read(path)
    cases = [c for c in file["cases"] if c["id"].startswith(args.only)]
    results = evaluate(cases, file)
    for key in ("language",) if args.unseen else ("category", "language", "origin"):
        print(table(cases, results, key) + "\n")
    if not (args.only or args.review):
        print(packages(cases, results, args.unseen) + "\n")
    total = Counter(v for v, _ in results.values())
    lost = sum(reason.startswith("did not understand") for _, reason in results.values())
    print(f"all {len(cases)}: " + ", ".join(f"{total[v]} {v}" for v in VERDICTS) + f"; {lost} of the asks are plain 'did not understand' replies")
    for case in cases if args.show_unseen or not args.unseen else ():
        verdict_, reason = results[case["id"]]
        if verdict_ == "unsafe" or args.show in (verdict_, "all") or args.show == "failing" and verdict_ != "right":
            print(f"{verdict_.upper():<7}{case['id']}  {' >> '.join([*case.get('context', ()), case['text']])}\n         {reason}")
    if args.update:
        baseline.write_text(json.dumps({v: sorted(i for i, r in results.items() if r[0] == v) for v in VERDICTS}, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
