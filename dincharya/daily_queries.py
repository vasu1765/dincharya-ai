"""Bounded daily read intents and their deterministic presentation."""
from datetime import timedelta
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

/today · /tomorrow · /week · /upcoming · /rules · /panchang · /status · /date · /settings · /help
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
Explained: /settings help · /help lunar · /details before a Panchang question
/abort drops an unfinished request. /observance janmashtami 2026 shows checked festival dates.
I can’t schedule festivals or read photos and voice messages."""
LUNAR_HELP = """Lunar words, in short

Tithi: a lunar day. There are 30 in a lunar month, and the one at sunrise names the day.
Paksha: half of the lunar month. Shukla is the waxing half, up to Purnima. Krishna is the waning half, up to Amavasya.
Purnimanta and Amanta: two ways to name months. Purnimanta months end at Purnima, Amanta months at Amavasya. Shukla dates have the same month name in both. Krishna dates differ by one month.
Adhika: an extra lunar month, added about every third year. An ordinary month is any other month.

Example: Schedule Puja every Shukla Ekadashi at 6 AM
Set your usual choice once: /settings lunar_convention"""


AGENDA_ROWS = 15        # the calendar returns one more than this for a day when there are others
LUNAR_QUESTION = (r"(?:what (?:is|are|does)|explain|meaning of)(?: an?| the)? (?:tithi|paksha|shukla|krishna|purnimanta|amanta|adhika|"
                  r"shukla paksha|krishna paksha|purnimanta and amanta|amanta and purnimanta|adhika month)(?: mean)?")


def read_command(text):
    normalized = " ".join(text.casefold().replace("’", "'").strip().rstrip("?.!।").split())
    if normalized.startswith("what's "):
        normalized = "what is " + normalized[len("what's "):]
    if re.fullmatch(LUNAR_QUESTION, normalized):
        return "/help lunar"
    return next((command for command, phrases in ALIASES.items() if normalized in phrases), None)


def reminder_text(offsets):
    return ui.reminders(offsets)


def agenda(rows, now, command, more=None):
    """Appointments by day: a time, a length when one was given, and the title. IST throughout."""
    first = now.astimezone(IST).date() + timedelta(days=command == "/tomorrow")
    week = command == "/upcoming"
    last = first + timedelta(days=6 if week else 0)
    lines = [f"Next 7 days: {ui.day(first, year=False)} to {ui.day(last)} (IST)" if week else
             f"{command[1:].title()}, {ui.day(first)} (IST)"]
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
