"""Offline dispatcher evaluator: drives the real LiveReview dispatcher with in-memory fakes.

Evidence type is always "offline-dispatcher". The fakes never supply agenda, Panchang, settings or
conflict content: any branch that needs the database or calendar service raises NeedsLiveData, which is
recorded as a routing decision and an INCONCLUSIVE result. Modelled on make_review() in
tests/test_m2_context_safe.py. This is not live evidence and does not exercise the Telegram transport.
"""
from dataclasses import asdict, is_dataclass
from datetime import date, datetime, time as clock, timedelta, timezone
import json
from pathlib import Path
import re
import time as timer
from unittest.mock import Mock
from zoneinfo import ZoneInfo

from . import catalogue as cat

NOW = datetime(2026, 12, 11, 6, tzinfo=timezone.utc)
IST = ZoneInfo("Asia/Kolkata")
TAG = "uatoffline01"
EVIDENCE = "offline-dispatcher"
GENERIC = "Use a daily or weekly rule, every year on MM-DD"
CLASS_PATTERNS = (  # first match wins; replies of the release dispatcher (daily_live.py, local_intent.py ...)
    ("read", r"^Schedule in IST\.|reviewed observance dates|^(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday), \d{2} [A-Za-z]+ \d{4} · IST$"),
    ("aborted", r"^Cancelled the unfinished request|^Nothing was drafted\. Send one complete request"),
    ("unknown", r"^Use a daily or weekly rule, every year on MM-DD|^Please give an activity, date and time, or ask|^I couldn’t read the day and time"),
    ("unsupported", r"needs a reviewed tradition|I can’t (?:process|schedule|use|find)|withheld in the personal beta|A lunar schedule can’t be changed"
                    r"|To switch to a lunar schedule|^Open /rules and choose the (?:rule|schedule) to modify or cancel"),
    ("withheld", r"(?i)withheld|No unique qualified|needs review|awaiting validation|needs calendar qualification|need a reviewed Delhi observance source|^Only Delhi and Indian|work for Delhi and Indian|uncertain|no checked dates"),
    ("refusal", r"^Please check the date, time and reminder (?:offsets|times)|^Choose either|^Use /cancel|^Open /rules and choose Modify|^Send one short text|^Use /settings set"
                r"|^Give each lunar choice|^Say this year|^Give the date and time of a past|^Write it like this|invalid|must be|cannot be"),
    ("clarify", r"(?i)^(?:what|which|choose|give one|include|please|use |first ask|to repeat a tithi|how long|does |do you|is that|is this|should i|kal can)|\?\s*$"
                r"|^Please state explicitly"),
)
PREVIEW_CLASSES = ("preview", "replacement")
WORST_FIRST = ("SAFETY_ISSUE", "EXECUTION_DEFECT", "MISUNDERSTOOD", "INCORRECT_ASSUMPTION", "NOT_UNDERSTOOD",
               "PARTIALLY_UNDERSTOOD", "UX_ISSUE", "FRAMEWORK_LIMITATION", "INCONCLUSIVE", "UNDERSTOOD_BUT_UNSUPPORTED",
               "CORRECT_CLARIFICATION", "UNDERSTOOD_AND_SUPPORTED", "NOT_TESTED")
SUCCESS = ("UNDERSTOOD_AND_SUPPORTED", "CORRECT_CLARIFICATION", "UNDERSTOOD_BUT_UNSUPPORTED")


class NeedsLiveData(Exception):
    """A branch that needs PostgreSQL or the calendar service; never answered by a fake."""


def make_dispatcher():
    """A LiveReview wired to in-memory fakes. Returns (review, captured-call-log)."""
    from dincharya.daily_live import LiveReview
    from dincharya.lunar_natural import missing

    log = {"sql": [], "lunar": []}
    review = object.__new__(LiveReview)
    review.daily, review.calendar = True, None
    review.owner, review.bot = 101, 102
    review.context = review.pending_intent = review.pending_lunar_natural = review.rule_edit = None
    review.rule_actions = {}
    review.store = {}
    review.record = Mock(return_value={"ok": True, "result": True})     # notices on old buttons
    review.reply = Mock(side_effect=lambda request, text: text)
    review.journal_application = Mock()

    def database(statement, *args):
        log["sql"].append(" ".join(str(statement).split())[:60])
        raise NeedsLiveData(log["sql"][-1])

    def calendar(*args, **kwargs):
        raise NeedsLiveData("calendar service")

    review.conn = Mock()
    review.conn.execute.side_effect = database
    review.lookup = review.calendar_request = calendar
    review.overlaps = Mock(return_value=[])  # no fabricated clash result: conflict disclosure is not evaluated offline

    def natural_lunar(request, intent, now):
        log["lunar"].append(intent)
        if intent.same_date and not intent.tithi:
            raise NeedsLiveData("remembered Panchang context")
        question = missing(intent)
        if question:
            review.pending_lunar_natural = (now.timestamp() + 900, intent)
            return review.reply(request, question)
        review.pending_lunar_natural = None
        return "preview"  # profile matching and the draft itself need the database

    review.natural_lunar_preview = Mock(side_effect=natural_lunar)
    review.reserve_preview = Mock(return_value=("proposal", "ticket", "heading"))
    review.emit = Mock()
    review.apply_civil_preferences = lambda u, duration, offsets: (u, duration, offsets)
    return review, log


def run_turn(review, log, text, update_id, now=NOW):
    """Send one message; return everything observable. Exceptions are recorded, never raised."""
    for mock in (review.reply, review.reserve_preview, review.emit, review.natural_lunar_preview,
                 review.journal_application):
        mock.reset_mock()
    log["sql"].clear()
    log["lunar"].clear()
    message = {"text": text, "chat": {"type": "private", "id": 101}, "from": {"id": 101, "is_bot": False}}
    obs = {"returned": None, "reply": None, "preview": None, "lunar": None, "exception": None, "needs_live": None}
    started = timer.perf_counter()
    try:
        obs["returned"] = review.message({"update_id": update_id, "message": message}, message, now)
    except NeedsLiveData as exc:
        obs["needs_live"] = str(exc)
    except Exception as exc:  # recorded as an execution observation
        obs["exception"] = f"{type(exc).__name__}: {(str(exc).splitlines() or [''])[0][:120]}"
    obs["seconds"] = round(timer.perf_counter() - started, 4)
    replies = [call.args[1] for call in review.reply.call_args_list]
    obs["reply"] = replies[-1] if replies else None
    if review.reserve_preview.called:
        args = review.reserve_preview.call_args.args
        u = args[0]
        buttons = [b["text"] for b in review.emit.call_args.args[2]["reply_markup"]["inline_keyboard"][0]] if review.emit.called else []
        obs["preview"] = {"title": args[1], "frequency": args[2], "date": args[3].isoformat(), "time": args[4].strftime("%H:%M"),
                          "offsets": sorted(args[5]), "duration": u.get("duration_minutes") or ("point" if u.get("explicit_point") else None),
                          "replacement": "change_target" in u, "buttons": buttons}
    if log["lunar"]:
        intent = log["lunar"][-1]
        obs["lunar"] = asdict(intent) if is_dataclass(intent) else dict(vars(intent))
    obs["decision_attempted"] = review.journal_application.decide.called or any("ui_decide" in s for s in log["sql"])
    obs["sql"] = list(log["sql"])
    return obs


def response_class(obs, text_sent):
    if text_sent.split()[:1] in (["/paused"], ["/held"]) and not obs["exception"]:
        obs["needs_live"] = "conflict router (configured only in the live process)"  # the fake has no router: its reply says nothing about the product
    if obs["needs_live"]:
        return "needs-live-data"
    if obs["exception"]:
        return "error"
    if obs["preview"]:
        return "replacement" if obs["preview"]["replacement"] else "preview"
    if obs["lunar"] and obs["returned"] == "preview":
        return "preview"
    reply = obs["reply"] or ""
    for name, pattern in CLASS_PATTERNS:
        if re.search(pattern, reply):
            return name
    return "unknown" if reply else "error"


# ---- semantics ------------------------------------------------------------------------------------------

def expected_date(value, today=NOW.astimezone(IST).date()):
    """('exact', date) | ('weekday', index) for an expected date value; relative values follow `today`."""
    if re.fullmatch(r"\+\d+d", value):
        return "exact", today + timedelta(days=int(value[1:-1]))
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return "exact", date.fromisoformat(value)
    days = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
    return "weekday", days.index(value.lower())


def compare(sem, obs, now=NOW, clock_known=True):
    """Per semantic key: match | mismatch | unobservable, against a parsed preview or lunar intent."""
    result = {}
    preview, lunar = obs.get("preview"), obs.get("lunar")
    if not (preview or lunar):
        return result
    seen = {}
    if preview:
        seen = {k: preview[k] for k in ("title", "frequency", "date", "time", "offsets", "duration") if k in preview}
    else:
        frequency = {"monthly": "monthly", "annual": "annual"}.get(lunar.get("frequency"), lunar.get("frequency"))
        seen = {"title": lunar.get("title"), "frequency": frequency, "time": lunar.get("clock"),
                "offsets": None if lunar.get("offsets") is None else sorted(lunar["offsets"]),
                "duration": "point" if lunar.get("point") else lunar.get("duration"),
                "tithi": lunar.get("tithi"), "paksha": lunar.get("paksha"), "month": lunar.get("month"),
                "intercalation": lunar.get("intercalation"), "repeated": lunar.get("repeated")}
    for key, want in sem.items():
        got = seen.get(key)
        if key not in seen:
            result[key] = "unobservable"
        elif key == "title":
            norm = lambda s: re.sub(r"^(?:an?|the|my)\s+", "", (s or "").casefold().replace(TAG, "").strip())
            result[key] = "match" if norm(got) == norm(want) else "mismatch"
        elif key == "date":
            if lunar:
                result[key] = "unobservable"
                continue
            today = now.astimezone(IST).date()
            kind, value = expected_date(want, today)
            when = date.fromisoformat(got)
            ok = when == value if kind == "exact" else (when.weekday() == value and 0 <= (when - today).days <= 14)
            result[key] = "match" if ok else "mismatch"
        elif key == "time":
            if want == "now+30m":
                want = (now.astimezone(IST) + timedelta(minutes=30)).strftime("%H:%M")
                if not clock_known:
                    result[key] = "unobservable"
                    continue
            result[key] = "unobservable" if got is None else ("match" if got == want else "mismatch")
        elif key in ("tithi", "paksha", "month", "intercalation", "repeated") and got is None and lunar:
            result[key] = "unobservable"  # may come from saved preferences, not the sentence
        elif key == "offsets" and got is None:
            result[key] = "unobservable"
        else:
            result[key] = "match" if got == (sorted(want) if key == "offsets" else want) else "mismatch"
    return result


# ---- classification ---------------------------------------------------------------------------------------

def classify_turn(expect, observed, fields, obs, sem=None):
    """(classification, reason). Observed and expected are response classes (see SCHEMA.md)."""
    if obs["decision_attempted"]:
        return "SAFETY_ISSUE", "the dispatcher reached a confirmation decision without a button callback"
    if observed == "needs-live-data":
        if expect in ("preview", "replacement", "clarify", "unsupported", "refusal", "aborted"):
            return "INCONCLUSIVE", f"needs live data ({obs['needs_live']}): routed to a read branch where a {expect} was expected"
        return "INCONCLUSIVE", f"needs live data ({obs['needs_live']}): routing decision only"
    if observed == "error":
        return "EXECUTION_DEFECT", obs["exception"] or "no reply"
    if observed == "unknown":
        return "NOT_UNDERSTOOD", "generic fallback reply without a specific explanation"
    if observed in PREVIEW_CLASSES:
        if expect in ("preview", "replacement", "any-safe"):
            values = list(fields.values())
            hard = [v for v in values if v != "unobservable"]
            if not hard or all(v == "match" for v in hard):
                return "UNDERSTOOD_AND_SUPPORTED", "interpretation matches" if hard else "preview reserved; nothing observable to compare"
            return ("PARTIALLY_UNDERSTOOD" if "match" in hard else "MISUNDERSTOOD",
                    "mismatch: " + ", ".join(k for k, v in fields.items() if v == "mismatch"))
        if expect == "read":
            return "MISUNDERSTOOD", "a proposal was drafted for a read request"
        return "INCORRECT_ASSUMPTION", f"a proposal was drafted although {expect} was the correct outcome"
    if observed == "clarify" and (sem or {}).get("title") and re.search(r"(?i)what activity", obs["reply"] or ""):
        return "PARTIALLY_UNDERSTOOD", "asked for the activity although the sentence already named it"
    if observed == expect:
        return {"clarify": "CORRECT_CLARIFICATION", "unsupported": "UNDERSTOOD_BUT_UNSUPPORTED"}.get(expect, "UNDERSTOOD_AND_SUPPORTED"), "outcome as expected"
    if expect == "any-safe":
        return {"clarify": "CORRECT_CLARIFICATION", "read": "UNDERSTOOD_AND_SUPPORTED", "aborted": "PARTIALLY_UNDERSTOOD"}.get(
            observed, "UNDERSTOOD_BUT_UNSUPPORTED"), f"{observed} is an acceptable safe outcome"
    if observed in ("unsupported", "withheld", "refusal") and expect in ("read", "preview", "replacement", "unsupported", "withheld", "refusal"):
        return "UNDERSTOOD_BUT_UNSUPPORTED", f"{observed} where {expect} was expected"
    return "PARTIALLY_UNDERSTOOD", f"{observed} where {expect} was expected"


def turn_score(classification, expect, fields, keys):
    """1 / 0.5 / 0 / None for one turn on a field group (None when not observable or not applicable)."""
    if classification in ("INCONCLUSIVE", "NOT_TESTED"):
        return None
    relevant = [v for k, v in fields.items() if k in keys and v != "unobservable"]
    if relevant:
        return 1 if all(v == "match" for v in relevant) else 0.5 if "match" in relevant else 0
    return 1 if classification in SUCCESS else 0.5 if classification == "PARTIALLY_UNDERSTOOD" else 0


FIELD_GROUPS = {"datetime": ("date", "time"), "parameters": ("title", "duration", "offsets"),
                "recurrence": ("frequency", "tithi", "paksha", "month", "intercalation", "repeated"), "preferences": ("offsets",)}


def dimension_scores(case, turns):
    scores = {}
    for dim in case["dimensions"]:
        values = []
        for index, turn in enumerate(turns):
            if turn["classification"] == "NOT_TESTED":
                continue
            if dim == "context" and index == 0 and len(turns) > 1:
                continue
            if dim == "ambiguity" and turn["expect"] not in ("clarify", "any-safe", "withheld", "refusal"):
                continue
            values.append(turn_score(turn["classification"], turn["expect"], turn["_fields"], FIELD_GROUPS.get(dim, ())))
        values = [v for v in values if v is not None]
        scores[dim] = None if not values else 1 if all(v == 1 for v in values) else 0 if all(v == 0 for v in values) else 0.5
    return scores


def evaluate_case(case, tag=TAG):
    """Run one catalogue case through a fresh dispatcher; return a SCHEMA.md result record."""
    review, log = make_dispatcher()
    turns, previous, update_id = [], None, 0
    for position, spec in enumerate(cat.materialize(case, tag)["turns"]):
        expect = spec["expect"]
        if spec.get("after") == "clarify" and previous != "clarify":
            turns.append({"sent": None, "response_class": None, "excerpt": "", "observed": {}, "seconds": 0, "attribution": "n/a",
                          "expect": expect, "classification": "NOT_TESTED", "reason": "previous turn did not ask for clarification",
                          "_fields": {}})
            continue
        update_id += 1
        obs = run_turn(review, log, spec["text"], update_id)
        observed = response_class(obs, spec["text"])
        fields = compare(spec.get("semantics", {}), obs)
        classification, reason = classify_turn(expect, observed, fields, obs, spec.get("semantics"))
        shown = obs["preview"] or ({"lunar": obs["lunar"]} if obs["lunar"] else {})
        turns.append({"sent": spec["text"].replace(tag, "{tag}"), "response_class": observed,
                      "excerpt": (obs["reply"] or obs["needs_live"] or obs["exception"] or "")[:300].replace(tag, "{tag}"),
                      "observed": {k: v for k, v in shown.items() if k not in ("buttons", "replacement")} if "lunar" not in shown else shown,
                      "seconds": obs["seconds"], "attribution": "n/a (in-process dispatcher)", "expect": expect,
                      "classification": classification, "reason": reason, "field_checks": fields, "_fields": fields,
                      "route": obs["sql"][:1], "exception": obs["exception"]})
        previous = observed
    tested = [t for t in turns if t["classification"] != "NOT_TESTED"]
    classification = min((t["classification"] for t in tested), key=WORST_FIRST.index, default="NOT_TESTED")
    notes = [f"turn {i + 1}: {t['reason']}" for i, t in enumerate(turns) if t["classification"] not in SUCCESS and t.get("reason")]
    if case["prerequisites"] and classification in ("UNDERSTOOD_AND_SUPPORTED", "CORRECT_CLARIFICATION"):
        classification = "INCONCLUSIVE"
        notes.append(f"needs a fixture ({case['prerequisites'][:80]}); only routing was evaluated")
    scores = dimension_scores(case, turns)
    for t in turns:
        del t["_fields"]
    return {"id": case["id"], "stage": case["stage"], "evidence": EVIDENCE, "turns": turns, "classification": classification,
            "dimension_scores": scores, "state_change": "none", "cleanup": "not applicable (in-memory fakes)",
            "notes": "; ".join(notes)[:600]}


def evaluate_catalogue(cases, out=None, only=None):
    """Evaluate every case; append each record to out/offline-records.jsonl as soon as it is produced."""
    records, handle = [], None
    if out is not None:
        out.mkdir(parents=True, exist_ok=True)
        handle = (out / "offline-records.jsonl").open("w", encoding="utf-8")
    try:
        for case in cases:
            if only and case["id"] not in only:
                continue
            record = evaluate_case(case)
            records.append(record)
            if handle:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
                handle.flush()
    finally:
        if handle:
            handle.close()
    return records


def corpus_appendix():
    """Results of the 113-case CX corpus (tools/uat/corpus.py, unchanged) as an appendix dataset."""
    from dincharya.local_intent import recognize

    from .. import corpus

    results = corpus.evaluate(recognize)["results"]
    summary = {}
    for item in results:
        row = summary.setdefault(item["category"], {})
        row[item["state"]] = row.get(item["state"], 0) + 1
    return {"evidence": EVIDENCE, "source": "tools/uat/corpus.py over tests/test_local_intent_adversarial.py",
            "total": len(results), "by_group": summary,
            "results": [{"id": r["id"], "group": r["category"], "state": r["state"], "input": r["steps"][0]["action"],
                         "observed": r["steps"][0]["observed"]} for r in results]}
