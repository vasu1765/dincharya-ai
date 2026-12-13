"""Package B: positive in-horizon Adhika acceptance behind a disposable VM clock.

Linux time namespaces do not virtualize CLOCK_REALTIME, and the existing
launcher must never change the host, WSL, Docker Desktop or production clock.
This module therefore binds the future-date journey to a disposable QEMU guest
that boots with its own emulated RTC (``-rtc base=<future>,clock=vm``), has no
network device, reads its inputs from read-only drives and returns evidence on
one small scratch drive that the host reads only after the guest powered off.

Inside the guest the unchanged dispatcher, PostgreSQL 17, signer and fixture
oracle all read the same guest realtime clock. Nothing here relaxes the
400-day projection, the 300-second sunrise guard or production code. The plan
is rendered offline; execution needs owner provisioning and exact OD-09
authorization. A blocked plan cannot be approved by a matching digest.
"""
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
import re

from dincharya.daily_review import IST

from . import lifecycle, target
from .native_lunar import BEFORE, SINGLE, LunarFunctional

PROFILE = "adhika-timeshift"
TARGET_DAY = date(2031, 8, 25)
HORIZON_DAYS = 400
ADHIKA_PROFILE = "annual/adhika"
REQUEST = "Schedule {} every year on Shukla Saptami Bhadrapada at 9 AM; Amanta; {}; review"
AUTOMATIC = "automatic future occurrences"
CLOCK_TOLERANCE_SECONDS = 2
HOST_SEPARATION_DAYS = 300
MEMORY_MIB = 2048
CPUS = 2
DIGEST = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class Phase:
    """One fresh guest boot. ``window`` is a half-open IST date interval."""
    name: str
    rtc_base: datetime
    window: tuple
    cases: tuple

    def allows(self, now):
        return self.window[0] <= now.astimezone(IST).date() < self.window[1]


PHASES = (
    # Every date in the window is more than 400 days before 25 Aug 2031.
    Phase("out-of-horizon", datetime(2030, 7, 15, 9, tzinfo=IST),
          (date(2030, 7, 1), date(2030, 7, 20)), ("ADH-TS-BIND", "ADH-TS-OUT-OF-HORIZON")),
    # After the profile's first day (1 Aug 2031) and inside the 400-day horizon.
    Phase("in-horizon", datetime(2031, 8, 3, 9, tzinfo=IST),
          (date(2031, 8, 2), date(2031, 8, 20)), ("ADH-TS-BIND", "ADH-TS-ORDINARY-MISMATCH", "ADH-TS-POSITIVE")),
)
PHASE_BY_NAME = {phase.name: phase for phase in PHASES}

for _phase in PHASES:
    _first, _last = _phase.window[0], _phase.window[1] - timedelta(days=1)
    if _phase.name == "out-of-horizon":
        assert (TARGET_DAY - _last).days > HORIZON_DAYS
    else:
        assert date(2031, 8, 1) <= _first and (TARGET_DAY - _first).days <= HORIZON_DAYS
    assert _phase.allows(_phase.rtc_base)


# ----------------------------------------------------------------- host side

@dataclass(frozen=True)
class Provisioning:
    """Owner-provisioned, nonsecret inputs. Any ``None`` keeps the plan blocked."""
    qemu_binary: str | None = None
    qemu_version: str | None = None
    kvm_access: bool = False
    guest_image: str | None = None
    guest_image_sha256: str | None = None
    input_image_sha256: str | None = None

    def blockers(self):
        missing = []
        if not self.qemu_binary or not self.qemu_binary.startswith("/") or not self.qemu_version:
            missing.append("qemu-system-x86_64 is not installed and version-pinned")
        if not self.kvm_access:
            missing.append("the test account cannot open /dev/kvm")
        if not self.guest_image or not self.guest_image.startswith("/"):
            missing.append("no owner-provisioned guest image path")
        for name in ("guest_image_sha256", "input_image_sha256"):
            if not DIGEST.fullmatch(getattr(self, name) or ""):
                missing.append(f"{name} is not a pinned SHA-256")
        return missing


def qemu_argv(provisioning, phase, *, input_image, evidence_image):
    """Exact guest command. No network device, read-only inputs, discarded root overlay."""
    rtc = phase.rtc_base.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    return [
        provisioning.qemu_binary, "-nodefaults", "-no-user-config", "-no-reboot",
        "-machine", "q35,accel=kvm", "-cpu", "host", "-smp", str(CPUS), "-m", str(MEMORY_MIB),
        "-rtc", f"base={rtc},clock=vm,driftfix=none",
        "-nic", "none", "-display", "none", "-serial", "stdio", "-snapshot",
        "-drive", f"if=virtio,format=qcow2,file={provisioning.guest_image}",
        "-drive", f"if=virtio,format=raw,readonly=on,file={input_image}",
        "-drive", f"if=virtio,format=raw,file={evidence_image}",
    ]


FORBIDDEN_ARGS = ("-netdev", "-net", "-virtfs", "-fsdev", "-chardev", "-monitor", "-qmp", "-gdb", "-s",
                  "-device", "-incoming", "-loadvm", "-daemonize", "-enable-kvm")


def validate_argv(argv, provisioning, phase):
    """Refuse any guest command that could reach a network, a host path or another clock."""
    target.refuse(argv[0] != provisioning.qemu_binary, "unexpected guest binary")
    target.refuse(any(arg in FORBIDDEN_ARGS for arg in argv), "forbidden guest device or channel")
    pairs = dict(zip(argv[1::1], argv[2::1]))
    target.refuse(pairs.get("-nic") != "none", "guest network device present")
    target.refuse("-snapshot" not in argv, "guest root overlay is not discarded")
    rtc = phase.rtc_base.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    target.refuse(pairs.get("-rtc") != f"base={rtc},clock=vm,driftfix=none", "guest clock is not the phase clock")
    drives = [value for flag, value in zip(argv, argv[1:]) if flag == "-drive"]
    target.refuse(len(drives) != 3 or "readonly=on" not in drives[1], "unexpected guest drives")
    target.refuse(any(",clock=host" in arg or "clock=rt" in arg for arg in argv), "guest clock follows the host")
    return argv


def render_plan(candidate, provisioning, *, input_image="<input.raw>", evidence_image="<evidence.raw>"):
    """Deterministic plan JSON and digest. Blocked plans carry their exact reasons."""
    target.refuse(not re.fullmatch(r"[0-9a-f]{40}", candidate or ""), "candidate must be an exact commit")
    blockers = provisioning.blockers()
    phases = []
    for phase in PHASES:
        argv = qemu_argv(provisioning, phase, input_image=input_image, evidence_image=evidence_image)
        if not blockers:
            validate_argv(argv, provisioning, phase)
        phases.append({"name": phase.name, "rtc_base": phase.rtc_base.isoformat(),
                       "window_ist": [d.isoformat() for d in phase.window], "cases": list(phase.cases),
                       "argv": argv})
    plan = {
        "profile": PROFILE, "candidate": candidate, "status": "blocked" if blockers else "ready",
        "blockers": blockers, "target_day": TARGET_DAY.isoformat(), "horizon_days": HORIZON_DAYS,
        "sunrise_guard_seconds": 300, "adhika_profile": ADHIKA_PROFILE,
        "guest": {"memory_mib": MEMORY_MIB, "cpus": CPUS, "network": "none",
                  "image_sha256": provisioning.guest_image_sha256,
                  "input_image_sha256": provisioning.input_image_sha256,
                  "qemu_version": provisioning.qemu_version},
        "limits": {"overall_seconds": 900, "child_seconds": 300, "cleanup_reserve_seconds": 60,
                   "phases": len(PHASES), "retries": 0},
        "phases": phases,
    }
    raw = json.dumps(plan, sort_keys=True, separators=(",", ":")).encode()
    return plan, sha256(raw).hexdigest()


def approve(plan, digest, approved):
    """A blocked plan is never executable, whatever digest is offered."""
    target.refuse(plan["status"] != "ready", "time-shift plan is blocked: " + "; ".join(plan["blockers"]))
    target.refuse(digest != approved, "time-shift plan digest does not match the exact authorization")
    return digest


def check_clock_agreement(phase, samples, host_sample):
    """Guest realtime, PostgreSQL, application, signer and fixture clocks agree and are not the host's.

    ``samples`` maps each guest source to an aware datetime read inside the guest;
    ``host_sample`` is the host realtime recorded by the launcher at boot.
    """
    required = {"guest_realtime", "postgres", "application", "signer"}
    target.refuse(set(samples) != required, "incomplete guest clock evidence")
    values = list(samples.values())
    target.refuse(any(v.tzinfo is None for v in values + [host_sample]), "naive clock sample")
    spread = (max(values) - min(values)).total_seconds()
    target.refuse(spread > CLOCK_TOLERANCE_SECONDS, f"guest clocks disagree by {spread:.3f} s")
    target.refuse(not all(phase.allows(v) for v in values), "guest clock outside the reviewed phase window")
    separation = abs((samples["guest_realtime"] - host_sample).days)
    target.refuse(separation < HOST_SEPARATION_DAYS, "guest clock is not separated from the host clock")
    return {"spread_seconds": round(spread, 3), "ist_date": samples["postgres"].astimezone(IST).date().isoformat(),
            "host_separation_days": separation}


def check_host_clock_integrity(before, after, *, tolerance_seconds=2.0):
    """Host (realtime, monotonic) pairs around the run: realtime advanced only by elapsed time."""
    (real0, mono0), (real1, mono1) = before, after
    drift = abs((real1 - real0) - (mono1 - mono0))
    target.refuse(mono1 < mono0 or drift > tolerance_seconds, f"host realtime clock changed during the run ({drift:.3f} s)")
    return round(drift, 3)


# ---------------------------------------------------------------- guest side

class TimeShiftAdhika(LunarFunctional):
    """Runs only inside the disposable guest; the phase selects the clock window."""
    phase = None
    clock_refusal = "outside the reviewed time-shift phase window"

    @classmethod
    def for_phase(cls, phase):
        return type(f"TimeShiftAdhika_{phase.name.replace('-', '_')}", (cls,),
                    {"phase": phase, "allow_clock": staticmethod(phase.allows)})

    def ask(self, title, kind):
        assert "first occurrence" in self.text(REQUEST.format(title, kind)).lower()

    def out_of_horizon(self):
        pin = self.publication(ADHIKA_PROFILE)
        assert (TARGET_DAY - self.today).days > HORIZON_DAYS
        self.ask("UAT Adhika", "Adhika")
        assert self.text(AUTOMATIC) == SINGLE
        assert not self.state["proposal"] and not self.state["occurrence"]
        return {"profile": pin, "clock_ist": self.today.isoformat(), "refused": "out-of-horizon"}

    def ordinary_mismatch(self):
        pin = self.publication(ADHIKA_PROFILE)
        self.ask("UAT Ordinary", "ordinary")
        assert self.text(AUTOMATIC) == SINGLE
        assert not self.state["proposal"]
        return {"profile": pin, "refused": "ordinary request does not match the Adhika profile"}

    def positive(self):
        pin = self.index["files"][f"{ADHIKA_PROFILE}.profile"]
        assert pin in self.state["lunar_profile"], "ADH-TS-ORDINARY-MISMATCH must publish the profile first"
        assert 0 < (TARGET_DAY - self.today).days <= HORIZON_DAYS
        self.ask("UAT Adhika", "Adhika")
        draft = self.calendar_draft(AUTOMATIC, self.spec("UAT Adhika", (TARGET_DAY.isoformat(),), 9),
                                    profiles=(pin,), contains=(BEFORE,))
        proof = self.approve(draft)
        (binding,) = [row for row in self.state["lunar_generic_occurrence"].values() if row["rule"] == draft.rule]
        assert binding["identity"]["intercalation"] == "adhika" and binding["identity"]["month"] == "bhadrapada"
        return {"profile": pin, "selected_day": TARGET_DAY.isoformat(), "approval": proof}


CASES = {
    "ADH-TS-BIND": None,
    "ADH-TS-OUT-OF-HORIZON": TimeShiftAdhika.out_of_horizon,
    "ADH-TS-ORDINARY-MISMATCH": TimeShiftAdhika.ordinary_mismatch,
    "ADH-TS-POSITIVE": TimeShiftAdhika.positive,
}


def run_phase(phase, harness, index, files):
    """Guest child: one phase, fail-closed, every case accounted for."""
    results = [{"id": case, "outcome": "not-run"} for case in phase.cases]
    report = {"profile": PROFILE, "phase": phase.name, "evidence": "real-persistence-guest-clock",
              "results": results, "child_cleanup": "not-opened"}
    row = results[0]
    try:
        harness.bind()
        suite = TimeShiftAdhika.for_phase(phase)(harness, index, files)
        row.update(outcome="pass", proof={"epoch": harness.epoch, "ist_date": suite.today.isoformat()})
        for row in results[1:]:
            suite.same_database_day()
            row.update(outcome="pass", proof=CASES[row["id"]](suite))
    except Exception as exc:  # recorded, never retried
        row.update(outcome="blocked" if isinstance(exc, lifecycle.HarnessBlocked) else "fail",
                   diagnostic={"exception": type(exc).__name__, "stage": row["id"]})
    finally:
        try:
            harness.close()
            report["child_cleanup"] = "closed"
        except Exception:
            report["child_cleanup"] = "failed"
    return report
