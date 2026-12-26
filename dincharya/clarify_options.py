"""Known answers for an incomplete or ambiguous civil schedule request.

Each option is the complete request it stands for, in the ordinary command wording, and is offered only when the existing
parsers accept it (or need one more answer). Nothing is scheduled here: a chosen option is handled exactly as if the owner
had typed it, so it still ends in the usual preview and confirmation. Options hold dates, never "tomorrow": they mean the
same day when they are pressed after midnight."""
from datetime import date, timedelta
import re

from dincharya import telegram_ui as ui
from dincharya.feedback_intent import IST, OBSERVANCE, civil_relative
from dincharya.gregorian_intent import gregorian_request, parse_gregorian
from dincharya.historical_intent import MONTH_NUMBER
from dincharya.lunar_intent import Clarify, DIGITS, LUNAR, TITLE
from dincharya.local_intent import HINGLISH, recognize, schedule_command
from dincharya.recurring_intent import CALENDAR_WORD, DAYS, calendar_word_in_civil_title, parse_recurring, weekday_schedule

TIMES = ("7 AM", "9 AM", "1 PM", "5 PM", "7 PM", "9 PM")
REMINDERS = (("At start", "at start"), ("15 min before", "15 minutes before"), ("1 hour before", "1 hour before"),
             ("1 day before", "1 day before"), ("No reminder", "none"))
COMMAND = re.compile(r"(?:please\s+)?(?:schedule|book|create|add)\s+\S", re.I)
ASKED = re.compile(r"(?:can|could|would|will) you (?:please )?((?:schedule|book|create|add)\s.+?)\s*\?*", re.I)
POINT = re.compile(r";\s*point\s*$", re.I)
BARE_HOUR = re.compile(r"\b(at|from|to)\s+(\d{1,2})(?![\d:./-]|\s*(?:am|pm|st|nd|rd|th|of|" + "|".join(MONTH_NUMBER)
                       + r"|min\w*|hours?|hrs?|days?|weeks?|months?|years?|times?|occurrences?)\b)", re.I)
MONTHS = "|".join(sorted((m for m in MONTH_NUMBER if m.isascii()), key=len, reverse=True))
LEAD = r"(?:\b(every year on|annually on|yearly on|on|until|through|starting(?: on)?|from)\s+)?(?:the\s+)?"
WRITTEN = (re.compile(LEAD + rf"\b(?P<day>\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?(?P<month>{MONTHS})\b(?:,?\s+(?P<year>\d{{4}})\b)?", re.I),
           re.compile(LEAD + rf"\b(?P<month>{MONTHS})\s+(?P<day>\d{{1,2}})(?:st|nd|rd|th)?\b(?!:)(?:,?\s+(?P<year>\d{{4}})\b)?", re.I))
NUMERIC = re.compile(LEAD + r"(?<![\d/.-])(\d{1,2})([/.-])(\d{1,2})\3(\d{4})(?![\d/.-])", re.I)
SHORT_DAY = re.compile(r"\b(mon|tues?|wed|thur?s?|fri|sat|sun)\b", re.I)
AMOUNT = r"(\d{1,4}(?:\.5)?|an?|one|two|three|half an?|one and a half)"
VAGUE = re.compile(rf"\s(?:for|lasting)\s+(?:about\s+)?{AMOUNT}(?:\s*(hours?|hrs?|h|min(?:ute)?s?|m))?"
                   r"(?:\s+(?:and\s+)?(\d{1,2}|a half|half)(?:\s*(?:minutes?|mins?|m))?)?$", re.I)
OVERNIGHT = re.compile(r"\sfrom\s+(\d{1,2}(?::\d{2})?\s*(?:am|pm)|\d{1,2}:\d{2})\s+to\s+(\d{1,2}(?::\d{2})?\s*(?:am|pm)|\d{1,2}:\d{2})$", re.I)
TIMED = re.compile(r"(.+?)\s+((?:at|from)\s+\d.*)", re.I)
LATER = re.compile(r"\s(?:for|until|through|starting|anchored|lasting)\s", re.I)
RELATIVE = re.compile(r"(?:\b(starting|anchored|until|through|from)\s+)?(?:\bon\s+)?\b(?:(today|tomorrow|(?:the\s+)?day\s+after\s+tomorrow)|"
                      rf"((?:this|next)\s+(?:{'|'.join(DAYS)})))\b(?!['’])", re.I)
IN_HOURS = re.compile(r"\sin\s+\d{1,3}\s+(?:minutes?|hours?)$", re.I)
REMINDS = re.compile(r"(?!.*\b(?:for|until|through|starting|lasting|times?|occurrences?|every)\b)(?!(?:for|until|through|starting|lasting|every|on|at \d)\b).*(?:\b(?:remind\w*|notify|alert|before|earl(?:y|ier)|ahead|advance|prior)\b|"
                     r"याद|पहले|\b(?:yaad|pehle)\b)", re.I)
# Complete requests to test one clause after a semicolon on its own.
PLAIN = ("Schedule Activity every day at 7 AM", "Schedule Activity every month on the 5th at 7 AM")
# Words that mean the text already says when, or says something this module must not turn into a title.
SAYS_WHEN = re.compile(r"\d|\b(?:today|tomorrow|yesterday|tonight|noon|midnight|morning|evening|afternoon|night|week\w*|month\w*|year\w*|"
                       r"da(?:y|ys|ily)|every|each|next|last|this|other|alternate|on|at|in|by|for|from|to|after|before|until|when|if|or|"
                       r"remind\w*|cancel|" + MONTHS + "|" + "|".join(DAYS) + r"|mon|tues?|wed|thu|thurs|fri|kal|parso|aaj)\b", re.I)


class Options:
    def __init__(self, now, gregorian):
        self.now, self.local, self.gregorian, self.seen = now, now.astimezone(IST), gregorian, {}

    # -- does the ordinary route accept this text? -------------------------------------------------------------------
    def problem(self, text):
        """None when `text` is a complete request, else the parser's reason."""
        if text not in self.seen:
            self.seen[text] = self._problem(POINT.sub("", text))
        return self.seen[text]

    def _problem(self, text):
        day = self.local.date()
        try:
            if self.gregorian and gregorian_request(text):
                parse_gregorian(text, day, self.local)
                return None
            found = recognize(text, self.now, allow_duration=True)
            if found.disposition == "clarify":
                return found.reason or "unclear"
            request = found.request or civil_relative(schedule_command(text), self.now)
            parse_recurring(request, day, self.local, civil_only=True, allow_calendar_title=calendar_word_in_civil_title(request))
        except (Clarify, ValueError) as error:
            return str(error) or "unclear"
        return None

    def usable(self, text, depth):
        # The budget only matters for garbled text; a real request needs a handful of attempts.
        return len(text) <= 1000 and len(self.seen) < 120 and (self.problem(text) is None or depth < 3 and self.find(text, depth + 1) is not None)

    # -- the first question with a usable answer ---------------------------------------------------------------------
    def find(self, text, depth=0):
        """(question, [(label, complete request)], typed-answer templates) or None."""
        text = " ".join(text.translate(DIGITS).strip().rstrip(".!").split())
        core, _, tail = text.partition(";")
        core, tail = core.rstrip(), f"; {tail.strip()}" if tail.strip() else ""
        if self.problem(text) is None:
            return None
        if not depth and COMMAND.match(core):
            core = self.dated(core)
            text = core + tail
        polite = ASKED.fullmatch(text)
        rules = ((self.asked,) if polite else (self.kal,) if HINGLISH.fullmatch(text) else (
            self.hour, self.written_date, self.short_days, self.vague_length, self.overnight, self.bad_length, self.passed,
            self.short_month, self.twice, self.clause, self.reminder, self.no_time, self.no_day) if COMMAND.match(text) else ())
        for rule in rules:
            found = rule(core, tail)
            if not found:
                continue
            question, options, *templates = found
            options = [(label, answer) for label, answer in options if self.usable(answer, depth)]
            if options or rule == self.clause and not depth:
                return question, options, templates
        return None

    def dated(self, core):
        """`core` with today, tomorrow, next Friday and "in 2 hours" written as dates."""
        today, plain = self.local.date(), _unquoted(core)
        if IN_HOURS.search(plain):
            try:
                return civil_relative(schedule_command(core), self.now)
            except Clarify:
                return core
        for m in reversed(list(RELATIVE.finditer(plain))):
            word = " ".join((m[2] or "").casefold().split())
            if word:
                value = today + timedelta(days=0 if word == "today" else 1 if word == "tomorrow" else 2)
            else:
                try:
                    value = date.fromisoformat(weekday_schedule(" ".join(m[3].split()), today, today)["start_date"])
                except Clarify:
                    continue
                if value == today:
                    continue                    # may already have passed: see `passed`
            core = _swap(core, m, f"{m[1] or 'on'} {value}")
        return core

    def near(self, day):
        """"Tomorrow, Sun, 27 Dec": a date with its everyday name."""
        name = {0: "Today, ", 1: "Tomorrow, "}.get((day - self.local.date()).days, "")
        return name + ui.day(day, year=not name)

    def asked(self, core, tail):
        return "Do you want me to schedule this?", [("Yes, show me the preview", ASKED.fullmatch(core + tail)[1])]

    def kal(self, core, tail):
        m = HINGLISH.fullmatch(core)
        if m["when"].casefold() != "kal":
            return None
        at = f"{m['hour']} {'AM' if m['period'].casefold() == 'subah' else 'PM'}"
        today = self.local.date()
        return ("Kal can mean tomorrow or yesterday. Which day do you mean?",
                [(f"{name}, {ui.day(today + timedelta(days=n), year=False)}", f"Schedule {m['title']} on {today + timedelta(days=n)} at {at}")
                 for name, n in (("Tomorrow", 1), ("Today", 0))])

    def hour(self, core, tail):
        found = [m for m in BARE_HOUR.finditer(_unquoted(core)) if 1 <= int(m[2]) <= 12]
        if not 1 <= len(found) <= 2:
            return None
        if len(found) == 1:
            pairs = ("AM",), ("PM",)
        elif int(found[0][2]) % 12 < int(found[1][2]) % 12:
            pairs = ("AM", "AM"), ("PM", "PM"), ("AM", "PM")
        else:
            pairs = ("AM", "PM"), ("PM", "AM")
        options = []
        for halves in pairs:
            text = core
            for m, half in reversed(list(zip(found, halves))):
                text = f"{text[:m.end(2)]} {half}{text[m.end(2):]}"
            options.append((" to ".join(f"{int(m[2])} {half}" for m, half in zip(found, halves)), text + tail))
        return "Morning or evening?" if len(found) == 2 else f"Is that {options[0][0]} or {options[1][0]}?", options

    def written_date(self, core, tail):
        today, plain = self.local.date(), _unquoted(core)
        for pattern in WRITTEN:
            m = pattern.search(plain)
            if m:
                month = MONTH_NUMBER[m["month"].casefold()]
                if (m[1] or "").casefold().endswith("year on") or (m[1] or "").casefold() in ("annually on", "yearly on"):
                    value = f"every year on {month:02}-{int(m['day']):02}"
                    return "Is this the date?", [(f"Every year on {int(m['day'])} {date(2000, month, 1):%b}", _swap(core, m, value) + tail)]
                years = [int(m["year"])] if m["year"] else [today.year, today.year + 1]
                return _dates(core, tail, m, [_date(y, month, int(m["day"])) for y in years], today, one=True)
        m = NUMERIC.search(plain)
        if m:
            first, second, year = int(m[2]), int(m[4]), int(m[5])
            return _dates(core, tail, m, dict.fromkeys((_date(year, second, first), _date(year, first, second))), today)
        return None

    def short_days(self, core, tail):
        names, plain = {name[:3]: name.title() for name in DAYS}, _unquoted(core)
        found = list(SHORT_DAY.finditer(plain))
        if not found:
            return None
        text = core
        for m in reversed(found):
            text = text[:m.start()] + names[m[1][:3].casefold()] + text[m.end():]
        said = ui.words(dict.fromkeys(names[m[1][:3].casefold()] for m in found))
        return f"Do you mean {said}?", [(f"Yes, {said}", text + tail)]

    def vague_length(self, core, tail):
        m = VAGUE.search(core)
        if not m or m[1].isdigit() and m[2] and not m[3] and len(m[2]) > 1:
            return None                             # already an ordinary length: something else is missing
        amount = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "half a": .5, "half an": .5, "one and a half": 1.5}.get(m[1].casefold())
        amount = float(m[1]) if amount is None else amount
        more = 0 if not m[3] else 30 if "half" in m[3].casefold() else int(m[3])
        head = core[:m.start()]
        if m[2]:
            hours = m[2].casefold().startswith("h")
            if m[3] and not hours:
                return None                         # "45 minutes 30": not a length
            found = [round(amount * 60) + more if hours else round(amount)]
        else:
            found = [round(amount)] * (not m[3]) + ([round(amount * 60) + more] if amount <= 12 else [])
        return "How long should it last?", [(ui.length(n), f"{head} for {n} minutes{tail}") for n in found if 1 <= n <= 1440]

    def overnight(self, core, tail):
        m = OVERNIGHT.search(core)
        if not m:
            return None
        try:
            start, end = (_minutes(value) for value in m.groups())
        except Clarify:
            return None
        minutes = (end - start) % 1440 or 1440
        return ("The end is before the start time. Does it end the next day?",
                [(f"Yes, {ui.length(minutes)}", f"{core[:m.start()]} at {start // 60:02}:{start % 60:02} for {minutes} minutes{tail}")])

    def bad_length(self, core, tail):
        m = re.search(r"\s(?:for|lasting)\s+(\d+)\s*(minutes?|mins?|hours?|hrs?)$", core, re.I)
        if not m or 1 <= int(m[1]) * (60 if m[2][0] in "hH" else 1) <= 1440:
            return None
        head = core[:m.start()]
        return ("A length must be between 1 minute and 24 hours. How long should it last?",
                [(ui.length(n), f"{head} for {n} minutes{tail}") for n in (30, 60, 120)] + [("No length", head + tail)])

    def passed(self, core, tail):
        if not re.search(r"future|passed", self.problem(core) or ""):
            return None                                                     # something else is wrong
        today, plain, options = self.local.date(), _unquoted(core), []
        m = re.search(rf"\b(?:on\s+)?this\s+({'|'.join(DAYS)})\b", plain, re.I)
        if m:
            later = today + timedelta(days=(DAYS.index(m[1].casefold()) - today.weekday() - 1) % 7 + 1)
            options.append((ui.day(later), _swap(core, m, f"on {later}") + tail))
        m = re.search(r"\bon\s+(\d{4}-\d{2}-\d{2})\b", plain, re.I)
        if m:
            try:
                given = date.fromisoformat(m[1])
                if given > today:
                    return None                                             # too far ahead, not past
                later = today + timedelta(days=1) if given == today else _date(today.year, given.month, given.day)
                if later and later < today:
                    later = _date(today.year + 1, given.month, given.day)
            except ValueError:
                later = None
            if later:
                options.append((self.near(later), _swap(core, m, f"on {later}") + tail))
        return "That time has already passed. Use this date instead?", options

    def short_month(self, core, tail):
        if "clamp" not in (self.problem(core + tail) or ""):
            return None
        return ("Some months or years don’t have that date. What should happen then?",
                [("Use the last day instead", core + tail + "; clamp to month end"), ("Skip those", core + tail + "; skip invalid dates")])

    def twice(self, core, tail):
        m = re.search(r"\b(?:every\s+)?bi-?monthly\b", _unquoted(core), re.I)
        return m and ("Does bimonthly mean every two months, or twice a month?",
                      [("Every 2 months", _swap(core, m, "every 2 months") + tail),
                       ("1st and 15th", _swap(core, m, "every month on the 1st and 15th") + tail)])

    def clauses(self, core, tail):
        """The parts after semicolons as (readable, unreadable)."""
        parts = [part for part in (c.strip() for c in tail.split(";")) if part]
        bases = (core,) if self.problem(core) is None else PLAIN
        bad = [part for part in parts if all(self.problem(f"{base}; {part}") is not None for base in bases)]
        return [part for part in parts if part not in bad], bad

    def clause(self, core, tail):
        """A part after a semicolon that is no reminder: ask about it, never leave it out."""
        if not tail or any(found.search(_unquoted(core)) for found in (LUNAR, CALENDAR_WORD, OBSERVANCE)):
            return None
        good, bad = self.clauses(core, tail)
        odd = next((part for part in bad if not REMINDS.match(part)), None)
        if odd is None:
            return None
        rest = _joined(good + [part for part in bad if part != odd])
        said = re.sub(r"\btimes?\b", "occurrences", odd, flags=re.I)
        options = [(f"Yes, {odd}", f"{core} {said}{rest}")]
        if re.fullmatch(r"\d{1,4}", odd):
            options = [(f"Lasts {ui.length(int(odd))}", f"{core} for {odd} minutes{rest}"),
                       (f"Reminder {ui.before(int(odd))}", core + _joined(good + [f"{odd} minutes before"] + [part for part in bad if part != odd]))] if int(odd) else []
        shown = ui.label(odd, 60)
        if not any(self.usable(answer, 1) for _, answer in options):
            return (f"I couldn’t read “{shown}”, so nothing was saved. Send the request again without it, or write it before the "
                    "semicolon. After a semicolon I can read reminders, such as 15 minutes before or none.", [])
        return (f"What does {odd} mean here?" if odd.isdecimal() else f"I couldn’t read “{shown}” after the semicolon. Is it part of this schedule?",
                options)

    def reminder(self, core, tail):
        """Only for a reminder that could not be read. Every other clause stays."""
        good, bad = self.clauses(core, tail)
        if not tail or len(bad) > 1 or not all(REMINDS.match(part) for part in bad) or self.problem(core + "; none") is not None:
            return None
        return "When should I remind you?", [(name, core + _joined(good + [value])) for name, value in REMINDERS]

    def no_time(self, core, tail):
        plain = _unquoted(core)
        if re.search(r"\b(?:at|from)\s+\d|\d\s*(?:am|pm)\b|\d:\d", plain, re.I) or not SAYS_WHEN.search(plain):
            return None
        m = LATER.search(plain)
        head, rest = (core[:m.start()], core[m.start():]) if m else (core, "")
        return ("What time should it start? Choose one, or type a time such as 5:30 PM.",
                [(at, f"{head} at {at}{rest}{tail}") for at in TIMES], (f"{head} at ", rest + tail), (f"{head} ", rest + tail))

    def no_day(self, core, tail):
        base = schedule_command(core)
        m = TIMED.fullmatch(base)
        head, rest = (m[1], " " + m[2]) if m else (base, "")
        head = re.sub(r"\s+(?:some ?time(?:\s+(?:soon|later))?|soon|later)$", "", head, flags=re.I)
        title = re.sub(r"^schedule\s+", "", head, flags=re.I)
        plain = _unquoted(title)
        if (not 1 <= len(title.split()) <= 6 or SAYS_WHEN.search(plain) or not re.fullmatch(r'["“”\w][\w \'’"“”&.\-]*', title)
                or any(found.search(title) for found in (LUNAR, CALENDAR_WORD, OBSERVANCE))):
            return None
        today = self.local.date()
        return ("Which day? Choose one, or type a day such as Friday or 2027-01-15.",
                [(f"{word.title()}, {ui.day(today + timedelta(days=n), year=False)}", f"{head} on {today + timedelta(days=n)}{rest}{tail}")
                 for n, word in enumerate(("today", "tomorrow"))] + [("Every day", f"{head} every day{rest}{tail}")],
                (f"{head} ", rest + tail), (f"{head} on ", rest + tail))


def _unquoted(text):
    """`text` with quoted titles blanked out at the same positions."""
    return TITLE.sub(lambda m: "x" * len(m[0]), text)


def _joined(clauses):
    """Clauses after semicolons. "point" is only read at the end."""
    return "".join(f"; {part}" for part in sorted(clauses, key=lambda part: part.casefold() == "point"))


def _swap(text, match, value):
    return text[:match.start()] + value + text[match.end():]


def _minutes(value):
    from dincharya.recurring_intent import clock_text
    hour, minute = map(int, clock_text(re.sub(r"^(\d{1,2})\s*([ap]m)$", r"\1:00 \2", value.strip(), flags=re.I)).split(":"))
    return hour * 60 + minute


def _date(year, month, number):
    try:
        return date(year, month, number)
    except ValueError:
        return None


def _dates(core, tail, match, found, today, *, one=False):
    found = [d for d in found if d and d >= today][:1 if one else 2]
    lead = (match[1] or "on").casefold()
    lead = "from" if lead == "from" else lead
    return ("Is this the date?" if len(found) == 1 else "Which date do you mean?",
            [(ui.day(d), _swap(core, match, f"{lead} {d}") + tail) for d in found])
