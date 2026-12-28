"""The open question and the newest preview, so that the next message can be short: "shaam 5 baje", "make it 8", "no, Sunday",
"forget it". In memory only and for 15 minutes. A changed preview is a new preview: the old one is withdrawn, and only Confirm saves."""
from dataclasses import dataclass, replace
from datetime import timedelta
import re

from dincharya.lunar_intent import Clarify
from dincharya.daily_queries import read_command
from dincharya.find_schedule import SMALL, action, same_word, stem, title_words
from dincharya.telegram_ui import minutes
from dincharya.plain_text import REMIND, USED, Sentence, guarded, negated, uncertain, whole
from dincharya.read_fields import (COUNT, HALVES, ONE, PERIOD, LENGTH, MONTH, WEEKDAY, Fields, clock, counted, day_times, names, nth, number, read_clock, read_days, read_fields, read_length, read_limits, read_reminders,
                                   read_repeat, short, span, weekday_numbers, which_time)

LIFETIME = 900
UNKNOWN = -9999                 # stands for the time that an unfinished request does not have yet
# Said alone, these end the open question or withdraw the preview.
DROP = whole(r"(?:(?:no|not|ok|please|actually|thanks|ab|अब|ise|isko|इसे|इसको|,|\.|!) )*(?:no|not|not (?:mind|now|needed)|(?:not|mat|na) (?:save|add|schedule|book|want|rakho|rakhna|रखो|रखना|karo|करो)(?: (?:it|that|this))?|(?:cancel|forget|drop|leave|skip|stop|delete|remove|discard|abort)(?: (?:it|that|this|about it|the (?:draft|preview|request|question)|kar|karo|kardo|do))*|"
             r"hata\S*(?: do| dena)?|हटा\S*(?: दो| देना)?|undo|start (?:over|again)|rehne (?:do|dijiye|de)|रहने (?:do|दो|दीजिए|दे)|jaane do|jane do|जाने दो|chhodo|chodo|chhod do|छोड़ो|छोड़ दो|cancel (?:kar )?(?:do|karo)|रद्द (?:कर )?(?:दो|करो)|not chahiye|no thanks|no thank you)"
             r"(?: (?:please|thanks|now|then|,|\.|!))*")
# "4 PM, no wait, 5 PM" and "kal nahi, parso": what counts is said after the last of these.
INSTEAD = whole(r"(?:(?:no|not|sorry|oops)(?: ,)?(?: (?:wait|sorry|actually|make it))?|actually|i mean(?:t)?|wait|rather|balki|बल्कि)(?: ,)?")
SPAN_BY = rf"(?:push|delay|postpone|move|shift)(?: (?:it|that))?(?: back)? by ({COUNT}) (day|week)"
NAME = r"^(?:(?:change|make|and|please|the|•+) )*(?:(?:call|name|rename) it(?: as| to)?|(?:title|name)(?: to| is| should be| :)) (?P<name>\S.*)|^(?:(?:iska|इसका) )?(?:naam|नाम)(?: (?:ko|ka|badal kar|badalkar|badal|बदल कर|बदलकर|बदल))* (?P<name2>\S.*?) (?:rakho|rakh do|kar do|karo|रखो|रख दो|कर दो|करो)"
SHIFT = rf"(?:by )?({LENGTH}) (?:ka )?(later|late|earlier|early|before(?= kar| kardo| कर)|aage|आगे|der se|देर से|jaldi|जल्दी|peeche|पीछे|forward|back)|(later|earlier|forward|ahead|back|up) by ({LENGTH})|(?:(?:push|delay|postpone|prepone|move|shift|bring)(?: (?:it|that))? )?by ({LENGTH})"
SOONER = ("earlier", "early", "before", "jaldi", "जल्दी", "forward", "up", "ahead")          # in English "forward" is earlier; Hindi "aage" is later
CHANGE = r"(?:make|change|move|shift|set|push|reschedule|update|badal\S*|बदल\S*|kar|karo|kardo|do|dena|dijiye|कर|करो|दो|देना|दीजिए|karna|करना|rakho|रखो)"
WORDS = whole(rf"(?:{CHANGE}|it|that|this|the|a|an|my|i|to|at|on|for|by|of|in|from|with|only|just|once|please|also|too|and|then|same|again|add|is|be|should|will|let|instead|"
              r"take|takes|lasts|lagega|lagenge|lagta|लगेगा|लगेंगे|लगता|ab|अब|extend|longer|shorter|long|wrong|oh|meant|now|yes|ok|appointment|event|meeting|one|time|date|day|reminder|repeat|start|starting|"
              r"but|actually|rather|fine|good|better|best|great|perfect|would|works?|suits?|thanks|thank|you|badha|bada|badhao|बढ़ा|बढ़ाओ|khiska|khiskao|खिसका|"      # "5 pm is fine, but on Monday"
              r"ko|ka|badalkar|बदलकर|liye|lie|लिए|se|से|ise|isko|iska|इसे|इसको|इसका|hai|bhi|भी|aur|और|wala|vala|wali|वाला|ji|sirf|सिर्फ|galat|गलत|samay|समय|shuru|शुरू|,|\.|!|-)")
ALSO = r"also|too|add|same|bhi|भी|and|aur|और"


@dataclass(frozen=True)
class Draft:
    """The newest preview of a dated or repeating schedule."""
    fields: Fields
    proposal: str
    message: int
    expires: float
    change: tuple = ()              # (schedule, revision) when the preview replaces a saved schedule


@dataclass(frozen=True)
class Edit:
    fields: Fields | None = None    # the changed schedule
    reply: str = ""                 # or why nothing was changed
    another: bool = False           # a second schedule: the first preview stays


def remembered(text, proposal, message, now, change=(), offsets=None):
    """The draft behind a preview of the exact request `text`, or None when it cannot be changed in a few words. `offsets` are the
    reminders, None when the owner did not name them."""
    core = re.match(r'(?:"[^"]*"|[^";])*', text)[0]
    if re.search(r"clamp|invalid", text[len(core):]):
        return None                             # a rule for short months, which has no field
    fields = replace(read_fields(core, now), offsets=None if offsets is None else tuple(offsets))
    whole_request = fields.title and len(fields.clocks) == 1 and (len(fields.days) == 1 or fields.repeat) and not fields.unread and not fields.problem
    return Draft(replace(fields, notes=()), str(proposal), message, now.timestamp() + LIFETIME, change) if whole_request and message else None


def drops(text):
    return DROP.fullmatch(Sentence(text).plain) is not None


@guarded
def edited(text, draft, now):
    """What `text` changes in `draft`, or None when it is about something else. `now` is the local time."""
    old = draft.fields
    text = re.sub(r"^\s*(?:please\s+)?(?:can|could|will|would)\s+you\s+(.+?)\??\s*$", r"\1", text, flags=re.I)
    if text.startswith("/") or text.rstrip().endswith("?") or re.match(r"(?:please\s+)?(?:schedule|book|create|replace with)\s", text, re.I):
        return None                             # a command, a question or a new request
    text = re.sub(r"\btoo (?=early\b|late\b)", "", text, flags=re.I)
    again = bool(whole(ALSO).search(Sentence(text).plain))
    if m := re.match(rf"\s*(?:nahi|nahin|nhi|नहीं|नही)\s+(\S.*)", text, re.I):       # "nahi Sunday ko" is "no, Sunday"; "Sunday nahi" is not
        rest = Sentence(m[1])
        text = m[1] if rest.find(rf"^(?:{WEEKDAY}|tomorrow|kal|parso|{ONE})") and not rest.find("not") else text
    s = Sentence(re.sub(r"(?<!\S)(?:bhi|भी|also|too)(?!\S)", " ", text, flags=re.I))
    for n, word in enumerate(s.words):
        if n and word[0].casefold() == "not" and s.words[n - 1][0] not in (",", "."):       # "Sunday not Monday": Sunday. In Hindi it is the other way round
            s.mark(s.at[n], len(s.plain))
            break
    if (m := s.find(rf"(?:, |and |because )?({ONE}) is (?:early|late)$")) and draft.fields.clocks[0] in day_times(m[1], None):
        s.mark(*m.span())                       # "7 tomorrow, 5 is too early"
    if m := s.find(r"^(?:no ,? ?)?not (?:\S+ ){1,4}?(?:,|but|instead)"):          # "not tomorrow, Monday"
        s.mark(0, m.end())
    corrections = [m for m in INSTEAD.finditer(s.plain) if s.free[m.end():].strip(" ,.!" + USED) and s.free[m.start()] != USED and (m.start() or not re.match("not(?! ,)", m[0]))]
    if corrections and not whole(rf"no (?:{REMIND}|limit)|not {REMIND}|yaad not dila").search(s.plain):
        s.mark(0, corrections[-1].end())
    try:
        counted(s)
        return change(s, old, now, again)
    except Clarify as error:
        return Edit(reply=f"{error} The preview above is unchanged.") if not unknown(s, old) else None


def change(s, old, now, again):
    today, new, read = now.date(), old, False
    if s.find(rf"(?:{ONE}|{WEEKDAY}|today|tomorrow|kal|parso) or (?:{ONE}|{WEEKDAY}|today|tomorrow|kal|parso)"):
        s.read(rf"(?:{ONE}|{WEEKDAY}|today|tomorrow|kal|parso) or (?:{ONE}|{WEEKDAY}|today|tomorrow|kal|parso)")
        raise Clarify("Give one start time or one date.")
    if m := s.find(NAME):
        group = "name" if m["name"] else "name2"
        words = [n for n, at in enumerate(s.at) if m.start(group) <= at < m.end(group)]
        title = s.original(words[0], words[-1]).strip(' ."“”!')
        return Edit(replace(old, title=title)) if 1 <= len(title) <= 80 else None
    day, following = old.days[0] if old.days else None, False
    if m := s.find(r"(?:on )?(?:the )?(?:next day|day after)(?! tomorrow)"):
        if day is None:
            raise Clarify("That schedule repeats. Name the days, such as every Monday.")
        s.take(m)
        new, read, following = replace(new, days=(day + timedelta(days=1),)), True, True
    if day and (m := s.read(SPAN_BY)):
        new, read = replace(new, days=(day + timedelta(days=number(m[1]) * (7 if m[2] == "week" else 1)),)), True
    if day and new is old and (m := s.read(rf"by ({COUNT}) (day|week)")):
        ahead = number(m[1]) * (7 if m[2] == "week" else 1)
        new, read = replace(new, days=(day + timedelta(days=-ahead if whole("prepone|preponed|bring|brought|advance").search(s.plain) else ahead),)), True
    if m := s.read(rf"({COUNT}) (day|week) (?:ka )?(later|earlier|aage|आगे|peeche|पीछे|before(?= kar| karo| kardo| कर))|(next) (week)(?: instead)?$"):
        if day is None:
            raise Clarify("That schedule repeats. Name the days, such as every Monday.")
        ahead = (1 if m[4] else number(m[1])) * (7 if (m[2] or m[5]) == "week" else 1)
        new, read = replace(new, days=(day + timedelta(days=-ahead if m[3] in SOONER else ahead),)), True
    if m := s.read(rf"(?:until|till|ends?(?: at)?) ({ONE})$") if not old.repeat else None:
        ends = [n - old.clocks[0] for n in day_times(m[1], None) if n > old.clocks[0]]
        if not ends:
            raise Clarify("The end must be after the start.")
        new, read = replace(new, minutes=ends[0]), True
    if not old.repeat and s.read(r"until (?:evening|morning|afternoon|night|lunch|dinner|late|then|.*(?:ends|over|done))"):
        raise Clarify("Give the end as a time such as 6 PM.")
    if s.read(rf"(?:remove|delete|drop|cancel|no) (?:the |all |any |my )*(?:{REMIND})|(?:{REMIND}) (?:hata\S*|हटा\S*)(?: do| दो)?|yaad (?:not|mat|na) dila(?: do| दो| na)?"):
        new, read = replace(new, offsets=()), True
    if (more := whole("extend|longer|shorten|shorter").search(s.plain)) and (m := s.read(rf"(?:by )?({LENGTH})(?: longer| shorter)?") if s.find(f"by {LENGTH}|{LENGTH} (?:longer|shorter)") else None):
        if not old.minutes:
            raise Clarify("It has no length yet. Give the whole length, such as for 45 minutes.")
        minutes = old.minutes + (span(m[1]) if more[0] in ("extend", "longer") else -span(m[1]))
        if not 1 <= minutes <= 1440:
            raise Clarify("Give a length from one minute to 24 hours.")
        new, read = replace(new, minutes=minutes), True
    if not s.find(REMIND) and (m := s.read(SHIFT)):
        minutes, way = span(m[1] or m[4] or m[5]), m[2] or m[3]
        at = old.clocks[0] + (-minutes if way in SOONER or not way and whole("prepone|preponed|bring|brought|advance").search(s.plain) else minutes)
        if not 0 <= at < 1440:
            raise Clarify("That moves it to another day. Give the date and time.")
        new, read = replace(new, clocks=(at,)), True
    offsets = read_reminders(s)
    if offsets is None and (m := s.read(rf"({LENGTH}) before")):
        offsets = (span(m[1]),)
    if offsets is not None:
        s.read(REMIND)
        if again and old.offsets and offsets:
            offsets = tuple(sorted({*old.offsets, *offsets}))
        new, read = replace(new, offsets=offsets), True
    if whole(rf"every ({WEEKDAY}).*").fullmatch((old.repeat or "").casefold()) and (m := s.read(rf"(?:on |every )?((?:{WEEKDAY})(?:(?: (?:,|and))+ (?:{WEEKDAY}))+)")):
        repeat = f"every {names(sorted({*weekday_numbers(m[1]), *(weekday_numbers(old.repeat.casefold()) if again and 'instead' not in s.plain else ())}))}"
    elif day and (m := s.read(r"(?:every )?(week|month|year)|(week|month|year)ly") if whole(r"weekly|monthly|yearly|every (?:week|month|year)(?! (?:on|ko|ka))").search(s.plain) else None):
        unit = (m[1] or m[2])
        repeat = {"week": f"every {names([day.weekday()])}", "month": f"every month on the {nth(day.day)}", "year": f"every year on {day:%m-%d}"}[unit]
    else:
        repeat = read_repeat(s, today)
    if repeat and re.fullmatch(r"every \d+ weeks", repeat) and (on := weekday_numbers(old.repeat.casefold()) if old.repeat else [day.weekday()]):
        repeat += f" on {names(on)}"                 # "make it fortnightly" keeps the weekday
    if repeat:
        limits = kept(old.limits, read_limits(s, today, repeat))
        if day and starts_before(repeat, today, day) and not any(limit.startswith("starting") for limit in limits):
            limits = (f"starting {day}", *limits)
        new, read = replace(new, repeat=repeat, days=(), limits=limits), True
    elif old.repeat and (limits := read_limits(s, today, old.repeat)):
        new, read = replace(new, limits=kept(old.limits, limits)), True
    elif not old.repeat:
        read_limits(s, today, None)                 # "until Sunday" has no meaning for one date: say what is missing
    weekday = s.find(WEEKDAY)
    if old.repeat and s.read("(?:make it |just |only )*(?:once|one time|ek baar|एक बार)$"):
        raise Clarify("Which date? For example: only on 2027-01-15.")
    days, notes = read_days(s, today, now)
    only = whole("only|once|just|sirf|सिर्फ|ek baar|एक बार").search(s.plain)
    if days and old.repeat and not repeat and whole("starting|start|from|shuru|शुरू").search(s.plain):
        new, read = replace(new, limits=(f"starting {days[0]}", *(limit for limit in old.limits if not limit.startswith("starting")))), True
    elif days and old.repeat and not repeat and only and not weekday:
        new, read = replace(new, repeat=None, limits=(), days=days, notes=notes), True
    elif days and old.repeat and not repeat:
        if not weekday or not (only or whole(WEEKDAY).search(old.repeat.casefold())) or "week" in old.repeat or "month" in old.repeat:
            raise Clarify("That schedule repeats. Name the days, such as every Monday.")
        numbers = {days[0].weekday()} | (set(weekday_numbers(old.repeat.casefold())) if again else set())
        new, read = replace(new, repeat=f"every {names(sorted(numbers))}"), True
    elif days:
        new, read = replace(new, days=days, notes=notes), True
    clocks, length, period = read_clock(s)
    if not clocks and not period and (m := s.find(r"(?:to|it|at|time) (\d{1,2})(?= (?:instead|please|then|now|,|\.|!|kar|karo|do|•+)|$)|^(?:(?:•+|ok|no|and|,|make|so) )*(\d{1,2})(?= instead| ko| then| •|$)")):
        s.take(m)
        n = int(m[1] or m[2])
        if not 1 <= n <= 12:
            raise Clarify("Give the time with AM or PM, such as 5:30 PM.")
        clocks = (n % 12 * 60, (n % 12 + 12) * 60)
    if m := not clocks and s.read(r"(am|pm)$"):                     # "I meant PM"
        clocks, period = (old.clocks[0] % 720 + 720 * (m[1] == "pm"),), None
    if clocks:
        # Half of the day not said: the nearer time when it is at most two hours away (D3), else a question.
        near = tuple(n for n in clocks if abs(n - old.clocks[0]) <= 120)
        new, read = replace(new, clocks=near if len(near) == 1 else tuple(clocks), minutes=length or new.minutes), True
    elif period:
        new, read = replace(new, clocks=(), period=period), True
    length = read_length(s) or ((m := s.read(LENGTH)) and span(m[0]))
    if length:
        new, read = replace(new, minutes=length), True
    if not read:
        lost = whole(r"change|modify|edit|badal\S*|बदल\S*|wrong|galat|गलत").search(s.plain) and not unknown(s, old)
        return Edit(reply="What should change? For example: make it 8, or no, Sunday, or for 30 minutes.") if lost else None
    left = unknown(s, old)
    if left:
        return None if new.title.casefold() not in s.text.casefold() and not whole(rf"^{CHANGE}|it|that").search(s.plain) else Edit(
            reply=f"I couldn’t read “{left[:60]}”, so the preview above is unchanged.")
    if whole(REMIND).search(s.plain) and (clocks or days) and offsets is None:
        return None                                 # "remind me at 5" asks for something new
    another = again and not old.repeat and (bool(days) or following and bool(whole("same").search(s.plain)))
    if another and not whole("same").search(s.plain):
        return Edit(reply="One preview holds one date. Confirm this one, then send the other date as a new request.")
    return Edit(new, another=another)


def kept(old, new):
    """The limits after a change: a new first date, or a new end, replaces the old one."""
    begins = [[limit for limit in limits if limit.startswith("starting")] for limits in (new, old)]
    ends = [[limit for limit in limits if not limit.startswith("starting")] for limits in (new, old)]
    return tuple((begins[0] or begins[1]) + (ends[0] or ends[1]))


def starts_before(repeat, today, day):
    """Whether `repeat` alone would start before `day`."""
    plain = repeat.casefold()
    if "month" in plain or "year" in plain:
        return (day - today).days > (27 if "month" in plain else 364)
    numbers = weekday_numbers(re.sub("[^a-z ]", " ", plain))
    return today + timedelta(days=min(((n - today.weekday()) % 7 for n in numbers), default=0)) < day


def unknown(s, old):
    """The unread words that are neither filler nor the name of the draft."""
    title = set(Sentence(old.title).plain.split())
    left = [word for word in s.free.split() if word.strip(USED) and word not in title and not WORDS.fullmatch(word)]
    return " ".join(left)


@guarded
def restated(text, request, now, offered=()):
    """The fields of the unfinished `request` after an answer that also changes it: "actually Sunday", "Sunday at 5 PM instead". `offered`: the times
    of an open question such as "6 AM or 6 PM?", which stay open unless the answer names a time or a part of the day."""
    fields = read_fields(request, now)
    if not (fields.title and (fields.days or fields.repeat)) or fields.unread or fields.problem:
        return None
    edit = edited(text, Draft(replace(fields, clocks=(UNKNOWN,), period=None), "", 0, 0), now)
    if edit is None or edit.fields is None or edit.another:
        return None
    new = edit.fields
    if new.period and offered:
        first, last = HALVES[new.period]
        return replace(new, clocks=tuple(n for n in offered if first * 60 <= n < last * 60) or tuple(offered), period=None)
    return replace(new, clocks=(tuple(offered) or fields.clocks) if new.clocks == (UNKNOWN,) else new.clocks)


STALLS = whole(r"(?:(?:please|ok|just|hm+|um+|uh+|wait|hold on|ruko|रुको|रुकिए|rukiye|thehro|ठहरो|(?:one|a|ek|एक|just) (?:second|sec|minute|moment|मिनट|सेकंड)|good question|let me (?:think|see|check)|thinking|"
               r"i(?:'ll| will) (?:tell|let) you.*|later|(?:not|i'm not|i am not) sure|idk|i (?:do )?not know|pata not|nothing|whatever|anything|good|great|nice|really|lol|haha|bata(?:ta|ti|unga|ungi) .*|baad in.*|,|\.|!|\?|…) ?)+")


@guarded
def activity(text, now):
    """The name that `text` gives to an open question for the activity, or None when it says something else."""
    fields = read_fields(text, now)
    said = Sentence(text)
    wish = action(text)[0]
    if STALLS.fullmatch(said.plain) or uncertain(said) or said.find("^(?:why|who|whose|where|which|is|are|was|do you|did|does|kyon|kyu|kyun|kaun|kahan|क्यों|कौन|कहाँ)") or (
            wish in ("cancel", "skip", "pause", "resume") or wish == "stop" and re.match("stop", said.plain) or wish == "change" and said.find(r"to|by|from|\d.*")):
        return None                             # not a name: "wait", "who are you", "delete dentist"
    if (fields.days or fields.repeat or fields.clocks or fields.problem or fields.unread or fields.offsets or text.startswith("/") or "?" in text
            or not fields.title or len(fields.title) > 60 or read_command(text) or negated(said)
            or said.find("today|tomorrow|show|what|when|how|help|schedule|panchang|tithi")):
        return None
    return fields.title.replace('"', "")


@guarded
def which(text, options):
    """The number of the offered option that `text` points to: "the second one", "Ravi", "12 January". None when it names none."""
    s = Sentence(text)
    listed = [m and title_words(m[1]) for label, _ in options for m in [re.match(r"\d+\. ([^,]+)", label)]]
    said = {stem(w) for w in s.plain.split() if not whole(rf"{SMALL}|one|wala|wale|wali|वाला|वाले|वाली|please|[.!]").fullmatch(w)}
    fits = [n for n, title in enumerate(listed) if title and said and {same_word(w, title) for w in said} <= title]
    if len(fits) == 1:
        return fits[0]
    if m := re.fullmatch(r"(?:the )?(1st|2nd|3rd|first|second|third|last|pehla|pahla|पहला|dusra|doosra|दूसरा)(?: (?:one|wala|वाला|option))?", s.plain):
        place = {"1st": 0, "first": 0, "pehla": 0, "pahla": 0, "पहला": 0, "3rd": 2, "third": 2, "last": len(options) - 1}.get(m[1], 1)
        return place if 0 <= place < len(options) else None
    if m := whole(rf"(?:(?:the|in|this|sorry|no|,|{PERIOD}) )*(?:(?:{PERIOD}) not |not (?:{PERIOD}) (?:, |but )?)?(?:(?:the|in) )*({PERIOD})(?: (?:one|wala|वाला|ko|please|time))*").fullmatch(s.plain):
        first, last = HALVES[m[1]]
        clocks = [minutes(re.sub(r"^\d+\. .*?(\d{1,2}:\d\d [AP]M).*", r"\1", label)) for label, _ in options]      # "7 AM", or the time in "1. Walk, Every day at 6:45 AM"
        fits = [n for n, at in enumerate(clocks) if at and first * 60 <= at[0] < last * 60]
        return fits[0] if len(fits) == 1 and (len(options) == 2 or any(listed)) else None
    said = whole(rf"(?:\d{{1,2}}(?:st|nd|rd|th)?(?: of)? (?:{MONTH})|(?:{MONTH}) \d{{1,2}}(?:st|nd|rd|th)?)").fullmatch(s.plain)
    day = said and (int(re.search(r"\d+", s.plain)[0]), next(m for m in MONTH.split("|") if m in s.plain))
    fits = [n for n, (label, _) in enumerate(options) if day and re.search(rf"\b{day[0]} {day[1][:3]}\b", label, re.I)]
    return fits[0] if len(fits) == 1 else None


# Around a typed answer these change nothing: the answer still leads to a preview.
SOFTLY = re.compile(r"^(?:(?:let'?s|let us|i'?d) say|how about|what about|maybe|perhaps|say|shayad|शायद|i think)\s+|\s+(?:of course|i think|i guess|actually|rather)[.!]?$|\?$", re.I)


@guarded
def answers(text, now, offered=()):
    """(question, [(label, exact words)], notes): what a typed answer to an open question can stand for. "shaam 5 baje" is 17:00, and
    "5 baje" is a choice. `offered`: the times on the buttons. No words when it says more than a date, a repeat and a time."""
    text = SOFTLY.sub("", text)
    fields = read_fields(f"at {text}" if re.fullmatch(r"\d{1,2}", text) else text, now)
    when = fields.repeat or (f"on {fields.days[0]}" if len(fields.days) == 1 else "")
    if (fields.title or fields.unread or fields.problem or len(fields.days) > 1
            or not (when or fields.clocks or fields.period)):
        return "", [], ()
    more = f" for {fields.minutes} minutes" if fields.minutes else ""
    more += "" if fields.offsets is None else "; " + (", ".join("at start" if n == 0 else f"{n} minutes before" for n in fields.offsets) or "none")
    if not (fields.clocks or fields.period):
        return "", [] if more else [(when, when)], fields.notes
    if not (fields.clocks or when) and len(offered) == 2:                       # "in the evening" for "7 AM or 7 PM?"
        first, last = HALVES[fields.period]
        inside = [n for n in offered if first * 60 <= n < last * 60]
        if len(inside) == 1:
            return "", [(short(inside[0]), clock(inside[0]))], ()
    half = {n < 720 for n in offered}
    if len(fields.clocks) == 2 and len(offered) > 2 and len(half) == 1:         # 7 after "What time in the morning?"
        fields = replace(fields, clocks=tuple(n for n in fields.clocks if (n < 720) in half))
    question, clocks = which_time(fields.clocks, fields.period)
    return question, [(short(n), (f"{when} at {clock(n)}" if when else clock(n)) + more) for n in clocks], fields.notes
