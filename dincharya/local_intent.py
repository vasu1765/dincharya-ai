"""Conservative local language recognition. Results never authorize writes."""
from dataclasses import dataclass, field
from datetime import date, timedelta
import re

from dincharya.daily_queries import read_command
from dincharya.feedback_intent import IST, civil_relative
from dincharya.lunar_intent import Clarify, DIGITS, FIELDS, TITHIS, TITLE
from dincharya.recurring_intent import (CIVIL, CIVIL_SCHEDULE, WEEKDAY_CLAUSE, DefinitiveClarify, calendar_word_in_civil_title,
                                        check_title_residue, clock_text, notification, parse_recurring)

REGISTRY = frozenset(("create", "modify", "cancel", "agenda", "upcoming",
                      "rules", "date", "panchang", "help", "status"))
READ = {"/today": "agenda", "/tomorrow": "agenda", "/upcoming": "upcoming",
        "/rules": "rules", "/date": "date", "/panchang": "panchang",
        "/help": "help", "/help lunar": "help", "/status": "status"}
NEGATIVE = re.compile(r"\b(?:don't|dont|do not|never|not|cannot|can't|avoid|mat|nahin|nahi)\b|मत|नहीं", re.I)
HYPOTHETICAL = re.compile(r"^(?:can|could|would|should|may|might|what if|if|is it possible|kya|क्या)\b", re.I)
WRITE = re.compile(r"\b(?:schedule|book|create|add|cancel|delete|remove|modify|change|reschedule|remind)\b|"
                   r"(?:शेड्यूल|रद्द|बदल|याद दिला|schedule karo|cancel karo)", re.I)
WEEKDAY = r"(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)"
CLOCK = r"\d{1,2}(?::\d{2})?\s*(?:am|pm)"
CIVIL_WHEN = rf"today|tomorrow|(?:the\s+)?day\s+after\s+tomorrow|on \d{{4}}-\d{{2}}-\d{{2}}|every day|daily|every {WEEKDAY}"
PATTERN = re.compile(
    rf"^(?:please\s+)?(?:schedule|book)\s+(?P<title>[\w][\w '\-]{{0,59}}?)\s+"
    rf"(?P<when>{CIVIL_WHEN})"
    rf"\s+at\s+(?P<clock>{CLOCK})(?P<tail>.*)$", re.I)
MISSING_CLOCK = re.compile(
    rf"(?:please\s+)?(?:schedule|book|create|add)\s+(?P<title>[\w][\w '\-]{{0,59}}?)\s+"
    rf"(?P<when>{CIVIL_WHEN}|{WEEKDAY_CLAUSE})", re.I)
WEEKDAY_WITH_CLOCK = re.compile(rf"Schedule\s+.+?\s+{WEEKDAY_CLAUSE}\s+(?:at|from)\b", re.I)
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
        check_title_residue(title)
    except DefinitiveClarify as exc:
        return Recognition("clarify", "create", reason=str(exc))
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
        when = " ".join(when.casefold().split())
        request = civil_relative(f"Schedule {title} {when} at {clock}; " +
                                 ("none" if not offsets else ", ".join("at start" if n == 0 else f"{n} minutes before" for n in offsets)), now)
    except Clarify as exc:
        return Recognition("clarify", "create", reason=str(exc))        # the parser names what is wrong (TD-02)
    except ValueError:
        return Recognition("clarify", "create", reason="invalid_date_time_or_offsets")
    explicit_date = re.search(r"\bon (\d{4}-\d{2}-\d{2}) at\b", request)
    if explicit_date:
        try:
            date.fromisoformat(explicit_date[1])
        except ValueError:
            return Recognition("clarify", "create", reason="invalid_date_time_or_offsets")
    return Recognition("resolved", "create", {"title": title, "when": when,
                       "time": clock, "offset_minutes": offsets, "date": explicit_date[1] if explicit_date else None}, request)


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
DURATION = re.compile(r"(?:for|lasting|duration|के लिए|ke liye)\s+(one|ek|एक|[0-9]{1,4})\s*(minutes?|mins?|hours?|hrs?|मिनट|घंटे|घंटा|ghante|ghanta)(?!\w)", re.I)
LOCATION = re.compile(r"(?:\bin\s+|\bat\s+|\bfrom\s+|में\s+)(new delhi|delhi|mumbai|bengaluru|kolkata|paris|london|दिल्ली|मुंबई)(?!\w)", re.I)
TIMEZONE = re.compile(r"(?<!\w)([A-Za-z_]+/[A-Za-z_]+|IST|UTC(?:[+-]\d{1,2}(?::\d{2})?)?|GMT|EST|PST)(?!\w)", re.I)
OBSERVANCE_WORDS = re.compile(r"ekadashi|janmashtami|diwali|holi|navami|shivaratri|स्मार्त|एकादशी|जन्माष्टमी|दिवाली", re.I)


# "Schedule no meetings" and "mujhe yoga nahi karna" ask for nothing, so the words are not an activity title. A capital marks one: "No Spend Day".
REFUSAL = re.compile(r"^(?:please\s+)?(?:schedule|book|create|add)\s+(?!(?-i:No\s+[A-Z][a-z]))(?:no|nothing|never)(?!\w)|"
                     r"^(?:mujhe|मुझे)\s[^;]*(?<![\w\u0900-\u097f])(?:nahi|nahin|mat|नहीं|मत)(?![\w\u0900-\u097f])", re.I)
REFUSED = "Nothing was drafted. Send the activity you want to schedule, or quote its title."


def refuses(text):
    return bool(REFUSAL.search(TITLE.sub('"quoted title"', text.strip())))


def identify_action(text):
    """The action word outside a quoted title, and whether the sentence asks for it."""
    if not QUOTED_COMMAND.search(text):
        text = TITLE.sub('"title"', text)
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
    "duration_not_supported_by_backend": "A length can’t be saved here. Please give only a start time.",
    "invalid_duration": "Give a length from one minute to 24 hours.",
    "location_timezone_requires_review": "Only Delhi and Indian Standard Time are supported. Please leave out the place or timezone.",
    "lunar_qualification_required": "I can’t schedule that lunar repeat from this wording. Name one Tithi and a time, for example Schedule Puja every Shukla Ekadashi at 6 AM.",
    "ambiguous_kal": "Kal can mean tomorrow or yesterday. Please give a date.",
    "invalid_date_time_or_offsets": "Please check the date, time and reminder times.",
    "invalid_time": "Please give a valid local time.",
    "missing_time": "What time should it start in IST? Include the activity and date in your reply.",
    "select_owner_bound_rule": "Open /rules and choose the schedule to modify or cancel.",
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


def schedule_command(text):
    return re.sub(r"^(?:please\s+)?(?:schedule|book|create|add)\s+", "Schedule ",
                  text.strip().rstrip(".!").translate(DIGITS), count=1, flags=re.I)


def recognize(text, now, preferences=None, *, allow_duration=False):
    if not isinstance(text, str):
        return _legacy_recognize(text, now, preferences)
    # Exact known read phrases retain priority over action keywords.
    if read_command(text):
        return _legacy_recognize(text, now, preferences)
    if refuses(text):
        return Recognition("clarify", "create", reason=REFUSED)
    action = identify_action(text)
    parameters = extract_parameters(text)
    if action and not action.affirmative:
        return Recognition("clarify", action.kind, parameters, reason=action.reason)
    missing = MISSING_CLOCK.fullmatch(text.strip().rstrip(".!")) if action and action.kind=="create" else None
    if missing:
        return Recognition("clarify","create",{**parameters,**missing.groupdict()},reason="missing_time")
    if action and action.kind == "create" and preferences is None:
        try:
            normalized = civil_relative(schedule_command(text), now)
        except Clarify as exc:
            return Recognition("clarify", "create", parameters, reason=str(exc))
        keyword_title = calendar_word_in_civil_title(normalized)
        duration = allow_duration and ("duration_minutes" in parameters or re.search(r"\bfrom\b.+\bto\b", text, re.I))
        # Legacy recognized point forms keep their existing parameter contract.
        structured = (CIVIL.match(text.strip()) and "title" not in parameters
                      and CIVIL_SCHEDULE.fullmatch(normalized.partition(";")[0].strip()))
        if (not any(key in parameters for key in ("location", "timezone"))
                and (keyword_title or (not LUNAR.search(text) and "observance" not in parameters
                                       and (duration or structured)))):
            local = now.astimezone(IST)
            try:
                _, offsets, spec = parse_recurring(normalized, local.date(), local, civil_only=True,
                                                   allow_calendar_title=keyword_title)
                desired = spec["desired"]
                if "duration_minutes" in desired and not allow_duration:
                    return Recognition("clarify", "create", {**parameters, **desired},
                                       reason="duration_not_supported_by_backend")
            except Clarify as exc:
                return Recognition("clarify", "create", parameters, reason=str(exc))
            return Recognition("resolved", "create", {**parameters, **desired, "offset_minutes": offsets}, normalized)
        if (CIVIL.match(text.strip()) and not LUNAR.search(text) and WEEKDAY_WITH_CLOCK.match(normalized)
                and not any(key in parameters for key in ("title", "location", "timezone"))):
            return Recognition("clarify", "create", parameters, reason="invalid_time")
    if action:
        return HANDLERS[action.kind].route(text, now, preferences, parameters)
    return _legacy_recognize(text, now, preferences)
