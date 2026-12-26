"""Function-first live subset (PD direction 2026-12-11): broad phrasing and multilingual cases whose
deterministic offline result is the generic not-understood reply stay offline, because the live bot runs
the same code in mock model mode and would return the same reply. Usage:
    python -m tools.uat.comprehension.functional  -> writes catalogue-functional.json and
    catalogue-readonly.json next to catalogue.json"""
import json
from pathlib import Path

from tools.uat.comprehension import accounting, catalogue, offline

OUT = catalogue.PATH.with_name("catalogue-functional.json")
READ_ONLY = catalogue.PATH.with_name("catalogue-readonly.json")
ALWAYS_LIVE = ("safety-approval", "standard-commands")


def select(cases, records):
    by_id = {r["id"]: r for r in records}
    def keep(case):
        kind = accounting.disposition(case)[0]
        if kind == "stage-A-superseded":
            return True  # the runner replaces stage A with its fixed checkpoint
        return kind == "live" and (by_id[case["id"]]["classification"] != "NOT_UNDERSTOOD"
                                   or case["area"] in ALWAYS_LIVE)
    return [case for case in cases if keep(case)]


def main(out=OUT):
    cases = catalogue.load()
    subset = select(cases, offline.evaluate_catalogue(cases))
    problems = catalogue.problems(subset)
    if problems:
        raise SystemExit(f"subset invalid: {problems[:3]}")
    Path(out).write_text(json.dumps(subset, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(subset)} cases -> {out}")
    # Reduced scope after review cycle 3: no case that can reach the cancel callback path; the runner adds
    # only its fixed Stage A checkpoint.
    reads = [case for case in subset if case["execution"] == "live-read" and case["stage"] != "A"]
    READ_ONLY.write_text(json.dumps(reads, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(reads)} read-only cases -> {READ_ONLY}")


if __name__ == "__main__":
    main()
