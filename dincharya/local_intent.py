"""Conservative local language recognition. Results never authorize writes."""
from dataclasses import dataclass, field
from datetime import date, timedelta
import re

from dincharya.daily_queries import read_command
from dincharya.feedback_intent import IST, civil_relative
from dincharya.lunar_intent import Clarify, DIGITS, FIELDS, TITHIS
from dincharya.recurring_intent import clock_text, notification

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
PATTERN = re.compile(
    rf"^(?:please\s+)?(?:schedule|book)\s+(?P<title>[\w][\w '\-]{{0,59}}?)\s+"
    rf"(?P<when>today|tomorrow|on \d{{4}}-\d{{2}}-\d{{2}}|every day|daily|every {WEEKDAY})"
    rf"\s+at\s+(?P<clock>{CLOCK})(?P<tail>.*)$", re.I)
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


def recognize(text, now, preferences=None):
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
