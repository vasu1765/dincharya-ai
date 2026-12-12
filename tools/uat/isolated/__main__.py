"""python3 -B -m tools.uat.isolated {plan,smoke,functional,telegram-e2e,deploy-verify,milestone,native-smoke}

Implemented: plan, smoke, functional, milestone (offline-dispatcher evidence; real persistence reports blocked) and
native-smoke (refuses without the approved digest; UNEXECUTED under UAT-ISOLATED-02).
Not implemented / not authorized: telegram-e2e, deploy-verify (exit 2 with an explicit message).

Owner command for the attended native smoke (the digest comes from `plan --candidate <sha>`):
  UAT_ISOLATED_ALLOW=disposable-only UAT_ISOLATED_PLAN_SHA256=<approval digest> \\
      python3 -B -m tools.uat.isolated native-smoke --candidate <40-hex HEAD sha>
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

from . import environment, report, runner
from . import target as tgt

NOT_AVAILABLE = {
    "telegram-e2e": "telegram-e2e is not implemented for execution: it needs a separately approved live window, a test bot "
                    "token, independently verified numeric pins and a deny-pins file (see tools/uat/isolated/LIVE-PLAN.md).",
    "deploy-verify": "deploy-verify is a read-only specification only and needs separate approval; no mode is implemented.",
}


def native_smoke(candidate, plan_mode="smoke"):
    plan = environment.build_plan(mode=plan_mode)
    if plan_mode != "smoke":
        print("only the smoke plan is executable; the functional plan is a DRAFT and is not authorized", file=sys.stderr)
        return environment.EXIT_REFUSED
    reason = environment.gate(os.environ, plan, candidate)
    if reason:
        print(f"refused: {reason}", file=sys.stderr)
        return environment.EXIT_REFUSED
    base = Path(tempfile.mkdtemp(prefix="uat-iso-"))
    try:
        nonce = tgt.Target.new_nonce()
        root = base / f"uat-isolated-{nonce}"
        root.mkdir(mode=0o700)
        target = tgt.Target.create(root, nonce, env=os.environ, allowed_base=base).prepare_directories()
        code, info = environment.execute(plan, os.environ, target, environment.SubprocessRunner(), candidate=candidate)
        print(json.dumps({"exit": code, "nonce": nonce, "rendered_digest": info.get("rendered_digest"),
                          "log": info.get("log"), "cleanup": info.get("cleanup"), "harness": info.get("harness"),
                          "production": "UNVERIFIED"}, indent=1, default=str))
        return code
    finally:
        shutil.rmtree(base, ignore_errors=True)


def main(argv=None):
    p = argparse.ArgumentParser(prog="python3 -m tools.uat.isolated")
    p.add_argument("mode", choices=("plan", "smoke", "functional", "telegram-e2e", "deploy-verify", "milestone", "native-smoke"))
    p.add_argument("--out", default=None, help="report directory (default: none, summary to stdout)")
    p.add_argument("--persistence", choices=("offline", "real"), default="offline")
    p.add_argument("--candidate", default=None, help="immutable 40-hex candidate commit (plan, native-smoke)")
    p.add_argument("--plan-mode", choices=("smoke", "functional"), default="smoke")
    a = p.parse_args(argv)
    if a.mode in NOT_AVAILABLE:
        print(NOT_AVAILABLE[a.mode], file=sys.stderr)
        return 2
    if a.mode == "native-smoke":
        return native_smoke(a.candidate, a.plan_mode)
    if a.mode == "plan":
        plan = environment.build_plan(mode=a.plan_mode)
        out = {"template_digest": environment.plan_digest(plan), "plan": plan,
               "approval_digest_rule": "sha256(canonical({template: template_digest, candidate: <40-hex sha>}))"}
        if a.candidate:
            out["candidate"] = a.candidate
            out["approval_digest"] = environment.approval_digest(plan, a.candidate)
        if a.plan_mode == "functional":
            out["status"] = "DRAFT: same harness, not authorized, native-smoke refuses it"
        print(json.dumps(out, indent=1))
        return 0
    selection, limit = runner.MODES[a.mode]
    run = runner.run(selection, a.persistence, target=None, limit=limit)
    rep = report.build(run, a.mode)
    if a.out:
        report.write(rep, a.out)
    print(json.dumps({"mode": a.mode, "evidence": rep["isolation"]["mode"], "accounting": rep["accounting"]["all"],
                      "coverage_complete": rep["coverage"]["complete"], "production": "UNVERIFIED"}))
    # Exit 0 only when every case met its expectation: blocked / not-run / fail all give a nonzero status.
    return 0 if rep["accounting"]["all"]["not_met"] == 0 and rep["coverage"]["complete"] else 1


if __name__ == "__main__":
    sys.exit(main())
