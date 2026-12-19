"""Connect the executor's fault actions to host controls and typed guest witnesses."""

from . import ENVIRONMENT, Refused, finite
from . import fault_barrier
from ..telegram import receipts
from ..telegram.userclient import UncertainOutcome


class VmFaults:
    def __init__(self, ports, control, clocks, sleep, *, database_id=None):
        self.ports, self.control, self.clocks, self.sleep = ports, control, clocks, sleep
        # the system identifier read INDEPENDENTLY of the app guest (the evidence reader's own pinned identity)
        self.database_id = database_id
        self.active = self.handoff = self.lease = self.killed = self.cluster = self.trail = None
        self.recovery_attempted = False

    def _remaining(self, deadline):
        left = min(self.ports.deadline, deadline) - self.clocks.monotonic()
        if left <= 0:
            raise receipts.Inconclusive("fault deadline elapsed")
        return left

    def _app(self, name, args, deadline):
        try:
            return self.ports.call("app", name, args, self._remaining(deadline))
        except UncertainOutcome:
            raise receipts.Inconclusive("worker command outcome is uncertain") from None

    def apply(self, kind, case_id, context):
        if self.active is not None:
            raise receipts.Inconclusive("fault already attempted")
        self.active = kind
        rule, deadline = context["rule"], context["deadline"]
        if kind == "pause-application":
            return {"verified": self.control.pause(deadline) is True}
        if kind == "disconnect-egress":
            lease = receipts.lease_of(receipts.parse_snapshot(self.ports.snapshot()), rule, "pending")
            self.lease = lease
            return {"verified": self.control.disconnect(deadline) is True, "lease": lease}
        if kind != "kill-application":
            raise receipts.Inconclusive("fault outside the VM review scope")

        record = self.ports.admission.binding
        if record["run"] != "fault-unknown" or record["recovery"] is not True:
            raise receipts.Inconclusive("unknown-outcome recovery is outside the exact owner record")
        now = self.clocks.monotonic
        deadline = min(now() + ENVIRONMENT["lease_wait_seconds"], deadline,
                       self.ports.deadline - ENVIRONMENT["unknown_observation_seconds"]
                       - ENVIRONMENT["post_recovery_observation_seconds"] - 2 * ENVIRONMENT["rpc_seconds"])
        chat = record["identities"]["test_user_id"]     # the owner record's synthetic test-user chat (cross-checked by the guest)
        armed = self._app("arm-fault", {"kind": kind, "rule": rule, "chat": chat}, deadline)
        if armed["verified"] is not True:
            raise receipts.Inconclusive("settlement barrier was not armed")
        while True:
            status = self._app("status", {}, deadline)
            handoff = status.get("handoff")
            if handoff is not None:
                break
            self.sleep(min(self._remaining(deadline), 0.2))
        if (handoff["rule"] != rule or not handoff["transport_handoff"] or not handoff["settlement_barrier_held"]
                or handoff["durable_settlement"]):
            raise receipts.Inconclusive("exact transport handoff and settlement boundary unproven")
        snap = receipts.parse_snapshot(self.ports.snapshot())
        lease = receipts.lease_of(snap, rule, "sending")
        # The pinned snapshot has no slot lease column: the lease token is the reservation's own `lease`, which must also
        # be the token of one attempt row of the leased slot (the same identity `receipts` joins on).
        reservation = receipts.index(snap, "delivery_reservation").get(handoff["operation"], {})
        if (lease["slot"] != handoff["slot"] or lease["attempts"] != handoff["attempt"]
                or lease["operations"] != [handoff["operation"]]
                or reservation.get("lease") != handoff["lease_token"]
                or handoff["lease_token"] not in lease["attempt_tokens"]):
            raise receipts.Inconclusive("handoff differs from the independent SQL reservation")
        if self.database_id is None or handoff["database"] != self.database_id:
            raise receipts.Inconclusive("handoff names a database other than the independently read cluster")
        before = self.clocks.sample().utc
        killed = self._app("kill-worker", {"rule": rule, "witness_id": handoff["witness_id"]}, deadline)
        kill_wall = killed["killed_wall"]
        skew = ENVIRONMENT["clock_skew_seconds"]
        witness = killed.get("witness")
        if witness is None:
            raise receipts.Inconclusive("verified kill carries no settlement-barrier witness")
        try:
            fault_barrier.require_unknown_window(witness["events"], handoff, kill_wall)
            fault_barrier.require_same_cluster(witness["cluster"], witness["cluster"], handoff)
        except Refused as exc:
            raise receipts.Inconclusive(str(exc)) from None
        if (killed["verified"] is not True or killed.get("handoff") != handoff or killed["worker_state"] != "killed"
                or not killed.get("exact_process_gone") or not killed.get("database_alive")
                or killed.get("durable_settlement") is not False or killed["lease"] != lease
                or not finite(kill_wall) or not before - skew <= kill_wall <= self.clocks.sample().utc + skew):
            raise receipts.Inconclusive("process death before durable settlement is unverified")
        self.handoff, self.lease, self.killed, self.cluster = handoff, lease, now(), witness["cluster"]
        self.trail = {"kind": kind, "rule": rule, "handoff": handoff, "lease": lease, "kill_wall": kill_wall,
                      "events": witness["events"], "cluster_at_kill": witness["cluster"],
                      "database_id": self.database_id, "killed_mono": self.killed}
        return {"verified": True, "lease": lease, "kill_wall": kill_wall,
                "witness": handoff["witness_id"]}

    def release(self, kind):
        if self.active != kind:
            return {"verified": False}
        if kind == "pause-application":
            return {"verified": self.control.resume(self.ports.deadline) is True}
        if kind == "disconnect-egress":
            return {"verified": self.control.reconnect(self.ports.deadline) is True}
        return {"verified": False}

    def recover(self, kind, fault):
        if kind == "disconnect-egress":
            return self.release(kind)
        token = self.ports.admission.selector
        if (kind != "kill-application" or self.active != kind or self.handoff is None or self.recovery_attempted
                or fault["rule"] != self.handoff["rule"] or fault["grant_sha256"] != token
                or self.clocks.monotonic() < self.killed + ENVIRONMENT["unknown_observation_seconds"]):
            raise receipts.Inconclusive("recovery is outside the exact fault and observation window")
        self.recovery_attempted = True
        end = self.ports.deadline - ENVIRONMENT["post_recovery_observation_seconds"]
        recovered = self._app("recover", {"kind": kind, "rule": fault["rule"], "grant_sha256": token}, end)
        try:
            fault_barrier.require_same_cluster(self.cluster, recovered.get("cluster"), self.handoff)
        except Refused as exc:
            raise receipts.Inconclusive(str(exc)) from None
        if (recovered["verified"] is not True or recovered["grant_sha256"] != token
                or recovered["handoff"] != self.handoff
                or recovered["quarantined"] is not True or recovered["worker_fenced"] is not True):
            raise receipts.Inconclusive("recovery did not prove the same lease and grant")
        self.trail |= {"cluster_at_recover": recovered["cluster"], "grant_sha256": token,
                       "recovered_mono": self.clocks.monotonic()}
        return {"verified": True, "grant_sha256": token}

    def evidence(self):
        """The complete fault/recovery record the aggregate re-verifies. Empty until a fault was applied."""
        if self.active == "kill-application":
            return dict(self.trail) if getattr(self, "trail", None) else {}
        return {"kind": self.active, "lease": self.lease} if self.active else {}
