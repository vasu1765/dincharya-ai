"""Side-effect-free proposal parser shared by development and beta previews."""
from dataclasses import asdict
from datetime import date, time, timedelta
import re

from dincharya.lunar_intent import Clarify, DIGITS, LUNAR, TITLE, parse_request

POLICIES = ("none", "at_start", "before_start", "before_and_at_start")
DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
DAY_ALIASES = ("सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार")
CIVIL = re.compile(r"^(?:schedule|मुझे|mujhe)\s+", re.I)
NOTIFICATION_EDIT = re.compile(
    r"(?:remind me|याद दिलाओ|yaad dilao)\s+(.+?)\s+(?:before|पहले|pehle)\s+(?:my |मेरी |meri )?(.+?)[.!।]?",
    re.I,
)
OFFSET = re.compile(r"([0-9]{1,5})\s*(minutes?|mins?|hours?|hrs?|days?|मिनट|घंटे|दिन|ghante|din)")
# Bounded at-start wording (REM-05); advance wording accepts before, in advance, ahead and early.
AT_START = frozenset(("at_start", "at start", "at the start", "at start time", "at the start time", "on time",
                      "when it starts", "शुरू होते ही", "shuru hote hi"))
UNIT = {"m": 1, "h": 60, "d": 1440, "म": 1, "घ": 60, "द": 1440, "g": 60}


def notification(text):
    """Explicit policy syntax shared by drafts and policy edits."""
    text = text.translate(DIGITS).strip().casefold()
    text = re.sub(r"\b(?:one|ek|एक)\s+", "1 ", text)
    if text in {"none", "no reminder", "don't remind me", "do not remind me", "याद मत दिलाओ", "yaad mat dilao"}:
        return []
    parts = re.split(r"\s*(?:,|\band\b|और|\baur\b)\s*", text)
    offsets = []
    for part in parts:
        if part in AT_START:
            offsets.append(0)
            continue
        match = OFFSET.fullmatch(re.sub(r"\s+(?:before|in advance|ahead|early|पहले|pehle)$", "", part))
        if not match:
            raise Clarify("Specify reminder offsets, at start, or none.")
        offset = int(match[1]) * UNIT[match[2][0]]
        if not 1 <= offset <= 10080:
            raise Clarify("Advance reminders must be 1 minute to 7 days before the activity.")
        offsets.append(offset)
    if len(offsets) != len(set(offsets)):
        raise Clarify("Each reminder time can be given only once.")
    if len(offsets) > 9:
        raise Clarify("Use at most nine distinct reminders.")
    return sorted(offsets)


def policy_name(offsets):
    return POLICIES[0 if not offsets else 1 if offsets == [0] else 3 if 0 in offsets else 2]


def clock_text(raw):
    match = re.fullmatch(r"([0-9]{1,2}):([0-9]{2})\s*(am|pm)?", raw.strip().casefold())
    if not match:
        raise Clarify("Give a time such as 06:30 or 6:30 AM.")
    hour, minute = int(match[1]), int(match[2])
    if match[3]:
        if not 1 <= hour <= 12:
            raise Clarify("Give a valid AM/PM time.")
        hour = hour % 12 + (12 if match[3] == "pm" else 0)
    try:
        return time(hour, minute).strftime("%H:%M")
    except ValueError:
        raise Clarify("Give a valid time.") from None



def civil_duration(raw):
    """Return the existing start syntax and an optional elapsed duration."""
    clock = r"[0-9]{1,2}(?::[0-9]{2})?\s*(?:am|pm)|[0-9]{1,2}:[0-9]{2}"
    bounds = re.fullmatch(rf"(.+?)\s+from\s+({clock})\s+to\s+({clock})", raw, re.I)
    duration = re.search(r"\s+(?:for|lasting|duration|के लिए|ke liye)\s+"
                         r"(one|ek|एक|[0-9]{1,4})\s*(minutes?|mins?|hours?|hrs?|मिनट|घंटे|घंटा|ghante|ghanta)$", raw, re.I)
    if bounds:
        def minutes(value):
            value = re.sub(r"^(\d{1,2})\s*([ap]m)$", r"\1:00 \2", value.strip(), flags=re.I)
            hour, minute = map(int, clock_text(value).split(":"))
            return hour * 60 + minute
        start, end = minutes(bounds[2]), minutes(bounds[3])
        if end <= start:
            raise Clarify("For an overnight appointment, give a start time and elapsed duration.")
        return f"{bounds[1]} at {start//60:02}:{start%60:02}", end - start
    if duration:
        amount = 1 if duration[1].casefold() in ("one", "ek", "एक") else int(duration[1])
        amount *= 60 if duration[2].casefold().startswith(("h", "घ", "g")) else 1
        if not 1 <= amount <= 1440:
            raise Clarify("Give a duration from one minute to 24 hours.")
        return raw[:duration.start()], amount
    return raw, None

EN_DAYS = "|".join(day + "s?" for day in DAYS)
ALL_DAYS = EN_DAYS + "|" + "|".join(DAY_ALIASES)
# Date, time, duration or recurrence words must never survive inside an unquoted title
# (word-bounded: "Nextcloud" is fine). Quote a title that really contains them.
_UNIT = r"(?:minutes?|mins?|hours?|hrs?|मिनट|घंटे|घंटा|ghante|ghanta)(?!\w)"
# Any token immediately before a duration unit ("15 minute", "seventy minute", "30-min", "पाँच मिनट").
DURATION_RESIDUE = re.compile(r"(?:\S[\s-]+|(?<=\d))" + _UNIT, re.I)
CLOCK_RESIDUE = re.compile(r"(?<!\w)[0-9]{1,2}(?::[0-9]{2})?\s*(?:am|pm)(?!\w)|(?<!\w)[0-9]{1,2}:[0-9]{2}(?!\w)|"
                           r"(?<!\w)at\s+[0-9]", re.I)
DATE_RESIDUE = re.compile(
    r"(?<!\w)(?:(?:next|this|अगले|agle)\s+(?:" + EN_DAYS + "|" + "|".join(DAY_ALIASES) + r")|today|tomorrow|"
    r"(?:the\s+)?day\s+after(?:\s+tomorrow)?|parso|परसों|(?:" + ALL_DAYS + r")|[0-9]{4}-[0-9]{2}-[0-9]{2}|"
    r"(?:each|every)\s+day|daily)(?!\w)"
    r"|(?<!\w)(?:next|this|the\s+day\s+after|day\s+after|अगले|agle)$", re.I)
QUOTED = re.compile(r'"[^"]*"|“[^”]*”')
RECURRENCE_MARKER = re.compile(r"(?<!\w)(?:every|each|weekly|daily|हर|har)(?!\w)", re.I)


class DefinitiveClarify(Clarify):
    """A parser clarification for recognised syntax; it must not be reinterpreted by the model fallback."""


def check_title_residue(name):
    """Reject date, weekday or duration words left in an unquoted title. Quoted text is the owner's own."""
    name = QUOTED.sub(" ", name).strip()
    if DURATION_RESIDUE.search(name):
        raise DefinitiveClarify("Give the duration as 'for 15 minutes'.")
    if CLOCK_RESIDUE.search(name) or DATE_RESIDUE.search(name):
        raise DefinitiveClarify("Give one activity, one date and one start time; the title still contains date "
                                "words. Put a title that contains them in quotes.")


def names_singular_weekday(text):
    """True when text (outside quotes) names a weekday without every/each/weekly/daily/plural wording."""
    folded = QUOTED.sub(" ", text).casefold()
    if (RECURRENCE_MARKER.search(folded) or re.search(r"(?<!\w)once\s+a\s+week(?!\w)", folded)
            or re.search(r"(?<!\w)(?:" + "|".join(DAYS) + r")s(?!\w)", folded)):
        return False
    return bool(re.search(r"(?<!\w)(?:" + "|".join(DAYS + DAY_ALIASES) + r")(?!\w)", folded))


def weekday_date(weekday, today, now, clock, rule):
    """Resolve a weekday word to one date (IST). Weeks are ISO Monday-Sunday.

    rule "soonest" (bare singular weekday): the first date with that weekday whose start time is still in
    the future; today counts if the time has not passed. rule "this": that weekday of the current ISO week
    (clarify if already past). rule "next": that weekday of the following ISO week.
    """
    passed = now is not None and clock <= now.strftime("%H:%M")
    if rule == "soonest":
        base = today + timedelta(days=1 if passed else 0)
        return base + timedelta(days=(weekday - base.isoweekday()) % 7)
    target = today - timedelta(days=today.isoweekday() - 1) + timedelta(days=weekday - 1)
    if rule == "next":
        return target + timedelta(days=7)
    if target < today or (target == today and passed):
        raise DefinitiveClarify("That day or time has already passed this week. Give a future date.")
    return target


def parse_recurring(text, today, now=None, *, civil_only=False):
    if not isinstance(text, str) or len(text) > 1200:
        raise Clarify("Send a short recurring activity.")
    # A semicolon explicitly separates the approval and notification clauses.
    chunks = [chunk.strip() for chunk in text.split(";")]
    raw = chunks[0].translate(DIGITS)
    mode, offsets = "automatic", []
    seen = set()
    for chunk in chunks[1:]:
        candidate = chunk.casefold()
        if candidate in {"automatic", "manual", "स्वचालित", "मैनुअल", "approve future years automatically"}:
            field = "mode"
            mode = "manual" if candidate in {"manual", "मैनुअल"} else "automatic"
        else:
            field = "notifications"
            offsets = notification(re.sub(r"^(?:notify|remind me|याद दिलाओ|yaad dilao)\s+", "", candidate))
        if field in seen:
            raise Clarify("Provide one approval mode and one notification clause.")
        seen.add(field)
    if civil_only and (LUNAR.search(raw) or re.search(
            r"(?:festival|ekadashi|purnima|amavasya|diwali|एकादशी|पूर्णिमा|अमावस्या|दिवाली)", raw, re.I)):
        raise Clarify("Lunar and festival scheduling is withheld in the personal beta.")
    if LUNAR.search(TITLE.sub("", raw)):
        from prototypes.panchang.recurrence import LunarRule

        if "notifications" not in seen and re.search(r"remind me|याद दिलाओ|yaad dilao", raw, re.I):
            offsets = [0]
        raw = re.sub(r"(?i)(?<!\d)([0-9]{1,2}(?::[0-9]{2})?\s*(?:AM|PM))(?!\w)",
                     lambda match: clock_text(re.sub(r"^(\d+)\s*([ap]m)$", r"\1:00 \2", match[1], flags=re.I)), raw)
        intent = parse_request(raw)
        if "annual_year" not in intent:
            raise Clarify("An annual lunar rule needs a start year and a named lunar month.")
        if not today.year <= intent["annual_year"] <= min(2099, today.year + 5):
            raise Clarify("Choose a start year within the next five years.")
        if intent["rule"]["intercalation"] == "both":
            raise Clarify("Choose ordinary or Adhika.")
        rule = LunarRule(**intent["rule"])
        return mode, offsets, dict(kind="lunar", purpose=intent["purpose"], rule=asdict(rule),
                                  year=intent["annual_year"], title=intent["title"], time=intent["time"])

    raw, duration = civil_duration(raw)
    if mode != "automatic":
        raise Clarify("Manual review is available for lunar annual rules.")
    match = re.fullmatch(
        r"(?:schedule|मुझे|mujhe)\s+(.+?)\s+"
        r"(every day|daily|रोज़|रोज|roz|हर दिन|har din|"
        r"(?:on\s+)?(?:(?:this|next)\s+)?(?:" + ALL_DAYS + r")|(?:(?:each|every|हर|har|weekly\s+on)\s+)(?:" + ALL_DAYS + r")|"
        r"(?:every year on|annually on|हर साल|har saal)\s+[0-9]{2}-[0-9]{2}|"
        r"(?:on|दिनांक|tareekh)\s+[0-9]{4}-[0-9]{2}-[0-9]{2})"
        r"(?:\s+(?:at|को|ko))?\s+([0-9]{1,2}:[0-9]{2}\s*(?:am|pm)?)(?:\s+(?:बजे|baje|IST))?"
        r"(?:,\s*but\s+don\x27t remind me\.?)?", raw, re.I)
    if not match:
        raise Clarify("Use a daily or weekly rule, every year on MM-DD, on YYYY-MM-DD, or an explicit annual lunar rule.")
    if re.search(r"don't remind me", raw, re.I) and offsets:
        raise Clarify("The request gives conflicting reminder preferences.")
    name, day, at = match.groups()
    if civil_only and re.search(r"(?<!\w)(?:every|daily|weekly|yearly|annually|har|हर|रोज|roz)(?!\w)|[0-9]{2}:[0-9]{2}", name, re.I):
        raise Clarify("Give one activity, one recurrence and one start time.")
    title = name.strip('"“” ')
    if not title or len(title) > 80 or any(not c.isprintable() for c in title):
        raise Clarify("Use a short activity title.")
    if re.fullmatch(r"(?:each|every|हर|har|this|next|weekly(?:\s+on)?)", name.strip(), re.I):
        raise DefinitiveClarify("Give the activity title.")
    check_title_residue(name)  # quotes still in place: quoted titles are exempt
    prefix = None
    if not re.search(r"\d", day):
        day = re.sub(r"^on\s+", "", day.casefold())
        found = re.match(r"(each|every|हर|har|this|next|weekly\s+on)\s+", day)
        prefix = found[1] if found else None
        day = day[found.end():] if found else day
        if day not in DAY_ALIASES and day.endswith("s"):
            if prefix in ("this", "next"):
                raise DefinitiveClarify("Use 'this/next Friday' for one appointment or 'every Friday' for a weekly rule, not both.")
            day, prefix = day[:-1], prefix or "plural"  # "Fridays" is an explicit weekly rule
    weekday = (DAYS.index(day)+1 if day in DAYS else DAY_ALIASES.index(day)+1 if day in DAY_ALIASES else None)
    start = today
    if now is not None and clock_text(at) <= now.strftime("%H:%M"):
        start += timedelta(days=1)
    once_weekday = bool(weekday) and prefix in (None, "this", "next")
    if once_weekday:  # singular weekday: exactly one appointment, never a silent weekly rule
        start = weekday_date(weekday, today, now, clock_text(at), prefix or "soonest")
    elif weekday:
        start += timedelta(days=(weekday-start.isoweekday()) % 7)
    civil = dict(calendar_system="gregorian", frequency="once" if once_weekday else "weekly" if weekday else "daily",
                 interval_count=1, start_date=start.isoformat())
    if weekday and not once_weekday:
        civil["weekdays"] = [weekday]
    elif day.split()[-1].count("-") == 2:
        try:
            eligible = date.fromisoformat(day.split()[-1])
        except ValueError:
            raise Clarify("Give a valid Gregorian date.") from None
        if eligible < start:
            raise Clarify("Give a future appointment time.")
        civil.update(frequency="once", start_date=eligible.isoformat())
    elif re.search(r"\d", day):
        month, month_day = map(int, day.split()[-1].split("-"))
        try:
            date(2000, month, month_day)
        except ValueError:
            raise Clarify("Give a valid Gregorian month and day.") from None
        for year in range(start.year, start.year + 9):
            try:
                eligible = date(year, month, month_day)
            except ValueError:  # February 29 in a common year.
                continue
            if eligible >= start:
                break
        civil.update(frequency="yearly", start_date=eligible.isoformat(), months=[month], month_days=[month_day])
    desired = dict(title=title, timezone="Asia/Kolkata", start_time=clock_text(at), recurrence_rule=civil)
    if duration is not None:
        if date.fromisoformat(civil["start_date"]) > today + timedelta(days=400):
            raise Clarify("The first duration block must fall within the 400-day scheduling horizon.")
        desired["duration_minutes"] = duration
    return mode, offsets, dict(kind="gregorian", desired=desired)
