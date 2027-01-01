"""A whole month of Panchang for the app, in one calculation. HistoricalPanchang stays as the owner approved it; `at_sunrise` repeats its rule for
the Tithi at sunrise, and tests/test_historical_panchang.py compares both."""
from datetime import datetime, timedelta
import json

from dincharya.delhi_sun import agreed_times, sunsets
from dincharya.historical_intent import civil_start
from dincharya.historical_panchang import HistoricalPanchang
from prototypes.panchang.astronomy import Astronomy, Unsupported
from prototypes.panchang.guarded import MODELS, REFERENCE_PATH, delhi_observations, development_profile, edge_window, publisher_endpoints
from prototypes.panchang.recurrence import DATE_GUARD_SECONDS


class MonthPanchang(HistoricalPanchang):
    @staticmethod
    def references():
        """(the file, the published Tithi at sunrise by date, the published Tithi changes)."""
        reference_bytes = REFERENCE_PATH.with_name("historical-references.json").read_bytes()
        primary = [r for r in json.loads(reference_bytes)["observations"] if r["use"] == "delhi_civil_and_geocentric"]
        observed = dict(delhi_observations())
        observed.update({r["day"]: r["sunrise_ordinal"] for r in primary})
        return reference_bytes, observed, publisher_endpoints() + tuple((r["entering"], r["transition"]) for r in primary)

    @staticmethod
    def at_sunrise(astronomy, day, dawns, transitions, observed, endpoints):
        """The Tithi at sunrise, or None when it changes too close to sunrise or a publication differs."""
        sunrise_ordinals = {astronomy.tithi_at(dawn) for dawn in dawns}
        sunrise = next(iter(sunrise_ordinals)) if len(sunrise_ordinals) == 1 else None
        if sunrise is not None and observed.get(day.isoformat(), sunrise) != sunrise:
            sunrise = None
        for row in transitions:
            low, high = edge_window(datetime.fromisoformat(row["at"]), row["ordinal"], endpoints)
            if low <= dawns[-1] + timedelta(seconds=DATE_GUARD_SECONDS) and high >= dawns[0] - timedelta(seconds=DATE_GUARD_SECONDS):
                sunrise = None
        return sunrise

    def month(self, first):
        """[(date, sunrise and sunset as sun_times gives them, Tithi at sunrise or None)] for the month that begins on `first`. Without month
        names, which take most of the time of `read`. A date that `read` refuses has only None."""
        if self.calendar.specification != development_profile():
            raise Unsupported("Historical location or calculation profile requires review")
        _, observed, endpoints = self.references()
        days = [first + timedelta(days=n) for n in range(31) if (first + timedelta(days=n)).month == first.month]
        found = []
        with Astronomy(self.calendar.kernel) as astronomy:
            rows = astronomy.transitions(civil_start(first), civil_start(days[-1] + timedelta(days=1)))
            for day in days:
                start, end = civil_start(day), civil_start(day + timedelta(days=1))
                try:
                    dawns = sorted(astronomy.sunrise(day, model) for model in MODELS)
                    sunrise = self.at_sunrise(astronomy, day, dawns, [r for r in rows if start < datetime.fromisoformat(r["at"]) <= end], observed, endpoints)
                except Unsupported:
                    dawns, sunrise = (), None
                try:
                    dusks = sunsets(astronomy, day)
                except Unsupported:
                    dusks = ()
                found.append((day, agreed_times(dawns, dusks), sunrise))
        return found

