"""Level 3 operational acceptance. See docs/engineering/L3-OPERATIONAL-ACCEPTANCE.md.

  rehearsal (default): disposable Docker PostgreSQL 17 on a named volume, local Bot API stand-in, real worker,
                       synthetic data only. Exit 0 all passed; 1 a FAIL or CLEANUP-FAILED; 3 NOT-RUN.
  attended plan:       render the owner's laptop plan (nothing is executed) and print its approval digest.
  attended run:        execute that exact plan; refused (exit 3) without the matching --approve digest."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.l2test import l3  # noqa: E402


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="mode")
    r = sub.add_parser("rehearsal", help="disposable rehearsal (default)")
    r.add_argument("--case", action="append", help="run only these case ids (repeatable)")
    r.add_argument("--keep-on-failure", action="store_true")
    r.add_argument("--revision", default="HEAD", help="commit exported for L3-LAPTOP-DEPLOY (default HEAD)")
    r.add_argument("--report", type=Path, help="write the per-case JSON result here")
    a = sub.add_parser("attended", help="the owner's laptop deployment (digest-approved)")
    asub = a.add_subparsers(dest="action", required=True)
    template = asub.add_parser("template", help="write a revision-pinned worksheet using Git only")
    template.add_argument("--out", type=Path, required=True, help="new owner-only configuration file")
    ap = asub.add_parser("plan", help="render the plan without executing it")
    ap.add_argument("--config", type=Path, required=True, help="owner-only JSON configuration (see the procedure)")
    ap.add_argument("--out", type=Path, required=True, help="new owner-only plan file")
    ap.add_argument("--hours", type=float, default=4.0, help="approval window (at most 6)")
    ar = asub.add_parser("run", help="execute the approved plan (resumable after the reboot step)")
    ar.add_argument("--plan", type=Path, required=True)
    ar.add_argument("--approve", help="SHA-256 of the plan file (or DINCHARYA_L3_APPROVE)")
    args = p.parse_args(argv)
    if args.mode == "attended":
        from tools.l2test import l3attended
        if args.action == "template":
            return l3attended.write_template(args.out)
        if args.action == "plan":
            return l3attended.main_plan(args.config, args.out, args.hours)
        return l3attended.main_run(args.plan, args.approve)
    selected = l3.CASES
    case_ids = getattr(args, "case", None)
    if case_ids:
        unknown = set(case_ids) - {c[0] for c in l3.CASES}
        if unknown:
            p.error("unknown case id(s): " + ", ".join(sorted(unknown)))
        selected = [c for c in l3.CASES if c[0] in case_ids]
    return l3.run(selected, keep_on_failure=getattr(args, "keep_on_failure", False),
                  revision=getattr(args, "revision", "HEAD"), report=getattr(args, "report", None))


if __name__ == "__main__":
    raise SystemExit(main())
