"""Bounded lunar requests. Parsing never authorizes a profile or a draft."""
from dataclasses import dataclass, replace
import re

from dincharya.feedback_intent import OBSERVANCE_WINDOWS
from dincharya.lunar_intent import DIGITS, FIELDS, TITHIS
from dincharya.local_intent import (LUNAR_DATE_REFERENCE, TRAILING_CADENCE, extract_parameters,
                                    identify_action)
from dincharya.recurring_intent import clock_text, notification

TITHI = {word: number for number, aliases in enumerate(TITHIS, 1) for word in aliases.split()}
MONTH = {word: month for month, aliases in FIELDS["month"].items() for word in aliases.split()}
PAKSHA = {word: name for name, aliases in FIELDS["paksha"].items() for word in aliases.split()}
WRITE = re.compile(r"(?:schedule|remind|book|करना है|याद दिला|schedule karo)", re.I)
CLOCK = re.compile(r"(?:at |subah |shaam |सुबह |शाम )?(\d{1,2}(?::\d{2})?)\s*(am|pm|बजे|baje)")
# A time closing the title span, optionally before a duration, is the clock field,
# unless it ends a range or is only approximate ("replay ... to 6 PM", "at about 5 PM").
_DURATION_FIELD = (r"(?:for|lasting|duration|ke liye|के लिए)\s+(?:one|ek|एक|\d{1,4})\s*"
                   r"(?:minutes?|mins?|hours?|hrs?|मिनट|घंटे|घंटा|ghante|ghanta)(?!\w)")
_REMINDER_UNIT = r"\d{1,4}\s*(?:minutes?|mins?|hours?|hrs?|days?)\s*before(?!\w)"
_SILENT_FIELD = (r"(?:no reminders?|don't remind(?: me)?|do not remind(?: me)?|बिना याद|yaad mat)"
                 r"(?!\w)")
# One suffix field per match. Fields are consumed one after another in code, so
# no repetition is nested; their values are validated later by the usual parsing.
_SUFFIX_FIELD = re.compile(
    rf"[\s,]*(?:(?:please|pls|plz|kindly|thanks|thank you|sharp|ist)\b|{_DURATION_FIELD}|"
    rf"(?:remind me\s+)?{_REMINDER_UNIT}|at start(?!\w)|{_SILENT_FIELD})")
_CLAUSE_END = re.compile(r"[\s,.!]*")


def closing_clock(title):
    """Start of the clock field closing the title, or None.

    The clock may be followed only by duration, reminder and politeness fields.
    """
    for clock in CLOCK.finditer(title):
        position = clock.end()
        while True:
            field = _SUFFIX_FIELD.match(title, position)
            if not field or field.end() == position:
                break
            position = field.end()
        if _CLAUSE_END.fullmatch(title, position):
            return clock.start()
    return None
TITLE_TIME_LEAD = re.compile(r"(?:\b(?:to|until|till|and|about|around)|-|–)\s*$")
OBSERVANCE = re.compile(r"\b(?:festival|vrat|fast|smarta|vaishnava|iskcon|observance)\b|व्रत|उपवास|त्योहार", re.I)


@dataclass(frozen=True)
class LunarIntent:
    title: str | None = None
    frequency: str | None = None
    tithi: int | None = None
    paksha: str | None = None
    month: str | None = None
    clock: str | None = None
    duration: int | None = None
    point: bool = False
    offsets: tuple | None = None
    convention: str | None = None
    intercalation: str | None = None
    repeated: str | None = None
    birth_basis: str = "explicit_rule"
    approval: str | None = None
    same_date: bool = False


def parse(text, prior=None):
    if not isinstance(text,str) or len(text)>1000 or "\n" in text:
        return None
    raw = text.translate(DIGITS).casefold().strip()
    action = identify_action(raw)
    if action and not action.affirmative:
        return None
    words = re.findall(r"[\w\u0900-\u097f]+",raw)
    tithis = {TITHI[w] for w in words if w in TITHI}
    same = bool(re.search(r"same lunar date|same tithi|this tithi",raw))
    if not prior and not (WRITE.search(raw) and (tithis or same)):
        return None
    extra = extract_parameters(raw)
    if ("location" in extra or "timezone" in extra
            or re.search(r"\bin\s+(?![0-9]|both\s+pakshas?\b)(?:[a-z]+|[\u0900-\u097f]+)",raw)):

        raise ValueError("This location or timezone needs a separately qualified profile.")
    if OBSERVANCE.search(raw) or OBSERVANCE_WINDOWS.search(raw):
        raise ValueError("Festival or fasting observance needs a separately reviewed tradition.")
    intent = prior or LunarIntent()
    if len(tithis)>1:
        raise ValueError("Choose one Tithi.")
    pakshas = {PAKSHA[w] for w in words if w in PAKSHA}
    months = {MONTH[w] for w in words if w in MONTH}
    if len(pakshas)>1 or len(months)>1:
        raise ValueError("Choose one Paksha and one lunar month.")
    both_pakshas = bool(re.search(r"\bboth\s+pakshas?\b", raw))
    if both_pakshas and pakshas:
        raise ValueError("Choose one Paksha or both Pakshas.")
    paksha = "both" if both_pakshas else next(iter(pakshas),None)
    for names, intrinsic in (({"purnima","poornima","पूर्णिमा"}, "shukla"),
                             ({"amavasya","अमावस्या"}, "krishna")):
        if names.intersection(words):
            if paksha and paksha != intrinsic:
                raise ValueError("This named Tithi belongs to one Paksha. Choose its matching Paksha.")
            paksha = intrinsic
    frequency = ("annual" if re.search(r"yearly|annual|every year|har saal|हर साल",raw) else
                 "monthly" if re.search(r"every|monthly|har |हर |each|मासिक",raw) else None)
    if tithis and frequency=="monthly" and not paksha:
        paksha = "both"
    title_match = re.search(r"(?:schedule|book)\s+(?:a\s+)?(.+?)\s+(?:every|on(?!e\b)|yearly|annually)",raw)
    timed = raw
    if (title_match and prior and prior.clock and not prior.title
            and (LUNAR_DATE_REFERENCE.search(raw)
                 or TRAILING_CADENCE.search(raw.partition(";")[0].strip()))):
        # Answering the title question: a time inside the title keeps the start already given.
        start, end = title_match.span(1)
        field = closing_clock(title_match[1])
        if field is not None and not TITLE_TIME_LEAD.search(title_match[1][:field]):
            end = start + field
        timed = raw[:start] + " " * (end - start) + raw[end:]
    clock = CLOCK.search(timed)
    clock_value = None
    if clock:
        number, suffix = clock.groups()
        hour, _, minute = number.partition(":")
        if suffix in ("बजे","baje"):
            period = raw[:clock.end()]
            if re.search(r"subah|सुबह",period): suffix="am"
            elif re.search(r"shaam|शाम",period): suffix="pm"
            else: raise ValueError("Is the time in the morning or evening?")
        clock_value=clock_text(f"{hour}:{minute or '00'} {suffix}")
    duration_match=re.search(r"(?:for|ke liye|के लिए)\s+(one|ek|एक|\d{1,4})\s*(hour|hours|minute|minutes|घंटे|घंटा|मिनट|ghante)",raw)
    duration=None
    if duration_match:
        amount=duration_match[1]
        duration=(1 if amount in ("one","ek","एक") else int(amount))*(60 if duration_match[2].startswith(("h","घ","g")) else 1)
        if not 1<=duration<=1440: raise ValueError("Give a duration from 1 to 1440 minutes.")
    point=bool(re.search(r"\bpoint\b",raw))
    if (point and (duration is not None or prior and prior.duration is not None)
            or duration is not None and prior and prior.point):
        raise ValueError("Choose point or duration.")
    offsets=None
    if re.search(r"don't remind|do not remind|no reminder|(?:^|;)\s*none(?:\s*;|$)|बिना याद|yaad mat",raw): offsets=()
    else:
        before=re.search(r"(\d+\s*(?:minutes?|hours?|days?)\s*before(?:\s*,\s*(?:\d+\s*(?:minutes?|hours?|days?)\s*before|at start))*)",raw)
        if before: offsets=tuple(notification(before[1]))
        elif "at start" in raw: offsets=(0,)
    if offsets is None and re.search(r"\bremind\b|याद दिला|yaad dilao",raw):
        offsets = (0,)
    if not title_match:
        title_match = re.search(r"(?:baje|बजे)\s+(.+?)\s+(?:schedule karo|करना है)",raw)
    title = title_match[1].strip() if title_match else None
    if prior and not prior.title and re.fullmatch(r"[\w\u0900-\u097f][\w\u0900-\u097f -]{0,59}", raw):
        if not (tithis or pakshas or months or CLOCK.search(raw) or raw in ("first","auto","automatic","purnimanta","amanta","ordinary","adhika")):
            title = raw
    conventions={v for v in ("amanta","purnimanta") if v in words}
    kinds={v for v in ("ordinary","adhika","both") if v in words and not (v == "both" and both_pakshas)}
    repeats={v for v in ("first","last","review") if v in words}
    if re.search(r"first only|this year only|^first$",raw) and not re.search(r"repeat\s+first",raw):
        repeats.discard("first")
    if len(conventions)>1 or len(kinds)>1 or len(repeats)>1:
        raise ValueError("Choose one calendar policy for each field.")
    mode = ("auto" if re.search(r"automatic|automatically|^auto$",raw) else
            "first" if re.search(r"first only|this year only|^first$",raw) else None)
    if prior and not any((title,frequency,tithis,paksha,months,clock_value,duration,point,
                          offsets is not None,conventions,kinds,repeats,mode,same)):
        raise ValueError("Please answer the current lunar scheduling question.")
    return replace(intent,title=title or intent.title,frequency=frequency or intent.frequency,
        tithi=next(iter(tithis),None) or intent.tithi,paksha=paksha or intent.paksha,
        month=next(iter(months),None) or intent.month,clock=clock_value or intent.clock,
        duration=duration if duration is not None else intent.duration,point=point or intent.point,
        offsets=offsets if offsets is not None else intent.offsets,
        convention=next(iter(conventions),None) or intent.convention,
        intercalation=next(iter(kinds),None) or intent.intercalation,
        repeated=next(iter(repeats),None) or intent.repeated,approval=mode or intent.approval,
        same_date=same or intent.same_date)


def missing(intent):
    for field, question in (("title","What activity should I schedule?"),
                            ("frequency","Should this recur monthly or annually?"),
                            ("tithi","Which Tithi should I use?"),
                            ("paksha","Which Paksha should I use?"),
                            ("clock","What time should I use?")):
        if not getattr(intent,field): return question
    if intent.frequency=="annual" and not intent.month:
        return "Which lunar month should I use?"
    if not intent.approval:
        if intent.paksha == "both":
            return "Approve the first occurrence in each Paksha only, or automatic future occurrences?"
        return "Approve the first occurrence only, or automatic future occurrences?"
    return None
