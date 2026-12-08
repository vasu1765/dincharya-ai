"""Conservative local language recognition. Results never authorize writes."""
from dataclasses import dataclass, field
from datetime import date, timedelta
import re

from dincharya.daily_queries import read_command
from dincharya.feedback_intent import CIVIL_IN, IST, civil_relative
from dincharya.lunar_intent import Clarify, DIGITS, FIELDS, TITHIS
from dincharya.recurring_intent import (_CLOCK, CIVIL_ELAPSED, CIVIL_RANGE, CIVIL_SELECTOR, CIVIL_SHAPE,
                                        clock_text, notification)

REGISTRY = frozenset(("create", "modify", "cancel", "agenda", "upcoming",
                      "rules", "date", "panchang", "help", "status"))
READ = {"/today": "agenda", "/tomorrow": "agenda", "/upcoming": "upcoming",
        "/rules": "rules", "/date": "date", "/panchang": "panchang",
        "/help": "help", "/status": "status"}
NEGATIVE = re.compile(r"\b(?:don't|dont|do not|never|not|cannot|can't|avoid|mat|nahin|nahi)\b|मत|नहीं", re.I)
HYPOTHETICAL = re.compile(r"^(?:can|could|would|should|may|might|what if|if|is it possible|kya|क्या)\b", re.I)
WRITE = re.compile(r"\b(?:schedule|book|create|add|cancel|delete|remove|modify|change|reschedule|remind)\b|"
                   r"(?:शेड्यूल|रद्द|बदल|याद दिला|schedule karo|cancel karo)", re.I)
WEEKDAY = r"(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)"
CLOCK = r"\d{1,2}(?::\d{2})?\s*(?:am|pm)"
CIVIL_WHEN = rf"today|tomorrow|on \d{{4}}-\d{{2}}-\d{{2}}|every day|daily|every {WEEKDAY}"
PATTERN = re.compile(
    rf"^(?:please\s+)?(?:schedule|book)\s+(?P<title>[\w][\w '\-]{{0,59}}?)\s+"
    rf"(?P<when>{CIVIL_WHEN})"
    rf"\s+at\s+(?P<clock>{CLOCK})(?P<tail>.*)$", re.I)
MISSING_CLOCK = re.compile(
    rf"(?:please\s+)?(?:schedule|book|create|add)\s+(?P<title>[\w][\w '\-]{{0,59}}?)\s+"
    rf"(?P<when>{CIVIL_WHEN})", re.I)
HINGLISH = re.compile(
    r"^(?P<when>aaj|kal)\s+(?P<period>subah|shaam)\s+(?P<hour>\d{1,2})\s+baje\s+"
    r"(?P<title>[\w][\w '\-]{0,59}?)\s+schedule\s+karo[.!]?$", re.I)
LUNAR = re.compile(r"\b(?:tithi|ekadashi|purnima|amavasya|lunar)\b|तिथि|एकादशी|पूर्णिमा|अमावस्या", re.I)


@dataclass(frozen=True)
class Recognition:
    disposition: str
    kind: str | None = None
    parameters: dict = field(default_factory=dict)
    request: str | None = None
    reason: str = ""


def _legacy_recognize(text, now, preferences=None):
    """Interpret bounded syntax. Unsupported details never disappear from a draft.

    Preferences are reserved for a future versioned contract. No preference is
    assumed by this version.
    """
    if preferences is not None or not isinstance(text, str) or not text.strip() or len(text) > 1000 or "\n" in text:
        return Recognition("clarify", reason="unsupported_input_or_preferences")
    raw = text.translate(DIGITS).strip()
    command = read_command(raw)
    if command:
        return Recognition("resolved", READ[command], {"command": command}, command)
    if WRITE.search(raw) and (NEGATIVE.search(raw) or HYPOTHETICAL.search(raw) or raw.endswith("?")):
        return Recognition("clarify", reason="non_affirmative_write")
    if LUNAR.search(raw) and WRITE.search(raw):
        words = set(re.findall(r"[^\W_]+", raw.casefold()))
        paksha = [name for name, aliases in FIELDS["paksha"].items() if words.intersection(aliases.split())]
        months = [name for name, aliases in FIELDS["month"].items() if words.intersection(aliases.split())]
        tithis = [i for i, aliases in enumerate(TITHIS, 1) if words.intersection(aliases.split())]
        if not paksha:
            if words.intersection(("purnima", "poornima", "पूर्णिमा")):
                paksha = ["shukla"]
            elif words.intersection(("amavasya", "अमावस्या")):
                paksha = ["krishna"]
        lunar_parameters = {
            "calendar": "lunar", "paksha": paksha[0] if len(paksha) == 1 else None,
            "month": months[0] if len(months) == 1 else None,
            "tithi": tithis[0] if len(tithis) == 1 else None,
            "recurrence": "monthly" if re.search(r"every (?:month|ekadashi)", raw, re.I) else
                          "annual" if re.search(r"every year", raw, re.I) else None,
        }
        lunar_head = re.match(r"(?:schedule|book)\s+([\w][\w '\-]{0,59}?)\s+(?:every|on)\b", raw, re.I)
        clock_match = re.search(rf"\bat\s+({CLOCK})\b", raw, re.I)
        if lunar_head:
            lunar_parameters["title"] = lunar_head[1]
        if clock_match:
            try:
                lunar_parameters["time"] = clock_text(re.sub(
                    r"^(\d{1,2})\s*([ap]m)$", r"\1:00 \2", clock_match[1].strip(), flags=re.I))
            except Clarify:
                return Recognition("clarify", "create", lunar_parameters, reason="invalid_time")
        return Recognition("clarify", "create", lunar_parameters, reason="lunar_qualification_required")
    if re.search(r"\b(?:modify|change|reschedule|cancel|delete|remove)\b|रद्द|बदल", raw, re.I):
        return Recognition("clarify", "cancel" if re.search(r"cancel|delete|remove|रद्द", raw, re.I) else "modify",
                           reason="select_owner_bound_rule")
    match = PATTERN.fullmatch(raw.rstrip(".!"))
    hindi = HINGLISH.fullmatch(raw)
    if hindi:
        if hindi["when"].casefold() == "kal":
            return Recognition("clarify", "create", reason="ambiguous_kal")
        match_data = (hindi["title"], "today", hindi["hour"] + (" AM" if hindi["period"].casefold() == "subah" else " PM"), "")
    elif match:
        match_data = (match["title"], match["when"], match["clock"], match["tail"])
    else:
        return Recognition("unresolved")
    title, when, clock, tail = match_data
    try:
        clock = clock_text(re.sub(r"^(\d{1,2})\s*([ap]m)$", r"\1:00 \2", clock.strip(), flags=re.I))
        options = tail.strip()
        offsets = []
        if options:
            if not options.startswith(";"):
                duration = re.fullmatch(r"for (one|1|[0-9]{1,3}) (minute|minutes|hour|hours)", options, re.I)
                if duration:
                    amount = 1 if duration[1].casefold() == "one" else int(duration[1])
                    minutes = amount * (60 if duration[2].casefold().startswith("hour") else 1)
                    if 1 <= minutes <= 1440:
                        return Recognition("clarify", "create",
                                           {"title": title, "time": clock, "duration_minutes": minutes},
                                           reason="duration_not_supported_by_backend")
                return Recognition("clarify", "create", reason="unsupported_parameters")
            offsets = notification(options[1:].strip())
        day = (date.fromisoformat(when[3:]) if when.casefold().startswith("on ") else
               now.astimezone(IST).date() + timedelta(days=1 if when.casefold() == "tomorrow" else 0))
        request = civil_relative(f"Schedule {title} {when} at {clock}; " +
                                 ("none" if not offsets else ", ".join("at start" if n == 0 else f"{n} minutes before" for n in offsets)), now)
    except (ValueError, Clarify):
        return Recognition("clarify", "create", reason="invalid_date_time_or_offsets")
    return Recognition("resolved", "create", {"title": title, "when": when.casefold(),
                       "time": clock, "offset_minutes": offsets, "date": day.isoformat()
                       if when.casefold() in ("today", "tomorrow") or when.casefold().startswith("on ") else None}, request)


# The contract is deliberately independent of dispatcher and provider APIs.
# Values which do not yet fit an approved backend remain visible for review.
@dataclass(frozen=True)
class Action:
    kind: str
    affirmative: bool
    reason: str = ""


ACTIONS = {
    "create": re.compile(r"(?<!\w)(?:schedul(?:e|ing|ed)|book(?:ing|ed)?|creat(?:e|ing|ed)|add(?:ing|ed)?|remind(?:ing|ed)?|set up|schedule karo|yaad dilao)(?!\w)|शेड्यूल|निर्धारित|याद दिला", re.I),
    "modify": re.compile(r"(?<!\w)(?:modify|change|reschedule|edit|badlo)(?!\w)|बदल", re.I),
    "cancel": re.compile(r"(?<!\w)(?:cancel|delete|remove|cancel karo|hatao)(?!\w)|रद्द|हटाओ", re.I),
}
NON_AFFIRMATIVE = re.compile(
    r"(?<!\w)(?:don't|do not|dont|never|not|cannot|can't|avoid|mat|nahin|nahi|"
    r"what if|if|whether|suppose|hypothetically|can|could|would|should|may|might|"
    r"how|why|when|what|explain|describe|example|quote|quoted|imagine)(?!\w)|"
    r"मत|नहीं|क्या|कैसे|क्यों|उदाहरण|यदि|अगर", re.I)
QUOTED_COMMAND = re.compile(r'''^\s*['"“‘].*(?:schedule|book|cancel|modify|remind|शेड्यूल|रद्द).*['"”’]\s*[.!?]?$''', re.I)
DURATION = re.compile(r"(?:for|lasting|duration|के लिए|ke liye)\s+(one|ek|एक|[0-9]{1,3})\s*(minutes?|mins?|hours?|hrs?|मिनट|घंटे|घंटा|ghante|ghanta)(?!\w)", re.I)
LOCATION = re.compile(r"(?:\bin\s+|\bat\s+|\bfrom\s+|में\s+)(new delhi|delhi|mumbai|bengaluru|kolkata|paris|london|दिल्ली|मुंबई)(?!\w)", re.I)
TIMEZONE = re.compile(r"(?<!\w)([A-Za-z_]+/[A-Za-z_]+|IST|UTC(?:[+-]\d{1,2}(?::\d{2})?)?|GMT|EST|PST)(?!\w)", re.I)
OBSERVANCE_WORDS = re.compile(r"ekadashi|janmashtami|diwali|holi|navami|shivaratri|स्मार्त|एकादशी|जन्माष्टमी|दिवाली", re.I)


def identify_action(text):
    actions = [name for name, pattern in ACTIONS.items() if pattern.search(text)]
    if not actions:
        return None
    if len(actions) != 1:
        return Action(actions[0], False, "conflicting_actions")
    if NON_AFFIRMATIVE.search(text) or QUOTED_COMMAND.search(text) or text.rstrip().endswith("?"):
        return Action(actions[0], False, "non_affirmative_write")
    return Action(actions[0], True)


def extract_parameters(text):
    result = {}
    civil = PATTERN.fullmatch(text.strip().rstrip(".!"))
    if civil:
        result["title"] = civil["title"]
        result["when"] = civil["when"].casefold()
        try:
            result["time"] = clock_text(re.sub(
                r"^(\d{1,2})\s*([ap]m)$", r"\1:00 \2", civil["clock"].strip(), flags=re.I))
        except Clarify:
            pass
        options = civil["tail"].strip()
        if options.startswith(";"):
            try:
                result["offset_minutes"] = notification(options[1:].strip())
            except Clarify:
                result["notification_text"] = options[1:].strip()
    duration = DURATION.search(text)
    if duration:
        number = 1 if duration[1].casefold() in ("one", "ek", "एक") else int(duration[1])
        result["duration_minutes"] = number * (60 if duration[2].casefold().startswith(("h", "घ", "g")) else 1)
    location = LOCATION.search(text)
    if location:
        result["location"] = location[1]
    zone = TIMEZONE.search(text)
    if zone:
        result["timezone"] = zone[1]
    if OBSERVANCE_WORDS.search(text):
        result["observance"] = OBSERVANCE_WORDS.search(text)[0]
    return result


def validate_parameters(parameters):
    duration = parameters.get("duration_minutes")
    if duration is not None and not 1 <= duration <= 1440:
        return "invalid_duration"
    if duration is not None:
        return "duration_not_supported_by_backend"
    if "location" in parameters or "timezone" in parameters:
        return "location_timezone_requires_review"
    return ""


CLARIFICATIONS = {
    "non_affirmative_write": "Please state explicitly if you want to create or change a schedule.",
    "conflicting_actions": "Please request one action at a time.",
    "duration_not_supported_by_backend": "Duration cannot yet be saved. Please request a start time without a duration.",
    "invalid_duration": "Give a duration from one minute to 24 hours.",
    "location_timezone_requires_review": "This location or timezone needs review. The current supported profile is Delhi, Asia/Kolkata.",
    "lunar_qualification_required": "That lunar recurrence needs calendar qualification before scheduling.",
    "ambiguous_kal": "Does kal mean today, tomorrow or yesterday? Please provide a date.",
    "invalid_date_time_or_offsets": "Please check the date, time and reminder offsets.",
    "invalid_time": "Please give a valid local time.",
    "missing_time": "What time should it start in IST? Include the activity and date in your reply.",
    "select_owner_bound_rule": "Open /rules and choose the rule to modify or cancel.",
    "unsupported_parameters": "Please clarify the extra scheduling details.",
    "unsupported_input_or_preferences": "Please send one short request using the current settings.",
}


@dataclass(frozen=True)
class Handler:
    kind: str
    supports_write: bool

    def route(self, text, now, preferences, parameters):
        reason = validate_parameters(parameters) if self.supports_write else ""
        if reason:
            return Recognition("clarify", self.kind, parameters, reason=reason)
        normalized = re.sub(r"^(?:please\s+)?(?:create|add)\s+", "Schedule ", text,
                            count=1, flags=re.I)
        result = _legacy_recognize(normalized, now, preferences)
        combined = {**parameters, **result.parameters}
        reason = validate_parameters(combined) if self.supports_write else ""
        if reason:
            return Recognition("clarify", self.kind, combined, reason=reason)
        return Recognition(result.disposition, result.kind, combined, result.request, result.reason)


HANDLERS = {kind: Handler(kind, kind in {"create", "modify", "cancel"}) for kind in REGISTRY}


def clarification(result):
    return CLARIFICATIONS.get(result.reason, result.reason if result.reason.endswith(".")
                              else "Please clarify the requested action and its details.")


_MARKED = r"(?:\d{1,2}:\d{2}(?:\s*[ap]m)?|\d{1,2}\s*[ap]m)\b"  # has minutes or AM/PM
_JOIN = r"(?:\bto\b|\buntil\b|\btill\b|-|–)"
# A start and an end time, however the words around them are arranged. The lunar
# parser has no end time, so it must never take one of these as an answer.
RANGE_ATTEMPT = re.compile(
    rf"\bfrom\s+{_MARKED}.*?{_JOIN}\s*\d|\d\s*(?:[ap]m\s*)?{_JOIN}\s*{_MARKED}|"
    rf"\bbetween\s+\d.*?\band\s+{_MARKED}", re.I)
# An explicit reference to the lunar date being asked about, or to its Paksha,
# using the lunar parser's spellings. A bare Paksha name must close its clause or
# be followed by a time or cadence, so "on Krishna Road" is not a reference.
_PAKSHA = "|".join(" ".join(FIELDS["paksha"].values()).split())
_POLITE = r"(?:,?\s+(?:please|pls|plz|kindly|thanks|thank you)\b)*"
LUNAR_DATE_REFERENCE = re.compile(
    rf"\bon (?:(?:that|this|the same) (?:day|date|tithi)\b|both pakshas?\b|"
    rf"(?:the )?(?:{_PAKSHA})(?:\s+(?:paksha\b|paksh\b|पक्ष)|"
    rf"(?={_POLITE}(?:\s*(?:$|[;.!,])|\s+(?:at|every|monthly|yearly|annually)\b))))", re.I)
# Words that tie the text before them to the lunar rule being asked about.
LUNAR_ANCHOR = re.compile(rf"{LUNAR_DATE_REFERENCE.pattern}|"
                          r"\b(?:every (?:month|year)|monthly|yearly|annually)\b", re.I)
# A lunar cadence closing a reply: everything before it is the activity title.
TRAILING_CADENCE = re.compile(r"\b(?:every (?:month|year)|monthly|yearly|annually)[.!]?$", re.I)
# A civil date selector followed by a clock or duration field. The field's
# content is deliberately not examined; the civil route validates it.
CIVIL_FIELD = re.compile(
    rf"schedule\s+(?:.+?\s+)?(?<!\S)(?:today|tomorrow|{CIVIL_SELECTOR})(?!\S).*?"
    rf"(?:(?<!\S)(?:at|from|between|for|lasting|duration|को|ko|के लिए|ke liye)\s+\S|"
    rf"(?<![\w:]){_MARKED})", re.I)
# Stronger evidence: the selector is immediately followed by its field, with only
# these few words between. "the Today Show recap for Mum" does not qualify.
SELECTOR_FIELD = re.compile(
    rf"(?<!\S)(?:today|tomorrow|{CIVIL_SELECTOR})"
    rf"(?:\s+(?:please|about|around|morning|afternoon|evening|night))*\s+"
    rf"(?:(?:at|from|between|for|lasting|duration|को|ko|के लिए|ke liye)\s+\S|\d)", re.I)
RELATIVE_FIELD = re.compile(r"\s+in\s+\d{1,3}\s+(?:minutes?|hours?)\b", re.I)
# A date word and a time in any order, with any words between them. The civil
# route may not support the wording, but it is still not a lunar answer.
DATE_WORD = re.compile(rf"(?<!\S)(?:today|tomorrow|{CIVIL_SELECTOR})(?![^\s.!,])", re.I)
TIME_WORD = re.compile(rf"(?<![\w:]){_MARKED}|(?<!\S)at\s+\S", re.I)


def distinct_civil_field(normalized):
    """A civil date field of its own: after an activity and any lunar date reference."""
    head = re.match(r"schedule\s+\S", normalized, re.I)
    if not head:
        return False
    ends = [match.end() for match in LUNAR_DATE_REFERENCE.finditer(normalized)]
    after = max([head.end(), *ends])
    return bool(SELECTOR_FIELD.search(normalized, after)
                or DATE_WORD.search(normalized, after) and TIME_WORD.search(normalized, after)
                or ends and RELATIVE_FIELD.search(normalized, after))


_CADENCE = r"(?:every (?:month|year)|monthly|yearly|annually)"
_TITHI = "|".join(" ".join(TITHIS).split())
# A lunar rule closing a clause: a cadence, or a named Tithi.
LUNAR_TAIL = re.compile(
    rf"[\s,]*(?<!\S)(?:{_CADENCE}|(?:on|every|each)(?: the)?(?: (?:{_PAKSHA})(?: (?:paksha|paksh|पक्ष))?)?"
    rf" (?:{_TITHI})(?: tithi)?)$", re.I)
# Words that may trail a date or time field without being part of an activity.
FIELD_TRAILER = re.compile(
    r"(?:[\s,.!]|(?<![^\s,.!])(?:please|pls|plz|kindly|thanks|thank you|sharp|ist|morning|afternoon|evening|night))+$",
    re.I)
# The last words of a clause belong to a date or time, not to an activity name.
CLOSING_FIELD = re.compile(
    rf"(?:{DATE_WORD.pattern}|\d(?:ish)?|\d\s*(?:am|pm)|(?<!\S)(?:one|two|three|four|five|six|seven|eight|"
    r"nine|ten|eleven|twelve|noon|midnight|o'clock))$", re.I)
CLOSING_RELATIVE = re.compile(rf"{RELATIVE_FIELD.pattern}$", re.I)
CADENCE_THEN_DATE = re.compile(rf"(?<!\S){_CADENCE}\s+(?:{DATE_WORD.pattern})", re.I)


def conflicting_cues(text):
    """A civil date field together with a lunar repeat: neither may be chosen.

    Only for a reply to the open activity question. An explicit lunar date
    reference ("on that day", a Paksha) keeps the words before it as the title.
    """
    action = identify_action(text)
    if action and not action.affirmative:
        return False
    core = text.translate(DIGITS).partition(";")[0].strip()
    if LUNAR_DATE_REFERENCE.search(core):
        return False
    if CADENCE_THEN_DATE.search(core):
        return True
    anchored = False
    while True:
        core = FIELD_TRAILER.sub("", core)
        tail = LUNAR_TAIL.search(core)
        if not tail:
            break
        core, anchored = core[:tail.start()], True
    return anchored and bool(CLOSING_RELATIVE.search(core)
                             or DATE_WORD.search(core, 1) and CLOSING_FIELD.search(core))


def dated_lunar_reply(text):
    """An affirmative create request that names the pending lunar date."""
    action = identify_action(text)
    return bool(action and action.affirmative and action.kind == "create"
                and LUNAR_DATE_REFERENCE.search(text.partition(";")[0]))


# A supported civil date selector and a clock, in either order, closing a clause.
_CLOCK_FIELD = rf"(?:(?:at|को|ko)\s+)?(?:{_CLOCK})(?:\s+(?:बजे|baje|IST))?"
CIVIL_DATE_TIME_CLOSE = re.compile(
    rf"(?:{DATE_WORD.pattern})\s+{_CLOCK_FIELD}$|{_CLOCK_FIELD}\s+(?:{DATE_WORD.pattern})$", re.I)


_RANGE_JOIN = r"(?:\s+(?:to|until|till|and)\s+|\s*[-–]\s*)"
# A civil date followed by a start and end time, closing a clause.
CIVIL_DATE_RANGE_CLOSE = re.compile(
    rf"(?<!\S)(?:today|tomorrow|\d{{4}}-\d{{2}}-\d{{2}})\s+(?:(?:from|between)\s+)?{_CLOCK_FIELD}{_RANGE_JOIN}{_CLOCK_FIELD}$", re.I)


def civil_date_before_lunar_reference(text):
    """An affirmative create reply whose civil date and time precede its lunar reference.

    A quoted title is one unit: references and fields inside the quotes do not count.
    """
    if not dated_lunar_reply(text):
        return False
    core = re.sub(r'"[^"]*"|“[^”]*”', lambda quoted: " " * len(quoted[0]), text.translate(DIGITS).partition(";")[0])
    reference = LUNAR_DATE_REFERENCE.search(core)
    if not reference:
        return False
    head = FIELD_TRAILER.sub("", core[:reference.start()])
    return bool(CIVIL_DATE_TIME_CLOSE.search(head) or CIVIL_DATE_RANGE_CLOSE.search(head)
                or CLOSING_RELATIVE.search(head))


def complete_civil_request(raw, normalized, now):
    """Is the whole text one civil request: activity, date and time, nothing left over?"""
    try:
        local = recognize(raw, now, allow_duration=True)
        if local.disposition == "resolved" and local.kind == "create":
            return True
        # Cadence aliases such as "each Friday" are known only to the recurring pattern.
        bounds = CIVIL_RANGE.fullmatch(normalized.rstrip(".!"))
        shape = civil_relative(f"{bounds[1]} at 00:00" if bounds else normalized.rstrip(".!"), now)
        return bool(CIVIL_SHAPE.fullmatch(CIVIL_ELAPSED.sub("", shape)))
    except ValueError:
        return False


def parsed_civil_request(text, now):
    """A complete civil request, which outranks the mixed-calendar heuristic."""
    from dincharya.feedback_intent import lunar_followup
    from dincharya.lunar_natural import parse as parse_lunar

    raw = re.sub(r"^replace with ", "", text.translate(DIGITS).strip(), flags=re.I)
    normalized = re.sub(r"^(?:please\s+)?(?:schedule|book|create|add)\s+", "Schedule ",
                        raw.partition(";")[0].strip(), count=1, flags=re.I)
    try:
        # "every month" and similar wording is claimed by the lunar follow-up route.
        return (parse_lunar(raw) is None and not lunar_followup(raw, None)
                and complete_civil_request(raw, normalized, now))
    except ValueError:
        return False


def civil_request(text, now, *, title_open=False):
    """Would this text take the civil route? Routing only, never authority.

    title_open means the pending lunar question is still waiting for its activity.
    """
    from dincharya.lunar_natural import parse as parse_lunar

    raw = re.sub(r"^replace with ", "", text.translate(DIGITS).strip(), flags=re.I)
    core = raw.partition(";")[0].strip()
    try:
        if parse_lunar(raw) is not None:
            return False
        normalized = re.sub(r"^(?:please\s+)?(?:schedule|book|create|add)\s+", "Schedule ",
                            core, count=1, flags=re.I)
        # Strongest evidence first. 1: a complete or typed missing-field civil route
        # keeps its own title, whatever words that title contains.
        if (complete_civil_request(raw, normalized, now) or HINGLISH.fullmatch(core)
                or MISSING_CLOCK.fullmatch(core.rstrip(".!"))):
            return True
        # 2: the missing title closed by its cadence. Everything before the
        # cadence is the activity, including words that look like civil fields.
        if title_open and TRAILING_CADENCE.search(core):
            return False
        # 3: a civil date field of its own, whether or not its time is valid.
        if distinct_civil_field(normalized):
            return True
        # Time-like words before an explicit lunar reference belong to the title.
        if LUNAR_DATE_REFERENCE.search(core):
            return False
        # 4: weaker civil shapes.
        if PATTERN.fullmatch(normalized.rstrip(".!")) or CIVIL_FIELD.match(normalized):
            return True
        if re.match(r"schedule\s", normalized, re.I) and RANGE_ATTEMPT.search(normalized):
            return True
        # "in N minutes/hours" is matched before its interval is validated.
        # Prefix matches: invalid trailing words still make a civil request.
        # A following lunar anchor means the interval is part of an activity title.
        timed = CIVIL_ELAPSED.sub("", normalized.rstrip(".!"))
        relative = CIVIL_IN.match(timed)
        if relative and not LUNAR_ANCHOR.search(timed, relative.end()):
            return True
        # Shape rather than values: an impossible date, range or duration is still
        # a new civil request.
        bounds = CIVIL_RANGE.match(normalized.rstrip(".!"))
        shape = civil_relative(f"{bounds[1]} at 00:00" if bounds else normalized, now)
        return bool(CIVIL_SHAPE.match(CIVIL_ELAPSED.sub("", shape)))
    except ValueError:
        return False


def recognize(text, now, preferences=None, *, allow_duration=False):
    if not isinstance(text, str):
        return _legacy_recognize(text, now, preferences)
    # Exact known read phrases retain priority over action keywords.
    if read_command(text):
        return _legacy_recognize(text, now, preferences)
    action = identify_action(text)
    parameters = extract_parameters(text)
    if action and not action.affirmative:
        return Recognition("clarify", action.kind, parameters, reason=action.reason)
    missing = MISSING_CLOCK.fullmatch(text.strip().rstrip(".!")) if action and action.kind=="create" else None
    if missing:
        return Recognition("clarify","create",{**parameters,**missing.groupdict()},reason="missing_time")
    if (allow_duration and action and action.kind == "create"
            and ("duration_minutes" in parameters or re.search(r"\bfrom\b.+\bto\b", text, re.I))
            and not any(key in parameters for key in ("location", "timezone", "observance"))
            and not LUNAR.search(text)):
        from dincharya.recurring_intent import parse_recurring
        normalized = re.sub(r"^(?:please\s+)?(?:schedule|book|create|add)\s+", "Schedule ",
                            text.translate(DIGITS), count=1, flags=re.I)
        local = now.astimezone(IST)
        try:
            normalized = civil_relative(normalized, now)
            # The date normalizer handles relative dates before "at"; apply the
            # same normalization to an explicit time range.
            normalized = re.sub(r"\b(today|tomorrow) (?=from )",
                                lambda match: "on " + (local.date() +
                                timedelta(days=match[1].casefold() == "tomorrow")).isoformat() + " ",
                                normalized, flags=re.I)
            _, offsets, spec = parse_recurring(normalized, local.date(), local, civil_only=True)
            desired = spec["desired"]
            if "duration_minutes" not in desired:
                raise Clarify("Give one elapsed duration or one start and end time.")
        except Clarify as exc:
            return Recognition("clarify", "create", parameters, reason=str(exc))
        return Recognition("resolved", "create", {**parameters, **desired, "offset_minutes": offsets}, normalized)
    if action:
        return HANDLERS[action.kind].route(text, now, preferences, parameters)
    return _legacy_recognize(text, now, preferences)
