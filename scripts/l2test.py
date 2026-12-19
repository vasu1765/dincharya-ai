"""Run the disposable Telegram functional suite (offline by default). See docs/L2_TELEGRAM_TESTING.md."""
import argparse
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.l2test.cases import CASES, ISOLATED  # noqa: E402
from tools.l2test.pg import DockerUnavailable  # noqa: E402
from tools.l2test.runner import Env  # noqa: E402


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mode", choices=("offline", "live"), default="offline")
    p.add_argument("--case", action="append", help="run only these case ids (repeatable)")
    p.add_argument("--keep-on-failure", action="store_true")
    p.add_argument("--credentials", type=Path, help="live mode: directory with bot.key, telethon.json (0600)")
    args = p.parse_args(argv)
    if args.mode == "live":
        from tools.l2test import live
        return live.main(args)
    cases = [c for c in CASES if not args.case or c[0] in args.case]
    shared = [c for c in cases if c[0] not in ISOLATED]
    groups = ([shared] if shared else []) + [[c] for c in cases if c[0] in ISOLATED]
    results = []
    for group in groups:
        results += run_group(group, args)
    print(f"{sum(r[1] == 'PASS' for r in results)}/{len(results)} passed", flush=True)
    return 0 if all(r[1] == "PASS" for r in results) else 1


def run_group(group, args):
    env = Env(keep_on_failure=args.keep_on_failure)
    results = []
    try:
        env.up()
        env.boot()
        for name, fn in group:
            t0 = time.monotonic()
            try:
                if env.proc.poll() is not None:
                    env.restart(kill=False)
                fn(env)
                results.append((name, "PASS", time.monotonic() - t0, ""))
            except Exception as exc:
                env.failed = True
                results.append((name, "FAIL", time.monotonic() - t0, f"{type(exc).__name__}: {exc}"))
            print(f"{results[-1][1]:5} {name} {results[-1][2]:6.1f}s {results[-1][3]}", flush=True)
        for key, value in env.shared.items():
            if key in ("kill_after_send", "unknown_outcome"):
                print("observed", key, value, flush=True)
    except BaseException:
        env.failed = True
        raise
    finally:
        env.close()
    return results


if __name__ == "__main__":
    raise SystemExit(main())
