import argparse
import json
import re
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
    "telegram-e2e": "telegram-e2e needs --candidate, --run, --bot-id, --test-user-id, --window-start, --window-end and "
                    "--bot-api-ipv4, a clean checkout of the candidate, an owner-prepared tmpfs run root, the "
                    "separately approved network digest, owner-provisioned credentials and a dedicated test-user session "
                    "(see tools/uat/isolated/NATIVE-TELEGRAM.md).",
    "deploy-verify": "deploy-verify is a read-only specification only and needs separate approval; no mode is implemented.",
}


def _scratch():
    with environment.directory(Path("/tmp")) as fd:
        info = os.fstat(fd)
        tgt.refuse(info.st_uid != 0 or not info.st_mode & stat.S_ISVTX, "/tmp is not a protected sticky directory")
    return Path(tempfile.mkdtemp(prefix="uat-iso-", dir="/tmp"))


def consumed_dir(env=os.environ):
    """Private host directory for single-use approval markers (`UAT_ISOLATED_CONSUMED_DIR`, default under HOME)."""
    path = Path(env.get("UAT_ISOLATED_CONSUMED_DIR") or Path.home() / ".dincharya-uat-consumed")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    tgt.refuse(path.is_symlink() or path.stat().st_mode & 0o077 or path.stat().st_uid != os.getuid(),
               "consumption directory is not private")
    return path


def native_run(candidate, plan_mode, repo=environment.REPO, *, worker_archive=None, worker_pins=None,
               worker_source_out=None, consumed=None):
    deadline = environment.Deadline()
    env = os.environ
    if (plan_mode not in environment.NATIVE_MODES or env.get(environment.ALLOW_ENV) != environment.ALLOW_VALUE
            or not environment.COMMIT.fullmatch(str(candidate))
            or not environment.re.fullmatch(r"[0-9a-f]{64}", env.get(environment.GATE_ENV, ""))):
        print("refused: native execution requires exact revision and approved plan digest", file=sys.stderr)
        return environment.EXIT_REFUSED
    # A missing or mismatched digest is refused before touching Docker.
    plan = environment.build_plan(mode=plan_mode, **(worker_pins or {}))
    reason = environment.gate(env, plan, candidate)
    if reason:
        print(f"refused: {reason}", file=sys.stderr)
        return environment.EXIT_REFUSED
    if plan_mode in environment.WORKER_MODES and worker_archive is None:
        print("refused: native worker requires a reviewed synthetic archive", file=sys.stderr)
        return environment.EXIT_REFUSED
    if plan_mode in (environment.WORKER_RESTART_MODE, environment.WORKER_EXPIRY_MODE):
        # Single use: the approval digest is consumed (O_EXCL) before Docker or any other side effect.
        from .lifecycle import HarnessBlocked
        from .native_worker_restart import consume_approval

        try:
            consume_approval(env, consumed or consumed_dir(env), plan, candidate)
        except (HarnessBlocked, tgt.TargetRefused, OSError) as exc:
            print(f"refused: {exc}", file=sys.stderr)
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
                                             candidate=candidate, deadline=deadline, worker_archive=worker_archive,
                                             worker_source_out=worker_source_out)
        finally:
            signal.signal(signal.SIGTERM, previous)
    except (tgt.TargetRefused, OSError, KeyboardInterrupt) as exc:
        info["failure"] = type(exc).__name__
    if base is not None:
        if info.get("cleanup", {}).get("clean") or (code == environment.EXIT_REFUSED and "log" not in info):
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


def _candidate_tree(repo, candidate, run):
    rc, out = run(["git", "--no-replace-objects", "-C", str(repo), "rev-parse", f"{candidate}^{{tree}}"], timeout=30)
    text = (out.decode() if isinstance(out, bytes) else out).strip()
    tgt.refuse(rc != 0 or not re.fullmatch(r"[0-9a-f]{40}", text), "candidate tree id unavailable")
    return text


def _telegram_export(repo, candidate, root):
    deadline = environment.Deadline()
    return environment.export_source(repo, candidate, root / "source",
                                     deadline.runner(environment.SubprocessRunner(root), deadline.work),
                                     lambda: deadline.remaining(deadline.work))


def telegram_plan(values, repo=environment.REPO):
    """Render the telegram-e2e template (offline, no credential or network access). With a candidate the template is
    built from the verified export of that commit (exactly what the host driver will build) and, with every binding,
    the approval digest is printed; without one it is a working-tree preview and no digest is issued."""
    from .telegram import e2e

    out = {"approval_digest_rule": "sha256(canonical({template, candidate, bot_id, test_user_id, window_start, "
                                   "window_end, run, bot_api_ipv4, drain_start, tree}))",
           "status": "NOT EXECUTED: network step requires the exact owner grant"}
    if values["candidate"] and environment.COMMIT.fullmatch(values["candidate"]):
        values = values | {"tree": _candidate_tree(repo, values["candidate"], environment.SubprocessRunner())}
        out["candidate_tree"] = values["tree"]
        with tempfile.TemporaryDirectory(prefix="uat-telegram-plan-", dir="/tmp") as temporary:
            root = Path(temporary)
            _telegram_export(repo, values["candidate"], root)
            plan, _ = e2e.build_plan(root / "source", (root / "source" / e2e.MANIFEST).read_bytes())
        out["source"] = "verified export of the candidate"
        if all(v is not None for v in values.values()):
            out["approval_digest"] = e2e.approval_digest(plan, **values)
    else:
        plan, _ = e2e.build_plan(repo)
        out["source"] = "working tree preview (no approval digest without a candidate export)"
    out |= {"template_digest": e2e.template_digest(plan), "plan": plan}
    print(json.dumps(out, indent=1))
    return 0


def _clean_checkout(repo, candidate, run):
    rc, head = run(["git", "--no-replace-objects", "-C", str(repo), "rev-parse", "HEAD"], timeout=30)
    rc2, status = run(["git", "--no-replace-objects", "-C", str(repo), "status", "--porcelain", "--untracked-files=all"],
                      timeout=30)
    head = head.decode() if isinstance(head, bytes) else head
    tgt.refuse(rc != 0 or rc2 != 0 or head.strip() != candidate or status.strip(),
               "the launcher must run from a clean checkout of exactly the candidate commit")


def telegram_run(values, repo, *, env=None, home=None, runner=None, execve=os.execve, mountinfo=None, fstype=None):
    """Outer launcher: verify a clean candidate checkout and the owner-prepared tmpfs run root, export the verified
    commit tree into <root>/source, then REPLACE this process with the host driver from that export (python -I)."""
    from .telegram import live

    env = os.environ if env is None else env
    home = Path.home() if home is None else home
    runner = runner or environment.SubprocessRunner()
    try:
        tgt.check_environment(env)
        _clean_checkout(repo, values["candidate"], runner)
        values = values | {"tree": _candidate_tree(repo, values["candidate"], runner)}
        root = live.check_root(Path(env.get("UAT_TELEGRAM_ROOT", "")), home, expected=set(), mountinfo=mountinfo,
                               fstype=fstype)
        _telegram_export(repo, values["candidate"], root)
    except tgt.TargetRefused as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return environment.EXIT_REFUSED
    host = root / "source" / "tools" / "uat" / "isolated" / "telegram" / "host.py"
    argv = [sys.executable, "-I", "-B", str(host), "--root", str(root), "--candidate", values["candidate"],
            "--run", values["run"], "--bot-id", str(values["bot_id"]), "--test-user-id", str(values["user_id"]),
            "--window-start", str(values["window_start"]), "--window-end", str(values["window_end"]),
            "--bot-api-ipv4", values["bot_api_ipv4"], "--tree", values["tree"]] + (["--drain-start"] if values["drain_start"] else [])
    from .telegram import e2e

    child_env = {"HOME": str(home), "PATH": "/usr/bin:/bin:/usr/local/bin", "LC_ALL": "C.UTF-8",
                 e2e.ALLOW_ENV: env.get(e2e.ALLOW_ENV, ""), e2e.GATE_ENV: env.get(e2e.GATE_ENV, "")}
    execve(sys.executable, argv, child_env)
    return environment.EXIT_REFUSED  # only reached with an injected execve


def main(argv=None):
    p = argparse.ArgumentParser(prog="python3 -m tools.uat.isolated")
    native_commands = tuple(f"native-{mode}" for mode in environment.NATIVE_MODES)
    p.add_argument("mode", choices=("plan", "smoke", "functional", "telegram-e2e", "deploy-verify", "milestone",
                                    *native_commands))
    p.add_argument("--out", default=None, help="report directory (default: none, summary to stdout)")
    p.add_argument("--persistence", choices=("offline", "real"), default="offline")
    p.add_argument("--candidate", default=None, help="immutable 40-hex candidate commit (plan, native-smoke)")
    p.add_argument("--plan-mode", choices=("functional", *environment.NATIVE_MODES, "telegram-e2e"))
    p.add_argument("--run", default=None, help="telegram-e2e run profile from the L2 manifest")
    for name in ("--bot-id", "--test-user-id", "--window-start", "--window-end"):
        p.add_argument(name, type=int, default=None)
    p.add_argument("--bot-api-ipv4", default=None, help="owner-verified api.telegram.org IPv4 (telegram-e2e)")
    p.add_argument("--drain-start", action="store_true", help="owner-granted single /start drain (telegram-e2e)")
    p.add_argument("--repo", type=Path, default=environment.REPO, help="local Git object source")
    p.add_argument("--worker-archive", type=Path, help="private reviewed synthetic custom dump (native worker)")
    p.add_argument("--worker-archive-sha256", help="reviewed synthetic custom dump digest")
    p.add_argument("--worker-history-sha256", help="reviewed synthetic source history digest")
    p.add_argument("--worker-source-out", type=Path, help="empty mode-0700 archive review directory outside Git")
    a = p.parse_args(argv)
    worker_pins = {"worker_archive_sha256": a.worker_archive_sha256, "worker_history_sha256": a.worker_history_sha256}
    worker_plan = a.mode == "plan" and a.plan_mode in environment.WORKER_MODES
    worker_run = a.mode.removeprefix("native-") in environment.WORKER_MODES
    if not (worker_plan or worker_run) and any((*worker_pins.values(), a.worker_archive)):
        p.error("worker archive arguments require a civil-worker profile")
    if worker_plan and a.worker_archive is not None:
        p.error("worker plan rendering takes digests only")
    if not worker_plan and not worker_run:
        worker_pins = {}
    if (a.worker_source_out is not None) != (a.mode == "native-worker-source"):
        p.error("native-worker-source requires its own --worker-source-out directory")
    values = {"candidate": a.candidate, "bot_id": a.bot_id, "user_id": a.test_user_id,
              "window_start": a.window_start, "window_end": a.window_end, "run": a.run, "bot_api_ipv4": a.bot_api_ipv4}
    if a.mode == "plan" and a.plan_mode == "telegram-e2e":
        return telegram_plan(values | {"drain_start": a.drain_start}, a.repo)
    if a.mode == "telegram-e2e" and all(v is not None for v in values.values()):
        return telegram_run(values | {"drain_start": a.drain_start}, a.repo)
    if a.mode in NOT_AVAILABLE:
        print(NOT_AVAILABLE[a.mode], file=sys.stderr)
        return 2
    if a.mode == "native-smoke":
        if a.plan_mode not in (None, "smoke", "functional"):
            p.error("native-smoke requires the smoke profile")
        return native_run(a.candidate, a.plan_mode or "smoke", a.repo)
    if a.mode in native_commands:
        if a.plan_mode is not None:
            p.error("native execution command selects its own plan mode")
        return native_run(a.candidate, a.mode.removeprefix("native-"), a.repo,
                          worker_archive=a.worker_archive, worker_pins=worker_pins, worker_source_out=a.worker_source_out)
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
                plan = environment.build_plan(source, mode=plan_mode, **worker_pins)
        else:
            plan = environment.build_plan(mode=plan_mode, **worker_pins)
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
