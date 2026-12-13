import argparse
import json
import os
from pathlib import Path
import shutil
import signal
import stat
import sys
import tempfile

from . import environment, report, runner
from . import target as tgt

NOT_AVAILABLE = {
    "telegram-e2e": "telegram-e2e needs --candidate, --run, --bot-id, --test-user-id, --window-start and --window-end, the "
                    "separately approved network digest, owner-provisioned credentials and a dedicated test-user session "
                    "(see tools/uat/isolated/NATIVE-TELEGRAM.md).",
    "deploy-verify": "deploy-verify is a read-only specification only and needs separate approval; no mode is implemented.",
}


def _scratch():
    with environment.directory(Path("/tmp")) as fd:
        info = os.fstat(fd)
        tgt.refuse(info.st_uid != 0 or not info.st_mode & stat.S_ISVTX, "/tmp is not a protected sticky directory")
    return Path(tempfile.mkdtemp(prefix="uat-iso-", dir="/tmp"))


def native_run(candidate, plan_mode, repo=environment.REPO):
    deadline = environment.Deadline()
    env = os.environ
    if (plan_mode not in environment.NATIVE_MODES or env.get(environment.ALLOW_ENV) != environment.ALLOW_VALUE
            or not environment.COMMIT.fullmatch(str(candidate))
            or not environment.re.fullmatch(r"[0-9a-f]{64}", env.get(environment.GATE_ENV, ""))):
        print("refused: native execution requires exact revision and approved plan digest", file=sys.stderr)
        return environment.EXIT_REFUSED
    # A missing or mismatched digest is refused before touching Docker.
    plan = environment.build_plan(mode=plan_mode)
    reason = environment.gate(env, plan, candidate)
    if reason:
        print(f"refused: {reason}", file=sys.stderr)
        return environment.EXIT_REFUSED
    if plan_mode == environment.LUNAR_MODE:
        from datetime import datetime
        from zoneinfo import ZoneInfo
        from .lunar_fixture import allow_clock

        if not allow_clock(datetime.now(ZoneInfo("Asia/Kolkata"))):
            print("refused: outside exact lunar fixture clock window", file=sys.stderr)
            return environment.EXIT_REFUSED
    base = None
    code, info = 1, {}
    nonce = tgt.Target.new_nonce()

    def interrupted(_signal, _frame):
        raise KeyboardInterrupt

    try:
        tgt.check_environment(env)
        base = _scratch()
        root = base / f"uat-isolated-{nonce}"
        root.mkdir(mode=0o700)
        target = tgt.Target.create(root, nonce, env=env, allowed_base=base)
        for path in (target.socket_dir, target.state_dir):
            path.mkdir(mode=0o700)
        previous = signal.signal(signal.SIGTERM, interrupted)
        try:
            code, info = environment.execute(plan, env, target, environment.SubprocessRunner(root), repo=repo,
                                             candidate=candidate, deadline=deadline)
        finally:
            signal.signal(signal.SIGTERM, previous)
    except (tgt.TargetRefused, OSError, KeyboardInterrupt) as exc:
        info["failure"] = type(exc).__name__
    if base is not None:
        if info.get("cleanup", {}).get("clean"):
            try:
                deadline.remaining(deadline.end)
                shutil.rmtree(base)
                deadline.remaining(deadline.end)
                info["host_cleanup"] = "removed"
            except (OSError, tgt.TargetRefused):
                info["host_cleanup"] = "failed"
                info["retained_root"] = str(base)
                code = 1
        else:
            info["host_cleanup"] = "retained for inspection"
            info["retained_root"] = str(base)
    print(json.dumps(info | {"exit": code, "candidate": candidate, "nonce": nonce, "production": "UNVERIFIED"}, indent=1))
    return code


def telegram_plan(values):
    """Render the telegram-e2e template (offline, no credential or network access) and, with every binding, its
    approval digest."""
    from .telegram import e2e

    plan = e2e.build_plan()
    out = {"template_digest": e2e.template_digest(plan), "plan": plan,
           "approval_digest_rule": "sha256(canonical({template, candidate, bot_id, test_user_id, window_start, "
                                   "window_end, run}))", "status": "NOT EXECUTED: network step requires exact owner grant"}
    if all(v is not None for v in values.values()):
        out["approval_digest"] = e2e.approval_digest(plan, candidate=values["candidate"], bot_id=values["bot_id"],
                                                     user_id=values["user_id"], window_start=values["window_start"],
                                                     window_end=values["window_end"], run=values["run"])
    print(json.dumps(out, indent=1))
    return 0


def telegram_run(values, repo):
    from .telegram import e2e, live

    plan = e2e.build_plan(repo)
    manifest, _ = e2e.load_manifest(repo)
    bound = {"candidate": values["candidate"], "bot_id": values["bot_id"], "user_id": values["user_id"],
             "window_start": values["window_start"], "window_end": values["window_end"], "run": values["run"]}
    try:
        tgt.check_environment(os.environ)
        reason = e2e.gate(os.environ, plan, int(__import__("time").time()), **bound)
        if reason:
            print(f"refused: {reason}", file=sys.stderr)
            return environment.EXIT_REFUSED
        import httpx  # reviewed runtime dependency; imported only after the gate

        with httpx.Client(timeout=4, trust_env=False, follow_redirects=False) as client:
            code, summary = live.run_live(plan, manifest, bound, os.environ,
                                          home=Path.home(), repo=repo, runner=environment.SubprocessRunner(),
                                          http_client=client)
    except e2e.Blocked as exc:
        print(f"blocked: {exc}", file=sys.stderr)
        return environment.EXIT_BLOCKED
    except tgt.TargetRefused as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return environment.EXIT_REFUSED
    print(json.dumps(summary, indent=1, default=str))
    return code


def main(argv=None):
    p = argparse.ArgumentParser(prog="python3 -m tools.uat.isolated")
    p.add_argument("mode", choices=("plan", "smoke", "functional", "telegram-e2e", "deploy-verify", "milestone",
                                    "native-smoke", "native-civil-functional", "native-civil-worker", "native-lunar-functional"))
    p.add_argument("--out", default=None, help="report directory (default: none, summary to stdout)")
    p.add_argument("--persistence", choices=("offline", "real"), default="offline")
    p.add_argument("--candidate", default=None, help="immutable 40-hex candidate commit (plan, native-smoke)")
    p.add_argument("--plan-mode", choices=("functional", *environment.NATIVE_MODES, "telegram-e2e"))
    p.add_argument("--run", default=None, help="telegram-e2e run profile from the L2 manifest")
    for name in ("--bot-id", "--test-user-id", "--window-start", "--window-end"):
        p.add_argument(name, type=int, default=None)
    p.add_argument("--repo", type=Path, default=environment.REPO, help="local Git object source")
    a = p.parse_args(argv)
    values = {"candidate": a.candidate, "bot_id": a.bot_id, "user_id": a.test_user_id,
              "window_start": a.window_start, "window_end": a.window_end, "run": a.run}
    if a.mode == "plan" and a.plan_mode == "telegram-e2e":
        return telegram_plan(values)
    if a.mode == "telegram-e2e" and all(v is not None for v in values.values()):
        return telegram_run(values, a.repo)
    if a.mode in NOT_AVAILABLE:
        print(NOT_AVAILABLE[a.mode], file=sys.stderr)
        return 2
    if a.mode == "native-smoke":
        if a.plan_mode in (*environment.FUNCTIONAL_MODES, environment.LUNAR_MODE, "telegram-e2e"):
            p.error("native-smoke requires the smoke profile")
        return native_run(a.candidate, a.plan_mode or "smoke", a.repo)
    if a.mode in ("native-civil-functional", "native-civil-worker", "native-lunar-functional"):
        if a.plan_mode is not None:
            p.error("native execution command selects its own plan mode")
        return native_run(a.candidate, a.mode.removeprefix("native-"), a.repo)
    if a.mode == "plan":
        plan_mode = a.plan_mode or "smoke"
        source_sha = None
        if a.candidate and environment.COMMIT.fullmatch(a.candidate):
            deadline = environment.Deadline()
            with tempfile.TemporaryDirectory(prefix="uat-plan-", dir="/tmp") as temporary:
                root = Path(temporary)
                source = root / "source"
                source_sha = environment.export_source(a.repo, a.candidate, source,
                    deadline.runner(environment.SubprocessRunner(root), deadline.work),
                    lambda: deadline.remaining(deadline.work))
                plan = environment.build_plan(source, mode=plan_mode)
        else:
            plan = environment.build_plan(mode=plan_mode)
        out = {"template_digest": environment.plan_digest(plan), "plan": plan,
               "approval_digest_rule": "sha256(canonical({template: template_digest, candidate: <40-hex sha>}))"}
        if a.candidate:
            out["candidate"] = a.candidate
            out["source_sha256"] = source_sha
            if not plan.get("fixture_blocker"):
                out["approval_digest"] = environment.approval_digest(plan, a.candidate)
        if a.plan_mode == "functional":
            out["status"] = "DRAFT: same harness, not authorized, native-smoke refuses it"
        if plan.get("fixture_blocker"):
            out["status"] = f"BLOCKED: {plan['fixture_blocker']}"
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
