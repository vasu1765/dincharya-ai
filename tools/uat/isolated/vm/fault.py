"""Host monotonic clock and the VM half of exact unknown-delivery recovery."""

from dataclasses import asdict, dataclass
import time
from typing import Protocol

from . import ENVIRONMENT, ROLES, Refused, finite, hex_value, require


class Inconclusive(Refused):
    """A fault or clock witness is incomplete. The journey cannot pass."""


@dataclass(frozen=True)
class HostSample:
    utc: float
    monotonic: float
    boottime: float


def host_sample():
    return HostSample(time.clock_gettime(time.CLOCK_REALTIME), time.monotonic(),
                      time.clock_gettime(time.CLOCK_BOOTTIME))


class Clocks:
    def __init__(self, monotonic=time.monotonic, sample=host_sample):
        self.monotonic, self.sample = monotonic, sample
        self.baseline = sample()
        self.failed = False

    def _compare(self, old, new):
        bound = ENVIRONMENT["clock_skew_seconds"]
        require(all(finite(value) for row in (old, new) for value in asdict(row).values()), "invalid host clock")
        elapsed = new.monotonic - old.monotonic
        require(elapsed >= 0 and abs(new.utc - old.utc - elapsed) <= bound
                and abs(new.boottime - old.boottime - elapsed) <= 0.050, "host clock drift or suspend")

    def verify(self, call, guest_utc, deadline):
        """The injected oracle adapter converts a validated clock result to UTC seconds."""
        require(not self.failed, "clock gate is already inconclusive")
        try:
            witnesses = {}
            for role in ROLES:
                before = self.sample()
                self._compare(self.baseline, before)
                stop = min(deadline, before.monotonic + ENVIRONMENT["clock_sample_seconds"])
                utc = guest_utc(role, call(role, "clock", {}, stop))
                after = self.sample()
                self._compare(before, after)
                self._compare(self.baseline, after)
                skew = ENVIRONMENT["clock_skew_seconds"]
                require(after.monotonic <= stop and finite(utc) and before.utc - skew <= utc <= after.utc + skew,
                        "guest clock skew or timeout")
                witnesses[role] = utc
            return witnesses
        except Exception:
            self.failed = True
            raise Inconclusive("INCONCLUSIVE-CLOCK") from None


@dataclass(frozen=True)
class WorkerTarget:
    database: str
    slot: int
    attempt: int
    operation: str
    worker_pid: int
    worker_start_ticks: int

    def check(self):
        require(isinstance(self.database, str) and self.database.isascii() and self.database.isdecimal()
                and 0 < len(self.database) <= 20 and int(self.database) > 0
                and isinstance(self.operation, str) and 0 < len(self.operation) <= 64
                and all(char in "0123456789abcdef-" for char in self.operation)
                and all(type(value) is int and value > 0 for value in
                        (self.slot, self.attempt, self.worker_pid, self.worker_start_ticks)),
                "incomplete exact worker and operation identity")


@dataclass(frozen=True)
class Handoff:
    target: WorkerTarget
    witness_id: str
    transport_handoff: bool
    settlement_barrier_held: bool
    durable_settlement: bool


@dataclass(frozen=True)
class Kill:
    handoff: Handoff
    exact_process_gone: bool
    database: str
    database_alive: bool
    durable_settlement: bool


@dataclass(frozen=True)
class Recovered:
    target: WorkerTarget
    witness_id: str
    database: str
    quarantined: bool
    worker_fenced: bool


class FaultWire(Protocol):
    """Normalize schema-validated responses without adding wire commands."""

    def args(self, command: str, **context) -> dict: ...

    def handoff(self, result: dict) -> Handoff | None: ...

    def kill(self, result: dict) -> Kill: ...

    def recovered(self, result: dict) -> Recovered: ...

    def client_witness(self, result: dict) -> object: ...


@dataclass(frozen=True)
class Observation:
    kill_started: float
    verified_kill: float
    observe_until: float
    client_cursor: object


class WorkerFault:
    """Drive arm/status/kill/recover through the app control agent, one attempt only."""

    def __init__(self, admission, port, wire: FaultWire, clocks, guest_utc, *, pause=time.sleep):
        binding = admission.binding
        require(binding["run"] == "fault-unknown" and binding["recovery"] is True,
                "worker recovery is outside the exact grant")
        self.admission, self.port, self.wire = admission, port, wire
        self.clock, self.guest_utc, self.pause = clocks, guest_utc, pause
        limits = binding["limits"]
        self.end = admission.deadline - limits["cleanup_seconds"] - limits["postflight_seconds"]
        self.started = self.recovery_attempted = self.observation_checked = self.complete = False
        self.handoff = self.observation = self.post_until = None

    def _call(self, role, command, args, deadline):
        require(self.clock.monotonic() < deadline <= self.end, "fault control budget elapsed")
        return self.port.call(role, command, args, deadline)

    def _check_clocks(self):
        self.clock.verify(self._call, self.guest_utc, self.end)

    def kill_worker(self, target: WorkerTarget):
        require(not self.started, "worker fault already attempted")
        self.started = True
        try:
            target.check()
            self._check_clocks()
            # Establish a client cursor before arming. Fetches must retain events
            # from the kill command's in-flight interval as well as later events.
            watermark = self.wire.client_witness(
                self._call("client", "fetch", self.wire.args("fetch"), self.end))
            require(watermark is not None, "client observation cursor missing")
            now = self.clock.monotonic
            limits = self.admission.binding["limits"]
            lease_end = min(now() + limits["lease_wait_seconds"],
                            self.end - limits["unknown_observation_seconds"]
                            - limits["post_recovery_observation_seconds"] - 2 * limits["rpc_seconds"])
            args = self.wire.args("arm-fault", target=target)
            self._call("app", "arm-fault", args, lease_end)
            while True:
                result = self._call("app", "status", self.wire.args("status", target=target), lease_end)
                handoff = self.wire.handoff(result)
                if handoff is not None:
                    break
                self.pause(min(0.2, max(0, lease_end - now())))
            require(type(handoff) is Handoff and type(handoff.target) is WorkerTarget, "invalid handoff witness")
            handoff.target.check()
            require(handoff.target == target and hex_value(handoff.witness_id, 32)
                    and handoff.transport_handoff is True and handoff.settlement_barrier_held is True
                    and handoff.durable_settlement is False, "transport handoff or settlement barrier unproven")
            kill_started = now()
            response = self._call("app", "kill-worker", self.wire.args("kill-worker", handoff=handoff), lease_end)
            verified_kill = now()
            kill = self.wire.kill(response)
            require(type(kill) is Kill and kill.handoff == handoff and kill.exact_process_gone is True
                    and kill.database_alive is True and kill.database == target.database and
                    kill.durable_settlement is False, "exact in-flight worker kill unproven")
            self._check_clocks()
            self.handoff = handoff
            self.observation = Observation(kill_started, verified_kill,
                                           verified_kill + limits["unknown_observation_seconds"], watermark)
            return self.observation
        except Exception:
            raise Inconclusive("INCONCLUSIVE-FAULT") from None

    def recover(self, observation):
        now = self.clock.monotonic
        require(self.observation is not None and observation is self.observation and not self.recovery_attempted
                and now() >= observation.observe_until, "complete verified-kill observation window required")
        self.recovery_attempted = True
        try:
            self._check_clocks()
            target = self.handoff.target
            duration = self.admission.binding["limits"]["post_recovery_observation_seconds"]
            response = self._call("app", "recover", self.wire.args(
                "recover", handoff=self.handoff, selector=self.admission.selector), self.end - duration)
            receipt = self.wire.recovered(response)
            require(type(receipt) is Recovered and receipt.target == target and receipt.database == target.database
                    and receipt.witness_id == self.handoff.witness_id and receipt.quarantined is True
                    and receipt.worker_fenced is True, "same-database quarantine unproven")
            self._check_clocks()
            self.post_until = now() + duration
            require(self.post_until <= self.end, "post-recovery observation exceeds run budget")
            return self.post_until
        except Exception:
            raise Inconclusive("INCONCLUSIVE-FAULT") from None

    def finish_observation(self, verify_oracle):
        """The oracle owns full retrieval, attempt correlation and no-resend proof."""
        require(self.post_until is not None and not self.observation_checked
                and self.post_until <= self.clock.monotonic() < self.end, "post-recovery observation incomplete")
        self.observation_checked = True
        try:
            require(verify_oracle(self.handoff, self.observation, self.post_until) is True,
                    "oracle no-resend witness missing")
            self._check_clocks()
        except Exception:
            raise Inconclusive("INCONCLUSIVE-FAULT") from None
        self.complete = True
