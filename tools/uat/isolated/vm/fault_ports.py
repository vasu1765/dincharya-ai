"""Connect the executor's fault actions to host controls and typed guest witnesses."""

from . import ENVIRONMENT, finite
from ..telegram import receipts
from ..telegram.userclient import UncertainOutcome


class VmFaults:
    def __init__(self, ports, control, clocks, sleep):
        self.ports, self.control, self.clocks, self.sleep = ports, control, clocks, sleep
        self.active = self.handoff = self.lease = self.killed = None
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
        armed = self._app("arm-fault", {"kind": kind, "rule": rule}, deadline)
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
        slot = receipts.index(snap, "slot")[str(lease["slot"])]
        reservation = receipts.index(snap, "delivery_reservation").get(handoff["operation"], {})
        if (lease["slot"] != handoff["slot"] or lease["attempts"] != handoff["attempt"]
                or lease["operations"] != [handoff["operation"]] or slot.get("lease") != handoff["lease_token"]
                or reservation.get("lease") != handoff["lease_token"]):
            raise receipts.Inconclusive("handoff differs from the independent SQL reservation")
        before = self.clocks.sample().utc
        killed = self._app("kill-worker", {"rule": rule, "witness_id": handoff["witness_id"]}, deadline)
        kill_wall = killed["killed_wall"]
        skew = ENVIRONMENT["clock_skew_seconds"]
        if (killed["verified"] is not True or killed.get("handoff") != handoff or killed["worker_state"] != "killed"
                or not killed.get("exact_process_gone") or not killed.get("database_alive")
                or killed.get("durable_settlement") is not False or killed["lease"] != lease
                or not finite(kill_wall) or not before - skew <= kill_wall <= self.clocks.sample().utc + skew):
            raise receipts.Inconclusive("process death before durable settlement is unverified")
        self.handoff, self.lease, self.killed = handoff, lease, now()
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
        if (recovered["verified"] is not True or recovered["grant_sha256"] != token
                or recovered["handoff"] != self.handoff
                or recovered["quarantined"] is not True or recovered["worker_fenced"] is not True):
            raise receipts.Inconclusive("recovery did not prove the same lease and grant")
        return {"verified": True, "grant_sha256": token}
