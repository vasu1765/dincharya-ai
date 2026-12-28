"""Bounded lunar requests. Parsing never authorizes a profile or a draft."""
from dataclasses import dataclass, replace
import re

from dincharya.feedback_intent import OBSERVANCE_TRADITION, OBSERVANCE_WINDOWS
from dincharya.lunar_intent import DIGITS, FIELDS, TITHIS, TITLE
from dincharya.local_intent import extract_parameters, identify_action
from dincharya.recurring_intent import clock_text, notification

TITHI = {word: number for number, aliases in enumerate(TITHIS, 1) for word in aliases.split()}
MONTH = {word: month for month, aliases in FIELDS["month"].items() for word in aliases.split()}
PAKSHA = {word: name for name, aliases in FIELDS["paksha"].items() for word in aliases.split()}
MONTH_ORDER = tuple(FIELDS["month"])
WRITE = re.compile(r"(?:schedule|remind|book|करना है|याद दिला|schedule karo)", re.I)
OBSERVANCE = re.compile(r"\b(?:festival|vrat|fast|iskcon|observance)\b|व्रत|उपवास|त्योहार", re.I)


class NotAnAnswer(ValueError):
    """Text is not a valid answer to the pending question. `fresh` marks a new affirmative request."""
    def __init__(self, message, fresh=False):
        super().__init__(message)
        self.fresh = fresh


# Fields a valid answer may carry for each expected field. Anything else is not a continuation.
ANSWER_FIELDS = {"title": {"title"}, "frequency": {"frequency"}, "tithi": {"tithi", "paksha"},
                 "paksha": {"paksha"}, "clock": {"clock"}, "month": {"month"},
                 "approval": {"mode", "repeats"}, "policy": {"convention", "kinds"}}
# The only answers that select an approval mode, and the repeat-policy clauses allowed beside them.
APPROVAL_ANSWERS = {**dict.fromkeys(("auto","automatic","automatically","automatic future occurrences"),"auto"),
                    **dict.fromkeys(("first","first only","this year only","first occurrence only"),"first")}
APPROVAL_WORDING = re.compile(r"automat|\bauto\b|first only|this year only|first occurrence|\bmanual")
REPEAT_ANSWER = re.compile(r"review|repeat (?:first|last|review)")
REPEAT_WORDING = re.compile(r"\b(?:first|last|review|repeat\w*)\b")
EXPLICIT_DATE = re.compile(r"\b(?:today|tomorrow|yesterday|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b|\d{4}-\d{2}-\d{2}")


def expected_field(intent):
    for field in ("title","frequency","tithi","paksha","clock"):
        if not getattr(intent,field): return field
    if intent.frequency=="annual" and not intent.month: return "month"
    if not intent.approval: return "approval"
    return "policy"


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


UNREAD_LIMIT = re.compile(
    r"\b(?:until|till|tak|through|ending|except|skip|starting(?!\s+at\b)|times|occurrences?(?<!first occurrence)|"
    r"(?:for|within|over)\s+(?:the\s+)?(?:next|first|coming|rest)|(?:for|within|over)\s+(?:[\w-]+\s+){1,4}(?:days?|weeks?|months?|years?)|"
    r"from(?!\s+\d{1,2}(?::\d{2})?\s*(?:am|pm|to|baje|बजे)\b)|"
    r"january|february|march|april|june|july|august|september|october|november|december)\b|तक")
BEFORE = re.compile(r"\b(?:before|early|earlier|prior|in advance|ahead|pehle)\b|पहले")
AMOUNT = r"\d+\s*(?:minutes?|hours?|days?)"
AND = r"\s*(?:,|and\b|&)\s*"
REMINDERS = re.compile(rf"{AMOUNT}\s*before(?:{AND}(?:{AMOUNT}\s*before|at start))*")
# An amount just before the first reminder belongs to it: "1 hour 30 minutes before", "15 and 5 minutes before".
JOINED = re.compile(rf"(?:{AMOUNT}(?:{AND})?|\d+{AND}|\bat start{AND}|\b(?:half|quarter)\b[\w\s]*)\s*$")


def reminder_offsets(raw, duration):
    """The reminder times before the start, or None. Anything only half understood is refused."""
    found = REMINDERS.search(raw)
    if not found:
        return None
    lead = raw[:found.start()]
    if duration and re.fullmatch(r"\s*[,;]\s*", lead[duration.end():]):
        lead = ""                               # "for 1 hour, 15 minutes before": a length, then a reminder
    offsets = tuple(notification(re.sub(AND, ", ", found[0])))
    if JOINED.search(lead) or "at start" in raw and 0 not in offsets:
        raise ValueError(UNREAD_REMINDERS)
    return offsets


UNREAD_REMINDERS = "I couldn’t read the reminders. Write them together, such as 1 day before, 15 minutes before or none."


NUMBER_WORDS = ("one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|"
                "nineteen|twenty|thirty|forty|fifty|sixty|hundred|half|quarter|couple|dozen")


def check_unread(raw, offsets, *read):
    """Refuse a limit or a reminder of a new request that was not understood, instead of leaving it out. Whatever the words,
    every number and every unit of time has to be inside one of the parts already `read`."""
    if UNREAD_LIMIT.search(raw):
        raise ValueError("Lunar schedules cannot have a start date, an end date, a count or exceptions yet, so nothing was saved. "
                         "Send it again without that part. You can cancel the schedule at any time.")
    if len(BEFORE.findall(raw)) > sum(1 for offset in offsets or () if offset):
        raise ValueError(UNREAD_REMINDERS)
    rest = list(raw)
    for found in filter(None, read):
        rest[found.start():found.end()] = " " * (found.end()-found.start())
    if re.search(rf"\d|\b(?:minutes?|hours?|days|weeks?|times?|cycles?|{NUMBER_WORDS})\b", "".join(rest)):
        raise ValueError("I couldn’t read every number in this request, so nothing was saved. For example: Schedule Puja every Shukla "
                         "Ekadashi at 6 AM for 1 hour; 1 day before, 15 minutes before.")


# "Truth or Dare" and "No Sugar Day": names, not alternatives or a no.
NAMED = re.compile(r"\b[A-Z][\w'’]* (?:\S+ )*?or (?:\S+ )*?[A-Z]|\bNo [A-Z]")


def titled(cased):
    """((first, last) of the activity in a new request, or None; whether its words are only a name)."""
    quoted = TITLE.search(cased)
    masked = cased[:quoted.start()]+"x"*len(quoted[0])+cased[quoted.end():] if quoted else cased
    found = (re.search(r"(?:schedule|book)\s+(?:a\s+)?(.+?)\s+(?:every|on|yearly|annually)", masked, re.I)
             or re.search(r"(?:baje|बजे)\s+(.+?)\s+(?:schedule karo|करना है)", masked, re.I))
    if quoted:                                  # `call "Ravi"` is one name
        return (found.span(1) if found and found.start(1) <= quoted.start() and quoted.end() <= found.end(1) else quoted.span()), True
    return (found.span(1), False) if found else (None, False)


def parse(text, prior=None):
    if not isinstance(text,str) or len(text)>1000 or "\n" in text:
        return None
    written = text.translate(DIGITS).strip()
    cased = re.sub(r"(\d\s*)mins?\b",r"\1minutes",re.sub(r"(\d\s*)hrs?\b",r"\1hours",written,flags=re.I),flags=re.I)
    if len(cased.casefold()) != len(cased):
        cased = cased.casefold()
    raw = cased.casefold()
    span, quoted = titled(cased) if not (prior and prior.title) else (None, False)
    if quoted:                                  # its words say nothing about the date, the time or a yes and no
        raw = raw[:span[0]]+"x".ljust(span[1]-span[0])+raw[span[1]:]
    action = identify_action(raw)
    if prior and action:
        raise NotAnAnswer("Please answer the current lunar scheduling question.", action.affirmative)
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

        raise ValueError("Lunar schedules work for Delhi and Indian Standard Time only. Please leave out the place or timezone.")
    if OBSERVANCE.search(raw) or OBSERVANCE_TRADITION.search(raw) or OBSERVANCE_WINDOWS.search(raw):
        raise ValueError("I can’t schedule a festival or fast by name, because traditions differ. Name the Tithi and a time instead, for example Schedule Puja every Shukla Ekadashi at 6 AM.")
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
    # Alternatives and negation are never resolved by picking one value.
    named = span or prior and not prior.title and (0,len(raw))
    plain = raw[:named[0]]+" "+raw[named[1]:] if named and NAMED.search(cased[slice(*named)]) and not (
        len(words) == 1 or any(w in TITHI for w in re.findall(r"[\w\u0900-\u097f]+",raw[slice(*named)]))) else raw
    if re.search(r"\bor\b|\beither\b|/|(?<![\w\u0900-\u097f])या(?![\w\u0900-\u097f])",plain) or re.search(
            r"\b(?:not|never|no)\b",re.sub(r"\b(?:don't|do not) remind\b|\bno reminders?\b","",plain)):
        raise ValueError("Give one answer.")
    clock_pattern = r"(?:at |subah |shaam |सुबह |शाम )?(\d{1,2}(?::\d{2})?)\s*(am|pm|बजे|baje)"
    if len(re.findall(clock_pattern,raw)) > 1:
        raise ValueError("Give one time.")
    clock = re.search(clock_pattern,raw)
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
        if not 1<=duration<=1440: raise ValueError("Give a length from 1 minute to 24 hours.")
    point=bool(re.search(r"\bpoint\b",raw))
    if (point and (duration is not None or prior and prior.duration is not None)
            or duration is not None and prior and prior.point):
        raise ValueError("Choose either point (no length) or a length, not both.")
    offsets=None
    if re.search(r"don't remind|do not remind|no reminder|(?:^|;)\s*none(?:\s*;|$)|बिना याद|yaad mat",raw): offsets=()
    else:
        offsets=reminder_offsets(raw,duration_match)
        if offsets is None and "at start" in raw: offsets=(0,)
    if offsets is None and re.search(r"\bremind\b|याद दिला|yaad dilao",raw):
        offsets = (0,)
    title = re.sub('["“”]',"",written[slice(*titled(written)[0])]).strip() if span and (quoted or not prior) else None
    if not prior:
        at, to = span or (0, 0)
        check_unread(raw[:at]+" "*(to-at)+raw[to:], offsets,
                     clock or re.search(r"\bat\s+\d{1,2}(?::\d{2})?(?=\s*(?:$|[;,]|for\b))",raw),      # no AM or PM: asked next
                     duration_match, REMINDERS.search(raw) if offsets else None)
    bare_title = False
    if prior and not prior.title and (quoted and not raw[:span[0]]+raw[span[1]:].strip(" .") or re.fullmatch(r"[\w\u0900-\u097f][\w\u0900-\u097f -]{0,59}", raw)):
        if not (tithis or pakshas or months or clock or frequency or duration_match or point or offsets is not None
                or EXPLICIT_DATE.search(raw)
                or raw in ("first","auto","automatic","purnimanta","amanta","ordinary","adhika")):
            title = title or written
            bare_title = True
    # Approval-mode contract: a mode is selected only in reply to the approval question, and only when the whole
    # reply is one supported mode answer plus optional repeat-policy clauses. Any other reply there that mentions a
    # mode or a repeat policy clarifies before anything is taken from it. A request or another answer never selects a
    # mode; the approval question follows.
    mode=None
    clauses=[c.strip(" .!") for c in re.split(r"[;,]",raw)]
    if prior and expected_field(prior)=="approval" and (
            APPROVAL_WORDING.search(raw) or REPEAT_WORDING.search(raw) or any(c in APPROVAL_ANSWERS for c in clauses)):
        modes=[APPROVAL_ANSWERS[c] for c in clauses if c in APPROVAL_ANSWERS]
        if len(modes)!=1 or not all(c in APPROVAL_ANSWERS or REPEAT_ANSWER.fullmatch(c) for c in clauses):
            raise ValueError("Reply first only or automatic.")
        mode=modes[0]
    conventions={v for v in ("amanta","purnimanta") if v in words}
    kinds={v for v in ("ordinary","adhika","both") if v in words and not (v == "both" and both_pakshas)}
    repeats={v for v in ("first","last","review") if v in words}
    if (mode=="first" or re.search(r"first only|this year only|first occurrence",raw)) and not re.search(
            r"repeat\s+first",raw):
        repeats.discard("first")
    if len(conventions)>1 or len(kinds)>1 or len(repeats)>1:
        raise ValueError("Choose one of Purnimanta or Amanta, and one of ordinary or Adhika.")
    if prior:
        # Only an explicit answer to the expected field continues the conversation.
        provided = {name for name, present in (
            ("title",bare_title),("frequency",frequency),("tithi",tithis),("paksha",paksha),("clock",clock_value),
            ("month",months),("mode",mode),("repeats",repeats),("convention",conventions),("kinds",kinds),
            ("duration",duration is not None),("point",point),("offsets",offsets is not None),("same",same),
            ("date",EXPLICIT_DATE.search(raw))) if present}
        allowed = ANSWER_FIELDS[expected_field(prior)]
        if not provided or provided - allowed:
            raise NotAnAnswer("Please answer the current lunar scheduling question.")
    return replace(intent,title=title or intent.title,frequency=frequency or intent.frequency,
        tithi=next(iter(tithis),None) or intent.tithi,paksha=paksha or intent.paksha,
        month=next(iter(months),None) or intent.month,clock=clock_value or intent.clock,
        duration=duration if duration is not None else intent.duration,point=point or intent.point,
        offsets=offsets if offsets is not None else intent.offsets,
        convention=next(iter(conventions),None) or intent.convention,
        intercalation=next(iter(kinds),None) or intent.intercalation,
        repeated=next(iter(repeats),None) or intent.repeated,approval=mode or intent.approval,
        same_date=same or intent.same_date)


QUESTIONS = {
    "title": "What activity should I schedule?",
    "frequency": "Should this repeat every month or every year?",
    "tithi": "Which Tithi (lunar day) should I use?",
    "paksha": "Which Paksha? Shukla is the waxing half of the lunar month, Krishna the waning half.",
    "clock": "What time should it start? Choose one, or type a time such as 5:30 AM.",
    "month": "Which lunar month?",
    "approval": "Should I schedule only the first date, or later dates automatically too?",
}
CLOCKS = tuple((text, text) for text in ("5 AM", "6 AM", "7 AM", "9 AM", "6 PM", "7 PM"))
# (label, answer) for each question; the answers are the ones an owner can type.
ANSWERS = {
    "frequency": (("Every month", "monthly"), ("Every year", "every year")),
    "tithi": tuple((name, name.casefold()) for name in ("Ekadashi", "Purnima", "Amavasya", "Chaturthi")),
    "paksha": (("Shukla (waxing)", "shukla"), ("Krishna (waning)", "krishna"), ("Both", "both pakshas")),
    "clock": CLOCKS,
    "month": tuple((name.title(), name) for name in MONTH_ORDER),
    "approval": (("First date only", "first only"), ("Later dates too", "automatic")),
}


def missing(intent):
    """The next question, or None when only the calendar policy may still be open."""
    field = expected_field(intent)
    if field == "approval" and intent.paksha == "both":
        return "Should I schedule only the first date in each Paksha, or later dates automatically too?"
    return QUESTIONS.get(field)


def policy_question(convention, kind):
    """(question, options) for the calendar choices that are neither in the request nor in the settings."""
    names = [convention] if convention else ["purnimanta", "amanta"]
    kinds = [kind] if kind else ["ordinary", "adhika"]
    parts = ([] if convention else ["Purnimanta months end at the full moon, Amanta months at the new moon."]) + (
        [] if kind else ["Adhika is the extra lunar month of some years. Most schedules use ordinary months."])
    return ("Choose Purnimanta or Amanta and ordinary or Adhika. " if not (convention or kind) else
            "Choose ordinary or Adhika months. " if convention else "Choose Purnimanta or Amanta. ") + " ".join(parts) + (
            "\nTo stop this question, save your choice in /settings."), [
        (", ".join([name.title()] * (not convention) + [f"{k.title()} months"] * (not kind)), f"{name}; {k}")
        for k in kinds for name in names]
