#!/usr/bin/env python3
"""Independent 2027 Ekadashi benchmark; no evaluator or scheduling change."""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from prototypes.panchang.astronomy import Astronomy, Unsupported
from prototypes.panchang.festivals import DayWindows, FestivalCalendar, RULES

SOURCE_FILES = {
    "drik_smarta_2027": "drik-smarta-2027.html",
    "drik_iskcon_2027": "drik-iskcon-2027.html",
    "iskcon_gurugram_2027": "iskcon-gurugram-2027.html",
}
YEAR_FIRST, YEAR_END = date(2027, 1, 1), date(2028, 1, 1)
WINDOW_DAYS = 5
STEP_DAYS = 4
ARUNODAYA_MINUTES = 96


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def iso(moment: datetime) -> str:
    return moment.astimezone().isoformat()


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
        result[source["id"]] = {
            "status": "verified" if actual == expected else "mismatch",
            "fixture_sha256": expected,
            "source_file_sha256": actual,
        }
    return result


def scan_year(calendar: FestivalCalendar):
    windows = []
    selected_dates: dict[str, set[date]] = {"smarta": set(), "iskcon": set()}
    first = YEAR_FIRST
    while first < YEAR_END:
        end = min(first + timedelta(days=WINDOW_DAYS), YEAR_END)
        for tradition in ("smarta", "iskcon"):
            result = calendar.search("ekadashi", tradition, first, end)
            windows.append({"first": first.isoformat(), "end": end.isoformat(),
                            "tradition": tradition, "day": result.day.isoformat() if result.day else None,
                            "reason": result.reason})
            if result.day:
                selected_dates[tradition].add(result.day)
        if end == YEAR_END:
            break
        first += timedelta(days=STEP_DAYS)
    return windows, selected_dates


def containing_result(windows: list[dict], day: date, tradition: str) -> dict:
    candidates = [w for w in windows if w["tradition"] == tradition
                  and date.fromisoformat(w["first"]) <= day < date.fromisoformat(w["end"])]
    if not candidates:
        return {"reason": "not_covered_by_scan_window", "day": None}
    return candidates[-1]


def compare_rows(source_rows: list[dict], selected: set[date], windows: list[dict], tradition: str,
                 required_evidence: tuple[str, ...] = ()):
    matched, missing, withheld, additional = [], [], [], []
    for row in source_rows:
        day = date.fromisoformat(row["date"])
        detail = containing_result(windows, day, tradition)
        if day in selected:
            matched.append(day.isoformat())
        elif detail["reason"] in ("overlap_or_ritual_policy_requires_review",):
            withheld.append({"date": day.isoformat(), "reason": detail["reason"],
                             "missing_required_evidence": list(required_evidence)})
        else:
            missing.append({"date": day.isoformat(), "reason": detail["reason"]})
    for day in sorted(selected):
        if day.isoformat() not in {row["date"] for row in source_rows}:
            additional.append(day.isoformat())
    return {"matched_dates": matched, "missing_occurrences": missing,
            "withheld_dates": withheld, "additional_or_incorrect_dates": additional,
            "missing_required_evidence_dates": [row["date"] for row in withheld],
            "evidence_assisted_selection": []}


def differing_detail(calendar: FestivalCalendar, dates: list[str]):
    output = []
    for text in dates:
        day = date.fromisoformat(text)
        detail = {"date": text}
        for model in ("upper_limb_50", "pac_47_hypothesis"):
            geometry: DayWindows = calendar._geometry(day, model)
            interval = calendar.sky.tithi_interval(geometry.sunrise)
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
        result = {
            "schema": "fest001c-ekadashi-benchmark-v1",
            "basis_commit": fixture["basis_commit"],
            "scope": "Independent evaluator benchmark for Delhi 2027 only; no engine or scheduling change",
            "engine": {"kernel": str(args.kernel), "kernel_sha256": digest(args.kernel),
                       "independent_calculation": True, "expected_dates_supplied_to_prediction": False,
                       "evidence_assisted_selection": {"enabled": False,
                                                       "source_bound_evidence_rows": []}},
            "authority_context": AUTHORITY_CONTEXT,
            "source_integrity": verify_sources(fixture, args.source_dir),
            "scan": {"window_days": WINDOW_DAYS, "step_days": STEP_DAYS, "windows": windows},
            "profiles": profiles,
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
