"""python3 -m tools.uat.isolated {plan,smoke,functional,telegram-e2e,deploy-verify,milestone}

Implemented: plan, smoke, functional, milestone (offline-dispatcher evidence or blocked real-persistence).
Not implemented / not authorized here: telegram-e2e, deploy-verify (exit 2 with an explicit message).
"""
import argparse
import json
import os
import sys

from . import environment, report, runner

NOT_AVAILABLE = {
    "telegram-e2e": "telegram-e2e is not implemented for execution: it needs a separately approved live window, a test bot "
                    "token, independently verified numeric pins and a deny-pins file (see tools/uat/isolated/LIVE-PLAN.md).",
    "deploy-verify": "deploy-verify is a read-only specification only and needs separate approval; no mode is implemented.",
}


def main(argv=None):
    p = argparse.ArgumentParser(prog="python3 -m tools.uat.isolated")
    p.add_argument("mode", choices=("plan", "smoke", "functional", "telegram-e2e", "deploy-verify", "milestone"))
    p.add_argument("--out", default=None, help="report directory (default: none, summary to stdout)")
    p.add_argument("--persistence", choices=("offline", "real"), default="offline")
    p.add_argument("--bound-root", default=None, help="real persistence: test-owned root of an authorized disposable target")
    p.add_argument("--nonce", default=None, help="real persistence: nonce of the bound target")
    p.add_argument("--execute", action="store_true", help="plan only: attempt gated execution (refuses without the gate)")
    a = p.parse_args(argv)
    if a.mode in NOT_AVAILABLE:
        print(NOT_AVAILABLE[a.mode], file=sys.stderr)
        return 2
    if a.mode == "plan":
        plan = environment.build_plan()
        if a.execute:
            code, why = environment.execute(plan, os.environ)
            print(why, file=sys.stderr)
            return code
        print(json.dumps({"plan_digest": environment.plan_digest(plan), "plan": plan}, indent=1))
        return 0
    selection, limit = ("full", None) if a.mode == "milestone" else (("functional", None) if a.mode == "functional" else ("functional", 12))
    target = None
    if a.persistence == "real":
        reason = environment.gate(os.environ, environment.build_plan())
        if reason or not (a.bound_root and a.nonce):
            target = None  # not authorized: every case is blocked with 'disposable plan not authorized'
        else:
            try:
                target = environment.load_identity(a.bound_root, a.nonce)
            except (OSError, ValueError, KeyError, environment.tgt.TargetRefused) as exc:
                print(f"bound target refused: {exc}", file=sys.stderr)
                return 64
    run = runner.run(selection, a.persistence, target=target, limit=limit)
    rep = report.build(run)
    if a.out:
        report.write(rep, a.out)
    print(json.dumps({"mode": a.mode, "evidence": rep["isolation"]["mode"], "accounting": rep["accounting"]["all"],
                      "coverage_complete": rep["coverage"]["complete"], "production": "UNVERIFIED"}))
    # Exit 0 only when every case met its expectation: blocked / not-run / fail all give a nonzero status.
    return 0 if rep["accounting"]["all"]["not_met"] == 0 and rep["coverage"]["complete"] else 1


if __name__ == "__main__":
    sys.exit(main())
