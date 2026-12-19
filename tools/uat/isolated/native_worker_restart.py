"""W-04 (WORKER-RECOVERY-OFFLINE-02): native-gated worker process restart, journal reopen and receipt custody probe.

PREPARED, NOT EXECUTED. Nothing in the offline suite starts a process, opens PostgreSQL or touches Docker.
`run_native` refuses before any side effect unless the separate exact owner grant digest is presented and has not been
consumed. This module adds no settlement authority: it observes that a real worker restart neither resends nor
reconciles an uncertain slot, that the journal reopens at the independently held tip, and that receipt custody is
unchanged and still authenticates. Reviewed recovery stays in `ReviewedPostgresReceipt`.

Native sequence, one grant, one fresh disposable cluster, serial:
  1. capture   slot, reservation, outcome and attempt rows, journal head, tip custody, receipt vault digests, pids.
  2. kill      the real worker process (SIGKILL, no clean shutdown) and prove its advisory ownership is released.
  3. reopen    the journal with `SegmentedJournal.open(trusted_head=<independent tip>)` and rebind the tip custodian.
  4. respawn   a new real worker process against the same cluster; prove a new OS pid and a new backend pid.
  5. verify    quarantine (uncertain stays uncertain, no pending/sent/new attempt), no transport call, unchanged
               reservations and outcomes, journal head equal to the independent tip, every receipt in the vault still
               authenticates under its claim and the vault inventory (names and byte digests) is unchanged.
"""
from dataclasses import dataclass
from hashlib import sha256
import os
from pathlib import Path
from time import monotonic, sleep

from dincharya.authority_journal import canonical
from dincharya.segmented_journal import SegmentedJournal

from .lifecycle import HarnessBlocked

MODE = "worker-restart-custody"
GRANT_ENV = "DINCHARYA_WORKER_RESTART_GRANT"
OWNERSHIP_WAIT_S = 10
LOCK_SQL = """SELECT pid FROM pg_locks WHERE database=(SELECT oid FROM pg_database WHERE datname=current_database())
              AND locktype='advisory' AND classid=943821 AND objid=2 AND objsubid=2 AND granted"""
PLAN_STEPS = ("capture", "kill-worker", "release-proof", "reopen-journal", "respawn-worker", "verify-custody")


class RestartMismatch(AssertionError):
    """A restart changed state it must preserve."""


def plan_digest(argv):
    """Digest of the exact reviewed child command and ordered steps. The grant binds it."""
    return sha256(canonical({"mode": MODE, "steps": list(PLAN_STEPS), "argv": list(argv)})).hexdigest()


def grant_digest(candidate, system_id, argv):
    """What the owner approves: one candidate commit, one cluster identity, one reviewed child command."""
    if not (isinstance(candidate, str) and len(candidate) == 40 and set(candidate) <= set("0123456789abcdef")):
        raise HarnessBlocked("candidate must be a 40-hex commit")
    return sha256(canonical({"grant": MODE, "candidate": candidate, "system": str(system_id),
                             "plan": plan_digest(argv)})).hexdigest()


def consume_grant(environ, marker_dir, candidate, system_id, argv):
    """Refuse unless the exact digest is presented and unused; record consumption BEFORE any side effect."""
    expected = grant_digest(candidate, system_id, argv)
    if environ.get(GRANT_ENV) != expected:
        raise HarnessBlocked("separate exact owner grant for worker restart custody is absent or does not match")
    marker = Path(marker_dir) / f"{expected}.consumed"
    try:
        os.close(os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
    except FileExistsError:
        raise HarnessBlocked("worker restart grant was already consumed") from None
    return expected


def file_digests(root):
    root = Path(root)
    return {p.name: sha256(p.read_bytes()).hexdigest() for p in sorted(root.iterdir()) if p.is_file()}


@dataclass(frozen=True)
class Captured:
    slots: dict
    reservations: dict
    outcomes: dict
    attempts: dict
    head: dict
    tip: dict
    vault: dict
    transport_calls: int
    worker_pid: int
    backend_pid: int


class WorkerRestartProbe:
    """Logic only. Every collaborator is injected: PostgreSQL, process control, journal paths and the vault."""

    def __init__(self, *, admin, rows, spawn, journal_path, journal_key, tip, receipts, receipt_claims, transport_calls,
                 backend_pid, sleeper=sleep, clock=monotonic):
        self.admin, self.rows, self.spawn = admin, rows, spawn
        self.journal_path, self.journal_key, self.tip = journal_path, journal_key, tip
        self.receipts, self.receipt_claims, self.transport_calls = receipts, receipt_claims, transport_calls
        self.backend_pid, self.sleep, self.clock = backend_pid, sleeper, clock
        self.worker = None
        self.journal = None

    def capture(self, journal, worker):
        rows = self.rows()
        return Captured(slots=rows["slot"], reservations=rows["journal_delivery_reservation"],
                        outcomes=rows["journal_delivery_outcome"], attempts=rows["attempt"], head=dict(journal.head),
                        tip=self.tip.read(), vault=file_digests(self.receipts.root),
                        transport_calls=self.transport_calls(), worker_pid=worker.pid, backend_pid=self.backend_pid())

    def release_proof(self):
        deadline = self.clock() + OWNERSHIP_WAIT_S
        while self.admin.execute(LOCK_SQL).fetchall():
            if self.clock() >= deadline:
                raise HarnessBlocked("killed worker still holds advisory ownership")
            self.sleep(0.05)

    def run(self, journal, worker):
        """`journal` is the open writer, `worker` the real running process handle (pid, kill, wait)."""
        before = self.capture(journal, worker)
        worker.kill()
        if worker.wait(OWNERSHIP_WAIT_S) is None:
            raise HarnessBlocked("worker process did not exit after kill")
        self.release_proof()
        journal.close()
        reopened = SegmentedJournal.open(self.journal_path, self.journal_key, trusted_head=self.tip.read())
        reopened.bind_tip_custodian(self.tip)
        self.journal = reopened
        self.worker = self.spawn()
        if self.worker.pid == before.worker_pid:
            raise RestartMismatch("respawned worker reused the killed pid")
        self.verify(before, reopened, self.worker)
        return before

    def verify(self, before, journal, worker):
        after = self.capture(journal, worker)
        problems = []
        if after.backend_pid == before.backend_pid:
            problems.append("backend session was not replaced")
        if len(self.admin.execute(LOCK_SQL).fetchall()) != 1:
            problems.append("restarted worker does not hold exactly one ownership lock")
        for name in ("slots", "reservations", "outcomes", "attempts"):
            if getattr(after, name) != getattr(before, name):
                problems.append(f"{name} changed across restart")  # includes uncertain->pending/sent, resend, new attempt
        for ident, slot in before.slots.items():
            if slot["state"] == "uncertain" and after.slots[ident]["state"] != "uncertain":
                problems.append(f"quarantined slot {ident} left uncertain")
        if after.transport_calls != before.transport_calls:
            problems.append("restart called the transport")
        if after.head != before.head or after.head != after.tip or after.tip != before.tip:
            problems.append("journal head differs from the independent tip")
        if after.vault != before.vault:
            problems.append("receipt vault inventory or bytes changed")
        for claim, operation, evidence in self.receipt_claims:
            if not self.receipts.authenticate(claim, operation, evidence):
                problems.append(f"receipt {operation} no longer authenticates")
        if problems:
            raise RestartMismatch("; ".join(problems))
        return after


def run_native(environ, marker_dir, candidate, system_id, argv, probe_factory):
    """Entry point reserved for the separately granted native session. Never called by the offline suite."""
    consume_grant(environ, marker_dir, candidate, system_id, argv)
    probe, journal, worker = probe_factory()
    return probe.run(journal, worker)
