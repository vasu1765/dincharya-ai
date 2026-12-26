"""Offline historical, annual and horizon checks for the lunar fixture review."""
from datetime import date, datetime, time, timedelta
from hashlib import sha256
import json
from pathlib import Path
from zoneinfo import ZoneInfo

from dincharya.lunar_algorithm import open_projector

ASSETS = Path("$ASSETS")
OUT = Path(__file__).resolve().parent
DELHI = ZoneInfo("Asia/Kolkata")
CONVENTIONS = ("amanta", "purnimanta")
SCOPE = Path("docs/evidence/algorithm/scope.json")
SCOPE_HASH = "c42d4cdfed7ffa8a3bf795a4272d2cea59f1a8d80aa5d65b9db77056e6de2f49"
EVIDENCE = {
    "oc001": Path("docs/OC001_CALENDAR_QUALIFICATION.md"),
    "cal005a": Path("docs/evidence/cal005a/matrix.json"),
    "cal006": Path("docs/evidence/cal006/matrix.json"),
    "cal007": Path("docs/evidence/cal007/matrix.json"),
    "month_holdouts": Path("prototypes/panchang/month-references.json"),
}
CAL007 = Path("docs/evidence/cal007/independent.json")
START_CLOCK = date(2026, 12, 12)
END_CLOCK = date(2026, 12, 20)
ADHIKA_DAY = date(2031, 8, 25)


def read(path):
    return json.loads(Path(path).read_bytes())


def midnight(day):
    return datetime.combine(day, time(), DELHI)


def basis_context(value, instant):
    ordinal = value["interval"]["ordinal"] if instant else value["sunrise"]
    labels = value["months"] if instant else value["sunrise_months"]
    return {convention: {"month": labels[convention]["month"],
                        "intercalation": labels[convention]["intercalation"],
                        "convention": convention, "paksha": "shukla" if ordinal <= 15 else "krishna",
                        "tithi": (ordinal - 1) % 15 + 1, "birth_basis": "instant" if instant else "sunrise"}
            for convention in CONVENTIONS}


def compare_historical(engine, kernel):
    from dincharya.historical_panchang import HistoricalPanchang, historical_text
    from dincharya.personal_lunar import assessment
    from prototypes.panchang.guarded import GuardedCalendar

    expectations = read("tools/uat/isolated/lunar-historical-expectations.json")
    historic = read("prototypes/panchang/historical-references.json")
    direct = read("prototypes/panchang/personal-annual-references.json")["rows"]
    input_cases = {row["case"]: row for row in read(CAL007)["cases"]}
    calendar = GuardedCalendar(kernel)
    historical = HistoricalPanchang(calendar)
    contexts, outputs = {}, {}
    for question, expected in expectations["lookups"].items():
        event = historical_text(question)
        at_instant = event.clock is not None
        value = historical.read(event)
        anchors = basis_context(value, at_instant)
        assert (str(event.day), event.clock.isoformat() if at_instant else None, anchors) == (
            expected["day"], expected["clock"], expected["basis"])
        contexts[question] = {"basis": anchors, "dawns_ist": [
            dawn.astimezone(DELHI).isoformat() for dawn in value["dawns"]],
            "sunrise_ordinal": value["sunrise"]}
        if at_instant:
            contexts[question]["instant_interval"] = value["interval"]
        if event.day == date(2023, 12, 7):
            before, after = historic["observations"][:2]
            assert datetime.fromisoformat(before["transition"]) <= event.instant() < datetime.fromisoformat(after["transition"])
            assert before["entering"] == value["interval"]["ordinal"] == 25
            for convention in CONVENTIONS:
                assert anchors[convention]["month"] == before[convention] == after[convention]
        else:
            for convention, anchor in anchors.items():
                historical_case = input_cases[f"2026-01-10-{convention}-{anchor['birth_basis']}"]
                assert historical_case["event"][:10] == str(event.day)
                rule = historical_case["historical"]["rule"]
                assert (rule["ordinal"], rule["month"], rule["intercalation"]) == (
                    anchor["tithi"] + 15, anchor["month"], anchor["intercalation"])
                lo, hi = map(datetime.fromisoformat, historical_case["historical"]["bounds"])
                observations = [event.instant()] if at_instant else value["dawns"]
                assert all(lo < t < hi for t in observations)
        anchor = anchors["purnimanta"]
        for year in (2026, 2027, 2028):
            key = str(year) if anchor["month"] == "margashirsha" else f"magha-{anchor['birth_basis']}-{year}"
            actual = assessment(calendar, anchor | {"repeated": "review"}, year)
            want = expectations["annual_status"][key]
            assert actual["status"] == want["status"]
            if "selected" in want:
                row, = [row for row in direct if row["year"] == year]
                assert row["rule"] == "margashirsha-purnimanta-krishna-10"
                assert row["selection"] == "single" and row["intercalation"] == "ordinary"
                assert actual["candidate"]["day"] == want["selected"] == row["selected"]
                day = date.fromisoformat(row["selected"])
                rule = engine.derive(event.instant(), basis="instant", convention="purnimanta", repeated="review")
                expected_date, = engine.forecast(rule, day - timedelta(days=2), day + timedelta(days=3))
                assert expected_date["day"] == str(day) and expected_date["status"] == "selected"
                actual["algorithm_margin_seconds"] = expected_date["margin_seconds"]
            outputs[key] = actual
    assert outputs.keys() == expectations["annual_status"].keys()
    return {"lookups": contexts, "direct_annual": outputs}


def prepare_checked(engine, rule, first, end, hashes):
    p, q = engine.prepare(rule, first, end, as_of=first)
    actual = [sha256(p).hexdigest(), sha256(q).hexdigest()]
    assert actual == hashes, (rule, actual, hashes)
    assert json.loads(q)["profile_sha256"] == actual[0]
    parsed = json.loads(p)
    assert parsed["rule"] == rule and (parsed["first"], parsed["end"]) == (str(first), str(end))
    return {"profile_sha256": actual[0], "qualification_sha256": actual[1], "profile": parsed}


def annual_profiles(engine):
    assert sha256(CAL007.read_bytes()).hexdigest() == read(EVIDENCE["cal007"])["independent_input_sha256"]
    matrix = {row["case"]: row for row in read(EVIDENCE["cal007"])["results"]}
    cases = {row["case"]: row for row in read(CAL007)["cases"]}
    reviewed = [row for row in read("docs/evidence/algorithm/rehearsal.json")
                if row["case"] == "CAL-007 held-out mapping"]
    assert len(reviewed) == 4
    profiles = {}
    for pin in reviewed:
        rule = pin["rule"]
        name = f"2026-01-10-{rule['convention']}-{rule['birth_basis']}"
        independent = cases[name]
        assert independent["historical"]["rule"] == rule
        assert matrix[name]["max_endpoint_residual_seconds"] < 90
        event = datetime.fromisoformat(independent["event"])
        assert engine.derive(event, basis=rule["birth_basis"], convention=rule["convention"],
                             repeated="review") == rule
        first, end = map(date.fromisoformat, (pin["first"], pin["end"]))
        regenerated = prepare_checked(engine, rule, first, end,
                                      [pin["profile_sha256"], pin["qualification_sha256"]])
        row, = regenerated["profile"]["forecasts"]
        expected, = independent["outcomes"]
        assert all(row[key] == expected[key] for key in ("anchor", "cycle", "day", "intercalation", "month", "status"))
        assert row["day"] == ("2027-01-29" if rule["birth_basis"] == "instant" else "2027-01-28")
        profiles[name] = regenerated | {"direct_matrix_row": matrix[name]}
    return profiles


def adhika_profile(engine):
    pin, = [row for row in read("docs/evidence/algorithm/adhika.json")
            if row["kind"] == "future_algorithm_only" and row["rule"]["ordinal"] == 7
            and row["rule"]["convention"] == "amanta"]
    assert pin["rule"] == {"frequency": "annual", "ordinal": 7, "month": "bhadrapada",
                           "convention": "amanta", "intercalation": "adhika", "repeated": "review",
                           "birth_basis": "explicit_rule"}
    first, end = date(2031, 8, 1), date(2031, 10, 15)
    regenerated = prepare_checked(engine, pin["rule"], first, end,
                                  [pin["profile_sha256"], pin["receipt_sha256"]])
    assert engine.forecast(pin["rule"], first, end) == pin["rows"]
    row, = regenerated["profile"]["forecasts"]
    assert (row["day"], row["month"], row["intercalation"], row["status"]) == (
        str(ADHIKA_DAY), "bhadrapada", "adhika", "selected")
    return regenerated


def horizon(engine):
    from prototypes.panchang.investigation import LahiriHypothesis

    latest = END_CLOCK - timedelta(days=1) + timedelta(days=400)
    first = midnight(START_CLOCK)
    end = midnight(latest + timedelta(days=1))
    sky = engine.projector.astronomy
    new_moons = []
    # Search two subranges to honor the raw engine's 370-day limit.
    split = first + timedelta(days=200)
    for start, stop in ((first - timedelta(days=35), split), (split, end + timedelta(days=35))):
        new_moons.extend(datetime.fromisoformat(row["at"]) for row in sky.transitions(start, stop)
                         if row["ordinal"] == 1)
    hypothesis = LahiriHypothesis(sky)
    relevant = []
    for start, stop in zip(new_moons, new_moons[1:]):
        if start >= end or stop <= first:
            continue
        month = hypothesis.amanta_diagnostic(start + (stop - start) / 2)
        assert abs((datetime.fromisoformat(month["start"]) - start).total_seconds()) < 0.1
        assert abs((datetime.fromisoformat(month["end"]) - stop).total_seconds()) < 0.1
        relevant.append(month)
    assert len(relevant) == 14
    assert all(month["ingress_count"] == 1 and month["candidate_intercalation"] == "ordinary"
               for month in relevant)
    # Cross-check both annual rule families in each month. The approved
    # convention preserves the intercalation flag of the Amanta lunation.
    annually = []
    for year in (2026, 2027, 2028):
        period = max(START_CLOCK, date(year, 1, 1)), min(latest + timedelta(days=1), date(year + 1, 1, 1))
        for convention in CONVENTIONS:
            for month in sorted({item["candidate_amanta_month"] for item in relevant}):
                rule = {"frequency": "annual", "ordinal": 7, "month": month, "convention": convention,
                        "intercalation": "adhika", "repeated": "review", "birth_basis": "explicit_rule"}
                assert engine.forecast(rule, *period) == []
                annually.append([year, convention, month])
    starts = read(OUT / "guard-expectation.json")["selected"]
    earliest_horizon = START_CLOCK + timedelta(days=400)
    assert all(END_CLOCK <= date.fromisoformat(day) <= earliest_horizon for day in starts)
    assert date(2026, 12, 3) < START_CLOCK < END_CLOCK <= date(2027, 1, 28) <= date(2027, 11, 23) <= earliest_horizon
    assert date(2028, 11, 12) > latest and ADHIKA_DAY > latest
    return {"earliest_horizon_day": str(earliest_horizon), "latest_horizon_day": str(latest),
            "adhika_days_from_latest_clock_date": (ADHIKA_DAY - (END_CLOCK - timedelta(days=1))).days,
            "months": relevant, "annual_rules_checked": len(annually)}


def main():
    metadata = read("prototypes/panchang/ephemeris.json")
    kernel = ASSETS / metadata["filename"]
    wheels = {item["filename"]: ASSETS / "wheels" / item["filename"] for item in metadata["wheel_artifacts"]}
    with open_projector(SCOPE.read_bytes(), expected_sha256=SCOPE_HASH,
                        evidence={key: path.read_bytes() for key, path in EVIDENCE.items()},
                        kernel=kernel, wheels=wheels) as engine:
        summary = compare_historical(engine, kernel)
        summary.update({"annual_profiles": annual_profiles(engine), "adhika": adhika_profile(engine),
                        "horizon": horizon(engine)})
    (OUT / "annual-comparison.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
