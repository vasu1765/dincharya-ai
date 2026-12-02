"""Offline independent comparison; never a scheduling release command."""
from datetime import date, timedelta
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from prototypes.panchang.astronomy import Astronomy
from prototypes.panchang.festivals import FestivalCalendar
from prototypes.panchang.qualification import (FIXTURE, birth_basis, compare_delhi,
    compare_direct_months, compare_pac, compare_projection, delhi_rows, discrepancy,
    fingerprints, load_sources, reference_guard, require)


PAC_DISPOSITIONS = {
    "b67440c7c59a68aed6b20e5cadc171da83579fa7a568e0e3dc9d2b8f3e842c02": {
        "differences": [], "adhika_observations": 0},
    "fe3cb9fc27647fafc92cedfab3e25d53d19bbfb49e4949a8436312641174a835": {
        "differences": [["month", "2026-12-08", "margashirsha", "ordinary", "kartika", "ordinary"]],
        "adhika_observations": 29},
}


def validate(report):
    require(report["reference_fixture_sha256"] == fingerprints()["reference_fixture_sha256"], "fixture link")
    require(report["reference_manifest_sha256"] == fingerprints()["reference_manifest_sha256"], "manifest link")
    pac = report["pac"]
    require({row["sha256"] for row in pac} == set(PAC_DISPOSITIONS), "unexpected PAC source set")
    for row in pac:
        disposition = PAC_DISPOSITIONS[row["sha256"]]
        require(row["differences"] == disposition["differences"], "unexpected PAC disagreement")
        require(row["ordinals"] == 30 and row["ordinary_months"] == 12, "PAC coverage incomplete")
        require(row["adhika_observations"] == disposition["adhika_observations"], "PAC Adhika coverage changed")
        require(sum(row["comparisons"].values()) + len(row["differences"]) == 365, "PAC row count")
        require(row["transitions"] == 371 and row["over_90s"] == 0, "PAC endpoint diagnostic")
    delhi = report["delhi"]
    require(delhi["differences"] == [], "unresolved Delhi disagreement")
    require(delhi["first"] == "2026-01-01" and delhi["end_exclusive"] == "2028-01-01", "Delhi range")
    require(sum(delhi["comparisons"].values()) == 730 and delhi["ordinals"] == 30, "Delhi coverage")
    months = report["direct_month_comparisons"]
    require(len(months) == 32 and all(row[-1] is True for row in months), "direct month mismatch/guard")
    require(len(report["pdf_purnimanta_month_headings"]) == 12, "PDF month headings")
    for year, key in ((2026, "projection_2026"), (2027, "projection_2027")):
        result = report[key]
        require(result["new_references_supplied_to_projector"] is False, "held-out input leakage")
        require(result["mismatches"] == [] and result["pdf_month_mismatches"] == [], "projection mismatch")
        require(result["month_convention_pairs"] == 24 and result["all_ordinary_months_both_conventions"],
                "ordinary month/convention coverage")
        require(len(result["selected_ordinals"]) == 60, "selected ordinal/convention coverage")
        require(result["counts"]["selected_matched"] > 0, "broad projection withholding")
        require(result["counts"]["repeated_requires_policy"] > 0, "repeated coverage")
        require(result["counts"]["skipped_at_sunrise"] > 0, "skipped coverage")
        require(result["adjacent_identity_deduplicated"], "adjacent-window duplicate")
        require(all(row["status"] != "mismatch" for row in result["annual_rules"]), "annual selected mismatch")
        expected_pac = [["2026-12-08", ["margashirsha", "ordinary"], ["kartika", "ordinary"]]] if year == 2026 else []
        require(result["pac_month_differences"] == expected_pac, "unexpected projected PAC month difference")
    guard = report["reference_guard_separation"]
    require(guard["matching_reference_date"] == ["2026-12-08"], "reference guard matching case")
    require(guard["injected_disagreement_reasons"] == ["delhi_reference_disagreement"], "reference guard did not fire")
    require(guard["injected_disagreement_selected_dates"] == [], "injected disagreement selected")
    birth = report["historical_event_basis"]
    require(birth["instant_date"] == ["2026-06-16"] and birth["stable_identity_with_repeat_policy"], "event basis")
    require(birth["instant_rule"]["birth_basis"] == "instant" and
            birth["sunrise_rule"]["birth_basis"] == "sunrise", "event basis distinction")
    require(all(row["actual"] == row["case"]["expected"] for row in report["festival_comparisons"]),
            "festival comparison mismatch")
    dispute = report["publisher_discrepancy"]
    require(dispute["pac_published_ordinal"] == 1 and dispute["calculated_interval"]["ordinal"] == 16,
            "original PAC discrepancy changed")
    require(report["scheduling_authorized"] is False, "scheduling authority must remain false")


def atomic_json(path, report):
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    os.replace(temporary, path)


def main():
    kernel = Path(sys.argv[1])
    output = Path(sys.argv[2]) if len(sys.argv) > 2 else None
    if output:
        protected = {FIXTURE.resolve(), FIXTURE.with_name("independent-reference-sources.json").resolve(),
                     FIXTURE.with_name("published-calendar-grid.json").resolve(),
                     FIXTURE.with_name("festival-reference-evidence.json").resolve()}
        require(output.resolve() not in protected, "result output cannot overwrite an input fixture")
    fixture, manifest = load_sources()
    sources = fixture["sources"]
    with Astronomy(kernel) as sky:
        pac_results = [compare_pac(sky, source) for source in sources if source["kind"] == "pac_central"]
        delhi = compare_delhi(sky, delhi_rows(sources))
        months = compare_direct_months(sky, sources)
        projection = compare_projection(sky, sources, date(2026, 1, 1), date(2027, 1, 1))
        projection_2027 = compare_projection(sky, sources, date(2027, 1, 1), date(2028, 1, 1))
        guard = reference_guard(sky, sources)
        birth = birth_basis(sky)
        festivals = []
        for case in json.loads(FIXTURE.with_name("festival-reference-evidence.json").read_bytes())["cases"]:
            day = date.fromisoformat(case["day"])
            evidence = {day: tuple(case.get("evidence", ()))}
            result = FestivalCalendar(sky).search(case["festival"], case["tradition"],
                day - timedelta(days=1), day + timedelta(days=2), evidence=evidence)
            festivals.append({"case": case, "actual": result.day.isoformat() if result.day else None,
                              "reason": result.reason})
        dispute = discrepancy(sky, json.loads(FIXTURE.with_name("published-calendar-grid.json").read_bytes()))
    pdf_months = sorted({month for source in sources if source["kind"] == "drik_delhi_pdf"
                         for pair in source["extraction"]["displayed_purnimanta_months"] for month in pair})
    report = {"schema": "independent-calendar-qualification-v2", **fingerprints(),
              "evidence_split": "held_out_from_engine_design; inspected_during_this_qualification",
              "manifest_source_count": len(manifest["sources"]),
              "scheduling_authorized": False, "qualification_status": "partial_with_documented_source_discrepancies",
              "pac": pac_results, "delhi": delhi, "direct_month_comparisons": months,
              "pdf_purnimanta_month_headings": pdf_months, "projection_2026": projection,
              "projection_2027": projection_2027, "reference_guard_separation": guard,
              "historical_event_basis": birth, "festival_comparisons": festivals,
              "publisher_discrepancy": dispute}
    try:
        validate(report)
    except Exception as exc:
        report["qualification_status"] = "failed_validation"
        report["failure"] = str(exc)
        if output:
            atomic_json(output.with_name(output.name + ".failed.json"), report)
        raise
    if output:
        atomic_json(output, report)
    print(json.dumps(report, indent=2, sort_keys=True))
    print("PASS independent comparisons with two preserved PAC source discrepancies; no scheduling release")


if __name__ == "__main__":
    main()
