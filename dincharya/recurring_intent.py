"""Side-effect-free proposal parser shared by development and beta previews."""
from dataclasses import asdict
from datetime import date, time, timedelta
import re

from dincharya.lunar_intent import Clarify, DIGITS, LUNAR, TITLE, parse_request

POLICIES = ("none", "at_start", "before_start", "before_and_at_start")
DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
DAY_ALIASES = ("सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार")
CIVIL = re.compile(r"^(?:schedule|मुझे|mujhe)\s+", re.I)
EN_WEEKDAYS = "|".join(day + "s?" for day in DAYS)
WEEKDAY = rf"(?:{EN_WEEKDAYS}|{'|'.join(DAY_ALIASES)})"
WEEKLY = r"each|every|weekly(?:\s+on)?|हर|har"
WEEKDAY_PREFIX = rf"this|next|{WEEKLY}"
WEEKDAY_CLAUSE = rf"(?:on\s+)?(?:(?:{WEEKDAY_PREFIX})\s+)?{WEEKDAY}"
CIVIL_SCHEDULE = re.compile(
    rf"(?:schedule|मुझे|mujhe)\s+(.+?)\s+"
    rf"(every day|daily|रोज़|रोज|roz|हर दिन|har din|{WEEKDAY_CLAUSE}|"
    r"(?:every year on|annually on|हर साल|har saal)\s+[0-9]{2}-[0-9]{2}|"
    r"(?:on|दिनांक|tareekh)\s+[0-9]{4}-[0-9]{2}-[0-9]{2})"
    r"(?:\s+(?:at|को|ko))?\s+([0-9]{1,2}(?::[0-9]{2}\s*(?:am|pm)?|\s*[ap]m))"
    r"(?:\s+(?:बजे|baje|IST))?(?:,\s*but\s+don\x27t remind me\.?)?", re.I)
CALENDAR_WORD = re.compile(r"festival|ekadashi|purnima|amavasya|diwali|janma?shtami|rama? ?navami|जन्माष्टमी|राम ?नवमी|एकादशी|पूर्णिमा|अमावस्या|दिवाली", re.I)
GREGORIAN_LABEL = " (Gregorian calendar)"


def gregorian_label(frequency):
    """OD-25: civil date-based recurrences state their Gregorian basis unconditionally, so a festival-named title
    can never be read as following the lunar festival date. Daily, weekly and one-off rules make no calendar-date claim."""
    return GREGORIAN_LABEL if frequency in ("yearly", "gregorian") else ""


LUNAR_TITLE_INTENT = re.compile(r"(?<!\w)(?:shukla|krishna)\s+ekadashi\b|"
                                r"\b(?:ekadashi|purnima|amavasya|diwali)\s+(?:puja|pooja|fast|vrat|observance)\b|"
                                r"\b(?:on|for)\s+(?:the\s+)?(?:lunar|tithi)\b", re.I)
DURATION_UNIT = r"minutes?|mins?|hours?|hrs?|मिनट|घंटे|घंटा|ghante|ghanta"
DURATION_QUANTITY = (r"zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
                     r"thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|"
                     r"forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|ek|एक|"
                     r"a|an|half|quarter|couple\s+of")
DURATION_RESIDUE = re.compile(
    rf"(?<!\w)(?:\d+(?:\.\d+)?[\s-]*|(?:{DURATION_QUANTITY})[\s-]+)(?:{DURATION_UNIT})(?!\w)", re.I)
DATE_RESIDUE = re.compile(
    rf"(?<!\w)(?:{WEEKDAY}|today|tomorrow|yesterday|parso|परसों|day\s+after|"
    r"every|each|weekly|bi-?weekly|fortnightly|alternate|other|daily|yearly|annually|"
    r"har|हर|रोज़?|roz|\d{4}-\d{2}-\d{2}|\d{1,2}:\d{2}|"
    r"\d{1,2}\s*[ap]m)(?!\w)|(?<!\w)(?:this|next|on|last|by|from|before|after)$", re.I)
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
            raise Clarify("Give reminder times such as 15 minutes before, at start or none.")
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
                         rf"(one|ek|एक|[0-9]{{1,4}})\s*({DURATION_UNIT})$", raw, re.I)
    if bounds:
        def minutes(value):
            value = re.sub(r"^(\d{1,2})\s*([ap]m)$", r"\1:00 \2", value.strip(), flags=re.I)
            hour, minute = map(int, clock_text(value).split(":"))
            return hour * 60 + minute
        start, end = minutes(bounds[2]), minutes(bounds[3])
        if end <= start:
            raise Clarify("For something that ends the next day, give a start time and a length, such as at 10 PM for 8 hours.")
        return f"{bounds[1]} at {start//60:02}:{start%60:02}", end - start
    if duration:
        amount = 1 if duration[1].casefold() in ("one", "ek", "एक") else int(duration[1])
        amount *= 60 if duration[2].casefold().startswith(("h", "घ", "g")) else 1
        if not 1 <= amount <= 1440:
            raise Clarify("Give a length from one minute to 24 hours.")
        return raw[:duration.start()], amount
    return raw, None

class DefinitiveClarify(Clarify):
    """Recognized civil input that must be clarified locally."""


NO_ACTIVITY = re.compile(r"(?:some|any)thing|(?:the )?thing|it|this|that|for|on|to|at|kuch|कुछ", re.I)
ALTERNATIVES = re.compile(r"(?<![\w\u0900-\u097f])(?:or|ya|या|either)(?![\w\u0900-\u097f])", re.I)


def check_title_residue(name):
    unquoted = TITLE.sub(" ", name).strip()
    if NO_ACTIVITY.fullmatch(unquoted):
        raise DefinitiveClarify("Which activity should I schedule? Send the request again with its name.")
    if ALTERNATIVES.search(unquoted):
        raise DefinitiveClarify("Which activity should I schedule? Give one activity, or quote the whole title.")
    if unquoted.casefold() == "on":
        raise DefinitiveClarify("Give the activity title.")
    if DURATION_RESIDUE.search(unquoted):
        raise DefinitiveClarify("Use 'for 15 minutes' for a length. Quote those words if they belong in the title.")
    if DATE_RESIDUE.search(unquoted):
        raise DefinitiveClarify("Give one activity, one date or recurrence, and one start time. Quote date words in the title.")


def names_singular_weekday(text):
    unquoted = TITLE.sub(" ", text)
    return (bool(re.search(rf"(?<!\w)(?:{'|'.join(DAYS + DAY_ALIASES)})(?!\w)", unquoted, re.I))
            and not re.search(rf"(?<!\w)(?:{WEEKLY}|once\s+a\s+week|{'|'.join(day + 's' for day in DAYS)})(?!\w)",
                              unquoted, re.I))


def calendar_word_in_civil_title(text):
    """Identify calendar words confined to the title of a structured civil command."""
    from dincharya.feedback_intent import OBSERVANCE_TRADITION, OBSERVANCE_WINDOWS

    try:
        raw, _ = civil_duration(text.partition(";")[0].strip().translate(DIGITS))
    except Clarify:
        return False
    match = CIVIL_SCHEDULE.fullmatch(raw)
    return bool(match and (LUNAR.search(match[1]) or CALENDAR_WORD.search(match[1]))
                and not OBSERVANCE_TRADITION.search(match[1])
                and not OBSERVANCE_WINDOWS.search(text)
                and not LUNAR_TITLE_INTENT.search(TITLE.sub(" ", match[1])))


def weekday_schedule(day, today, next_start):
    prefix, name = re.fullmatch(rf"(?:on\s+)?(?:({WEEKDAY_PREFIX})\s+)?({WEEKDAY})", day.casefold()).groups()
    weekly = name.endswith("s") or prefix not in (None, "this", "next")
    if name.endswith("s") and prefix in ("this", "next"):
        raise DefinitiveClarify("Use a singular weekday with 'this' or 'next'.")
    name = name.removesuffix("s")
    weekday = (DAYS.index(name) if name in DAYS else DAY_ALIASES.index(name)) + 1
    if prefix in ("this", "next"):
        start = today + timedelta(days=weekday - today.isoweekday() + (7 if prefix == "next" else 0))
        if start < next_start:
            raise DefinitiveClarify("Please give a future date. That day or time has already passed this week.")
    else:
        start = next_start + timedelta(days=(weekday - next_start.isoweekday()) % 7)
    return dict(frequency="weekly", weekdays=[weekday], start_date=start.isoformat()) if weekly else dict(
        frequency="once", start_date=start.isoformat())


def parse_recurring(text, today, now=None, *, civil_only=False, allow_calendar_title=False):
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
    civil_title = allow_calendar_title and calendar_word_in_civil_title(raw)
    if civil_only and not civil_title and (LUNAR.search(raw) or CALENDAR_WORD.search(raw)):
        raise Clarify("I couldn’t read that lunar date. I have no dates for festivals or fasts, but an ordinary Tithi works: name it "
                      "with a time, for example Schedule Puja every Shukla Ekadashi at 6 AM.")
    if not civil_title and LUNAR.search(TITLE.sub("", raw)):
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
    match = CIVIL_SCHEDULE.fullmatch(raw)
    if not match:
        raise Clarify("I couldn’t read the day and time. For example: Schedule Walk every day at 6:30 AM, or "
                      "Schedule Dentist on 2027-01-15 at 5 PM.")
    if re.search(r"don't remind me", raw, re.I) and offsets:
        raise Clarify("The request gives conflicting reminder preferences.")
    name, day, at = match.groups()
    check_title_residue(name)
    quoted = TITLE.fullmatch(name.strip())
    title = (quoted[0][1:-1] if quoted else name).strip()              # "Deep work" block keeps both marks
    if not title or len(title) > 80 or any(not c.isprintable() for c in title):
        raise Clarify("Use a short activity title.")
    clock = clock_text(re.sub(r"^(\d{1,2})\s*([ap]m)$", r"\1:00 \2", at, flags=re.I))
    start = today
    if now is not None and clock <= now.strftime("%H:%M"):
        start += timedelta(days=1)
    civil = dict(calendar_system="gregorian", frequency="daily",
                 interval_count=1, start_date=start.isoformat())
    if re.fullmatch(WEEKDAY_CLAUSE, day, re.I):
        civil.update(weekday_schedule(day, today, start))
    elif day.split()[-1].count("-") == 2:
        try:
            eligible = date.fromisoformat(day.split()[-1])
        except ValueError:
            raise Clarify("That date does not exist. Use a date such as 2027-01-15.") from None
        if eligible < start:
            raise Clarify("Give a future appointment time.")
        civil.update(frequency="once", start_date=eligible.isoformat())
    elif re.search(r"\d", day):
        month, month_day = map(int, day.split()[-1].split("-"))
        try:
            date(2000, month, month_day)
        except ValueError:
            raise Clarify("That month and day do not exist. Use MM-DD, such as 07-15.") from None
        for year in range(start.year, start.year + 9):
            try:
                eligible = date(year, month, month_day)
            except ValueError:  # February 29 in a common year.
                continue
            if eligible >= start:
                break
        civil.update(frequency="yearly", start_date=eligible.isoformat(), months=[month], month_days=[month_day])
    desired = dict(title=title, timezone="Asia/Kolkata", start_time=clock, recurrence_rule=civil)
    if duration is not None:
        if date.fromisoformat(civil["start_date"]) > today + timedelta(days=400):
            raise Clarify("With a length, the first date must be within the next 400 days.")
        desired["duration_minutes"] = duration
    return mode, offsets, dict(kind="gregorian", desired=desired)
