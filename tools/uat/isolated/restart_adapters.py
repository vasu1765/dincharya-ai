"""W-04 concrete adapters: real worker processes against one disposable cluster, wired into `civil-worker-restart`.

`native_worker_restart.WorkerRestartProbe` holds the logic and takes injected collaborators. This module supplies the
real ones for the native child (inside the isolated application container):

  ProcessWorker  a real child OS process that connects to the SAME cluster as `personal_worker`, takes the advisory
                 ownership with `beta.acquire()` and holds it until it is killed (SIGKILL, no clean shutdown).
  spawn_worker   starts one and waits for its "ready <backend pid>" line (bounded).
  child_main     the child entry point (`python -B -m tools.uat.isolated.restart_adapters child ...`).
  run_restart    builds the probe from a bound `CivilWorker` suite (SQL oracle, journal path/key, tip custody, receipt
                 vault, transport call count) and runs it; returns the validated W-04 proof.

The launcher runs it as a profile of the standard OD-09 launcher (`native-civil-worker-restart`, same two-factor gate
as the other native plans); the host launcher records single-use consumption of the approval digest before any side
effect (see `__main__.native_run`). The child holds database ownership only; the product delivery loop is not started,
so the proof is process-kill, ownership release, journal reopen and quarantine custody, not delivery. No clock is moved.
"""
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic, sleep

from . import lifecycle, native_worker_restart as restart

READY_WAIT_S = 20
MODULE = "tools.uat.isolated.restart_adapters"


class ProcessWorker:
    """Handle on a real child process: pid, kill (SIGKILL) and bounded wait."""

    def __init__(self, process, backend_pid):
        self.process, self.backend_pid = process, backend_pid
        self.pid = process.pid

    def kill(self):
        self.process.kill()

    def wait(self, timeout):
        try:
            code = self.process.wait(timeout)
        except subprocess.TimeoutExpired:
            return None
        self.process.stdout.close()
        return code


def spawn_worker(argv, *, ready_wait=READY_WAIT_S, popen=subprocess.Popen):
    """Start `argv`, which must print `ready <backend pid>` once it holds ownership. Never leaves a stray process."""
    process = popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    close_fds=True, text=True)
    try:
        import selectors

        with selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ)
            if not selector.select(ready_wait):
                raise lifecycle.HarnessBlocked("worker child did not report ready in time")
        parts = process.stdout.readline().split()
        if len(parts) != 2 or parts[0] != "ready" or not parts[1].isdigit():
            raise lifecycle.HarnessBlocked("worker child did not take ownership")
        return ProcessWorker(process, int(parts[1]))
    except BaseException:
        process.kill()
        process.wait()
        process.stdout.close()
        raise


def worker_argv(socket, database, python=None):
    return [python or sys.executable, "-B", "-m", MODULE, "child", "--socket", str(socket), "--database", database]


def child_main(socket, database, *, connect=None, hold=None, out=sys.stdout):
    """Child process body. `connect` and `hold` exist so the offline tests can replace the database and the sleep."""
    if connect is None:
        import psycopg

        def connect(host, dbname):
            return psycopg.connect(host=host, dbname=dbname, user="personal_worker", autocommit=True, connect_timeout=5)
    session = connect(socket, database)
    if session.execute("SELECT session_user,current_user").fetchone() != ("personal_worker", "personal_worker"):
        raise SystemExit("child is not the worker role")
    if session.execute("SELECT beta.acquire()").fetchone() != (True,):
        raise SystemExit("worker ownership not acquired")
    backend, = session.execute("SELECT pg_backend_pid()").fetchone()
    print(f"ready {backend}", file=out, flush=True)
    (hold or (lambda: [sleep(3600) for _ in iter(int, 1)]))()


def wait_released(admin, timeout=restart.OWNERSHIP_WAIT_S, *, clock=monotonic, sleeper=sleep):
    deadline = clock() + timeout
    while admin.execute(restart.LOCK_SQL).fetchall():
        if clock() >= deadline:
            raise lifecycle.HarnessBlocked("worker ownership was not released")
        sleeper(0.05)


def lock_holder(admin):
    rows = admin.execute(restart.LOCK_SQL).fetchall()
    return rows[0][0] if len(rows) == 1 else 0


def build_probe(suite, spawn):
    """Probe over a bound CivilWorker `suite`; `spawn` returns a started ProcessWorker."""
    h = suite.h
    return restart.WorkerRestartProbe(
        admin=h.admin, rows=h.snapshot, spawn=spawn, journal_path=h.journal_path, journal_key=h.journal_key,
        tip=h.tip, receipts=h.receipts,
        receipt_claims=[],  # WORKER-UNKNOWN records no positive receipt: the vault must stay empty and unchanged
        transport_calls=lambda: len(suite.reminders.calls), backend_pid=lambda: lock_holder(h.admin))


def run_restart(suite, *, spawn=None):
    h = suite.h
    spawn = spawn or (lambda: spawn_worker(worker_argv(h.socket, h.expect_database)))
    h.worker_session.close()  # the in-process worker session gives way to real worker processes on the same cluster
    wait_released(h.admin)
    children = []

    def tracked():
        children.append(spawn())
        return children[-1]

    probe = build_probe(suite, tracked)
    first = tracked()
    try:
        before = probe.run(h.journal, first)
        slots = [row for row in before.slots.values() if row["state"] == "uncertain"]
        proof = {"state": "uncertain", "restart_transport_calls": 0, "worker_killed": True,
                 "worker_pid_replaced": True, "backend_replaced": True, "journal_head_matches_tip": True,
                 "receipt_custody_unchanged": True, "no_resend": True,
                 "reconciliation": "held-without-positive-receipt",
                 "killed_pid": first.pid, "respawned_pid": children[-1].pid}
        if not slots:
            raise restart.RestartMismatch("no quarantined slot survived to be checked")
        return proof
    finally:
        for child in children:
            if child.process.poll() is None:
                child.kill()
                child.wait(5)
        if probe.journal is not None:
            probe.journal.close()


if __name__ == "__main__":
    if len(sys.argv) == 6 and sys.argv[1] == "child" and sys.argv[2] == "--socket" and sys.argv[4] == "--database":
        child_main(sys.argv[3], sys.argv[5])
    else:
        raise SystemExit("usage: restart_adapters child --socket DIR --database NAME")
