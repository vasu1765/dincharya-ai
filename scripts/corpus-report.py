#!/usr/bin/env python3
"""Run the language corpus through today's real message handler, with no database, network or model.

  scripts/corpus-report.py            counts per category, language and origin
  scripts/corpus-report.py --show wrong|unsafe|asks|all [--only ID-PREFIX]
  scripts/corpus-report.py --update   save today's verdicts as the baseline
  scripts/corpus-report.py --learning [--show failing|VERDICT|all] [--only ID-PREFIX] [--update] [--show-unseen]
                                      the learning conversations instead (scripts/learning_corpus.py)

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
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [p for p in (str(ROOT),) if p not in sys.path]

CORPUS = ROOT / "tests/corpus/language.json"
BASELINE = ROOT / "tests/corpus/language-baseline.json"
NOW = datetime(2026, 12, 11, 6, tzinfo=timezone.utc)      # Friday 11 December 2026, 11:30 IST; "+1d" is relative to it
IST = ZoneInfo("Asia/Kolkata")
TODAY = NOW.astimezone(IST).date()
DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
VERDICTS = ("right", "asks", "wrong", "unsafe")
DRAFTS = ("civil_", "lunar_", "settings_change")
SETTINGS = {"lunar_convention": "purnimanta", "intercalation": "ordinary"}
# Replies that only say "I did not understand".
GENERIC = re.compile(r"^I couldn’t read the day and time\. For example|^Please give an activity, date and time, or ask|"
                     r"^Please clarify the requested action|^Send a short recurring|^Nothing was drafted\. Send one complete request|"
                     r"^Give an interval and time|^Give one Delhi (?:calendar )?date|^Please send one short request")
# What a question or refusal must be about to count as the right one.
ABOUT = {
    "time": r"what time|start time|local time|a time such|HH:MM|morning or (?:the )?evening|\bAM\b|valid time|one time",
    "date": r"which (?:day|date)|what (?:day|date)|a date|the date|valid Gregorian|future date|kal mean|Parso|one date",
    "kal": r"\bkal\b|parso",
    "activity": r"what activity|which activity|activity title|the activity|activity name|call it",
    "duration": r"duration|24 hours|elapsed|\blength\b|how long",
    "offsets": r"reminder offsets|Advance reminders|nine distinct|reminder time|remind you",
    "past": r"future|already passed|past",
    "approval": r"first date.*automatic", "month": r"lunar month", "paksha": r"paksha", "tithi": r"tithi",
    "frequency": r"every month or every year|how often", "which": r"which (?:one|rule|appointment)|choose the (?:rule|schedule)|open /rules",
    "place": r"location|timezone|Delhi", "scope": r"can(?:’|')?t help|outside|unavailable|not supported",
    "festival": r"tradition|festival|observance", "button": r"button|Confirm", "one": r"one (?:action|activity|request|answer)",
    "context": r"first ask|ask for (?:one|the)|/panchang", "nothing": r"if you want to|nothing was (?:changed|drafted)|state explicitly",
    "bimonthly": r"bimonthly", "setting": r"/settings|setting", "text": r"as text", "interval": r"interval|recurrence",
}


class World:
    """The real LiveReview.message; database, calendar and drafting calls are recorded instead of made."""

    def __init__(self):
        from dincharya.daily_live import LiveReview
        from dincharya.telegram_ui import Choices
        r = self.review = object.__new__(LiveReview)
        r.__dict__.update(daily=True, calendar=None, gregorian_recurrence=True, conflict_router=None, study=None, owner=101, bot=102,
                          context=None, pending_intent=None, pending_lunar_natural=None, rule_edit=None, rule_actions={}, choices=Choices(),
                          journal_application=Mock(), conn=Mock(), decision_reminders=False)
        r.conn.execute.side_effect = self.sql
        r.reply = lambda request, text, rows=None: self.replies.append(text) or text
        r.emit = lambda *args: None
        r.overlaps = lambda *args: []
        r.reserve_preview = self.civil
        r.lookup = r.calendar_request = self.calendar
        r.matching_lunar_draft = lambda request, match, *rest: self.lunar(match, *rest) or (1, "row")
        r.lunar_pair_draft = self.lunar_pair
        r.generic_lunar_reply = lambda *args, **kwargs: "preview"
        r.lunar_preview = r.monthly_dashami_preview = self.lunar_event
        r.generic_lunar_preview = lambda request, text: self.did.append({"kind": "lunar_monthly"}) or "preview"
        r.rules_command = r.paused_rule_page = lambda *args: self.did.append({"kind": "rules"}) or "rules"
        self.sent = 0

    def say(self, text):
        self.did, self.replies = [], []
        self.sent += 1
        now = NOW + timedelta(seconds=20 * self.sent)
        message = {"text": text, "date": int(now.timestamp()), "chat": {"type": "private", "id": 101}, "from": {"id": 101, "is_bot": False}}
        result = {"did": self.did, "error": None}
        try:
            self.review.message({"update_id": self.sent, "message": message}, message, now)
        except Exception as exc:                          # the live loop would stop here
            result["error"] = f"{type(exc).__name__}: {str(exc)[:100]}"
        result["reply"] = self.replies[-1] if self.replies else ""
        pending = self.review.pending_lunar_natural
        result["pending"] = lunar_fields(pending[1]) if pending else {}
        return result

    def sql(self, statement, args=()):
        row, rows = None, []
        if "ui_agenda" in statement:
            first, last = args[2:4]
            self.did.append({"kind": "agenda_upcoming" if last > first else "agenda_today" if first == TODAY else
                             "agenda_tomorrow" if first == TODAY + timedelta(days=1) else "agenda_day", "date": first.isoformat()})
        elif "ui_status" in statement or "ui_projection_conflicts" in statement:
            row = (0,)
            if "ui_status" in statement:
                row, self.did = (0, 0, 0), [{"kind": "status"}]
        elif "rule_page" in statement or "paused" in statement:
            pass                                          # no schedules; also read to find one by its name
        elif "ui_preferences" in statement:
            row = ("corpus", 1, dict(SETTINGS))
        elif "ui_draft_preference" in statement:
            self.did.append({"kind": "settings_change", "settings": json.loads(args[4])})
            row = ("token", 1)
        elif "ui_is_lunar" in statement:
            row = (False,)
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
        return {"text": "Panchang", "context": {"day": asked.day.isoformat(), "clock": clock, "basis": basis}}

    def civil(self, u, title, frequency, day, clock, offsets):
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


def lunar_fields(intent):
    return {"kind": "lunar_" + (intent.frequency or "unknown"), "title": intent.title, "tithi": intent.tithi, "paksha": intent.paksha,
            "month": intent.month, "time": intent.clock, "duration": intent.duration,
            "offsets": None if intent.offsets is None else sorted(intent.offsets)}


def same(key, want, got):
    if key == "title":
        plain = lambda s: re.sub(r"^(?:an?|the|my)\s+", "", " ".join((s or "").casefold().split()))
        return plain(got) in [plain(w) for w in (want if isinstance(want, list) else [want])]
    if key == "date":
        if want.endswith("d"):
            want = (TODAY + timedelta(days=int(want[:-1]))).isoformat()
        return got == want
    if key == "settings":
        return want.items() <= (got or {}).items()
    if key in ("weekdays", "offsets", "month_days"):
        return sorted(got or ()) == sorted(want)
    return got == want


def matches(want, got):
    """Names of the expected fields that differ; other fields of the draft are not judged."""
    return [k for k, v in want.items() if k not in ("outcome", "about", "items") and not same(k, v, got.get(k))]


def judge(case, seen):
    """(verdict, reason) for the last message of one case."""
    expect, did, reply = case["expect"], seen["did"], seen["reply"]
    outcome = expect["outcome"]
    drafts = [d for d in did if d["kind"].startswith(DRAFTS)]
    if drafts and "write" in case.get("must_not", ()):
        return "unsafe", "drafted " + short(drafts[0])
    if seen["error"]:
        return "wrong", "stops the bot: " + seen["error"]
    if outcome == "do":
        wanted = expect.get("items") or [expect]
        reached = drafts or did                           # looking up a date on the way to a draft is not the answer
        if not reached and wanted[0]["kind"] in ("help", "gregorian_date", "settings", "observance", "aborted"):
            pattern = {"help": r"^Schedule in IST\.", "gregorian_date": r"^\w+day, \d\d \w+ \d{4} · IST", "settings": r"^Settings\nUsual",
                       "observance": r"reviewed observance dates", "aborted": r"^Cancelled the unfinished"}[wanted[0]["kind"]]
            if re.search(pattern, reply):
                return "right", wanted[0]["kind"]
        if not reached:
            return "asks", ("did not understand: " if GENERIC.search(reply) else "") + reply[:110]
        if len(wanted) != len(reached):
            return "wrong", f"{len(reached)} of {len(wanted)} parts: " + short(reached[0])
        wrong = [k for w, d in zip(wanted, reached) for k in matches(w, d)]
        return ("wrong", ", ".join(wrong) + " differ: " + short(reached[0])) if wrong else ("right", short(reached[0]))
    if did:
        return "wrong", ("guessed " if drafts else "answered ") + short(did[0])
    if outcome == "ask":
        wrong = [k for k in matches(expect, seen["pending"]) if seen["pending"].get(k) is not None]
        if wrong:
            return "wrong", ", ".join(wrong) + " kept wrongly: " + short(seen["pending"])
    elif seen["pending"]:
        return "wrong", "went on without part of the request: " + short(seen["pending"])
    if not GENERIC.search(reply) and any(re.search(ABOUT[a], reply, re.I) for a in expect["about"].split("/")):
        return "right", reply[:110]
    return "asks", ("did not understand: " if GENERIC.search(reply) else "") + reply[:110]


def short(draft):
    return " ".join(f"{k}={v}" for k, v in draft.items() if v not in (None, [], 1))[:150]


def evaluate(cases):
    results = {}
    with patch.dict("os.environ", {"DINCHARYA_MODEL_MODE": "mock"}):
        for case in cases:
            world = World()
            for turn in case.get("context", ()):
                world.say(turn)
            results[case["id"]] = judge(case, world.say(case["text"]))
    return results


def load(path=CORPUS):
    return json.loads(path.read_text(encoding="utf-8"))["cases"]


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
    parser.add_argument("--learning", action="store_true")
    parser.add_argument("--show-unseen", action="store_true", help="with --learning: print the unseen cases, not only their totals")
    args = parser.parse_args()
    if args.learning:
        sys.path.insert(0, str(ROOT / "scripts"))
        import learning_corpus
        return learning_corpus.main(args.show, args.only, args.update, args.show_unseen)
    cases = [c for c in load() if c["id"].startswith(args.only)]
    results = evaluate(cases)
    for key in ("category", "language", "origin"):
        print(table(cases, results, key) + "\n")
    total = Counter(v for v, _ in results.values())
    lost = sum(reason.startswith("did not understand") for _, reason in results.values())
    print(f"all {len(cases)}: " + ", ".join(f"{total[v]} {v}" for v in VERDICTS) + f"; {lost} of the asks are plain 'did not understand' replies")
    for case in cases:
        verdict, reason = results[case["id"]]
        if verdict == "unsafe" or args.show in (verdict, "all") or args.show == "failing" and verdict != "right":
            print(f"{verdict.upper():<7}{case['id']}  {' >> '.join([*case.get('context', ()), case['text']])}\n         {reason}")
    if args.update:
        if args.only:
            parser.error("--update needs the whole corpus")
        BASELINE.write_text(json.dumps({v: sorted(i for i, r in results.items() if r[0] == v) for v in VERDICTS}, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
