"""Which saved schedule a sentence means, and what should happen to it: "move my yoga to 7", "Skip yoga tomorrow", "kal wali meeting
ek ghanta aage kar do".

Nothing here reads the database or changes a schedule. `action` recognises the wish, `fits` finds the schedules by name, and `read`
says what the sentence means for one of them: a day and a time that go with the name must fit that schedule, the rest is the change.
Every plan leads to a preview that names the schedule, and only its Confirm button changes anything."""
from dataclasses import dataclass, replace
from datetime import datetime, time, timedelta
import re

from dincharya import telegram_ui as ui
from dincharya.feedback_intent import IST
from dincharya.gregorian import ORDINALS
from dincharya.lunar_intent import Clarify
from dincharya.plain_text import QUOTE, REMIND, USED, Sentence, guarded, whole
from dincharya.read_fields import (DAYS, HALVES, KARO, LENGTH, MONTH, NUMBER, ONE, PERIOD, POLITE, WEEKDAY, Fields, names, nth, read_clock,
                                   read_days, read_fields, read_repeat, clock)

START = rf"^(?:(?:{POLITE}|only|just|sirf|सिर्फ|i (?:want|need|have|would like|'d like) to|i'd like to|actually|now) )*"
# Words that point to a schedule without naming it.
POINTS = r"(?:iske|iska|isko|ise|uske|usko|इसके|इसका|इसको|इसे|उसके|उसको)|(?:is|this|that|us|इस|उस) (?:karyakram|kaaryakram|कार्यक्रम|program|event|appointment|meeting|one)"
# The wish, in the order in which it is looked for. English says it first, Hindi says it last.
ACTIONS = (
    ("resume", rf"{START}(?:resume|unpause|restart|reactivate|start(?= .* again))|(?:(?:phir|fir|फिर) from|dobara|दोबारा) (?:shuru|chalu|शुरू|चालू)(?: {KARO})*|(?:resume|chalu|चालू)(?: {KARO})+"),
    ("skip", rf"{START}(?:skip|miss)|skip(?: {KARO})+"),
    ("pause", rf"{START}(?:pause|suspend|put(?= .* on hold))|(?:pause|rok|roko|rokna|रोक|रोको|रोकना)(?: {KARO})*$"),
    ("stop", rf"{START}(?:stop|end|turn off|switch off)|(?:stop|band|bandh|बंद|बन्द)(?: {KARO})+"),
    ("cancel", rf"{START}(?:cancel|delete|remove|scrap|call off|get rid of)|(?:cancel|delete|remove|radd|रद्द)(?: {KARO})+|(?:hata|hatao|hatana|हटा|हटाओ|हटाना)(?: {KARO})*"),
    ("change", rf"{START}(?:move|shift|change|reschedule|postpone|prepone|modify|edit|update|rename|push|delay|bring|advance|extend|shorten)(?: (?:back|up))?(?!\S)"
               rf"|(?:badal|badlo|badalna|बदल|बदलो|बदलना|reschedule|postpone|prepone|shift|change|move)(?: {KARO})*$"),
    # These words also make new schedules. They only count when a saved one fits.
    ("set", rf"{START}(?:make|set|add|keep|put)|(?:{KARO}|rakho|rakh do|रखो|रख दो)(?: {KARO})*$|{START}{REMIND}(?= .*before (?:my|the|every|this|that))|^(?:{POINTS})(?= .*(?:{REMIND}))"),
)
NEW = r"^(?:make|set|add|keep|put)(?: me| up)? (?:an?|another|new|one more)(?! (?:\S+ )*(?:reminder|alert))"
QUESTION = r"^(?:did|does|do|is|are|was|were|has|have|should|shall|what|what's|why|when|which|who|where|how|if|suppose)(?!\S)"
# Words for any entry. They name a schedule only when its title has nothing better.
KIND = r"schedule|rule|serie|series|appointment|session|class|meeting|visit|event|activity|activitie|slot|booking|reminder|routine|practice|lesson|entry|call"
SMALL = r"with|for|and|of|the|an?|to|at|in|on|ko|ka|from|my|me"
TIMED = rf"{PERIOD}|{WEEKDAY}|{MONTH}|today|tomorrow|kal|daily|weekly|monthly|yearly|every|\d.*"
FILLER = (rf"(?:{KIND})s?|{SMALL}|{KARO}|all|every|any|entire|whole|that|this|is|it|date|dates|time|please|now|also|only|just|again|instead|on hold|hold|off|out|one|"
          r"wala|wale|wali|vala|vali|वाला|वाले|वाली|sirf|सिर्फ|ise|isko|इसे|इसको|usko|ji|future|upcoming|next|recurring|be|will|want|i|you|can|could|\W")
UNTIL = rf"until (?!\d{{1,2}}(?:[: ]\d\d)?(?: (?:am|pm|oclock))?$).+|(?:for )?(?:the )?(?:next )?(?:{NUMBER}|an?) (?:day|week|month)(?: (?:ka )?(?:liye|lie|लिए))?|(?:this|next|is|इस) (?:week|month)|from .+ (?:on|onwards)"
ONCE = r"only|just|sirf|सिर्फ|once|next|this|coming|upcoming|is|इस"
WHEN = rf"(?:be |the |around |about |every |next |this )*(?:\d|{NUMBER}|{WEEKDAY}s?|{MONTH}|today|tomorrow|noon|midnight|kal|parso|daily|weekly|weekdays|{PERIOD}|day after|half|quarter|saade|sava|paune)"
ONE_DATE = "One date of a repeating schedule can only be skipped, or moved to another day or time."


@dataclass(frozen=True)
class Saved:
    """One saved schedule. `fields` is None when its repeat cannot be written in one sentence."""
    rule: object
    revision: int
    title: str
    clock: time | None = None
    fields: Fields | None = None
    weekdays: tuple = ()            # for a plain weekly repeat
    upcoming: datetime | None = None
    kind: str = ""                  # "", "paused" or "lunar"

    @property
    def once(self):
        return bool(self.fields and self.fields.days)


@dataclass(frozen=True)
class Plan:
    """What to do with one schedule: cancel, pause, resume, skip, move, replace, or nothing but `reply`. `start` is the one date that is
    skipped or moved. `choices`: (label, plan) when the sentence can mean two things."""
    kind: str
    saved: Saved
    fields: Fields | None = None
    start: datetime | None = None
    reply: str = ""
    note: str = ""
    choices: tuple = ()


class Misfit(Clarify):
    """The day or the time in the sentence belongs to another schedule."""


# -- saved schedules -----------------------------------------------------------------------------------------------------
def repeat_words(rule):
    """An extended repeat in the words of the repeat grammar, or None."""
    if rule.count or rule.invalid_date:
        return None                                 # how many times are left, and what short months do, has to be said again
    n = rule.interval
    if rule.unit == "day":
        return f"every {n} days" if n > 1 else "every day"
    if rule.unit == "week":
        days = rule.weekdays or (rule.anchor.weekday(),)
        return f"every {n} weeks on {names(days)}" if n > 1 else "every day" if len(days) == 7 else f"every {names(days)}"
    if rule.unit == "year":
        return f"every year on {rule.anchor:%m-%d}" if n == 1 else None
    every = f"every {n} months" if n > 1 else "every month"
    if rule.last_day or rule.ordinal_weekdays:
        weekdays = {w for _, w in rule.ordinal_weekdays}
        if rule.month_days or len(weekdays) > 1 or rule.last_day and weekdays or n > 1:
            return None
        return f"{every} on the last day" if rule.last_day else (
            f"on the {' and '.join(f'{ORDINALS[k]} {DAYS[w].capitalize()}' for k, w in rule.ordinal_weekdays)} of {every}")
    return f"{every} on the {' and '.join(nth(d) for d in rule.month_days or (rule.anchor.day,))}"


def saved(row, extended, today):
    """One row of beta.ui_rule_page_v2. `extended`: its GregorianRecurrence, when it has one."""
    rule, revision, title, kind, start, at, offsets, upcoming, minutes, *_ = row
    if kind.startswith("lunar"):
        return Saved(rule, revision, title, at, upcoming=upcoming, kind="lunar")
    core = dict(title=title, clocks=(at.hour * 60 + at.minute,), minutes=minutes, offsets=tuple(offsets))
    if kind == "once":
        return Saved(rule, revision, title, at, Fields(days=(start,), **core), upcoming=upcoming)
    repeat = repeat_words(extended) if extended else {"daily": "every day", "weekly": f"every {start:%A}", "yearly": f"every year on {start:%m-%d}"}.get(kind)
    weekdays = () if not (repeat or "").startswith("every ") or not whole(WEEKDAY).search((repeat or "").casefold()) or "weeks" in repeat else tuple(
        n for n, day in enumerate(DAYS) if day in repeat.casefold())
    limits, step = (), extended.interval if extended else 1
    begins = upcoming.astimezone(IST).date() if step > 1 and upcoming else start
    natural = {"day": 1, "week": 7, "month": 31, "year": 366}[extended.unit if extended else {"daily": "day", "weekly": "week"}.get(kind, "year")]
    if step > 1 or begins > today + timedelta(days=natural):
        limits = (f"starting {begins}",)
    if extended and extended.until:
        limits += (f"until {extended.until}",)
    return Saved(rule, revision, title, at, Fields(repeat=repeat, limits=limits, **core) if repeat else None, weekdays, upcoming)


# -- the wish and the name -------------------------------------------------------------------------------------------------
@guarded
def action(text):
    """(wish, sentence with the wish marked as read), or (None, sentence)."""
    s = Sentence(text)
    if s.find(QUESTION) or s.find(NEW) or s.find(rf"^(?:{POLITE} )*(?:schedule|book|create|plan|arrange|(?:add|set) (?!(?:.* )?(?:reminder|to)(?!\S)))"):
        return None, s
    for name, pattern in ACTIONS:
        if m := s.find(pattern):
            lead = re.match(rf"(?:(?:{POLITE}|i|want|need|to) )*", m[0]) if m.start() == 0 else None
            if name != "set" or m.start() == 0 and not whole(REMIND).search(m[0]):      # "kar do" and "remind me" also belong to the change
                s.mark(m.start() + (lead.end() if lead else 0), m.end())
            return name, s
    return None, s


def stem(word):
    return word[:-2] if re.search(r"(?:ss|x|ch|sh)es$", word) else word[:-1] if re.search(r"[^s]s$", word) and len(word) > 3 else word


def title_words(title):
    return {stem(w) for w in Sentence(re.sub(r'["“”]', " ", title)).plain.split() if re.search(r"\w", w)}


def name_in(s, title):
    """(positions of the words that name `title`, how well), best 0, or None. A quoted name must be the title or a part of it."""
    words = title_words(title)
    said = {n: stem(s.word(n)) for n in range(len(s.words)) if s.free[s.at[n]] != USED}
    quoted = [n for n, word in said.items() if word == stem(QUOTE)]
    if quoted:
        inside = title_words(s.original(quoted[0], quoted[0]))
        return ((quoted[0],), 0 if inside == words else 1) if inside and inside <= words else None
    small, kind, timed = whole(SMALL), whole(KIND), whole(TIMED)
    own = {w for w in words if not (small.fullmatch(w) or kind.fullmatch(w) or timed.fullmatch(w))}
    level = 1
    if not own & set(said.values()):
        own, level = {w for w in words if kind.fullmatch(w) and w != "reminder" or words == {"reminder"}} or ({w for w in words if timed.fullmatch(w)} if not own else set()), 3
        if not own & set(said.values()):
            return None
    first = min(n for n, w in said.items() if w in own)
    last = max(n for n, w in said.items() if w in own)
    at = [n for n, w in said.items() if w in words and (not small.fullmatch(w) or first < n < last)]
    if (after := said.get(last + 1)) and kind.fullmatch(after) and after != "reminder" and last + 1 not in at:
        at.append(last + 1)                         # "my yoga session"
    kinds = {w for w in said.values() if kind.fullmatch(w)}
    return tuple(at), level - (words | kinds == {said[n] for n in at} | kinds or level == 3 and words == {said[n] for n in at})


def fits(s, schedules):
    """[(schedule, positions of its name)] for the schedules that `s` names: by their own words, else by a word such as "meeting"."""
    found = [(one, *at) for one in schedules if (at := name_in(s, one.title))]
    own = [f for f in found if f[2] < 2]
    return [(one, at, level) for one, at, level in own or found]


def names_nothing(s):
    """Whether the sentence points to a schedule without naming it: "this one", "kal wala"."""
    s.read(POINTS)
    s.read(LENGTH)
    s.read(REMIND)
    return not whole(rf"(?!(?:{FILLER}|{TIMED}|{REMIND}|minute|hour|before|half|later|parso|oclock|am|pm|day|week|everything|•+)(?!\S))\S+").search(s.free)


# -- what it means for one schedule ----------------------------------------------------------------------------------------
def part(s, first, last, name):
    """The words of `s` between two positions, without the name."""
    p = Sentence(s.text)
    p.free = s.free
    for n in name:
        p.mark(p.at[n], p.at[n] + len(p.word(n)))
    p.mark(0, first)
    p.mark(last, len(p.plain))
    return p


@guarded
def read(text, one, name, now, on, *, wish=None):
    """The Plan for schedule `one`. `on(day)` gives the starts of its title on a day. Raises Misfit and Clarify."""
    wish_, s = action(text)
    wish = wish or wish_
    reminders = s.find("reminder|alert") and "reminder" not in title_words(one.title)
    if wish == "stop":
        wish = "pause" if s.find(UNTIL) else "cancel"
    if wish in ("cancel", "stop") and reminders and one.kind == "":
        if wish_ == "stop" or whole(rf"(?:remove|hata\S*|हटा\S*)").search(s.plain):
            s = part(s, 0, len(s.plain), name)
            s.read(f"(?:{REMIND}|alert)")
            where(s, one, now, on)
            finished(s)
            return Plan("replace", one, replace(one.fields, offsets=())) if one.fields else Plan("modify", one)
    if wish in ("pause", "resume"):
        s = part(s, 0, len(s.plain), name)
        until = s.read(UNTIL)
        s.read(rf"{REMIND}|on hold")
        where(s, one, now, on)
        finished(s)
        if until and wish == "resume":
            return Plan("reply", one, reply=f"I can start {one.title} again only now, not at a later date. To do that, send: Resume {one.title}")
        return Plan(wish, one, note="\nI can’t start it again by myself: resume it in /rules paused." if until else "")
    if wish in ("cancel", "skip"):
        s = part(s, 0, len(s.plain), name)
        if one.kind != "paused" and s.find(UNTIL):
            return Plan("reply", one, reply=f"I can skip one date of {one.title} at a time, such as: Skip {one.title} tomorrow. Or pause it until you resume it: Pause {one.title}")
        start, single = where(s, one, now, on, skip=wish == "skip")
        finished(s)
        if one.once or one.kind == "paused" or not (single or wish == "skip"):
            return Plan("cancel", one)
        if start is None:
            return Plan("reply", one, reply=f"Which date of {one.title}? For example: Skip {one.title} on {one.upcoming.astimezone(IST).date() if one.upcoming else 'Friday'}")
        return Plan("skip", one, start=start)
    return change(s, one, name, now, on)


def finished(s):
    left = [w for w in s.free.split() if w.strip(USED) and not whole(FILLER).fullmatch(w)]
    if left:
        raise Clarify(f"I couldn’t read “{ui.label(' '.join(left), 60)}”, so nothing was changed.")


def where(s, one, now, on, skip=False):
    """(start of the one date that `s` means, whether it means one date). Raises Misfit when day or time belong to another schedule."""
    only = bool(s.find("only|just|sirf|सिर्फ|once"))
    weekday, lead = s.find(WEEKDAY), bool(s.find(rf"(?:next|this|coming|upcoming|is|इस) (?:{WEEKDAY})"))
    repeat = read_repeat(s, now.date())
    if repeat and one.fields and one.fields.repeat != repeat:
        raise Misfit
    if (m := s.read("(week|month|year)ly")) and one.fields and not (m[1] in (one.fields.repeat or "") or m[1] == "week" and one.weekdays):
        raise Misfit
    days, _ = read_days(s, now.date(), now)
    period = None
    clocks, _, period = read_clock(s)
    at = one.clock.hour * 60 + one.clock.minute if one.clock else None
    if at is not None and (clocks and at not in clocks or period and not clocks and not HALVES[period][0] * 60 <= at < HALVES[period][1] * 60):
        raise Misfit
    if not days or one.kind == "paused":
        return None, only
    if one.once:
        if not set(days) & set(one.fields.days):
            raise Misfit
        return None, False
    if weekday and len(one.weekdays) == 1 and not (only or lead or skip) and days[0].weekday() == one.weekdays[0] and not s.find(rf"\d+ (?:{MONTH})"):
        return None, False                              # "the Monday class" is the class that is on Mondays
    starts = [start for day in days for start in on(day)]
    if not starts:
        raise Misfit
    if len(starts) > 1:
        raise Clarify("Which date do you mean? Write it like 2027-01-15.")
    return starts[0], True


def change(s, one, name, now, on):
    if one.kind == "lunar" or one.fields is None:
        return Plan("modify", one)
    ends = max((s.at[n] + len(s.word(n)) for n in name), default=0)
    if m := s.find(rf"(?:the )?(?:title|name) .*?(?:to|as) (?P<new>\S.*)|^•+ .*?(?:to|as) (?P<new2>\S.*)$" if whole("title|name|rename").search(s.plain) else r"(?!)"):
        return renamed(s, one, m.start("new") if m["new"] else m.start("new2"))
    if m := whole(r"(?:naam|नाम)(?: (?:badal|बदल)\S*)?(?: (?:kar|karke|कर|करके))? (?P<new>\S.*?) (?:rakho|rakh do|kar do|karo|रखो|रख दो|कर दो|करो)").search(s.plain):
        return renamed(s, one, m.start("new"), m.end("new"))
    first, last = split(s, ends)
    old, new = part(s, 0, first, name), part(s, last, len(s.plain), name)
    if m := new.find(rf"(?:instead of|rather than) (?P<old>.+)$|from (?P<old2>{ONE})$"):
        at = m.start("old") if m["old"] else m.start("old2")
        old = part(s, at, len(s.plain), name)
        new.mark(m.start(), len(new.plain))
    while m := old.find(rf"(?:an? )?(?:{REMIND} )?(?:.*? )?{LENGTH} (?:before|earlier)|{REMIND}"):     # "remind me 1 hour before the dentist"
        old.take(m)
        new.free = new.free[:m.start()] + m[0] + new.free[m.end():]
    start, single = where(old, one, now, on)
    finished(old)
    return apply(new, one, start, single, now, on, bool(whole(WEEKDAY).search(s.plain[:first])))


def split(s, ends):
    """(end of the words that say which one, start of the words that say what is new)."""
    found = [m for m in s.every(rf"to(?= {WHEN})") if not re.search(r"(?:quarter|minute|\d) $", s.plain[:m.start()]) or whole(rf"from (?:{ONE}) to").search(s.plain[:m.end()])]
    # "4 PM to 5 PM" after the name is from … to …
    found = found or [m for m in s.every(rf"to(?= {WHEN})")]
    if found:
        return found[-1].start(), found[-1].start()
    if m := s.find(rf"(?:{ONE}|{WEEKDAY}) from(?= (?:{ONE}|{WEEKDAY})(?!\S))"):
        return m.end(), m.end()
    return ends, ends


def renamed(s, one, first, last=None):
    at = [n for n, p in enumerate(s.at) if p >= first and (last is None or p < last)]
    title = s.original(at[0], at[-1]).strip(' ."“”!?')
    if not 1 <= len(title) <= 80:
        raise Clarify("Please give a short activity name.")
    return Plan("replace", one, replace(one.fields, title=title))


def apply(new, one, start, single, now, on, weekday_said):
    """The plan for the words that say what is new."""
    fields, today = one.fields, now.date()
    if not one.once and start is None and not single:
        ahead = copy(new)
        repeat = read_repeat(ahead, today)
        weekday = ahead.find(WEEKDAY)
        limits = whole("starting|start|from|until|shuru|शुरू").search(ahead.free)
        try:
            days = () if repeat or limits else read_days(ahead, today, now)[0]
        except Clarify:
            days = ()
        if days:
            here = [begin for day in days for begin in on(day)]
            if here and not weekday or here and len(one.weekdays) != 1:
                start, new = here[0], ahead             # "push the walk to 6 today"
            elif weekday and one.weekdays:
                every = edited(new, one, replace(fields, days=()), now, again=False)
                once = moved(new, one, one.upcoming.astimezone(IST), now) if one.upcoming else None
                return Plan("ask", one, reply=f"{one.title} repeats. Which dates should move?", choices=(
                    (every.fields.repeat[0].upper() + every.fields.repeat[1:], every), *((
                        (f"Only {ui.day(one.upcoming.astimezone(IST))}", once),) if once else ())))
            else:
                raise Clarify(f"{one.title} repeats. Say which date moves, for example: Move {one.title} on {one.upcoming.astimezone(IST).date() if one.upcoming else 'Friday'} "
                              "to Sunday at 7 AM.")
    if start is not None and not one.once:
        return moved(new, one, start, now)
    if single and not one.once:
        raise Clarify(f"Which date of {one.title}? {ONE_DATE}")
    plan = edited(new, one, fields, now)
    if weekday_said and not one.once and one.upcoming and plan.fields.repeat == fields.repeat and plan.fields.clocks != fields.clocks:
        once = moved(new, one, one.upcoming.astimezone(IST), now)
        return Plan("ask", one, reply=f"{one.title} repeats. Which dates should change?",
                    choices=(("Every date", plan), (f"Only {ui.day(one.upcoming.astimezone(IST))}", once)))
    return plan


def copy(s):
    c = Sentence(s.text)
    c.free = s.free
    return c


def edited(new, one, fields, now, again=None):
    """The replacement for the whole schedule."""
    from dincharya import conversation
    s = copy(new)
    also = bool(whole(conversation.ALSO).search(s.plain)) if again is None else again
    edit = conversation.change(s, fields, now, also)
    if edit is None:
        raise Clarify(f"What should change in {one.title}? For example: Move {one.title} to 7 AM, or Make {one.title} 45 minutes.")
    if edit.reply:
        raise Clarify(edit.reply.replace("the preview above is unchanged", "nothing was changed").replace("The preview above is unchanged.", "Nothing was changed."))
    if edit.fields == fields:
        raise Clarify(f"{one.title} is already like that, so nothing was changed.")
    return Plan("replace", one, edit.fields)


def moved(new, one, start, now):
    """The plan for one date of a repeating schedule."""
    local = start.astimezone(IST)
    fields = replace(one.fields, days=(local.date(),), repeat=None, limits=(), clocks=(local.hour * 60 + local.minute,))
    plan = edited(new, one, fields, now, again=False)
    if replace(plan.fields, days=fields.days, clocks=fields.clocks, period=None, notes=()) != replace(fields, notes=()):
        raise Clarify(ONE_DATE)
    return Plan("move", one, plan.fields, start)
