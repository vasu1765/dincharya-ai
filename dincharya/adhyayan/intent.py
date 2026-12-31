"""Local, deterministic study requests for preview and clarification."""
from dataclasses import dataclass
from datetime import date, timedelta
import re
from urllib.parse import urlsplit

from dincharya.adhyayan.goal_text import DATED_UNTIL, SPAN, SPENT, DateQuestion, read_date, spent, split_goal, tidy
from dincharya.gregorian import WEEKDAYS
from dincharya.local_intent import NEGATIVE, WRITE
from dincharya.lunar_intent import Clarify, DIGITS
from dincharya.plain_text import Sentence, whole
from dincharya.read_fields import COUNT, WEEKDAY, a_date, dates_in, number
from dincharya.recurring_intent import clock_text


@dataclass(frozen=True)
class LearningRequest:
    action: str
    fields: dict


_COMMAND = re.compile(
    r"/(learn|goals|goal|topics|topic|history|resources?|plan|done|partial|skip|quiz|explain|review|progress|settings study)(?=\s|$)", re.I)
_DAYS = {key.lower(): i for i, day in enumerate(WEEKDAYS) for key in (day, day[:3])}
_CLOCK = r"(?:\d{1,2}(?::\d{2})?\s*[ap]m|\d{1,2}:\d{2})"
_MINUTES = r"(?:min(?:ute)?s?|मिनट)"
_HOURS = r"(?:hours?|hrs?|h|ghant[ae]|घंट[ाे])"
_PLAN_HELP = "Which days and time work? Try /plan Algebra Mon Wed 7pm 45 min."
_CHANGE_HELP = ("What should I change? Try /goal finish Algebra, /goal archive Algebra, /goal reopen Algebra, "
                "/goal rename Algebra to Linear algebra, or /goal change Algebra by 30 July 2028, 3 hours a week.")
_REPORT_HELP = (
    'Which topic did you study? Try /done Matrices 40 min. Put a name that ends in numbers in quotes: /done "Chapter 1/2" 40 min.')
_SETTINGS_HELP = "Which setting would you like? Try /settings study 45 min, revision on."


def _word(value):
    """A matched keyword in plain lower case: case-insensitive matching also accepts dotless i and long s."""
    return value.translate(str.maketrans("ıİſ", "iis")).lower()


def _title(value):
    value = value.strip()
    if quoted := re.fullmatch(r"[\"“]([^\"“”]+)[\"”]", value):
        value = quoted[1].strip()
    if not 1 <= len(value) <= 80 or not value.isprintable():
        raise Clarify("Which short title should I use? Try Linear algebra (1–80 characters).")
    return value


def _topic(value):
    parts = re.split(r"\s+/\s+", value)
    if len(parts) > 2 or value.startswith("/ ") or value.endswith(" /"):
        raise Clarify("Which topic do you mean? Try Algebra / Matrices.")
    return dict(topic=_title(parts[-1]), goal=_title(parts[0]) if len(parts) == 2 else None)


def _goal(raw, today, change=False):
    """The goal in `raw`. An unreadable date is a DateQuestion that carries the rest of the goal, so one answer completes it."""
    title, given, question = split_goal(tidy(raw), today)
    if change:
        if not (given or question) or "domain_tag" in given:
            raise Clarify(_CHANGE_HELP)
        request = LearningRequest("goal_change", dict(goal=_title(title), changes=given))
        if question:
            question.request = request
            raise question
        return request
    request = goal_request(_title(title), given)
    if question:
        question.request = request
        raise question
    return request


def goal_request(title, given):
    required = ("target_date", "skill_level", "weekly_minutes")
    return LearningRequest("goal", dict(title=title, **{key: given.get(key) for key in (*required, "domain_tag")},
                                        missing=tuple(key for key in required if key not in given)))


def _rename(raw):
    """Every reading of "old to new": a title can contain "to" itself, and the existing titles decide."""
    pairs = [(raw[:m.start()], _title(raw[m.end():])) for m in re.finditer(r"\s+to\s+", raw, re.I)]
    if not pairs:
        raise Clarify("What should it be called? Try rename Algebra to Linear algebra.")
    return pairs


def _readings(found):
    return dict(found[0], readings=found) if len(found) > 1 else found[0]


def _lifecycle(raw, today):
    match = re.fullmatch(r"(finish|archive|reopen|rename|change)\s+(.+)", raw, re.I)
    if not match:
        if _word(raw) == "archived":
            return LearningRequest("goals", dict(archived=True))
        raise Clarify(_CHANGE_HELP)
    verb = _word(match[1])
    if verb == "change":
        return _goal(match[2], today, change=True)
    if verb == "rename":
        return LearningRequest("goal_change", _readings(
            [dict(goal=_title(old), changes={"title": new}) for old, new in _rename(match[2])]))
    return LearningRequest("goal_change", dict(goal=_title(match[2]), changes={
        "state": {"finish": "completed", "archive": "archived", "reopen": "active"}[verb]}))


def _topic_change(raw):
    match = re.fullmatch(r"(rename|reopen)\s+(.+)", raw, re.I)
    if not match:
        raise Clarify("What should I change? Try /topic rename Vectors to Vector spaces, or /topic reopen Vectors.")
    if _word(match[1]) == "reopen":
        return LearningRequest("topic_change", dict(**_topic(match[2]), changes={"state": "pending"}))
    return LearningRequest("topic_change", _readings([dict(**_topic(old), changes={"title": new}) for old, new in _rename(match[2])]))


def _topics(raw):
    goal, separator, names = raw.partition(":")
    titles = tuple(_title(name) for name in names.split(";")) if separator else ()
    if len(titles) > 50 or len({name.casefold() for name in titles}) != len(titles):
        raise Clarify("Which 1–50 distinct topics should I add? Try /topics Algebra: Vectors; Matrices.")
    return LearningRequest("topics", dict(goal=_title(goal), titles=titles))


def _resource(raw):
    match = re.fullmatch(r"(.+?)\s+(?:(link|book|note|video|other)\s+(.+)|(\S+://\S+))", raw, re.I)
    if not match:
        if re.search(r"\s(?:link|book|note|video|other)$|\w:\S", raw, re.I):
            raise Clarify("Which reference should I add? Try /resource Matrices book Chapter 2.")
        return LearningRequest("references", dict(_topic(raw)) if raw else dict(topic=None, goal=None))
    kind = _word(match[2] or "link")
    title, locator = match[3], None
    if kind == "link" or (kind == "video" and "://" in title):
        locator, title = match[3] or match[4], None
        try:
            url = urlsplit(locator)
            if url.scheme not in ("http", "https") or not url.hostname or re.search(r"\s", locator):
                raise ValueError
            _ = url.port
        except ValueError:
            raise Clarify("Which web link should I save? Try https://example.org/x.") from None
    elif "://" in title:
        raise Clarify("Which link should I save? Try /resource Matrices https://example.org/x.")
    return LearningRequest("resource", dict(**_topic(match[1]), kind=kind,
                                            title=_title(title) if title else None, locator=locator))


# "What references do I have for Vectors?", "Vectors ke notes dikhao". The gateway goes on only when the topic or goal exists.
_REFERENCE = r"(?:references?|resources?|links?|books?|notes?|videos?|study material|material|रेफरेंस|संदर्भ|किताबें|नोट्स|लिंक|वीडियो)"
_REFERENCES = tuple(re.compile(pattern, re.I) for pattern in (
    rf"(?:please )?(?:show|list|open|see|give|find)(?: me)? (?:all )?(?:the |my )?(?:saved )?{_REFERENCE} (?:for|of|on|about|in) (?P<name>.+)",
    rf"(?:what|which) (?:saved )?{_REFERENCE} (?:do i have|have i(?: got| saved)?|did i (?:save|add)|are (?:saved|there)) (?:for|on|about|in) (?P<name>.+)",
    r"what (?:did i save|have i saved) (?:for|under|about) (?P<name>.+)",
    rf"(?P<name>.+?) (?:ke|ki|ka|के|की|का) {_REFERENCE} (?:dikhao|dikha do|batao|bata do|dikhaiye|दिखाओ|दिखा दो|बताओ|दिखाइए)"))


def _references(raw):
    found = next((m for pattern in _REFERENCES if (m := pattern.fullmatch(raw.rstrip("?.!। ")))), None)
    return found and found["name"]


def _days(raw):
    raw = raw.lower()
    if raw in ("daily", "weekdays", "weekends"):
        return {"daily": tuple(range(7)), "weekdays": tuple(range(5)), "weekends": (5, 6)}[raw]
    days = set()
    for part in raw.split():
        bounds = part.split("-")
        if len(bounds) > 2 or any(day not in _DAYS for day in bounds):
            raise Clarify("Which days work? Try Mon Wed Fri or Mon-Fri.")
        first, last = _DAYS[bounds[0]], _DAYS[bounds[-1]]
        if first > last:
            raise Clarify("Which days work? Try Fri Sat Sun Mon.")
        days.update(range(first, last + 1))
    if not days:
        raise Clarify(_PLAN_HELP)
    return tuple(sorted(days))


def _clock(raw):
    try:
        return clock_text(re.sub(r"^(\d{1,2})\s*([ap]m)$", r"\1:00 \2", raw, flags=re.I))
    except Clarify:
        raise Clarify("What time works? Try 7pm or 19:00.") from None


def _duration(value):
    minutes = int(value)
    if not 5 <= minutes <= 480:
        raise Clarify("How long should a session last (5–480 minutes)? Try 45 min.")
    return minutes


def _plan(raw, today):
    control = re.fullmatch(r"(pause|resume|cancel)(?:\s+(.+))?", raw, re.I)
    if control:
        return LearningRequest("plan_" + _word(control[1]), dict(goal=_title(control[2]) if control[2] else None))
    move = re.fullmatch(r"(?:(.+?)\s+)?move\s+(.+)", raw, re.I)
    if move:
        goal = _title(move[1]) if move[1] else None
        if match := re.fullmatch(rf"to\s+({_CLOCK})", move[2], re.I):
            return LearningRequest("plan_time", dict(goal=goal, clock=_clock(match[1])))
        match = re.fullmatch(r"(\w+)\s+to\s+(\w+)", move[2].lower())
        if not match or match[1] not in _DAYS or match[2] not in _DAYS or _DAYS[match[1]] == _DAYS[match[2]]:
            raise Clarify("Which day should move? Try /plan move Fri to Sat.")
        return LearningRequest("plan_move", dict(goal=goal, moves=(_DAYS[match[1]], _DAYS[match[2]])))

    day = "|".join((*_DAYS, "daily", "weekdays", "weekends"))
    match = re.fullmatch(rf"(.+?)\s+((?:{day})\b.*?)\s+(?:at\s+)?({_CLOCK})(?:\s+(.*))?", raw, re.I)
    if not match:
        raise Clarify(_PLAN_HELP)
    weekdays = _days(match[2])
    clock = _clock(match[3])
    tail = match[4] or ""
    duration = start = until = count = question = None
    if length := re.match(rf"(\d+)\s*{_MINUTES}\b\s*", tail, re.I):
        duration = _duration(length[1])
        tail = tail[length.end():]
    for clause in re.split(r"\s+(?=from |until |till |for )", tail, flags=re.I) if tail else ():
        if clause.lower().startswith("from ") and start is None:
            start, question = _open_date(clause[5:], today, question, "start")
        elif clause.lower().startswith(("until ", "till ")) and until is None and count is None:
            until, question = _open_date(clause.split(" ", 1)[1], today, question, "until")
        elif (sessions := re.fullmatch(r"for\s+(\d+)\s+sessions?", clause, re.I)) and not count and not until:
            count = int(sessions[1])
            if count < 1:
                raise Clarify("How many sessions? Try for 12 sessions.")
        else:
            raise Clarify("Which single ending works? Try until 30 June 2028 or for 12 sessions.")
    request = LearningRequest("plan", dict(goal=_title(match[1]), weekdays=weekdays, clock=clock,
                                           duration=duration, start=start, until=until, count=count))
    if question:
        question.request = request
        raise question
    return check_plan(request)


def _open_date(raw, today, question, field):
    """(date, None), or (None, what to ask about it). Only one date of a request can wait for an answer."""
    try:
        return read_date(raw, today), question
    except DateQuestion as error:
        if question:
            raise
        error.field = field
        return None, error


def check_plan(request):
    start, until = request.fields["start"], request.fields["until"]
    if start and until and until < start:
        raise Clarify("When should the plan end? Try until " + start.isoformat() + ".")
    return request


def _report(raw, result):
    """`longer` holds the longer names the numbers at the end could belong to. A name in quotes is exact."""
    minutes = score = out_of = None
    raw = raw.translate(str.maketrans("“”", '""'))
    quoted = re.fullmatch(r'(?:(.+?)\s+/\s+)?"(.+)"(?:[,\s]\s*(.*))?', raw)
    if quoted:
        names, raw = dict(topic=_title(quoted[2]), goal=_title(quoted[1]) if quoted[1] else None), quoted[3] or ""
    full, longer = raw, []
    points = re.search(r"(?:^|\s+)(\d+)/(\d+)$", raw)
    if points:
        score, out_of = int(points[1]), int(points[2])
        if not 0 < out_of <= 10000 or score > out_of:
            raise Clarify("What was your score? Try /done Matrices 4/5.")
        longer.append(raw)
        raw = raw[:points.start()]
    elapsed = (re.search(rf"(?:^|[,\s]+)(\d+(?:\.\d+)?)\s*{_HOURS}(?:\s*(?:and\s+)?(\d+)\s*{_MINUTES})?$", raw, re.I)
               or re.search(rf"(?:^|[,\s]+)()(\d+)\s*{_MINUTES}$", raw, re.I))
    if elapsed:
        minutes = float(elapsed[1] or 0) * 60 + int(elapsed[2] or 0)
        if minutes != int(minutes):
            raise Clarify("How many minutes did you study? Try /done Matrices 40 min.")
        minutes = int(minutes)
        longer.append(raw)
        raw = raw[:elapsed.start()]
        if minutes > 1440:
            raise Clarify("How many minutes did you study? Try /done Matrices 40 min.")
    if quoted:
        if raw:
            raise Clarify(_REPORT_HELP)
        longer = []
    else:
        if not raw or re.search(rf"(?:^|\s)(?:[+-]?\d[\d./-]*\s*{_MINUTES}|\S*/\d+|\d+/\S*|[+-]\d+)$", raw, re.I):
            raise Clarify(_REPORT_HELP)
        names = _topic(raw)
    longer = tuple((re.split(r"\s+/\s+", name)[-1].strip(), full[len(name):]) for name in longer)
    return LearningRequest("report", dict(**names, result=result, minutes=minutes, score=score, out_of=out_of, longer=longer,
                                          tail=full[len(raw):] if longer else ""))


# The day of a report. "Kal" is yesterday only beside a word that tells of something done.
_TOLD = re.compile(r"(?<!\S)(?:maine|मैंने|studied|practi[sc]ed|revised|read|worked|did|spent|finished|completed|done|gay[aie]|liya|li|diya|kiya|padh[ai]|seekh[ai]|hu[ai]|"
                   r"गया|गई|गयी|लिया|ली|दिया|किया|पढ़[ाी]|सीख[ाी]|हुआ|हुई)(?![^\s,.!।])", re.I)
_ON = r"(?:(?:on|ko|,) )*"


WHICH_DAY = "Which day did you study? A report is for today or an earlier day, for example: /done Matrices 40 min yesterday, or on 8 December."


def _said_day(raw, today, command):
    """(`raw` without its day, the date) of "Vectors yesterday, 40 min", or None without a day. For a day that a report cannot have: Clarify
    in a command, and None as the date in a sentence, which counts only when it names a topic."""
    s, found = Sentence(raw), []
    def add(m, day):
        words = [n for n, at in enumerate(s.at) if m.start() <= at < m.end()]
        if not re.search(r"['’]s$", s.words[words[-1]][0], re.I):                      # "yesterday's homework" is a name
            s.take(m)
            found.append((s.words[words[0]].start(), s.words[words[-1]].end(), day))
    for pattern, back in ((rf"{_ON}(?:the )?day before yesterday", 2), (rf"{_ON}yesterday", 1), ("(?:beete |बीते )?kal(?: ko)?", 1), ("parso(?: ko)?", 2), ("today", 0)):
        if m := s.find(pattern):
            if back and whole("kal|parso").search(m[0]) and not (command or _TOLD.search(raw)):
                return None                                                             # "kal Vectors …": it can be tomorrow
            add(m, today - timedelta(days=back))
    if m := s.find(rf"({COUNT}) (day|week) (?:ago|before)"):
        back = number(m[1]) * (7 if m[2] == "week" else 1)
        add(m, today - timedelta(days=back) if 0 < back <= 3650 else None)
    for m, days, year in dates_in(s.free, today):
        before = [day for back in (0, 1) if (day := a_date(today.year - back, days[0].month, days[0].day)) and day <= today] if days and not year else list(days)
        near = before if year else [day for day in before if (today - day).days <= 100]
        add(s.find(rf"{_ON}{re.escape(m[0])}(?: ko)?"), near[0] if len(near) == 1 or near and not year else None)
    if m := s.find(rf"{_ON}(next )?(?:(?:last|this|past) )?({WEEKDAY})(?: ko)?"):
        back = (today.weekday() - next(n for n, name in enumerate(WEEKDAYS) if name.lower() == m[2])) % 7
        add(m, None if m[1] or not back and "last" not in m[0] else today - timedelta(days=back or 7))
    if m := s.find("tomorrow"):
        add(m, None)
    if not found:
        return None
    first, last, day = found[0]
    if len(found) > 1 or day is None or day > today:
        if not command and len(found) == 1:
            day = None
        else:
            raise Clarify(WHICH_DAY)
    return re.sub(r"\s+([,.!।])", r"\1", " ".join(f"{s.text[:first].rstrip(' ,')} {s.text[last:].lstrip(' ,') if not s.text[:first].strip() else s.text[last:]}".split())).strip(" ,"), day


def _dated(raw, today, result=None):
    """The report in `raw` when it names its day, else None. `result` is that of a command."""
    try:
        said = _said_day(raw, today, result is not None)
        if said is None:
            return None
        rest, day = said
        if result is None:
            natural = _natural(rest)
            natural = natural and (_studied(rest) or natural)
            if not natural or not (natural[0] == "done" or natural[0].startswith("studied ")):
                return None
            rest, result = natural[1], natural[0].split()[-1]
            return LearningRequest("report", {**_report(tidy(rest), result).fields, "day": day, "if_known": True, **({} if day else {"impossible": WHICH_DAY})})
        try:
            whole_name = _report(raw, result)                       # a topic can be called "Yesterday"
        except Clarify:
            whole_name = None
        return LearningRequest("report", {**_report(tidy(rest), result).fields, "day": day, "whole_name": whole_name})
    except Clarify:
        if result is None:
            return None
        raise


def _setting(value):
    if match := re.fullmatch(rf"(\d+)\s*{_MINUTES}", value):
        return "session_minutes", _duration(match[1])
    if value in ("revision on", "revision off"):
        return "revision_enabled", value.endswith(" on")
    if re.fullmatch(r"revision \d+(?: +\d+)*", value):
        intervals = tuple(map(int, value.split()[1:]))
        if len(intervals) <= 10 and 1 <= intervals[0] and intervals[-1] <= 3650 and tuple(sorted(set(intervals))) == intervals:
            return "revision_intervals", intervals
        raise Clarify("Which increasing intervals should I use? Try revision 1 3 7 14.")
    for pattern, key, low, high in (
        (r"pass (\d+)", "up_percent", 1, 100),
        (r"reset (\d+)", "reset_percent", 0, 99),
        (r"quiz (\d+)", "quiz_length", 1, 10),
        (r"limit (\d+) a day", "max_sessions_per_day", 1, 6),
    ):
        if match := re.fullmatch(pattern, value):
            if low <= int(match[1]) <= high:
                return key, int(match[1])
            raise Clarify(f"Which value between {low} and {high}? Try {value.replace(match[1], str(high))}.")
    if match := re.fullmatch(rf"window (.+?) ({_CLOCK})-({_CLOCK})", value):
        start, end = _clock(match[2]), _clock(match[3])
        if end <= start:
            raise Clarify("Which same-day window works? Try window Mon-Fri 18:00-21:00.")
        return "study_windows", (_days(match[1]), start, end)
    raise Clarify(_SETTINGS_HELP)


def _settings(raw):
    changes = {}
    enabled = None
    for value in re.split(r"\s*,\s*", raw.lower()) if raw else ():
        if value in ("on", "off") and enabled is None:
            enabled = value == "on"
            continue
        key, answer = _setting(value)
        if key == "study_windows":
            changes[key] = changes.get(key, ()) + (answer,)
        elif key in changes:
            raise Clarify(_SETTINGS_HELP)
        else:
            changes[key] = answer
    if changes.get("reset_percent", 0) >= changes.get("up_percent", 100):
        raise Clarify("Which lower reset score should I use? Try pass 80, reset 50.")
    return LearningRequest("settings", dict(changes=changes, enabled=enabled))


def _natural(raw):
    raw = re.sub(r"^I would like", "I'd like", raw, flags=re.I)
    if re.fullmatch(r"(?:show (?:my )?(?:study |learning )?progress|(?:meri )?progress dikhao|"
                    r"(?:मेरी )?प्रगति दिखाओ)[.!।]?", raw, re.I):
        return "progress", ""
    if re.fullmatch(r"(?:what should I review(?: today)?|what(?:'s| is) due for review|"
                    r"(?:what|which topics?) (?:do|should) I (?:have to |need to )?(?:review|revise)(?: (?:today|now|next))?|(?:is there )?anything (?:to|due for) (?:review|revise|revision)(?: today)?|"
                    r"(?:aaj )?(?:kya|kaun ?sa topic) (?:revise|dohra(?:na|un|u)?|repeat)(?: (?:karna|karun?|karoon))?(?: hai)?|aaj kya revise karun?|"
                    r"(?:आज )?क्या (?:दोहराऊँ|दोहराऊं|दोहराना है|रिवाइज करना है|रिवाइज करूँ))[?.।]?", raw, re.I):
        return "review", ""
    if (WRITE.search(raw) or NEGATIVE.search(raw) or re.search(
            r"[?？;]|\b(?:if|unless|maybe|might|would|could|should|kya|agar|na|mat|nahi|nahin|reminder|"
            r"reschedule|move|pause|stop|edit|update|postpone|snooze|without|possibly|suppose|wish|"
            r"what|why|how|when|whether|supposing|imagine|perhaps|shayad|yadi|kaise|kab|kal|"
            r"remind|baje|hota|hoti|hote)\b|n['’]t\b|अगर|क्या|नही|मत |याद दिल|रिमाइंड|शायद|यदि|"
            r"कैसे|कब |बजे|होता|होती|होते|(?:^| )ना ", raw, re.I)):
        return None
    for pattern in _OPENINGS:
        if match := re.fullmatch(pattern, raw.rstrip(".!।"), re.I):
            return "learn", ", ".join(filter(None, match.groups()))
    if match := re.fullmatch(r"(?:start learning|learn) (.+)", raw.rstrip(".!।"), re.I):
        return "maybe learn", match[1]
    match = re.fullmatch(rf"(?:I (?:finished|completed) (.+?)|(.+?) ho gaya|(.+?) पूरा हो गया)"
                         rf"(?:,?(?: in| after)? (\d+ {_MINUTES}))?[.!।]?", raw, re.I)
    if match:
        topic = match[1] or match[2] or match[3]
        if re.match(r"/|(?:i|you|he|she|we|they|can|did|do|is|are|has|have|was|were|"
                    r"मैं|वह|हम|तुम|mujhe|maine|please) ", topic, re.I):
            return None
        if re.search(r"[,!।]|\.\s|\bat \d|\b(?:or|but|and then|tomorrow|every)\b", topic, re.I):
            return None
        return "done", topic + (f" {match[4]}" if match[4] else "")
    return _studied(raw)


_LEARN = r"(?:seekhna|sikhna|seekhni|sikhni|seekhne|सीखना|सीखनी|सीखने)"
_OPENINGS = (
    r"(?:I want to|I['’]d like to|I(?: am|['’]m) (?:going|planning|hoping) to|I (?:plan|wish|need|have decided|hope) to|"
    r"my (?:goal|aim|target|plan|resolution) is to|help me(?: to)?|I['’]m trying to) (?:start (?:learning|to learn)|learn) (.+)",
    rf"(?:mujhe|मुझे) (.+?) {_LEARN} (?:hai|है)(?:,? ({SPAN}|{DATED_UNTIL}))?",
    rf"(?:(?:main|mai|mein|मैं) )?(.+?) {_LEARN} (?:chahta|chahti|चाहता|चाहती) (?:hoon|hun|hu|हूँ|हूं)(?:,? ({SPAN}|{DATED_UNTIL}))?")
# A finished topic, or time spent on one. The gateway goes on only when the topic exists.
_DONE_HI = r"(?:(?:is |are )?(?:done|finished|completed)|ho gay[ai]|हो (?:गया|गई|गयी)|padh (?:liya|li)|पढ़ (?:लिया|ली)|(?:khatam|khatm|complete|poora|pura|poori|puri|finish|ख़त्म|खत्म|पूरा|पूरी|समाप्त)(?: (?:ho gay[ai]|kar (?:liya|li|di|diya)|kiya|हो (?:गया|गई|गयी)|कर (?:लिया|ली|दिया|दी)|किया))?)"
_READ_HI = r"(?:padh[ai]|padh (?:liya|li)|kiya|ki|seekh[ai]|पढ़[ाी]|पढ़ (?:लिया|ली)|किया|की|सीख[ाी])"
_TOOK = r"(?:,? (?:(?:in|it took|took) )?(?:me )?(?P<time>{0})(?: (?:laga|lage|lag gaya|mein|me|में|लगा|लगे))?)?".format(SPENT)
_STUDIED = tuple((result, re.compile(pattern, re.I)) for result, pattern in (
    ("done", rf"(?:I(?: have|['’]ve)? (?:just )?)?(?:finished|completed|done|done with|finished with|(?:am|['’]m) done with)(?: with)? (?P<topic>.+?){_TOOK}"),
    ("partial", rf"(?:I(?: have|['’]ve)? (?:just )?)?(?:studied|practi[sc]ed|revised|read|worked on|did) (?P<topic>.+?),? (?:for )?(?P<time>{SPENT})"),
    ("partial", rf"(?:I(?: have|['’]ve)? (?:just )?)?(?:spent|did|put in) (?P<time>{SPENT}) (?:on|of|into|in|studying|learning|reading|practi[sc]ing|revising|with) (?P<topic>.+?)"),
    ("done", rf"(?:(?:maine|मैंने) )?(?P<topic>.+?) {_DONE_HI}{_TOOK}"),
    ("partial", rf"(?:(?:maine|मैंने) )?(?P<topic>.+?) (?P<time>{SPENT}) (?:tak |तक )?{_READ_HI}"),
    ("partial", rf"(?:(?:maine|मैंने) )?(?P<time>{SPENT}) (?:tak |तक )?(?P<topic>.+?) {_READ_HI}")))


def _studied(raw):
    raw = re.sub(r"^(?:today|aaj|आज),? | (?:today|just now|aaj|आज)$", "", raw.rstrip(".!। "), flags=re.I)
    for result, pattern in _STUDIED:
        match = pattern.fullmatch(re.sub(r"(?<=maine |मैंने )(?:aaj|आज) ", "", raw))
        minutes = match and match["time"] and spent(match["time"])
        if match and (minutes or not match["time"]):
            return "studied " + result, match["topic"] + (f" {minutes} min" if minutes else "")
    return None


def parse_learning(text: str, today: date) -> LearningRequest | None:
    """Parse an explicit study command or one affirmative, bounded sentence."""
    if not isinstance(text, str):
        return None
    raw = text.strip().translate(DIGITS)
    if command := _COMMAND.match(raw):
        name, value = _word(command[1]), raw[command.end():].strip()
    else:
        if raw.startswith("/"):
            return None
        if name := _references(raw):
            return LearningRequest("references", {**_topic(re.sub(r"^(?:the|my|meri|mere|mera) ", "", tidy(name), flags=re.I)), "if_known": True})
        raw = re.sub(r"(?<=\blearn )how to (?=\w)", "", raw, flags=re.I)
        if found := _dated(raw, today):
            return found
        natural = _natural(raw)
        if not natural:
            return None
        name, value = natural
        if name == "maybe learn":                       # "Learn Sanskrit by 31 December 2028, beginner": only the details make it a goal
            try:
                _, given, question = split_goal(tidy(value), today)
            except Clarify:
                return None
            if not (given or question) or re.search(r"\d\s*(?:am|pm)\b|\d:\d\d", value, re.I):
                return None
            name = "learn"
        if name.startswith("studied "):
            try:
                found = _report(tidy(value), name.split()[1])
            except Clarify:
                return None
            return LearningRequest("report", {**found.fields, "if_known": True})
        if name == "learn" and re.search(r"\d\s*(?:am|pm)\b|\d:\d\d", value, re.I):
            raise Clarify("Is that a learning goal or a time in your calendar? For a goal, send /learn and what you want to learn. "
                          "For the calendar, start with Schedule, for example: Schedule yoga tomorrow at 6 AM.")
    if len(text) > 1000 or not text.isprintable():
        raise Clarify("Could you use one line of up to 1000 characters? Try /learn Algebra.")
    if name in ("goal", "goals", "topic", "topics", "plan", "done", "partial", "skip", "progress", "history", "settings study"):
        value = tidy(value)
    if name == "learn":
        return _goal(value, today) if value else LearningRequest("goals", dict(archived=False))
    if name in ("goal", "goals"):
        return _lifecycle(value, today) if value else LearningRequest("goals", dict(archived=False))
    if name == "topic":
        return _topic_change(value)
    if name == "history":
        return LearningRequest("history", dict(goal=_title(value) if value else None))
    if name == "topics":
        return _topics(value)
    if name in ("resource", "resources"):
        return _resource(value)
    if name == "plan":
        if value.casefold().startswith("preview ") and "|" in value:
            goal, *parts = [s.strip() for s in value[8:].split("|")]
            usage = "Try /plan preview Algebra | Mon 7pm 45 min | Sat 10am 60 min."
            if not 2 <= len(parts) <= 7:
                raise Clarify(usage)
            slots = []
            for part in parts:
                match = re.fullmatch(rf"(.+?)\s+(?:at\s+)?({_CLOCK})\s+(\d+)\s*{_MINUTES}", part, re.I)
                if not match:
                    raise Clarify(usage)
                slots.append((_days(match[1]), _clock(match[2]), _duration(match[3])))
            return LearningRequest("plan_preview", dict(goal=_title(goal), slots=tuple(slots)))
        return _plan(value, today)
    if name in ("done", "partial", "skip"):
        result = {"done": "done", "partial": "partial", "skip": "skipped"}[name]
        try:
            return _dated(value, today, result) or _report(value, result)
        except Clarify as error:
            try:
                return LearningRequest("report", {**_report(value, result).fields, "or_ask": str(error)})
            except Clarify:
                raise error from None
    if name == "quiz":
        return LearningRequest("quiz", _topic(value))
    if name == "explain":
        parts = re.split(r"[:?]", value, maxsplit=1)
        question = parts[1].strip() if len(parts) == 2 else None
        if question is not None and not 1 <= len(question) <= 300:
            raise Clarify("What would you like explained? Try /explain Vectors: What is length?")
        return LearningRequest("explain", dict(**_topic(parts[0]), question=question))
    if name == "review":
        if value:
            raise Clarify("Would you like to see what’s due? Try /review.")
        return LearningRequest("review", {})
    if name == "progress":
        return LearningRequest("progress", dict(goal=_title(value) if value else None))
    return _settings(value)
