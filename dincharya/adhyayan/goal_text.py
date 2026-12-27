"""Reads the deadline, level and weekly time of a goal, from a command or from the answer to a question."""
from calendar import monthrange
from datetime import date
import re

from dincharya.lunar_intent import Clarify

MONTHS = "January February March April May June July August September October November December".split()
_HINDI = "जनवरी फरवरी|फ़रवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर|सितम्बर अक्टूबर|अक्तूबर नवंबर|नवम्बर दिसंबर|दिसम्बर".split()
_NUMBER = {name.lower(): i for i, full in enumerate(MONTHS, 1) for name in (full, full[:3])}
_NUMBER.update({"sept": 9, **{name: i for i, names in enumerate(_HINDI, 1) for name in names.split("|")}})
_MONTH = "(?:" + "|".join(sorted(map(re.escape, _NUMBER), key=len, reverse=True)) + r")(?![\w\u0900-\u097f])\.?"
_UNIT = r"(?:hours?|hrs?|h|minutes?|mins?|घंटे|घंटा|ghante|ghanta|मिनट)"
# In "31 December, 10 hours a week" the 10 is not a year.
_YEAR = rf"(?:['’]?\d{{4}}|['’]?\d{{2}})(?!\d)(?!(?:\.\d+)?\s*{_UNIT}(?!\w))"
_DAY = r"\d{1,2}(?:\s*(?:st|nd|rd|th))?(?!\d)"
_NUMERIC = r"\d{4}[-/.]\d{1,2}[-/.]\d{1,2}(?!\d)|\d{1,2}([-/.])\d{1,2}[-/.](?:\d{4}|\d{2})(?!\d)"
_WORDS = (rf"(?:the\s+)?{_DAY}(?:\s+of)?[\s-]*{_MONTH}(?:[\s,-]*{_YEAR})?|{_MONTH}\s*(?:the\s+)?{_DAY}(?:(?:\s*,\s*|\s+){_YEAR})?")
_END = rf"(?:the\s+)?(?:end\s+of\s+)?{_MONTH}[\s,]*{_YEAR}"
_DATE = "(?:(?:(?:mon|tues?|wed(?:nes)?|thu(?:rs)?|fri|sat(?:ur)?|sun)(?:day)?,?\\s+)?(?:" + _WORDS + ")|" + _NUMERIC.replace("([-/.])", "[-/.]") + "|" + _END + ")"
_BY = r"(?:(?:on\s+or\s+before|no\s+later\s+than|by|before|until|till|deadline(?:\s+is|\s*:)?|target(?:\s+date)?(?:\s+is|\s*:)?)\s*)"
_NOTHING = r"(?:(?:there\s+is\s+)?(?:no|without)\s+(?:a\s+|any\s+)?(?:deadline|end\s+date|target\s+date)|(?:koi|कोई)\s+(?:deadline|समय\s*सीमा)\s+(?:nahi|nahin|नहीं)(?:\s+(?:hai|है))?)"
_LEVEL = (r"(?:(?:i\s+am|i['’]?m|main|मैं)\s+)?(?:(?:an?|at|as)\s+)?(?:(?:complete|total|absolute)\s+)?"
          r"(?P<level>beginner|intermediate|advanced|any|शुरुआती)(?:\s+level|\s+hoon|\s+hun|\s+हूँ)*")
_WEEK = r"(?:\s*(?:(?:a|per|each|every|/|in\s+a|har|हर)\s*(?:week|wk|hafte|हफ्ते|सप्ताह)|weekly)(?!\w))"
_AMOUNT = rf"(?P<amount>\d+(?:\.\d+)?)\s*(?P<unit>{_UNIT})"
_TIME = (rf"(?:(?:about|around)\s+)?(?:{_AMOUNT}(?:\s*(?:and\s+)?(?P<extra>\d+)\s*(?:minutes?|mins?|m|मिनट))?{_WEEK}|"
         r"(?:weekly|per\s+week|har\s+hafte|हर\s+हफ्ते|hafte\s+me(?:in)?|हफ्ते\s+में)\s+"
         + _AMOUNT.replace("amount", "amount2").replace("unit", "unit2") + ")")
_FREE = r"(?:no|without\s+(?:a\s+)?)\s*(?:weekly\s+)?(?:time\s+)?limit(?:\s+(?:a|per)\s+week)?"
_TAG = r"(?P<tag>academic|career|language|spiritual|general)"
_AFTER = r"(?=$|[\s,;.!।])"
_ITEMS = tuple((name, re.compile(pattern + _AFTER, re.I)) for name, pattern in (
    ("no_date", _NOTHING), ("date", rf"{_BY}?(?P<date>{_DATE})(?:\s+(?:tak|तक))?"), ("level", _LEVEL), ("free", _FREE), ("time", _TIME), ("tag", _TAG)))
_ASKED = {"weekly_minutes": re.compile(rf"(?:about\s+|around\s+)?{_AMOUNT}{_AFTER}", re.I),
          "skill_level": re.compile(rf"(?P<level>none|not\s+sure){_AFTER}", re.I),
          "target_date": re.compile(rf"(?:no|none|never|nahi|नहीं){_AFTER}", re.I)}
_GAP = re.compile(r"[\s,;.!।]*(?:(?:and|aur|और|with)\s+)?")
# Words after "by" that mean a date, though not one that can be read.
DATED = re.compile(rf"\d|\b(?:today|tomorrow|tonight|next|end|week|month|year|summer|winter|spring|autumn|christmas|diwali)\b|{_MONTH}", re.I)


class DateQuestion(Clarify):
    """The date needs one more answer. `partial` waits for its year; `request` is the whole request without this date, whose
    place in it is `field`."""
    partial = request = None
    field = "target_date"


def _wrong(text, partial=None):
    error = DateQuestion(text)
    error.partial = partial
    return error


def tidy(text):
    """`text` without the punctuation that ends a sentence. "Ph.D." and an address keep their last full stop."""
    text = re.sub(r"\s+", " ", text).strip()
    while text and text[-1] in ".!।, " and not (text[-1] == "." and "." in text.split()[-1].rstrip(".")):
        text = text[:-1]
    return text


def read_date(raw, today):
    """The date in `raw`. Never a guess: a missing year, or a day that could be a month, is a DateQuestion."""
    raw = re.sub(r"^(?:mon|tues?|wed(?:nes)?|thu(?:rs)?|fri|sat(?:ur)?|sun)(?:day)?,?\s+", "", tidy(raw), flags=re.I)
    day = month = year = None
    if match := re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", raw):
        year, month, day = map(int, match.groups())
    elif match := re.fullmatch(r"(\d{1,2})([-/.])(\d{1,2})\2(\d{4}|\d{2})", raw):
        day, month, year = int(match[1]), int(match[3]), match[4]
        if day <= 12 and month <= 12 and day != month:
            raise _wrong(f"Is that {day} {MONTHS[month-1]} or {month} {MONTHS[day-1]}? Please write the month as a word, "
                         f"for example {day} {MONTHS[month-1]} {year if len(year) == 4 else '20' + year}.")
        if month > 12:
            day, month = month, day
    elif match := re.fullmatch(rf"(?:the )?(\d{{1,2}})(?: ?(?:st|nd|rd|th))?(?: of)?[ -]*({_MONTH})(?:[ ,-]*({_YEAR}))?", raw, re.I):
        day, month, year = int(match[1]), match[2], match[3]
    elif match := re.fullmatch(rf"({_MONTH}) ?(?:the )?(\d{{1,2}})(?: ?(?:st|nd|rd|th))?(?:[ ,]+({_YEAR}))?", raw, re.I):
        day, month, year = int(match[2]), match[1], match[3]
    elif match := re.fullmatch(rf"((?:the )?end of )?({_MONTH})[ ,]*({_YEAR})", raw, re.I):
        month, year = _NUMBER[match[2].rstrip(".").lower()], match[3].strip("'’")
        if not match[1] or len(year) != 4 or not 1 <= int(year) <= 9999:
            raise _wrong(f"Which day in {MONTHS[month-1]}? For example, 15 {MONTHS[month-1]} {today.year + 1}.")
        day = monthrange(int(year), month)[1]
    if day is None:
        raise _wrong("Which full date did you mean? Try 30 June 2028.")
    if isinstance(month, str):
        month = _NUMBER[month.rstrip(".").lower()]
    if not isinstance(year, int):
        year = (year or "").strip("'’")
    if not isinstance(year, int) and len(year) != 4:
        nearest = next((y for y in range(today.year, min(today.year + 9, 10000)) if 1 <= month <= 12
                        and 1 <= day <= monthrange(y, month)[1] and date(y, month, day) >= today), None)     # with the next leap day
        if nearest is None:
            raise _wrong("Which full date did you mean? Try 30 June 2028.")
        raise _wrong(f"Which year did you mean? For example, {day} {MONTHS[month-1]} {nearest}.", f"{day} {MONTHS[month-1]}")
    try:
        result = date(int(year), month, day)
    except ValueError:
        raise _wrong(f"{raw} is not in the calendar. Which full date did you mean? Try 30 June 2028.") from None
    if result < today:
        raise _wrong(f"{result.day} {MONTHS[result.month-1]} {result.year} is in the past. Which date from today onward works? "
                     f"Try {today.day} {MONTHS[today.month-1]} {today.year + 1}.")
    return result


def _minutes(amount, unit, extra=None):
    value = float(amount) * (60 if unit.lower()[0] in "hgघ" else 1) + int(extra or 0)
    if value != int(value) or not 1 <= value <= 7 * 1440:
        raise Clarify("How much time per week? Try 4 hours a week.")
    return int(value)


def read_details(text, today, asked=None):
    """({field: value}, the open question about the date or None) when every word of `text` is a detail of a goal, else None.
    `asked` is the field of the open question: its answer may be shorter."""
    given, question, position = {}, None, _GAP.match(text).end()
    while position < len(text):
        for name, pattern in (*_ITEMS, (None, _ASKED.get(asked))):
            match = pattern and pattern.match(text, position)
            if match and match.end() > position:
                break
        else:
            return None
        found = match.groupdict()
        if name == "date":
            field, value = "target_date", None
            try:
                value = read_date(found["date"], today)
            except DateQuestion as error:
                question = error
        elif name == "no_date" or (name is None and asked == "target_date"):
            field, value = "target_date", None
        elif found.get("level"):
            level = found["level"].lower()
            field, value = "skill_level", {"शुरुआती": "beginner"}.get(level, level if level in ("beginner", "intermediate", "advanced") else None)
        elif name == "free":
            field, value = "weekly_minutes", None
        elif name == "tag":
            field, value = "domain_tag", found["tag"].lower()
        else:
            field, value = "weekly_minutes", _minutes(found.get("amount") or found["amount2"], found.get("unit") or found["unit2"], found.get("extra"))
        if field in given:
            raise Clarify("Which single value should I use? Try /learn Algebra, beginner, 4 hours a week.")
        given[field] = value
        position = _GAP.match(text, match.end()).end()
    if question:
        del given["target_date"]
    return (given, question) if given or question else None


def split_goal(raw, today):
    """(title, details, open date question): the longest run of details at the end. It starts after a comma, or with a date, a weekly
    time or a level. A level alone needs its comma, and so does a bare "no limit":
    "English advanced" and "Life without limit" are titles."""
    starts = re.compile(rf",|\s(?={_BY}\s*{_DATE}|{_NOTHING}|{_TIME}|(?=[^,]*\b(?:weekly|time|week)\b){_FREE}|{_LEVEL}\s)", re.I)
    for match in starts.finditer(raw):
        details = read_details(raw[match.start():], today)
        if details and (match[0] == "," or set(details[0]) != {"skill_level"} or details[1]):
            return raw[:match.start()].strip().rstrip(" ,;:–—-"), *details
    head, comma, rest = raw.partition(",")
    words = re.split(r"\s+by(?:\s+|$)", head, flags=re.I)
    if len(words) > 1 and (not words[-1] or DATED.search(words[-1])):
        read_date(words[-1], today)                     # says what is wrong with it
    if comma:
        unread = next((part.strip() for part in rest.split(",") if not read_details(part, today)), rest.strip())
        raise Clarify(f"I could not read “{unread[:60]}”. Try /learn Algebra by 30 June 2028, beginner, 4 hours a week.")
    return raw, {}, None
