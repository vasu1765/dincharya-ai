"""Bounded daily read intents and their deterministic presentation."""
from datetime import datetime, time, timedelta
import json
import re

from dincharya import telegram_ui as ui
from dincharya.feedback_intent import IST

READ_COMMANDS = {
    "agenda_today": "/today", "agenda_tomorrow": "/tomorrow",
    "agenda_upcoming": "/upcoming", "rules": "/rules", "help": "/help",
    "status": "/status", "gregorian_date": "/date",
}
# Intent-bearing phrases are matched in full. Other paraphrases go through the
# configured provider, so a scheduling request cannot become a read by substring.
ALIASES = {
    "/today": (
        "what is my schedule today", "what do i have planned for today",
        "are there any appointments scheduled for today", "what is scheduled for today", "what is on today",
        "आज मेरी दिनचर्या क्या है", "aaj mera schedule kya hai",
    ),
    "/yesterday": ("what did i have yesterday", "what was on yesterday", "what was scheduled yesterday",
                   "what was my schedule yesterday", "which reminders did i get yesterday",
                   "kal kya tha", "कल क्या था", "कल कौन से रिमाइंडर आए"),
    "/tomorrow": ("what is scheduled for tomorrow", "what is my schedule tomorrow", "what is on tomorrow"),
    "/upcoming": ("what are my upcoming appointments", "what have i planned for the next seven days", "/week", "what is my schedule this week",
                  "what is on this week", "this week", "week"),
    "/rules": ("what recurring activities have i scheduled", "show my active rules"),
    "/help": ("what can you do", "how do i use dincharya", "help"),
    "/status": ("what is the reminder status", "show reminder status"),
    "/date": ("what is the date today", "what is today's date", "what is today's gregorian date"),
    "/panchang": ("what is the tithi today", "tell me today's panchang", "what is today's tithi",
                   "आज की तिथि क्या है", "aaj ki tithi kya hai"),
}
EXAMPLES = """Schedule in IST. You see a preview before anything is saved.

/yesterday · /today · /tomorrow · /week · /upcoming · /rules · /panchang · /status · /date · /settings · /help
Or ask “What’s my schedule today?” or “What’s the tithi today?”

Once: Schedule Dentist tomorrow at 5 PM; 1 hour before
Daily: Schedule Walk every day at 6:30 AM; none
Weekly: Schedule Study every Friday at 4:30 PM; 15 minutes before
Yearly: Schedule Anniversary every year on 07-15 at 7 AM; at start
Multiple: Schedule Visit tomorrow at 4 PM; 1 day before, 1 hour before
With a length: Schedule Yoga every Monday at 7 PM for 45 minutes
Lunar: Schedule Puja every Shukla Ekadashi at 6 AM

If something is missing, I ask and offer buttons. You can also type the answer.
Change or stop: open /rules, or say Cancel Yoga, Pause Yoga or Modify Yoga.
Find one: /rules yoga · /rules weekly · /rules paused
हिंदी में मदद · /help हिंदी · Hinglish /help hinglish
Explained: /settings help · /help lunar · /details before a Panchang question
/abort drops an unfinished request. /observance upcoming lists checked festivals. For one: /observance diwali 2027.
Lunar dates: /tithi ekadashi, or “When is the next Ekadashi?”
Beside a festival: Remind me 2 days before Diwali at 9 AM
I can’t repeat festivals every year, or read photos and voice messages."""
HINDI_HELP = """पहले समय और काम की जाँच करें। पुष्टि करने पर ही रिमाइंडर बनेगा।
उदाहरण के लिए यह संदेश भेजें
सोमवार से रोज़ सुबह 6 बजे योग

आज की सूची /today · आने वाले कल की /tomorrow · बीते कल की /yesterday · इस हफ़्ते /week
समय बदलने या रोकने के लिए /rules खोलें।
अधूरा अनुरोध छोड़ने के लिए /abort भेजें।
पंचांग /panchang · त्योहार /observance upcoming · तारीख /date
सभी कमांड अंग्रेज़ी में देखने के लिए /help en भेजें।"""


HINGLISH_HELP = """Reminder save karne se pehle din, samay aur kaam check karein.
Misal ke liye bhejein
mujhe yoga har din 6 am

Aaj ki list /today · Aane wale kal ki /tomorrow · Beete kal ki /yesterday · Is hafte /week
Samay badalne ya reminder rokne ke liye /rules kholein.
Adhoori request chhodne ke liye /abort bhejein.
Panchang /panchang · Tyohar /observance upcoming · Tarikh /date
Saare commands English mein dekhne ke liye /help en bhejein."""


# One line for each feature that is on, as in the English help. Cards and steps only where they are installed.
HELP_MORE = {
    "hi": {"study": "पढ़ाई: /learn · /topics · /plan · /done · /quiz · /review · /progress · /settings study",
           "cards": "अपने सवालों के कार्ड: /card विषय | सवाल | जवाब · अभ्यास के लिए /recall विषय",
           "arogya": "रूटीन: योग हफ़्ते में 5 बार ट्रैक करो · योग किया 40 मिनट · इस हफ़्ते की गिनती /arogya",
           "steps": "रूटीन के चरण: देखने के लिए /steps योग · सहेजने के लिए /steps योग | पहला चरण | अगला चरण",
           "chintan": "रोज़ का चिंतन सवाल: /chintan · जवाब Telegram के बाहर लिखें।",
           "vittiya": "बिल: /bills · Paid electricity bill 1240"},
    "hinglish": {"study": "Padhai: /learn · /topics · /plan · /done · /quiz · /review · /progress · /settings study",
                 "cards": "Apne sawalon ke card: /card Topic | Sawal | Jawab · Abhyas ke liye /recall Topic",
                 "arogya": "Routine: Yoga hafte mein 5 baar track karo · Yoga kiya 40 minute · Is hafte ki ginti /arogya",
                 "steps": "Routine ke steps: dekhne ke liye /steps Yoga · save karne ke liye /steps Yoga | Pehla step | Agla step",
                 "chintan": "Roz ka chintan sawal: /chintan · Jawab Telegram ke bahar likhein.",
                 "vittiya": "Bill: /bills · Paid electricity bill 1240"}}


LUNAR_HELP = """Lunar words, in short

Tithi: a lunar day. There are 30 in a lunar month, and the one at sunrise names the day.
Paksha: half of the lunar month. Shukla is the waxing half, up to Purnima. Krishna is the waning half, up to Amavasya.
Ekadashi: the 11th Tithi of each Paksha. The day of a fast can differ by tradition. Use /tithi ekadashi for Delhi sunrise dates.
Purnimanta and Amanta: two ways to name months. Purnimanta months end at Purnima, Amanta months at Amavasya. Shukla dates have the same month name in both. Krishna dates differ by one month.
Adhika: an extra lunar month, added about every third year. An ordinary month is any other month.

Example: Schedule Puja every Shukla Ekadashi at 6 AM
Set your usual choice once: /settings lunar_convention"""

HELD_HELP = """When two dates overlap, the later one can be put on hold: it is kept, but it sends no reminder.
/held asks about each clash. Keep it, and that date goes ahead with its reminders. Leave it out, and only that date is dropped.
Every other date of the schedule stays as it is."""


AGENDA_ROWS = 15        # the calendar returns one more than this for a day when there are others
LUNAR_QUESTION = (r"(?:what (?:is|are|does)|explain|meaning of)(?: an?| the)? (?:tithi|paksha|shukla|krishna|purnimanta|amanta|adhika|ekadashi|एकादशी|"
                  r"shukla paksha|krishna paksha|purnimanta and amanta|amanta and purnimanta|adhika month)(?: mean)?|"
                  r"(?:ekadashi|एकादशी) (?:ka matlab |का मतलब |का अर्थ )?(?:kya (?:hoti )?hai|क्या (?:होती )?है)")


def host_facts(path):
    """What the host script wrote before the last start of the bot (docs/engineering/M5-HEALTH.md): `maintenance`, the last restore
    `check` and the last one that `passed`, and `copy` with `at` and `passed` when the owner set it up. `approval_end` is only in the file for
    the app's service; the bot has it from the approval itself. Raises when something is wrong."""
    facts = json.loads(path.read_bytes())
    copy = facts.get("copy")
    return dict(maintenance=facts["maintenance"], check=facts["check"], passed=facts["passed"], approval_end=facts.get("approval_end"),
                copy=dict(at=copy["at"], passed=copy["passed"]) if copy else None)


def health_lines(path, approval_end, now):
    """The operation facts in /status. Whatever is wrong with the file of the host script, only these lines say so."""
    def moment(value):
        at = datetime.fromtimestamp(value, IST)
        return f"{ui.day(at)}, {ui.clock(at)}"

    try:
        facts = host_facts(path)
        checked, passed = facts["check"], facts["passed"]
        lines = [f"Last backup and maintenance: {moment(facts['maintenance'])}",
                 "Weekly restore check: " + ("not yet" if checked is None else f"passed {moment(checked)}" if checked == passed else
                                             f"FAILED {moment(checked)}. Last passed: {moment(passed) if passed else 'never'}. "
                                             "It is repeated every night.")]
        if copy := facts["copy"]:
            made = copy["passed"]
            lines.append("Backup copy outside the laptop: " + (f"made {moment(made)}" if copy["at"] == made else
                         f"FAILED {moment(copy['at'])}. Last made: {moment(made) if made else 'never'}. The next one is tried tomorrow."))
    except Exception:
        lines = ["Last backup, maintenance and restore check: not known"]
    soon = approval_end - now.timestamp() < 5 * 86400
    return "\n".join([*lines, f"Approval ends: {moment(approval_end)}" + (". Run renew on the laptop before then, or the bot stops." if soon else "")])


def read_command(text):
    normalized = " ".join(text.casefold().replace("’", "'").strip().rstrip("?.!।").split())
    if normalized.startswith("what's "):
        normalized = "what is " + normalized[len("what's "):]
    if re.fullmatch(LUNAR_QUESTION, normalized):
        return "/help lunar"
    return next((command for command, phrases in ALIASES.items() if normalized in phrases), None)


def reminder_text(offsets):
    return ui.reminders(offsets)


def yesterday(rows, now):
    """One line per retained appointment, one status per reminder in due order."""
    day = now.astimezone(IST).date() - timedelta(days=1)
    lines = [f"Yesterday · {ui.day(day)} (IST)", "Scheduled times · reminder results in due order"]
    for title, starts, statuses in rows[:AGENDA_ROWS]:
        marks = ", ".join(statuses) or "no reminders recorded"
        lines.append(f"{ui.clock(starts.astimezone(IST))} · {title} · {marks}")
    if not rows:
        lines.append("No retained appointments for that day.")
    if len(rows) > AGENDA_ROWS:
        lines.append("More appointments exist.")
    if rows:
        lines.append("Sent means Telegram confirmed the message. Unconfirmed means delivery is unknown.")
    return ui.fit("\n".join(lines))


def agenda(rows, now, command, more=None, day=None):
    """Appointments by day: a time, a length when one was given, and the title. IST throughout. `day` is for "/day"."""
    first = day or now.astimezone(IST).date() + timedelta(days=command == "/tomorrow")
    week = command == "/upcoming"
    last = first + timedelta(days=6 if week else 0)
    lines = [f"Next 7 days: {ui.day(first, year=False)} to {ui.day(last)} (IST)" if week else
             (f"{ui.day(first)} (IST)" if day else f"{command[1:].title()}, {ui.day(first)} (IST)")]
    shown = first if not week else None
    if more is None:
        rows, more = rows[:AGENDA_ROWS], len(rows) > AGENDA_ROWS
    for title, starts, *timing in rows:
        starts = starts.astimezone(IST)
        if starts.date() != shown:
            shown = starts.date()
            lines += [""] * week + [ui.day(shown, year=False)]
        ends, duration = timing if timing else (None, None)
        state = " (over)" if (ends or starts) <= now else " (now)" if starts <= now else ""
        slot = ui.clock(starts)
        if ends is not None and duration:
            slot += f" to {ui.ending(starts, duration)}"
        lines.append(f"{slot} · {title}{state}")
    if more:
        lines.append("More appointments exist.")
    if not rows:
        lines.append("No appointments.")
    return ui.fit("\n".join(lines))


WINDOWS = {"morning": (6, 12), "afternoon": (12, 17), "evening": (17, 21), "night": (21, 24), "tonight": (21, 24), "": (6, 22)}


def availability(rows, day, now, period="", minutes=0, start=None):
    """What is free on `day`: in a part of the day, or for `minutes` from the clock `start`."""
    midnight = datetime.combine(day, time(), IST)
    first, last = (midnight + timedelta(hours=n) for n in WINDOWS[period])
    if start is not None:
        first = datetime.combine(day, start, IST)
        last = first + timedelta(minutes=minutes)
    items = [(begins.astimezone(IST), (ends or begins).astimezone(IST), title) for title, begins, ends, *_ in rows]
    moment = timedelta(minutes=1)                               # what has no length counts for its first minute
    busy = [item for item in items if item[0] < max(last, first + moment) and max(item[1], item[0] + moment) > first]
    head = f"{ui.day(day)} (IST)"
    shown = [f"{ui.clock(b)}{f' to {ui.clock(e)}' if e > b else ''} · {title}" for b, e, title in busy]
    if start is not None:
        when = ui.clock(first) + (f" to {ui.clock(last)}" if minutes else "")
        return "\n".join([head, f"You are busy at {when}:" if busy else f"You are free at {when}. Nothing is scheduled.", *shown])
    gaps, at = [], max(first, now.astimezone(IST).replace(second=0, microsecond=0))
    for begins, ends, _ in sorted(busy):
        gaps.append((at, begins))
        at = max(at, ends)
    gaps = [f"{ui.clock(a)} to {ui.clock(b)}" for a, b in [*gaps, (at, last)] if (b - a) >= timedelta(minutes=minutes or 1)]
    need = f" for {ui.length(minutes)}" if minutes else ""
    lines = [head, f"Free{need}: {', '.join(gaps)}" if gaps else f"Nothing is free{need} between {ui.clock(first)} and {ui.clock(last)}.", *(["Busy:"] + shown if shown else [])]
    if any(e == b for b, e, _ in busy):
        lines.append("An entry with one time has no length, so I count only its start.")
    return ui.fit("\n".join(lines))


def overlapping(rows):
    """Pairs of appointments that run at the same time."""
    items = sorted((b.astimezone(IST), (e or b).astimezone(IST), title) for title, b, e, *_ in rows)
    return [(a, b) for n, a in enumerate(items) for b in items[n + 1:] if b[0] < a[1] or b[0] == a[0]]
