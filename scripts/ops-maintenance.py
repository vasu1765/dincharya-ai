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
    m.add_argument("--force", action="store_true", help="run even if the last scrub is recent")
    m.add_argument("--clear-failure", action="store_true", help="owner acknowledgement of an earlier failure")
    s = sub.add_parser("supervise")
    s.add_argument("--config", required=True)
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
                                   clear_failure=args.clear_failure)
    halted = []
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: halted.append(1))

    def spawn(argv, cwd):
        return subprocess.Popen(argv, cwd=cwd, stdin=subprocess.DEVNULL, close_fds=True,
                                env={"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(Path.home()), "LC_ALL": "C"})

    reason = ops.supervise(cfg, runner, spawn, TOOLS, state=state, notifier=notifier, halt=lambda: bool(halted))
    state.log("supervisor ended: " + reason)
    return 0 if reason in ("halted", "window_ended", "already_running") else 1


if __name__ == "__main__":
    raise SystemExit(main())
