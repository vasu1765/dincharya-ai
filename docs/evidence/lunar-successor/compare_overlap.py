"""Independent offline check of the successor overlap profile (LUNAR-SUCCESSOR-01).

Run from the repository root with the pinned astronomy interpreter, PYTHONPATH=. and a public asset
directory. Raw sunrise and phase-crossing times come from prototypes.panchang.astronomy, not from the
profile projector. Drik Delhi publisher rows (HTML and PDF) give a separate published ordinal check.
Prints one JSON record. Writes nothing.
"""
from datetime import date, datetime, time, timedelta
from hashlib import sha256
import json
from pathlib import Path
import sys

from prototypes.panchang.astronomy import Astronomy, DELHI
from tools.uat.isolated import lunar_fixture as fixture

MODELS = ("upper_limb_50", "pac_47_hypothesis")


def main(assets, overlap_profile, overlap_qualification):
    assets = Path(assets)
    profile = json.loads(Path(overlap_profile).read_bytes())
    first, end = map(date.fromisoformat, fixture.OVERLAP)
    assert (profile["first"], profile["end"]) == fixture.OVERLAP and first == fixture.FIXTURE_CLOCK[0]
    assert json.loads(Path(overlap_qualification).read_bytes())["profile_sha256"] == sha256(Path(overlap_profile).read_bytes()).hexdigest()
    sources = json.loads(Path("prototypes/panchang/independent-calendar-references.json").read_bytes())["sources"]
    drik = {}
    for source in sources:
        if source["kind"] in ("drik_delhi_html", "drik_delhi_pdf"):
            for day, minutes, ordinal, *_ in source["extraction"]["rows"]:
                drik[date.fromisoformat(day)] = ordinal
    days = [first + timedelta(days=i) for i in range((end - first).days)]
    with Astronomy(assets / "de440s.bsp") as sky:
        times = [(datetime.fromisoformat(r["at"]).astimezone(DELHI), r["ordinal"]) for r in sky.transitions(
            datetime.combine(first - timedelta(days=9), time(), DELHI), datetime.combine(end + timedelta(days=9), time(), DELHI))]
        def interval(instant):
            index = max(i for i, (t, _) in enumerate(times) if t <= instant)
            (start, ordinal), (stop, _) = times[index], times[index + 1]
            return ordinal, min((instant - start).total_seconds(), (stop - instant).total_seconds())
        found, margins, drik_mismatch = {}, {}, []
        for day in days:
            rows = [interval(sky.sunrise(day, model)) for model in MODELS]
            assert rows[0][0] == rows[1][0], day
            found[day.isoformat()] = rows[0][0]
            margins[day.isoformat()] = min(m for _, m in rows)
            if day in drik and drik[day] != rows[0][0]:
                drik_mismatch.append(day.isoformat())
    # Shukla Ekadashi (11) and Krishna Ekadashi (26) sunrise days; a selected day needs exactly one sunrise day
    # for the ordinal and a transition margin above the 300 s guard.
    shukla = [d for d, o in found.items() if o == 11]
    krishna = [d for d, o in found.items() if o == 26]
    expected = [d for d in shukla if margins[d] > 300]
    selected = sorted(row["day"] for row in profile["forecasts"] if row["day"])
    assert selected == expected == list(fixture.MATERIALIZED_SHUKLA[:1]), (selected, expected)
    clock = [day.isoformat() for day in map(date.fromisoformat, fixture.INCIDENT_SHUKLA + fixture.INCIDENT_KRISHNA)
             if fixture.FIXTURE_CLOCK[0] <= day < fixture.FIXTURE_CLOCK[1]]
    assert not clock and not drik_mismatch
    incident = json.loads(Path("tools/uat/isolated/fixtures/lunar/incident/purnimanta-11.profile").read_bytes())
    assert profile["forecasts"] == [row for row in incident["forecasts"] if first.isoformat() <= row["anchor"] < end.isoformat()]
    print(json.dumps({"overlap_selected": selected, "independent_shukla_ekadashi_sunrise_days": shukla,
                      "independent_krishna_ekadashi_sunrise_days": krishna,
                      "selected_margin_seconds": round(margins[selected[0]], 3),
                      "drik_ordinals_compared": sum(day in drik for day in days), "drik_mismatches": drik_mismatch,
                      "fixed_dates_inside_clock_window": clock,
                      "overlap_forecasts_equal_incident_subset": True, "elapsed_before_window": "2026-12-20"},
                     sort_keys=True, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:4])
