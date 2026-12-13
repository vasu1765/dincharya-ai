"""Host driver for the telegram-e2e live run. Executed ONLY as a file of the verified commit export:

    python3 -I -B <ROOT>/source/tools/uat/isolated/telegram/host.py --root <ROOT> --candidate ... (bindings)

`-I` drops PYTHONPATH, user site and the working directory from the import path; this file then puts exactly its own
export root first. The manifest bytes are read ONCE and both the manifest and the plan template are built from those
bytes and that export, so the approval digest binds the code that later reads credentials. Exit codes: 0 complete,
1 incomplete, 2 usage, 64 refused, 65 blocked (prerequisite fence, before any grant or credential use).
"""
import argparse
import json
import os
from pathlib import Path
import sys

SOURCE = Path(__file__).resolve().parents[4]


def _confine(root):
    expected = (Path(root) / "source").resolve()
    if SOURCE != expected or not sys.flags.isolated or (SOURCE / ".git").exists():
        print("refused: host driver must run with -I from <root>/source (the verified export)", file=sys.stderr)
        sys.exit(64)
    sys.path[:] = [str(SOURCE)] + [p for p in sys.path if p and not p.startswith(str(SOURCE))]


def main(argv=None):
    p = argparse.ArgumentParser(prog="host.py")
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--candidate", required=True)
    p.add_argument("--run", required=True)
    p.add_argument("--bot-id", type=int, required=True)
    p.add_argument("--test-user-id", type=int, required=True)
    p.add_argument("--window-start", type=int, required=True)
    p.add_argument("--window-end", type=int, required=True)
    p.add_argument("--bot-api-ipv4", required=True)
    p.add_argument("--drain-start", action="store_true")
    a = p.parse_args(argv)
    _confine(a.root)
    from tools.uat.isolated import environment
    from tools.uat.isolated import target as tgt
    from tools.uat.isolated.telegram import e2e, live

    values = {"candidate": a.candidate, "bot_id": a.bot_id, "user_id": a.test_user_id, "window_start": a.window_start,
              "window_end": a.window_end, "run": a.run, "bot_api_ipv4": a.bot_api_ipv4, "drain_start": a.drain_start}
    try:
        raw = (SOURCE / e2e.MANIFEST).read_bytes()      # the one read of the manifest bytes
        plan, manifest = e2e.build_plan(SOURCE, raw)
        tgt.check_environment(os.environ)
        code, summary = live.run_live(plan, manifest, values, os.environ, home=Path.home(), repo=SOURCE, root=a.root,
                                      runner=environment.SubprocessRunner())
    except e2e.Blocked as exc:
        print(f"blocked: {exc}", file=sys.stderr)
        return environment.EXIT_BLOCKED
    except tgt.TargetRefused as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return environment.EXIT_REFUSED
    print(json.dumps(summary, indent=1, default=str))
    return code


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(main())
