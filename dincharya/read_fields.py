"""The day, repeat, time, length, reminders and activity of one sentence, in any order, in English, Hindi and Hinglish.

`read_dates` finds dates alone and is meant for every part of the bot. `read_fields` reads a whole scheduling sentence. A word
that nothing here understands is never dropped: it is part of the activity, or it is named in `Fields.unread`."""
from dataclasses import dataclass
from datetime import date, timedelta
import re

from dincharya.feedback_intent import OBSERVANCE
from dincharya.gregorian import ORDINALS
from dincharya.lunar_intent import LUNAR, TITLE, Clarify
from dincharya.plain_text import NO_REMINDER, QUOTE, REMEMBER, REMIND, USED, Sentence, whole
from dincharya.recurring_intent import CALENDAR_WORD, DAYS, weekday_schedule

MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december")
MONTH = "|".join(MONTHS)
_WORDS = (
    "one ek एक", "two do दो", "three teen tin तीन", "four char chaar चार", "five paanch panch पांच पाँच", "six chhah chhe chah cheh छह छः छ छे", "seven saat सात",
    "eight aath आठ", "nine nau नौ", "ten das दस", "eleven gyarah gyaarah ग्यारह", "twelve barah baarah बारह", "thirteen terah तेरह",
    "fourteen chaudah चौदह", "fifteen pandrah pandra पंद्रह पन्द्रह", "sixteen solah सोलह", "seventeen satrah सत्रह", "eighteen atharah अठारह",
    "nineteen unnees unnis उन्नीस", "twenty bees bis बीस", "ikkees इक्कीस", "baees बाईस", "teees तेईस", "chaubees चौबीस", "pachees pachchees पच्चीस",
    "chhabbees छब्बीस", "sattaees सत्ताईस", "atthaees अट्ठाईस", "untees उनतीस", "thirty tees तीस")
NUMBERS = {word: n for n, words in enumerate(_WORDS, 1) for word in words.split()}
NUMBERS.update({"thirty-five": 35, "paintees": 35, "पैंतीस": 35, "forty": 40, "chalis": 40, "chaalees": 40, "चालीस": 40, "forty-five": 45, "paintalis": 45,
                "पैंतालीस": 45, "fifty": 50, "pachas": 50, "pachaas": 50, "पचास": 50, "पचपन": 55, "sixty": 60, **{f"twenty-{word}": 20 + n for word, n in zip("one two three four five six seven eight nine".split(), range(1, 10))}, "saath": 60, "साठ": 60, "a": 1, "an": 1})
NUMBER = r"(?:\d{1,4}|" + "|".join(sorted((w for w in NUMBERS if len(w) > 2 or not w.isascii()), key=len, reverse=True)) + "|do|ek)"
HOUR = r"(?:\d{1,2}|" + "|".join(sorted((w for w, n in NUMBERS.items() if n <= 12 and w not in ("a", "an", "do")), key=len, reverse=True)) + r"|do(?= oclock))"
PERIOD = "morning|afternoon|evening|night|tonight"
WEEKDAY = "|".join(DAYS)
SHORT = {"mon": 0, "tue": 1, "tues": 1, "wed": 2, "thu": 3, "thur": 3, "thurs": 3, "fri": 4, "sat": 5, "sun": 6}
WEEKDAYS = rf"(?:{WEEKDAY}|{'|'.join(SHORT)})s?"


def number(word):
    if not word.isdigit() and word not in NUMBERS:
        raise Clarify("I couldn’t read the time. Write it like 5:30 PM.")
    return int(word) if word.isdigit() else NUMBERS[word]


CALENDAR_NAME = re.compile("|".join(p.pattern for p in (LUNAR, CALENDAR_WORD, OBSERVANCE)), re.I)


# -- dates -------------------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class DateRead:
    """One date in a text. `days` holds the dates it can mean: two when day and month can be swapped, none when it does not
    exist. `year` is None when no year was written. `start` and `end` are positions in the text."""
    days: tuple
    year: int | None
    start: int
    end: int


_DAY = r"(\d{1,2})(?:st|nd|rd|th)?"
WRITTEN = (re.compile(rf"(?<!\S)(?P<day>\d{{1,2}})(?:st|nd|rd|th)?(?: (?:of|ka|day|date))* (?P<month>{MONTH})(?:(?: ,)? (?P<year>(?:19|20)\d\d)(?!\S))?(?!\S)"),
           re.compile(rf"(?<!\S)(?P<month>{MONTH})(?: the)? (?P<day>\d{{1,2}})(?:st|nd|rd|th)?(?! (?:am|pm|oclock)(?!\S))(?:(?: ,)? (?P<year>(?:19|20)\d\d)(?!\S))?(?!\S)"))
ISO = re.compile(r"(?<!\S)((?:19|20)\d\d)[-/.](\d{1,2})[-/.](\d{1,2})(?!\S)")
NUMERIC = re.compile(r"(?<!\S)(\d{1,2})([/.-])(\d{1,2})\2((?:19|20)?\d\d)(?!\S)")


def a_date(year, month, day):
    try:
        return date(year, month, day)
    except ValueError:
        return None


def next_date(month, day, today):
    """The next such day from `today` on. 29 February waits for a leap year."""
    return next(filter(None, (found for year in range(today.year, today.year + 9) if (found := a_date(year, month, day)) and found >= today)), None)


def dates_in(plain, today):
    """(match, DateRead without positions) for each date written with a month or as numbers, in plain words."""
    found = []
    for pattern in WRITTEN:
        for m in pattern.finditer(plain):
            if any(m.start() < other.end() and other.start() < m.end() for other, *_ in found):
                continue
            month, day, year = MONTHS.index(m["month"]) + 1, int(m["day"]), m["year"] and int(m["year"])
            found.append((m, (a_date(year, month, day) if year else next_date(month, day, today),), year))
    for m in ISO.finditer(plain):
        found.append((m, (a_date(int(m[1]), int(m[2]), int(m[3])),), int(m[1])))
    for m in NUMERIC.finditer(plain):
        first, second, year = int(m[1]), int(m[3]), int(m[4]) + (2000 if len(m[4]) == 2 else 0)
        found.append((m, tuple(dict.fromkeys((a_date(year, second, first), a_date(year, first, second)))), year))
    return sorted(((m, tuple(filter(None, days)), year) for m, days, year in found), key=lambda item: item[0].start())


def read_dates(text, today):
    """Every date in `text`: "31st December 2028", "Dec 31, 2028", "31/12/2028", "2028-12-31", "३१ दिसंबर". A date without a
    year is the next one from `today` on. The caller decides what to do with none, two or a past day."""
    sentence, found = Sentence(text), []
    for m, days, year in dates_in(sentence.plain, today):
        words = [n for n, at in enumerate(sentence.at) if m.start() <= at < m.end()]
        found.append(DateRead(days, year, sentence.words[words[0]].start(), sentence.words[words[-1]].end()))
    return found


# -- what was read -----------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Fields:
    """What one sentence says about a schedule. None and () mean that it was not said."""
    title: str | None = None
    days: tuple = ()                # one date, or the dates it can mean
    repeat: str | None = None       # as the repeat grammar writes it, such as "every Monday"
    limits: tuple = ()              # "starting 2027-01-01", "until 2027-06-30", "for 5 occurrences"
    clocks: tuple = ()              # minutes after midnight: one, or the times it can mean
    period: str | None = None       # a part of the day without an hour
    minutes: int | None = None
    offsets: tuple | None = None
    notes: tuple = ()               # lines for the preview, such as "Kal = tomorrow"
    asked: bool = False             # the words ask for a schedule
    problem: str | None = None      # why it cannot be used, for the owner
    unread: str = ""                # words that belong to no field

    def request(self):
        """The same schedule as one exact command. A missing or doubtful part is left out."""
        title = self.title or ""
        # A title in quotes is never searched for other meanings. One with a festival or tithi stays open to the checks for those.
        plain = re.sub(r'["“”]', "", title)
        partly = plain != title and not TITLE.fullmatch(title)          # "Deep work" block: its marks belong to the name
        words = ["Schedule", plain if not title or CALENDAR_NAME.search(TITLE.sub("", title)) else f"“{re.sub('[“”]', chr(34), title)}”" if partly else f'"{plain}"']
        if self.repeat:
            words.append(self.repeat)
        elif len(self.days) == 1:
            words.append(f"on {self.days[0]}")
        if len(self.clocks) == 1:
            words.append("at " + clock(self.clocks[0]))
        elif self.clocks:
            words.append("at " + (f"{self.clocks[0] // 60 or 12}" if not self.clocks[0] % 60 else f"{self.clocks[0] // 60 or 12}:{self.clocks[0] % 60:02}"))
        if self.minutes:
            words.append(f"for {self.minutes} minutes")
        if self.repeat:
            words += self.limits
        tail = "" if self.offsets is None else "; " + (", ".join("at start" if n == 0 else f"{n} minutes before" for n in self.offsets) or "none")
        return " ".join(filter(None, words)) + tail


def clock(minutes):
    return f"{minutes // 60:02}:{minutes % 60:02}"


def short(minutes):
    """"5 PM", the label of an answer button."""
    hour = f"{minutes // 60 % 12 or 12}"
    return f"{hour}{f':{minutes % 60:02}' if minutes % 60 else ''} {'AM' if minutes < 720 else 'PM'}"


def which_time(clocks, period):
    """(question, times to offer) for a time that can mean two, or for a part of the day without an hour."""
    if clocks:
        return f"Is that {' or '.join(map(short, clocks))}?", clocks
    hours = {"morning": range(6, 12), "afternoon": range(12, 17), "evening": range(17, 23)}.get(period, range(18, 23))
    said = {"night": "at night", "tonight": "tonight"}.get(period, f"in the {period}")
    return f"What time {said}? Choose one, or type a time such as {short(hours[0] * 60 + 30)}.", [n * 60 for n in hours]


# -- lengths and reminders ---------------------------------------------------------------------------------------------
HALF = "half an|half a|half|aadha|aadhe|adha|adhe|आधा|आधे"
LENGTH = (rf"(?:(?:{HALF}) hour|(?:{NUMBER}|an?) and a half hour|(?:{NUMBER}|an?) hour and a half|dedh hour|dhai hour|(?:saade|sava|paune) {HOUR} hour|sava hour"
          rf"|(?:\d{{1,2}}\.\d|{NUMBER}|an?) hour(?: (?:and )?{NUMBER} minute)?|quarter (?:of an )?hour|(?:\d{{1,2}}\.\d|{NUMBER}|an?)(?: -)? minute)")
SPAN = rf"(?:{LENGTH}|(?:{NUMBER}|an?) (?:day|week))"
UNITS = {"minute": 1, "hour": 60, "day": 1440, "week": 7 * 1440}
FRACTIONS = {"saade": 30, "sava": 15, "paune": -15}


def span(words):
    """Minutes of a length such as "an hour and a half" or "saade teen ghante"."""
    words = words.replace(" - ", " ")
    unit = next(UNITS[w] for w in words.split() if w in UNITS)
    if "quarter" in words:
        return 15
    if re.match(rf"(?:{HALF}) ", words):
        return unit // 2
    first, *rest = words.split()
    if first in ("dedh", "dhai"):
        return 90 if first == "dedh" else 150
    if first in FRACTIONS:
        return (number(rest[0]) if rest[0] != "hour" else 1) * 60 + FRACTIONS[first]
    total = float(first) * unit if "." in first else number(first) * unit
    more = re.search(rf"hour (?:and )?({NUMBER}) minute", words)
    return round(total + (unit / 2 if "half" in words else 0) + (number(more[1]) if more else 0))


BEFORE = r"(?:before(?! (?:the|my|an?|\d|every|each|meeting|lunch|dinner)(?!\S))|earlier|early|ahead|in advance|prior)"
AHEAD = rf"(?:{SPAN}|{NUMBER})(?: (?:ka|before it))? {BEFORE}"
SEVERAL_AHEAD = rf"(?:{SPAN}(?: (?:,|and))+ )+{AHEAD}"
AT_START = (r"(?:(?:only )?(?:right )?(?:at|on) (?:the |its )?(?:start|beginning)(?: time)?(?: only)?|when it (?:starts|begins)|on time|(?:usi|उसी) (?:time|samay|waqt|समय|वक्त)(?: at)?|"
            r"(?:shuru|शुरू) (?:hote|होते) (?:hi|ही))")
HINDI_DO = r"(?: (?:do|dena|dijiye|dijiyega|karo|karna|kar|lagao|dilwana|दो|देना|दें|दीजिए|करना|करो|is))*"
JOIN = r"(?: (?:,|and|also|again|then|phir|फिर|bhi))*"
REMINDERS = (rf"(?:(?:and|,|;|also|with|please) )*(?:{REMIND}(?: (?:about it|of it|for it|me))? )?(?:an? {REMIND} )?(?:{AHEAD}|{AT_START})(?:{JOIN} (?:{REMIND} )?(?:{AHEAD}|{AT_START}))*"
             rf"(?: (?:{REMIND}){HINDI_DO})?")


def read_reminders(s):
    """Reminder times, () for none, or None when the sentence does not say."""
    if s.read(NO_REMINDER):
        return ()
    if found := s.find(SEVERAL_AHEAD):
        said = found[0].count("before") < len(whole(SPAN).findall(found[0]))
        if said:
            raise Clarify("Write each reminder with “before”, such as 1 day before, 1 hour before.")
    m = s.find(REMINDERS)
    if not m and s.find(rf"{REMIND} (?:me )?(?:in )?{SPAN}(?= [,.!]|$)"):
        raise Clarify("When should I remind you? Give the start time, and write the reminder as 5 minutes before.")
    if not m or not whole(rf"{AHEAD}|{AT_START}").search(m[0]):
        return None
    s.take(m)
    offsets = {0} if whole(AT_START).search(m[0]) else set()
    parts, unit = [p[0] for p in whole(AHEAD).finditer(m[0])], None
    for part in reversed(parts):
        found = whole(SPAN).search(part)
        unit = found[0].split()[-1] if found else unit
        offsets.add(span(found[0] if found else f"{part.split()[0]} {unit or 'minute'}"))
    if any(n > 7 * 1440 for n in offsets):
        raise Clarify("Advance reminders must be 1 minute to 7 days before the activity.")
    return tuple(sorted(offsets))


def read_length(s):
    if s.find(rf"for - (?:\d+) (?:minute|hour)"):
        raise Clarify("Give a length from one minute to 24 hours.")
    m = s.find(rf"(?:(?:for|lasting|duration)(?: about| around)? )?(?:the )?({LENGTH})(?: (?:ka (?:liye|lie|लिए)|ka|long))?(?! (?:later|before|earlier|from|ago|after))")
    if not m:
        return None
    s.take(m)
    minutes = span(m[1])
    if not 1 <= minutes <= 1440:
        raise Clarify("Give a length from one minute to 24 hours.")
    return minutes


# -- times -------------------------------------------------------------------------------------------------------------
BASE = (rf"(?:half past {HOUR}|(?:quarter|{NUMBER}(?: minute)?) (?:past|to) {HOUR}|(?:saade|sava|paune) {HOUR}|dedh|dhai|\d{{1,2}}[:.]\d\d|{HOUR} (?:fifteen|thirty|forty(?: - | |-)five)|{HOUR})")
NOT_A_TIME = rf"(?! (?:-|(?:and a half )?(?:minute|hour|day|week|month|year|times|occurrences|occurrence|person|people|date|{MONTH})(?!\S)))"
ORDER = rf"(?:oclock|am|pm|\d{{1,2}}:\d\d)(?: (?:{PERIOD}))?"          # the end of a time such as "5 baje"
AT = r"(?:(?:at|by|around|about|@|exactly|sharp) )*"
IN_PERIOD = rf"(?:(?:in the|in|at|this|ka|ko|early|late) )*(?:{PERIOD})(?: (?:ko|ka|at|time|ka time|in))*"
ONE = rf"(?:12 )?noon|{BASE}(?: oclock)?(?: (?:am|pm))?(?: oclock)?"
RANGE = rf"(?:from )?({ONE}) (?:to|until|-|–) ({ONE})(?: until)?|between ({ONE}) (?:and|to) ({ONE})|({ONE}) from ({ONE})(?: until)?"
HYPHEN = r"(?:(?:from|at) )?(\d{1,2}(?::\d\d)?)-(\d{1,2}(?::\d\d)? (?:am|pm|oclock))"
# How a time is recognised, the surest first. A bare number needs "at", "baje", AM or PM, or a part of the day beside it.
TIMES = (rf"{AT}(?P<t>{BASE}(?: oclock)? (?:am|pm)(?: oclock)?)", rf"{AT}(?P<t>(?:12 )?noon|midnight)", rf"{AT}(?P<t>{BASE} oclock)", rf"{AT}(?P<t>(?:\d{{3,4}}|\d{{1,2}}:\d\d) hour)", rf"(?:at|by) (?P<t>(?:[01]\d|2[0-3])[0-5]\d){NOT_A_TIME}",
         rf"{AT}(?P<t>\d{{1,2}}:\d\d|half past {HOUR}|quarter (?:past|to) {HOUR}|(?:saade|sava|paune) {HOUR})",
         rf"(?:at|by|around) (?P<t>{BASE}){NOT_A_TIME}")
HALVES = {"morning": (0, 12), "afternoon": (11, 18), "evening": (12, 24), "night": (18, 24), "tonight": (18, 24)}


def day_times(words, period):
    """The minutes after midnight that a time can mean: one, or two without AM, PM or a part of the day."""
    half = "am" if whole("am").search(words) else "pm" if whole("pm").search(words) else None
    words = whole("am|pm|oclock").sub("", words).strip()
    if words.endswith("noon"):
        return (720,)
    if words == "midnight":
        raise Clarify("Midnight can belong to either day. Give the date with 12:00 AM or 11:59 PM.")
    sure = False
    if m := re.fullmatch(r"(\d{1,2}):?(\d\d) hour|(\d\d)(\d\d)", words):
        hour, minute, sure = int(m[1] or m[3]), int(m[2] or m[4]), True
    elif m := re.fullmatch(r"(\d{1,2})[:.](\d\d)", words):
        hour, minute, sure = int(m[1]), int(m[2]), len(m[1]) == 2 and not half and not period
    elif m := re.fullmatch(rf"({HOUR}) (fifteen|thirty|forty.*)", words):
        hour, minute = number(m[1]), {"fifteen": 15, "thirty": 30}.get(m[2], 45)
    elif m := re.fullmatch(rf"half past ({HOUR})", words):
        hour, minute = number(m[1]), 30
    elif m := re.fullmatch(rf"(quarter|{NUMBER})(?: minute)? (past|to) ({HOUR})", words):
        past = 15 if m[1] == "quarter" else number(m[1])
        hour, minute = (number(m[3]), past) if m[2] == "past" else ((number(m[3]) - 2) % 12 + 1, 60 - past)
    elif words in ("dedh", "dhai"):
        hour, minute = (1, 30) if words == "dedh" else (2, 30)
    elif words.split()[:1] and words.split()[0] in FRACTIONS and len(words.split()) > 1:
        hour, minute = divmod(number(words.split()[1]) * 60 + FRACTIONS[words.split()[0]], 60)
        hour = hour or 12
    else:
        hour, minute = number(words), 0
    if hour > 23 or minute > 59 or half and not 1 <= hour <= 12:
        raise Clarify("Give a valid time such as 5:30 PM or 17:30.")
    if hour > 12 or hour == 0 or sure:
        return (hour * 60 + minute,)
    both = (hour % 12 * 60 + minute, hour % 12 * 60 + minute + 720)
    if half:
        found = (both[half == "pm"],)
        if period and not HALVES[period][0] * 60 <= found[0] < HALVES[period][1] * 60 and not (period in ("night", "morning") and half == "am"):
            raise Clarify("The time and the part of the day do not fit together. Give one time, such as 6 PM.")
        return found
    if period and hour == 12:
        if period in ("night", "tonight"):
            raise Clarify("Midnight can belong to either day. Give the date with 12:00 AM or 11:59 PM.")
        return (720 + minute,) if period == "afternoon" else both                # "subah 12 baje": midnight or noon?
    if period:
        first, last = HALVES[period]
        inside = tuple(n for n in both if first * 60 <= n < last * 60)
        return inside if len(inside) == 1 else both
    return both


def read_period(s, sure):
    """The part of the day, marked as read. Two of them stay unread, and are asked about. With a `sure` time elsewhere, a word
    such as "night" right after another unread word belongs to the title: "movie night tomorrow at 9 PM"."""
    found = [m for m in s.every(IN_PERIOD) if not (sure and "tonight" not in m[0] and re.search(r"[^\W\d_] $", s.free[:m.start()])
                                                   and not re.match(rf" {BASE}(?!\S)", s.free[m.end():]))]
    names = {whole(PERIOD).search(m[0])[0] for m in found}
    if len(names) != 1:
        return None
    for m in found:
        s.take(m)
    return names.pop()


def read_clock(s):
    """(times it can mean, length, part of the day). Several times stay unread."""
    if s.find(rf"{ORDER} (?:ka )?later|{ORDER} from (?:before|pehle)|{ORDER} until$|(?<!half )(?:after|before) (?:{BASE} (?:am|pm)|noon)") and not s.find(f"(?:{ONE}) (?:to|from|-) (?:{ONE})"):
        raise Clarify("Give one start time, such as at 5 PM. I can’t plan “before” or “after” a time.")
    beside = s.find(rf"(?:{IN_PERIOD} )(?P<t>{BASE}){NOT_A_TIME}") or s.find(rf"(?P<t>{BASE}) {IN_PERIOD}")
    period = read_period(s, s.find(TIMES[0]))
    for m in s.every(RANGE):
        first, last = m[1] or m[3] or m[5], m[2] or m[4] or m[6]
        if not whole(rf"am|pm|oclock|\d{{1,2}}:\d\d").search(m[0]) and not re.match("from|between", m[0]) and not period:
            continue
        s.take(m)
        return *read_range(first, last, period), period
    if m := s.read(HYPHEN):
        return *read_range(m[1], m[2], period), period
    until = s.read(rf"(?:until|ending at) ({ONE})|({ONE}) until")
    if until and not re.search(r"am|pm|oclock|:|noon", until[0]) and not period:
        raise Clarify("Give the end time with AM or PM, or a length such as for 1 hour.")
    for pattern in TIMES:
        found = s.every(pattern)
        if found:
            if len(found) > 1:
                raise Several("Give one activity, one date and one start time.")
            s.take(found[0])
            if until:
                return *read_range(found[0]["t"], until[1] or until[2], period), period
            return day_times(found[0]["t"], period), None, period
    if until:
        raise Clarify("Give a start time too, such as from 5 PM to 6 PM.")
    if beside and "•" not in s.free[slice(*beside.span("t"))]:
        s.take(beside, "t")
        return day_times(beside["t"], period), None, period
    return (), None, period


def read_range(first, last, period):
    """(start times, length) of "from 4 to 5:30". An end before the start is on the next day."""
    ends = day_times(last, period if not whole("am|pm").search(last) else None)
    starts = day_times(first, period if not whole("am|pm").search(first) else None)
    if len(starts) == 2 and len(ends) == 1:                      # "3 to 5 PM": the nearer start before the end
        before = [n for n in starts if n < ends[0]]
        starts = (before[-1],) if before else starts
    if len(starts) == 1 and len(ends) == 2:
        ends = (min(ends, key=lambda n: (n - starts[0] - 1) % 1440),)
    length = min((end - start) % 1440 or 1440 for start in starts for end in ends)
    if length > 720 and ends[0] < starts[0]:
        raise Clarify("The end is long before the start time. Give both with AM or PM, or a start time and a length.")
    return starts, length


class Several(Clarify):
    """More than one time or day: more than one schedule, or a contradiction."""


# -- days and repeats --------------------------------------------------------------------------------------------------
ON = r"(?:(?:on|for|the|dated|by|,) )*"
OF = r"(?: (?:ko|ka|wale|wali|wala|वाले|वाली|,))*"
FUTURE_KAL = r"(?:aane|आने) (?:wale|wali|वाले|वाली) kal"
PAST_KAL = r"(?:beete|bite|guzre|gujre|pichhle|pichle|last|बीते|गुज़रे|गुजरे|पिछले)(?: (?:hue|huye|हुए))? kal"
COUNT = rf"(?:{NUMBER}|an?)"
LIST = rf"(?:{WEEKDAYS})(?:(?: (?:,|and))+ (?:{WEEKDAYS}))*"
ORDINAL = "|".join(name for name in ORDINALS.values()) + "|2nd|3rd|1st|4th|5th"
MONTH_DAYS = rf"{_DAY}(?:(?: (?:,|and))+ {_DAY})*"


def weekday_numbers(words):
    return sorted({SHORT.get(w, None) if w in SHORT else next((n for n, d in enumerate(DAYS) if w.rstrip("s") == d), SHORT.get(w.rstrip("s")))
                   for w in words.split() if w not in (",", "and")} - {None})


def names(numbers):
    found = [DAYS[n].capitalize() for n in numbers]
    return found[0] if len(found) == 1 else ", ".join(found[:-1]) + " and " + found[-1]


def nth(n):
    return f"{n}{'th' if 11 <= n % 100 <= 13 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


START_DAY = rf"(?:(?:this|next|coming) )?(?:{WEEKDAY})|day after tomorrow|today|tomorrow|kal|parso"
STARTS = (rf"(?:starting|beginning|start from|from)(?: from| on)? (?:the )?(?P<day>{START_DAY})(?! (?:to|until|-|and|,) (?:{WEEKDAY}))",
          rf"(?P<day>{START_DAY}) from(?: (?:shuru|शुरू))?(?! \d\S* (?:am|pm|oclock|to|until))")
NEXT_WEEK = r"(?:starting|beginning|start from|from)(?: from| in)? next week|next week from(?: (?:shuru|शुरू))?"


def counted(s):
    """Asks when the sentence counts days, weeks, months or years with a zero, a negative or an absurdly large number."""
    size = {"day": 1, "week": 7, "month": 30, "year": 365}
    for m in (*s.every(r"(?:every|for|in|by|next|only|just) (?P<n>(?:- ?)?\d+) (?P<unit>day|week|month|year)"),
              *s.every(r"(?P<n>(?:- ?)?\d+) (?P<unit>day|week|month|year) (?:later|from|ago|after|before|until|ka|aage|आगे|peeche|पीछे)")):
        n = m["n"].replace(" ", "")
        if not 0 < int(n) * size[m["unit"]] <= 36500:
            s.take(m)
            raise Clarify(f"{n if len(n) <= 12 else 'That many'} {m['unit']}s is not possible here. Give a number from 1 up, and not more than 100 years.")


def read_start(s, now, repeat):
    """The first day of a repeat when it is said in words: "starting Monday", "kal se". None when it is not."""
    today = now.date()
    if m := s.find(NEXT_WEEK):
        s.take(m)
        if not (weekday_numbers(re.sub("[^a-z ]", " ", repeat.casefold())) or repeat in ("weekdays", "weekends")):
            raise Clarify("Which day next week should it start? For example: starting Monday.")
        return today + timedelta(days=7 - today.weekday())
    for pattern in STARTS:
        if m := s.find(pattern):
            s.take(m)
            days, _ = read_days(Sentence(m["day"]), today, now)
            if len(days) != 1:
                raise Clarify("Which date should it start on? For example: starting 14 December.")
            if days[0] == today and whole(WEEKDAY).search(m["day"]):
                raise Clarify("Should it start today or next week? Write starting today, or give the date, such as "
                              f"starting {(today + timedelta(days=7)):%-d %B}.")
            return days[0]
    return None


def read_limits(s, today, repeat, begun=False):
    """A first and a last date of a repeat, or its number of times."""
    found = []
    first = today.replace(day=1)
    s_month = s.read(r"(?:starting|beginning|from)(?: from| in)? next month|next month from")
    if s_month:
        found.append(f"starting {(first + timedelta(days=32)).replace(day=1)}")
    for word, before, after in (("starting", r"(?:starting|beginning|from)(?: from| on)?", r"from(?: (?:shuru|शुरू))?"),
                                ("until", r"(?:until|through|ending)(?: on)?|to", r"until")):
        for m, days, _ in dates_in(s.free, today):
            lead = re.search(rf"(?:^| )({before}) $", s.free[:m.start()])
            tail = re.match(rf" ({after})(?!\S)", s.free[m.end():])
            if not (lead or tail) or lead and lead[1] == "to" and not (found or begun) or word == "starting" and not repeat:
                continue
            if len(days) != 1:
                raise Clarify("That date does not exist. Use a date such as 2027-01-15." if not days else "Write that date with the month as a word, such as 5 June 2027.")
            found.append(f"{word} {days[0]}")
            s.mark(lead.start(1) if lead else m.start(), m.end() + (tail.end() if tail else 0))
            break
    if s.find(rf"until (?:{WEEKDAY}|{MONTH}|next|the|end)(?! \d)|(?:{WEEKDAY}) until") and not re.search(r"until (?:the|next) \d", s.free):
        s.read(rf"until \S+(?: (?:{WEEKDAY}|{MONTH}|week|month|year|of))*|(?:{WEEKDAY}) until")
        raise Clarify("Give the last date with its month, such as until 31 January.")
    if repeat == "every day" and (m := s.read(rf"(?:today from )?({NUMBER}) day until")):
        found.append(f"for {number(m[1])} occurrences")
    if m := s.read(r"(?:only )?for (\d{1,3}) (?:times|occurrences|sessions)"):
        found.append(f"for {m[1]} occurrences")
    if m := repeat == "every day" and s.read(rf"for (?:the next )?({NUMBER}) day"):
        found.append(f"for {number(m[1])} occurrences")
    return tuple(found)


# "For 10 days", "agle do hafte", "in January", "this month": how long a repeat goes on.
_ENDS_HERE = rf"(?= (?:{USED}+|at|by|around|from|starting|until|with|to|daily|every|also|please|[,.;!])(?!\S)|$)"
_MANY = rf"(?P<n>{COUNT}) (?P<unit>day|week|month|year)"
SPANS = (rf"(?:only |just )?(?:for |over |during )?(?:the )?(?:next|coming) (?:(?P<n>{COUNT}) )?(?P<unit>day|week|month|year)(?: (?:ka (?:liye|lie|लिए)|until))?(?<!^next day){_ENDS_HERE}",
         rf"(?:only |just )?for (?:only |just |about )?{_MANY}{_ENDS_HERE}", rf"(?:only |just )?{_MANY} (?:until|ka (?:liye|lie|लिए))")
WITHIN = (rf"(?:in|during|throughout)(?: the)?(?: month of)? (?P<month>{MONTH})(?: (?P<year>20\d\d))?(?! \d)", rf"(?P<month>{MONTH})(?: (?P<year>20\d\d))?(?: ka)?(?: month)? in")
COMING = r"(?:in |during |for )?(?P<which>this|next|is|इस) (?P<unit>week|month|year)"


IN_ONE_MONTH = rf"(?:every month|monthly) (?:in|during) ({MONTH})|(?:in|during) ({MONTH}) (?:every month|monthly)"
ONE_MONTH = "Every month, or only in {}? Give the repeat and its first date, such as every month on the 5th starting 5 January."


def read_span(s, repeat):
    """How long the repeat lasts, marked as read: (number, unit), (month, year) or ("this", unit). None when it does not say."""
    def clear(m):                                                        # "plan next month every Sunday": the month can be part of the name
        if s.free[:m.start()].strip() and not s.free[:m.start()].rstrip(" ,").endswith(USED):
            said = re.sub(r"^(?:for|in|during|over) (?:the )?", "", m[0])
            raise Clarify(f"Is “{said}” how long it goes on, or part of the activity? Put the activity in quotes, or give the last date, such as until 31 January.")
    for m in [m for m in [s.find(f"{COMING}(?= {USED}+)") or (s.find(COMING) if s.free.count(USED) else None)] if m]:
        if re.search(rf"{USED} $", s.free[:m.start()]) or re.match(rf" {USED}", s.free[m.end():]):
            clear(m)
            s.take(m)
            return "next" if m["which"] == "next" else "this", m["unit"]
    for pattern in SPANS:
        if m := s.find(pattern):
            if not m["n"] and whole("day").search(m[0]):
                continue
            if not m["n"]:
                clear(m)
            s.take(m)
            return number(m["n"]) if m["n"] else 1, m["unit"]
    if s.find(rf"(?:from|between|in|during) ({MONTH}) (?:to|until|and|-) ({MONTH})(?! \d)"):
        raise Clarify("Give the first and the last date, such as from 1 January until 31 March.")
    if m := s.find(r"(?:in|during|throughout)(?: the year)? (?P<year>20\d\d)"):
        s.take(m)
        return "year", int(m["year"])
    for pattern in WITHIN:
        if m := s.find(pattern):
            if "month" in repeat or "year" in repeat:
                raise Clarify(ONE_MONTH.format(m["month"].capitalize()))
            s.take(m)
            return MONTHS.index(m["month"]) + 1, m["year"] and int(m["year"])
    return None


def spanned(span, repeat, limits, today, passed):
    """The limits of `repeat` when it lasts for `span`. `passed`: its time is over for today."""
    if any(not limit.startswith("starting") for limit in limits):
        raise Clarify("Give a number of days or a last date, not both.")
    first, plain = next((date.fromisoformat(limit.split()[1]) for limit in limits if limit.startswith("starting")), None), repeat.casefold()
    n, unit = span
    if n == "year":
        if unit < today.year:
            raise Clarify(f"{unit} is over. Give a first and a last date, such as from 5 January until 31 January.")
        begin = max(first or today, date(unit, 1, 1))
        if begin.year != unit:
            raise Clarify("That time does not fit the first date. Give a first and a last date, such as from 5 January until 31 January.")
        return ((f"starting {begin}",) if begin > today else ()) + (f"until {date(unit, 12, 31)}",)
    if isinstance(n, str) or unit not in UNITS_OF_SPAN:                  # "this month", "in January"
        year = unit if not isinstance(n, str) else None
        begin = (today - timedelta(days=today.weekday()) if unit == "week" else today.replace(day=1) if unit == "month" else today.replace(month=1, day=1)) if isinstance(n, str) else (
            date(year, n, 1) if year else date(today.year + (n < today.month), n, 1))
        def after(day):
            return day + timedelta(days=7) if unit == "week" else date(day.year + 1, 1, 1) if unit == "year" else (day + timedelta(days=32)).replace(day=1)
        begin = after(begin) if n == "next" else begin
        last = after(begin) - timedelta(days=1)
        if last < today or first and not begin <= first <= last:
            raise Clarify("That time has passed or does not fit the first date. Give a first and a last date, such as from 5 January until 31 January.")
        return ((f"starting {max(first or begin, begin)}",) if (first or begin) > today else ()) + (f"until {last}",)
    every = int(m[1]) if (m := re.match(r"every (\d+) ", plain)) else 1
    kind = "year" if "year" in plain else "month" if "month" in plain else "day" if re.fullmatch(r"every (?:\d+ )?days?", plain) else "week"
    on = weekday_numbers(re.sub("[^a-z ]", " ", plain)) or {"weekdays": range(5), "weekends": (5, 6)}.get(plain) or (None,)
    times, days = None, n * {"day": 1, "week": 7}.get(unit, 0)
    if kind == "day" and days:
        times = -(-days // every)
    elif kind == "week" and days and days % (7 * every) == 0:
        times = days // (7 * every) * len(on)
    elif kind == "month" and not days and "first" not in plain and "last" not in plain and " and " not in plain and (months := n * (12 if unit == "year" else 1)) % every == 0:
        times = months // every
    elif kind == "year" and unit == "year":
        times = n
    if times:
        return (*limits, f"for {times} occurrences")
    if kind in ("month", "year") or days:
        raise Clarify("When should it end? Give the last date, such as until 31 January, or a number of times, such as for 6 times.")
    first = max(first or today, today + timedelta(days=1) if passed else today)
    first = next(day for day in (first + timedelta(days=k) for k in range(7)) if on == (None,) or day.weekday() in on)
    month = first.month - 1 + n * (12 if unit == "year" else 1)
    year, month = first.year + month // 12, month % 12 + 1
    end = next(day for back in range(4) if (day := a_date(year, month, first.day - back)))
    return (*limits, f"until {end - timedelta(days=1)}")


UNITS_OF_SPAN = ("day", "week", "month", "year")


def lasting(text, today):
    """Whether a repeat in `text` says how long it goes on, or how often, in words that would otherwise stay in its title."""
    s = Sentence(text)
    try:
        counted(s)
    except Clarify:                                                      # read_fields asks
        return True
    try:
        repeat = read_repeat(s, today)
    except Clarify:
        return s.find(IN_ONE_MONTH) is not None
    try:
        return bool(repeat and (s.find(HOW_OFTEN) or read_span(s, repeat) or s.find(rf"for {_MANY}(?! olds?)")))
    except Clarify:                                                      # read_fields asks
        return True


HOW_OFTEN = rf"(?<!for )(?:{NUMBER}) (?:times|sessions|occurrences|baar|bar|बार)"


def read_repeat(s, today):
    """The repeat in the words of the repeat grammar, or None."""
    s.read(r"(?:and|,|then)(?: then)?(?= (?:every|daily) .*(?:after that|after this|afterwards|thereafter|from then|onwards))")
    if s.find("every|daily"):
        s.read("(?:after (?:that|this)|afterwards|thereafter|from then on(?:wards)?)")      # "tomorrow at 6 AM and every day after that"
    if m := s.read(rf"(?:on )?(?:the |every )?((?:(?:{ORDINAL}|last)(?: and)? )+)({WEEKDAY}) of (?:the |every |each )?month|every month (?:ka |on )?(?:the )?((?:(?:{ORDINAL}|last)(?: and)? )+)({WEEKDAY})"):
        which = [{"1st": "first", "2nd": "second", "3rd": "third", "4th": "fourth", "5th": "fifth"}.get(w, w) for w in (m[1] or m[3]).split() if w != "and"]
        return f"on the {' and '.join(f'{w} {(m[2] or m[4]).capitalize()}' for w in which)} of every month"
    if m := s.read(rf"every (?:month|{NUMBER} month) (?:ka |on )?(?:the )?last (?:calendar )?day{OF}|month ka last day{OF}|(?:on )?(?:the )?last day of (?:every |the )?month"):
        return "every month on the last day"
    if s.read(rf"(?:every month|monthly) (?:ka |on )?(?:the )?first (?:date|day){OF}|(?:on )?(?:the )?first day of every month"):
        return "every month on the 1st"
    if m := s.read(rf"(?:fortnightly|biweekly|bi-weekly|every fortnight)(?: on)?(?: ({LIST}))?{OF}"):
        return "every 2 weeks" + (f" on {names(weekday_numbers(m[1]))}" if m[1] else "")
    if m := s.find(IN_ONE_MONTH):
        raise Clarify(ONE_MONTH.format((m[1] or m[2]).capitalize()))
    if s.read("quarterly|every quarter"):
        return "every 3 months"
    if m := (s.read(rf"{ON}({MONTH_DAYS})(?: date)? (?:of )?(?:every month|monthly){OF}") or s.read(rf"(?:every month|monthly) (?:ko |ka )?{ON}({MONTH_DAYS})(?: date)?{OF}")):
        days = [int(re.match(r"\d+", w)[0]) for w in m[1].split() if w[0].isdigit()]
        if not all(1 <= n <= 31 for n in days):
            raise Clarify("That day of the month does not exist. Use 1 to 31.")
        return f"every month on the {' and '.join(nth(n) for n in days)}"
    if m := s.read(rf"every ({NUMBER} |other |alternate |second |dusre |दूसरे )?week (?:{ON})?({LIST}){OF}|(?:weekly|every week)(?: on)? ({LIST})|(?:alternate|every other|every second|every alternate) ({LIST})"):
        every = 2 if m[4] or m[1] and not re.match(NUMBER + " $", m[1]) else number(m[1].strip()) if m[1] else 1
        days = names(weekday_numbers(m[2] or m[3] or m[4]))
        return f"every {days}" if every == 1 else f"every {every} weeks on {days}"
    if m := s.read(rf"(?:on )?every ({LIST}){OF}|(?:on )?((?:{WEEKDAY})s(?:(?: (?:,|and))+ (?:{WEEKDAY})s?)*){OF}|({WEEKDAY}) (?:{WEEKDAY}){OF}(?= every week)"):
        return f"every {names(weekday_numbers(m[1] or m[2] or m[3]))}"
    if m := s.find(rf"(?:{WEEKDAYS})(?:(?: (?:,|and))+ (?:{WEEKDAYS}))+"):
        raise Clarify(f"Do you mean every week? Then write every {names(weekday_numbers(m[0]))}. For one date, give one day.")
    if s.find(rf"(?:{WEEKDAYS}) (?:to|until|-|from) (?:{WEEKDAYS})"):
        raise Clarify("Do you mean every week? Then write the days, such as every weekday, or every Monday and Tuesday. For one date, give one day.")
    if s.find(rf"week (?:in|me|ka) (?:{NUMBER}) (?:baar|bar|बार|times)|(?:twice|thrice|{NUMBER} times) (?:a|every|per) week"):
        raise Clarify("Which days? Write them, such as every Monday and Thursday.")
    if s.read(r"(?:on )?(?:every (?:weekday|weekdays|working day)|weekdays)"):
        return "weekdays"
    if s.read(r"(?:on )?(?:every (?:weekend|weekends)|weekends)"):
        return "weekends"
    if s.read(r"every (?:other|alternate|second|dusre|दूसरे) day|alternate days?|(?:ek|एक) day (?:chhodkar|chhod kar|छोड़कर|छोड़ कर)"):
        return "every 2 days"
    if m := s.read(rf"every ({NUMBER}) (day|month|week)"):
        return f"every {number(m[1])} {m[2]}s" if number(m[1]) > 1 else f"every {m[2]}"
    if s.read(rf"daily|every (?:single )?day|every(?= (?:{PERIOD}))"):
        return "every day"
    return None


def read_yearly(s, today):
    """"Every year on 15 July", with the date as MM-DD."""
    m = s.find("every year|yearly|annually")
    if not m:
        return None
    dates = dates_in(s.free, today)
    if short := s.find(r"(?:on )?(\d\d)-(\d\d)"):
        month, day = int(short[1]), int(short[2])
        s.take(short)
    elif len(dates) == 1 and dates[0][1]:
        found, days, _ = dates[0]
        s.take(s.find(rf"{ON}{re.escape(found[0])}{OF}"))
        month, day = days[0].month, days[0].day
    else:
        return None
    if not a_date(2000, month, day):
        raise Clarify("That month and day do not exist. Use a date such as 15 July.")
    s.take(s.find("(?:on )?(?:every year|yearly|annually)"))
    return f"every year on {month:02}-{day:02}"


def read_days(s, today, now, past=False):
    """(dates it can mean, notes). `now` is the local time: it decides what kal means after midnight. `past`: yesterday is fine."""
    found, notes = [], []
    joined = r"(?: (?:,|&|and|to|until|-|from|or))+ "
    if s.find(rf"(?<!at )(?<!by )(?<!oclock ){_DAY}{joined}\d{{1,2}}(?:st|nd|rd|th)?(?: of)? (?:{MONTH})|(?:{MONTH}) {_DAY}{joined}\d{{1,2}}(?:st|nd|rd|th)?(?! (?:am|pm|oclock|:|hour|minute|baje))"):
        raise Several("Give one activity and one date.")
    if s.find("(?:at |on |by )?(?:the )?end of (?:the |this |next )?month"):
        raise Clarify("Which date? Write it like 2027-01-31.")

    if whole(r"(?:please )?(?:schedule|book|plan|create)").match(s.plain) and s.find(r"by(?= (?:the |next )?\S+)") and not s.find(rf"by (?:{ONE})"):
        raise Clarify("Which date and time should I put it at? Give a start time and one date.")

    def add(m, *days):
        s.take(m)
        found.append(days)

    if m := s.find(PAST_KAL + "|yesterday|kal (?=(?:.* )?was(?!\\S))"):
        if not past:
            s.take(m)
            raise Clarify("That day has already passed. Give a day in the future.")
        add(m, today - timedelta(days=1))
    if m := s.find(rf"for ({COUNT}) (day|week) from (?:today|tomorrow|now)"):       # not one date in ten days
        n = number(m[1])
        s.take(m)
        raise Clarify(f"Do you mean every day? Then write every day for {n} {m[2]}{'s' * (n > 1)}. For one date, give the date.")
    if m := s.find(rf"(?:{COUNT} (?:day|week) (?:after|from) tomorrow)"):
        amount, unit = m[0].split()[:2]
        add(m, today + timedelta(days=1 + number(amount) * (7 if unit == "week" else 1)))
    if m := s.find(rf"{ON}(?:the )?day after(?: tomorrow|(?= (?:at|from|in|\d|{USED}))|$){OF}"):
        add(m, today + timedelta(days=2))
    if m := (s.find(rf"(?:in )?({COUNT}) (day|week) (?:from|after) (?:today|now)|in ({COUNT}) (day|week)(?: time)?")
             or s.find(rf"(?:today from )?({COUNT}) (day|week) (?:ka )?later")):
        add(m, today + timedelta(days=number(m[1] or m[3]) * (7 if (m[2] or m[4]) == "week" else 1)))
    for m, days, _ in dates_in(s.free, today):
        if not days:
            s.take(s.find(rf"{ON}{re.escape(m[0])}{OF}"))
            raise Clarify("That date does not exist. Use a date such as 2027-01-15.")
        add(s.find(rf"{ON}{re.escape(m[0])}{OF}"), *days)
    if m := s.find(rf"{ON}{_DAY} (?:date )?(?:of |ko )?(next|this) month{OF}|{ON}(next|this) month (?:on |ko |ka |the )*{_DAY}(?: date)?{OF}"):
        first = today.replace(day=1)
        first = (first + timedelta(days=32)).replace(day=1) if "next" in (m[2], m[3]) else first
        day = a_date(first.year, first.month, int(m[1] or m[4]))
        if day is None:
            raise Clarify("That date does not exist. Use a date such as 2027-01-15.")
        add(m, day)
    if m := s.find(rf"{ON}{_DAY} date{OF}|(?:on|for|ko|by)(?: the)? (\d{{1,2}})(?:st|nd|rd|th){OF}|the (\d{{1,2}})(?:st|nd|rd|th){OF}(?= (?:{USED}|at|by|in|,|\d)|$)"):
        n = int(m[1] or m[2] or m[3])
        months = ((today.year + (today.month - 1 + k) // 12, (today.month - 1 + k) % 12 + 1) for k in range(12))
        later = next((d for year, month in months if (d := a_date(year, month, n)) and d >= today), None)
        if later is None:
            raise Clarify("That day of the month does not exist. Use 1 to 31.")
        add(m, later)
    if m := s.find(FUTURE_KAL + OF):
        add(m, today + timedelta(days=1))
    for word, ahead in (("kal", 1), ("parso", 2)):
        if m := s.find(rf"{ON}{word}{OF}"):
            late = now.hour < 4                                 # the day after midnight has only just begun
            add(m, *(today + timedelta(days=n) for n in ((ahead - 1, ahead) if late else (ahead,))))
            if not late:
                notes.append("Kal = tomorrow" if word == "kal" else "Parso = the day after tomorrow")
    for word, ahead in (("today", 0), ("tomorrow", 1)):
        if m := s.find(rf"{ON}{word}{OF}"):
            add(m, today + timedelta(days=ahead))
    if m := s.find(rf"{ON}(?:next week (?:ka |on |ko )*({WEEKDAY})|({WEEKDAY}) (?:of )?next week){OF}"):
        add(m, today + timedelta(days=7 - today.weekday() + DAYS.index(m[1] or m[2])))
    if m := s.find(rf"{ON}(?:(next|this|coming|upcoming|is|इस) )?({WEEKDAY}){OF}|(?:on|next|this|for|coming) ({'|'.join(SHORT)}){OF}"):
        name = m[2] or DAYS[SHORT[m[3]]]
        lead = "next" if "next" in m[0].split() else "this" if m[1] == "this" or "this" in m[0].split() else None      # Hindi "is Monday" is the coming one
        weekday = date.fromisoformat(weekday_schedule(f"{lead} {name}" if lead else name, today, today)["start_date"])
        if found and any(d.weekday() == weekday.weekday() for d in found[0]):           # "Friday, 25 December" is one day
            found[0] = tuple(d for d in found[0] if d.weekday() == weekday.weekday())
            s.take(m)
        else:
            add(m, weekday)
    if len(found) > 1:
        same = set(found[0]).intersection(*map(set, found[1:]))         # "tomorrow, 12 December" is one day
        if not same:
            raise Several("Give one activity and one date.")
        found = [tuple(sorted(same))]
    return (found[0] if found else ()), tuple(notes)


def read_delay(s, now):
    """"In half an hour", "dedh ghante baad": (date, minutes after midnight)."""
    m = s.find(rf"(?:after|in) ({LENGTH})(?: time)?|({LENGTH}) (?:(?:ka )?later|from now|in(?!\S))")
    if not m:
        return None
    s.take(m)
    at = now.replace(second=0, microsecond=0) + timedelta(minutes=span(m[1] or m[2]))
    return at.date(), at.hour * 60 + at.minute


# -- the activity ------------------------------------------------------------------------------------------------------
KARO = r"(?:karo|kar|karna|karni|karne|krna|krni|kardo|do|dena|dijiye|dijiyega|kijiye|kiya|jaye|jaaye|karen|karein|lo|lena|करो|कर|करना|करनी|करने|दो|देना|दें|दीजिए|कीजिए|किया|जाए|करें|लो|लेना)"
PUT = (rf"(?:(?:schedule|set|fix|book|add|plan|note|block|pakka|tay|तय|सेट|बुक|jod|जोड़|जोड़ो)(?: {KARO})+|"
       rf"(?:rakho|rakhna|rakhni|rakhen|rakhein|rakhiye|rakhlo|lagao|lagana|laga|rakh|rakhwa|रखो|रखना|रखनी|रखें|रखिए|रख|लगाओ|लगाना|लगा|daalo|daal|dalo|dal|डालो|डाल|banao|bana|बनाओ|बना)(?: {KARO})*(?: is)?)")
ENDS = (rf"(?:(?:needs?|has|have) to be|(?:should|must|will) be|(?:ko )?{REMEMBER}|(?:(?:karne|करने) )?(?:ka )?{REMIND}(?: {KARO}| set| lagao| laga)*(?: is)?|{PUT}|(?:karna|karni|krna|krni|करना|करनी) is|is|please|thanks|thank you|कृपया|plz|ji|yes|chahiye|चाहिए|also|only)")
WANT = r"(?:i|we)(?:'ve|'ll| will| have| need| want| would like|'d like| am going| plan| am)?(?: got| to)*(?: do(?= ))?(?: have)?(?: to)?"
POLITE = (r"(?:please|actually|kindly|hey|hi|hello|ok|yes|so|also|and|then|me|my|कृपया|plz|(?:can|could|would|will) you(?: please)?|let(?:'s| us)|(?:what )?(?:tum|aap|तुम|आप)|,|"
          r"(?:thanks|thank you|great|good|nice|perfect|fine|cool|super|accha|achha|अच्छा)(?= [,.!])|[.!]|now)")       # "great, now lunch …", but "Great Wall talk"
VERB_NAME = r"(?:book (?:club|reading|review|fair|launch|swap|exchange)|plan review)(?: (?:meeting|session|with .*))?"      # an activity, not a wish
VERB = (rf"(?:(?:set|create|add|put|schedule|make)(?: up)?(?: an?| the)? {REMIND}|{REMIND}|(?!{VERB_NAME} $)(?:schedule|book|create|add|plan|set up|set|arrange|put|fix|keep|block|reserve|make|pencil in|note)(?! {KARO}(?!\S))(?: me| in| out| up)?|"
        rf"{REMEMBER})")
GLUE = r"(?:for|to|about|on|of|at|ko|ka|in|from|that|an?|the|(?:free|time|aside|an? slot|slot|space)(?= (?:for|to))|,|and|-|:|is|\.)"
# "Please | I want to | remind me | to …": each at most once, so that "book club" keeps its first word.
LEAD = re.compile(rf"(?:{POLITE} )*+(?:{WANT} )?(?:{POLITE} )*+(?:{VERB} )?(?:{GLUE} )*+")
EDGES = r"(?:,|\.|!|:|;|-|–|\?|and|for|to|on|at|ko|ka|in|from|of|is|ji|an?|the)"
UNSAID = r"(?:(?:at |as )?(?:the |my )?usual(?: time)?|(?:at )?some ?time(?: soon| later)?|soon|(?<= )later|(?<= )again|^again|whenever(?: possible)?|kabhi|कभी)"
SKIPPED = rf"ist|indian (?:standard )?time|(?:on|in|to|into) (?:my |the )?(?:calendar|calender|diary|schedule|planner)|calendar (?:in|at)|कैलेंडर in|(?:ka )?(?:liye|lie|लिए)(?= (?:{USED}|{PUT}|\d)|$)"
ASKS = (rf"{REMIND}|{PUT}|schedule|book|create|add|plan|arrange|set|put|keep|block|reserve|fix|pencil in|i have|i've|i need|i want|have to|need to|"
        r"(?:jana|jaana|karna|karni|krna|krni|lena|leni|dena|deni|uthna|milna|peena|peeni|pina|khana|padhna|rakhna|chalna|bulana|bhejna|banana|\S+na|\S+ni|\S+ना|\S+नी) is")
# Words that change the meaning when they are only half understood. Inside quotes they are part of a title.
LOADED = (rf"except|excluding|unless|until|if|when|instead|either|or|not|no|without|before|after|later|every|daily|weekly|monthly|yearly|annually|alternate|fortnightly|biweekly|bi-weekly|bi-monthly|other$|quarterly|hourly|nightly|half-yearly|"
          rf"today|tomorrow|tonight|yesterday|kal|parso|{PERIOD}|{WEEKDAY}|next|last|starting|ago|usual|sometime|twice|thrice|oclock|am|pm|{REMIND}|cancel|skip|by|छोड़कर|chhodkar|sivay|सिवाय|"
          r"(?<!the )(?<!my )(?<!annual )(?<!sports )(?<!open )(?:minute|hour|day|week|month|year)|bimonthly|\d{4}-\d\d-\d\d|\d+[/.:]\S+")
VAGUE = r"(?:an? )?alarm|something|anything|some thing|(?:do )?(?:it|this|that)|thing|the thing|kuch|कुछ|one|someone"


def read_title(s, sure, repeated=False):
    """(activity or None, words that belong to nothing). `sure`: a start time is known, so "night" can be part of a name.
    `repeated`: the repeat is known, so "weekly review" is a name."""
    for extra in (SKIPPED, UNSAID):
        s.read(extra)
    if (m := s.find(rf"{PUT}(?= .*(?:with|साथ)$)")) and m.start():        # "lunch rakho Neha ke sath"
        s.take(m)
    parts, led, joined, before = [], False, False, ""
    for first, last in s.rest():
        plain = " ".join(s.word(n) for n in range(first, last + 1)) + " "
        lead = (re.compile(rf"(?:{GLUE} )*") if led else LEAD).match(plain)[0]
        led = led or bool(whole(VERB).search(lead))
        # "Asha ko … phone karna", "yoga … with Asha": one name around the day and the time
        joined = joined or bool(parts) and bool(re.search(r"(?<!\S)(?:ko|ka|from|with|liye|लिए) $", before) or re.match("(?:with|about|regarding|near|via) |from |(?:for|in) \\d+ \\S", plain) or plain.endswith(" with "))
        before = plain
        if joined and parts:
            lead = ""
        first, plain = first + len(lead.split()), plain[len(lead):].rstrip()
        while plain and (m := re.search(rf"(?<!\S)(?:{EDGES}|{ENDS})$", plain)):
            last, plain = last - len(m[0].split()), plain[:m.start()].rstrip()
        if plain:
            parts.append((first, last, plain))
    if not parts:
        return None, ""
    if len(parts) == 2 and joined and QUOTE not in parts[0][2] + parts[1][2]:
        (first, end, plain), (start, last, more) = parts
        if s.word(end + 1) in ("ko", "ka", "from"):
            end += 1
        if not whole(LOADED).search(f"{plain} {more}"):
            return f"{s.original(first, end)} {s.original(start, last)}", ""
    if len(parts) > 1:
        return None, " … ".join(s.original(first, last) for first, last, _ in parts[1:])
    first, last, plain = parts[0]
    title = s.original(first, last)
    if plain == QUOTE:
        return title.strip('"“”‘’\' '), ""
    checked = whole(PERIOD).sub("x", plain) if sure else plain
    if repeated:
        checked = re.sub(r"^(?:daily|weekly|monthly|yearly)(?= \S)", "x", checked)
    if repeated and (m := whole(HOW_OFTEN).search(plain)):        # "gym 5 times every Monday": five in all, or each time?
        n = first + plain[:m.start()].count(" ")
        return None, s.original(n, n + m[0].count(" "))
    if m := re.search(r"(?<!\S)for \d+$", plain):                 # "for 90": people or minutes?
        return None, s.original(last - 1, last)
    if found := whole(LOADED).search(re.sub(r"^not to ", "x to ", checked)):
        n = first + checked[:found.start()].count(" ")
        return None, s.original(n, last)
    if re.fullmatch(VAGUE, plain):
        return None, ""
    return title, ""


def read_fields(text, now):
    """Everything `text` says about one schedule. `now` is the local time in India."""
    s, today = Sentence(text), now.date()
    asked, other = bool(s.find(rf"{ASKS}|{REMEMBER}")), None
    try:
        counted(s)
        other = s.read(rf"{REMIND} ({SPAN}) before(?= (?:my|the|an?) )")
        offsets = (span(other[1]),) if other else read_reminders(s)
        delay = read_delay(s, now)
        yearly = read_yearly(s, today)
        repeat = yearly or read_repeat(s, today)
        start = read_start(s, now, repeat) if repeat and not yearly else None
        limits = read_limits(s, today, repeat, bool(start))
        if start:
            if any(limit.startswith("starting") for limit in limits):
                raise Clarify("Give one first date.")
            limits = (f"starting {start}", *limits)
        lasts = read_span(s, repeat) if repeat and not yearly else None
        if delay:
            days, notes, clocks, length, period = (delay[0],), (), (delay[1],), None, None
        else:
            days, notes = read_days(s, today, now)
            clocks, length, period = read_clock(s)
        if whole(rf"tonight|this (?:{PERIOD})").search(s.plain) and not (days or repeat):
            days = (today,)
        if days == (today,) and len(clocks) == 1 and clocks[0] <= now.hour * 60 + now.minute and whole(WEEKDAY).search(s.plain) and not (
                whole("today|this").search(s.plain) or dates_in(s.plain, today)):
            days = (today + timedelta(days=7),)                         # "Friday at 9 AM", said on a Friday at noon
        said = read_length(s)
        if said and length and said != length:
            raise Clarify("Choose an end time or a length, not both.")
        if lasts:
            if len(days) == 1 and not limits:
                limits, days = (f"starting {days[0]}",), ()
            limits = spanned(lasts, repeat, limits, today, bool(clocks) and max(clocks) <= now.hour * 60 + now.minute)
        elif len([limit for limit in limits if not limit.startswith("starting")]) > 1:
            raise Clarify("Give a number of days or a last date, not both.")
    except Clarify as error:
        return Fields(asked=asked, problem=str(error))
    title, unread = read_title(s, len(clocks) == 1, bool(repeat))
    if other and not (clocks and (days or repeat)):              # "before my meeting": which one is not said
        unread = unread or other[0]
    if repeat and days:
        if len(days) > 1:
            unread = unread or "the date"
        elif not limits and not whole(WEEKDAY).search(repeat.casefold()):
            limits, days = (f"starting {days[0]}",), ()
        else:
            unread = unread or "the second date"
    if offsets is None and whole(rf"{REMIND}|{REMEMBER}").search(s.plain):       # to be reminded of it is to be reminded when it starts
        offsets = (0,)
    return Fields(title, days, repeat, limits, clocks, None if clocks else period, length or said, offsets, notes, asked, None, unread)
