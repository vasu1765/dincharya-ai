"""Routines: on how many days of a week the owner did something. Counted from Done on linked schedules and from what the owner says; see
docs/engineering/M7-AROGYA.md. No advice and no judgement: "not marked" never means "not done"."""
from dataclasses import replace
from datetime import datetime, timedelta
import re

from dincharya import telegram_ui as ui
from dincharya.adhyayan.goal_text import SPENT, spent, tidy
from dincharya.tracker import Tracker
from dincharya.feedback_intent import IST
from dincharya.lunar_intent import DIGITS, printable
from dincharya.plain_text import guarded
from dincharya.read_fields import NUMBERS

OFF = "Routines are off. /settings arogya on turns them on."
ASK_ON = "I can track routines, but routines are off. Send /settings arogya on, then your message again. Nothing was saved."
BILL = r"(?:bill|bil|बिल)"
_BILLS = re.compile(r"(?:^| )(?:bills?|bil|बिल(?:ों)?)(?= |$)", re.I)      # "Track the electricity bill" is about a bill, never a routine
HELP = """

Routines: Track yoga, 5 times a week · Did yoga 40 minutes · Stop tracking yoga
/arogya shows your week."""
STEPS_HELP = "\n/steps Yoga shows your own steps · /steps Yoga | First step | Next step saves them"
TOO_LONG = "A day has at most 24 hours, so nothing was saved."
FAILED = "That did not work. Look at /arogya, then try again."
OUTCOMES = {"saved": "Saved. /arogya shows your week.", "study": "That is a study plan. /progress counts it.",
            "full": "You already have 10 routines. Stop one first, for example: Stop tracking yoga.",
            "taken": "That schedule already counts for another routine.", "gone": "That schedule changed in the meantime. Please send it again."}
# The same routine in both scripts. There is no general transliteration.
PAIRS = {"योग": "yoga", "वॉक": "walk", "व्यायाम": "exercise", "ध्यान": "meditation"}

_NAME = r"(?P<name>[^\d\"“”,;:?]{1,40}?)"
_WEEK = "(?:week|haft[ea]y?|(?:ह(?:फ\u093c?|\u095e)्त[ेा])|सप्ताह)"
_IN_WEEK = rf"(?:(?:(?:a|per|each|every|in a|in the|of the|of every|har|हर) |/ ?){_WEEK}|weekly|{_WEEK})(?: (?:mein|me|में))?"
_COUNT = r"(?:\d+|" + "|".join(sorted((re.escape(word) for word in NUMBERS if word not in ("a", "an")), key=len, reverse=True)) + ")"
# Small words around the number: "for five days", "kam se kam 5 din", "5 दिन के लिए".
_ABOUT = r"(?:(?:for|on|at least|at most|up to|about|around|only|just|max|maximum|minimum|nearly|roughly|kam se kam|lagbhag|kare?eb|sirf|कम से कम|लगभग|करीब|सिर्फ\u093c?) )*"
_SAID = rf"(?:{_ABOUT}(?P<low>{_COUNT}(?: (?:to|or|se|ya|से|या) | ?[-–] ?))?(?P<n>{_COUNT})(?: (?:times|days?|baar|bar|din|बार|दिन)| ?x)|{_ABOUT}(?P<word>once|twice|thrice))(?: (?:ke liye|tak|के लिए|तक))?"
_GOAL = re.compile(rf"(?:^|[, ]+)(?:(?:{_IN_WEEK} )?{_SAID}(?: {_IN_WEEK})?|(?:daily|every ?day|roz|rozana|har din|हर दिन|रोज\u093c?|\u0930\u094b\u095b))(?=[, ]|$)", re.I)
_A_WEEK = re.compile(rf"(?:^|[, ]+){_IN_WEEK}(?=[, ]|$)", re.I)
_KARO = r"(?:track|ट्रैक) (?:karo|karna|kar|kijiye|karein|करो|करना|करें|कीजिए)"
_TRACK = tuple(re.compile(pattern, re.I) for pattern in (rf"(?:please )?(?:start )?track(?:ing)? (?:of )?{_NAME}", rf"{_NAME}(?: ko| को)? {_KARO}", rf"{_KARO} {_NAME}"))
_STOP = tuple(re.compile(pattern, re.I) for pattern in (r"(?:please )?stop tracking " + _NAME, rf"{_NAME}(?: ko| को)? (?:track|ट्रैक) (?:karna|करना) (?:band|बंद) (?:karo|kar do|करो|कर दो)"))
# Words of a time, a date or a reminder: such a sentence is about the calendar.
_CALENDAR = re.compile(r"(?:^| )(?:a|an|per|each|every|day|days|week|month|year|today|tomorrow|yesterday|tonight|kal|aaj|parso|कल|आज|at|on|by|from|until|baje|बजे|times?|baar|बार|in|"
                       r"remind(?:er)?s?|schedules?|appointments?|not|nahi|nahin|mat|नहीं|मत)(?= |$)", re.I)
_DAY = re.compile(r"(?:^|[, ]+)(?:(?P<today>today|aaj|आज)|yesterday|kal|कल)(?=[, ]|$)", re.I)
_TIME = re.compile(rf"(?:^|[, ]+)(?:for )?(?P<time>{SPENT})(?! and )(?=[, ]|$)", re.I)
_KIYA = r"(?:kiya|ki|hua|hui|ho gay[ai]|kar (?:liya|li)|किया|की|हुआ|हुई|हो (?:गया|गई|गयी)|कर (?:लिया|ली))(?: (?:hai|tha|thi|है|था|थी))?"
_DONE = tuple(re.compile(pattern, re.I) for pattern in (
    rf"(?:I(?: have|['’]ve)? )?(?:just )?(?:did|done|finished|completed) (?:of )?(?:some )?{_NAME}", rf"(?:I(?: have|['’]ve)? )?spent (?:on|doing) {_NAME}",
    rf"{_NAME} (?:is )?(?:done|finished|completed)", rf"(?:maine |मैंने )?{_NAME} {_KIYA}"))
_WHICH_WEEK = re.compile(rf"(?:^|[, ]+)(?:in )?(?:this|last|is|pichh?le|इस|पिछले) {_WEEK}(?: (?:mein|me|में))?(?=[, ]|$)", re.I)
_TIMES = r"(?:kitni (?:baar|bar)|kitne din|कितनी बार|कितने दिन)"
_ASKED = tuple(re.compile(pattern, re.I) for pattern in (rf"how (?:often|many (?:times|days)) (?:did I do|have I done|did I) {_NAME}",
                                                         rf"(?:maine |मैंने )?{_TIMES} {_NAME} {_KIYA}", rf"(?:maine |मैंने )?{_NAME} {_TIMES} {_KIYA}"))

_MY = re.compile(r"(?:my|mera|meri|mere|apna|apni|apne|मेरा|मेरी|मेरे|अपना|अपनी|अपने) (?=\S)", re.I)


def without(pattern, text):
    """(the match of `pattern`, `text` without it)."""
    found = pattern.search(text)
    return found, re.sub(r" +", " ", text[:found.start()] + " " + text[found.end():]).strip(" ,") if found else text


def name_in(patterns, text):
    return next((m["name"].strip() for pattern in patterns if (m := pattern.fullmatch(text))), None)


@guarded
def read(text, now):
    """What a whole sentence says, with the name as it is written: ("show",), ("asked", name), ("track", name, goal or None), ("stop", name) or
    ("done", name, days ago, minutes; None without a length, 0 for one that no day has). None for everything else."""
    if text.casefold().strip() == "/arogya":
        return ("show",)
    if text.startswith("/") or len(text) > 200:
        return None
    text = re.sub(r"\s+", " ", text.translate(DIGITS)).strip()
    week, rest = without(_WHICH_WEEK, tidy(text.rstrip("? ")))
    if week and (name := name_in(_ASKED, rest)):
        return "asked", name
    if "?" in text:
        return None
    text = tidy(text)
    if name := name_in(_STOP, text):
        return "stop", name
    found, rest = without(_GOAL, text)
    if found and found["n"]:
        rest = without(_A_WEEK, rest)[1]            # "5 days of yoga a week"
    if (name := name_in(_TRACK, rest)) and not _CALENDAR.search(name) and not _BILLS.search(name) and not dated(rest, now):
        goal = found and not found["low"] and (int(n) if (n := found["n"] or "").isdigit() else NUMBERS[n.casefold()] if n else
                          {"once": 1, "twice": 2, "thrice": 3}.get((found["word"] or "").casefold(), 7))
        return "track", name, goal if goal and goal <= 7 else None
    day, rest = without(_DAY, text)
    time, rest = without(_TIME, rest)
    if name := name_in(_DONE, rest):
        minutes = spent(time["time"]) or 0 if time else None
        return "done", name, int(bool(day) and not day["today"]), minutes if minutes is None or minutes <= 1440 else 0
    return None


def dated(text, now):
    """Whether the calendar reads a date, a time of day or a repeat in `text`."""
    from dincharya.read_fields import read_fields
    said = read_fields(text, now.astimezone(IST))
    return bool(said.days or said.clocks or said.period or said.repeat or said.problem)


def key(name):
    name = " ".join(name.casefold().split())
    return PAIRS.get(name, name)


def spoken(minutes):
    hours, rest = divmod(minutes, 60)
    return " ".join(([f"{hours} h"] if hours else []) + ([f"{rest} min"] if rest or not hours else []))


def when(day, today):
    return {0: "today", 1: "yesterday"}.get((today - day).days) or ui.day(day)


def span(monday, names):
    """"Mon 14 to Sun 20 Dec", "28 Dec to 3 Jan"; the years only when there are two."""
    sunday = monday + timedelta(days=6)
    first, last = (f"{d:%a} " * names + str(d.day) for d in (monday, sunday))
    years = monday.year != sunday.year
    return f"{first}{f' {monday:%b}' if monday.month != sunday.month else ''}{f' {monday.year}' if years else ''} to {last} {sunday:%b}{f' {sunday.year}' if years else ''}"


class Arogya(Tracker):
    domain = "arogya"
    steps_available = False
    steps_help = "/steps Yoga shows your own steps. To add or replace them, send /steps Yoga | First step | Next step. To clear, send /steps Yoga | -"
    failed = FAILED
    prefix = "ar/undo/"
    undo_call = "undo_routine_record(%s,%s,%s)"

    @staticmethod
    def installed(conn):
        return conn.execute("SELECT to_regprocedure('beta.routine_days(bigint,bigint,date,date)') IS NOT NULL").fetchone() == (True,)

    def routines(self):
        """Rows of (id, name, weekly goal, created, linked schedules with their earlier and later versions)."""
        return self.sql("routines(%s,%s)").fetchall()

    def routine(self, name):
        """The active routine that `name` means: with its "my" when a routine is called so, else without."""
        rows = self.routines()
        return next((row for said in (name, _MY.sub("", name, count=1)) for row in rows if key(row[1]) == key(said)), None)

    # -- messages ------------------------------------------------------------------------------------------------
    def meant(self, text, now):
        """What `text` asks of routines, or None when it is something else, a question is waiting or routines are off."""
        if self.steps_available and text.partition(" ")[0].casefold() == "/steps":
            return "steps", text.partition(" ")[2]
        found = read(text, now)
        if found is None or found == ("show",):
            return found
        if self.waiting(now):
            return None
        if not self.enabled():
            return ("off",) if found[0] == "track" and found[2] else None       # a weekly goal: nothing else is meant
        return found if found[0] == "track" or self.routine(found[1]) else None

    def beside(self, text, now):
        """Whether the answer to `text` asks nothing, so that an open question can stay open."""
        found = self.meant(text, now)
        return found is not None and found[0] != "track" and not (found[0] == "steps" and "|" in text)

    def message(self, request, text, m, now):
        """The reply to a sentence about a routine, or None when `text` is something else."""
        found = self.meant(text, now)
        if found is None:
            return None
        asked = found[0] in ("show", "asked") or found[0] == "steps" and "|" not in text
        return self.answered(request, now, lambda: self.reply_to(found, text, datetime.fromtimestamp(m["date"], IST), now), "area/routines" if asked else None)

    def reply_to(self, found, text, sent, now):
        what, *rest = found
        if what == "steps":
            return self.steps(*rest) if self.enabled() else (OFF, None)
        if what == "show":
            return (self.week(now) if self.enabled() else OFF), None
        if what == "off":
            return ASK_ON, None
        if what == "track":
            return self.track(*rest)
        key_, name, *_ = self.routine(rest[0])
        if what == "asked":
            return self.week(now, key_), None
        if what == "stop":
            self.sql("stop_routine(%s,%s,%s)", key_)
            return f"{name} is no longer tracked. Its records and schedule stay.", None
        _, ago, minutes = rest
        if minutes == 0:
            return TOO_LONG, None
        record = "record", key_, name, sent.date() - timedelta(days=ago), minutes
        if as_study := self.as_study(text, rest[0], now):
            return f"Is {name} here the routine or the study topic?", [[("Routine", ("routine", *record)), ("Study topic", ("routine", "study", as_study, int(sent.timestamp())))]]
        return record

    def as_study(self, text, name, now):
        """`text` with the study topic that `name` can also mean, or None. The name counts as written and without its "my"."""
        study = self.review.study
        if study is None or not study.enabled():
            return None
        titles = [t["title"] for g in study.goals() for t in g["topics"]]
        title = next((title for said in (name, _MY.sub("", name, count=1)) for title in titles if key(title) == key(said)), None)
        text = re.sub(r"\s+", " ", text.translate(DIGITS))
        text = title and re.sub(re.escape(name), lambda _: title, text, count=1, flags=re.I)
        return text if text and study.claims(text, now) else None

    def record(self, request, now, routine, name, day, minutes):
        saved, = self.sql("record_routine(%s,%s,%s,%s,%s,%s)", request, routine, day, minutes).fetchone()
        return (f"Saved: {self.done(name, day, minutes, now)}" if saved else f"{name} is no longer tracked. Nothing was saved."), saved

    @staticmethod
    def done(name, day, minutes, now):
        return f"{name} · {when(day, now.astimezone(IST).date())}" + (f" · {spoken(minutes)}." if minutes else ".")

    # -- owner-written routine steps -----------------------------------------------------------------------------
    def steps(self, command):
        """The owner's own checklist, displayed on request. The preview keeps the revision it showed."""
        title, *items = [part.strip() for part in command.split("|")]
        if not title or len(items) > 8 or any(not printable(step) or not 1 <= len(step) <= 120 for step in items):
            return self.steps_help + " Use up to 8 steps of 120 characters each.", None
        found = self.routine(title)
        if not found:
            return "Choose a tracked routine from /arogya.", None
        routine, name, *_ = found
        row = self.sql("routine_steps(%s,%s,%s)", routine).fetchone()
        if not row:
            return "That routine changed. Check /arogya.", None
        version, saved = row

        def numbered(lines):
            return "\n".join(f"{i}. {line}" for i, line in enumerate(lines, 1))

        if not items:
            return (f"Your steps for {name}\n{numbered(saved)}" if saved else f"No steps for {name} yet. {self.steps_help}"), None
        if items == ["-"]:
            items = []
        if items == saved:
            return f"Your steps for {name} are already the same.", None
        before = f"\nCurrent steps\n{numbered(saved)}" if saved else ""
        after = f"\nNew steps\n{numbered(items)}" if items else ""
        action = ("routine", "steps", routine, version, items)
        button = "Save" if items else "Clear"
        return (f"{button} your steps for {name}?{before}{after}",
                [[(button, action), ("Cancel", ("routine", "no"))]])

    # -- starting a routine --------------------------------------------------------------------------------------
    def track(self, name, goal):
        known = self.routine(name)
        name = _MY.sub("", name, count=1)
        name = known[1] if known else name[0].upper() + name[1:]
        if goal is None:
            return "On how many days a week?", [[(str(n), ("routine", "track", name, n)) for n in days] for days in (range(1, 5), range(5, 8))]
        from dincharya.daily_choices import named
        names = {name, key(name), *(other for other, latin in PAIRS.items() if latin == key(name))}
        found = [row for row in self.review.active_rules() if any(named(row[2], one) for one in names) and not (known and row[0] in known[4])]
        rows = found[:8]
        if len(rows) > 1 or rows and known and known[4]:
            labels = [self.schedule(row) for row in rows]
            more = " More than eight fit. For another one, name the schedule more exactly." if len(found) > 8 else ""
            return ("\n".join([f"Which schedule belongs to {name}?{more}", *(labels if any(len(label) > 40 for label in labels) else ())]),
                    [[(label, ("routine", "link", name, goal, row[0]))] for label, row in zip(labels, rows)] + [[("None of these", ("routine", "link", name, goal, None))]])
        return self.preview(name, goal, rows[0] if rows else None, known, False)

    def schedule(self, row):
        return f"{ui.label(row[2], 60)} · {ui.label(self.review.repeat_text(row), 160)}"

    def preview(self, name, goal, row, known, refused):
        if row is None:
            about = ("Its schedules stay." if known and known[4] else
                     ("No schedule belongs to it." if refused else f"No schedule is called {name.casefold()}.") + " Only what you tell me counts.")
        elif row[6]:
            about = f"Done on this reminder counts: {self.schedule(row)}."
        else:
            about = f"This schedule has no reminder, so there is no Done button: {self.schedule(row)}. Tell me: {name.casefold()} done."
        return (f"Routine: {name} · goal {goal} day{'s' * (goal != 1)} a week. {about}",
                [[("Save", ("routine", "save", name, goal, row and row[0])), ("Don’t save", ("routine", "no"))]])

    def act(self, request, answer, m, now):
        """Do what a pressed or typed answer to a question above stands for."""
        what, *rest = answer
        if what == "study":
            return self.study(request, *rest, m, now)

        def reply():
            if not self.enabled():
                return OFF, None
            if what == "steps":
                saved, = self.sql("set_routine_steps(%s,%s,%s,%s::integer,%s::text[])", *rest).fetchone()
                if not saved:
                    return "That routine changed. Check /steps with its name.", None
                return ("Steps saved." if rest[-1] else "Steps cleared."), None
            if what == "record":
                return answer
            if what == "track":
                return self.track(*rest)
            if what == "link":
                name, goal, rule = rest
                row = next((row for row in self.review.active_rules() if row[0] == rule), None)
                return (OUTCOMES["gone"], None) if rule and row is None else self.preview(name, goal, row, self.routine(name), True)
            if what == "save":
                return OUTCOMES[self.sql("save_routine(%s,%s,%s,%s,%s)", *rest).fetchone()[0]], None
            return "Nothing was saved.", None

        return self.answered(request, now, reply)

    def study(self, request, text, date, m, now):
        """Hand a report to learning as it was written: its days are those of the original message, also when midnight has passed since."""
        study, sent, m = self.review.study, datetime.fromtimestamp(date, IST), {**m, "text": text, "date": date}
        result = study.message({"update_id": request, "message": m}, m, text, sent)
        if study.pending:                               # learning asks for the length: the full time to answer, for the same day
            _, what, learning = study.pending
            if what == "report" and not learning.fields.get("day"):
                learning = replace(learning, fields={**learning.fields, "day": sent.date()})
            study.pending = now.timestamp() + 900, what, learning
        return result

    # -- the week ------------------------------------------------------------------------------------------------
    def weeks(self, now):
        """Two weeks, this one first: (Monday, [(id, name, goal, marked days, minutes, days without a mark)])."""
        today = now.astimezone(IST).date()
        monday = today - timedelta(days=today.weekday())
        routines, found = self.routines(), self.sql("routine_days(%s,%s,%s,%s)", monday - timedelta(days=7), today).fetchall()
        result = []
        for first in (monday, monday - timedelta(days=7)):
            last, lines = first + timedelta(days=6), []
            for routine, name, goal, created, _ in routines:
                days = [row for row in found if row[0] == routine and first <= row[1] <= last]
                marked = {row[1] for row in days if row[3]}
                if marked or created.astimezone(IST).date() <= last:
                    lines.append((routine, name, goal, len(marked), sum(row[4] or 0 for row in days),
                                  sorted({row[1] for row in days if row[2] and row[1] < today} - marked)))
            result.append((first, lines))
        return result

    def week(self, now, only=None):
        if not self.routines():
            return "You have no routines yet. For example: Track yoga, 5 times a week"
        parts = []
        for title, names, (monday, lines) in zip(("This week", "Last week"), (True, False), self.weeks(now)):
            told = []
            for routine, name, goal, marked, minutes, missing in lines:
                if only in (None, routine):
                    told.append(f"{name}: {marked} of {goal} day{'s' * (goal != 1)}" + (f" · {spoken(minutes)} reported" if minutes else ""))
                    told += ["Not marked: " + ", ".join(f"{d:%a}" for d in missing)] if missing else []
            if told:
                parts.append("\n".join([f"{title} ({span(monday, names)})", *told]))
        return "\n\n".join(parts)

    def morning_line(self, now):
        """One line for the morning message, "" without a routine or with routines off. On Monday it is about last week."""
        if not self.enabled():
            return ""
        last = now.astimezone(IST).weekday() == 0
        _, lines = self.weeks(now)[last]
        return ui.label(f"Routines {'last' if last else 'this'} week: " + " · ".join(f"{name} {marked} of {goal}" for _, name, goal, marked, *_ in lines) + ".", 250) if lines else ""
