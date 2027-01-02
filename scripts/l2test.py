"""Run the disposable Telegram functional suite (offline by default). See docs/L2_TELEGRAM_TESTING.md."""
import argparse
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.l2test.cases import CASES, ENV_OPTIONS, ISOLATED, PRECHECKS, NotRun  # noqa: E402
from tools.l2test.pg import DockerUnavailable  # noqa: E402
from tools.l2test.runner import Env  # noqa: E402


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mode", choices=("offline", "live"), default="offline")
    p.add_argument("--suite", choices=("m2", "study", "ux", "language", "lunar", "companion", "reliability", "arogya", "vittiya", "chintan", "cards", "history", "steps", "api", "api-http", "actions", "notify", "journeys"), default="m2",
                   help="study: the Adhyayan journeys; ux: buttons, lists and wording; language: ordinary sentences; lunar: warning and continuation; companion: reminder buttons and the morning message; reliability: unconfirmed messages, gaps and crashes; arogya: routines; vittiya: bills; chintan: reflection; cards: the owner's study cards; history: yesterday; steps: the steps of a routine; api: the reads of the app's service; api-http: the service itself over HTTP; actions: changes from the app; notify: reminders on the phone; journeys: what the tests on the phone do, without the phone (all offline only)")
    p.add_argument("--learning", action="store_true", help="run the m2 suite with the learning schema installed and learning off")
    p.add_argument("--m4", action="store_true", help="run any suite with the learning and M4 schema installed")
    p.add_argument("--m5", action="store_true", help="run the m2 suite with the learning, M4 and M5 schema installed")
    p.add_argument("--m6", action="store_true", help="run the m2 suite with the schema up to M6 installed")
    p.add_argument("--m7", action="store_true", help="run any suite with the M7 schema installed as well")
    p.add_argument("--m8", action="store_true", help="include the M8 bills migration")
    p.add_argument("--m9", action="store_true", help="include the M9 reflection migration")
    p.add_argument("--m10", action="store_true", help="include the M10 migration (cards, yesterday, routine steps)")
    p.add_argument("--r1", action="store_true", help="include the R1 migration (Telegram's numbers can start lower)")
    p.add_argument("--m11", action="store_true", help="include the M11 migration (the reads of the app's service)")
    p.add_argument("--m12", action="store_true", help="include the M12 migrations (changes from the app, reminders on the phone)")
    p.add_argument("--case", action="append", help="run only these case ids (repeatable)")
    p.add_argument("--keep-on-failure", action="store_true")
    p.add_argument("--credentials", type=Path, help="live mode: directory with bot.key, telethon.json (0600)")
    args = p.parse_args(argv)
    if args.suite != "m2":
        from importlib import import_module
        from tools.l2test import api, api_http, arogya, cards, chintan, companion, history, language, lunar, reliability, routine_steps, study, ux, vittiya
        suite = {"study": study, "ux": ux, "language": language, "lunar": lunar, "companion": companion, "reliability": reliability, "arogya": arogya, "vittiya": vittiya, "chintan": chintan,
                 "cards": cards, "history": history, "steps": routine_steps, "api": api, "api-http": api_http}.get(args.suite) or import_module(f"tools.l2test.{args.suite}")
        for case, options, precheck in getattr(suite, "OWN_DATABASE", ()):        # a case that needs another one
            ENV_OPTIONS[case], PRECHECKS[case] = options, precheck
        suite = suite.CASES
        if args.mode == "live":
            p.error(f"the {args.suite} suite runs offline only")
        args.m12 = True                 # all need the current schema
        chosen = [c for c in suite if not args.case or c[0] in args.case]
        if len(chosen) != len(set(args.case or [c[0] for c in suite])):
            p.error("unknown case id")
        return run_cases(chosen, args)
    if args.mode == "live":
        from tools.l2test import live
        cases = live.selection(args.case)
        return run_cases(cases, args, **live.prepare(args))
    cases = [c for c in CASES if not args.case or c[0] in args.case]
    unknown = set(args.case or ()) - {c[0] for c in CASES}
    if unknown:
        p.error("unknown case id(s): " + ", ".join(sorted(unknown)))
    return run_cases(cases, args)


def run_cases(cases, args, live=None, api_factory=None):
    """Shared by local and live runs. Exit 0 all passed; 1 any FAIL or CLEANUP-FAILED; 3 nothing failed but a case
    was NOT-RUN (a missing or expired fixture)."""
    results, runnable = [], []
    for case in cases:
        reason = PRECHECKS[case[0]]() if case[0] in PRECHECKS else None
        if reason:
            results.append((case[0], "NOT-RUN", 0.0, reason))
            print(f"NOT-RUN {case[0]}: {reason}", flush=True)
        else:
            runnable.append(case)
    alone = {*ISOLATED, *ENV_OPTIONS}
    shared = [c for c in runnable if c[0] not in alone]
    groups = ([shared] if shared else []) + [[c] for c in runnable if c[0] in alone]
    for group in groups:
        results += run_group(group, args, live=live, api_factory=api_factory)
    passed = sum(r[1] == "PASS" for r in results)
    failed = sum(r[1] in ("FAIL", "CLEANUP-FAILED") for r in results)
    notrun = sum(r[1] == "NOT-RUN" for r in results)
    print(f"{passed}/{len(results)} passed, {failed} failed, {notrun} not run", flush=True)
    if failed:
        return 1
    return 3 if notrun else 0   # 3: nothing failed but the run is INCOMPLETE (a case was NOT-RUN)


def run_group(group, args, live=None, api_factory=None):
    options = ENV_OPTIONS.get(group[0][0], {}) if len(group) == 1 else {}
    if getattr(args, "learning", False):
        options = {**options, "learning": True}
    if getattr(args, "m4", False):
        options = {**options, "m4": True}
    if getattr(args, "m5", False):
        options = {**options, "m5": True}
    if getattr(args, "m6", False):
        options = {**options, "m6": True}
    if getattr(args, "m7", False):
        options = {**options, "m7": True}
    if getattr(args, "m8", False):
        options = {**options, "m8": True}
    if getattr(args, "m9", False):
        options = {**options, "m9": True}
    if getattr(args, "m10", False):
        options = {**options, "m10": True}
    if getattr(args, "r1", False):
        options = {**options, "r1": True}
    if getattr(args, "m11", False):
        options = {**options, "m11": True}
    if getattr(args, "m12", False):
        options = {**options, "m12": True}
    env = Env(keep_on_failure=args.keep_on_failure, live=live, **options)
    results = []
    try:
        env.up(api=api_factory() if api_factory else None)
        env.boot()
        for name, fn in group:
            t0 = time.monotonic()
            try:
                if env.proc.poll() is not None:
                    env.restart(kill=False)
                fn(env)
                if live:
                    env.api.finish_presses()
                results.append((name, "PASS", time.monotonic() - t0, ""))
            except NotRun as exc:
                results.append((name, "NOT-RUN", time.monotonic() - t0, str(exc)))
            except Exception as exc:
                env.failed = True
                results.append((name, "FAIL", time.monotonic() - t0, f"{type(exc).__name__}: {exc}"))
            print(f"{results[-1][1]:5} {name} {results[-1][2]:6.1f}s {results[-1][3]}", flush=True)
        for key, value in env.shared.items():
            if key in ("kill_after_send", "unknown_outcome", "disconnect"):
                print("observed", key, value, flush=True)
    except BaseException:
        env.failed = True
        raise
    finally:
        env.close()
    if env.cleanup_error:
        results.append(("CLEANUP:" + group[0][0], "CLEANUP-FAILED", 0.0, env.cleanup_error))
        print(f"CLEANUP-FAILED {env.pg.name}: {env.cleanup_error}", flush=True)
    return results


if __name__ == "__main__":
    raise SystemExit(main())
