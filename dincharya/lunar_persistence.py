"""Typed wire contract for reviewed, synthetic Delhi lunar forecast bundles."""
from datetime import date
import hashlib
import json
from pathlib import Path
import re

from dincharya.lunar_intent import Clarify, FIELDS, printable
from dincharya.recurring_intent import clock_text, notification

MAX_ARTIFACT = 65536
ENGINE_FILES = (
    "astronomy.py", "calendar-references.json", "ephemeris.json", "guarded.py",
    "investigation.py", "month-references.json", "projection.py", "recurrence.py",
    "reference_policy.py", "references.json", "requirements.txt", "research-references.json",
)
DISPOSITIONS = {"selected", "repeated_selected", "skipped", "repeated", "guarded", "unsupported"}


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def digest(value):
    return hashlib.sha256(value).hexdigest()


def engine_digest(root):
    pins = {name: digest((root / name).read_bytes()) for name in ENGINE_FILES}
    return digest(canonical(pins).encode("ascii"))


def _object(value, fields):
    if type(value) is not dict or value.keys() != set(fields.split()):
        raise ValueError("unexpected profile fields")


def _date(value):
    if type(value) is not str or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("invalid civil date")
    return date.fromisoformat(value)


def validate_bundle(raw, *, expected_digest, engine_root: Path, source_manifest: bytes):
    """Validate exact reviewed bytes and return the decoded synthetic artifact."""
    if type(raw) is not bytes or len(raw) > MAX_ARTIFACT or digest(raw) != expected_digest:
        raise ValueError("profile digest or size mismatch")
    bundle = json.loads(raw)
    if raw != canonical(bundle).encode("ascii"):
        raise ValueError("profile encoding is not canonical")
    _object(bundle, "version scope engine_sha256 source_sha256 location timezone guard_seconds "
                    "publisher_seconds sunrise_models first end rule forecasts")
    if (type(bundle["version"]) is not int or bundle["version"] != 1
            or bundle["scope"] != "synthetic" or bundle["location"] != "delhi"
            or bundle["timezone"] != "Asia/Kolkata" or type(bundle["guard_seconds"]) is not int
            or bundle["guard_seconds"] != 300
            or type(bundle["publisher_seconds"]) is not int or bundle["publisher_seconds"] != 90
            or bundle["sunrise_models"] != ["upper_limb_50", "pac_47_hypothesis"]
            or bundle["engine_sha256"] != engine_digest(engine_root)
            or bundle["source_sha256"] != digest(source_manifest)):
        raise ValueError("unreviewed profile pins or scope")
    first, end = _date(bundle["first"]), _date(bundle["end"])
    if not date(1901, 1, 1) <= first < end <= date(2100, 1, 1) or (end - first).days > 730:
        raise ValueError("unbounded profile window")
    rule = bundle["rule"]
    _object(rule, "frequency ordinal month convention intercalation repeated birth_basis")
    if (rule["frequency"] not in ("monthly", "annual")
            or type(rule["ordinal"]) is not int or not 1 <= rule["ordinal"] <= 30
            or (rule["month"] is None) != (rule["frequency"] == "monthly")
            or rule["month"] is not None and (type(rule["month"]) is not str or rule["month"] not in FIELDS["month"])
            or rule["convention"] not in ("amanta", "purnimanta")
            or rule["intercalation"] not in ("ordinary", "adhika", "both")
            or rule["repeated"] not in ("review", "first", "last")
            or rule["birth_basis"] not in ("explicit_rule", "instant", "sunrise")):
        raise ValueError("unadmitted rule")
    rows = bundle["forecasts"]
    if type(rows) is not list or not 1 <= len(rows) <= 64:
        raise ValueError("invalid forecast count")
    cycles, dates = set(), set()
    for row in rows:
        _object(row, "cycle month intercalation anchor status day margin_seconds")
        cycle, status = row["cycle"], row["status"]
        anchor = _date(row["anchor"])
        if (type(cycle) is not int or not -1300 <= cycle <= 1300 or cycle in cycles
                or type(row["month"]) is not str or row["month"] not in FIELDS["month"]
                or rule["month"] not in (None, row["month"])
                or row["intercalation"] not in ("ordinary", "adhika")
                or rule["intercalation"] not in ("both", row["intercalation"])
                or type(status) is not str or status not in DISPOSITIONS or not first <= anchor < end):
            raise ValueError("duplicate, unknown or out-of-scope forecast")
        cycles.add(cycle)
        if status in ("selected", "repeated_selected"):
            day = _date(row["day"])
            margin = row["margin_seconds"]
            if (day != anchor or day in dates or type(margin) is not int or not 300 < margin <= 172800
                    or status == "repeated_selected" and rule["repeated"] == "review"):
                raise ValueError("invalid selected civil date or sunrise margin")
            dates.add(day)
        elif row["day"] is not None or row["margin_seconds"] is not None:
            raise ValueError("withheld forecast cannot select a date")
    return bundle


def parse_command(text):
    """An exact command selects an admitted profile. Its metadata comes from SQL."""
    core, *options = text.split(";")
    match = re.fullmatch(
        r"/lunar-rule ([0-9a-f]{64}) (first|auto) ([0-9]{2}:[0-9]{2}) ([^\n;]{1,80})",
        core.strip(), re.ASCII,
    )
    if not match:
        raise Clarify("Use /lunar-rule PROFILE first|auto HH:MM TITLE. Add duration or reminders after a semicolon.")
    profile, policy, clock, title = match.groups()
    clock = clock_text(clock)
    title = title.strip()
    if not title or not printable(title):
        raise Clarify("Use a plain appointment title.")
    duration, offsets = None, None
    for option in options:
        length = re.fullmatch(r"duration ([0-9]{1,4})", option.strip())
        if length:
            if duration is not None or not 1 <= int(length[1]) <= 1440:
                raise Clarify("Give one duration from 1 to 1440 minutes.")
            duration = int(length[1])
        else:
            if offsets is not None:
                raise Clarify("Give one reminder policy.")
            offsets = notification(option.strip())
    return profile, policy, clock, title, duration, offsets or []
