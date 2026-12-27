"""When is the next Ekadashi? Read-only answers from the published lunar dates, the same ones that lunar schedules use.

`lunar_question` turns a sentence into /tithi, for example "/tithi shukla ekadashi 3" or "/tithi purnima 2027-01". `lunar_dates` answers it.
A date that is not published, or was withheld in the review, is named as such and never guessed."""
from datetime import date, timedelta
import re

from dincharya import telegram_ui as ui
from dincharya.lunar_intent import TITHIS
from dincharya.lunar_natural import PAKSHA, TITHI
from dincharya.plain_text import Sentence, whole
from dincharya.questions import known
from dincharya.read_fields import MONTH, MONTHS, NUMBER, number

NEW_MOON = ("amavasya", "अमावस्या")
WANTED = r"when|next|list|show|date|dates|how many|how long|(?:what|which) day|coming|upcoming|kitne|कितने|day (?:left |remaining )?(?:until|to|till)|day (?:left|remaining|baaki|बाकी)"
WORDS = (rf"{WANTED}|until|left|remaining|baaki|बाकी|day|falls?|tithi|तिथि|तिथियां|तिथियाँ|paksha|पक्ष|few|kuch|कुछ|tareekhen|tarikhen|तारीखें|delhi|दिल्ली|"
         r"aayegi|aayega|aaegi|aaega|आएगी|आएगा|padegi|पड़ेगी|padti|पड़ती|aane|wali|आने|वाली|both|dono|दोनों")
MOST = 12
WITHHELD = {"skipped": "no sunrise falls in it, so it has no single date", "repeated": "it covers two sunrises, so it has no single date",
            "guarded": "it changes too close to sunrise, so I can’t name the date"}
USAGE = "Send a Tithi, such as /tithi ekadashi, /tithi shukla ekadashi 3 or /tithi purnima 2027-01."


def lunar_question(text, now):
    """The /tithi command for a question about coming lunar dates, or None. `now` is the local time."""
    s = Sentence(re.sub(r"\b(ekadashi|purnima|poornima|amavasya)(?:s|yan|yaan)\b", r"\1", text, flags=re.I))
    tithi = s.read("|".join(TITHI))
    if not tithi:
        return None
    asked = s.find(WANTED)
    sides = {PAKSHA[m[0]] for m in s.every("|".join(PAKSHA))}
    while s.read("|".join(PAKSHA)):
        pass
    several = s.find("list|dates|few|kuch|कुछ|तिथियां|तिथियाँ|tareekhen|tarikhen|तारीखें")
    today, period = now.date(), ""
    if m := s.read(rf"(?:in |of |for )?(?P<month>{MONTH})(?: (?P<year>20\d\d))?|(?P<before>20\d\d) (?:ka |in )?(?P<after>{MONTH})"):
        month, year = MONTHS.index(m["month"] or m["after"]) + 1, m["year"] or m["before"]
        period = f"{year or today.year + (month < today.month)}-{month:02}"
    elif m := s.read(r"(?:in |of |for )?(?:the )?(next|this|is|इस) month"):
        first = today.replace(day=1)
        period = f"{(first + timedelta(days=32) if m[1] == 'next' else first):%Y-%m}"
    elif m := s.read(r"(?:in |of |for )?(?:the )?(20\d\d|(?:next|this) year)"):
        period = m[1] if m[1].isdigit() else str(today.year + (m[1] == "next year"))
    count = not period and s.read(rf"{NUMBER}(?! (?:am|pm|oclock))")
    if not (asked or period or sides) or s.find("|".join(TITHI)) or not known(s, WORDS):
        return None
    side = next(iter(sides)) + " " if len(sides) == 1 else ""
    return f"/tithi {side}{tithi[0]}" + (f" {period}" if period else f" {min(number(count[0]), MOST)}" if count else " 4" if several else "")


def lunar_dates(conn, owner, bot, text, now):
    """The answer to a /tithi command."""
    m = re.fullmatch(rf"/tithi (?:({'|'.join(PAKSHA)}) )?({'|'.join(TITHI)})(?: (\d\d?|\d{{4}}(?:-\d\d)?))?", " ".join(text.casefold().split()))
    tithi, side, today = m and TITHI[m[2]], m and m[1] and PAKSHA[m[1]], now.date()
    full = m and tithi == 15 and ("krishna" if m[2] in NEW_MOON else "shukla")
    try:
        first = last = None
        if m and len(m[3] or "") > 2:
            year, month = int(m[3][:4]), int(m[3][5:] or 0)
            first = date(year, month or 1, 1)
            last = (first.replace(month=12) if not month else first).replace(day=28) + timedelta(days=4)
            last -= timedelta(days=last.day)
    except ValueError:
        m = None
    if not m or full and side not in (None, full) or m[3] in ("0", "00"):
        return USAGE
    ordinals = [tithi + 15 * (half == "krishna") for half in ("shukla", "krishna") if half == (full or side or half)]
    name = TITHIS[tithi - 1].split()[0].title() if not full else "Purnima" if full == "shukla" else "Amavasya"
    label = name if full or not side else f"{side.title()} {name}"
    rows = conn.execute("SELECT * FROM beta.ui_lunar_dates(%s,%s,%s::int[])", (owner, bot, ordinals)).fetchall()
    # The days on which every asked Paksha has published dates. Windows that touch are one.
    start, windows = first or today, [sorted({row[1:3] for row in rows if row[0] == ordinal}) for ordinal in ordinals]
    if not all(windows):
        return f"I have no checked dates for {label}."
    from_day, end = max(w[0][0] for w in windows), min(unbroken(w, max(start, w[0][0])) for w in windows)
    known_end = max(end, min(unbroken(w, from_day) for w in windows)) if start < end else min(w[-1][1] for w in windows)
    outside = f"My checked dates for {label} run from {ui.day(from_day)} to {ui.day(known_end - timedelta(days=1))}."
    if start >= end or last and last < from_day:
        return f"I have no checked dates for {label} {'then' if first else 'from today on'}. {outside}"
    withheld = {(row[3], row[0]): row[5] for row in rows if row[3] and row[4] is None}
    found = sorted({(row[3], row[0]): None for row in rows if row[3]} | withheld)
    lines, wanted = [], int(m[3] or 1) if not first else None
    for day, ordinal in found:
        if day < start or day >= end or last and day > last:
            continue
        one = name if full else f"{'Shukla' if ordinal <= 15 else 'Krishna'} {name}"
        if reason := withheld.get((day, ordinal)):
            lines.append(f"{one} around {ui.day(day)}: {WITHHELD.get(reason, 'not checked, so I can’t name the date')}.")
            continue
        ahead = (day - today).days
        lines.append(f"{one}: {ui.day(day)}" + ("" if ahead < 0 else ", today" if not ahead else ", tomorrow" if ahead == 1 else f", in {ahead} days"))
        if wanted and (wanted := wanted - 1) == 0:
            break
    partly = first and (last >= end or max(start, today) < from_day)
    if not lines:
        lines.append(f"I have checked only a part of that time, and no {label} falls in it." if partly else f"There is no {label} date in that time.")
    if wanted or partly:
        lines.append(outside)
    return ui.fit("\n".join([*lines, "Dates are the Tithi at sunrise in Delhi." + (" The day of a fast can differ by tradition." if tithi == 11 else "")]))


def unbroken(windows, start):
    """The first day from `start` on that no window covers. `windows` are sorted, and each ends before its last day."""
    for first, end in windows:
        if first <= start < end:
            start = end
    return start
