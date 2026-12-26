"""Bounded deterministic wording for version-one Gregorian requests."""
from datetime import date, datetime, timedelta
import re

from dincharya.gregorian import GregorianRecurrence, ORDINALS, WEEKDAYS
from dincharya.lunar_intent import Clarify, DIGITS, LUNAR, TITLE


_ALIASES = {"daily": (1, "day"), "weekly": (1, "week"), "fortnightly": (2, "week"),
            "monthly": (1, "month"), "quarterly": (3, "month"), "half-yearly": (6, "month"),
            "yearly": (1, "year"), "annually": (1, "year")}
_NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
            "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12}
_WEEKDAYS = {name.casefold(): n for n, name in enumerate(WEEKDAYS)}
_ORDINALS = {name: n for n, name in ORDINALS.items()}
_NUMBER = rf"[0-9]{{1,10}}|{'|'.join(_NUMBERS)}"
_UNITS = "day|week|month|year"
_CADENCE = rf"every\s+(?:(?:{_NUMBER})\s+)?(?:calendar\s+)?(?:{_UNITS})s?\b|" + "|".join(_ALIASES)
_SELECTOR = r"on\s+(?:the\s+)?"
_CLOCK = r"(?:[0-9]{1,2}(?::[0-9]{2})?\s*[ap]m|[0-9]{1,2}:[0-9]{2})"
_DATE = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
_START = re.compile(r"^(?:please\s+)?(?:schedule|book|create|add|remind me)\s+", re.I)
_SIGNAL = re.compile(
    r"\s(?:bi-?monthly|fortnightly|monthly|quarterly|half-yearly|weekdays|weekends)(?=\s+(?:at|on|from|starting)\b|\s*(?:;|$))"
    r"|\severy\s+(?:(?:[+-]?[0-9]+(?:\.[0-9]+)?|[a-z]+)\s+)?(?:calendar\s+)?(?:months?|weeks?)\b"
    r"|\severy\s+(?:[+-]?[0-9]+(?:\.[0-9]+)?|[a-z]+)\s+(?:days?|years?|business days?)\b"
    r"|\s(?:starting|anchored|through|until)\s+(?:on\s+)?[0-9]{4}-"
    r"|\sfor\s+\d+\s+(?:occurrences?|times)\b|;\s*(?:clamp to month end|skip invalid dates)\b"
    r"|\s(?:every|each|weekly on)\s+(?:" + "|".join(_WEEKDAYS) + r")s?(?=\s*(?:,|\band\b))",
    re.I,
)
_TITHI = re.compile(r"\b(?:purnima|poornima|amavasya|ekadashi|dwadashi|dashami|navami|"
                    r"ashtami|saptami|shashthi|panchami|chaturthi|tritiya|dwitiya|pratipada|"
                    r"chaturdashi|trayodashi|paksha|maasa|adhika|vrat|festival)\b", re.I)


def gregorian_request(text):
    if not isinstance(text, str) or not _START.match(text):
        return False
    structural = _START.sub("", TITLE.sub("Activity",text).translate(DIGITS),count=1)
    return not (LUNAR.search(structural) or _TITHI.search(structural)) and bool(_SIGNAL.search(structural))


def _read_date(value):
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise Clarify("Give a valid Gregorian date in YYYY-MM-DD form.") from None


def _cadence(raw):
    if raw in _ALIASES:
        return _ALIASES[raw]
    match = re.fullmatch(rf"every\s+(?:({_NUMBER})\s+)?(?:calendar\s+)?({_UNITS})s?",raw)
    if not match:
        raise Clarify("Give one interval in days, weeks, calendar months or years.")
    count, unit = match.groups()
    if count is None:
        return 1, unit
    if count in _NUMBERS:
        return _NUMBERS[count], unit
    if len(count) > 10:
        raise Clarify("The recurrence interval is too large.")
    return int(count), unit


def _selectors(raw, unit):
    if not raw:
        return {}
    raw = re.sub(r"^on\s+", "", raw)
    parts = re.split(r"\s*,\s*(?:and\s+)?|\s+and\s+", raw)
    weekdays, days, ordinal = [], [], []
    last_day = False
    for part in parts:
        part = re.sub(r"^(?:the |days? )", "", part)
        if part in ("weekdays", "weekends"):
            weekdays.extend(range(5) if part == "weekdays" else (5, 6))
        elif part.rstrip("s") in _WEEKDAYS:
            weekdays.append(_WEEKDAYS[part.rstrip("s")])
        elif part in ("last day", "last calendar day"):
            last_day = True
        elif match := re.fullmatch(r"([0-9]{1,2})(st|nd|rd|th)?", part):
            n = int(match[1])
            suffix = "th" if 11 <= n % 100 <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
            if match[2] and match[2] != suffix:
                raise Clarify("Use valid calendar-day numbers.")
            days.append(n)
        elif match := re.fullmatch(r"(first|second|third|fourth|fifth|last) (\w+)", part):
            if match[2] not in _WEEKDAYS:
                raise Clarify("Give an ordinal and a named weekday, such as fifth Friday.")
            ordinal.append((_ORDINALS[match[1]], _WEEKDAYS[match[2]]))
        else:
            raise Clarify(f"Give selectors compatible with {unit} intervals, joined by commas or and.")
    return dict(weekdays=tuple(weekdays), month_days=tuple(days), ordinal_weekdays=tuple(ordinal), last_day=last_day)


def _rule_text(raw):
    for pattern in (
        rf"(?P<title>.+?)\s+{_SELECTOR}(?P<select>.+?)\s+of\s+(?P<freq>{_CADENCE})",
        rf"(?P<title>.+?)\s+(?P<freq>{_CADENCE})(?:\s+on\s+(?P<select>.+))?",
        r"(?P<title>.+?)\s+(?:on\s+)?(?P<freq>weekdays|weekends)",
        r"(?P<title>.+?)\s+(?:every|each|weekly on)\s+(?P<select>.+)",
    ):
        found = re.fullmatch(pattern, raw, re.I)
        if found:
            title = found["title"].strip()
            quoted = TITLE.fullmatch(title)
            if not quoted and _SIGNAL.search(title):
                raise Clarify("Give one activity and one recurrence interval.")
            title = next(x for x in quoted.groups() if x is not None) if quoted else title
            fields = found.groupdict()
            cadence = (fields.get("freq") or "weekly").casefold()
            if cadence in ("weekdays", "weekends"):
                return title, 1, "week", cadence
            n, unit = _cadence(cadence)
            return title, n, unit, (fields.get("select") or "").casefold()
    raise Clarify("Give an interval and time, such as Schedule check-in every 2 weeks on Monday at 09:00.")


def parse_gregorian(text, today, now):
    from dincharya.local_intent import REFUSED, refuses
    from dincharya.recurring_intent import civil_duration, clock_text, notification

    raw = text.translate(DIGITS).strip()
    body, *clauses = [chunk.strip() for chunk in raw.split(";")]
    body = _START.sub("", body, count=1)
    if re.search(r"\bbi-?monthly\b", TITLE.sub("", body), re.I):
        raise Clarify("Does bimonthly mean twice per month or every two months? Give the interval and days explicitly.")
    fields = {}
    offsets = [0] if re.match(r"^(?:please\s+)?remind me\s", raw, re.I) else []
    explicit_offsets = offsets == [0]
    point = False

    def remember(field, value):
        if field in fields:
            raise Clarify(f"Give only one {field}.")
        fields[field] = value

    def clause(value):
        nonlocal offsets, explicit_offsets, point
        if match := re.fullmatch(rf"(?:starting|anchored)(?: on)? ({_DATE})", value):
            remember("anchor", _read_date(match[1]))
        elif match := re.fullmatch(rf"(?:until|through) ({_DATE})(?: inclusive)?", value):
            remember("end date", _read_date(match[1]))
        elif match := re.fullmatch(r"for ([0-9]{1,10}) occurrences?", value):
            remember("occurrence count", int(match[1]))
        elif value in ("clamp to month end", "skip invalid dates"):
            remember("short-month policy", value.split()[0])
        elif value == "point":
            remember("point", True)
            point = True
        elif re.search(r"\b(times?|occurrences?)\b", value):
            raise Clarify("State the limit as a number of scheduled occurrences, for example for 5 occurrences.")
        else:
            remember("reminder clause", True)
            offsets = notification(re.sub(r"^(?:notify|remind me)\s+", "", value))
            explicit_offsets = True

    suffix = re.compile(rf"\s+((?:starting|anchored)(?: on)? {_DATE}|(?:until|through) {_DATE}(?: inclusive)?"
                        r"|for [0-9]{1,10} occurrences?|clamp to month end|skip invalid dates)$", re.I)
    while match := suffix.search(body):
        clause(match[1].casefold())
        body = body[:match.start()]
    for value in clauses:
        clause(value.casefold())
    if re.search(r"\bfor\s+[0-9]+\s+times\b", body, re.I):
        raise Clarify("State the limit as a number of scheduled occurrences, for example for 5 occurrences.")
    body, duration = civil_duration(body)
    if point and duration is not None:
        raise Clarify("Choose a point appointment or an explicit duration.")
    match = re.fullmatch(rf"(.+?)\s+at\s+({_CLOCK})(?:\s+IST)?", body, re.I)
    if not match:
        raise Clarify("Give one start time in IST, such as at 09:00 or at 9 AM.")
    clock_raw = re.sub(r"^(\d{1,2})\s*([ap]m)$", r"\1:00 \2", match[2].strip(), flags=re.I)
    clock = clock_text(clock_raw)
    if refuses(raw):
        raise Clarify(REFUSED)
    title, interval, unit, raw_selectors = _rule_text(match[1])
    if not 1 <= len(title) <= 80 or not title.isprintable():
        raise Clarify("Give a short activity name.")
    start = today + timedelta(days=now is not None and clock <= now.strftime("%H:%M"))
    try:
        rule = GregorianRecurrence(fields.get("anchor", start), unit, interval, **_selectors(raw_selectors, unit),
                                   invalid_date=fields.get("short-month policy"), until=fields.get("end date"),
                                   count=fields.get("occurrence count"))
    except ValueError as error:
        raise Clarify(str(error)) from None
    first = rule.first(start)
    if first is None:
        raise Clarify("The recurrence has no remaining future occurrence. Check its anchor and limit.")
    activity = dict(title=title, timezone="Asia/Kolkata", start_time=clock, recurrence_rule={
        "calendar_system": "gregorian", "frequency": "gregorian", "interval_count": interval,
        "start_date": first.isoformat(), "gregorian": rule.as_payload(), "summary": rule.summary(),
    }, explicit_offsets=explicit_offsets, explicit_point=point)
    if duration is not None:
        activity["duration_minutes"] = duration
    return "automatic", offsets, dict(kind="gregorian", desired=activity)


def preview_gregorian(update, owner, now):
    from dincharya.beta_preview import owner_message
    from dincharya.daily_review import IST

    message=owner_message(update,owner)
    if now.utcoffset() is None:
        raise ValueError("Timezone-aware clock required")
    stamp=message.get("date")
    local=now.astimezone(IST)
    # Signed live intake already enforces freshness. The payload time fixes the
    # local anchor wherever an accepted update is processed a second time.
    if type(stamp) is int and 0<stamp<=now.timestamp():
        local=datetime.fromtimestamp(stamp,IST)
    _,offsets,spec=parse_gregorian(message["text"],local.date(),local)
    return {"activity":spec["desired"],"offset_minutes":offsets}
