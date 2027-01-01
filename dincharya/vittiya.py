"""Owner-reported bill payments. Schedules supply due dates, never proof of payment."""
from datetime import datetime, timedelta
import re

from dincharya import telegram_ui as ui
from dincharya.arogya import BILL, _BILLS, _CALENDAR, _TRACK, _STOP, dated, name_in, when
from dincharya.feedback_intent import IST
from dincharya.lunar_intent import DIGITS
from dincharya.tracker import Tracker

OFF = "Bills are off. /settings vittiya on turns them on."
ASK_ON = "That is about a bill, but bills are off. Send /settings vittiya on, then your message again. Nothing was saved."
HELP = """

Bills: Track the electricity bill · Paid electricity bill 1240 · Stop tracking the electricity bill
/bills shows open and coming bills. /bills 2026 shows payments in that year."""
WHICH = "Which bill? Send one name, for example: Track the electricity bill. Nothing was saved."
WEEKDAY = re.compile(r"\b(?:mon|tues|wednes|thurs|fri|satur|sun)day\b", re.I)
INVALID = "I can’t read that amount. Send one number, for example 1240 or 1240.50. Nothing was saved."
MISSING = "How much was it? Send for example: Paid electricity bill 1240. Nothing was saved."
NUMBER = "That looks like an account or card number. Nothing was saved."
CHANGED = "This date is already paid or has changed. Check /bills."
NO = "Nothing was saved."
OUTCOMES = {"saved": "Saved. /bills shows what is open.", "study": "That is a study plan.",
            "full": "You already have 20 bills. Stop tracking one first.",
            "taken": "That schedule already belongs to another bill.",
            "active": "This bill already has a schedule. Change it in /rules.",
            "gone": "That schedule changed. Please send it again."}
ALIASES = {"bijli": "electricity", "बिजली": "electricity", "kiraya": "rent", "किराया": "rent", "pani": "water", "पानी": "water"}
RUPEES = r"(?:₹|rs\.?|rupees?|रुपये|रुपए)"
AMOUNT = re.compile(rf"(?:{RUPEES} *)?([0-9]+|[1-9][0-9]?(?:[0-9]|(?:,[0-9]{{2}})+)?,[0-9]{{3}})(?:\.([0-9]{{2}}))?(?: *{RUPEES})?", re.I)
PAST = r"(?:paid|bhar diya|de diya|भर दिया|दे दिया)"
DAY = re.compile(r"(?:^| )(?:(?P<ago>yesterday|kal|कल)|today|aaj|आज)(?= |$)", re.I)


def amount(raw):
    """Whole paise, including zero. Never infer a decimal place or use a float."""
    found = AMOUNT.fullmatch(raw.translate(DIGITS).strip())
    if found:
        paise = int(found[1].replace(",", "")) * 100 + int(found[2] or 0)
        if paise <= 10**9:
            return paise


def money(paise):
    rupees, rest = divmod(paise, 100)
    digits = str(rupees)
    groups = [digits[-3:]]
    digits = digits[:-3]
    while digits:
        groups.append(digits[-2:])
        digits = digits[:-2]
    return "₹" + ",".join(reversed(groups)) + (f".{rest:02}" if rest else "")


def key(text):
    text = re.sub(rf"(?: (?:ka |का )?{BILL})$", "", text.casefold())
    text = re.sub(r"^(?:the|my|mera|मेरा) ", "", text)
    return ALIASES.get(text, text)


def names(name):
    return {name.casefold(), key(name), *(other for other, english in ALIASES.items() if english == key(name))}


def day_text(day):
    return f"{day.day} {day:%b %Y}"


def due_text(starts):
    """Two occurrences moved onto the same local day still have different clocks."""
    return f"{day_text(starts)} · {ui.clock(starts)}"


def read(text, now):
    text = " ".join(text.translate(DIGITS).casefold().split())
    if match := re.fullmatch(r"/bills(?: ([1-9]\d{3}))?", text):
        return "show", int(match[1]) if match[1] else None
    if text.startswith("/") or len(text) > 200:
        return None
    text = text.rstrip("!।. ")
    question = text.rstrip("? ")
    if question in ("which bills are open", "kaunse bill baaki hain", "कौन से बिल बाकी हैं"):
        return "show", None
    total = re.fullmatch(r"how much was (.+) this year|is saal (.+) ka kitna bill aaya|इस साल (.+) का कितना बिल आया", question)
    if total:
        return "total", next(x for x in total.groups() if x)
    if "?" in text:
        return None
    for action, patterns in (("stop", _STOP), ("track", _TRACK)):
        if name := name_in(patterns, text):
            if key(name) and re.search(rf" {BILL}$", name) and not _CALENDAR.search(name) and not dated(name, now):
                return action, key(name)
            return ("which",) if action == "track" and _BILLS.search(name) and not dated(text, now) else None
    if not re.search(rf"(?:^| ){PAST}(?: |$)", text):
        return None
    day = DAY.search(text)
    if day:
        text = (text[:day.start()] + text[day.end():]).strip()
    if _CALENDAR.search(text) or re.search(r"(?:^| )(?:never|next|later|अब|नही|no)(?: |$)|\d:\d|[0-9] *(?:am|pm)\b", text):
        return None
    return "payment", text, bool(day and day["ago"])


def payment(text, name):
    for alias in sorted(names(name), key=len, reverse=True):
        item = rf"(?:the |my )?{re.escape(alias)}(?: (?:ka |का )?{BILL})?"
        match = re.fullmatch(rf"(?:(?:i )?paid {item}|{item} {PAST})(?: (.+))?", text)
        if match:
            raw = match[1] or ""
            if raw and not re.search(r"\d", raw):
                return None
            if not raw:
                return MISSING
            if len(re.findall(r"\d", raw)) >= 12:
                return NUMBER
            value = amount(raw)
            return INVALID if value is None else value


def choose(dues, today):
    """One automatic date, or the alternatives that need the owner's choice."""
    opened = [row for row in dues if row[1].date() <= today]
    coming = next((row for row in dues if row[1].date() > today), None)
    if len(opened) > 1:
        return None, opened
    if opened:
        if coming and coming[1].date() - today < today - opened[0][1].date():
            return None, opened + [coming]
        return opened[0], []
    # Frequent bills can make a duplicate look like payment for the following period.
    threshold = today + timedelta(days=14)
    if coming and (coming[1].date() > threshold or len(dues) > 1 and dues[1][1].date() <= threshold):
        return None, [row for row in dues if row[1].date() == coming[1].date()]
    return coming, []


class Vittiya(Tracker):
    domain = "vittiya"
    failed = "That did not work. Check /bills before trying again."
    prefix = "bi/undo/"
    undo_call = "undo_bill_payment(%s,%s,%s)"

    @staticmethod
    def installed(conn):
        return conn.execute("SELECT to_regprocedure('beta.bills(bigint,bigint)') IS NOT NULL").fetchone() == (True,)

    def bills(self):
        return self.sql("bills(%s,%s)").fetchall()

    def meant(self, text, now):
        found = read(text, now)
        if not found or text.casefold().startswith("/bills"):
            return found
        choices = getattr(self.review, "choices", None)
        if self.waiting(now) or (choices and choices.waits(text, now.timestamp(), 1000)):
            return None
        if not self.enabled():
            return ("off", found[0]) if _BILLS.search(text.rstrip("?.!। ")) and found[0] != "stop" and not WEEKDAY.search(text) else None
        if found == ("which",):
            return found
        what, name, *rest = found
        if what in ("show", "track"):
            return found
        for bill, title, _ in sorted(self.bills(), key=lambda row: -len(row[1])):
            if what == "payment":
                value = payment(name, title)
                if value is not None:
                    return what, bill, title, value, rest[0]
            elif key(name) == key(title):
                return what, bill, title

    def beside(self, text, now):
        found = self.meant(text, now)
        return found is not None and found[0] != "track"

    def message(self, request, text, m, now):
        found = self.meant(text, now)
        if found:
            sent = datetime.fromtimestamp(m["date"], IST).date()
            return self.answered(request, now, lambda: self.reply_to(found, sent, now.astimezone(IST).date()),
                                 "area/bills" if found[0] in ("show", "total") or found == ("off", "show") or found == ("off", "total") else None)

    def reply_to(self, found, sent, today):
        what, *rest = found
        if what == "show":
            return (self.summary(today, *rest) if self.enabled() else OFF), None
        if what == "off":
            return ASK_ON, None
        if what == "which":
            return WHICH, None
        if what == "track":
            return self.track(rest[0], today)
        if what == "total":
            return self.totals(today.year, rest[0]), None
        if what == "stop":
            self.sql("stop_bill(%s,%s,%s)", rest[0])
            return f"{rest[1]} is no longer tracked. Its payments and schedule stay.", None
        bill, name, value, yesterday = rest
        if isinstance(value, str):
            return value, None
        paid_on = sent - timedelta(days=yesterday)
        dates = self.open_dates(None).get(bill, [])
        due, options = choose(dates, today)
        if due:
            return "record", bill, name, *due, paid_on, value
        if not options:
            return f"No unpaid date for {name}. Check /rules. Nothing was saved.", None
        return self.pick(bill, name, paid_on, value, options)

    def pick(self, bill, name, paid_on, value, options):
        question = "Which one did you pay?" if len(options) > 1 else "Is this payment for the next date?"
        rows = [[(due_text(day), ("bill", "record", bill, name, oid, day, paid_on, value))] for oid, day in options[:8]]
        if len(options) > 8:
            rows += [[("More dates", ("bill", "more", bill, name, paid_on, value, options[8:]))]]
        return f"{name} · {money(value)} · {question}", rows + [[("Don’t save", ("bill", "no"))]]

    def record(self, request, now, bill, name, occurrence, due, paid_on, value):
        saved, = self.sql("pay_bill(%s,%s,%s,%s,%s,%s,%s,%s)", request, bill, occurrence, paid_on, value, due).fetchone()
        if not saved:
            return CHANGED, None
        paid = f"paid {when(paid_on, now.astimezone(IST).date())} · {money(value)}" if value else "nothing to pay"
        return f"Saved: {name} · due {due_text(due)} · {paid}.", saved

    @staticmethod
    def done(name, day, value, now):
        return f"{name} · due {day_text(day)} · {money(value)}."

    def track(self, name, today):
        from dincharya.daily_choices import named
        if not 1 <= len(name) <= 40:
            return "Use a bill name of 1 to 40 letters.", None
        name = name[:1].upper() + name[1:]
        known = next((row for row in self.bills() if key(row[1]) == key(name)), None)
        matches = [rule for rule in self.review.active_rules() if any(named(rule[2], word) for word in names(name))]
        if known and any(rule[0] in known[2] for rule in matches):
            return f"{name} already has a schedule. Change it in /rules.", None
        if not matches:
            return ("A bill needs a schedule for its due dates. Send this first: Remind me to pay the "
                    f"{name.lower()} bill on the 5th of every month at 9 AM"), None
        if len(matches) > 1:
            return self.links(name, matches)
        return self.preview(name, matches[0], today)

    def links(self, name, matches):
        rows = [[(f"{row[2]} · {self.review.repeat_text(row)}", ("bill", "link", name, row[0]))] for row in matches[:8]]
        if len(matches) > 8:
            rows.append([("More schedules", ("bill", "links", name, matches[8:]))])
        question = f"Which schedule belongs to {name}?"
        if any(len(row[0][0]) > 40 for row in rows):
            question += "\n" + "\n".join(f"{i}. {ui.label(row[0][0], 200)}" for i, row in enumerate(rows, 1))
        return question, rows

    def preview(self, name, row, today):
        if not row:
            return OUTCOMES["gone"], None
        days = [day for day, in self.sql("bill_dates(%s,%s,%s)", row[0]).fetchall()]
        last = max((day for day in days if day < today), default=None)
        first = min((day for day in days if day >= today), default=None)
        if not first and not last:
            return "This schedule has no due dates in view. Check /rules.", None
        options = []
        if first:
            options.append(("Save", ("bill", "save", name, row[0], first)))
        if last:
            options.append((f"Save, {day_text(last)} is still open", ("bill", "save", name, row[0], last)))
        options.append(("Don’t save", ("bill", "no")))
        return (f"Bill: {name} · {ui.label(row[2], 60)} · {self.review.repeat_text(row)}. First due date: {day_text(first or last)}. Earlier unpaid dates stay open if re-linked.",
                ui.rows_of(options, 2))

    def act(self, request, answer, m, now):
        def reply():
            if not self.enabled():
                return OFF, None
            what, *rest = answer
            if what == "record":
                return answer
            if what == "more":
                return self.pick(*rest)
            if what == "links":
                return self.links(*rest)
            if what == "link":
                name, rule = rest
                row = next((r for r in self.review.active_rules() if r[0] == rule), None)
                return self.preview(name, row, now.astimezone(IST).date())
            if what == "save":
                return OUTCOMES[self.sql("save_bill(%s,%s,%s,%s,%s)", *rest).fetchone()[0]], None
            return NO, None
        return self.answered(request, now, reply)

    def open_dates(self, last):
        result = {}
        for bill, occurrence, starts, paid, _ in self.sql("bill_dues(%s,%s,coalesce(%s::date,'infinity'::date))", last).fetchall():
            if not paid:
                result.setdefault(bill, []).append((occurrence, starts.astimezone(IST)))
        return result

    def paid(self, year):
        """Rows of (bill, name, number of payments, paise)."""
        return self.sql("bill_totals(%s,%s,%s::integer)", year).fetchall()

    def totals(self, year, only=None):
        lines = [f"{name}: {count} paid · {money(value)}" for bill, name, count, value in self.paid(year) if only is None or bill == only]
        return "\n".join([f"Paid in {year}", *(lines or ["No payments."])])

    def standing(self, today):
        """(every unpaid date up to today, the next one of each bill within 31 days), as (bill, name, occurrence, date)."""
        dates = self.open_dates(today + timedelta(days=31))
        opened, coming = [], []
        for bill, name, _ in self.bills():
            rows = [(bill, name, occurrence, day) for occurrence, day in dates.get(bill, [])]
            opened += [row for row in rows if row[3].date() <= today]
            coming += [row for row in rows if row[3].date() > today][:1]
        return opened, coming

    def summary(self, today, year):
        if year:
            return ui.fit(self.totals(year))
        opened, coming = self.standing(today)
        opened = [f"{name} · was due {due_text(day)}" for _, name, _, day in opened]
        coming = [f"{name} · due {due_text(day)}" for _, name, _, day in coming]
        return ui.fit("\n\n".join(["\n".join(["Open", *(opened or ["None."])]),
                                   "\n".join(["Coming", *(coming or ["None."])]), self.totals(today.year)]))

    def morning_line(self, now):
        if not self.enabled():
            return ""
        today = now.astimezone(IST).date()
        dues = self.open_dates(today + timedelta(days=1))
        items = []
        for bill, name, _ in self.bills():
            if dues.get(bill):
                day = dues[bill][0][1].date()
                about = f"open since {day_text(day)}" if day < today else f"due {when(day, today)}"
                items.append(f"{name} {about}")
        return ui.label("Bills: " + " · ".join(items), 250) if items else ""

    def done_note(self, title, starts):
        if self.enabled():
            for bill, _, due, paid, schedule in self.sql("bill_dues(%s,%s,%s)", starts.astimezone(IST).date()).fetchall():
                if due == starts and schedule == title and not paid:
                    name = next(row[1] for row in self.bills() if row[0] == bill)
                    return f" The bill is still open. When it is paid, send: Paid {name.lower()} bill and the amount."
        return ""
