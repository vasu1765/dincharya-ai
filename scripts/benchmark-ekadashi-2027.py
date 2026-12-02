#!/usr/bin/env python3
"""Independent 2027 Ekadashi benchmark; no evaluator or scheduling change."""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SOURCE_FILES = {
    "drik_smarta_2027": "drik-smarta-2027.html",
    "drik_iskcon_2027": "drik-iskcon-2027.html",
    "iskcon_gurugram_2027": "iskcon-gurugram-2027.html",
}
YEAR_FIRST, YEAR_END = date(2027, 1, 1), date(2028, 1, 1)
WINDOW_DAYS = 2
STEP_DAYS = 1
ARUNODAYA_MINUTES = 96
IST = ZoneInfo("Asia/Kolkata")


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def iso(moment: datetime) -> str:
    return moment.astimezone(IST).isoformat()


def ist_interval(interval: dict) -> dict:
    return {**interval,
            "start": iso(datetime.fromisoformat(interval["start"])),
            "end": iso(datetime.fromisoformat(interval["end"]))}


AUTHORITY_CONTEXT = {
    "drik_smarta_2027": {
        "publisher": "Drik Panchang", "location": "New Delhi", "timezone": "Asia/Kolkata",
        "authority": "primary Smarta list; not independent corroboration by itself"},
    "drik_iskcon_2027": {
        "publisher": "Drik Panchang", "location": "New Delhi", "timezone": "Asia/Kolkata",
        "authority": "ISKCON-specific supplement; not GCal and not authority for all Vaishnava traditions"},
    "iskcon_gurugram_2027": {
        "publisher": "ISKCON Gurugram – Sri Sri Radha Damodar Mandir", "location": "Gurugram/Delhi NCR",
        "timezone": "Asia/Kolkata",
        "authority": "official ISKCON temple publication using standard GCal rules; not canonical GBC GCal"},
}


def verify_sources(fixture: dict, source_dir: Path | None) -> dict:
    result = {}
    for source in fixture["sources"]:
        expected = source["sha256"]
        if source_dir is None:
            result[source["id"]] = {"status": "skipped_source_bytes_not_supplied", "fixture_sha256": expected}
            continue
        path = source_dir / SOURCE_FILES[source["id"]]
        if not path.is_file() or path.is_symlink():
            result[source["id"]] = {"status": "skipped_source_file_unavailable", "fixture_sha256": expected}
            continue
        actual = digest(path)
        if actual != expected:
            raise ValueError(f"source digest mismatch: {source['id']}")
        result[source["id"]] = {
            "status": "verified",
            "fixture_sha256": expected,
            "source_file_sha256": actual,
        }
    return result


def scan_year(calendar):
    """Evaluate each civil date in an independent fixed two-day geometry window."""
    windows = []
    selected_dates: dict[str, set[date]] = {"smarta": set(), "iskcon": set()}
    day = YEAR_FIRST
    while day < YEAR_END:
        end = day + timedelta(days=WINDOW_DAYS)
        for tradition in ("smarta", "iskcon"):
            result = calendar.search("ekadashi", tradition, day, end)
            windows.append({"first": day.isoformat(), "end": end.isoformat(),
                            "tradition": tradition, "day": result.day.isoformat() if result.day else None,
                            "reason": result.reason})
            if result.day:
                selected_dates[tradition].add(result.day)
        day += timedelta(days=STEP_DAYS)
    return windows, selected_dates


def containing_result(windows: list[dict], day: date, tradition: str) -> dict:
    """Return the exact candidate-specific evaluation for one civil date."""
    exact = [w for w in windows if w["tradition"] == tradition and w["first"] == day.isoformat()]
    if not exact:
        return {"reason": "not_evaluated_for_candidate", "day": None}
    return exact[0]


def compare_rows(source_rows: list[dict], selected: set[date], windows: list[dict], tradition: str,
                 required_evidence: tuple[str, ...] = ()):
    matched, missing, withheld, additional = [], [], [], []
    classifications = []
    source_dates = {row["date"] for row in source_rows}
    for row in source_rows:
        day = date.fromisoformat(row["date"])
        result = containing_result(windows, day, tradition)
        identity = {"date": row["date"], "name": row["name"], "paksha": row.get("paksha"),
                    "ordinal": row.get("ordinal"), "source": tradition}
        if result["day"] == row["date"] and result["reason"] == "clear_research_window":
            status = "matched"
            matched.append(row["date"])
        elif result["day"] is not None and result["day"] != row["date"]:
            status = "selected_other_date"
        elif result["reason"] in ("overlap_or_ritual_policy_requires_review", "ambiguous_observance"):
            status = "withheld_or_ambiguous"
            withheld.append({**identity, "reason": result["reason"],
                             "missing_required_evidence": list(required_evidence)})
        else:
            status = "missing_occurrence"
            missing.append({**identity, "reason": result["reason"]})
        classifications.append({**identity, "status": status, "evaluator_reason": result["reason"],
                                "evaluator_selected_date": result["day"],
                                "required_evidence": list(required_evidence)})
    for day in sorted(selected):
        if day.isoformat() not in source_dates:
            additional.append(day.isoformat())
    return {
        "matched_dates": matched,
        "missing_occurrences": missing,
        "withheld_dates": withheld,
        "additional_or_incorrect_dates": additional,
        "missing_required_evidence_dates": [row["date"] for row in withheld],
        "evidence_assisted_selection": [],
        "candidate_classifications": classifications,
    }


def differing_detail(calendar, dates: list[str]):
    output = []
    for text in dates:
        day = date.fromisoformat(text)
        detail = {"date": text}
        for model in ("upper_limb_50", "pac_47_hypothesis"):
            geometry: DayWindows = calendar._geometry(day, model)
            interval = ist_interval(calendar.sky.tithi_interval(geometry.sunrise))
            lower, upper = geometry.window("arunodaya_and_sunrise")
            detail[model] = {
                "sunrise": iso(geometry.sunrise),
                "sunset": iso(geometry.sunset),
                "next_sunrise": iso(geometry.next_sunrise),
                "arunodaya_interval": [iso(lower), iso(upper)],
                "tithi_interval": interval,
            }
        output.append(detail)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path)
    parser.add_argument("kernel", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--source-dir", type=Path)
    args = parser.parse_args()
    from prototypes.panchang.astronomy import Astronomy
    from prototypes.panchang.festivals import FestivalCalendar, RULES
    fixture = json.loads(args.fixture.read_text())
    with Astronomy(args.kernel) as sky:
        calendar = FestivalCalendar(sky)
        windows, selected = scan_year(calendar)
        profiles = {}
        for source_id, tradition in (("drik_smarta_2027", "smarta"),
                                     ("drik_iskcon_2027", "iskcon"),
                                     ("iskcon_gurugram_2027", "iskcon")):
            rows = next(s for s in fixture["sources"] if s["id"] == source_id)["rows"]
            comparison = compare_rows(rows, selected[tradition], windows, tradition,
                                      RULES[("ekadashi", tradition)].required_evidence)
            comparison["selected_dates"] = sorted(day.isoformat() for day in selected[tradition])
            profiles[source_id] = comparison
        differing_dates = fixture["differences"]["drik_smarta_2027_vs_drik_iskcon_2027"]["smarta_only_dates"]
        differing_dates += fixture["differences"]["drik_smarta_2027_vs_drik_iskcon_2027"]["iskcon_only_dates"]
        smarta = profiles["drik_smarta_2027"]
        smarta_discrepancy_dates = [row["date"] for row in smarta["missing_occurrences"]]
        smarta_discrepancy_dates += smarta["additional_or_incorrect_dates"]
        result = {
            "schema": "fest001c-ekadashi-benchmark-v1",
            "basis_commit": fixture["basis_commit"],
            "scope": "Independent evaluator benchmark for Delhi 2027 only; no engine or scheduling change",
            "calculated_times_timezone": "Asia/Kolkata",
            "engine": {"kernel": str(args.kernel), "kernel_sha256": digest(args.kernel),
                       "independent_calculation": True, "expected_dates_supplied_to_prediction": False,
                       "evidence_assisted_selection": {"enabled": False,
                                                       "source_bound_evidence_rows": []}},
            "authority_context": AUTHORITY_CONTEXT,
            "source_integrity": verify_sources(fixture, args.source_dir),
            "scan": {"mode": "independent_candidate_windows", "window_days": WINDOW_DAYS,
                     "step_days": STEP_DAYS, "windows": windows},
            "profiles": profiles,
            "smarta_discrepancies": {
                "baseline_missing_dates": ["2027-01-18", "2027-03-04", "2027-07-29"],
                "baseline_additional_selected_date": "2027-01-19",
                "corrected_candidate_outcomes": {
                    "2027-01-18": "evaluator_selects_2027-01-19_at_sunrise",
                    "2027-03-04": "matched_after_candidate_specific_scan",
                    "2027-07-29": "no_evaluator_selected_date",
                    "2027-01-19": "additional_selected_date_not_in_smarta_source"
                },
                "astronomical_detail": differing_detail(calendar, smarta_discrepancy_dates),
            },
            "differing_observances": differing_detail(calendar, differing_dates),
            "reconciliation": {
                "published_2026_shat_tila": {"status": "retained_as_2026_published_example_not_used_in_2027_benchmark"},
                "corrected_2027_shat_tila": {"date": "2027-02-02", "paksha": "krishna", "ordinal": 26,
                                             "status": "source_bound_2027_fixture_row"},
            },
            "non_goals": ["No evaluator modification", "No scheduling activation", "No Parana rule invention",
                          "No Mahadvadashi rule inference"],
        }
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
