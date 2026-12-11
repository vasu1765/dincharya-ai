"""Rescore live records with the same rules as the offline evaluator (offline.compare / classify_turn / dimension_scores).

Runner contract (tools/uat/comprehensive.py): each record has turns with `expected`, `response_class`
(read, preview, replacement, clarify, withheld, unsupported, refusal, aborted, unknown or timeout), `excerpt`,
`observed` (title, date, time, duration, recurrence, reminders) and optionally `skipped`. Turn position equals
catalogue turn position; a trailing /abort turn is ignored. Relative semantics (+Nd, weekday names, now+30m)
are evaluated against, in order: the turn's `sent_at` (ISO-8601 with offset), the record's `started`,
the `run_date` argument, else the time the report is built (flagged in the record notes).
"""
from datetime import date, datetime, timezone
import re

from . import offline

TAG_RUN = re.compile(r"\b[a-f0-9]{12}(?:c\d{2,3})?\b")
WEEKDAYS = "monday tuesday wednesday thursday friday saturday sunday".split()


def parse_moment(value):
    """datetime (IST-aware) from a datetime, a date (noon IST, time of day unknown) or an ISO string; None if absent."""
    if value is None:
        return None
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=offline.IST)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, 12, tzinfo=offline.IST)
    raise TypeError("run_date must be a date, datetime or ISO string")


def normalise(observed, excerpt=""):
    """Runner `observed` -> the preview dict offline.compare() reads (keys omitted when not observable)."""
    out = {}
    if observed.get("title"):
        out["title"] = TAG_RUN.sub("", observed["title"]).replace("{tag}", "").strip(" ·")
    for key in ("date", "time"):
        if observed.get(key):
            out[key] = observed[key]
    duration = observed.get("duration")
    minutes = re.search(r"· (\d+) min\b", excerpt or "")
    if minutes:  # the runner reads only the first AM/PM clock, so a range shows as 'point'
        duration = int(minutes.group(1))
    if duration is not None:
        out["duration"] = duration
    recurrence = observed.get("recurrence") or next(  # the runner's pattern misses 'Daily'; fall back to the excerpt
        (ln for ln in (excerpt or "").splitlines() if re.match(r"(?i)(?:once|daily|every)\b", ln)), "")
    if re.match(r"(?i)once\b", recurrence):
        out["frequency"] = "once"
    elif re.match(r"(?i)daily\b", recurrence):
        out["frequency"] = "daily"
    elif re.match(r"(?i)every year\b", recurrence):
        out["frequency"] = "yearly"
    elif re.match(r"(?i)every (?:%s)\b" % "|".join(WEEKDAYS), recurrence):
        out["frequency"] = "weekly"
    reminders = observed.get("reminders")
    if reminders is not None:
        parts = [p.strip() for p in reminders.split(",") if p.strip()]
        if reminders.strip().lower() == "none":
            out["offsets"] = []
        elif all(re.fullmatch(r"at start|\d+ min before", p) for p in parts):
            out["offsets"] = sorted(0 if p == "at start" else int(p.split()[0]) for p in parts)
    return out


def rescore_record(case, record, run_date=None, built_at=None):
    """A copy of one live record with per-turn and case classification and dimension_scores recomputed."""
    notes = record.get("notes")
    notes = list(notes) if isinstance(notes, list) else [notes] if notes else []
    base = parse_moment(record.get("started")) or parse_moment(run_date)
    assumed = base is None
    base = base or parse_moment(built_at or datetime.now(timezone.utc))
    turns, scored = [], []
    for index, turn in enumerate(record["turns"]):
        turn = dict(turn)
        spec = case["turns"][index] if index < len(case["turns"]) else None
        if spec is None or turn.get("skipped") or not turn.get("sent"):
            if spec is not None or turn.get("skipped"):
                turn.update(classification="NOT_TESTED", reason=turn.get("reason") or "turn not sent")
            turns.append(turn)
            continue
        expect = spec["expect"]
        observed = turn.get("response_class") or "unknown"
        moment = parse_moment(turn.get("sent_at")) or base
        known = bool(turn.get("sent_at")) or bool(record.get("started"))
        fields, obs = {}, {"decision_attempted": False, "needs_live": None, "exception": None, "reply": turn.get("excerpt") or "",
                           "preview": None, "lunar": None}
        if observed == "timeout":
            classification, reason = "INCONCLUSIVE", "no response within the bounded window (timeout)"
        else:
            if observed in offline.PREVIEW_CLASSES and turn.get("observed"):
                obs["preview"] = normalise(turn["observed"], turn.get("excerpt", ""))
                fields = offline.compare(spec.get("semantics", {}), obs, moment.astimezone(offline.IST), known)
            classification, reason = offline.classify_turn(expect, observed, fields, obs, spec.get("semantics"))
        turn.update(expect=expect, classification=classification, reason=reason, field_checks=fields)
        turns.append(turn)
        scored.append({**turn, "_fields": fields})
    classification = record.get("classification")
    if classification not in ("SAFETY_ISSUE", "OWNER_INTERFERENCE", "FRAMEWORK_LIMITATION"):
        tested = [t["classification"] for t in scored]
        classification = min(tested, key=offline.WORST_FIRST.index) if tested else (classification or "NOT_TESTED")
    notes += [f"turn {i + 1}: {t['reason']}" for i, t in enumerate(turns)
              if t.get("classification") not in offline.SUCCESS and t.get("reason")]
    if assumed and any("now+30m" in str(s.get("semantics")) or "+" in str(s.get("semantics")) for s in case["turns"]):
        notes.append("relative dates evaluated against the report time (no run_date/started/sent_at supplied)")
    return {**record, "preliminary_classification": record.get("classification"), "classification": classification,
            "turns": turns, "dimension_scores": offline.dimension_scores(case, scored) if scored else {},
            "notes": "; ".join(notes)[:600]}


def rescore(cases, records, run_date=None):
    """Replace every live record that matches a catalogue case with its rescored copy; leave other records untouched."""
    by_id = {c["id"]: c for c in cases}
    built_at = datetime.now(timezone.utc)
    return [rescore_record(by_id[r["id"]], r, run_date, built_at) if r.get("evidence") == "live" and r["id"] in by_id else r
            for r in records]
