"""Sunrise and sunset in New Delhi for a Panchang reply, from the pinned ephemeris. Display only: scheduling and the
Tithi at sunrise keep their own, separately guarded calculation."""
from datetime import timedelta

AGREE = timedelta(seconds=60)       # the two reviewed horizon definitions must give the same displayed minute, or nearly


def sun_times(kernel, day, dawns):
    """{"sunrise_at", "sunset_at"}, each an instant or None. `dawns` are both sunrise estimates already calculated."""
    try:
        dusks = _sunsets(kernel, day)
    except ValueError:                                      # astronomy.Unsupported included
        dusks = ()
    return agreed_times(dawns, dusks)


def agreed_times(dawns, dusks):
    return dict(sunrise_at=_agreed(dawns, min), sunset_at=_agreed(dusks, max))


def _agreed(times, choose):
    """The standard value (upper limb, 50 arc minutes: the earlier sunrise, the later sunset) when both agree."""
    return choose(times) if len(times) == 2 and max(times) - min(times) <= AGREE else None


def _sunsets(kernel, day):
    from prototypes.panchang.astronomy import Astronomy
    with Astronomy(kernel) as astronomy:
        return sunsets(astronomy, day)


def sunsets(astronomy, day):
    from skyfield import almanac
    from dincharya.historical_intent import civil_start
    from prototypes.panchang.astronomy import MODELS, Unsupported, aware
    first, last = (astronomy.ts.from_datetime(civil_start(day + timedelta(days=n))) for n in (0, 1))
    found = []
    for horizon in MODELS.values():
        times, real = almanac.find_settings(astronomy.observer, astronomy.sun, first, last, horizon_degrees=horizon)
        if len(times) != 1 or not bool(real[0]):
            raise Unsupported("Missing or ambiguous sunset")
        found.append(aware(times[0].utc_datetime()))
    return found
