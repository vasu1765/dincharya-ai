#!/usr/bin/env python3
"""Reconcile L1 successor plans offline by default. --run uses only the OD-09 environment grant."""
import argparse
from datetime import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.uat.isolated import environment, lunar_fixture
from tools.uat.isolated.__main__ import consumed_dir
from tools.uat.isolated.native_worker_restart import consume_approval

CANDIDATE = "bcad59944d917bb855b020ae893835f67549866b"
SOURCE = "fefe713011b5758a53a332271c76bb9d8d08cc1bc52c35e7dbbcfff28c8486dc"
PROFILES = {
    "lunar-functional": ("efe3a600457ec6cbe5d886c2719ed59b906ae4aec9d840e7a07038e2900fcee8", 13),
    "civil-functional": ("295c41e98c5beeb3443ebec1cd7abbce1f63d8eb31aa4e3f27b26647b3e247d7", 22),
}


def verify(source, mode):
    expected, count = PROFILES[mode]
    if mode == "lunar-functional":
        lunar_fixture.load(source)
    plan = environment.build_plan(source, mode=mode)
    cases = plan["mandatory_cases"]
    if len({case["id"] for case in cases}) != count or len(cases) != count:
        raise SystemExit(f"{mode} case inventory mismatch")
    if environment.approval_digest(plan, CANDIDATE) != expected:
        raise SystemExit(f"{mode} differs from independent review")
    return plan


def historical_results(plan):
    """Check the original expectations and cleanup, preserving the original candidate attribution."""
    root = ROOT / "docs/evidence/l1l2/native"
    name = "G3" if plan["mode"] == "lunar-functional" else "G2"
    raw = (root / f"{name}-report.json").read_bytes()
    report = json.loads(raw)
    batch = report["harness"]
    outcomes = {row["id"]: row["outcome"] for row in batch["results"]}
    expected = {row["id"]: row["expect"] for row in plan["mandatory_cases"]}
    if (sha256(raw).hexdigest() not in (root / "README.md").read_text()
            or report["exit"] != 0 or not report["cleanup"]["clean"] or report["host_cleanup"] != "removed"
            or batch["profile"] != plan["mode"] or len(batch["results"]) != len(expected) or outcomes != expected):
        raise SystemExit(f"Check historical evidence for {name}")
    return {"report": name, "candidate": report["candidate"], "outcomes": batch.get("counts", {"pass": len(outcomes)})}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", choices=PROFILES)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="m2-l1-") as tmp:
        source = Path(tmp) / "source"
        tree = environment.export_source(ROOT, CANDIDATE, source, environment.SubprocessRunner(), lambda: None)
        if tree != SOURCE:
            raise SystemExit("Unexpected candidate source")
        for mode in PROFILES:
            plan = verify(source, mode)
            if args.run is None:
                print(json.dumps({"candidate": CANDIDATE, "mode": mode, "cases": len(plan["mandatory_cases"]),
                                  "approval_digest": PROFILES[mode][0],
                                  "clock_ist": plan.get("fixture_clock_ist_half_open"),
                                  "historical": historical_results(plan)}))
            elif args.run == mode:
                reason = environment.gate(os.environ, plan, CANDIDATE)
                if reason:
                    raise SystemExit(reason)
                if mode == "lunar-functional" and not lunar_fixture.allow_clock(datetime.now(ZoneInfo("Asia/Kolkata"))):
                    raise SystemExit("Outside adopted fixture clock")
                # Use the original launcher as well as its original application and fixture bytes.
                consume_approval(os.environ, consumed_dir(), plan, CANDIDATE)
                launcher = 'import runpy,sys; sys.path.insert(0,"."); runpy.run_module("tools.uat.isolated",run_name="__main__")'
                return subprocess.call([sys.executable, "-I", "-B", "-c", launcher, "--repo", str(ROOT),
                                        "--candidate", CANDIDATE, "native-" + mode], cwd=source)
    return 0


if __name__ == "__main__":
    sys.exit(main())
