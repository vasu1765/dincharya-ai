"""Independent, offline comparison of the review packet's generated fixtures.

Run from the candidate checkout with the packet's astronomy interpreter and
PYTHONPATH. Astronomy supplies raw sunrise and phase-crossing times. Publisher
rows and the code below supply the expected incident rows.
"""
from bisect import bisect_right
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta
from hashlib import sha256
import json
from pathlib import Path
from stat import S_IMODE

from prototypes.panchang.astronomy import Astronomy, DELHI

OUT = Path(__file__).resolve().parent
ASSETS = Path("$ASSETS")
FIRST, END = date(2026, 12, 4), date(2027, 3, 16)
FORECAST_END = date(2028, 1, 1)
CONVENTIONS = ("amanta", "purnimanta")
MODELS = ("upper_limb_50", "pac_47_hypothesis")
MONTHS = ("chaitra", "vaishakha", "jyeshtha", "ashadha", "shravana", "bhadrapada",
          "ashvina", "kartika", "margashirsha", "pausha", "magha", "phalguna")
EXPECTED_OVERLAP = "07344d0d3ab71f832acbf271ffa3d9e3e63eb21d6d2e5000539a94ee15be86de"


def read(path):
    return json.loads(Path(path).read_bytes())


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def midnight(day):
    return datetime.combine(day, time(), DELHI)


def day_range(first, end):
    return (first + timedelta(days=i) for i in range((end - first).days))


def selected(profile):
    return sorted(row["day"] for row in profile["forecasts"] if row["day"])


def verify_assets():
    kernel = read("prototypes/panchang/ephemeris.json")
    expected = {ASSETS / kernel["filename"]: kernel["sha256"]}
    expected.update({ASSETS / "wheels" / w["filename"]: w["sha256"]
                     for w in kernel["wheel_artifacts"]})
    actual = {path: digest(path) for path in expected}
    assert len(expected) == 7 and actual == expected
    assert set(ASSETS.iterdir()) == {ASSETS / kernel["filename"], ASSETS / "wheels"}
    assert set((ASSETS / "wheels").iterdir()) == set(expected) - {ASSETS / kernel["filename"]}
    assert all(path.is_file() and path.resolve() == path for path in expected)
    assert (ASSETS / kernel["filename"]).stat().st_size == kernel["size_bytes"]
    modes = {str(path): oct(S_IMODE(path.stat().st_mode)) for path in (ASSETS, ASSETS / "wheels")}
    assert set(modes.values()) == {"0o700"}
    return {"modes": modes, "hashes": {path.name: value for path, value in actual.items()}}


def compare_inventory(folder, pins):
    expected_names = {f"{convention}-{ordinal:02d}.{suffix}"
                      for convention in CONVENTIONS for ordinal in range(1, 31)
                      for suffix in ("profile", "qualification")}
    assert set(pins) == expected_names
    paths = {path.name: path for path in folder.iterdir()}
    assert paths.keys() == expected_names
    differences = sorted(name for name, path in paths.items() if digest(path) != pins[name])
    return {"matches": len(paths) - len(differences), "differences": differences}


def publisher_rows(sources, kind):
    rows = {}
    for source in sources:
        if source["kind"] == kind:
            for first, *values in source["extraction"]["rows"]:
                day = date.fromisoformat(first)
                assert day not in rows or rows[day] == values, (kind, day)
                rows[day] = values
    return rows


class Observations:
    def __init__(self, sky, first, end):
        self.sky = sky
        self.times, self.ordinals = zip(*[
            (datetime.fromisoformat(row["at"]).astimezone(DELHI), row["ordinal"])
            for row in sky.transitions(midnight(first), midnight(end))
        ], strict=True)
        assert all(b == a % 30 + 1 for a, b in zip(self.ordinals, self.ordinals[1:]))

    def index(self, instant):
        index = bisect_right(self.times, instant) - 1
        assert 0 <= index < len(self.times) - 1
        return index

    def dawns(self, day):
        return [self.sky.sunrise(day, model).astimezone(DELHI) for model in MODELS]

    def bounds(self, index):
        return self.times[index:index + 2]

    def margin(self, index, instant):
        start, end = self.bounds(index)
        return min(abs((instant - start).total_seconds()), abs((instant - end).total_seconds()))


def advance(month, change):
    return MONTHS[(MONTHS.index(month) + change) % len(MONTHS)]


def incident(sky, html, pdf, pac, sources):
    observed = Observations(sky, FIRST - timedelta(days=9), END + timedelta(days=9))
    # Direct December 2 labels seed the two ordinary month sequences.
    # Advance independently at new moon (Amanta) and full moon (Purnimanta).
    direct = {date.fromisoformat(source["extraction"]["selected_day"]): source["extraction"]["labels"]
              for source in sources if source["kind"] == "drik_delhi_html"}
    seed_day = date(2026, 12, 2)
    seed = observed.index(observed.dawns(seed_day)[0])
    names = {}
    assert all(label["intercalation"] == "ordinary" for label in direct[seed_day].values())
    current = {convention: direct[seed_day][convention]["month"] for convention in CONVENTIONS}
    for index in range(seed, len(observed.times)):
        ordinal = observed.ordinals[index]
        if index != seed:
            current = {"amanta": advance(current["amanta"], ordinal == 1),
                       "purnimanta": advance(current["purnimanta"], ordinal == 16)}
        names[index] = current

    dates_by_interval = defaultdict(list)
    local_dawns = {}
    publisher_sunrise_residuals = []
    for day in day_range(seed_day, END + timedelta(days=2)):
        dawns = observed.dawns(day)
        local_dawns[day] = dawns
        declared_minutes, ordinal = html[day]
        if day.year == 2027:
            assert pdf[day] == html[day], day
        indices = [observed.index(dawn) for dawn in dawns]
        assert all(observed.ordinals[i] == ordinal for i in indices), (day, indices, ordinal)
        assert len(set(indices)) == 1
        dates_by_interval[indices[0]].append(day)
        if FIRST <= day < END:
            publisher_sunrise_residuals.append(abs((dawns[0] - midnight(day)
                                                      - timedelta(minutes=declared_minutes)).total_seconds()))
        if day in direct:
            assert direct[day] == {convention: {"month": names[indices[0]][convention],
                                               "intercalation": "ordinary"}
                                   for convention in CONVENTIONS}, day

    expected = defaultdict(list)
    delhi_intervals = {}
    margins = []
    for index in range(seed, len(observed.times) - 1):
        start, end = observed.bounds(index)
        days = dates_by_interval[index]
        anchor = days[0] if days else start.date()
        if not FIRST <= anchor < END:
            continue
        assert end.date() <= END + timedelta(days=1)
        relevant = [dawn for day in day_range(start.date(), end.date() + timedelta(days=1))
                    for dawn in local_dawns[day]]
        nearest = min(observed.margin(index, dawn) for dawn in relevant)
        disposition = ("guarded" if nearest <= 300 else "skipped" if not days
                       else "repeated" if len(days) > 1 else "selected")
        delhi_intervals[index] = disposition, days
        margin = min(observed.margin(index, dawn) for dawn in local_dawns[anchor]) if disposition == "selected" else None
        if margin is not None:
            margins.append(margin)
        for convention in CONVENTIONS:
            stem = f"{convention}-{observed.ordinals[index]:02d}"
            expected[stem].append({"anchor": anchor.isoformat(), "status": disposition,
                                   "day": anchor.isoformat() if disposition == "selected" else None,
                                   "month": names[index][convention], "intercalation": "ordinary",
                                   "sunrise_days": [day.isoformat() for day in days],
                                   "nearest_seconds": round(nearest, 3),
                                   "selected_margin_seconds": round(margin, 3) if margin is not None else None,
                                   "bounds_ist": [start.isoformat(), end.isoformat()]})

    pac_differences, pac_residuals, pac_near = [], [], []
    pac_dates_by_interval = defaultdict(list)
    for day in day_range(FIRST - timedelta(days=1), END + timedelta(days=2)):
        minute, ordinal, month, intercalation, endpoints = pac[day]
        instant = midnight(day) + timedelta(minutes=minute)
        index = observed.index(instant)
        pac_dates_by_interval[index].append(day)
        if not FIRST <= day < END:
            continue
        if observed.margin(index, instant) <= 300:
            pac_near.append([str(day), round(observed.margin(index, instant), 3)])
        if html[day][1] != ordinal:
            pac_differences.append(["Delhi vs Central sunrise ordinal", str(day), html[day][1], ordinal,
                                    local_dawns[day][0].isoformat(), instant.isoformat(),
                                    [edge.isoformat() for edge in observed.bounds(index)]])
        if observed.ordinals[index] != ordinal:
            pac_differences.append(["Central printed vs solved ordinal", str(day), ordinal,
                                    observed.ordinals[index], round(observed.margin(index, instant), 3)])
        amanta = names[index]["amanta"], "ordinary"
        if amanta != (month, intercalation):
            pac_differences.append(["Central printed vs solved Amanta label", str(day), month,
                                    intercalation, *amanta])
        for entering, minute in endpoints:
            printed = midnight(day) + timedelta(minutes=minute)
            nearest = min((abs((stamp - printed).total_seconds()), stamp)
                          for stamp, value in zip(observed.times, observed.ordinals, strict=True)
                          if value == entering)
            pac_residuals.append((round(nearest[0], 3), str(day), entering, nearest[1].isoformat()))
    pac_dispositions = []
    for index, (disposition, delhi_dates) in delhi_intervals.items():
        central_dates = pac_dates_by_interval[index]
        central_disposition = "repeated" if len(central_dates) > 1 else "selected" if central_dates else "skipped"
        if (disposition, delhi_dates) != (central_disposition, central_dates):
            pac_dispositions.append({"ordinal": observed.ordinals[index], "months": names[index],
                                     "delhi": [disposition, list(map(str, delhi_dates))],
                                     "pac_central": [central_disposition, list(map(str, central_dates))]})
    return expected, {"delhi_days": (END - FIRST).days, "pdf_overlap_days": (END - date(2027, 1, 1)).days,
                      "direct_month_label_days": [str(day) for day in sorted(direct)
                                                  if seed_day <= day < END],
                      "max_drik_sunrise_residual_seconds": round(max(publisher_sunrise_residuals), 3),
                      "minimum_raw_selected_margin_seconds": round(min(margins), 3),
                      "pac_central_days": (END - FIRST).days, "pac_endpoints": len(pac_residuals),
                      "pac_worst_endpoint": max(pac_residuals),
                      "pac_endpoints_over_90_seconds": [item for item in pac_residuals if item[0] > 90],
                      "pac_near_sunrise": pac_near, "pac_disagreements": pac_differences,
                      "pac_disposition_differences": pac_dispositions}


def check_profiles(folder, first, end, expected=None):
    scope = Path("docs/evidence/algorithm/scope.json").read_bytes()
    scope_hash = sha256(scope).hexdigest()
    scope_json = json.loads(scope)
    profiles, differences = {}, []
    tally = Counter()
    margins = []
    for convention in CONVENTIONS:
        for ordinal in range(1, 31):
            stem = f"{convention}-{ordinal:02d}"
            p = folder / f"{stem}.profile"
            profile = read(p)
            profiles[stem] = profile
            qualification = read(folder / f"{stem}.qualification")
            assert (profile["first"], profile["end"]) == (str(first), str(end)), stem
            assert profile["rule"] == {"frequency": "monthly", "ordinal": ordinal, "month": None,
                                      "convention": convention, "intercalation": "ordinary",
                                      "repeated": "review", "birth_basis": "explicit_rule"}, stem
            assert (profile["guard_seconds"], profile["publisher_seconds"]) == (300, 90), stem
            assert (profile["location"], profile["timezone"], profile["sunrise_models"]) == (
                "delhi", "Asia/Kolkata", list(MODELS)), stem
            assert profile["scope"] == "qualified"
            assert profile["provenance"] == {"kind": "algorithm", "coverage_sha256": scope_hash,
                    "kernel_sha256": scope_json["kernel_sha256"],
                    "dependency_sha256": scope_json["dependency_sha256"]}, stem
            assert qualification["evidence"] == "algorithm"
            assert qualification["algorithm_contract"].encode("ascii") == scope
            assert qualification["profile_sha256"] == digest(p)
            assert qualification["source_sha256"] == profile["source_sha256"] == scope_hash
            assert qualification["engine_sha256"] == profile["engine_sha256"] == scope_json["engine_sha256"]
            for row in profile["forecasts"]:
                tally[row["status"]] += 1
                assert str(first) <= row["anchor"] < str(end), row
                if row["status"] == "selected":
                    assert row["day"] == row["anchor"] and row["margin_seconds"] >= 300, row
                    margins.append(row["margin_seconds"])
                else:
                    assert row["status"] in ("guarded", "repeated", "skipped"), row
                    assert row["day"] is None and row["margin_seconds"] is None, row
            assert len({row["cycle"] for row in profile["forecasts"]}) == len(profile["forecasts"])
            if expected is not None:
                fields = ("anchor", "day", "status", "month", "intercalation")
                target = [tuple(row[k] for k in fields) for row in expected[stem]]
                actual = [tuple(row[k] for k in fields) for row in profile["forecasts"]]
                if target != actual:
                    differences.append({"profile": stem, "expected": target, "actual": actual})
                else:
                    for want, got in zip(expected[stem], profile["forecasts"], strict=True):
                        if got["day"]:
                            assert abs(want["selected_margin_seconds"] - got["margin_seconds"]) < 1.1, (want, got)
    assert set(expected or profiles) == set(profiles)
    return profiles, {"profiles": len(profiles), "counts": dict(tally),
                      "minimum_selected_margin_seconds": min(margins), "differences": differences}


def review_guard(sky, profiles, pdf, pac):
    # Ordinal 19 in April has one dawn in the interval. The following dawn
    # falls inside the exit guard, so a repeat policy alone would select it.
    basename = "purnimanta-19"
    manifest = read("tools/uat/isolated/lunar-functional-manifest.json")
    assert f"forecast/{basename}" not in manifest["fixture_profiles"]
    profile = profiles[basename]
    guarded, = [row for row in profile["forecasts"] if row["status"] == "guarded"]
    repeated, = [row for row in profile["forecasts"] if row["status"] == "repeated"]
    day = date.fromisoformat(guarded["anchor"])
    observed = Observations(sky, day - timedelta(days=3), day + timedelta(days=4))
    dawn_diagnostics = []
    for d in day_range(day - timedelta(days=1), day + timedelta(days=3)):
        dawn_diagnostics.append({"day": str(d), "Drik_PDF_ordinal": pdf[d][1],
            "dawns_ist": [t.isoformat() for t in observed.dawns(d)],
            "dawn_ordinals": [observed.ordinals[observed.index(t)] for t in observed.dawns(d)]})
    index, = [i for i, value in enumerate(observed.ordinals) if value == 19]
    start, end = observed.bounds(index)
    next_day = day + timedelta(days=1)
    assert all(start < t < end and observed.margin(index, t) > 300 for t in observed.dawns(day))
    dawn_offsets = [(t - end).total_seconds() for t in observed.dawns(next_day)]
    assert all(0 < offset <= 300 for offset in dawn_offsets)
    assert all(orient["Drik_PDF_ordinal"] == orient["dawn_ordinals"][0] == orient["dawn_ordinals"][1]
               for orient in dawn_diagnostics)
    forecast_pdf_days = [str(d) for d in day_range(END, FORECAST_END) if pdf[d][1] == 19]
    days = selected(profile)
    repeated_day = date.fromisoformat(repeated["anchor"])
    assert forecast_pdf_days == sorted(days + [str(day), str(repeated_day),
                                              str(repeated_day + timedelta(days=1))])
    assert day not in pac
    expectation = {"anchor": str(day), "basename": basename, "selected": days}
    return expectation, {"bounds_ist": [start.isoformat(), end.isoformat()],
                         "following_dawn_offsets_from_exit_seconds": dawn_offsets,
                         "daily_diagnostics": dawn_diagnostics, "forecast_pdf_days": forecast_pdf_days}


def withheld_controls(sky, profiles, pdf):
    controls = []
    for stem, ordinal, status, anchor, expected_sunrise_days in (
        ("purnimanta-26", 26, "skipped", date(2027, 7, 29), []),
        ("purnimanta-13", 13, "repeated", date(2027, 8, 14), ["2027-08-14", "2027-08-15"]),
    ):
        record, = [row for row in profiles[stem]["forecasts"] if row["anchor"] == str(anchor)]
        assert (record["status"], record["month"], record["day"]) == (status, "shravana", None)
        observed = Observations(sky, anchor - timedelta(days=3), anchor + timedelta(days=4))
        index, = [i for i, value in enumerate(observed.ordinals) if value == ordinal]
        days = list(day_range(anchor - timedelta(days=1), anchor + timedelta(days=3)))
        assert [str(day) for day in days if pdf[day][1] == ordinal] == expected_sunrise_days
        for day in days:
            assert all((observed.index(dawn) == index) == (str(day) in expected_sunrise_days)
                       for dawn in observed.dawns(day))
        controls.append({"profile": stem, "row": record, "Drik_sunrise_days": expected_sunrise_days,
                         "bounds_ist": [bound.isoformat() for bound in observed.bounds(index)]})
    return controls


def check_overlap(profiles):
    path = OUT / "regen/overlap/overlap.profile"
    qualification_path = path.with_suffix(".qualification")
    overlap = read(path)
    main = profiles["purnimanta-11"]
    assert digest(path) != digest(OUT / "regen/incident/purnimanta-11.profile")
    assert (main["first"], overlap["first"], overlap["end"], main["end"]) == (
        "2026-12-04", "2026-12-12", "2027-02-01", "2027-03-16")
    assert overlap["rule"] == main["rule"] and overlap["provenance"] == main["provenance"]
    assert overlap["forecasts"] == [row for row in main["forecasts"]
                                    if overlap["first"] <= row["anchor"] < overlap["end"]]
    assert selected(overlap) == ["2026-12-20", "2027-01-19"]
    krishna = profiles["purnimanta-26"]
    shared_krishna = [day for day in selected(krishna) if overlap["first"] <= day < overlap["end"]]
    assert shared_krishna == ["2027-01-03"]
    assert read(qualification_path)["profile_sha256"] == digest(path)
    assert digest(qualification_path) == EXPECTED_OVERLAP
    return {"profile_sha256": digest(path), "qualification_sha256": digest(qualification_path),
            "selected": selected(overlap), "incident_krishna_in_overlap": shared_krishna}


def main():
    assets = verify_assets()
    proposed = OUT.parent / "in/incident-inventory.json"
    regenerated = {name: compare_inventory(OUT / "regen" / name, pins) for name, pins in (
        ("incident", read(proposed)),
        ("forecast", read("docs/evidence/forecast-2027/inventory.json")["files"]),
    )}
    sources = read("prototypes/panchang/independent-calendar-references.json")["sources"]
    html = publisher_rows(sources, "drik_delhi_html")
    pdf = publisher_rows(sources, "drik_delhi_pdf")
    pac = publisher_rows(sources, "pac_central")
    with Astronomy(ASSETS / "de440s.bsp") as sky:
        want, diagnostics = incident(sky, html, pdf, pac, sources)
        incident_profiles, incident_summary = check_profiles(OUT / "regen/incident", FIRST, END, want)
        forecast_profiles, forecast_summary = check_profiles(OUT / "regen/forecast", END, FORECAST_END)
        expectation, guard = review_guard(sky, forecast_profiles, pdf, pac)
        controls = withheld_controls(sky, forecast_profiles, pdf)
    from tools.uat.isolated import lunar_fixture
    assert lunar_fixture.INCIDENT_SHUKLA == ("2026-12-20", "2027-01-19", "2027-02-17")
    assert lunar_fixture.INCIDENT_KRISHNA == ("2027-01-03", "2027-02-02")
    assert lunar_fixture.INCIDENT_REPEAT == "2027-03-03"
    fixture_dates = {}
    for name, (days, withheld) in lunar_fixture.incident_expectations().items():
        rows = want[name.split("/")[1]]
        assert sorted(row["day"] for row in rows if row["day"]) == list(days)
        assert {row["anchor"]: row["status"] for row in rows if not row["day"]} == withheld
        fixture_dates[name] = [list(days), withheld]
    assert len(fixture_dates) == 4
    overlap = check_overlap(incident_profiles)
    guard_path = OUT / "guard-expectation.json"
    guard_path.write_bytes(json.dumps(expectation, sort_keys=True, separators=(",", ":")).encode("ascii"))
    guard["sha256"] = digest(guard_path)
    summary = {"assets": assets, "digests": regenerated, "incident": incident_summary,
               "incident_inventory_sha256": digest(proposed), "incident_diagnostics": diagnostics,
               "incident_fixture_dates": fixture_dates, "forecast": forecast_summary, "guard": guard,
               "forecast_withheld_controls": controls,
               "overlap": overlap, "expected_incident_rows": want}
    (OUT / "inventory-comparison.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    assert not incident_summary["differences"] and all(not row["differences"] for row in regenerated.values())


if __name__ == "__main__":
    main()
