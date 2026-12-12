"""Entry point executed INSIDE the pinned app image by the digest-bound native smoke plan (UNEXECUTED here).

Usage: python -B -m tools.uat.isolated.native_smoke smoke --nonce N --expect-database D --expect-system-identifier S ...
Prints one JSON line: {"evidence": "real-persistence", "results": [...]}. Exit 0 only when every scenario passes.
"""
import argparse
import json
import sys
import time

from . import lifecycle, pgharness

SOCKET = "/var/run/postgresql"


def run_smoke(args, harness_factory=None):
    factory = harness_factory or pgharness.PgHarness
    harness = factory(SOCKET, args.owner_id, args.bot_id, args.expect_database, args.expect_system_identifier)
    try:
        try:
            harness.bind()
        except (lifecycle.HarnessBlocked, pgharness.IdentityMismatch) as exc:
            blocked = "blocked" if isinstance(exc, lifecycle.HarnessBlocked) else "fail"
            results = [{"id": "LIFECYCLE-bind", "outcome": blocked, "reason": str(exc), "area": "lifecycle",
                        "classification": "LIFECYCLE", "evidence": "real-persistence", "seconds": 0.0}]
        else:
            now = time.time()
            results = lifecycle.run(harness, now, now + 60, lifecycle.SMOKE_SCENARIOS)
    finally:
        harness.close()
    return {"evidence": "real-persistence", "nonce": args.nonce, "results": results}


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=("smoke", "functional"))
    p.add_argument("--nonce", required=True)
    p.add_argument("--expect-database", required=True)
    p.add_argument("--expect-system-identifier", required=True)
    p.add_argument("--owner-id", type=int, required=True)
    p.add_argument("--bot-id", type=int, required=True)
    args = p.parse_args(argv)
    if args.mode != "smoke":
        print(json.dumps({"evidence": "real-persistence", "results": [], "error": "functional expansion is a DRAFT"}))
        return 2
    out = run_smoke(args)
    print(json.dumps(out))
    return 0 if out["results"] and all(r["outcome"] == "pass" for r in out["results"]) else 1


if __name__ == "__main__":
    sys.exit(main())
