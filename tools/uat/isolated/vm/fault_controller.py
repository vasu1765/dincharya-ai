"""Guest-side fault controller: the EXTERNAL settlement-barrier seam for the unknown-outcome fault (no product change).

`WorkerFaultController` implements the app guest's `arm-fault`, `kill-worker` and `recover` commands (the `worker`
argument of `app_agent.AppAgent`) over four narrow collaborators the native guest supplies and that this module never
constructs. It holds no credential and no SQL text.

* `TransportWitness`: a transport wrapper on the worker's Bot API stream. It forwards the request, records
  `transport-ack` at the first upstream response byte and then WITHHOLDS the response (`barrier-held`), so the worker
  cannot commit a settlement. It owns the single strictly increasing witness counter. Because the worker dies before it
  can record the send, the wrapper must report the held send itself (`sent_fact`: message id, chat, text digest, date);
  the executor correlates a user-observed delivery of the unknown outcome with that bot-side fact. A wrapper that cannot
  see the plaintext request and response therefore cannot qualify this seam and the case stays INCONCLUSIVE.
* `WorkerProcess`: identifies the exact worker (pid and start ticks), delivers SIGKILL and proves the death.
* `Cluster`: the identity of the running disposable PostgreSQL cluster (system id and postmaster instance).
* `Reservations`: a read-only lookup of the exact reserved slot, attempt, operation and lease token.
* `Fencer`: the same-database quarantine under the exact recovery grant (no resend, ever).

Everything returned is judged host-side by `fault_ports.VmFaults` and `fault_barrier`; the guest is never trusted.
Offline tests use fakes. Native timing and the real wrapper need independent qualification.
"""

from hashlib import sha256
from typing import Protocol

from ..telegram.l2r_protocol import GuestOutcome


class TransportWitness(Protocol):
    def arm(self, rule: str) -> None: ...

    def events(self) -> list: ...

    def record(self, kind: str, *, pid: int, start_ticks: int, wall: float) -> dict: ...

    def sent_fact(self) -> dict | None: ...    # the held send as a `l2r_protocol.sent_fact` (the app never recorded it)

    def release(self) -> None: ...


class WorkerProcess(Protocol):
    def current(self) -> dict: ...                       # {"pid", "start_ticks"}

    def kill(self, pid: int, start_ticks: int) -> dict: ...   # {"gone": bool, "wall": float}


class Cluster(Protocol):
    def identity(self) -> dict: ...                      # l2r_protocol.cluster_fact


class Reservations(Protocol):
    def reservation(self, rule: str) -> dict | None: ...   # database, slot, attempt, operation, lease_token, lease


class Fencer(Protocol):
    def quarantine(self, handoff: dict) -> dict: ...     # {"quarantined": bool, "worker_fenced": bool}


class WorkerFaultController:
    def __init__(self, witness, process, cluster, reservations, fencer, *, mono, wall):
        self.witness, self.process, self.cluster = witness, process, cluster
        self.reservations, self.fencer, self.mono, self.wall = reservations, fencer, mono, wall
        self.rule = self.killed = self.last_handoff = None
        self.recovered = False

    def handoff(self):
        """The exact in-flight window, or None. Reported through `status` and re-verified by the host."""
        if self.rule is None or self.killed is not None:
            return self.last_handoff if self.killed is not None else None
        kinds = [event["kind"] for event in self.witness.events()]
        if "transport-ack" not in kinds or "barrier-held" not in kinds or "settlement-commit" in kinds:
            return None
        reserved = self.reservations.reservation(self.rule)
        worker = self.process.current()
        if reserved is None:
            return None
        ack = next(event for event in self.witness.events() if event["kind"] == "transport-ack")
        witness_id = sha256(f"{self.rule}:{reserved['operation']}:{reserved['attempt']}:{ack['seq']}".encode()).hexdigest()[:32]
        self.last_handoff = {"database": reserved["database"], "rule": self.rule, "slot": reserved["slot"],
                             "attempt": reserved["attempt"], "operation": reserved["operation"],
                             "worker_pid": worker["pid"], "worker_start_ticks": worker["start_ticks"],
                             "lease_token": reserved["lease_token"], "witness_id": witness_id,
                             "transport_handoff": True, "settlement_barrier_held": True, "durable_settlement": False}
        return dict(self.last_handoff)

    def _worker_confirmed_dead(self):
        """The kill result said gone AND the exact leased instance is no longer the current worker."""
        if self.killed is None or self.killed.get("gone") is not True or self.last_handoff is None:
            return False
        try:
            current = self.process.current()
        except GuestOutcome:
            return True                               # no live worker instance
        return (current["pid"], current["start_ticks"]) != (self.last_handoff["worker_pid"],
                                                              self.last_handoff["worker_start_ticks"])

    def held_send(self):
        return self.witness.sent_fact() if self.rule is not None else None

    def handle(self, command, args, end):
        if command == "arm-fault":
            if args["kind"] != "kill-application" or self.rule is not None:
                raise GuestOutcome("refused")        # pause and egress faults are host controls; one fault per run
            establish = getattr(self.reservations, "establish", None)
            if establish is not None:
                establish(args["rule"], chat=args.get("chat"))              # the exact intended notification, derived BEFORE injection; refuses
            self.rule = args["rule"]
            self.witness.arm(self.rule)
            return {"verified": True, "lease": None, "armed_mono": self.mono()}
        if command == "kill-worker":
            handoff = self.handoff()
            if (self.killed is not None or handoff is None or handoff["rule"] != args["rule"]
                    or handoff["witness_id"] != args.get("witness_id")):
                raise GuestOutcome("refused")
            self.witness.record("kill-issued", pid=0, start_ticks=0, wall=self.wall())
            death = self.process.kill(handoff["worker_pid"], handoff["worker_start_ticks"])
            gone = death["gone"] is True
            self.witness.record("process-gone", pid=handoff["worker_pid"], start_ticks=handoff["worker_start_ticks"],
                                wall=death["wall"])
            self.killed = death
            events = self.witness.events()
            reserved = self.reservations.reservation(self.rule)
            settled = reserved is None or any(event["kind"] == "settlement-commit" for event in events)
            return {"verified": gone and not settled, "lease": reserved["lease"] if reserved else None,
                    "killed_wall": death["wall"], "worker_state": "killed" if gone else "running",
                    "handoff": handoff, "exact_process_gone": gone, "database_alive": True,
                    "durable_settlement": settled, "witness": {"events": events, "cluster": self.cluster.identity()}}
        if command == "recover":
            if (self.killed is None or self.recovered or self.last_handoff is None
                    or args["rule"] != self.last_handoff["rule"] or not self._worker_confirmed_dead()):
                raise GuestOutcome("refused")        # the barrier is never released for a worker not CONFIRMED dead
            self.recovered = True
            self.witness.release()
            fenced = self.fencer.quarantine(self.last_handoff)
            return {"verified": fenced["quarantined"] is True and fenced["worker_fenced"] is True,
                    "grant_sha256": args["grant_sha256"], "handoff": self.last_handoff,
                    "quarantined": fenced["quarantined"], "worker_fenced": fenced["worker_fenced"],
                    "cluster": self.cluster.identity()}
        raise GuestOutcome("refused")


class HandoffStatusReader:
    """Wrap the app guest's evidence reader so `status` also reports the exact in-flight handoff (when one exists).
    `read` is delegated untouched: the controller never sees or alters SQL evidence."""

    def __init__(self, reader, controller):
        self.reader, self.controller = reader, controller

    def read(self, statement, deadline):
        return self.reader.read(statement, deadline)

    def status(self, deadline):
        result = dict(self.reader.status(deadline))
        handoff = self.controller.handoff()
        if handoff is not None:
            result["handoff"] = handoff
        held = self.controller.held_send()
        if held is not None and held["message_id"] not in {fact["message_id"] for fact in result["sent"]}:
            result["sent"] = [*result["sent"], held]
        return result
