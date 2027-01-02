"""One sentence as plain words: spelling, digits, quotes, negation and the words that are still unread.

English, Hindi and Hinglish spellings of a word share one plain form ("subah" and "सुबह" are "morning"), so a reader needs one
pattern for three languages. A quoted title is one word that no pattern matches. Titles are cut from the original text."""
from functools import wraps
import re
import sys
import unicodedata

from dincharya.lunar_intent import DIGITS, JOINERS, Clarify

UNREADABLE = "I could not read that message, so nothing was changed. Please say it in other words, for example: Schedule Dentist tomorrow at 5 PM"


class Unreadable(Exception):
    """An unexpected error while reading a sentence. The owner gets UNREADABLE, and the bot goes on."""


def guarded(read):
    """For functions that only read words: an unexpected exception becomes Unreadable and one log line with its type, never the text."""
    @wraps(read)
    def reader(*args, **kwargs):
        try:
            return read(*args, **kwargs)
        except (Clarify, Unreadable):
            raise
        except Exception as error:
            if type(error).__module__.startswith("psycopg"):
                raise                                       # the calendar did not answer: not a matter of words
            print(f"operation=read_sentence exception={type(error).__name__}", file=sys.stderr, flush=True)
            raise Unreadable from error
    return reader


# plain form: other spellings. One word each; readers put phrases together.
SPELLINGS = {
    "monday": "somvar somwar somvaar somwaar sombar सोमवार", "tuesday": "mangalvar mangalwar mangalvaar mangalwaar मंगलवार",
    "wednesday": "budhvar budhwar budhvaar budhwaar बुधवार",
    "thursday": "guruvar guruwar guruvaar guruwaar brihaspativar brihaspativaar veervar गुरुवार बृहस्पतिवार वीरवार",
    "friday": "shukravar shukrawar shukravaar shukrawaar शुक्रवार", "saturday": "shanivar shaniwar shanivaar shaniwaar शनिवार",
    "sunday": "ravivar raviwar ravivaar raviwaar itvar itwar itvaar itwaar रविवार इतवार",
    "morning": "subah subha subh subeh savere mornings सुबह सवेरे प्रातः", "afternoon": "dopahar dopehar dopeher dophar दोपहर",
    "evening": "shaam sham evenings शाम", "night": "raat रात", "oclock": "baje bje bajey o'clock बजे", "am": "a.m", "pm": "p.m",
    "today": "aaj आज", "tomorrow": "tmrw tmr tomorow tommorow tommorrow tomorrows", "kal": "kl कल", "parso": "parson parsoon परसों परसो",
    "every": "har each हर प्रति", "daily": "roz rozana rojana roj everyday रोज रोज़ रोजाना रोज़ाना प्रतिदिन", "next": "agle agla agli अगले अगला अगली",
    "minute": "minutes min mins minat मिनट", "hour": "hours hr hrs ghanta ghante ghanton घंटा घंटे घंटों घण्टा घण्टे",
    "day": "days din दिन", "week": "weeks hafta hafte haftey हफ्ता हफ्ते हफ़्ते सप्ताह", "month": "months mahina mahine महीना महीने माह",
    "year": "years saal साल वर्ष", "date": "tareekh tarikh taareekh तारीख तारीख़", "before": "pehle pahle pehley pahley पहले",
    "later": "baad बाद", "with": "saath sath साथ", "yaad": "याद", "dila": "dilao dilana dilaana dilaiye dilaiyega dilayen dilaen दिला दिलाओ दिलाना दिलाएँ दिलाएं दिलाइए दिलाइएगा",
    "remind": "reminds reminding", "reminder": "reminders रिमाइंडर", "without": "bina बिना",
    "schedule": "shedule schedul scheduel sechdule शेड्यूल", "and": "aur और एवं तथा", "or": "ya या", "also": "bhi भी",
    "me": "mujhe mujhko मुझे", "my": "mera meri mere मेरा मेरी मेरे", "not": (
        "don't dont doesn't didn't won't wouldn't shouldn't wasn't aren't haven't hasn't cannot can't cant isn't never nahi nahin nhi मत नहीं नही न ना"),
    "yes": "haan han ji haa yeah yep हाँ हां जी", "kar": "kr", "ok": "okay theek thik ठीक", "confirm": "confirmed confirming confirmation pakka पक्का पुष्टि", "approve": "approved मंजूर मंज़ूर",
    "please": "pls plz plzz kripya kripaya",
    "if": "agar yadi अगर यदि", "maybe": "perhaps shayad शायद", "where": "kahan kahaan कहाँ कहां", "what": "kya kaun kaunsa kaunsi क्या कौन", "when": "kab कब", "default": "डिफ़ॉल्ट डिफॉल्ट", "length": "avadhi अवधि", "how": "kaise कैसे",
    "saade": "sadhe sade saadhe साढ़े साढे", "sava": "savaa sawa sawaa सवा", "paune": "pone pauney पौने", "dedh": "derh dedhh डेढ़ डेढ", "dhai": "dhaai adhai ढाई अढ़ाई",
    "ko": "को", "ka": "ki ke का की के", "at": "pe par पर", "in": "mein में", "from": "se से", "until": "tak till तक", "is": "h hai hain है हैं",
    "january": "jan janvari janwari जनवरी", "february": "feb farvari farwari फरवरी फ़रवरी", "march": "mar मार्च", "april": "apr aprail अप्रैल", "may": "मई",
    "june": "jun joon जून", "july": "jul julai जुलाई", "august": "aug agast अगस्त", "september": "sep sept sitambar सितंबर सितम्बर",
    "october": "oct aktubar अक्टूबर अक्तूबर", "november": "nov navambar नवंबर नवम्बर", "december": "dec disambar दिसंबर दिसम्बर",
    "appointment": "अपॉइंटमेंट अपॉइन्टमेंट अपाइंटमेंट", "sunrise": "suryoday suryodaya suryodya सूर्योदय", "sunset": "suryast suryasta सूर्यास्त",
    "first": "pehla pehli pahla pahli पहला पहली", "last": "aakhri aakhiri akhri आखिरी आख़िरी अंतिम", "tonight": "tonite", "was": "tha thi था थी थे",
}
PLAIN = {unicodedata.normalize("NFC", word): name for name, words in SPELLINGS.items() for word in words.split()}
LETTER = r"(?:[^\W\d_]|[\u0900-\u0963\u0970-\u097f])"
TOKEN = re.compile(rf"\"[^\"\n]*\"|“[^”\n]*”|(?<!\S)['‘][^'‘’\n]+ [^'‘’\n]+['’](?!\w)|\d+(?:st|nd|rd|th)(?!\w)|\d+(?:[:/.\-]\d+)*|{LETTER}(?:{LETTER}|[\d\u200c\u200d])*(?:['’\-.]{LETTER}+)*|[^\w\s]", re.I)
DAY_NAMES = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
QUOTE = "“title”"
USED = "•"


def plain_word(word):
    if word[0] in "\"“" and len(word) > 1 or word[0] in "'‘" and " " in word:
        return QUOTE
    word = JOINERS.sub("", word).casefold().replace("’", "'")
    base = word.removesuffix("'s")
    return PLAIN.get(word) or PLAIN.get(base) or base


class Sentence:
    """`plain` is the sentence in plain words, one for each word of `text`. `free` is `plain` with the words already read blanked out."""

    def __init__(self, text):
        self.text = unicodedata.normalize("NFC", text).translate(DIGITS).strip()
        self.words = [m for m in TOKEN.finditer(self.text) if m[0] not in "।॥\u200c\u200d"]
        plain = [plain_word(m[0]) for m in self.words]
        self.at, position = [], 0
        for word in plain:
            self.at.append(position)
            position += len(word) + 1
        self.plain = self.free = " ".join(plain)

    def find(self, pattern):
        """The first match among the unread words. Patterns are written in plain words."""
        return whole(pattern).search(self.free)

    def every(self, pattern):
        return list(whole(pattern).finditer(self.free))

    def take(self, match, group=0):
        """Mark the words of `match` as read."""
        self.mark(*match.span(group))
        return match

    def read(self, pattern):
        """Find and mark in one step."""
        match = self.find(pattern)
        return match and self.take(match)

    def mark(self, first, last):
        """Mark the words between two positions of `plain` as read."""
        self.free = self.free[:first] + re.sub(r"\S", USED, self.free[first:last]) + self.free[last:]

    def rest(self):
        """The unread words as (first, last) positions of runs that belong together."""
        runs = []
        for n, at in enumerate(self.at):
            if self.free[at] == USED:
                continue
            if runs and runs[-1][1] == n - 1:
                runs[-1][1] = n
            else:
                runs.append([n, n])
        return runs

    def word(self, n):
        """Word `n` in its plain form."""
        return self.plain[self.at[n]:].split(" ", 1)[0]

    def original(self, first, last):
        return self.text[self.words[first].start():self.words[last].end()]


_compiled = {}


def whole(pattern):
    """`pattern` compiled so that it starts and ends at a word."""
    if pattern not in _compiled:
        _compiled[pattern] = re.compile(unicodedata.normalize("NFC", rf"(?<!\S)(?:{pattern})(?!\S)"))
    return _compiled[pattern]


# -- what a sentence is not --------------------------------------------------------------------------------------------
# "mat" and "na" say no only before a verb or at the end: "schedule mat karo", but "buy a yoga mat tomorrow".
VERB = r"(?:kar|kr|rakh|lag|dila|bhool|hat|ja|do|de|dij|ban|da[al]|bhej|set|schedule|book|add|create|likh|jod|bula|le|badal|cancel|remind|yaad|uth|jag|jaga|bol|pada|padh|khol|bhul|mila|(?<!yoga mat )\w{2,}(?:na|naa|iye|iyega|ना|ओ|इए|इएगा)(?!\S))"
NOT = rf"(?:not|(?:mat|na)(?= {VERB})|(?<=karo )(?:mat|na))"
REMIND = r"(?:remind(?: me)?|yaad(?: dila)?|reminder|(?:alert|notify)(?: me)?|(?:bata|बता) (?:dena|do|देना|दो))"
NO_REMINDER = (rf"(?:(?:and|but|,|;) )*(?:(?:do )?not {REMIND}|(?:no|without)(?: an?| any)? reminder|yaad (?:not|mat|na) dila|reminder {NOT})"
               r"(?: (?:karo|karna|kar|do|dena|lagao|chahiye|is))*")
REMEMBER = (r"(?:(?:not|mat|na) (?:bhool|bhul|भूल)(?:na|ना)?(?: (?:jana|jaana|जाना))?|(?:bhool|bhul|भूल) (?:not|mat|na) (?:jana|jaana|जाना)|not (?:let me )?forget(?: to)?)")
SAID = r"(?:said|says|wrote|writes|told|tells|reads|bola|boli|bole|kaha|likha|likhi|kehta|kehti|बोला|बोली|बोले|कहा|लिखा|लिखी|कहता|कहती)"
COMMANDED = re.compile(r"schedule|book|create|add|cancel|delete|remind|yaad|rakh|lagao|रख|लगा|रद्द|याद", re.I)


def whole_quote(sentence):
    return bool(re.fullmatch(r"""\s*(?:"[^"]*"|“[^”]*”|'[^']*'|‘[^’]*’)\s*[.!?]*\s*""", sentence.text))


def reported(sentence):
    """Somebody else's words: he said "…", my friend wrote: …, "book a hall" was the message."""
    if whole_quote(sentence) or sentence.find(rf"{SAID}(?: \S+){{0,3}}(?: [:,])* {QUOTE}|{SAID}(?: \S+){{0,3}} :|{SAID} (?:that|ki|ka|कि)|"
                                              rf"{QUOTE}(?: .*)? {SAID}"):
        return True
    quoted = [m[0] for m in sentence.words if m[0][0] in "\"“" and len(m[0]) > 1]
    return any(COMMANDED.search(q) for q in quoted) and not re.search(r"\d", sentence.free) and not COMMANDED.search(sentence.free)


def negated(sentence):
    """A no that is not about the reminders, a name ("No Spend Day") or part of the activity ("remind me not to …")."""
    free = sentence.free
    if not re.match(r"(?:please )?(?:do )?not ", free):         # "don't remind me about …" refuses the whole request
        free = whole(NO_REMINDER).sub(" ", free)
    free = whole(rf"(?:do )?{REMEMBER}|remind me not to|but not(?= (?:on )?(?:{'|'.join(DAY_NAMES)}))").sub(" ", free)
    return bool(whole(NOT).search(free) or whole("no|nothing").search(free) and not re.search(r"\bNo [A-Z][a-z]", sentence.text))


# A thought, a wish or a plain fact, in three languages.
HEDGES = (r"in case|provided|assuming|as long as|so long as|hopefully|ideally|probably|possibly|might|(?:i|we) (?:may|could)|too busy|for example|just (?:checking|testing|asking)|"
          r"considering|contemplating|wondering|would be (?:nice|great|lovely)|(?:my |me )?(?:khayal|khyal|ख़याल|खयाल|ख्याल|ख़्याल) from|me (?:lagta|लगता) is|"
          r"(?:would|should|could)(?:'ve| have) (?!(?:breakfast|bread)(?!\S))(?:\w+ed|\w+en|gone|been|done|had|met|got|made|left|taken|come|kept|bought|paid|sent|slept|told|said|read|run)|there (?:may|could)|"
          r"wrong (?:chat|person|window|number)|(?:soch|सोच) (?:rahe|raha|rahi|रहे|रहा|रही)|(?:ho|हो) (?:sakti|sakta|sakte|सकती|सकता|सकते)|mushkil|मुश्किल|"
          r"(?:chhod|chod|chhor|छोड़) (?:do|dena|diya|दो|देना|दिया)|(?:rahega|rahegi|rahenge|रहेगा|रहेगी|रहेंगे)(?= \W|$)")
MAKE = r"(?:schedule|book|create|add|set up|remind me)"


def introduced(sentence):
    """A command that something else comes before: "Once the parcel arrives, schedule …", "Ravi: schedule …", "You could schedule …"."""
    s, free = sentence, sentence.free
    if re.match(r"(?:please )?(?:forget|ignore|avoid)(?!\S)(?! (?:it|that|this)(?!\S))", free):
        return True
    if whole(rf"(?:will|could|should|would|must|may|can|to) {MAKE}(?! (?:karo|kar|it|this|that)(?!\S))").search(free) and not re.match(
            r"(?:(?:please|hey|hi|hello|ok|yes|so|also|and|,) )*(?:(?:can|could|will|would) you|i|we|remind|not|let|help)(?!\S)", free):
        return True
    if re.match(rf"(?:please )?{MAKE}(?!\S)", free):
        return False                                # "Schedule yoga …, remind me 10 minutes before"
    m = whole(rf"(?P<lead>.+?) [,:] (?:please |so |then )*(?!remind me (?:\S+ ){{1,6}}before(?!\S)){MAKE}(?= (?!(?:it|this|that|karo|kar|do)(?!\S))\S)").match(free)
    return bool(m) and not whole(rf"(?:(?:please|hey|hi|hello|dear|ok|yes|yeah|no|so|also|and|thanks|great|good|morning|evening|actually|sorry|for|on|at|starting|beginning|from|\S*\d\S*|"
                                 rf"today|tomorrow|kal|parso|am|pm|oclock|noon|next|this|every|{'|'.join(DAY_NAMES)}|{USED}+|,) ?)+(?:\S+)?").fullmatch(m["lead"])


def uncertain(sentence):
    """A condition or a thought instead of a request."""
    return bool(introduced(sentence)) or doubtful(sentence)


def doubtful(sentence):
    return bool(sentence.find(rf"if|unless|{HEDGES}|maybe|suppose|supposing|hypothetically|imagine|thinking (?:of|about)|soch (?:raha|rahi)|सोच (?:रहा|रही)"))
