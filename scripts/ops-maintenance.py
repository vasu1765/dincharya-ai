"""Command line for dincharya.ops_maintenance: ``maintenance`` and ``supervise``. Never launches Orkestra or agents."""
from pathlib import Path
import argparse
import signal
import subprocess
import sys

TOOLS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TOOLS))

from dincharya import ops_maintenance as ops  # noqa: E402


def notifier_for(cfg, state):
    sender = None
    if cfg["TELEGRAM_TOKEN_FILE"]:
        import httpx
        client = httpx.Client(timeout=5, trust_env=False, follow_redirects=False, transport=httpx.HTTPTransport(retries=0, trust_env=False))
        sender = ops.telegram_sender(cfg, client)
    return ops.Notifier(state, sender)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    m = sub.add_parser("maintenance")
    m.add_argument("--config", required=True)
    m.add_argument("--dry-run", action="store_true")
    m.add_argument("--force", action="store_true", help="run even if not due")
    m.add_argument("--clear-failure", action="store_true", help="owner acknowledgement of an earlier failure (clears the pause)")
    m.add_argument("--acknowledge-interrupted", action="store_true", help="owner acknowledgement of an interrupted run")
    s = sub.add_parser("supervise")
    s.add_argument("--config", required=True)
    s.add_argument("--clear-latch", action="store_true", help="owner clears the terminal restart-budget latch")
    args = parser.parse_args(argv)
    cfg = ops.load_config(args.config)
    if args.action == "maintenance" and args.dry_run:
        ops.print_plan(cfg, TOOLS)
        return 0
    state = ops.State(cfg.path("STATE_DIR"))
    state.ensure()
    notifier = notifier_for(cfg, state)
    runner = ops.SubprocessRunner(cfg)
    if args.action == "maintenance":
        return ops.run_maintenance(cfg, runner, TOOLS, state=state, notifier=notifier, force=args.force,
                                   clear_failure=args.clear_failure, acknowledge_interrupted=args.acknowledge_interrupted)
    if args.clear_latch:
        ops.Budget(state.dir).clear()
        state.log("owner cleared the restart-budget latch")
        return 0
    halted = []
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: halted.append(1))

    def spawn(argv, cwd):
        return subprocess.Popen(argv, cwd=cwd, stdin=subprocess.DEVNULL, close_fds=True,
                                env={"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(Path.home()), "LC_ALL": "C"})

    reason = ops.supervise(cfg, runner, spawn, TOOLS, state=state, notifier=notifier, halt=lambda: bool(halted))
    state.log("supervisor ended: " + reason)
    # 78 and 79 are terminal: excluded from scheduler restarts (systemd RestartPreventExitStatus).
    return {"halted": 0, "window_ended": 0, "already_running": 0, "restart_limit": 78, "restart_latched": 78, "worker_stuck": 79}.get(reason, 1)


if __name__ == "__main__":
    raise SystemExit(main())
