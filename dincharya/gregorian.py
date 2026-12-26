"""Validated version-one Gregorian recurrence and bounded calendar projection."""
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, timedelta

from dincharya import telegram_ui as ui


INTERVAL_LIMITS = {"day": 3660, "week": 520, "month": 120, "year": 100}
MAX_COUNT = 10_000
MAX_WINDOW_DAYS = 400
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
ORDINALS = {1: "first", 2: "second", 3: "third", 4: "fourth", 5: "fifth", -1: "last"}


@dataclass(frozen=True)
class GregorianRecurrence:
    anchor: date
    unit: str
    interval: int = 1
    weekdays: tuple[int, ...] = ()
    month_days: tuple[int, ...] = ()
    ordinal_weekdays: tuple[tuple[int, int], ...] = ()
    last_day: bool = False
    invalid_date: str | None = None
    until: date | None = None
    count: int | None = None

    def __post_init__(self):
        if type(self.anchor) is not date or not 1 <= self.anchor.year <= 9999:
            raise ValueError("Give a valid start date.")
        if type(self.unit) is not str or self.unit not in INTERVAL_LIMITS:
            raise ValueError("Choose days, weeks, calendar months or years.")
        if type(self.interval) is not int or not 1 <= self.interval <= INTERVAL_LIMITS[self.unit]:
            raise ValueError(f"The interval must be between 1 and {INTERVAL_LIMITS[self.unit]} {self.unit}s.")
        if type(self.last_day) is not bool:
            raise ValueError("Choose last calendar day explicitly.")
        if self.until is not None and (type(self.until) is not date or self.until < self.anchor):
            raise ValueError("The end date must be on or after the start date.")
        if self.count is not None and (type(self.count) is not int or not 1 <= self.count <= MAX_COUNT):
            raise ValueError(f"The number of times must be between 1 and {MAX_COUNT}.")
        if self.count is not None and self.until is not None:
            raise ValueError("Give either an end date or a number of times, not both.")
        for field, values, valid in (
            ("weekdays", self.weekdays, lambda x: type(x) is int and 0 <= x <= 6),
            ("month_days", self.month_days, lambda x: type(x) is int and 1 <= x <= 31),
            ("ordinal_weekdays", self.ordinal_weekdays,
             lambda x: (type(x) is tuple and len(x) == 2 and type(x[0]) is int and x[0] in ORDINALS
                        and type(x[1]) is int and 0 <= x[1] <= 6)),
        ):
            if type(values) is not tuple or any(not valid(value) for value in values):
                raise ValueError("Give valid days for this repeat.")
            object.__setattr__(self, field, tuple(sorted(set(values))))
        monthly_selectors = bool(self.month_days or self.ordinal_weekdays or self.last_day)
        if (self.unit != "week" and self.weekdays) or (self.unit != "month" and monthly_selectors):
            raise ValueError("Use weekday names with weeks, and dates or phrases such as last Friday with months.")
        needs_policy = (
            self.unit == "month" and (any(day >= 29 for day in self.month_days)
                                      or (not monthly_selectors and self.anchor.day >= 29))
            or self.unit == "year" and (self.anchor.month, self.anchor.day) == (2, 29)
        )
        if needs_policy and self.invalid_date not in ("clamp", "skip"):
            raise ValueError("Some months or years don’t have that date. Add clamp to month end or skip invalid dates.")
        if not needs_policy and self.invalid_date is not None:
            raise ValueError("Clamp to month end and skip invalid dates only apply to a date some months don’t have.")
        if self.first() is None:
            raise ValueError("No date matches this repeat before it ends.")

    def as_payload(self):
        return {
            "version": 1, "anchor": self.anchor.isoformat(), "unit": self.unit, "interval": self.interval,
            "weekdays": list(self.weekdays), "month_days": list(self.month_days),
            "ordinal_weekdays": [list(pair) for pair in self.ordinal_weekdays], "last_day": self.last_day,
            "invalid_date": self.invalid_date, "until": self.until.isoformat() if self.until else None,
            "count": self.count,
        }

    @classmethod
    def from_payload(cls, value):
        if value["version"] != 1:
            raise ValueError("Unsupported Gregorian recurrence version.")
        return cls(
            date.fromisoformat(value["anchor"]), value["unit"], value["interval"], tuple(value["weekdays"]),
            tuple(value["month_days"]), tuple(tuple(pair) for pair in value["ordinal_weekdays"]),
            value["last_day"], value["invalid_date"], date.fromisoformat(value["until"]) if value["until"] else None,
            value["count"],
        )

    def summary(self, clock=None):
        """The rule in plain words, such as "Every Mon, Wed and Fri at 7:00 PM, until 30 June 2028"."""
        n, every = self.interval, "Every " + (f"{self.interval} " if self.interval > 1 else "")
        days, extra = self.weekdays or (self.anchor.weekday(),), ""
        if self.unit == "week":
            names = (WEEKDAYS[days[0]] if len(days) == 1 else
                     ui.words(WEEKDAYS[i][:3] for i in days))
            cadence = (f"{every}weeks on {names}" if n > 1 else "Every day" if len(days) == 7 else
                       "Every weekday (Mon to Fri)" if days == (0, 1, 2, 3, 4) else every + names)
        else:
            cadence = every + self.unit + ("s" if n > 1 else "")
        if self.unit == "month":
            selectors = [ui.nth(day) for day in self.month_days or
                         (() if self.ordinal_weekdays or self.last_day else (self.anchor.day,))]
            selectors.extend(f"{ORDINALS[k]} {WEEKDAYS[w]}" for k, w in self.ordinal_weekdays)
            cadence += " on the " + ui.words(selectors + ["last day"] * self.last_day)
            extra = {"clamp": ", or the last day of a shorter month", "skip": ", skipping months without that date"}.get(self.invalid_date, "")
        if self.unit == "year":
            cadence += f" on {self.anchor.day} {self.anchor:%b}"
            extra = {"clamp": ", or 28 Feb in other years", "skip": ", in leap years only"}.get(self.invalid_date, "")
        text = cadence + (f" at {ui.clock(clock)}" if clock else "") + extra
        if n > 1 or self.count:
            text += f", from {ui.long_day(self.anchor)}"
        if self.until:
            text += f", until {ui.long_day(self.until)}"
        return text + (f", {self.count} time{'s' if self.count != 1 else ''} in total" if self.count else "")

    def _period(self, day):
        if self.unit == "day":
            return (day - self.anchor).days // self.interval
        if self.unit == "week":
            return ((day - self.anchor).days + self.anchor.weekday()) // (7 * self.interval)
        if self.unit == "month":
            return ((day.year - self.anchor.year) * 12 + day.month - self.anchor.month) // self.interval
        return (day.year - self.anchor.year) // self.interval

    def _days(self, period):
        step = period * self.interval
        if self.unit in ("day", "week"):
            base = self.anchor.toordinal()
            ordinals = (base + step,) if self.unit == "day" else (
                base - self.anchor.weekday() + step * 7 + weekday
                for weekday in self.weekdays or (self.anchor.weekday(),)
            )
            return tuple(date.fromordinal(n) for n in ordinals if 1 <= n <= date.max.toordinal())
        if self.unit == "month":
            year, month = divmod((self.anchor.year - 1) * 12 + self.anchor.month - 1 + step, 12)
            year, month = year + 1, month + 1
        else:
            year, month = self.anchor.year + step, self.anchor.month
        if year > date.max.year:
            return ()
        first_weekday, last = monthrange(year, month)
        day_numbers = set(self.month_days)
        if not (day_numbers or self.ordinal_weekdays or self.last_day):
            day_numbers.add(self.anchor.day)
        if self.last_day:
            day_numbers.add(last)
        for ordinal, weekday in self.ordinal_weekdays:
            day = (last - (first_weekday + last - 1 - weekday) % 7 if ordinal == -1
                   else 1 + (weekday - first_weekday) % 7 + (ordinal - 1) * 7)
            if day <= last:
                day_numbers.add(day)
        if self.invalid_date == "clamp":
            day_numbers = {min(day, last) for day in day_numbers}
        return tuple(date(year, month, day) for day in sorted(day_numbers) if day <= last)

    def _eligible(self, first, last):
        last = min(self.until or last, last)
        if first > last:
            return
        # Count limits are measured from the original anchor. The ordinal is consumed
        # by the scheduled date even if an exception later skips or moves it.
        period = 0 if self.count is not None else max(0, self._period(first))
        remaining = self.count
        for index in range(period, self._period(last) + 1):
            for candidate in self._days(index):
                if not self.anchor <= candidate <= last:
                    continue
                if candidate >= first:
                    yield candidate
                if remaining is not None:
                    remaining -= 1
                    if not remaining:
                        return

    def first(self, on_or_after=None):
        return next(self._eligible(max(self.anchor, on_or_after or self.anchor), date.max), None)

    def dates(self, first, last):
        if type(first) is not date or type(last) is not date or not 0 <= (last - first).days <= MAX_WINDOW_DAYS:
            raise ValueError("Give an inclusive projection window of at most 401 local dates.")
        return tuple(self._eligible(max(first, self.anchor), last))
