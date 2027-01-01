"""Festival dates from one small table. Nothing here calculates a date, and nothing here saves one.

"When is Diwali in 2027?" is answered from the table. "2 days before Diwali at 9 AM" becomes an ordinary request for one date."""
from collections import namedtuple
from dataclasses import replace
from datetime import date, timedelta
import re

from dincharya import telegram_ui as ui
from dincharya.lunar_intent import Clarify
from dincharya.plain_text import Sentence
from dincharya.questions import known
from dincharya.read_fields import MONTH, NUMBER, PERIOD, clock, counted, number, read_fields, short, which_time

# Festival, tradition, date, source. All dates are for Delhi. Add a row only after reading its source. Where two good sources differ,
# give each its own row and tradition, or leave the festival out. Holi is left out: for 2027 Drik Panchang has 22 March, the other two 23 March.
# Read on 27 December 2026:
#   Drik Panchang        https://www.drikpanchang.com/calendars/hindu/hinducalendar.html?geoname-id=1261481&year=2027 (and 2026), and
#                        for ISKCON https://www.drikpanchang.com/iskcon/iskcon-event-calendar.html?geoname-id=1261481&year=2027
#   Government of India  Holidays for Delhi offices, DoPT F.No.12/2/2023-JCA of 3 July 2025 (for 2026) and 16 July 2026 (for 2027), as copied at staffnews.in
# For 2028, read on 27 December 2026: the same Drik Panchang page with year=2028, and timeanddate.com https://www.timeanddate.com/holidays/india/2028
# The government list for 2028 and the Rashtriya Panchang do not exist yet. Ram Navami 2028 is left out: both have 3 April for Smarta, but the
# ISKCON date, 4 April, has one source only. Check these rows again when the government list appears (docs/engineering/CALENDAR-REFRESH.md).
# Already in the repository: IMD Rashtriya Panchang 2026-27, prototypes/panchang/festival-reference-evidence.json.
TABLE = (
    ("janmashtami", "Smarta", "2025-08-15", "Drik Panchang"),
    ("janmashtami", "Vaishnava", "2025-08-16", "ISKCON Delhi"),
    ("janmashtami", "Smarta and Vaishnava", "2026-09-04", "IMD Rashtriya Panchang"),
    ("janmashtami", "Smarta and Vaishnava", "2027-08-25", "Drik Panchang, Government of India"),
    ("janmashtami", "Smarta and Vaishnava", "2028-08-13", "Drik Panchang, timeanddate.com"),
    ("diwali", "Lakshmi Puja", "2026-11-08", "IMD Rashtriya Panchang, Drik Panchang"),
    ("diwali", "Lakshmi Puja", "2027-10-29", "Drik Panchang, Government of India"),
    ("diwali", "Lakshmi Puja", "2028-10-17", "Drik Panchang, timeanddate.com"),
    ("ram navami", "Smarta", "2026-03-26", "IMD Rashtriya Panchang, Drik Panchang"),
    ("ram navami", "ISKCON", "2026-03-27", "Drik Panchang"),
    ("ram navami", "Smarta and ISKCON", "2027-04-15", "Drik Panchang, Government of India"),
    ("maha shivaratri", "Delhi", "2026-02-15", "Drik Panchang, Government of India"),
    ("maha shivaratri", "Delhi", "2027-03-06", "IMD Rashtriya Panchang, Drik Panchang"),
    ("maha shivaratri", "Delhi", "2028-02-23", "Drik Panchang, timeanddate.com"),
    ("ganesh chaturthi", "Delhi", "2026-09-14", "IMD Rashtriya Panchang, Drik Panchang"),
    ("ganesh chaturthi", "Delhi", "2027-09-04", "Drik Panchang, Government of India"),
    ("ganesh chaturthi", "Delhi", "2028-08-23", "Drik Panchang, timeanddate.com"),
    ("raksha bandhan", "Delhi", "2026-08-28", "IMD Rashtriya Panchang, Drik Panchang"),
    ("raksha bandhan", "Delhi", "2027-08-17", "Drik Panchang, Government of India"),
    ("raksha bandhan", "Delhi", "2028-08-05", "Drik Panchang, timeanddate.com"),
    ("dussehra", "Delhi", "2026-10-20", "IMD Rashtriya Panchang, Drik Panchang"),
    ("dussehra", "Delhi", "2027-10-09", "Drik Panchang, Government of India"),
    ("dussehra", "Delhi", "2028-09-27", "Drik Panchang, timeanddate.com"),
)
SPELLINGS = {
    "janmashtami": r"(?:krishna )?(?:janmashtami|janmashtmi|janamashtami|janmastami)|(?:कृष्ण )?जन्माष्टमी",
    "diwali": r"diwali|deewali|divali|deepawali|deepavali|dipawali|dipavali|दिवाली|दीवाली|दीपावली",
    "ram navami": r"(?:shri |sri )?(?:rama? navami|ramnavami|ramanavami)|राम नवमी|रामनवमी",
    "maha shivaratri": r"(?:maha )?(?:shivaratri|shivratri|shiv ratri)|mahashivratri|mahashivaratri|(?:महा )?शिवरात्रि|महाशिवरात्रि",
    "ganesh chaturthi": r"ganesha? chaturthi|गणेश चतुर्थी",
    "raksha bandhan": r"raksha ?bandhan|rakhi|रक्षाबंधन|रक्षा बंधन|राखी",
    "dussehra": r"dussehr[ae]|dusshera|dussera|dashahara|dashera|vijaya ?dashami|दशहर[ाे]|विजयादशमी",
}
NAMED = "|".join(SPELLINGS.values())
OTHERS = r"holi|होली|holika dahan|dhanteras|धनतेरस|navratri|navaratri|नवरात्रि|karva chauth|karwa chauth|करवा चौथ|bhai dooj|govardhan puja|lohri|makar sankranti|chhath|eid|christmas"
YEAR = r"(?:(?:in |of |for )?(?:the )?(?P<year>20\d\d|(?:next|this|last) year))"
WHEN = r"when|(?:what|which) (?:date|day)|how many (?:more )?day|how long|(?:kitne|कितने) day|date|next|day (?:left |remaining )?(?:until|to|till)|day (?:left|remaining|baaki|बाकी)"
FASTS = ("Smarta and Vaishnava Ekadashi are two ways to choose the day of the fast.\nSmarta: usually the day with Ekadashi at sunrise.\n"
         "Vaishnava: only a day on which Dashami ended before dawn. Otherwise the fast moves to the next day.\n"
         "So the two can differ by one day. My Ekadashi dates are the Tithi at sunrise in Delhi. For a fast, follow your own calendar.")


def called(words):
    return next(name for name, pattern in SPELLINGS.items() if re.fullmatch(pattern, words))


def dates(name, year):
    return [(tradition, date.fromisoformat(day), source) for row, tradition, day, source in TABLE if row == name and day[:4] == str(year)]


def coming(name, today):
    """The year of the next date in the table, or the present year when there is none."""
    return next((day.year for n in range(3) for _, day, _ in dates(name, today.year + n) if day >= today), None)


def missing(name, year=None):
    years = sorted({int(day[:4]) for row, _, day, _ in TABLE if row == name})
    return (f"I have no checked date for {name.title()}{f' in {year}' if year else ' after the last one in my table'}. "
            f"I have {', '.join(map(str, years[:-1]))} and {years[-1]}. I read festival dates from published calendars and never calculate them.")


def shown(name, year):
    rows = dates(name, year)
    return f"{name.title()} · reviewed observance dates\n" + "\n".join(
        f"{tradition} ({source}): {day:%d %B %Y}, {day:%A}" for tradition, day, source in rows) if rows else missing(name, year)


def checked(since=None, year=None):
    """Sorted (date, festival, tradition, source) of the table, from a day on or in one year."""
    rows = ((date.fromisoformat(day), name, tradition, source) for name, tradition, day, source in TABLE)
    return sorted(row for row in rows if (since is None or row[0] >= since) and (year is None or row[0].year == year))


def absent(year):
    """The festivals without a checked date in `year`."""
    return [name for name in SPELLINGS if not dates(name, year)]


def upcoming(today, year=None, first=False):
    """Show only reviewed rows from the local day forward. Keep conflicting traditions visible, even on the first one's date."""
    rows = checked(today, year)
    if not rows:
        period = f" in {year}" if year is not None else f" after {checked()[-1][0]:%d %B %Y}"
        return f"I have no checked dates for upcoming festivals in Delhi{period}. My list covers selected festivals only."
    if first:
        day, name, *_ = rows[0]
        rows = [row for row in rows if row[0] == day or (row[1] == name and row[0].year == day.year)]
    lines = ["Upcoming festivals · Delhi · checked dates only"]
    for day, name, tradition, source in rows:
        when = "Today · " if day == today else ""
        lines.append(f"{when}{day:%d %B %Y} · {name.title()} · {tradition} ({source})")
    if any(len({d for _, d, _ in dates(name, day.year)}) > 1 for day, name, *_ in rows):
        lines.append("Where traditions differ, follow the calendar you use.")
    if not first:
        for y in sorted({day.year for day, *_ in rows}):
            if names := absent(y):
                lines.append(f"I have no checked date in {y} for {', '.join(name.title() for name in names)}.")
            if y == 2027:
                lines.append("Holi: published calendars differ for 2027.")
    return ui.fit("\n".join(lines))


def observance_reply(text, today=None):
    """/observance diwali 2027 or /observance upcoming"""
    command = " ".join(text.casefold().split())
    if today is not None and command == "/observance upcoming":
        return upcoming(today)
    found = re.fullmatch(rf"/observance ({NAMED}) ([0-9]{{4}})", command)
    return shown(called(found[1]), int(found[2])) if found else (
        f"Send a festival and a year, such as /observance diwali 2027. I know {', '.join(name.title() for name in SPELLINGS)}.")


def said_year(word, today):
    return int(word) if word.isdigit() else today.year + {"next": 1, "this": 0, "last": -1}[word.split()[0]]


# Whole questions only. A title, a time, a different place or a second request belongs to another reader.
HINDI_FESTIVAL = r"(?:ty(?:o|au)ha{1,2}r|त्य[ोौ]हार|पर्व)"
FESTIVALS = rf"(?:festivals|{HINDI_FESTIVAL}s?|त्य[ोौ]हारों)"
COMING = r"(?:aane (?:wale|waale)|आने वाले)"
AHEAD = rf"(?:upcoming|coming|next|{COMING}|आगामी)"
LIST_YEAR = r"(?:[0-9]{4}|(?:next|this|is|इस) year)"
LIST_DATES = (r"(?:(?:please )?(?:show(?: me)?(?: the)?|list(?: of| the)?|tell me) |(?:which|what|when) (?:are )?(?:the )?(?:(?:what )?from )?)?"
        rf"(?:(?P<before>{LIST_YEAR})(?: ka)? )?(?:{AHEAD} )?{FESTIVALS}"
        rf"(?: are (?:coming(?: up)?|upcoming|next)| (?:what (?:what )?from )?(?:{COMING} )?is)?"
        rf"(?: (?:in |for )?(?P<after>{LIST_YEAR}))?(?: in (?:delhi|दिल्ली))?"
        r"(?: ka (?:list|सूची|लिस्ट))?(?: (?:dikhao|batao|दिखाओ|बताओ))?")
NEXT_ONE = rf"(?:(?:what|when|which) is (?:the )?)?next festival|which festival is next|next {HINDI_FESTIVAL} when is"


def festival_question(text, now):
    """A Delhi festival date or list, a question on fasting traditions, or None. `now` is local."""
    s = Sentence(text)
    words = s.plain.rstrip(" ?!.")
    if re.fullmatch(NEXT_ONE, words):
        return upcoming(now.date(), first=True)
    if match := re.fullmatch(LIST_DATES, words):
        if match["before"] and match["after"]:
            return None
        word = match["before"] or match["after"]
        if word in ("is year", "इस year"):
            word = "this year"
        year = said_year(word, now.date()) if word else None
        return upcoming(now.date(), year)
    if s.find("smarta?|smartha|स्मार्त") and s.find("vaishnava?|vaishnav|वैष्णव") and s.find("difference|differ|explain|meaning|what|antar|farq|अंतर|फर्क"):
        return FASTS
    name = s.read(NAMED)
    other = not name and s.read(OTHERS)
    if not (name or other) or not s.find(rf"{WHEN}|{YEAR}|^is"):
        return None
    year = s.read(YEAR)
    if not known(s, f"{WHEN}|next|until|left|remaining|baaki|बाकी|falls?|celebrated|days?|festival|delhi|दिल्ली|exact|later|after|away|{MONTH}|or"):
        return None
    if other:
        return (f"I have no checked date for {other[0].title()}." + (" Published calendars differ for 2027." if other[0] in ("holi", "होली", "holika dahan") else "")
                + f" I know these festivals: {', '.join(n.title() for n in SPELLINGS)}.")
    name, today = called(name[0]), now.date()
    year = said_year(year["year"], today) if year else coming(name, today)
    if year is None:
        return missing(name)
    ahead = {(day - today).days for _, day, _ in dates(name, year)}
    days = min(ahead) if ahead else -1
    return shown(name, year) + ("" if days < 0 else "\nThat is today." if not days else "\nThat is tomorrow." if days == 1 else f"\nThat is in {days} days.")


Ask = namedtuple("Ask", "reply options templates", defaults=((),))
FESTIVAL = rf"(?P<festival>{NAMED})"
COUNT = rf"(?P<count>{NUMBER}|an?|the)"
# What may follow the festival. Any other word belongs to it: "before Diwali lunch" is about the lunch.
ENDS = rf"(?= (?:at|for|to|in|from|every|yearly|annually|{PERIOD}|\d\S*|,|;|\.)(?!\S)|$)"
BESIDE = (rf"(?:on )?(?:{COUNT} )?(?P<unit>day|week) (?P<side>before|after) (?:the )?(?:next )?{FESTIVAL}(?: {YEAR})?{ENDS}",
          rf"(?:{YEAR} )?(?:ka )?{FESTIVAL} (?:from |ka )?{COUNT} (?P<unit>day|week) (?P<side>before|later)",
          rf"on (?:the )?(?:next )?{FESTIVAL}(?: {YEAR})?{ENDS}",
          rf"(?:{YEAR} )?(?:ka )?{FESTIVAL} (?:ka day|(?:ka day )?ko)")


def beside_festival(text, now):
    """(the same request with an exact date, a line that names the festival date), an Ask for the time, a reply (str), or None."""
    s = Sentence(text)
    m = next(filter(None, map(s.find, BESIDE)), None)
    if not m:
        return None
    try:
        counted(s)
    except Clarify as error:
        return str(error)
    if s.find("every|yearly|annually|daily|weekly|monthly"):
        return ("I can’t repeat a schedule around a festival, because its date changes and I know only the next dates. "
                "Ask for one date, for example: Remind me 2 days before Diwali at 9 AM")
    said, today = {"count": None, "unit": None, "side": None, **m.groupdict()}, now.date()
    name = called(said["festival"])
    year = said_year(said["year"], today) if said["year"] else coming(name, today)
    rows = dates(name, year) if year else ()
    if not rows:
        return missing(name, year)
    if len({day for _, day, _ in rows}) > 1:
        return shown(name, year) + "\nThe traditions differ. Send the request again with the date you follow."
    _, festival, source = rows[0]
    count = said["count"]
    days = (1 if count in (None, "a", "an", "the") else number(count)) * (7 if said["unit"] == "week" else 1) if said["unit"] else 0
    day = festival + timedelta(days=-days if said["side"] == "before" else days)
    line = f"{name.title()} is on {ui.day(festival)} ({source})."
    if day < today:
        return f"{line} {ui.day(day)} has already passed, so nothing was drafted."
    words = [n for n, at in enumerate(s.at) if m.start() <= at < m.end()]
    at = s.words[words[-1]].end()
    before, asked, after = s.text[:s.words[words[0]].start()], s.text[:at], s.text[at:]
    fields = read_fields(f"{before}on {day}{after}", now)
    if fields.problem or fields.unread:
        return f"{before}on {day}{after}", line
    if not fields.title:                                             # the festival itself is what to be reminded of
        title = f"Get ready for {name.title()}" if day < festival else name.title() + (" follow-up" if day > festival else "")
        fields, before = replace(fields, title=title), f'{before}"{title}" '
    # A button repeats the owner's own sentence with the time in it, so the preview names the festival date again.
    if len(fields.clocks) > 1:
        return Ask(f"{line}\n{which_time(fields.clocks, None)[0]}", tuple(
            (short(n), f"{asked} {'morning' if n < 720 else 'afternoon' if n < 1020 else 'evening' if n < 1260 else 'night'}{after}") for n in fields.clocks))
    if not fields.clocks:
        said, hours = which_time((), fields.period or "morning")
        return Ask(f"{line}\n" + (said if fields.period else f"What time on {ui.day(day)}? Choose one, or type a time such as 5:30 PM."),
                   tuple((short(n), f"{asked} at {clock(n)}{after}") for n in hours),
                   (tuple(replace(fields, clocks=(719,)).request().split("11:59")),))
    return f"{before}on {day}{after}", line
