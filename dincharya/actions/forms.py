"""The fields of the app's forms: what they may hold, and the way from and to a saved schedule. Nothing here reads a database."""
from dataclasses import replace
from datetime import date, datetime, timedelta
import re
from uuid import UUID

from dincharya import telegram_ui as ui
from dincharya.actions import Invalid, Refused
from dincharya.daily_review import IST, endless, recurrence_text
from dincharya.gregorian import GregorianRecurrence
from dincharya.lunar_intent import FIELDS, printable
from dincharya.recurring_intent import GREGORIAN_LABEL

UNITS = {"daily": "day", "weekly": "week", "monthly": "month", "yearly": "year"}
LUNAR = {"lunar_monthly": "monthly", "lunar_yearly": "annual"}
MONTHS = tuple(FIELDS["month"])
CHOICES = {"language": ("en", "hi", "hinglish"), "lunar_convention": ("purnimanta", "amanta"), "intercalation": ("ordinary", "adhika", "both"),
           "two_days": ("review", "first", "last"), "birth_basis": ("instant", "sunrise")}
STORED = {"morning_message": "morning_message", "reminders_before": "reminder_offsets", "usual_minutes": "default_duration", "two_days": "repeat_policy",
          "language": "language", "lunar_convention": "lunar_convention", "intercalation": "intercalation", "birth_basis": "birth_basis"}
PARTS = {"routines": "arogya", "bills": "vittiya"}


# -- single fields ------------------------------------------------------------------------------------------------------------
def only(fields, *names, where=""):
    extra = sorted(set(fields) - set(names))
    if extra:
        raise Invalid(f"{where}{extra[0]} is not known here")


def key(fields, name):
    try:
        if str(UUID(fields[name])) == fields[name]:
            return fields[name]
    except (KeyError, TypeError, ValueError, AttributeError):
        pass
    raise Invalid(f"{name} must be a UUID")


def whole(value, name, first, last):
    if type(value) is not int or not first <= value <= last:
        raise Invalid(f"{name} must be a number from {first} to {last}")
    return value


def one_of(value, name, allowed):
    if not isinstance(value, str) or value not in allowed:
        raise Invalid(f"{name} must be one of " + ", ".join(allowed))
    return value


def day(value, name):
    try:
        if re.fullmatch(r"\d{4}-\d\d-\d\d", value, re.A):
            return date.fromisoformat(value)
    except (TypeError, ValueError):
        pass
    raise Invalid(f"{name} must be a date like 2027-02-09")


def clock(value, name="time"):
    if not isinstance(value, str) or not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value, re.A):
        raise Invalid(f"{name} must be a time like 07:30")
    return value


def instant(fields, name):
    try:
        value = datetime.fromisoformat(fields[name])
        if value.tzinfo is not None and 2000 <= value.year <= 2100:
            return value.astimezone(IST).isoformat()
    except (KeyError, TypeError, ValueError, OverflowError):
        pass
    raise Invalid(f"{name} must be a time with its offset")


def reminders(value, name="reminders_before"):
    if not isinstance(value, list) or len(value) > 9 or any(type(n) is not int or not 0 <= n <= 10080 for n in value):
        raise Invalid(f"{name} must be at most nine numbers from 0 to 10080")
    return sorted(set(value))


def title(value):
    value = value.strip() if isinstance(value, str) else ""
    if not 1 <= len(value) <= 80 or not printable(value):
        raise Invalid("title must be a text of 1 to 80 characters")
    return value


# -- a schedule ---------------------------------------------------------------------------------------------------------------
def repeat(value):
    """The clean form of `repeat`. What no calendar can hold is refused here, with the calendar's own words."""
    if not isinstance(value, dict):
        raise Invalid("repeat must be an object")
    kind = one_of(value.get("kind"), "repeat.kind", ("once", *UNITS, *LUNAR))
    if kind == "once":
        only(value, "kind", "date", where="repeat.")
        return dict(kind=kind, date=str(day(value.get("date"), "repeat.date")))
    if kind in LUNAR:
        only(value, "kind", "tithi", "paksha", "months", "two_days", "convention", "month", where="repeat.")
        clean = dict(kind=kind, tithi=whole(value.get("tithi"), "repeat.tithi", 1, 15), paksha=one_of(value.get("paksha"), "repeat.paksha", ("shukla", "krishna", "both")))
        if kind == "lunar_yearly":
            clean["month"] = one_of(value.get("month"), "repeat.month", MONTHS)
        for name, allowed in (("months", CHOICES["intercalation"]), ("two_days", CHOICES["two_days"]), ("convention", CHOICES["lunar_convention"])):
            if value.get(name) is not None:
                clean[name] = one_of(value[name], f"repeat.{name}", allowed)
        return clean
    mine = {"daily": (), "weekly": ("weekdays",), "monthly": ("days", "last_day", "ordinals", "short_months"), "yearly": ("short_months",)}[kind]
    only(value, "kind", "interval", "from", "until", "count", *mine, where="repeat.")
    given = {name: content for name, content in value.items() if content is not None}
    clean = dict(kind=kind)
    if given.get("interval", 1) != 1:
        clean["interval"] = given["interval"]
    for name in ("weekdays", "days"):
        if name in given:
            if not isinstance(given[name], list):
                raise Invalid(f"repeat.{name} must be a list")
            clean[name] = sorted({whole(n, f"repeat.{name}", 1, 7 if name == "weekdays" else 31) for n in given[name]})
    if "ordinals" in given:
        try:
            clean["ordinals"] = [dict(nth=one["nth"], weekday=whole(one["weekday"], "repeat.ordinals", 1, 7)) for one in given["ordinals"]]
        except (TypeError, KeyError):
            raise Invalid("repeat.ordinals must be a list of nth and weekday") from None
    for name in ("from", "until"):
        if name in given:
            clean[name] = str(day(given[name], f"repeat.{name}"))
    for name in ("count", "last_day", "short_months"):
        if name in given and given[name] is not False:
            clean[name] = given[name]
    if kind == "weekly" and not clean.get("weekdays"):
        raise Invalid("repeat.weekdays must name at least one day")
    if kind == "monthly" and not any(clean.get(name) for name in ("days", "ordinals", "last_day")):
        raise Invalid("repeat needs days, ordinals or last_day")
    if kind == "yearly" and "from" not in clean:
        raise Invalid("repeat.from must be the day of the year")
    leap = clean.get("from", "")[5:] == "02-29"
    if "short_months" in clean and not (kind == "yearly" and leap or any(n >= 29 for n in clean.get("days", ()))):
        del clean["short_months"]
    try:
        recurrence(clean, date(2024, 1, 1))
    except (ValueError, TypeError) as problem:
        raise Invalid(f"repeat: {problem}") from None
    return clean


def recurrence(form, earliest):
    """A clean Gregorian `repeat` as the calendar's rule. Without `from` it starts with the next possible date."""
    made = GregorianRecurrence(
        anchor=date.fromisoformat(form["from"]) if "from" in form else earliest, unit=UNITS[form["kind"]], interval=form.get("interval", 1),
        weekdays=tuple(n - 1 for n in form.get("weekdays", ())), month_days=tuple(form.get("days", ())),
        ordinal_weekdays=tuple((one["nth"], one["weekday"] - 1) for one in form.get("ordinals", ())), last_day=form.get("last_day", False),
        invalid_date=form.get("short_months"), until=date.fromisoformat(form["until"]) if "until" in form else None, count=form.get("count"))
    return made if "from" in form else replace(made, anchor=replace(made, interval=1, until=None, count=None).first())


def request(name, at, form, now, *, duration=None, offsets=None):
    """A form as an already read schedule request, the shape of `beta_preview.preview`. `offsets` None: those of Settings."""
    local = now.astimezone(IST)
    earliest = local.date() + timedelta(days=at <= f"{local:%H:%M}")
    if form["kind"] == "once":
        start, rule = date.fromisoformat(form["date"]), dict(frequency="once")
        if start < earliest:
            raise Refused("past", "That time is over. Choose a later one.")
    else:
        made = recurrence(form, earliest)
        start = made.first(earliest)
        if start is None:
            raise Refused("past", "No date of this repeat is left.")
        plain = made.interval == 1 and not made.until and not made.count and made.invalid_date is None and (made.unit in ("day", "year") or made.unit == "week" and len(made.weekdays) == 1)
        rule = dict(frequency=form["kind"]) if plain else dict(frequency="gregorian", gregorian=made.as_payload(), summary=made.summary())
    activity = dict(title=name, timezone="Asia/Kolkata", start_time=at, explicit_offsets=offsets is not None, explicit_point=False,
                    recurrence_rule=dict(calendar_system="gregorian", interval_count=1, start_date=start.isoformat(), **rule))
    if duration is not None:
        activity["duration_minutes"] = duration
    return dict(activity=activity, offset_minutes=list(offsets or ()))


# -- from a saved schedule (beta.rule_facts) ------------------------------------------------------------------------------------
def form_of(facts):
    """A saved schedule as `repeat`. None for a lunar one of an older kind, which the form cannot show."""
    kind, lunar, spec = facts["frequency"], facts["lunar"], facts["gregorian"]
    if facts["is_lunar"]:
        if not lunar or not lunar["ordinals"]:
            return None
        first = lunar["ordinals"][0]
        form = dict(kind="lunar_monthly" if lunar["frequency"] == "monthly" else "lunar_yearly", tithi=(first - 1) % 15 + 1,
                    paksha="both" if len(lunar["ordinals"]) > 1 else "shukla" if first <= 15 else "krishna", months=lunar["intercalation"],
                    two_days=lunar["repeated"], convention=lunar["convention"])
        return form | (dict(month=lunar["month"]) if lunar["month"] else {})
    start = date.fromisoformat(facts["starts"])
    if kind == "once":
        return dict(kind=kind, date=str(start))
    if kind != "gregorian":
        leap = kind == "yearly" and (start.month, start.day) == (2, 29)         # the plain yearly rule waits for the next leap year
        return {"kind": kind, **({"weekdays": [start.isoweekday()]} if kind == "weekly" else {}), "from": str(start), **({"short_months": "skip"} if leap else {})}
    form = {"kind": {unit: name for name, unit in UNITS.items()}[spec["unit"]], "from": spec["anchor"]}
    anchor = date.fromisoformat(spec["anchor"])
    if spec["interval"] != 1:
        form["interval"] = spec["interval"]
    if spec["unit"] == "week":
        form["weekdays"] = [n + 1 for n in spec["weekdays"]] or [anchor.isoweekday()]
    if spec["unit"] == "month":
        days = spec["month_days"] or ([] if spec["ordinal_weekdays"] or spec["last_day"] else [anchor.day])
        form |= (dict(days=days) if days else {}) | (dict(last_day=True) if spec["last_day"] else {})
        if spec["ordinal_weekdays"]:
            form["ordinals"] = [dict(nth=nth, weekday=weekday + 1) for nth, weekday in spec["ordinal_weekdays"]]
    for name, stored in (("until", "until"), ("count", "count"), ("short_months", "invalid_date")):
        if spec[stored] is not None:
            form[name] = spec[stored]
    return form


def shape(facts, *, planned=False):
    """One side of a preview. `planned`: with its first dates."""
    at, start = datetime.strptime(facts["time"], "%H:%M").time(), date.fromisoformat(facts["starts"])
    lunar, dates = facts["lunar"], []
    if facts["is_lunar"]:
        from dincharya.daily_live import lunar_repeat
        ordinals = lunar["ordinals"] if lunar else ()
        words = f"{lunar_repeat(lunar['frequency'], (ordinals[0] - 1) % 15 + 1, lunar['month'], paksha='both' if len(ordinals) > 1 else 'shukla' if ordinals[0] <= 15 else 'krishna')} at {ui.clock(at)}" if ordinals else f"Lunar dates at {ui.clock(at)}"
        dates, ends = facts.get("dates") or [], False
    else:
        rule = dict(frequency=facts["frequency"], gregorian=facts["gregorian"])
        words, days = recurrence_text(rule, start, at)
        words, ends = words.removesuffix(GREGORIAN_LABEL) or ui.timing(start, at), not endless(rule)
        dates = [datetime.combine(one, at, IST).isoformat() for one in days or [start]]
    side = dict(title=facts["title"], repeat=form_of(facts), repeat_text=words, time=facts["time"], duration_minutes=facts["duration"], reminders_before=facts["offsets"])
    if planned:
        dates = [datetime.fromisoformat(one).astimezone(IST).isoformat() for one in dates]
        side |= dict(first=dates[0] if dates else None, dates=dates, endless=not ends)
    return side


# -- settings -----------------------------------------------------------------------------------------------------------------
def settings(value):
    if not isinstance(value, dict) or not value:
        raise Invalid("values must name at least one setting")
    only(value, *STORED, "parts", where="values.")
    clean = {}
    for name, content in value.items():
        if name == "parts":
            if not isinstance(content, dict) or not content or any(type(on) is not bool for on in content.values()):
                raise Invalid("values.parts must name parts with true or false")
            only(content, *PARTS, where="values.parts.")
        elif name == "usual_minutes":
            content = content if content in (None, "none") else whole(content, "values.usual_minutes", 1, 1440)
        elif name == "reminders_before":
            content = content if content is None else reminders(content, "values.reminders_before")
        elif name == "morning_message":
            content = content if content is None else clock(content, "values.morning_message")
        elif content is not None:
            content = one_of(content, f"values.{name}", CHOICES[name])
        clean[name] = content
    return clean


def settings_shown(stored):
    """The stored settings under the names of the app."""
    found = {name: stored.get(field) for name, field in STORED.items()}
    found["language"] = found["language"] or "en"
    if "default_duration" in stored and stored["default_duration"] is None:
        found["usual_minutes"] = "none"
    if found["reminders_before"] is not None:
        found["reminders_before"] = list(found["reminders_before"])
    return found | dict(parts={name: domain in stored.get("enabled_domains", ()) for name, domain in PARTS.items()})
