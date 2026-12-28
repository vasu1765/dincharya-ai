"""Which saved schedule a sentence means, and what should happen to it: "move my yoga to 7", "Skip yoga tomorrow", "kal wali meeting
ek ghanta aage kar do".

Nothing here reads the database or changes a schedule. `action` recognises the wish, `fits` finds the schedules by name, and `read`
says what the sentence means for one of them: a day and a time that go with the name must fit that schedule, the rest is the change.
Every plan leads to a preview that names the schedule, and only its Confirm button changes anything."""
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
import re

from dincharya import telegram_ui as ui
from dincharya.feedback_intent import IST
from dincharya.gregorian import ORDINALS
from dincharya.lunar_intent import Clarify
from dincharya.plain_text import QUOTE, REMIND, USED, Sentence, doubtful, guarded, reported, whole
from dincharya.read_fields import (DAYS, HALVES, KARO, LENGTH, MONTH, NUMBER, ONE, PERIOD, POLITE, WEEKDAY, Fields, counted, names, nth, read_clock,
                                   read_days, read_fields, read_limits, read_repeat, clock)

START = rf"^(?:(?:{POLITE}|only|just|sirf|सिर्फ|i (?:want|need|have|would like|'d like) to|i'd like to) )*"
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
    ("set", rf"{START}(?:make|set|add|keep|put)|(?:{KARO}|rakho|rakh do|रखो|रख दो)(?: {KARO})*$|{START}{REMIND}(?= .*before (?:my|the|every|this|that)| (?:about|of|for) .*(?:before|earlier))|^(?:{POINTS})(?= .*(?:{REMIND}))"),
)
NEW = r"^(?:make|set|add|keep|put)(?: me| up)? (?:an?|another|new|one more)(?! (?:\S+ )*(?:reminder|alert))"
# Said as news or in passing: "the meeting got moved to 5", "no yoga tomorrow", "car service ab nahi chahiye". These only count when a saved
# schedule has that name; otherwise the sentence is read like any other.
MOVED = r"(?:moved|shifted|postponed|preponed|rescheduled|changed|pushed|delayed|brought forward)"
DAY = rf"(?:{WEEKDAY}|today|tomorrow|kal|parso)"
REST_STAYS = r"(?:, )?(?:and )?(?:baaki|baki|बाकी)(?: (?:sab|सब))? (?:rehne|rahne|रहने) (?:do|dijiye|दो|दीजिए)"
FUTURE = r"\S+(?:ga|gi|ge|गा|गी|गे)"
HINTS = (
    ("resume", rf"{START}(?:undo|end|lift|remove|cancel) (?:the )?(?:pause|hold)(?: on| of| for)?|{START}(?:unpause|continue(?= with))"),
    ("cancel", rf"(?:cancel|radd|रद्द)(?=$| [,.!])|"                                             # "Ravi ke saath wali meeting cancel"
               r"(?:is|was|got|has been|is getting|been) (?:cancelled|canceled|called off|scrapped|off|not (?:happening|on))|(?:cancel|radd|रद्द) (?:ho|हो) \S+(?: is)?|"
               rf"(?:i|we) (?:not|no longer) (?:need|want|do)(?: (?:the|my|to|go|have|for|do))*|(?:ab |अब )?not (?:chahiye|चाहिए)(?: is)?|"
               rf"{START}(?:drop|ditch|scratch|forget(?: about)?|scrap|clear|free up|take(?= .* (?:off|out)(?!\S)))"),
    ("skip", r"^not be able to (?:attend|make it to|make|go to|come to|join|do)(?: (?:the|my))*|(?:i|we)(?:'ll|'m| am| will| are)? not (?:be able to |going to )?(?:make it to|make|attend|go to|do|doing|be at|come to|join|have|going to|going for|go for)(?: (?:the|my))*|"
             rf"^(?:(?:ok|so|,) )*no(?! (?:{REMIND}|need|wait|not|problem|thanks|,))|not (?:\S+ )?{FUTURE}|not (?:(?:ho|ja|kar|aa|हो|जा|कर|आ) )?(?:rahe|raha|rahi|रहे|रहा|रही|payega|jana|karna|जाना|करना)(?: \S+)?$|not(?: is)?$|(?:is|was) not happening|(?:i'm|i am) (?:skipping|missing)"),
    ("change", rf"(?:(?:is|was|got|gets|has|have|had|been|be)(?: (?:now|just|being|been|getting))* {MOVED}|{MOVED}(?= (?:to|by)(?!\S)))(?: (?:back|up))?|{LENGTH} (?:later|earlier)$|"
               rf"{START}(?:swap|switch|slide|bump|put(?= .* off(?!\S))|do(?= .* instead(?: of|$)))|(?:badha|bada|बढ़ा|बढा|khiska|खिसका|sarka|सरका|tal|taal|टाल)(?: {KARO})*$|(?:shift|change|badal|बदल) (?:ho|हो) \S+"),
    ("set", rf"^(?:give|send) me(?=.* (?:{REMIND}).* before$)|(?:needs?|has|have|should|must|will)(?: (?:to|now))* (?:be|start|begin)|(?:is|starts?|begins?|hoga|hogi|होगा|होगी|rahega|rahegi|रहेगा|रहेगी)(?=.* (?:now|instead|onwards|ab|अब|jagah|जगह)(?!\S))|now (?:is|starts?|begins?)|instead of|rather than|instead$|from now on|now onwards|(?:{DAY})(?: ko)? not ,(?= (?:{DAY})(?!\S))|"
            r"(?:hoga|hogi|होगा|होगी|rahega|rahegi|रहेगा|रहेगी|(?:hota|hoti|होता|होती) is|is)$|"
            rf"from (?:{LENGTH}|{NUMBER} day) before (?:{REMIND})(?: {KARO})*"),
)
FROM_DAY = rf"from (?P<day>(?:(?:next|this) )?{DAY})(?: (?:on|onwards))?|(?P<day2>{DAY}) from(?: hi)?"
QUESTION = r"^(?:did|does|do|is|are|was|were|has|have|should|shall|what|what's|why|when|which|who|where|how|if|suppose)(?!\S)"
# Words for any entry. They name a schedule only when its title has nothing better.
ASIDE = r"(?:any ?more|any longer|from now on|now onwards|(?:from|on|off) (?:the |my )?(?:calendar|list|diary|schedule|plan)|ab|अब)"
KIND = r"schedule|rule|serie|series|appointment|session|class|meeting|visit|event|activity|activitie|slot|booking|reminder|routine|practice|lesson|entry|call"
SMALL = r"with|for|and|of|the|an?|to|at|in|on|ko|ka|from|my|me"
TIMED = rf"{PERIOD}|{WEEKDAY}|{MONTH}|today|tomorrow|kal|daily|weekly|monthly|yearly|every|\d.*"
FILLER = (rf"(?:{KIND})s?|both|dono|दोनों|{SMALL}|{KARO}|all|every|any|entire|whole|that|this|is|it|date|dates|time|please|now|also|only|just|again|instead|on hold|hold|off|out|one|"
          r"wala|wale|wali|vala|vali|jagah|जगह|वाला|वाले|वाली|sirf|सिर्फ|ise|isko|इसे|इसको|usko|ji|future|upcoming|next|recurring|kaam|काम|about|badalkar|badal|बदलकर|बदल|liye|lie|लिए|samay|time|समय|waqt|वक्त|calendar|list|any|be|will|want|i|you|can|could|\W")
REMINDS = whole(REMIND)
UNTIL = rf"until (?!\d{{1,2}}(?:[: ]\d\d)?(?: (?:am|pm|oclock))?$).+|(?:for )?(?:the )?(?:next )?(?:{NUMBER}|an?) (?:day|week|month)(?: (?:ka )?(?:liye|lie|लिए))?|(?:this|next|is|इस) (?:week|month)|from .+ (?:on|onwards)"
TIMED_ONE = rf"(?:{ONE})(?: oclock)? (?:one|wala|wale|wali|vala|vali|वाला|वाले|वाली)"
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
    already: bool = False           # `reply` says that the schedule is like that already


class Misfit(Clarify):
    """The day or the time in the sentence belongs to another schedule."""


class Already(Clarify):
    """The schedule is like that already."""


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


REASON = re.compile(r"\s*(?:,?\s+(?:because|since|kyunki|kyonki|क्योंकि)\s.+|,\s*(?:i|we|main|mai|mein|मैं|hum|हम)\s.+)$", re.I)      # "cancel it, I can't go"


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


@guarded
def hinted(text):
    """(wish, sentence) for what is said in passing, or (None, sentence)."""
    asked = re.sub(r"^\s*(?:can|could|shall|should)\s+we\s+", "", text, flags=re.I)
    s = Sentence(asked.rstrip(" ?") if asked != text else text)
    if asked == text and s.find(QUESTION) or s.find(rf"^(?:{POLITE} )*(?:schedule|book|create|plan|arrange)") or reported(s) or doubtful(s) or s.find(
            r"(?:not|never) (?:cancel|skip|delete|remove|stop|pause|move|change|shift)"):
        return None, s
    for name, pattern in HINTS:
        if (m := s.find(pattern)) and (m.end() < len(s.plain) or name != "set" or REMINDS.search(m[0]) or whole("ab|अब|jagah|जगह|now|instead|not ,").search(s.plain)):
            if not whole("before|instead|rather|later|earlier").search(m[0]):
                s.mark(*m.span())
            for word in (rf"(?:, )?(?:and )?not (?:(?:at|on) )?(?:{ONE}|{WEEKDAY}|today|tomorrow)$", "off|out", ASIDE, REST_STAYS):
                s.read(word)
            return name, s
    return None, s


def stem(word):
    if re.search(r"(?:ne|ने)$", word) and len(word) > 3:
        word = word[:-1] + ("a" if word.endswith("e") else "ा")          # "jama karne" is "jama karna"
    return word[:-2] if re.search(r"(?:ss|x|ch|sh)es$", word) else word[:-1] if re.search(r"[^s]s$", word) and len(word) > 3 else word


LETTERS = {letter: sound for letters, sound in (
    ("कख", "k"), ("गघ", "g"), ("चछ", "c"), ("जझ", "j"), ("टठतथ", "t"), ("डढदध", "d"), ("ङञणनंँ", "n"), ("प", "p"), ("फ", "f"), ("बभ", "b"), ("म", "m"), ("य", "y"),
    ("र", "r"), ("ल", "l"), ("व", "v"), ("शषस", "s"), ("ह", "h")) for letter in letters}


def sound(word, soft=False):
    """The consonants of a word, alike in both scripts: "हवन" and "Havan", "मीटिंग" and "meeting". `soft`: the g of "gym"."""
    if re.search("[\u0900-\u097f]", word):
        found = "".join(LETTERS.get(letter, "") for letter in word)
    else:
        found = re.sub("ch", "C", re.sub("g(?=[eiy])", "j", word) if soft else word)
        for old, new in (("ph", "f"), ("([bdgjkst])h", r"\1"), ("[cq]", "k"), ("C", "c"), ("w", "v"), ("z", "j"), ("x", "ks"), ("[^bcdfghjklmnprstvy]", "")):
            found = re.sub(old, new, found)
    return re.sub(r"(.)\1+", r"\1", found[:1] + found[1:].replace("y", ""))


def same_word(word, words):
    """`word`, or the one of `words` that is the same word in the other script."""
    hindi = bool(re.search("[\u0900-\u097f]", word))
    if word not in words and len(sound(word)) == 1:                     # "आशा" and "Asha": one consonant, and the same first vowel
        vowel = lambda w: next((v for v, letters in (("a", "aअआ"), ("i", "iइई"), ("u", "uउऊ"), ("e", "eएऐ"), ("o", "oओऔ")) if w[0] in letters), None)
        return next((w for w in words if vowel(word) and len(w) > 2 and hindi != bool(re.search("[\u0900-\u097f]", w)) and sound(w) == sound(word) and vowel(w) == vowel(word)), word)
    return word if word in words or len(sound(word)) < 2 else next(
        (w for w in words if hindi != bool(re.search("[\u0900-\u097f]", w)) and {sound(w), sound(w, True)} & {sound(word), sound(word, True)}), word)


def title_words(title):
    return {stem(w) for w in Sentence(re.sub(r'["“”]', " ", title)).plain.split() if re.search(r"\w", w)}


def name_in(s, title):
    """(positions of the words that name `title`, how well), best 0, or None. A quoted name must be the title or a part of it."""
    words = title_words(title)
    said = {n: same_word(stem(s.word(n)), words) for n in range(len(s.words)) if s.free[s.at[n]] != USED}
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


def elsewhere(text, schedules, said):
    """The `fits` that `text` names by a word that is not in `said`, the request that is being talked about. Words that any correction
    can hold name nothing: "no, 6 PM" is not about "No sugar"."""
    from dincharya import conversation
    s, known = Sentence(text), title_words(said)
    unsaid = whole(rf"{SMALL}|{TIMED}|{NUMBER}|no|not|sorry|wait|half|quarter|noon|midnight|minute|hour|day|week|month|year|(?!(?:{KIND})(?!\S)){conversation.WORDS.pattern}")
    return [(one, at, level) for one, at, level in fits(s, schedules) for own in [title_words(one.title)]
            if any(word in own and same_word(word, known) not in known and not unsaid.fullmatch(word) for n in at for word in [same_word(stem(s.word(n)), own)])]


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
def read(text, one, name, now, on, said=action):
    """The Plan for schedule `one`. `on(day)` gives the starts of its title on a day. `said` is `action` or `hinted`. Raises Misfit and Clarify."""
    wish, s = said(text)
    counted(s)
    wish_ = wish
    reminders = s.find("reminder|alert|remind me" if wish == "stop" else "reminder|alert") and "reminder" not in title_words(one.title)
    if wish == "stop":
        wish = "pause" if s.find(UNTIL) and not s.find(FROM_DAY) else "cancel"
    if wish in ("cancel", "stop") and reminders and one.kind == "":
        if wish_ == "stop" or whole(rf"(?:remove|hata\S*|हटा\S*)").search(s.plain):
            s = part(s, 0, len(s.plain), name)
            s.read(f"(?:{REMIND}|alert)")
            where(s, one, now, on)
            finished(s)
            return Plan("replace", one, replace(one.fields, offsets=())) if one.fields else Plan("modify", one)
    if wish in ("pause", "resume"):
        s = part(s, 0, len(s.plain), name)
        until = None if s.find(FROM_DAY) else s.read(UNTIL)
        s.read(rf"{REMIND}|on hold")
        named = one.weekdays and len(one.weekdays) == 1 and s.find(rf"(?<!on )(?<!from )(?<!this )(?<!next ){DAYS[one.weekdays[0]]}(?! (?:ko|from))")      # "Pause the Monday class"
        days = () if named else read_days(s, now.date(), now)[0]
        where(s, one, now, on)
        s.read("from|on|onwards")
        finished(s)
        if days and days[0] > now.date() or until and wish == "resume":
            skips = [start for day in days[:1] if wish == "pause" for start in on(day)]
            return Plan("ask", one, reply=f"Nothing was changed. I can {'start' if wish == 'resume' else 'pause'} {one.title} {'again ' * (wish == 'resume')}only now, not on a later date.", choices=(
                (f"{wish.capitalize()} it now", Plan(wish, one)), *((f"Skip {ui.day(start)}", Plan("skip", one, start=start)) for start in skips)))
        return Plan(wish, one, note="\nI can’t start it again by myself: resume it in /rules paused." if until else "")
    if wish in ("cancel", "skip"):
        s = part(s, 0, len(s.plain), name)
        week = s.find("(?:(this|is|इस)|next) week")
        left = range(0 if week and week[1] else 7 - now.weekday(), (7 if week and week[1] else 14) - now.weekday())
        if one.weekdays and week and len(starts := [at for n in left for at in on(now.date() + timedelta(days=n))]) == 1:
            s.take(week)                                                # its only date in that week
            finished(s)
            return Plan("skip", one, start=starts[0])
        begins = None if one.once or not one.fields else ending(s, one, now)
        if begins and wish == "cancel":                                 # "Cancel yoga from 1 January": its last date is the day before
            finished(s)
            last = begins - timedelta(days=1)
            if begins <= now.date():
                return Plan("cancel", one)
            if one.upcoming and one.upcoming.astimezone(IST).date() >= begins:
                return Plan("ask", one, reply=f"Nothing was changed. {one.title} has no date before {ui.day(begins)}, so only the whole schedule can end. Which one do you want?", choices=(
                    ("Cancel the whole schedule", Plan("cancel", one)), (f"Skip {ui.day(one.upcoming.astimezone(IST))}", Plan("skip", one, start=one.upcoming.astimezone(IST)))))
            return Plan("replace", one, replace(one.fields, limits=(*(n for n in one.fields.limits if n.startswith("starting")), f"until {last}")))
        if one.kind != "paused" and (begins or s.find(UNTIL)):
            return Plan("reply", one, reply=f"I can skip one date of {one.title} at a time, such as: Skip {one.title} tomorrow. Or pause it until you resume it: Pause {one.title}")
        start, single = where(s, one, now, on, skip=wish == "skip")
        if single is None and name and same_word(stem(s.word(name[0])), KIND.split("|")) in KIND.split("|") and whole(WEEKDAY).search(s.plain[:s.at[name[0]]]):
            single = False                                              # "the Monday class": its day is a part of its name
        finished(s)
        if start and (single is None or whole("any ?more|any longer").search(s.plain)):      # "Cancel the class on Monday", "I don't need yoga on Monday anymore"
            return Plan("ask", one, reply=f"Nothing was changed. Which one do you mean: one date of {one.title}, or the whole schedule?", choices=(
                (f"Skip {ui.day(start)}", Plan("skip", one, start=start)), ("Cancel the whole schedule", Plan("cancel", one))))
        if one.once or one.kind == "paused" or not (single or wish == "skip"):
            return Plan("cancel", one)
        if start is None:
            return Plan("reply", one, reply=f"Which date of {one.title}? For example: Skip {one.title} on {one.upcoming.astimezone(IST).date() if one.upcoming else 'Friday'}")
        return Plan("skip", one, start=start)
    plan = change(s, one, name, now, on)
    if said is hinted and plan.kind in ("replace", "move") and re.search("baad|बाद", text) and len(plan.fields.clocks) == 1:       # "in an hour", or an hour later than now?
        at = ui.clock(time(*divmod(plan.fields.clocks[0], 60)))
        return Plan("ask", one, reply=f"Which one do you mean? I can move {one.title}. For a new entry, send its day and time, such as: Schedule {one.title} today at 5 PM",
                    choices=((f"Move {one.title} to {at}", plan),))
    return plan


def ending(s, one, now):
    """The first day without the schedule in "from Monday" or "from 1 January", marked as read, or None."""
    if m := s.find(FROM_DAY):
        s.take(m)
        return read_days(Sentence(m["day"] or m["day2"]), now.date(), now)[0][0]
    if not any(limit.startswith("starting") for limit in read_limits(copy(s), now.date(), one.fields.repeat)):
        return None
    return next(date.fromisoformat(limit.split()[1]) for limit in read_limits(s, now.date(), one.fields.repeat) if limit.startswith("starting"))


def finished(s):
    left = [w for w in s.free.split() if w.strip(USED) and not whole(FILLER).fullmatch(w)]
    if left:
        raise Clarify(f"I couldn’t read “{ui.label(' '.join(left), 60)}”, so nothing was changed.")


def where(s, one, now, on, skip=False):
    """(start of the one date that `s` means, whether it means one date: None when its day may only name the schedule, such as "the Monday
    class"). Raises Misfit when day or time belong to another schedule."""
    only = bool(s.find("only|just|sirf|सिर्फ|once"))
    weekday, lead = s.find(WEEKDAY), bool(s.find(rf"(?:next|this|coming|upcoming|is|इस) (?:{WEEKDAY})"))
    s.read(rf"(?:this|is|इस)(?= (?:{WEEKDAY}))")            # the coming one, also when that day of this week is over
    dated = s.find(rf"\d+ (?:{MONTH})")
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
    starts = [start for day in days for start in on(day)]
    if weekday and len(one.weekdays) == 1 and not (only or lead or skip) and days[0].weekday() == one.weekdays[0] and not dated:
        return next(iter(starts), None), None
    if not starts:
        raise Misfit
    if len(starts) > 1:
        raise Clarify("Which date do you mean? Write it like 2027-01-15.")
    return starts[0], True


def change(s, one, name, now, on):
    if one.kind == "lunar" or one.fields is None:
        return Plan("modify", one)
    if not one.once:
        s.read(r"(?:from )?(?:today|tomorrow|kal|now) from(?: hi)?|from (?:today|tomorrow|now)(?: on| onwards)?")      # the whole schedule changes, from its next date on
    timed = s.find(TIMED_ONE)
    ends = max((s.at[n] + len(s.word(n)) for n in name), default=timed.end() if timed else 0)
    if m := s.find(rf"(?:the )?(?:title|name) .*?(?:to|as) (?P<new>\S.*)|^•+ .*?(?:to|as) (?P<new2>\S.*)$" if whole("title|name|rename").search(s.plain) else r"(?!)"):
        return renamed(s, one, m.start("new") if m["new"] else m.start("new2"))
    if m := whole(r"(?:naam|नाम)(?: (?:badal|बदल)\S*)?(?: (?:kar|karke|कर|करके))? (?P<new>\S.*?) (?:rakho|rakh do|kar do|karo|रखो|रख दो|कर दो|करो)").search(s.plain):
        return renamed(s, one, m.start("new"), m.end("new"))
    if len(one.weekdays) > 1 and (m := s.find(rf"(?:from )?({WEEKDAY})s? (?:to|from|ka jagah|ka जगह) ({WEEKDAY})s?")) and DAYS.index(m[1]) in one.weekdays:
        s = part(s, 0, len(s.plain), name)
        s.mark(*m.span())
        finished(s)
        return Plan("replace", one, replace(one.fields, repeat=f"every {names(sorted({*one.weekdays, DAYS.index(m[2])} - {DAYS.index(m[1])}))}"))
    first, last = split(s, ends)
    old, new = part(s, 0, first, name), part(s, last, len(s.plain), name)
    if m := new.find(rf"(?:instead of|rather than) (?P<old>.+)$|from (?P<old2>{ONE})$"):
        at = m.start("old") if m["old"] else m.start("old2")
        old = part(s, at, len(s.plain), name)
        new.mark(m.start(), len(new.plain))
    while m := old.find(rf"(?:an? )?(?:{REMIND} )?(?:.*? )?{LENGTH} (?:before|earlier)|{REMIND}"):     # "remind me 1 hour before the dentist"
        old.take(m)
        new.free = new.free[:m.start()] + m[0] + new.free[m.end():]
    for m in old.every(r"\d{1,2}(?! (?:am|pm|oclock|hour|minute|day|week))"):                         # "from 4", "4 ki jagah": the time it has now
        if one.clock and int(m[0]) % 12 == one.clock.hour % 12:
            old.take(m)
        elif one.fields.minutes and int(m[0]) == one.fields.minutes and new.find(LENGTH):             # "45 minutes instead of 60"
            old.take(m)
    start, single = where(old, one, now, on)
    start = start if single else None
    finished(old)
    return apply(new, one, start, single, now, on, bool(whole(WEEKDAY).search(s.plain[:first])))


def split(s, ends):
    """(end of the words that say which one, start of the words that say what is new)."""
    found = [m for m in s.every(rf"to(?= {WHEN})") if not re.search(r"(?:quarter|minute|\d) $", s.plain[:m.start()]) or whole(rf"from (?:{ONE}) to").search(s.plain[:m.end()])]
    # "4 PM to 5 PM" after the name is from … to …
    found = found or [m for m in s.every(rf"to(?= {WHEN})")]
    if found:
        return found[-1].start(), found[-1].start()
    if m := s.find(rf"(?:{DAY})(?: ko)? not ,(?= (?:{DAY})(?!\S))"):        # "kal nahi, Sunday ko"
        s.mark(m.end() - 5, m.end())
        return m.end(), m.end()
    if m := s.find(rf"(?:{ONE}|{WEEKDAY}|today|tomorrow|kal|parso) ka (?:jagah|जगह|badle|बदले|bajay|bajaye|बजाय)(?: (?:at|in|ab|अब))?"):       # "4 ki jagah 5 baje"
        return m.end(), m.end()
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
    if edit.fields.days == (now.date(),) and new.find(WEEKDAY) and max(edit.fields.clocks) <= now.hour * 60 + now.minute:
        edit = replace(edit, fields=replace(edit.fields, days=(now.date() + timedelta(days=7),)))      # "Friday at 11 AM", said on Friday at noon
    if edit.fields == fields:
        raise Already(f"{one.title} is already like that, so nothing was changed.")
    return Plan("replace", one, edit.fields)


def moved(new, one, start, now):
    """The plan for one date of a repeating schedule."""
    local = start.astimezone(IST)
    fields = replace(one.fields, days=(local.date(),), repeat=None, limits=(), clocks=(local.hour * 60 + local.minute,))
    plan = edited(new, one, fields, now, again=False)
    if replace(plan.fields, days=fields.days, clocks=fields.clocks, period=None, notes=()) != replace(fields, notes=()):
        raise Clarify(ONE_DATE)
    return Plan("move", one, plan.fields, start)
