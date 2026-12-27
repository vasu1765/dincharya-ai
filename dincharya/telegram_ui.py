"""Shared Telegram wording and answer buttons. Presentation only: nothing here reads, creates or changes a schedule.

`Choices` holds the one open question of a conversation. Each option carries an answer chosen by the caller: usually the
complete request text it stands for, or a tuple naming an action. The caller decides what an answer does, so a new domain
can ask with buttons without any routing of its own. Questions live in memory: after a restart a button is unknown and
says that the question has expired."""
from datetime import datetime, time, timedelta
import re
import secrets

TEXT_LIMIT = 4096          # Telegram counts UTF-16 units
EXPIRED = "This question has expired. Please send the request again."
ANSWERED = "You already answered this question."
UNCLEAR = "Which one do you mean? Press its button, or type its number."
NUMBERED = re.compile(r"(\d+)\. (.+)")


# -- words -----------------------------------------------------------------------------------------------------------
def clock(value):
    return f"{value:%I:%M %p}".removeprefix("0")


def day(value, *, year=True):
    return f"{value:%a}, {value.day} {value:%b}" + (f" {value.year}" if year else "")


def long_day(value):
    return f"{value.day} {value:%B} {value.year}"


def days(values):
    """"Mon, 28 Dec 2026 · Fri, 1 Jan 2027": the year appears first and whenever it changes."""
    shown, last = [], None
    for value in values:
        shown.append(day(value, year=value.year != last))
        last = value.year
    return " · ".join(shown)


def words(items):
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1] if items else ""


def nth(number):
    return f"{number}{'th' if 11 <= number % 100 <= 13 else {1: 'st', 2: 'nd', 3: 'rd'}.get(number % 10, 'th')}"


def length(minutes):
    hours, rest = divmod(minutes, 60)
    return " ".join(([f"{hours} hour{'s' if hours != 1 else ''}"] if hours else []) + ([f"{rest} min"] if rest or not hours else []))


def before(minutes):
    if minutes == 0:
        return "at start"
    return (f"{minutes // 1440} day{'s' if minutes != 1440 else ''}" if minutes % 1440 == 0 else length(minutes)) + " before"


def reminders(offsets):
    return ", ".join(before(n) for n in sorted(offsets, reverse=True)) or "none"


def ending(value, minutes):
    """The end clock of something starting at datetime `value`, naming the day only when it is another one."""
    late, minute = divmod(value.hour * 60 + value.minute + minutes, 1440)
    if late < 2:
        return clock(time(*divmod(minute, 60))) + " next day" * late
    return f"{clock(time(*divmod(minute, 60)))} on {day(value + timedelta(days=late), year=False)}"


def timing(date, start, minutes=None):
    """One date with its start and, when it has a length, its end."""
    value = datetime.combine(date, start)
    return f"{day(date)}, {clock(start)}" + (f" to {ending(value, minutes)}" if minutes else "") + " (IST)"


# -- limits ----------------------------------------------------------------------------------------------------------
def units(text):
    return len(text.encode("utf-16-le")) // 2


def fit(text, limit=3900):
    """Text within Telegram's limit. A long list is cut at a line and says so."""
    if units(text) <= limit:
        return text
    lines = text.split("\n")
    while len(lines) > 1 and units("\n".join(lines)) > limit:
        lines.pop()
    lines[0] = lines[0][:limit // 2]
    return "\n".join(lines).rstrip() + "\n… more not shown."


def label(text, limit=40):
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def keyboard(rows):
    """Rows of (label, callback data) as a Telegram inline keyboard."""
    return {"inline_keyboard": [[{"text": label(text), "callback_data": data} for text, data in row] for row in rows]}


def rows_of(options, width):
    return [options[n:n + width] for n in range(0, len(options), width)]


def minutes(label):
    """[minutes after midnight] for the button "7:30 PM", [] for any other."""
    m = re.fullmatch(r"(\d{1,2})(?::(\d\d))? ([AP])M", label)
    return [(int(m[1]) % 12 + 12 * (m[3] == "P")) * 60 + int(m[2] or 0)] if m else []


# -- one open question -----------------------------------------------------------------------------------------------
class Choices:
    LIFETIME = 900

    def __init__(self):
        self.token = self.answered = None
        self.question = ""
        self.expires, self.answers, self.templates = 0, [], ()
        self.items = None                                   # [token, expires, {number: answer}]

    def open(self, rows, now, templates=()):
        """Replace any open question. `rows` hold (label, answer); `templates` are (before, after) texts around a typed
        answer. Returns rows of (label, callback data)."""
        self.token, self.expires, self.templates = secrets.token_hex(4), now + self.LIFETIME, tuple(templates)
        self.answers = [option for row in rows for option in row]
        numbers = iter(range(len(self.answers)))
        return [[(text, f"ask/{self.token}/{next(numbers)}") for text, _ in row] for row in rows]

    def list_items(self, rows, now):
        """As `open`, for a list of separate requests: a used button leaves the others usable, and an open question stays."""
        token, answers = secrets.token_hex(4), [answer for row in rows for _, answer in row]
        self.items, numbers = [token, now + self.LIFETIME, dict(enumerate(answers))], iter(range(len(answers)))
        return [[(text, f"ask/{token}/{next(numbers)}") for text, _ in row] for row in rows]

    def item(self, text, now):
        """The unused item that a typed number means: "2" or "number 2"."""
        said = re.fullmatch(r"(?:number |no\.? )?([1-9])\.?", text.strip(), re.I)
        return self.items[2].pop(int(said[1]) - 1, None) if said and self.items and now < self.items[1] else None

    def close(self):
        self.token = None

    def press(self, data, now):
        """(answer, None) once for an option of the open question, else (None, what to tell the owner)."""
        _, token, number = (data.split("/") + ["", ""])[:3]
        if self.items and token == self.items[0]:
            if now >= self.items[1] or not number.isascii() or not number.isdigit() or len(number) > 3:
                return None, EXPIRED
            answer = self.items[2].pop(int(number), None)
            return (answer, None) if answer is not None else (None, ANSWERED)
        if token and token == self.answered:
            return None, ANSWERED
        if not self.token or token != self.token or now >= self.expires or not (number.isascii() and number.isdigit()) \
                or len(number) > 3 or int(number) >= len(self.answers):
            return None, EXPIRED
        self.answered, self.token = token, None
        return self.answers[int(number)][1], None

    def waits(self, text, now, limit):
        return bool(self.token) and now < self.expires and 0 < len(text) <= limit and not text.startswith("/")

    def option(self, text, now):
        """The answer of the one option that `text` names by its label or number, UNCLEAR when it fits several options or
        only the beginning of a numbered one, else None."""
        if not self.waits(text, now, 400):
            return None
        said, found, begun = re.sub(r"(?<=\d)(?=[ap]m$)", " ", text.casefold().strip(" .")), [], False
        for name, answer in self.answers:
            m = NUMBERED.fullmatch(name)
            half = re.fullmatch(r"\d{1,2} ([AP]M)", name)
            # "yes" for "Yes, show me the preview", "tomorrow" for "Tomorrow, Fri, 4 Dec", "pm" for "6 PM"
            names = [name, label(name)] + ([m[1], m[2], label(m[2])] if m else [name.split(",")[0]] + ([half[1]] if half else []))
            if said in (one.casefold().strip(" .") for one in names):
                found.append(answer)
            begun = begun or m is not None and re.match(re.escape(said) + r"\b", m[2].casefold()) is not None
        return found[0] if len(found) == 1 else UNCLEAR if found or begun else None

    def filled(self, text, now):
        """The complete requests that `text` may stand for inside the templates. The caller has to validate them."""
        clock = re.match(r"\s*(?:\d|noon|midnight)", text, re.I)
        return [first + text.strip(" .") + last for first, last in self.templates
                if clock or not first.endswith(" at ")] if self.waits(text, now, 60) else []
