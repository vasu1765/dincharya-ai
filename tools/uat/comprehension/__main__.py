"""CLI: python -B -m tools.uat.comprehension offline|report|validate ..."""
import argparse
import json
from pathlib import Path
import sys

from . import catalogue, offline, score


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -B -m tools.uat.comprehension")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("validate", help="validate catalogue.json against SCHEMA.md")
    run = sub.add_parser("offline", help="evaluate the catalogue with the offline dispatcher and report")
    run.add_argument("--out", type=Path, required=True)
    run.add_argument("--only", help="comma-separated case ids")
    rep = sub.add_parser("report", help="build scorecard.json, report.md and results.csv from JSONL records")
    rep.add_argument("--records", type=Path, nargs="+", required=True)
    rep.add_argument("--out", type=Path, required=True)
    rep.add_argument("--appendix", type=Path)
    rep.add_argument("--run-date", help="ISO date or datetime anchoring relative semantics of live records")
    args = parser.parse_args(argv)
    cases = catalogue.load()
    if args.command == "validate":
        print(json.dumps(catalogue.counts(cases) | {"cases": len(cases)}, indent=1))
        return 0
    if args.command == "offline":
        records = offline.evaluate_catalogue(cases, args.out, set(args.only.split(",")) if args.only else None)
        appendix = offline.corpus_appendix()
        (args.out / "corpus-appendix.json").write_text(json.dumps(appendix, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        summary = score.write_report(cases, records, args.out, appendix)
        total = summary["offline-dispatcher"]
        print(f"{len(records)} offline records; aggregate {total['aggregate_score']}; safety gate {total['safety_gate']['result']}")
        print(json.dumps({k: v for k, v in total["classification_counts"].items() if v}))
        return 0
    appendix = json.loads(args.appendix.read_text(encoding="utf-8")) if args.appendix else None
    summary = score.write_report(cases, score.load_records(args.records), args.out, appendix, args.run_date)
    print(json.dumps({name: {"aggregate": s["aggregate_score"], "safety": s["safety_gate"]["result"]} for name, s in summary.items()}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
