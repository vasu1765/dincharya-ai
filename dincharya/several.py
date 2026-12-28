"""Several requests in one sentence: "yoga at 6 AM and tea at 7 AM tomorrow", "cancel the walk and the gym".

A sentence is divided only when every part can be read alone. A part can take its day, its verb or its part of the day from
another one. Everything else stays one request, such as "tea with Ram and Shyam at 5 PM". Nothing here saves: every item is a
request that is handled as if the owner had sent it."""
from dataclasses import dataclass, replace
from datetime import date
from itertools import combinations
import re

from dincharya import find_schedule, intents, telegram_ui as ui
from dincharya.daily_queries import read_command
from dincharya.lunar_intent import Clarify
from dincharya.plain_text import NO_REMINDER, REMIND, Sentence, doubtful, negated, reported, whole
from dincharya.daily_observance import festival_question
from dincharya.questions import question
from dincharya.read_fields import HALVES, PERIOD, REMINDERS, WEEKDAY, read_days, read_fields, read_reminders, short

LIMIT = 3                       # the most items of one message
TOO_MANY = f"That is too much for one message. Send one request at a time, or up to {LIMIT} together."
JOINS = r"(?:and|,|;|\.|then|also|plus|&)(?: (?:and|,|;|then|also|after that|please))*"
CHANGES = r"(?:please )?(?:cancel|delete|remove|skip|pause|resume|stop|move|shift|change|postpone|reschedule|push)"
VERBS = {"cancel": "Cancel", "skip": "Skip", "pause": "Pause", "resume": "Resume"}
ACTIVITY = r"yoga|gym|lunch|dinner|breakfast|tea|coffee|walk|swimming|dentist|doctor|bank|meeting|puja|medicine|shopping|class|haircut|office|home|school"     # no person to call
ASKS = r"(?:and )?(?:what|what's|when|which|how|am i|is|are|do i|show|tell|list|kya|kab|when's)"


@dataclass(frozen=True)
class Item:
    label: str
    text: str
    command: str = ""           # of a question


def divided(text, titles):
    """The ways to divide `text` at "and", commas and the like, the most parts first. A name in `titles` stays whole."""
    s, low = Sentence(text), text.casefold()
    names = [m.span() for title in titles if whole(JOINS).search(Sentence(title).plain) for m in re.finditer(re.escape(title.casefold()), low)]
    cuts = []
    for m in whole(JOINS).finditer(s.plain):
        words = [n for n, at in enumerate(s.at) if m.start() <= at < m.end()]
        first, last = s.words[words[0]].start(), s.words[words[-1]].end()
        if 0 < first and last < len(s.text) and not any(a <= first < b for a, b in names):
            cuts.append((first, last))
    ends = [first for first, _ in cuts[1:]] + [len(s.text)]
    cuts = [(first, last) for (first, last), end in zip(cuts, ends) if not reminds(s.text[last:end])]       # a reminder belongs to the item before it
    if len(cuts) > 7:
        return
    for count in range(len(cuts), 0, -1):
        for chosen in combinations(cuts, count):
            edges = [0, *(n for cut in chosen for n in cut), len(s.text)]
            parts = [s.text[a:b].strip(" ,;.") for a, b in zip(edges[::2], edges[1::2])]
            if all(parts):
                yield parts


def reminds(part):
    """Whether `part` is nothing but a reminder: "remind me 10 minutes before"."""
    s = Sentence(part)
    try:
        return read_reminders(s) is not None and not re.search(r"\w", s.free)
    except Clarify:
        return False


def items(text, local, schedules, starts):
    """The items of `text`, or () when it is one request. `schedules(wish)` gives the saved ones; `starts` is that of find_schedule.read."""
    s = Sentence(text)
    if not whole(JOINS).search(s.plain) or reported(s) or negated(s) or doubtful(s):
        return ()
    text, found = intents.corrected(text), {}                           # "at 7 AM, I mean 8 AM" is one request
    titles = [one.title for one in schedules("change")]
    for parts in divided(text, titles):
        if read := together(parts, local, schedules, starts, found):
            return read
    return ()


def together(parts, local, schedules, starts, known):
    """The items of `parts`, or () when one of them is not a request."""
    def once(kind, read, *args):
        if (kind, *args) not in known:
            try:
                known[kind, *args] = read(*args)
            except Clarify:
                known[kind, *args] = None
        return known[kind, *args]

    asked = [once("ask", lambda part: asks(part, local), part) for part in parts]
    if asked[0] and re.match(r"/(?:today|tomorrow|day) ?", asked[0].command):       # "What's on today and tomorrow?"
        asked = [a or whole(rf"(?:on )?(?:today|tomorrow|{WEEKDAY})(?: \?)?").fullmatch(Sentence(part).plain) and once(
            "ask", lambda part: asks(part, local), f"What's on {part}") for a, part in zip(asked, parts)]
    changed = changes([None if asked[n] else part for n, part in enumerate(parts)], local, schedules, starts, once)
    new = added([None if asked[n] or changed[n] is not None else part for n, part in enumerate(parts)], local, once)
    found = tuple(a or b or c for a, b, c in zip(asked, changed, new))
    return found if all(found) else ()


def asks(part, local):
    """A question that the calendar or the Panchang answers."""
    if not re.match(rf"{ASKS}(?!\S)", Sentence(part).plain):
        return None
    found = read_command(part) or question(part, local) or festival_question(part, local) and "festival"
    return Item(ui.label(part, 60), part, found) if isinstance(found, str) else None


# -- saved schedules -------------------------------------------------------------------------------------------------------
def changes(parts, local, schedules, starts, once):
    """An Item for each part that changes a saved schedule. "Cancel the meeting and the havan" has one verb for both. False for a part that
    tells of a saved schedule in words that cannot be read: it is no new one."""
    def wished(part):
        wish, s = find_schedule.action(part)
        for how in () if wish else (find_schedule.hinted,):             # "the meeting got moved to 6"
            passing, s = how(part)
            if passing and any(level < 3 for *_, level in find_schedule.fits(s, schedules(passing))):
                return passing, s, how
        return wish, s, find_schedule.action

    def plan(part):
        wish, s, how = wished(part)
        for one, at, level in find_schedule.fits(s, schedules(wish)) if wish else ():
            if level < 3:
                try:
                    return find_schedule.read(part, one, at, local, lambda day, title=one.title: starts(title, day), how)
                except (Clarify, find_schedule.Misfit):
                    pass
        return None

    def day(said):
        days, _ = read_days(Sentence(said), local.date(), local)
        return days if len(days) == 1 else ()

    said, lent, verb = list(parts), [], ""
    found = [part and wished(part) for part in parts]
    own = [f and f[0] for f in found]
    told = [bool(f) and f[2] is find_schedule.hinted for f in found]
    for n, part in enumerate(parts):
        if part and own[n]:
            lead = whole(CHANGES).match(Sentence(part).plain)
            verb = lead[0].removeprefix("please ").capitalize() if lead else VERBS.get(own[n], "")
        elif part and (word := verb or next((VERBS[w] for w in own[n:] if w in VERBS), "")) and once("plan", plan, f"{word} {part}"):
            said[n] = f"{word} {part}"
            lent.append(n)
    group = [n for n, part in enumerate(parts) if part and (own[n] or n in lent)]
    if lent and (shared := next((d for n in group if own[n] != "set" and (d := once("day", day, said[n]))), ())):
        for n in group:                                                 # "Cancel yoga and walk tomorrow": one date of both
            if own[n] != "set" and not once("day", day, said[n]):
                said[n] = f"{said[n]} on {shared[0]}"
    plans = {n: found for n in group if (found := once("plan", plan, said[n]))}
    if lent and len({p.kind for p in plans.values() if p.kind in (*VERBS, "reply", "replace")}) > 1:
        return [None] * len(parts)
    named = [re.sub(r"\d{4}-\d\d-\d\d$", lambda m: ui.day(date.fromisoformat(m[0])), part or "") for part in said]
    return [Item(ui.label(named[n][0].upper() + named[n][1:], 60), said[n]) if n in plans else False if told[n] else None for n in range(len(parts))]


# -- new schedules ---------------------------------------------------------------------------------------------------------
def added(parts, local, once):
    """An Item for each part that is a new schedule with its own activity and time. Day, repeat and reminders can be shared."""
    remind = next((n for n, part in enumerate(parts) if part and re.match(rf"(?:please )?(?:{REMIND})(?!\S)", Sentence(part).plain)), None)
    read = []
    for n, part in enumerate(parts):
        verb = part and Sentence(part).find(f"{intents.CREATE}|{intents.DOING}")
        said = f"Remind me {part}" if part and remind is not None and n > remind and not verb else part
        read.append(once("new", lambda words: schedule(words, local), said) if said else None)
    closing = Sentence(parts[-1] or "")
    at_end = closing.find(rf"(?:{REMINDERS}|{NO_REMINDER})(?: [.!])*$") and not re.match(rf"(?:please )?(?:{intents.CREATE})(?!\S)", closing.plain) and [
        n for n, f in enumerate(read) if f and f.offsets is not None] == [len(parts) - 1]
    whole_day = (m := closing.find(rf"(?:today|tomorrow|{WEEKDAY}) (?P<period>{PERIOD})(?: [.!])*$")) and m["period"]       # "Wake up at 5 and yoga at 6 tomorrow morning"
    given = [n for n, f in enumerate(read) if f and (f.days or f.repeat)]
    for n, f in enumerate(read):
        if not f:
            continue
        earlier = next((g for g in (*reversed(read[:n]), *read[n + 1:]) if g and g.title), None)
        if not f.title or re.match("with ", f.title, re.I):             # "gym at 7 AM and 6 PM", "9 AM and 6 PM medicine", "a meeting with Asha at 3 PM and with Ravi at 5 PM"
            name = earlier and (earlier.title if not f.title else (m := re.match("(.+?) with ", earlier.title, re.I)) and f"{m[1]} {f.title}")
            if not name or earlier.repeat and f.days and not f.repeat:
                read[n] = None
                continue
            f = replace(f, title=name)
        given = [g for g in given if read[g]]
        if given and n not in given:
            of = read[max((g for g in given if g < n), default=min(given))]
            f = replace(f, days=of.days, repeat=of.repeat, limits=of.limits)
        if len(f.clocks) == 2 and (period := next((m[0] for part in reversed(parts[:n]) if part and (m := Sentence(part).find(PERIOD))), whole_day)):
            inside = [at for at in f.clocks if HALVES[period][0] * 60 <= at < HALVES[period][1] * 60]
            f = replace(f, clocks=tuple(inside) if len(inside) == 1 else f.clocks)      # "subah 6 baje yoga aur 8 baje nashta"
        if at_end:
            f = replace(f, offsets=read[-1].offsets)                    # "…, 10 minutes before" at the end is for all of them
        if (m := earlier and re.fullmatch(r"((?i:call|phone|ring|message|text|email|meet|visit)) [A-Z]\w+", earlier.title)) and re.fullmatch(r"[A-Z][a-z]+", f.title) and not (
                whole(ACTIVITY).search(f.title.casefold())):
            f = replace(f, title=f"{m[1]} {f.title}")                   # "Call Asha at 5 PM and Ravi at 6 PM"
        read[n] = f
    return [f and Item(shown(f), f.request()) for f in read]


def schedule(part, local):
    """The Fields of a complete new schedule, or None."""
    part = re.sub(r"\s+(?:instead|too|as well)$", "", part, flags=re.I)
    s = Sentence(part)
    if intents.refusal(s) or intents.ASKS_ABOUT.match(s.plain) or intents.OBSERVED.search(part) or intents.ERRAND.match(s.plain) or (
            s.find(intents.CHANGE) and not s.find(rf"^(?:please )?(?:{intents.CREATE})")):
        return None
    fields = read_fields(part, local)
    return fields if fields.clocks and not (fields.unread or fields.problem) else None


def shown(f):
    when = f.repeat or (ui.day(f.days[0]) if len(f.days) == 1 else "")
    return ", ".join(filter(None, (ui.label(f.title, 60), when, " or ".join(map(short, f.clocks)), f.minutes and ui.length(f.minutes),
                                   f.offsets is not None and (f"reminder {ui.reminders(f.offsets)}" if f.offsets else "no reminder"))))
