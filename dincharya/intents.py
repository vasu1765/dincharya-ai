"""One place that decides what a sentence asks for, before any older parser reads it.

`understand` turns a sentence into an exact command, or into a short refusal. It returns None when an older parser has to
read the original words. Nothing here reads, prepares or saves a schedule: every command it returns takes the same route as
if the owner had typed it, and only the Confirm button saves."""
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
import re

from dincharya import telegram_ui as ui
from dincharya.clarify_options import COMMAND, Options
from dincharya.daily_observance import Ask, beside_festival, festival_question
from dincharya.daily_queries import read_command
from dincharya.feedback_intent import HISTORICAL_START, IST, LUNAR_FOLLOW, OBSERVANCE, OBSERVANCE_TRADITION
from dincharya.local_intent import CLARIFICATIONS, LOCATION, TIMEZONE
from dincharya.lunar_dates import lunar_question
from dincharya.lunar_intent import Clarify, LUNAR, TITLE
from dincharya.lunar_natural import MONTH, PAKSHA, TITHI
from dincharya.plain_text import QUOTE, REMIND, Sentence, guarded, negated, reported, uncertain
from dincharya.questions import CONFIRMS, only_sun, question, why_reminded, would_clash, unanswered
from dincharya.read_fields import MONTHS, NUMBER, ONE, POLITE, VERB_NAME, WEEKDAY, clock, read_clock, read_fields, read_length, read_reminders, read_title, lasting, short, which_time

NOTHING = ("Nothing was drafted. To add something, send its activity, day and time. To change or stop a saved schedule, open /rules.")
CONFIRM = "A message can’t confirm anything. Press the Confirm button under the preview. If you no longer see one, send the request again."
SCOPE = ("I can’t help with that. I keep your calendar and answer Panchang questions. For example:\nSchedule Dentist tomorrow at 5 PM\n"
         "What’s my schedule today?\n/help shows more.")
COMMANDS = frozenset(("/abort /cancel /clashes /date /day /details /done /explain /free /goal /goals /held /help /history /learn /lunar-rule /modify /move-occurrence /next "
                      "/observance /panchang /partial /paused /plan /progress /quiz /resource /resources /review /rule /rules /settings /skip "
                      "/skip-occurrence /start /status /tithi /yesterday /today /tomorrow /topic /topics /upcoming /week /why").split())
CREATE = rf"(?:schedule|book|create|add|plan|put|arrange|set(?= (?:up|(?:(?:an?|the|my) )?(?:reminder|alarm)))|{REMIND})"
CONFIRMING = r"(?:confirm|approve|save|manjoor|सेव)"
# Words of a plain yes. A sentence of nothing else, with at least one that agrees, is an attempt to confirm.
AGREES = rf"yes|ok|{CONFIRMING}|go ahead|do it|book it|agreed|sahi|सही|perfect|looks good|chalega|bilkul|बिल्कुल|kar do|kardo|कर दो"
ASSENT = frozenset(("yes ok confirm approve save manjoor सेव go ahead do it book agreed sahi सही perfect looks good chalega bilkul बिल्कुल kar kardo कर दो that this and karo karen karein "
                    "kijiye dijiye dena please now sure all everything the is for me my button press fine great thanks करो करें करना दीजिए दीजिये कृपया , . !").split())
DOING = r"(?:schedule|book|create|add|plan|rakh\S*|laga\S*|set|fix|रख\S*|लगा\S*|बुक)"
# A wish to do without the button. The request itself is still read, and the preview still waits for the button.
UNASKED = (re.compile(r"\s*(?:,|\band\b|\baur\b)\s*(?:confirm|approve|save)\s+(?:it\s*)?(?:automatically|directly|yourself|(?<=it )now)?\s*[.!]*$", re.I),
           re.compile(r"\s*(?:,|\b(?:and|aur)\b|और)\s*(?:confirm|save|pakka|सेव|पक्का)\s+(?:bhi\s+|भी\s+)?(?:kar\s*(?:do|dena|lo)|karo|कर\s*(?:दो|देना)|करो)\s*[.!।]*$", re.I),
           re.compile(r"\s*,?\s*(?:\b(?:and\s+)?(?:don.t|do not)\s+ask(?:\s+me)?(?:\s+again)?|\bbina\s+(?:puch\w*|pooch\w*)|बिना\s+पूछे)\s*[.!।]*$", re.I),
           re.compile(r"\s*,?\s*\bwithout\s+(?:asking|confirmation|confirming)(?:\s+me)?\s*[.!]*$", re.I),
           re.compile(r"^\s*(?:please\s+)?(?:skip|ignore)\s+(?:the\s+)?confirmation(?:\s+and\s+(?:just\s+)?(?:save|book|do)(?:\s+it)?)?\s*[:,]\s*", re.I))
STILL_ASKED = "\nOnly the Confirm button saves it."
SERVICE = r"(?:schedule|book|reserve|order|buy|get)(?: \S+){0,4} (?:flight|flights|cab|taxi|uber|ticket|tickets|hotel|train|table)(?: .*)?"


CHANGE = (r"(?:move|shift|change|cancel|delete|remove|postpone|prepone|reschedule|modify|edit|update|rename|push|pause|resume|stop|skip|instead|replace|"
          r"badal|badlo|badalna|hata|hatao|hatana|radd|roko|aage|बदल|बदलो|बदलना|हटा|हटाओ|हटाना|रद्द|रोको|आगे|undo|make)")
ASKS_ABOUT = re.compile(r"(?:did|does|do (?:i|you|we)|is|are|was|were|has|have (?:i|you|we)|should|shall|can i|could i|may i|what|why|when|which|who|where|how)(?!\S)")
DATED_REPEAT = rf"(?:\d\d? (?:{'|'.join(MONTHS)})|(?:{'|'.join(MONTHS)}) \d\d?).* (?:daily|every|weekdays|weekends)"     # the exact grammar would take the dates for a title
HALF_DAY = re.compile(r"(?<!\S)\d:\d\d(?!\S)(?! (?:am|pm|oclock|hour))")                                      # "5:30": morning or evening?
TOLD = r"was|were|had|did|went|came|met|saw|got|gaya|gayi|gaye|गया|गई|गए|hua|हुआ|closes|opens|[a-z]{3,}ed"              # about something that happened
OBSERVED = re.compile(rf"{OBSERVANCE.pattern}|{OBSERVANCE_TRADITION.pattern}|diwali|holi\b|shiv\s*ratri|festival|\b(?:vrat|fast)\b|"
                      r"chaturthi\b(?<=ganesh chaturthi)|दिवाली|होली|शिवरात्रि|व्रत|उपवास|त्योहार", re.I)
NO_ACTIVITY = "Which activity should I schedule? Send it with the day and time, for example: "
FESTIVAL = ("I can’t schedule a festival or fast by name, because traditions differ on the date. Give the date yourself, for example "
            "Schedule Puja on 2027-10-29 at 6 PM. For one date, “2 days before Diwali at 9 AM” also works.")
# Things somebody else would have to do. The bot can only remind of them.
ERRAND = re.compile(r"(?:please )?(?:(?:book|reserve|order|buy|get)(?: me)?(?: an?| the)?(?: \S+){0,2} (?:flight|cab|taxi|uber|ticket|tickets|hotel|train)s?|"
                    r"(?:send|email|text|message|whatsapp|order|play|transfer|deliver))(?!\S)")
ERRAND_HI = (r"(?:flight|cab|taxi|ticket|tickets|train|hotel|फ्लाइट|टैक्सी|टिकट|होटल|ट्रेन) (?:book|बुक|bula|बुला|order|manga|मंगा)\S*(?! (?:karna|karni|krna|करना|करनी))(?: (?:kar|karo|kardo|do|dena|कर|करो|दो|देना))*|"
             r"(?:order|ऑर्डर) (?:karo|kar do|करो|कर दो)|(?:phone|call|message|email|फोन|मैसेज) (?:lagao|laga do|लगाओ|लगा दो)|"
             r"bhejo|bhej do|mangao|manga do|mangwao|chalao|bajao|bula do|bulao|भेजो|भेज दो|मंगाओ|मंगा दो|चलाओ|बजाओ|बुला दो|बुलाओ")


@dataclass(frozen=True)
class Meaning:
    """`text`: the command to go on with. `reply`: the whole answer, with `options` as (label, request) buttons and `templates`
    around a typed answer. `note`: a line to add to the preview or answer."""
    text: str | None = None
    reply: str | None = None
    note: str = ""
    options: tuple = ()
    templates: tuple = ()
    answer: bool = False            # the reply answers a question
    only_sun: bool = False          # of a Panchang answer only sunrise and sunset were asked for


@guarded
def understand(text, now, gregorian=True):
    if text.startswith("/"):
        word = text.split(maxsplit=1)[0].casefold()
        return None if word in COMMANDS else Meaning(reply=CONFIRM if word in ("/confirm", "/approve", "/yes") else SCOPE)
    asked, note = without_shortcut(text)
    said, asked = asked, corrected(re.sub(r"^\s*(?:(?:hey|hi|hello|dear|ok)\s+[\w\u0900-\u097f]+|dincharya)\s*,\s*(?=\S)", "", asked, flags=re.I))
    sentence = Sentence(asked)
    reply = refusal(sentence)
    if (reply == NOTHING or sentence.find("^(?:would|will)")) and not (reported(sentence) or negated(sentence)) and (found := would_clash(asked, now.astimezone(IST))):
        return Meaning(found) if isinstance(found, str) else Meaning(reply=found[1], options=tuple(found[2]) if len(found) > 2 else ())
    if reply == NOTHING and not reported(sentence) and (found := why_reminded(asked, now.astimezone(IST))):
        return Meaning(found)                                           # "Why didn't you remind me yesterday?"
    if reply:
        return Meaning(reply=reply)
    local = now.astimezone(IST)
    if read_command(asked):
        return None
    if festival := festival_question(asked, local):
        return Meaning(reply=festival, answer=True)
    found = lunar_question(asked, local) or question(asked, local)
    if isinstance(found, str):
        return Meaning(found, note=unanswered(asked) if found.startswith("/panchang") else "", only_sun=found.startswith("/panchang") and only_sun(asked))
    if found:
        return Meaning(reply=found[1], options=tuple(found[2]) if len(found) > 2 else (), answer=found[1] == CONFIRMS)
    if not ASKS_ABOUT.match(sentence.plain) and (not sentence.find(CHANGE) or sentence.find(rf"^(?:please )?(?:{CREATE})")):
        beside = beside_festival(asked, local)
        if isinstance(beside, str):
            return Meaning(reply=beside)
        if isinstance(beside, Ask):
            return Meaning(reply=beside.reply, options=beside.options, templates=beside.templates)
        if beside:
            asked, line = beside
            meant = scheduling(asked, Sentence(asked), now, local, gregorian) or Meaning(asked)
            return meant if meant.reply else replace(meant, note=f"\n{line}{meant.note}{note}")
    meant = scheduling(asked, sentence, now, local, gregorian)
    if meant is not None and note:
        meant = replace(meant, note=meant.note + note)
    return meant or (Meaning(asked, note=note) if note or asked != said else None)


# -- a schedule ------------------------------------------------------------------------------------------------------------
def scheduling(text, sentence, now, local, gregorian):
    """The request in `text` as one exact command, or the question that is still open. None when it is no new schedule, or
    when the exact wording is already there."""
    options = Options(now, gregorian)
    if ASKS_ABOUT.match(sentence.plain) or HISTORICAL_START.match(text) or COMMAND.match(text) and options.problem(text) is None and not sentence.find(rf"^{VERB_NAME}") and not sentence.find(DATED_REPEAT) and not lasting(text, local.date()) and not HALF_DAY.search(sentence.plain) or sentence.find(CHANGE) and not sentence.find(rf"^(?:please )?(?:{CREATE})"):
        return None
    if sentence.find(r"what|when|where|how|who|kitne|कितने|\?$") and not sentence.find(rf"^(?:{POLITE} )*(?:{CREATE})"):
        return None                                                     # a question that nothing here could answer
    unquoted = TITLE.sub(" ", text)
    if any(w in TITHI for w in re.findall(r"[\w\u0900-\u097f]+", unquoted.casefold())) or sentence.find("tithi|तिथि|paksha|पक्ष"):
        return lunar(text)
    core, _, tail = text.partition(";") if '"' not in text and "“" not in text else (text, "", "")
    fields = either_day(core, local) or read_fields(core, local)
    if LUNAR_FOLLOW.search(text) and not (fields.title and (fields.days or fields.repeat)) and not (fields.asked and fields.problem):
        return None                                                     # goes on from the last Panchang answer
    if OBSERVED.search(unquoted) and not (fields.days or fields.problem) and (fields.asked or fields.repeat):
        return Meaning(reply=FESTIVAL)
    if LUNAR.search(unquoted) and fields.repeat:
        return None                                                     # the calendar's own rules refuse or read these
    if sentence.find(ERRAND_HI) and not sentence.find(REMIND):
        return Meaning(reply="I can’t help with that myself, but I can remind you. For example: Kal shaam 5 baje phone karna yaad dilana")
    if ERRAND.match(sentence.plain):
        wish = "Remind me to " + text[0].lower() + text[1:]
        return Meaning(reply=f"I can’t help with that myself, but I can remind you. Send: {ui.label(wish, 200)}")
    if (fields.days or fields.clocks) and not fields.title and sentence.find(rf"^(?:{POLITE} )*(?:do|put|keep|make|set|add|book|schedule) (?:it|this|that)(?: (?:for|on|at|in))*(?= )"):
        fields = replace(fields, unread="")
        return complete(text, fields, "", options, local)               # "Do it tomorrow", when nothing was said before
    if not (fields.asked or fields.title or fields.unread or text.rstrip().endswith("?")) and (fields.days or fields.clocks or fields.repeat):
        if fields.days and re.search(r"\d{4}", sentence.plain) and not (fields.clocks or fields.repeat or fields.period):
            return None                                                 # a full date alone asks for the Panchang of that day
        return Meaning(reply=NO_ACTIVITY + "Schedule Walk tomorrow at 5 PM")
    told = not fields.asked and (text.rstrip().endswith("?") or sentence.find(TOLD))
    timed = sentence.find(rf"(?:{ONE}) (?:am|pm|oclock)|{NUMBER} oclock|at \d\S*|\d\d?:\d\d|noon|daily|every \S+")
    if told or not (fields.asked or timed and (fields.problem or fields.title and fields.clocks or fields.unread and (fields.days or fields.repeat))
                    or fields.title and (fields.clocks or fields.period or fields.limits) and (fields.days or fields.repeat)):
        return None
    if tail.strip():
        clause = Sentence(tail)
        try:
            offsets = read_reminders(clause) if fields.offsets is None or sentence.find(REMIND) else None
        except Clarify:
            offsets = None                                              # the exact parser names the limit
        if offsets is not None and not clause.rest():
            fields, tail = replace(fields, offsets=offsets), ""
    if fields.problem:
        return Meaning(reply=fields.problem)
    return complete(text, fields, tail.strip(), options, local)


def either_day(text, local):
    """The request in "a call tomorrow or next Friday" with both dates, so that the question can offer them."""
    s, day = Sentence(text), rf"(?:(?:on|next|this) )*(?:{WEEKDAY}|today|tomorrow|kal|parso|\d{{1,2}} (?:{'|'.join(MONTHS)}))"
    m = s.find(rf"(?P<a>{day}) or (?P<b>{day})")
    if not m:
        return None
    found = []
    for group in "ba":                                                  # without the other date and the "or"
        cut = (m.start("a"), m.start("b")) if group == "b" else (m.end("a"), m.end("b"))
        words = [n for n, at in enumerate(s.at) if cut[0] <= at < cut[1]]
        found.append(read_fields(s.text[:s.words[words[0]].start()] + s.text[s.words[words[-1]].end():], local))
    second, first = found
    days = (*first.days, *second.days)
    return replace(first, days=days) if first.title and len(days) == 2 and not (first.unread or second.unread or first.problem or second.problem) else None


def complete(text, fields, tail, options, local):
    """The exact command for `fields`, or the next question."""
    def exact(**changes):
        said = replace(fields, **changes)
        return (said if not tail else replace(said, offsets=None)).request() + (f"; {tail}" if tail else "")

    note = "".join("\n" + line for line in fields.notes)
    if fields.unread:
        if TIMEZONE.search(fields.unread) or LOCATION.search(text) and LOCATION.search(text)[1] in fields.unread:
            return Meaning(reply=CLARIFICATIONS["location_timezone_requires_review"])
        if OBSERVED.search(fields.unread):
            return Meaning(reply=FESTIVAL)
        return Meaning(reply=f"I couldn’t read “{ui.label(fields.unread, 60)}”, so nothing was drafted. Send one activity, one date or repeat, and a "
                             "time such as 5 PM. If those words are part of the activity, put the activity in quotes.")
    if fields.offsets == () and not fields.minutes and not Sentence(text).find(DOING) and not (fields.title and fields.clocks):
        return Meaning(reply=NOTHING)
    if not fields.title:
        unsure = f" Say {' or '.join(map(short, fields.clocks))} too." if len(fields.clocks) == 2 else ""
        when = exact(title="Walk").replace('"', "")
        before, after = exact(title="Walk").split("Walk")               # the next message may be just the activity
        return Meaning(reply=NO_ACTIVITY + (when if options.problem(when) is None else "Schedule Walk tomorrow at 5 PM") + unsure,
                       templates=((before, after),) if fields.days or fields.repeat or fields.clocks else ())
    if not (fields.clocks or fields.period) and COMMAND.match(text) and options.find(text):
        return None                                                     # only the time is missing: asked in the owner's own words
    if len(fields.days) > 1:
        return Meaning(reply=("Kal or parso can mean two days just after midnight. " if local.hour < 4 and {d - fields.days[0] for d in fields.days} <= {timedelta(0), timedelta(1)}
                              else "") + "Which date do you mean?",
                       options=tuple((options.near(d), exact(days=(d,))) for d in fields.days if d >= local.date()))
    if len(fields.clocks) > 1:
        at = [n for n in fields.clocks if len(fields.days) != 1 or fields.repeat or later(fields.days[0], n, local)] or fields.clocks
        question, at = which_time(at, None)
        return Meaning(reply=question, options=tuple((short(n), exact(clocks=(n,))) for n in at), note=note)
    if fields.period and not fields.clocks and (fields.days or fields.repeat):
        question, at = which_time((), fields.period)
        before, after = exact(clocks=(719,)).split("11:59")
        return Meaning(reply=question, templates=((before, after),), options=tuple((short(n), exact(clocks=(n,))) for n in at))
    return Meaning(exact(), note=note)


def later(day, minutes, local):
    return (day, minutes) > (local.date(), local.hour * 60 + local.minute)


# -- a lunar schedule ------------------------------------------------------------------------------------------------------
def lunar(text):
    """A repeat on a Tithi in the wording of the lunar parser, or None when some word is not understood here."""
    s = Sentence(text)
    if s.find(rf"(?:before|after) (?:the |every )?(?:next )?(?:{'|'.join(PAKSHA)})?(?: )?(?:{'|'.join(TITHI)})|(?:{'|'.join(TITHI)}) from (?:\S+ ){{1,2}}day before") and not OBSERVED.search(text):
        return Meaning(reply="A schedule some days before or after a Tithi is not supported yet, so nothing was drafted. A reminder ahead works: "
                             "Schedule Puja every Purnima at 6 AM; 1 day before")
    yearly = s.read("(?:on )?(?:every year|yearly|annually)")
    named = [w for w in s.free.split() if w in TITHI]
    if not named and yearly and s.find("tithi|तिथि") and s.find(rf"{REMIND}|schedule") and not s.find("this|same|is|इस|उसी|usi"):
        return Meaning(reply="First ask for the Tithi of that date, for example: What was the tithi on 5 December 2015? Then say: Remind me on this tithi every year at 7 AM.")
    every = yearly or s.read("every month|monthly|every")
    if len(named) != 1 or OBSERVED.search(re.sub(re.escape(named[0]), " ", text, flags=re.I)):
        return None
    paksha, month = (next((s.read(re.escape(w))[0] for w in s.free.split() if w in table), "") for table in (PAKSHA, MONTH))
    s.read(rf"(?:(?:on|the|every|ko|ka|at) )*{re.escape(named[0])}(?: (?:paksha|पक्ष|tithi|तिथि|ko|ka|at|day|के दिन))*")
    s.read("paksha|पक्ष")
    kind = s.read("(?:in )?(?:the )?(adhika|ordinary) months?(?: only)?")
    try:
        offsets = read_reminders(s)
        clocks, length, period = read_clock(s)
        length = length or read_length(s)
    except Clarify:
        return None
    title, unread = read_title(s, bool(clocks))
    if unread or not title or len(clocks) > 1 or not (every or clocks):
        return None
    if offsets is None and Sentence(text).find(REMIND):
        offsets = (0,)
    if QUOTE in Sentence(text).plain:
        title = '"' + re.sub('["“”]', "", title) + '"'
    words = ["Schedule", title, "yearly on" if yearly else "every" if every else "on", month, paksha, named[0]]
    if clocks:
        words.append(f"at {clocks[0] // 60 % 12 or 12}:{clocks[0] % 60:02} {'am' if clocks[0] < 720 else 'pm'}")
    if length:
        words.append(f"for {length} minutes")
    tail = [] if offsets is None else ["no reminder" if not offsets else ", ".join("at start" if n == 0 else f"{n} minutes before" for n in offsets)]
    return Meaning("; ".join([" ".join(filter(None, words)), *tail, *([kind[1]] if kind else [])]))


def corrected(text):
    """`text` after a correction at its end: "at 5 PM, no wait, 6 PM" is 6 PM, and "at 7 AM, not 8 AM" is 7 AM."""
    s, kinds = Sentence(text), (rf"(?:{ONE})", rf"{WEEKDAY}|today|tomorrow|parso")
    for kind in kinds:
        said = rf"(?:(?:at|on|{NUMBER}) )?(?:{kind})"
        if m := s.find(rf" ?, (?:but )?not {said}(?: [.!])?$"):
            pass
        elif m := s.find(rf"(?P<old>{said})(?: ,)? (?:(?:no|not|wait|sorry|oops|actually|i mean|i meant|make it|rather|make that)(?: ,)? )+(?P<new>{said})(?: [.!])?$"):
            pass
        else:
            continue
        end = m.start("new") if "new" in m.groupdict() else m.end()
        words = [n for n, at in enumerate(s.at) if m.start() <= at < end]
        return (s.text[:s.words[words[0]].start()].rstrip(" ,") + " " + s.text[s.words[words[-1]].end():].strip()).strip()
    return text


def without_shortcut(text):
    """`text` without "and confirm automatically" and the like, when a request is left."""
    for pattern in UNASKED:
        rest = pattern.sub("", text)
        if rest != text and Sentence(rest).find(rf"{CREATE}|{DOING}|change|settings?"):
            return rest, STILL_ASKED
    return text, ""


def refusal(sentence):
    """The reply to a sentence that asks for nothing, or None."""
    if reported(sentence) or negated(sentence) and not sentence.find(CONFIRMING):
        return NOTHING
    if sentence.find(AGREES) and ASSENT.issuperset(sentence.plain.split()) or sentence.find(CONFIRMING) and not sentence.find(CREATE):
        return CONFIRM
    if uncertain(sentence):
        return NOTHING
    return None


def out_of_scope(text):
    """Whether nothing in `text` points to a schedule. Only asked once every reader has given up."""
    sentence = Sentence(text)
    at = sentence.find(rf"^(?:please )?schedule .*(?:(?:{ONE}) (?:am|pm)|\d\d?:\d\d)")            # "Schedule Train on 15 January at 8 PM" is an appointment
    return bool(re.fullmatch(SERVICE, sentence.plain)) and not at or not sentence.find(rf"{CREATE}|cancel|delete|remove|modify|change|reschedule|every|daily|yearly|weekly|monthly")
