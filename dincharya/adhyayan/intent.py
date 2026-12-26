"""Local, deterministic study requests for preview and clarification."""
from calendar import monthrange
from dataclasses import dataclass
from datetime import date
import re
from urllib.parse import urlsplit

from dincharya.gregorian import WEEKDAYS
from dincharya.local_intent import NEGATIVE, WRITE
from dincharya.lunar_intent import Clarify, DIGITS
from dincharya.recurring_intent import clock_text


@dataclass(frozen=True)
class LearningRequest:
    action: str
    fields: dict


_COMMAND = re.compile(
    r"/(learn|goals|goal|topics|topic|history|resource|plan|done|partial|skip|quiz|explain|review|progress|settings study)(?=\s|$)", re.I)
_MONTHS = "January February March April May June July August September October November December".split()
_DAYS = {key.lower(): i for i, day in enumerate(WEEKDAYS) for key in (day, day[:3])}
_CLOCK = r"(?:\d{1,2}(?::\d{2})?\s*[ap]m|\d{1,2}:\d{2})"
_MINUTES = r"(?:min(?:ute)?s?|मिनट)"
_PLAN_HELP = "Which days and time work? Try /plan Algebra Mon Wed 7pm 45 min."
_GOAL_HELP = "What would you like to learn? Try /learn Algebra by 30 June 2028, beginner, 4 hours a week."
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
    if not 1 <= len(value) <= 80 or not value.isprintable():
        raise Clarify("Which short title should I use? Try Linear algebra (1–80 characters).")
    return value


def _topic(value):
    parts = re.split(r"\s+/\s+", value)
    if len(parts) > 2 or value.startswith("/ ") or value.endswith(" /"):
        raise Clarify("Which topic do you mean? Try Algebra / Matrices.")
    return dict(topic=_title(parts[-1]), goal=_title(parts[0]) if len(parts) == 2 else None)


def _date(raw, today):
    try:
        if re.fullmatch(r"\d{4}-\d\d-\d\d", raw):
            result = date.fromisoformat(raw)
        else:
            match = re.fullmatch(r"(\d{1,2})\s+([a-z]+)(?:\s+(\d{4}))?", raw, re.I)
            if not match:
                raise ValueError
            day = int(match[1])
            month = next((i for i, name in enumerate(_MONTHS, 1)
                          if match[2].lower() in (name.lower(), name[:3].lower())), None)
            if month is None:
                raise ValueError
            if not match[3]:
                # Include the next leap day even across a non-leap century.
                for year in range(today.year, min(today.year + 9, 10000)):
                    if 1 <= day <= monthrange(year, month)[1] and date(year, month, day) >= today:
                        raise Clarify(f"Which year did you mean? For example, {day} {_MONTHS[month-1]} {year}.")
                raise ValueError
            result = date(int(match[3]), month, day)
    except Clarify:
        raise
    except ValueError:
        raise Clarify("Which full date did you mean? Try 30 June 2028.") from None
    if result < today:
        raise Clarify(f"Which date from today onward works? Try {today.isoformat()}.")
    return result


def _goal(raw, today, change=False):
    head, *options = re.split(r"\s*,\s*", raw)
    if head.lower().endswith(" no deadline"):
        head = head[:-len(" no deadline")]
        options.insert(0, "no deadline")
    parts = re.split(r"\s+by(?:\s+|$)", head, flags=re.I)
    if len(parts) > 2:
        raise Clarify(_GOAL_HELP)
    given = {}
    if len(parts) == 2:
        given["target_date"] = _date(parts[1], today)
    for option in options:
        value = option.lower()
        if value == "no deadline":
            name, answer = "target_date", None
        elif value in ("beginner", "intermediate", "advanced", "any level"):
            name = "skill_level"
            answer = None if value == "any level" else value
        elif value in ("academic", "career", "language", "spiritual", "general"):
            name, answer = "domain_tag", value
        elif value == "no weekly limit":
            name, answer = "weekly_minutes", None
        elif match := re.fullmatch(rf"(\d+)\s*(hours?|hrs?|{_MINUTES})\s+(?:a week|per week|weekly)", value):
            name = "weekly_minutes"
            answer = int(match[1]) * (60 if match[2].startswith("h") else 1)
            if not 1 <= answer <= 7 * 1440:
                raise Clarify("How much time per week? Try 4 hours a week.")
        else:
            raise Clarify(_GOAL_HELP)
        if name in given:
            raise Clarify("Which single value should I use? Try /learn Algebra, beginner, 4 hours a week.")
        given[name] = answer
    required = ("target_date", "skill_level", "weekly_minutes")
    if change:
        if not given or "domain_tag" in given:
            raise Clarify(_CHANGE_HELP)
        return LearningRequest("goal_change", dict(goal=_title(parts[0]), changes=given))
    fields = {key: given.get(key) for key in (*required, "domain_tag")}
    return LearningRequest("goal", dict(title=_title(parts[0]), **fields,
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
        raise Clarify("Which reference should I add? Try /resource Matrices book Chapter 2.")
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
    duration = start = until = count = None
    if length := re.match(rf"(\d+)\s*{_MINUTES}\b\s*", tail, re.I):
        duration = _duration(length[1])
        tail = tail[length.end():]
    for clause in re.split(r"\s+(?=from |until |for )", tail, flags=re.I) if tail else ():
        if clause.lower().startswith("from ") and start is None:
            start = _date(clause[5:].strip(), today)
        elif clause.lower().startswith("until ") and until is None and count is None:
            until = _date(clause[6:].strip(), today)
        elif (sessions := re.fullmatch(r"for\s+(\d+)\s+sessions?", clause, re.I)) and not count and not until:
            count = int(sessions[1])
            if count < 1:
                raise Clarify("How many sessions? Try for 12 sessions.")
        else:
            raise Clarify("Which single ending works? Try until 30 June 2028 or for 12 sessions.")
    if start and until and until < start:
        raise Clarify("When should the plan end? Try until " + start.isoformat() + ".")
    return LearningRequest("plan", dict(goal=_title(match[1]), weekdays=weekdays, clock=clock,
                                        duration=duration, start=start, until=until, count=count))


def _report(raw, result):
    """`longer` holds the longer names the numbers at the end could belong to. A name in quotes is exact."""
    minutes = score = out_of = None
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
    elapsed = re.search(rf"(?:^|[,\s]+)(\d+)\s*{_MINUTES}$", raw, re.I)
    if elapsed:
        minutes = int(elapsed[1])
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
    if re.fullmatch(r"(?:show (?:my )?(?:study |learning )?progress|(?:meri )?progress dikhao|"
                    r"(?:मेरी )?प्रगति दिखाओ)[.!।]?", raw, re.I):
        return "progress", ""
    if re.fullmatch(r"(?:what should I review(?: today)?|what(?:'s| is) due for review|"
                    r"aaj kya revise karun?|आज क्या दोहराऊँ)[?.।]?", raw, re.I):
        return "review", ""
    if (WRITE.search(raw) or NEGATIVE.search(raw) or re.search(
            r"[?？;]|\b(?:if|unless|maybe|might|would|could|should|kya|agar|na|mat|nahi|nahin|reminder|"
            r"reschedule|move|pause|stop|edit|update|postpone|snooze|without|possibly|suppose|wish|"
            r"what|why|how|when|whether|supposing|imagine|perhaps|shayad|yadi|kaise|kab|kal|"
            r"remind|baje|hota|hoti|hote)\b|n['’]t\b|अगर|क्या|नही|मत |याद दिल|रिमाइंड|शायद|यदि|"
            r"कैसे|कब |बजे|होता|होती|होते|(?:^| )ना ", raw, re.I)):
        return None
    for pattern in (r"I want to learn (.+)", r"mujhe (.+) seekhna hai", r"मुझे (.+) सीखना है"):
        if match := re.fullmatch(pattern, raw.rstrip(".!।"), re.I):
            return "learn", match[1]
    match = re.fullmatch(rf"(?:I (?:finished|completed) (.+?)|(.+?) ho gaya|(.+?) पूरा हो गया)"
                         rf"(?:,? (\d+ {_MINUTES}))?[.!।]?", raw, re.I)
    if match:
        topic = match[1] or match[2] or match[3]
        if re.match(r"/|(?:i|you|he|she|we|they|can|did|do|is|are|has|have|was|were|"
                    r"मैं|वह|हम|तुम|mujhe|maine|please) ", topic, re.I):
            return None
        if re.search(r"[,!।]|\.\s|\bat \d|\b(?:or|but|and then|tomorrow|every)\b", topic, re.I):
            return None
        return "done", topic + (f" {match[4]}" if match[4] else "")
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
        natural = _natural(raw)
        if not natural:
            return None
        name, value = natural
        if name == "learn" and re.search(r"\d\s*(?:am|pm|baje|bje|बजे)(?!\w)|\d:\d\d", value, re.I):
            raise Clarify("Is that a learning goal or a time in your calendar? For a goal, send /learn and what you want to learn. "
                          "For the calendar, start with Schedule, for example: Schedule yoga tomorrow at 6 AM.")
    if len(text) > 1000 or not text.isprintable():
        raise Clarify("Could you use one line of up to 1000 characters? Try /learn Algebra.")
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
    if name == "resource":
        return _resource(value)
    if name == "plan":
        return _plan(value, today)
    if name in ("done", "partial", "skip"):
        return _report(value, {"done": "done", "partial": "partial", "skip": "skipped"}[name])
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
