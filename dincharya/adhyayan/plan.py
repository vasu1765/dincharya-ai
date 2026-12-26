"""Study plan allocator (`civil.v1`): one Gregorian weekly rule per plan. Pure: clock and settings are supplied."""
from dataclasses import dataclass, replace
from datetime import date, timedelta

from dincharya.gregorian import GregorianRecurrence, MAX_WINDOW_DAYS, WEEKDAYS
from dincharya.lunar_intent import Clarify

VERSION = "civil.v1"
LABEL = 80


@dataclass(frozen=True)
class PlanDraft:
    title: str
    rule: GregorianRecurrence
    clock: str
    duration: int
    weekly_minutes: int
    first_week_minutes: int
    first_dates: tuple
    sessions: int | None      # None when the plan runs past the 400-day projection
    last: date | None

    def schedule(self, offsets=None):
        """The plan as an already parsed schedule request (the shape of `parse_gregorian`), so preview, conflicts, approval
        and reminders stay the existing ones. `offsets` None leaves reminders to the owner's preference."""
        return {"activity": dict(
            title=self.title, timezone="Asia/Kolkata", start_time=self.clock, duration_minutes=self.duration,
            explicit_offsets=offsets is not None, explicit_point=False, recurrence_rule={
                "calendar_system": "gregorian", "frequency": "gregorian", "interval_count": 1, "start_date": self.rule.anchor.isoformat(),
                "gregorian": self.rule.as_payload(), "summary": self.rule.summary()}), "offset_minutes": list(offsets or ())}


def label(goal):
    """(calendar title, whether it was shortened)."""
    full = "Study: " + goal
    return (full, False) if len(full) <= LABEL else (full[:LABEL - 1].rstrip() + "…", True)


def build(goal, weekdays, clock, duration, now, *, start=None, until=None, count=None):
    """`now` is the local time (IST). A session whose start has passed today moves the start to the next eligible day."""
    if until is not None and count is not None:
        raise Clarify("Give either an end date or a number of sessions.")
    if until is None and count is None:
        raise Clarify("When should this plan end? For example, until 30 June 2028 or for 12 sessions.")
    earliest = now.date() + timedelta(days=clock <= now.strftime("%H:%M"))
    anchor = max(start or earliest, earliest)
    if until is not None and until < anchor:
        raise Clarify("The end date is before the first possible session.")
    if anchor > now.date() + timedelta(days=3660):
        raise Clarify("The first session is too far away. Choose a start within ten years.")
    weekdays = tuple(sorted(set(weekdays)))
    try:
        rule = GregorianRecurrence(anchor, "week", 1, weekdays, until=until, count=count)
        rule = replace(rule, anchor=rule.first())       # the plan starts on its first session
        first = rule.anchor
        window = rule.dates(first, first + timedelta(days=MAX_WINDOW_DAYS))
    except ValueError as error:
        raise Clarify(str(error)) from None
    complete = until is not None and until <= first + timedelta(days=MAX_WINDOW_DAYS) or count is not None and len(window) == count
    monday = first - timedelta(days=first.weekday())
    return PlanDraft(label(goal)[0], rule, clock, duration, len(weekdays) * duration,
                     duration * sum(day < monday + timedelta(days=7) for day in window), window[:3],
                     len(window) if complete else None, window[-1] if complete else until)


def moved(rule, clock, now, *, swap=None):
    """(weekdays, start, until, remaining count) of a current rule at `clock` after `swap=(from, to)`. Sessions that have
    started, today's included, keep their count, and a plan that has not begun keeps its start."""
    days = set(rule.weekdays or (rule.anchor.weekday(),))
    if swap:
        old, new = swap
        if old not in days:
            raise Clarify(f"This plan has no session on {WEEKDAYS[old]}.")
        if new in days:
            raise Clarify(f"This plan already has a session on {WEEKDAYS[new]}.")
        days = days - {old} | {new}
    today = now.date()
    if clock <= now.strftime("%H:%M") and today >= rule.anchor and rule.dates(today, today):
        today += timedelta(days=1)
    remaining = None
    if rule.count is not None:
        used = 0
        day = rule.anchor
        while day < today:                       # bounded by the plan's own count
            last = min(day + timedelta(days=MAX_WINDOW_DAYS), today - timedelta(days=1))
            found = len(rule.dates(day, last))
            used += found
            if used >= rule.count:
                break
            day = last + timedelta(days=1)
        remaining = rule.count - used
        if remaining < 1:
            raise Clarify("This plan has no remaining sessions.")
    return tuple(sorted(days)), max(rule.anchor, today), rule.until, remaining


def outside_windows(weekdays, clock, duration, windows):
    """Weekdays whose session does not fit any of the owner's study windows. No windows means no limit."""
    start = int(clock[:2]) * 60 + int(clock[3:])

    def minutes(value):
        return int(value[:2]) * 60 + int(value[3:])

    return tuple(day for day in weekdays if windows and not any(
        day in days and minutes(first) <= start and start + duration <= minutes(last) for days, first, last in windows))
