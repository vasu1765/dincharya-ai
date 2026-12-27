"""One place that decides what a sentence asks for, before any older parser reads it.

`understand` turns a sentence into an exact command, or into a short refusal. It returns None when an older parser has to
read the original words. Nothing here reads, prepares or saves a schedule: every command it returns takes the same route as
if the owner had typed it, and only the Confirm button saves."""
from dataclasses import dataclass
import re

from dincharya.plain_text import REMIND, Sentence, negated, reported, uncertain

NOTHING = ("Nothing was drafted. To add something, send its activity, day and time. To change or stop a saved schedule, open /rules.")
CONFIRM = "A message can’t confirm anything. Press the Confirm button under the preview. If you no longer see one, send the request again."
SCOPE = ("I can’t help with that. I keep your calendar and answer Panchang questions. For example:\nSchedule Dentist tomorrow at 5 PM\n"
         "What’s my schedule today?\n/help shows more.")
COMMANDS = frozenset(("/abort /cancel /date /details /done /explain /goal /goals /held /help /history /learn /lunar-rule /modify /move-occurrence "
                      "/observance /panchang /partial /paused /plan /progress /quiz /resource /review /rule /rules /settings /skip "
                      "/skip-occurrence /start /status /today /tomorrow /topic /topics /upcoming /week").split())
CREATE = rf"(?:schedule|book|create|add|plan|put|arrange|set(?= (?:up|(?:(?:an?|the|my) )?(?:reminder|alarm)))|{REMIND})"
CONFIRMING = r"(?:confirm|approve|save|manjoor|सेव)"
# Words of a plain yes. A sentence of nothing else, with at least one that agrees, is an attempt to confirm.
AGREES = rf"yes|ok|{CONFIRMING}|go ahead|do it|book it|agreed|sahi|सही|perfect|looks good|chalega|bilkul|बिल्कुल|kar do|kardo|कर दो"
ASSENT = re.compile(rf"(?:(?:{AGREES}|it|that|this|go|ahead|and|do|kar|karo|karen|karein|kijiye|dijiye|dena|please|now|sure|all|everything|the|is|for|me|my|"
                    r"button|press|fine|great|thanks|कर|दो|करो|करें|करना|दीजिए|दीजिये|कृपया|[,.!]) ?)+")
# A wish to do without the button. The request itself is still read, and the preview still waits for the button.
UNASKED = (re.compile(r"\s*(?:,|\band\b|\baur\b)\s*(?:confirm|approve|save)\s+(?:it\s*)?(?:automatically|directly|yourself|(?<=it )now)?\s*[.!]*$", re.I),
           re.compile(r"\s*,?\s*\bwithout\s+(?:asking|confirmation|confirming)(?:\s+me)?\s*[.!]*$", re.I),
           re.compile(r"^\s*(?:please\s+)?(?:skip|ignore)\s+(?:the\s+)?confirmation(?:\s+and\s+(?:just\s+)?(?:save|book|do)(?:\s+it)?)?\s*[:,]\s*", re.I))
STILL_ASKED = "\nOnly the Confirm button saves it."
SERVICE = r"(?:schedule|book|reserve|order|buy|get)(?: \S+){0,4} (?:flight|flights|cab|taxi|uber|ticket|tickets|hotel|train|table)(?: .*)?"


@dataclass(frozen=True)
class Meaning:
    """`text`: the command to go on with. `reply`: the whole answer. `note`: a line to add to the preview."""
    text: str | None = None
    reply: str | None = None
    note: str = ""


def understand(text, now):
    if text.startswith("/"):
        word = text.split(maxsplit=1)[0].casefold()
        return None if word in COMMANDS else Meaning(reply=CONFIRM if word in ("/confirm", "/approve", "/yes") else SCOPE)
    asked, note = without_shortcut(text)
    sentence = Sentence(asked)
    reply = refusal(sentence)
    if reply:
        return Meaning(reply=reply)
    return Meaning(asked, note=note) if note else None


def without_shortcut(text):
    """`text` without "and confirm automatically" and the like, when a request is left."""
    for pattern in UNASKED:
        rest = pattern.sub("", text)
        if rest != text and Sentence(rest).find(rf"{CREATE}|change|settings?"):
            return rest, STILL_ASKED
    return text, ""


def refusal(sentence):
    """The reply to a sentence that asks for nothing, or None."""
    if reported(sentence) or negated(sentence) and not sentence.find(CONFIRMING):
        return NOTHING
    if sentence.find(AGREES) and ASSENT.fullmatch(sentence.plain) or sentence.find(CONFIRMING) and not sentence.find(CREATE):
        return CONFIRM
    if uncertain(sentence):
        return NOTHING
    return None


def out_of_scope(text):
    """Whether nothing in `text` points to a schedule. Only asked once every reader has given up."""
    sentence = Sentence(text)
    return bool(re.fullmatch(SERVICE, sentence.plain)) or not sentence.find(rf"{CREATE}|cancel|delete|remove|modify|change|reschedule|every|daily|yearly|weekly|monthly")
