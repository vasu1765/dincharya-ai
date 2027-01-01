"""Questions about the calendar, the settings and the Panchang, turned into the command that answers them.

Each reader recognises a sentence only when it knows every word of it. One unknown word, and the sentence is something else."""
from datetime import timedelta

from dincharya.lunar_intent import Clarify
from dincharya.lunar_natural import TITHI
from dincharya.plain_text import REMIND, Sentence, whole
from dincharya.read_fields import FUTURE_KAL, MONTH, PAST_KAL, WEEKDAY, clock, read_clock, read_days, read_length, read_reminders

FILLER = (r"(?:what|which|when|do|does|did|am|are|i|me|my|we|the|a|an|is|will|be|have|has|got|there|on|for|at|in|of|to|ko|ka|please|tell|show|see|list|give|check|let|find|"
          r"get|can|you|view|open|display|dikhao|dikha|dikhado|batao|bata|bataiye|do|dena|kar|karo|hu|hun|hoon|main|mai|कर|रही|saare|saari|sare|सारे|सारी|सभी|मैंने|दिखाओ|दिखा|दिखाइए|बताओ|बता|बताइए|दो|हूँ|हूं|मैं|yes|"
          r"and|or|with|all|any|how|many|everything|everyone|read|liye|लिए|where|jana|जाना|this|got|look|looks|yeah|agenda|look|looking|like|up|coming|now|hoga|hogi|honge|होगा|होगी|रहा|raha|rahi|rahega|sab|सब|\?|\.|,|!)")
ASKING = r"what|which|when|do i|am i|^is|show|tell|list|see|check|anything|view|open|find|dikhao|dikha|dikhado|batao|bata|bataiye|दिखाओ|दिखा|दिखाइए|बताओ|बता|बताइए|how|\?"
AGENDA = r"read out|schedule|calendar|calender|agenda|plan|plans|planned|scheduled|appointment|appointments|meeting|meetings|event|events|doing|anything|something|kaam|काम|karna|करना|karyakram|kaaryakram|कार्यक्रम|program|programme|dincharya|दिनचर्या|busy|day|kuch|कुछ|happening|booked|commitments?"
FREE = r"free|available|availability|khali|khaali|खाली|फ्री|slot|slots|space|time|gap|gaps|busy|फुर्सत|fursat"
CLASH = r"clash|clashes|clashing|conflict|conflicts|conflicting|overlap|overlaps|overlapping|double[ -]booked|takrav|टकराव"
HELD = r"held|hold|occurrence|occurrences|because|due|date|dates"
RULES = r"recurring|repeating|active|rule|rules|schedules|reminder|routine|routines|modify|change|cancel|edit|pause|stop|activities|regular|saved|every|weekly|monthly"
FESTIVALS = r"diwali|holi|janmashtami|navami|shivaratri|chaturthi|festival|eid|christmas|दिवाली|होली|जन्माष्टमी|शिवरात्रि"
SETTING = r"setting|settings|preference|preferences|default|defaults|usual|सेटिंग|सेटिंग्स|language|bhasha|भाषा|using|explain|duration|length|current|currently|set|convention|lunar|month|reminder|timezone"
LANGUAGES = {"hindi": "hi", "हिंदी": "hi", "हिन्दी": "hi", "english": "en", "angrezi": "en", "अंग्रेज़ी": "en", "अंग्रेजी": "en", "hinglish": "hinglish", "हिंग्लिश": "hinglish"}
SAVE = r"(?:schedule|book|add|create|set|plan|make|change|modify|move|cancel|delete|remove|pause|skip|remind|get reminder)"
SAVED = r"(?:scheduled?|booked?|add(?:ed)?|set(?: up)?|plan(?:ned)?|saved?|creat(?:ed?)|put|rakha|rakhi|रखा|रखी|laga|lagaya|लगा|लगाया|on (?:my|the) (?:calendar|schedule))"
CHANGE = r"(?:change|set|switch|make|update|use|always|every time|by default|from now on|hamesha|हमेशा|keep|kar|karo|kardo|do|dena|to|को|rakho|rakh|कर|करो|दो|देना|रखो|रख|only|as|instead|onwards|should|be|new|automatically|months?|(?:for )?(?:all|every) (?:schedules|activities)|se|ab|अब|from|minute|me)"
MORNING_MESSAGE = r"(?:the |my |your |an? )*(?:daily )?morning (?:ka |wala |वाला )?(?:message|sandesh|मैसेज|मेसेज|संदेश|सन्देश|summary)"
OFF = r"(?:turn|switch)(?: it)? off|off|stop|disable|cancel|remove|delete|(?:band|bandh|बंद|बन्द)(?: (?:kar|karo|kardo|do|dena|कर|करो|दो|देना))*|no more"
SENT = r"time|send|start|starting|turn|enable|want|would|like|could|bhej|bhejo|bhejna|bhejiye|भेज|भेजो|भेजना|भेजिए|chalu|चालू|chahiye|चाहिए|it"
SUN = r"sunrise|sunset|sun (?:rises?|sets?)"
PANCHANG = rf"tithi|panchang|panchaang|nakshatra|{SUN}|तिथि|पंचांग|नक्षत्र|paksha|पक्ष|maah|vaar"
PANCHANG_FILLER = r"delhi|दिल्ली|time|today|date|full|hindu|my|birthday|birth|wedding|anniversary|falls?|lunar|kaunsi|si|सी|sa|सा|see|exact|was|moon|it|details"


CONFIRMS = "Nothing is saved or changed before you press Confirm under the preview. Reject withdraws the preview. A preview that you leave alone changes nothing."


def known(sentence, words):
    """Whether every unread word is a filler or one of `words`."""
    return not whole(rf"(?!(?:{FILLER}|{words})(?!\S))[^\s•]+").search(sentence.free)


def question(text, now):
    """The command that answers `text`, (None, reply) or (None, reply, [(label, command)]) for a problem or a choice, or None.
    `now` is the local time."""
    for reader in (explanation, how_to, why_reminded, morning_message, is_saved, settings, panchang, next_named, clashes, availability, agenda, rules):
        found = reader(text, now)
        if found:
            return found
    return None


def explanation(text, now):
    s = Sentence(text)
    if s.find(r"what|how|when|if|do") and s.find(r"confirm|approve|reject|preview") and s.find(r"happens?|if|need|have to|mean|forget|not") and text.rstrip().endswith("?") and not s.find(r"\d.*"):
        return None, CONFIRMS
    if s.find(r"^(?:can|could|do|does|is it possible)(?!\S)") and s.find(r"something|anything|things|activities|activitie|schedules|reminders?|events|appointments|repeats?|repeating") and text.rstrip().endswith("?") and not (
            s.find(rf"{FREE}|{CLASH}|{HELD}|have|\d\S*|noon|today|tomorrow|kal|parso|{WEEKDAY}")):
        return "/help"                                                  # "Can you repeat something every two weeks?"
    if s.find(r"what|explain|difference|how|meaning|why") and s.find(r"held|on hold") and s.find("happens|happen|mean|explain|meaning|why") and not s.find("tomorrow|today"):
        return "/help held"
    return s.find("difference|differ|explain|meaning|mean|antar|अंतर|farq|फर्क|matlab|मतलब") and s.find("shukla|krishna|शुक्ल|कृष्ण|purnimanta|amanta|adhika") and known(
        s, r"difference|differ|between|explain|meaning|mean|shukla|krishna|शुक्ल|कृष्ण|purnimanta|amanta|adhika|paksha|पक्ष|month|months|अंतर|antar|farq|फर्क|matlab|मतलब") and "/help lunar"


def how_to(text, now):
    """How to do something here: "How do I schedule something for every Friday?", "Weekly reminder kaise lagate hain?" """
    s = Sentence(text)
    return s.find(rf"^(?:(?:and|so|please|ok|,) )*how (?:do|can|could|would|should|to)(?: i| we| you)? {SAVE}|"
                  r"how (?:jodu\S*|jodte|jodna|lagate|lagau|lagana|lagaye|karte|karu|karna|banate|banau|banaye|badlu|badle|badalte|hatau|hataye|जोड़ूँ|जोड़ूं|जोड़ते|जोड़ें|लगाऊँ|लगाते|लगाएँ|लगाएं|करूँ|करूं|करते|करें|बनाऊँ|बनाते|बदलूँ|बदलते|हटाऊँ|हटाते)") and "/help"


def why_reminded(text, now):
    """"Why did you remind me at 6 AM?" """
    s = Sentence(text)
    if not s.find(rf"(?:why|kyon|kyu|kyun|kyo|क्यों|क्यूं|क्यूँ)(?: .*)? (?:{REMIND}|message|ping|notify|notification|disturb)|(?:{REMIND}|message|notification)(?: .*)? (?:why|kyon|kyu|kyun|kyo|क्यों|क्यूं|क्यूँ)"):
        return None
    try:
        read_days(s, now.date(), now, past=True)
        times, _, _ = read_clock(s)
    except Clarify:
        times = ()
    return "/why" + "".join(f" {clock(n)}" for n in times)


def is_saved(text, now):
    """Whether or when something was put into the calendar. The day is the answer, or the next date of the named schedule."""
    s = Sentence(text)
    if m := s.find(rf"(?:when|which day|what day|what time|for when) (?:did|have|had) (?:i|you|we) (?:{SAVED}) (?:my |the |a |an )?(?P<name>\S.*?)(?: for)?(?: \?)?$"):
        return f"/next {named(s, m)}"
    if not (s.find(rf"^(?:(?:and|so|,) )*(?:did|have|has) (?:i|you|we)(?: already| ever)? {SAVED}|^(?:is|are) .+ {SAVED}|^what .+ (?:scheduled|booked|rakh[ai]|रखा|रखी|lag[ai]|laga hua|(?:schedule|book|add|set) (?:kiya|kari|ki|is|किया|की))")) or s.find(rf"or|{FREE}|{CLASH}"):
        return None
    try:
        days = one_day(s, now) if s.find(rf"today|tomorrow|kal|parso|day after|{WEEKDAY}|{MONTH}|\d+-\S+") else ()
    except Clarify as error:
        return None, str(error)
    if m := s.find("was") if Sentence(text).find("kal|parso") else None:
        s = Sentence(text)                      # "Kal … kiya tha": the booking is past, the day may be either
        n = 1 if s.find("kal") else 2
        days = (now.date() - timedelta(days=n), now.date() + timedelta(days=n))
    if days:
        names = {now.date(): "/today", now.date() + timedelta(days=1): "/tomorrow"}
        return names.get(days[0], f"/day {days[0]}") if len(days) == 1 else which_day("/day {}", days, text, now)
    m = s.find(rf"^(?:did|have) (?:i|you|we)(?: already)? {SAVED} (?:my |the |a |an )?(?P<name>\S.*?)(?: \?)?$|^is (?:my |the )?(?P<name2>\S.*?)(?: already)? {SAVED}(?: \?)?$")
    return m and f"/next {named(s, m)}"


def named(s, match):
    """The original words of the group `name` or `name2`."""
    group = "name" if match["name"] else "name2"
    words = [n for n, at in enumerate(s.at) if match.start(group) <= at < match.end(group)]
    return s.original(words[0], words[-1])


def would_clash(text, now):
    """"If I schedule yoga tomorrow at 6 AM, will it clash?" is a question about that time. Nothing is drafted."""
    s = Sentence(text)
    if not s.find("if|suppose|^(?:would|will)") or not s.find(f"{CLASH}|busy|free|problem|issue|dikkat|दिक्कत|ok") or s.find("weather|rain"):
        return None
    try:
        days = one_day(s, now)
        times, minutes, period = read_clock(s)
        minutes = minutes or read_length(s)
    except Clarify as error:
        return None, str(error)
    if len(times) == 1:                             # else 6 AM or 6 PM: show the whole day
        return which_day(f"/free {{}} {clock(times[0])} {minutes or 0}", days, text, now)
    return which_day(f"/free {{}}{' ' + period if period else ''}", days, text, now)


def morning_message(text, now):
    """"Send me the morning message at 7": its setting, off, or what it is set to when no time is said."""
    s = Sentence(text)
    if s.find("summary") and not s.find("send") or not s.read(MORNING_MESSAGE) or s.find(r"^(?:did|does|was|why|how|if)"):
        return None
    off = s.read(OFF)
    try:
        times = read_clock(s)[0]
    except Clarify as error:
        return known(s, rf"{CHANGE}|{SENT}|\S*\d\S*") and (None, str(error)) or None
    s.read("every day|daily|every")
    if not known(s, f"{CHANGE}|{SENT}") or off and times:
        return None
    return "/settings set morning_message off" if off else f"/settings set morning_message {clock(times[0])}" if times else "/settings morning_message"


def settings(text, now):
    s = Sentence(text)
    language = s.find("|".join(LANGUAGES))
    if language and s.find("language|bhasha|भाषा|settings?|सेटिंग्स|सेटिंग|preferences|answer|reply|speak|talk|jawab|जवाब|bolo"):
        s.take(language)
        return known(s, f"{CHANGE}|answer|reply|speak|talk|jawab|जवाब|bolo|language|bhasha|भाषा|settings?|सेटिंग्स|सेटिंग|preferences") and f"/settings set language {LANGUAGES[language[0]]}"
    if (month := s.read("purnimanta|amanta")) and s.find(r"use|set|change|switch|default|always|from now on"):
        return known(s, f"{CHANGE}|months?|lunar|convention|calendar|settings?|default|names?|system") and f"/settings set lunar_convention {month[0]}"
    if s.find("default|by default|usual|normal|always|hamesha|हमेशा") and s.find(rf"{REMIND}|duration|length"):
        try:
            offsets = () if s.read(rf"(?:turn off|switch off|disable|stop|no|without) (?:the |all |my )*(?:default )?{REMIND}") else read_reminders(s)
            minutes = read_length(s) if offsets is None else None
        except Clarify as error:
            return None, str(error)
        if offsets is not None and known(s, rf"{CHANGE}|{REMIND}|default|usual|settings?|time"):
            return "/settings set reminder_offsets " + (", ".join("at start" if n == 0 else f"{n} minutes before" for n in offsets) or "none")
        if minutes and Sentence(text).find("duration|length") and known(s, rf"{CHANGE}|default|usual|duration|length|settings?|activity|activities|normal"):
            return f"/settings set default_duration {minutes}"
    if s.find("settings?|सेटिंग्स|सेटिंग|preferences|default|language|bhasha|भाषा|convention") and not s.find("change|set(?! to)|kar|कर|switch|make") and known(s, SETTING):
        return "/settings"
    return None


def one_day(s, now, *, verb=False):
    """(dates the sentence names, today when it names none). With `verb`, "Kal … thi" is yesterday and "… hai" is ahead."""
    today = now.date()
    if m := s.read(PAST_KAL):
        return (today - timedelta(days=1),)
    if verb and not s.find(FUTURE_KAL) and (m := s.find("kal|parso")):
        n, past, ahead = 1 if m[0] == "kal" else 2, s.find("was"), s.find("is|hoga|hogi|होगा|होगी|will")
        s.take(m)
        return (today - timedelta(days=n),) if past else (today + timedelta(days=n),) if ahead else (today - timedelta(days=n), today + timedelta(days=n))
    days, _ = read_days(s, today, now, past=True)
    return days or (today,)


def unanswered(text):
    """What a Panchang question asks for and the answer does not have."""
    return "I don’t have the Nakshatra yet. This is what I know about that date:\n" if Sentence(text).find("nakshatra|नक्षत्र") else ""


def only_sun(text):
    """Whether a Panchang question asks for nothing but sunrise or sunset."""
    s = Sentence(text)
    return bool(s.read(SUN)) and not s.find(rf"(?!(?:{SUN})(?!\S))(?:{PANCHANG}|{'|'.join(TITHI)}|details|moon|full)")


def which_day(command, days, text, now):
    if len(days) == 1:
        return command.format(days[0])
    names = {-2: "Two days ago", -1: "Yesterday", 0: "Today", 1: "Tomorrow", 2: "Day after tomorrow"}
    word = "Parso" if Sentence(text).find("parso") else "Kal" if Sentence(text).find("kal") else "That date"
    return None, f"{word} can mean two days. Which day do you mean?", [
        (f"{names.get((d - now.date()).days, d.strftime('%B'))}, {d.day} {d:%b}", command.format(d)) for d in days]


def panchang(text, now):
    s = Sentence(text)
    tithi = s.find("|".join(TITHI)) if s.find(rf"{ASKING}|is") and s.find(rf"today|tomorrow|kal|parso|{WEEKDAY}|{MONTH}|\d\S*") else None
    if tithi:
        s.take(tithi)                               # "Is tomorrow Ekadashi?": the Panchang of that day answers it
    if s.find(SUN):
        s.read("(?:kitne|कितने) oclock(?: at)?")
    if not (tithi or s.find(PANCHANG)) or s.find(r"every|schedule|\d{1,2}:\d\d|am|pm|oclock") or s.find(REMIND):
        return None
    s.read("in delhi|delhi (?:in|ka)?")
    while s.read(SUN):
        pass
    try:
        days = one_day(s, now, verb=True)
    except Clarify:
        return None
    return known(s, f"{PANCHANG}|{PANCHANG_FILLER}") and which_day("/panchang {}", days, text, now)


def next_named(text, now):
    """The next date of a schedule by its name: "When is my next Havan?" """
    s = Sentence(text)
    if (m := s.find(r"^(?:is|are) (?:my |the |our )?(?P<name>\S.*?) (?:still )?(?:on|happening|there|planned)(?= .*\?$)")) and not whole(rf"{AGENDA}|{FREE}|it|this|that|tithi|{'|'.join(TITHI)}").search(m["name"]):
        return f"/next {named(s, m)}"                                   # "Is the car service still on for Saturday?": its next date
    if s.find(rf"{'|'.join(TITHI)}|{FESTIVALS}|did|schedule") or s.find(rf"\d+|today|tomorrow|kal|parso|{WEEKDAY}"):
        return None
    m = s.find(r"(?:when|what time|which day|what day) (?:is|do i have) (?:my |the )?(?:next )?(?P<name>\S.*?)(?: next)?(?: \?)?|(?:my )?(?:next )?(?P<name2>\S.*?) (?:when|kitne oclock|कितने oclock|what day|(?:ka )?(?:time|samay|समय|waqt|वक्त) what) (?:is|hota is|hoga|होगा)(?: \?)?")
    if not m:
        return None
    return None if whole(rf"{AGENDA}|{FREE}|it|this|that|now").fullmatch(m["name"] or m["name2"]) else f"/next {named(s, m)}"


def clashes(text, now):
    s = Sentence(text)
    if s.find(HELD.replace("|because|due|date|dates", "")) and s.find("held|on hold|hold") and known(s, f"{HELD}|{CLASH}|on"):
        return "/held"
    s.read("this week|next week|today|tomorrow")
    return s.find(CLASH) and known(s, f"{CLASH}|{AGENDA}|week|schedules|between") and "/clashes"


def availability(text, now):
    s = Sentence(text)
    if not s.find(r"free|available|availability|khali|khaali|खाली|फ्री|gap|gaps|फुर्सत|fursat|busy") or not s.find(ASKING) or s.find("not free up"):
        return None
    try:
        days = one_day(s, now)
        s.read("find(?: me)?")
        times, minutes, period = read_clock(s)
        minutes = minutes or read_length(s)
        minutes = minutes or (s.read(r"(?:an? )?hour") and 60)
    except Clarify as error:
        return (None, str(error)) if known(s, f"{FREE}|{AGENDA}|between") else None
    if not known(s, f"{FREE}|{AGENDA}|between"):
        return None
    if times:                                       # "at 3": the hour of the day, not of the night
        start = next((n for n in times if n >= 420), times[-1])
        return which_day(f"/free {{}} {clock(start)} {minutes or 0}", days, text, now)
    return which_day(f"/free {{}}{' ' + period if period else ''}{f' for {minutes}' if minutes else ''}", days, text, now)


def agenda(text, now):
    s = Sentence(text)
    if not (s.find(rf"{ASKING}|where|read out|check") or s.find(r"(?:schedule|calendar|plan|plans|agenda|karyakram|kaaryakram|कार्यक्रम|program)$")):
        return None
    if s.find(r"^(?:what(?:'s| is)?(?: there)?(?: on)?|mera|मेरा) (?:my |the |mera |मेरा )?(?:schedule|calendar|agenda)(?: (?:kya|क्या|is|like|look like|batao|बताओ))*(?: \?)?$"):
        return "/today"
    week = s.read(r"(?:the |my )?(?:next|coming|upcoming) (?:7|seven) day|(?:this |the |my |next |is |इस )*(?:week|weekend)|upcoming|coming up|what next(?: \?)?$|next (?:appointment|meeting|event|activity)|(?:next|coming) few day")
    try:
        days = () if week else read_days(s, now.date(), now, past=True)[0]
        if read_clock(s)[0] and not s.find(rf"{ASKING}|have"):
            return None                             # "meeting on Friday at 5 PM" states one, it does not ask
    except Clarify as error:
        return (None, str(error)) if known(s, AGENDA) else None
    if not (week or days) or not known(s, AGENDA) or not (week or s.find(rf"{AGENDA}|what|on|have|look|looks|where|everything")):
        return None
    if week:
        return "/upcoming"
    names = {now.date(): "/today", now.date() + timedelta(days=1): "/tomorrow"}
    return names.get(days[0]) or f"/day {days[0]}" if len(days) == 1 else which_day("/day {}", days, text, now)


def rules(text, now):
    s = Sentence(text)
    return s.find(r"rules?|schedules|recurring|routines?|reminder") and s.find(ASKING) and known(s, RULES) and "/rules"
