"""Bounded daily read intents and their deterministic presentation."""
from datetime import timedelta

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
        "are there any appointments scheduled for today", "what is scheduled for today",
        "आज मेरी दिनचर्या क्या है", "aaj mera schedule kya hai",
    ),
    "/tomorrow": ("what is scheduled for tomorrow", "what is my schedule tomorrow"),
    "/upcoming": ("what are my upcoming appointments", "what have i planned for the next seven days"),
    "/rules": ("what recurring activities have i scheduled", "show my active rules"),
    "/help": ("what can you do", "how do i use dincharya", "help"),
    "/status": ("what is the reminder status", "show reminder status"),
    "/date": ("what is the date today", "what is today's date", "what is today's gregorian date"),
    "/panchang": ("what is the tithi today", "tell me today's panchang", "what is today's tithi",
                   "आज की तिथि क्या है", "aaj ki tithi kya hai"),
}
EXAMPLES = """Schedule in IST. I’ll show a preview before saving a change.

/today · /tomorrow · /upcoming · /rules · /panchang · /status · /date · /settings · /help
Or ask “What’s my schedule today?” or “What’s the tithi today?”

Once: Schedule Dentist tomorrow at 5 PM; 1 hour before
Daily: Schedule Walk every day at 6:30 AM; none
Weekly: Schedule Study every Friday at 4:30 PM; 15 minutes before
Yearly: Schedule Anniversary every year on 07-15 at 7 AM; at start
Multiple: Schedule Visit tomorrow at 4 PM; 1 day before, 1 hour before
Lunar: Ask /panchang about a Delhi date, then say Remind me on this tithi every year at 7 AM.
Modify or cancel: Open /rules and choose an action, then review the preview.
Use /abort to cancel an unfinished request, and /details before a Panchang question for more detail.

Lunar reminders require validated Delhi dates. /observance janmashtami 2025 shows verified tradition dates.
Festival scheduling and media processing remain unavailable."""


def read_command(text):
    normalized = " ".join(text.casefold().replace("’", "'").strip().rstrip("?.!।").split())
    if normalized.startswith("what's "):
        normalized = "what is " + normalized[len("what's "):]
    return next((command for command, phrases in ALIASES.items() if normalized in phrases), None)


def reminder_text(offsets):
    return ", ".join("at start" if n == 0 else f"{n} min before" for n in offsets) or "none"


def agenda(rows, now, command):
    first = now.astimezone(IST).date() + timedelta(days=command == "/tomorrow")
    last = first + timedelta(days=6 if command == "/upcoming" else 0)
    lines = [f"{first:%d %b %Y}" + (f" – {last:%d %b %Y}" if last != first else "") + " · IST"]
    shown = None
    for title, starts, *timing in rows[:15]:
        starts = starts.astimezone(IST)
        if starts.date() != shown:
            shown = starts.date()
            lines.extend(("", f"{shown:%A, %d %b}"))
        ends, duration = timing if timing else (None, None)
        elapsed = " · Time elapsed" if (ends or starts) <= now else " · Ongoing" if starts <= now else ""
        if ends is None:
            slot = f"{starts:%H:%M} · Duration unspecified"
        else:
            ends = ends.astimezone(IST)
            end_label = ends.strftime("%H:%M" if starts.date() == ends.date() else "%d %b %H:%M")
            slot = f"{starts:%H:%M}–{end_label} · {duration} min"
        lines.append(f"{slot} · {title}{elapsed}")
    if len(rows) > 15:
        lines.append("More appointments exist.")
    if not rows:
        lines.append("No appointments in this window.")
    return "\n".join(lines)
