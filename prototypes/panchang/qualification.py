"""Independent batch qualification of published facts and generic projection."""
from bisect import bisect_right
from collections import Counter
from datetime import date, datetime, time, timedelta
import hashlib
import json
from pathlib import Path
import statistics

from .astronomy import DELHI, Unsupported
from .guarded import MODELS
from .projection import LunarProjector
from .recurrence import DATE_GUARD_SECONDS, MONTHS, LunarRule, RecurrenceResearch


FIXTURE = Path(__file__).with_name("independent-calendar-references.json")
MANIFEST = FIXTURE.with_name("independent-reference-sources.json")
ROUNDING_SECONDS = 60
PROVENANCE = ("publisher", "role", "edition", "url", "sha256", "kind",
              "geographic_profile", "convention", "split", "retrieved_utc")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def local(day, minutes=0):
    return datetime.combine(date.fromisoformat(day), time(), DELHI) + timedelta(minutes=minutes)


def load_sources():
    """Bind fixture identities to the manifest and admit only declared holdouts."""
    fixture = json.loads(FIXTURE.read_bytes())
    manifest = json.loads(MANIFEST.read_bytes())
    require(fixture.get("schema") == "independent-calendar-references-v1", "reference fixture schema")
    require(manifest.get("schema") == "calendar-reference-sources-v1", "reference manifest schema")
    require(fixture.get("publisher_timing_diagnostic_seconds") == 90, "publisher diagnostic changed")
    require(fixture.get("sunrise_guard_seconds") == 300, "sunrise guard changed")
    require(fixture.get("time_zone") == "Asia/Kolkata", "reference timezone changed")
    require(fixture.get("source_policy") == {"primary": "Drik Panchang, Delhi",
        "secondary": "IMD Positional Astronomy Centre"}, "source policy changed")
    expected, actual = manifest.get("sources", []), fixture.get("sources", [])
    require(len(expected) == len(actual) and expected, "manifest/fixture source count mismatch")
    identities = set()
    for source, extracted in zip(expected, actual, strict=True):
        require(all(source.get(key) == extracted.get(key) for key in PROVENANCE),
                "manifest/fixture provenance mismatch")
        require(source["split"] == "held_out", "source is not declared held-out evidence")
        require(len(source["sha256"]) == 64 and all(c in "0123456789abcdef" for c in source["sha256"]),
                "invalid source digest")
        require(source["role"] in ("primary", "secondary"), "unknown source role")
        require(extracted.get("extraction", {}).get("rows"), "source has no extracted rows")
        identity = (source["edition"], source["url"], source["sha256"])
        require(identity not in identities, "duplicate source identity")
        identities.add(identity)
    return fixture, manifest


def transitions(sky, first_day, last_day):
    first = local(first_day) - timedelta(days=3)
    last = local(last_day) + timedelta(days=4)
    records = sky._transitions(first, last)
    return ([datetime.fromisoformat(row["at"]) for row in records],
            [row["ordinal"] for row in records])


def measure(times, ordinals, instant):
    index = bisect_right(times, instant)
    require(0 < index < len(times), "comparison outside calculated transition window")
    margin = min((instant - times[index - 1]).total_seconds(),
                 (times[index] - instant).total_seconds())
    return ordinals[index - 1], margin


def compare_pac(sky, edition):
    rows = edition["extraction"]["rows"]
    times, ordinals = transitions(sky, rows[0][0], rows[-1][0])
    by_ordinal = {n: [t for t, value in zip(times, ordinals, strict=True) if n == value]
                  for n in range(1, 31)}
    evaluator = RecurrenceResearch(sky)
    ages, comparisons, observations, differences = [], Counter(), set(), []
    guarded_cases = []
    for day, dawn, ordinal, month, kind, edges in rows:
        instant = local(day, dawn)
        expected = measure(times, ordinals, instant)
        for entering, ending in edges:
            observed = local(day, ending)
            error = min(abs((t - observed).total_seconds()) for t in by_ordinal[entering])
            ages.append(error)
            if error >= 6 * 3600:
                differences.append(["endpoint", day, entering, round(error, 3)])
        if expected[1] <= DATE_GUARD_SECONDS + ROUNDING_SECONDS:
            comparisons["guarded"] += 1
            guarded_cases.append([day, "sunrise_boundary"])
        elif expected[0] != ordinal:
            differences.append(["ordinal", day, ordinal, expected[0], round(expected[1])])
        else:
            try:
                actual = evaluator.label_at(instant, ordinal, "amanta")
            except Unsupported as exc:
                comparisons["guarded"] += 1
                guarded_cases.append([day, str(exc)])
            else:
                if (actual["month"], actual["intercalation"]) != (month, kind):
                    differences.append(["month", day, month, kind, actual["month"], actual["intercalation"]])
                else:
                    comparisons["matched"] += 1
                    observations.add((month, kind, ordinal))
    return {"edition": edition["edition"], "sha256": edition["sha256"],
            "role": edition["split"] + "_central_station", "comparisons": dict(comparisons),
            "differences": differences, "ordinals": len({row[2] for row in observations}),
            "ordinary_months": len({r[0] for r in observations if r[1] == "ordinary"}),
            "adhika_observations": len({r for r in observations if r[1] == "adhika"}),
            "transitions": len(ages), "median_seconds": round(statistics.median(ages), 3),
            "maximum_seconds": round(max(ages), 3),
            "over_90s": sum(value > 90 for value in ages), "guarded_cases": guarded_cases}


def delhi_rows(sources):
    rows = {}
    for source in sources:
        if source["kind"] not in ("drik_delhi_html", "drik_delhi_pdf"):
            continue
        require(source["role"] == "primary" and source["split"] == "held_out", "Delhi source is not primary holdout")
        for row in source["extraction"]["rows"]:
            if row[0] in rows:
                require(rows[row[0]] == row, "conflicting duplicate Delhi reference")
            rows[row[0]] = row
    ordered = [rows[day] for day in sorted(rows)]
    require(bool(ordered), "no Delhi rows")
    require(all(date.fromisoformat(b[0]) - date.fromisoformat(a[0]) == timedelta(days=1)
                for a, b in zip(ordered, ordered[1:])), "Delhi reference grid is not continuous")
    return ordered


def compare_delhi(sky, rows):
    times, ordinals = transitions(sky, rows[0][0], rows[-1][0])
    comparisons, differences, guarded_cases = Counter(), [], []
    for day, dawn, expected_ordinal in rows:
        civil = date.fromisoformat(day)
        instants = [local(day, dawn), *(sky.sunrise(civil, model) for model in MODELS)]
        actual = [measure(times, ordinals, instant) for instant in instants]
        if any(margin <= DATE_GUARD_SECONDS + ROUNDING_SECONDS for _, margin in actual):
            comparisons["guarded"] += 1
            guarded_cases.append([day, expected_ordinal])
        elif all(value == expected_ordinal for value, _ in actual):
            comparisons["matched"] += 1
        else:
            differences.append([day, expected_ordinal, [value for value, _ in actual]])
    return {"role": "held_out_delhi_sunrise", "first": rows[0][0],
            "end_exclusive": (date.fromisoformat(rows[-1][0]) + timedelta(days=1)).isoformat(),
            "comparisons": dict(comparisons), "differences": differences,
            "guarded_cases": guarded_cases, "ordinals": len({row[2] for row in rows})}


def compare_direct_months(sky, sources):
    """Direct names count only when ordinal, both sun models and guard also pass."""
    rows = delhi_rows(sources)
    times, ordinals = transitions(sky, rows[0][0], rows[-1][0])
    results = []
    evaluator = RecurrenceResearch(sky)
    for source in sources:
        if source["kind"] != "drik_delhi_html":
            continue
        data = source["extraction"]
        day, dawn, published_ordinal = next(row for row in data["rows"] if row[0] == data["selected_day"])
        civil = date.fromisoformat(day)
        instants = [local(day, dawn), *(sky.sunrise(civil, model) for model in MODELS)]
        checked = [measure(times, ordinals, instant) for instant in instants]
        eligible = all(actual == published_ordinal and margin > DATE_GUARD_SECONDS + ROUNDING_SECONDS
                       for actual, margin in checked)
        for convention, expected in data["labels"].items():
            if not eligible:
                results.append([source["edition"], convention, expected, "guarded_or_ordinal_disagreement", False])
                continue
            try:
                actual = evaluator.label_at(instants[0], published_ordinal, convention)
            except Unsupported as exc:
                results.append([source["edition"], convention, expected, "withheld", False])
            else:
                match = (actual["month"], actual["intercalation"]) == (expected["month"], expected["intercalation"])
                results.append([source["edition"], convention, expected,
                                [actual["month"], actual["intercalation"]], match])
    return results


def compare_projection(sky, sources, first, end):
    """Compare calculation without supplying any new reference to the projector."""
    rows = [row for row in delhi_rows(sources) if first.isoformat() <= row[0] < end.isoformat()]
    expected = {day: ordinal for day, _, ordinal in rows}
    require(len(expected) == (end - first).days, "projection reference window has gaps")
    projector = LunarProjector(sky)  # Existing accepted references only; new holdouts are not inputs.
    pac_months = {day: (month, kind) for source in sources if source["kind"] == "pac_central"
                  for day, _, _, month, kind, _ in source["extraction"]["rows"]}
    pdf_months = {day: tuple(source["extraction"]["displayed_purnimanta_months"][int(day[5:7]) - 1])
                  for source in sources if source["kind"] == "drik_delhi_pdf"
                  for day, _, _ in source["extraction"]["rows"]}
    counts, mismatches, months = Counter(), [], set()
    pac_month_differences, pdf_month_mismatches = [], []
    repeated_examples, withheld, selected_ordinals = [], [], set()
    for convention in ("amanta", "purnimanta"):
        for number in range(1, 31):
            rule = LunarRule("shukla" if number <= 15 else "krishna", (number - 1) % 15 + 1,
                             "both", convention)
            result = projector.monthly(rule, first, end)
            identities = [row.calendar_key for row in result.candidates]
            require(len(identities) == len(set(identities)), "duplicate projected identity")
            for candidate in result.candidates:
                identity = json.loads(candidate.calendar_key)
                if candidate.date is None:
                    counts[candidate.reason] += 1
                    withheld.append([convention, number, candidate.anchor.isoformat(), candidate.reason])
                    if candidate.reason == "repeated_requires_policy":
                        repeated_examples.append((rule, candidate))
                    continue
                day = candidate.date.isoformat()
                if expected.get(day) != number:
                    mismatches.append([convention, number, day, expected.get(day)])
                    continue
                counts["selected_matched"] += 1
                selected_ordinals.add((convention, number))
                months.add((convention, identity["month"]))
                if convention == "amanta" and day in pac_months:
                    actual = (identity["month"], identity["intercalation"])
                    if pac_months[day] != actual:
                        pac_month_differences.append([day, list(pac_months[day]), list(actual)])
                if convention == "purnimanta" and day in pdf_months and identity["month"] not in pdf_months[day]:
                    pdf_month_mismatches.append([day, list(pdf_months[day]), identity["month"]])
    annual = []
    for convention in ("amanta", "purnimanta"):
        for month in MONTHS:
            rule = LunarRule("shukla", 1, "ordinary", convention, month)
            candidates = projector.annual(rule, first.year).candidates
            selected = [row for row in candidates if row.date]
            unique = len({row.calendar_key for row in candidates}) == len(candidates)
            valid = unique and all(row.minimum_margin_seconds > DATE_GUARD_SECONDS and
                expected.get(row.date.isoformat()) == 1 and
                json.loads(row.calendar_key)["month"] == month for row in selected)
            status = ("selected_matches" if selected and valid else "mismatch" if not valid else
                      "no_occurrence_in_civil_window" if not candidates else
                      "withheld:" + ",".join(sorted({row.reason for row in candidates})))
            annual.append({"convention": convention, "month": month, "selected": len(selected),
                           "status": status, "reasons": [row.reason for row in candidates],
                           "dates": [row.date.isoformat() for row in selected]})
        if first.year == 2026:
            rule = LunarRule("shukla", 1, "adhika", convention, "jyeshtha")
            candidates = projector.annual(rule, first.year).candidates
            selected = [row for row in candidates if row.date]
            valid = (len(candidates) == len(selected) == 1 and
                     selected[0].minimum_margin_seconds > DATE_GUARD_SECONDS and
                     expected.get(selected[0].date.isoformat()) == 1 and
                     json.loads(selected[0].calendar_key)["intercalation"] == "adhika")
            annual.append({"convention": convention, "month": "jyeshtha_adhika", "selected": len(selected),
                           "status": "selected_matches" if valid else "mismatch",
                           "dates": [row.date.isoformat() for row in selected]})
    rule, repeated_case = repeated_examples[0]
    split = repeated_case.anchor + timedelta(days=1)
    start = repeated_case.anchor - timedelta(days=1)
    finish = repeated_case.anchor + timedelta(days=2)
    whole = projector.monthly(rule, start, finish).candidates
    pieces = projector.monthly(rule, start, split).candidates + projector.monthly(rule, split, finish).candidates
    adjacent_identity_deduplicated = whole == pieces and len(whole) == 1
    return {"window": [first.isoformat(), end.isoformat()], "counts": dict(counts),
            "mismatches": mismatches, "month_convention_pairs": len(months),
            "all_ordinary_months_both_conventions": len(months) == 24,
            "selected_ordinals": [list(item) for item in sorted(selected_ordinals)],
            "pac_month_differences": pac_month_differences, "pdf_month_mismatches": pdf_month_mismatches,
            "annual_rules": annual, "adjacent_identity_deduplicated": adjacent_identity_deduplicated,
            "withheld": withheld, "new_references_supplied_to_projector": False}


def reference_guard(sky, sources):
    """Separately prove reference-aware withholding; not an independence comparison."""
    rows = delhi_rows(sources)
    direct = tuple((day, ordinal) for day, _, ordinal in rows)
    rule = LunarRule("krishna", 15, "ordinary", "amanta", "kartika")
    good = LunarProjector(sky, civil_references=direct, transition_references=()).annual(rule, 2026).candidates
    bad_direct = tuple((day, 29 if day == "2026-12-08" else ordinal) for day, ordinal in direct)
    bad = LunarProjector(sky, civil_references=bad_direct, transition_references=()).annual(rule, 2026).candidates
    return {"matching_reference_date": [row.date.isoformat() for row in good if row.date],
            "injected_disagreement_reasons": [row.reason for row in bad],
            "injected_disagreement_selected_dates": [row.date.isoformat() for row in bad if row.date]}


def birth_basis(sky):
    from dataclasses import asdict, replace
    projector = LunarProjector(sky)
    instant = datetime.fromisoformat("2026-06-16T09:00:00+05:30")
    by_instant = projector.from_birth(instant, basis="instant", convention="purnimanta")
    by_sunrise = projector.from_birth(instant, basis="sunrise", convention="purnimanta")
    selected = projector.annual(by_instant, 2026).candidates
    repeated = replace(by_instant, repeated="first")
    return {"instant_rule": asdict(by_instant), "sunrise_rule": asdict(by_sunrise),
            "instant_date": [row.date.isoformat() for row in selected if row.date],
            "stable_identity_with_repeat_policy": projector.annual(by_instant, 2026).candidates[0].calendar_key ==
                projector.annual(repeated, 2026).candidates[0].calendar_key}


def discrepancy(sky, published_fixture):
    """Keep the disputed source row and the independently calculated facts together."""
    rows = published_fixture["editions"][0]["rows"]
    day = next(row for row in rows if row[0] == "2023-12-27")
    previous = next(row for row in rows if row[0] == "2023-12-26")
    delhi = next(row for row in published_fixture["editions"][2]["rows"] if row[0] == "2023-12-27")
    sunrise = sky.sunrise(date(2023, 12, 27), "upper_limb_50")
    interval = sky.tithi_interval(sunrise)
    return {"day": "2023-12-27", "pac_published_ordinal": day[2],
            "pac_published_sunrise_minutes": day[1], "pac_preceding_day": previous,
            "drik_delhi_published": delhi, "calculated_delhi_sunrise": sunrise.isoformat(),
            "calculated_interval": interval,
            "disposition": "preserve_and_withhold_pac_row; probable_publisher_paksha_transcription_issue; no_source_correction"}


def fingerprints():
    return {"reference_fixture_sha256": hashlib.sha256(FIXTURE.read_bytes()).hexdigest(),
            "reference_manifest_sha256": hashlib.sha256(MANIFEST.read_bytes()).hexdigest()}
