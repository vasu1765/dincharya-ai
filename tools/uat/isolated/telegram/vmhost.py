"""Independently fenced host orchestrator for the normal-clock VM path."""

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import sys
import time

from ..vm import ENVIRONMENT, MANIFEST, ROLES, canonical, require
from ..vm.admission import endpoint_pins
from ..vm.cleanup import Recovery, verify_stopped
from ..vm.custody import inject
from ..vm.fault import Clocks
from ..vm.plan import qemu_argv, render_units, template_digest
from ..vm.probe import probe_plan, verify_probes
from ..vm.ports import VmPorts
from ..vm.fault_ports import VmFaults

EXIT_BLOCKED = 65
LIVE_TOKEN = object()     # held here only; `e2e.provenance` accepts it from nothing but `drive` below


class NativeOps:
    """Marker base for the reviewed NATIVE adapter (QEMU, systemd, real Telegram guests). No implementation exists in this
    repository and the CLI never constructs one. Only an instance of a subclass makes `drive` claim live provenance;
    a mock, fake or test double never does, so no offline run can be mistaken for Level 2 evidence."""


def load_budgets(raw):
    """The additional environment field leaves Package D's ordered runs intact."""
    manifest = json.loads(raw)
    require(canonical(manifest.get("environment")) == canonical(ENVIRONMENT), "Profile B limits differ")
    require(set(manifest["runs"]) == {*ENVIRONMENT["run_seconds"], "offline"}, "Profile B run profiles differ")
    cases = {case["id"]: case for case in manifest["cases"]}
    require(len(cases) == len(manifest["cases"]) == 24, "the complete 24-case manifest is required")
    expiry = cases["L2-EXPIRY"]
    require("L2-EXPIRY" in manifest["runs"]["main"] and
            [step["seconds"] for step in expiry["steps"] if step["action"] == "wait"] ==
            [ENVIRONMENT["expiry_wait_seconds"]], "exact expiry observation missing")
    for run, runtime in ENVIRONMENT["run_seconds"].items():
        fixed = sum(ENVIRONMENT[f"{phase}_seconds"] for phase in
                    ("probe", "boot", "preflight", "postflight", "cleanup"))
        case_seconds = 0
        for case_id in manifest["runs"][run]:
            case = cases[case_id]
            for step in case["steps"]:
                if step["action"] in {"send", "click"}:
                    case_seconds += case["limits"]["turn_timeout_s"]
                else:
                    case_seconds += step.get("seconds", step.get("timeout_s", 0))
        if run == "fault-unknown":
            fixed += ENVIRONMENT["lease_wait_seconds"]
        require(fixed + case_seconds < runtime, "case waits exceed the run budget")
    return manifest


def offline_plan(raw=None):
    raw = Path(__file__).resolve().parents[4].joinpath(MANIFEST).read_bytes() if raw is None else raw
    load_budgets(raw)
    return {"status": "NOT EXECUTED", "execution": "BLOCKED", "template_sha256": template_digest(),
            "manifest_sha256": sha256(raw).hexdigest(), "limits": ENVIRONMENT,
            "preconditions": ["independent acceptance", "exact owner grant", "credential-free probes"]}


def drive(ops, guest, admission, manifest, clocks, deadline):
    ports = VmPorts(guest, admission, stack=ops.application_stack(admission, deadline),
                    faults=None,
                    clocks=clocks, deadline=deadline, deny=ops.deny_pins(admission),
                    stop_file=ops.stop_path(admission), sleep=ops.sleep)
    ports.faults = VmFaults(ports, ops.host_fault_control(admission), clocks, ops.sleep,
                            database_id=getattr(ops, "database_id", lambda _admission: None)(admission))
    if isinstance(ops, NativeOps):
        ports.token = LIVE_TOKEN
    return ports.execute(manifest, ops.verified_source(admission), clocks=clocks, sleep=ops.sleep)


@dataclass
class OfflineJourney:
    """Orchestration against injected ports only. The CLI never constructs native ports."""

    adapter: object
    monotonic: object = time.monotonic

    def _check_deadline(self, deadline):
        require(self.monotonic() < deadline, "Profile B phase deadline elapsed")

    def _close(self, ops, recovery, media, readback, run):
        """Final cleanup. An adapter that implements `cleanup_record` (the native one) returns the structured
        `cleanup.cleanup_profile` record, which attaches the host witnesses and the credential-removal join and calls
        `recovery.finish` itself only when every witness holds; anything but a clean record refuses, exactly as a
        failing bare `finish` did. Adapters without it keep the bare `recovery.finish`."""
        record_cleanup = getattr(ops, "cleanup_record", None)
        if record_cleanup is None:
            recovery.finish(readback, media)       # no combined evidence exists: removes media, refuses, fence stays open
            return
        record = record_cleanup(recovery, media, readback, run=run)
        require(type(record) is dict and record.get("status") == "clean" and record.get("recovery_closed") is True,
                "cleanup record is not clean; the recovery fence stays open")
        self.cleanup = record

    def run(self, store, admission, manifest_raw, clocks: Clocks):
        manifest = load_budgets(manifest_raw)
        require(clocks.monotonic is self.monotonic, "a single host monotonic clock is required")
        binding = admission.binding
        require(sha256(manifest_raw).hexdigest() == binding["manifest_sha256"], "run manifest pin differs")
        pins = endpoint_pins(binding)
        recovery = Recovery.begin(store, admission)
        ops = self.adapter
        end = admission.deadline - binding["limits"]["cleanup_seconds"]
        invocations = guest = None
        media = ops.media(admission.nonce)
        try:
            invocations = admission.invocations(ops.reserve_units(admission, render_units(pins), end))
            recovery.record_units(invocations)
            self._check_deadline(end)
            spec = probe_plan(admission, invocations)
            probe_end = min(end, self.monotonic() + ENVIRONMENT["probe_seconds"])
            report = ops.probe(spec, probe_end)
            self._check_deadline(probe_end)
            proof = verify_probes(admission, invocations, report, now=self.monotonic())
            # The real overlay and evidence media exist (and are readable by the storage attestation) before any credential
            # medium is populated; boot only consumes them.
            ops.prepare_media(admission, min(end, self.monotonic() + ENVIRONMENT["boot_seconds"]))
            for role in ROLES:
                inject(admission, recovery, media, invocations, proof, ops.owner_sources, ops.verify_storage,
                       role=role, now=self.monotonic())
            args = {role: qemu_argv(role, nonce=admission.nonce, bundle=binding["bundle"], pin=pins[role])
                    for role in ROLES}
            boot_end = min(end, self.monotonic() + ENVIRONMENT["boot_seconds"])
            self._check_deadline(boot_end)
            guest = ops.boot(args, admission, invocations, boot_end)
            self._check_deadline(boot_end)
            # Native corroboration must cover both current invocations, immutable
            # mount/input, credential media separation and the live QEMU limits.
            require(ops.verify_live(guest, admission, proof, end) is True, "live guest boundary unproven")
            clocks.verify(guest.call, ops.guest_utc, end)
            preflight_end = min(end, self.monotonic() + ENVIRONMENT["preflight_seconds"])
            require(ops.preflight(guest, admission, preflight_end) is True, "dedicated Telegram preflight unproven")
            self._check_deadline(preflight_end)
            journey_end = end - ENVIRONMENT["postflight_seconds"]
            self._check_deadline(journey_end)
            result = drive(ops, guest, admission, manifest, clocks, journey_end)
            self._check_deadline(journey_end)
            clocks.verify(guest.call, ops.guest_utc, end)
            require(ops.postflight(guest, admission, end) is True, "dedicated Telegram postflight unproven")
            self._check_deadline(end)
        finally:
            try:
                if guest is not None:
                    guest.close()
            finally:
                if invocations is not None:
                    readback = ops.stop(invocations, admission.deadline)
                    require(self.monotonic() <= admission.deadline, "VM shutdown deadline elapsed")
                    verify_stopped(invocations, readback)
                    try:
                        if guest is not None:
                            require(ops.collect_evidence(media, admission, admission.deadline) is True,
                                    "sanitized guest evidence collection unproven")
                    finally:
                        self._close(ops, recovery, media, readback, binding["run"])
        self._check_deadline(admission.deadline)
        return result


def _mode(argv):
    """Pure classification of the five reviewed invocations. It never raises and never acts."""
    try:
        values = list(argv or [])
        if len(values) == 2 and values[0] == "--approval":
            return "approval"
        from ..vm.supervisor import parse
        parsed = parse(values)
        return parsed[0] if parsed else "unknown"
    except Exception:
        return "unknown"


def gate(mode):
    """The single fence for every launcher mode (--approval, --role, --probe, --attest-storage, --database-id).

    It returns EXIT_BLOCKED for all of them. Lifting the fence is one reviewed change to this function: it would dispatch
    "approval" to the owner admission and the other four modes to `vm.supervisor.main` with a `SubprocessRunner`.
    No flag, environment value or selector reaches this function except the classified mode name."""
    print("blocked: Profile B requires independent acceptance and an exact owner grant", file=sys.stderr)
    return EXIT_BLOCKED


def main(argv=None):
    return gate(_mode(sys.argv[1:] if argv is None else argv))


if __name__ == "__main__":
    raise SystemExit(main())
