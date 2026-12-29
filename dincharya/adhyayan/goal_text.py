"""Reads the deadline, level and weekly time of a goal, from a command or from the answer to a question."""
from calendar import monthrange
from datetime import date, timedelta
import re

from dincharya.lunar_intent import Clarify
from dincharya.read_fields import NUMBERS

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
_COUNT = r"(?:\d+(?:\.\d+)?|half(?:\s+an?)?|aadha|आधा|an?|" + "|".join(sorted(map(re.escape, NUMBERS), key=len, reverse=True)) + ")"
# "In six months", "6 mahine mein", "end of next year": a deadline that counts from today.
_PERIOD = r"(?P<{0}>days?|din|दिन|weeks?|hafte|hafton|हफ्ते|हफ्तों|months?|mahine|mahino|mahinon|महीने|महीनों|years?|saal|साल)"
_SPAN = (rf"(?:(?:in|within)\s+(?:the\s+next\s+)?(?P<n1>{_COUNT})\s+{_PERIOD.format('p1')}(?:\s+time|\s+from\s+now)?|(?P<n2>{_COUNT})\s+{_PERIOD.format('p2')}\s+(?:from\s+now|me(?:in)?|में|ke\s+andar|के\s+अंदर|tak|तक)|"
         r"(?:by\s+|before\s+)?(?:the\s+)?end\s+of\s+(?P<which>this|the|next)\s+(?P<ending>year|month)|(?P<hindi>is|agle|इस|अगले)\s+(?P<ends>saal|mahine|साल|महीने)\s+(?:ke\s+(?:ant|end)|के\s+(?:अंत|आखिर))(?:\s+(?:tak|तक))?)")
SPAN = re.sub(r"\?P<\w+>", "?:", _SPAN)
DATED_UNTIL = rf"{_DATE}\s+(?:tak|तक)"
_LEVELS = {"beginner": r"(?:beginner|novice|newbie|new(?:\s+(?:to|at)\s+(?:this|it|that))?|(?:starting\s+)?from\s+(?:scratch|zero)|just\s+starting|naya|nayi|नया|नई|shuru\s+se|shuruaati|shuruati|शुरू\s+से|शुरुआत\s+से|शुरुआती|नौसिखिया)",
           "intermediate": r"(?:intermediate|medium|madhyam|मध्यम|(?:some|a\s+little)\s+(?:experience|knowledge)|know\s+the\s+basics|thoda\s+(?:bahut\s+)?aata\s+hai|थोड़ा\s+(?:बहुत\s+)?आता\s+है)",
           "advanced": r"(?:advanced|expert|experienced|अनुभवी|उन्नत)"}
_LEVEL = (r"(?:(?:i\s+am|i['’]?m|i\s+have|i(?=\s+know)|main|mai|मैं|mujhe|मुझे)\s+)?(?:(?:an?|at|as)\s+)?(?:(?:complete|completely|total|absolute|totally|bilkul|बिल्कुल|quite)\s+)?"
          rf"(?P<level>{'|'.join(_LEVELS.values())}|any)(?:\s+(?:level|learner|hoon|hun|hu|हूँ|हूं)(?!\w))*")
_WEEK = r"(?:\s*(?:(?:a|per|each|every|/|in\s+a|har|हर)\s*(?:week|wk|hafte|हफ्ते|सप्ताह)|weekly|hafte\s+me(?:in)?|हफ्ते\s+में)(?!\w))"
_DAILY = r"(?:(?:a|per|each|every|/|in\s+a|har|हर)\s*(?:day|din|दिन)|daily|roz|rozana|roj|रोज़?|रोज़|रोज़ाना|din\s+me(?:in)?|दिन\s+में)"
_AMOUNT = rf"(?P<amount>{_COUNT})\s*(?P<unit>{_UNIT})"
_TIME = (rf"(?:(?:about|around)\s+)?(?:{_AMOUNT}(?:\s*(?:and\s+)?(?P<extra>\d+)\s*(?:minutes?|mins?|m|मिनट))?(?:{_WEEK}|\s*(?P<daily>{_DAILY})(?!\w))|"
         rf"(?:weekly|per\s+week|har\s+hafte|हर\s+हफ्ते|hafte\s+me(?:in)?|हफ्ते\s+में|(?P<daily2>{_DAILY}))\s+"
         + _AMOUNT.replace("amount", "amount2").replace("unit", "unit2") + ")")
_FREE = r"(?:no|without\s+(?:a\s+)?)\s*(?:weekly\s+)?(?:time\s+)?limit(?:\s+(?:a|per)\s+week)?"
_TAG = r"(?P<tag>academic|career|language|spiritual|general)"
_AFTER = r"(?=$|[\s,;.!।])"
_ITEMS = tuple((name, re.compile(pattern + _AFTER, re.I)) for name, pattern in (
    ("no_date", _NOTHING), ("date", rf"{_BY}?(?P<date>{_DATE})(?:\s+(?:tak|तक))?"), ("span", _SPAN), ("level", _LEVEL), ("free", _FREE), ("time", _TIME), ("tag", _TAG)))
_ASKED = {"weekly_minutes": re.compile(rf"(?:about\s+|around\s+)?{_AMOUNT}{_AFTER}", re.I),
          "skill_level": re.compile(rf"(?P<level>none|not\s+sure){_AFTER}", re.I),
          "target_date": re.compile(rf"(?:no|none|never|nahi|नहीं){_AFTER}|(?P<n2>{_COUNT})\s+{_PERIOD.format('p2')}{_AFTER}", re.I)}
_GAP = re.compile(r"[\s,;.!।]*(?:(?:and|aur|और|with)\s+)?")
# Words after "by" that mean a date, though not one that can be read.
DATED = re.compile(rf"\d|\b(?:today|tomorrow|tonight|next|end|week|month|year|summer|winter|spring|autumn|christmas|diwali|deepavali|holi|dussehra|navratri|eid|yesterday|kal|parso)\b|{_MONTH}", re.I)
# A deadline that no detail could read, at the end of a title.
UNREAD_DATE = re.compile(r"\s+(?:in\s+)?(?:by|before|until|till)\s+(?P<by>\S.*)$|\s+(?:in\s+)?(?:the\s+)?(?:this|next|agle|is)\s+(?:week|month|year|summer|winter|hafte|mahine|saal)$", re.I)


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


# The time of a report: "40 min", "an hour", "1 hour 30 minutes", "aadha ghanta".
SPENT = rf"(?:{_COUNT}\s*{_UNIT}(?:\s*(?:and\s+)?\d+\s*(?:minutes?|mins?|मिनट))?|dedh\s+ghant[ae]|डेढ़\s+घंट[ाे]|an?\s+hour\s+and\s+a\s+half|one\s+and\s+a\s+half\s+hours?)"


def spent(text):
    """Minutes of a SPENT, or None when they are no whole number."""
    if re.search(r"dedh|डेढ़|and\s+a\s+half", text, re.I):
        return 90
    found = re.fullmatch(rf"({_COUNT})\s*({_UNIT})(?:\s*(?:and\s+)?(\d+)\s*\D+)?", text, re.I)
    value = found and in_minutes(found[1], found[2]) + int(found[3] or 0)
    return int(value) if value and value == int(value) else None


def count(word):
    word = word.casefold()
    if re.match(r"half|aadha|आधा", word):
        return 0.5
    return float(word) if word[0].isdigit() else 1 if word in ("a", "an") else NUMBERS[word]


def in_minutes(amount, unit):
    return count(amount) * (60 if unit.lower()[0] in "hgघ" else 1)


def _from_today(found, today):
    """The date of "in six months" or "end of next year"."""
    if found["which"] or found["hindi"]:
        year = (found["ending"] or found["ends"]).casefold() in ("year", "saal", "साल")
        later = (found["which"] or found["hindi"]).casefold() in ("next", "agle", "अगले")
        months = 12 * later + 12 - today.month if year else int(later)
        day = 31
    else:
        number, unit, day = count(found["n1"] or found["n2"]), (found["p1"] or found["p2"]).casefold(), today.day
        if unit[0] in "dwhदह":
            return today + timedelta(days=round(number * (1 if unit[0] in "dद" else 7)))
        months = round(number * (12 if unit[0] in "ysस" else 1))
    year, month = divmod(today.year * 12 + today.month - 1 + months, 12)
    if year > 9999:
        raise Clarify("Which full date did you mean? Try 30 June 2028.")
    return date(year, month + 1, min(day, monthrange(year, month + 1)[1]))


def _minutes(amount, unit, extra=None, days=1):
    value = (in_minutes(amount, unit) + int(extra or 0)) * days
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
        elif name is None and found.get("n2"):                          # "6 mahine"
            field, value = "target_date", _from_today({**dict.fromkeys(("which", "hindi", "n1", "p1")), **found}, today)
        elif name == "no_date" or (name is None and asked == "target_date"):
            field, value = "target_date", None
        elif name == "span":
            field, value = "target_date", _from_today(found, today)
        elif found.get("level"):
            field, value = "skill_level", next((name for name, words in _LEVELS.items() if re.fullmatch(words, found["level"], re.I)), None)
        elif name == "free":
            field, value = "weekly_minutes", None
        elif name == "tag":
            field, value = "domain_tag", found["tag"].lower()
        else:
            field, value = "weekly_minutes", _minutes(found.get("amount") or found["amount2"], found.get("unit") or found["unit2"], found.get("extra"),
                                                       7 if found.get("daily") or found.get("daily2") else 1)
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
    raw = re.sub(rf"^({_DATE}\s+(?:tak|तक)|{SPAN})\s+(?!(?:tak|तक)(?!\w))(.+)$", r"\2, \1", raw, flags=re.I)       # "31 December 2028 tak Sanskrit"
    starts = re.compile(rf",|\s(?={_BY}\s*{_DATE}|{SPAN}(?!\w)|{_NOTHING}|{_TIME}|(?=[^,]*\b(?:weekly|time|week)\b){_FREE}|{_LEVEL}\s)", re.I)
    for match in starts.finditer(raw):
        details = read_details(raw[match.start():], today)
        if details and (match[0] == "," or set(details[0]) != {"skill_level"} or details[1]):
            title = raw[:match.start()].strip().rstrip(" ,;:–—-")
            if re.search(rf"{_BY}\s*{_DATE}", title, re.I):
                raise Clarify("Send one goal at a time, for example: I want to learn Algebra by 30 June 2028.")
            return re.sub(r"\s+for$", "", title, flags=re.I) if match[0] != "," else title, *details
    head, comma, rest = raw.partition(",")
    if (m := UNREAD_DATE.search(head)) and (m["by"] is None or DATED.search(m["by"])) or (m := re.search(r"\s+by$", head, re.I)):
        try:
            read_date(m.groupdict().get("by") or "", today)             # says what is wrong with it
        except DateQuestion as question:
            if comma or question.partial or not UNREAD_DATE.search(head):
                raise
            return head[:m.start()].strip(), {}, question               # the rest of the goal waits for the date
    if comma:
        unread = next((part.strip() for part in rest.split(",") if not read_details(part, today)), rest.strip())
        raise Clarify(f"I could not read “{unread[:60]}”. Try /learn Algebra by 30 June 2028, beginner, 4 hours a week.")
    return raw, {}, None
