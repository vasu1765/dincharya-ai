"""Package B: disposable KVM clock and signed Adhika acceptance."""
from dataclasses import asdict, dataclass
from datetime import date, datetime, time as wall_time, timedelta, timezone
from hashlib import file_digest as file_sha256, sha256
from importlib.metadata import version
import fcntl
import json
import math
import os
from pathlib import Path
import pwd
import re
import secrets
import shutil
import stat
import subprocess
import time

from dincharya.daily_review import IST

from . import environment, lifecycle, lunar_fixture as fixture, pgharness, qmp_witness, target
from .native_lunar import BEFORE, REPO, SINGLE, LunarFunctional
from .native_smoke import SOCKET, _binding_diagnostic, _fields

PROFILE = "adhika-timeshift"
TARGET_DAY = date(2031, 8, 25)
HORIZON_DAYS = 400
ADHIKA_PROFILE = "annual/adhika"
REQUEST = "Schedule {} every year on Shukla Saptami Bhadrapada at 9 AM; Amanta; {}; review; 15 minutes before"
TITLE = "UAT Adhika"
CLARIFICATION = "Should I schedule only the first date, or later dates automatically too?"
PREVIEW_TIME = "Mon, 25 Aug 2031, 9:00 AM (IST)"
OFFSET_MINUTES = 15
FORECAST_IDENTITY = {"version": 2, "convention": "amanta", "month": "bhadrapada",
                     "intercalation": "adhika", "lunation_cycle": 391, "paksha": "shukla", "tithi": 7}
WINDOW_MATCH = ("annual", 7, "bhadrapada", "amanta")
PROFILE_WINDOW = (date(2031, 8, 1), date(2031, 10, 15))
AUTOMATIC = "automatic future occurrences"
CLOCK_TOLERANCE_SECONDS = 2
HOST_SEPARATION_DAYS = 300
MEMORY_MIB = 2048
CPUS = 2
MANIFEST = "tools/uat/isolated/timeshift-adhika-manifest.json"
INPUT_PINS = ("fixture_index_sha256", "case_manifest_sha256", "migration_chain_sha256")
TOOL_ENV = {"PATH": "/usr/bin:/bin", "LC_ALL": "C"}
RUN_ACCOUNT = "dincharya-vm-time"  # Existing host identity mapped from the generic runbook account.
OVERALL_SECONDS = 900
PHASE_SECONDS = 420
CHILD_SECONDS = 300
CLEANUP_SECONDS = 60
REAP_SECONDS = 15
CONTROL_BYTES = 4096
EVIDENCE_BYTES = 65536
# Fixed evidence frames: request, cluster witness, report, completion seal.
REPORT_OFFSET = 2 * CONTROL_BYTES
SEAL_OFFSET = EVIDENCE_BYTES - CONTROL_BYTES
REPORT_BYTES = SEAL_OFFSET - REPORT_OFFSET
CLOCK_OPERATION = "clock-qualification"
DIGEST = re.compile(r"[0-9a-f]{64}")
BLANK_EVIDENCE_SHA256 = sha256(bytes(EVIDENCE_BYTES)).hexdigest()
ARTIFACTS = ("qemu", "qemu_img", "bios", "image", "input")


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


# Host plan and media contract. The separate OD-09 launcher owns grant consumption
# and the OS containment described in NATIVE-TIMESHIFT.md.

@dataclass(frozen=True)
class Provisioning:
    qemu_binary: str | None = None
    qemu_version: str | None = None
    qemu_img: str | None = None
    bios: str | None = None
    bios_sha256: str | None = None
    guest_image: str | None = None
    guest_image_sha256: str | None = None
    input_image: str | None = None
    input_image_sha256: str | None = None
    run_root: str | None = None


@dataclass(frozen=True)
class _Probed:
    requested: Provisioning
    qemu_sha256: str
    qemu_img_sha256: str


def local_path(value):
    """Constrain file= to one literal local QEMU filename."""
    target.refuse(not isinstance(value, str) or not target.SAFE_PATH.fullmatch(value)
                  or str(Path(value)) != value or ".." in Path(value).parts or target.path_forbidden(value)
                  or Path(value).resolve() != Path(value), "unsafe absolute local path")
    return Path(value)


def regular_file(value):
    path = local_path(value)
    target.refuse(not path.is_file(), "required local regular file missing")
    return path


def protected_artifact(path):
    """Pin artifacts outside the launch account's writable filesystem."""
    info = path.stat()
    target.refuse(info.st_uid != 0 or info.st_mode & 0o022 or os.access(path, os.W_OK),
                  "artifact must be root-owned and read-only to the launch account")
    for parent in path.parents:
        info = parent.stat()
        target.refuse(info.st_uid != 0 or info.st_mode & 0o022 or os.access(parent, os.W_OK),
                      "artifact parent is writable or not root-owned")


def file_digest(path):
    with path.open("rb") as handle:
        return file_sha256(handle, "sha256").hexdigest()


def _tool(argv, *, timeout=10):
    return subprocess.run(argv, check=True, capture_output=True, text=True, timeout=timeout,
                          stdin=subprocess.DEVNULL, cwd="/", env=TOOL_ENV).stdout


def _check_kvm():
    fd = os.open("/dev/kvm", os.O_RDWR | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        target.refuse(not stat.S_ISCHR(os.fstat(fd).st_mode) or fcntl.ioctl(fd, 0xAE00) != 12,
                      "unexpected /dev/kvm device or API")
    finally:
        os.close(fd)


def probe(provisioning):
    """Run under the attended account's actual KVM and filesystem restrictions."""
    target.refuse(not isinstance(provisioning, Provisioning), "exact provisioning inputs required")
    _check_host_boundary()
    qemu = regular_file(provisioning.qemu_binary)
    image_tool = regular_file(provisioning.qemu_img)
    for binary, label in ((qemu, "QEMU emulator"), (image_tool, "qemu-img")):
        protected_artifact(binary)
        target.refuse(not os.access(binary, os.X_OK), f"{label} is not executable")
        version_output = _tool([str(binary), "--version"])
        match = re.match(rf"{label} version ([0-9]+\.[0-9]+\.[0-9]+)(?=[\s(]|$)", version_output)
        target.refuse(not match or match[1] != provisioning.qemu_version, f"{label} version differs")
    _check_kvm()
    firmware = regular_file(provisioning.bios)
    protected_artifact(firmware)
    target.refuse(firmware.stat().st_nlink != 1, "firmware must have one filesystem link")
    target.refuse(not DIGEST.fullmatch(provisioning.bios_sha256 or "")
                  or file_digest(firmware) != provisioning.bios_sha256, "firmware SHA-256 differs")
    base = regular_file(provisioning.guest_image)
    inputs = regular_file(provisioning.input_image)
    target.refuse(base.samefile(inputs), "guest base and input must be distinct files")
    for path, pin in ((base, provisioning.guest_image_sha256), (inputs, provisioning.input_image_sha256)):
        protected_artifact(path)
        target.refuse(path.stat().st_nlink != 1, "media must have one filesystem link")
        target.refuse(not DIGEST.fullmatch(pin or "") or file_digest(path) != pin, "media SHA-256 differs")
    root = local_path(provisioning.run_root)
    target.refuse(not root.is_dir() or root.stat().st_uid != os.geteuid() or root.stat().st_mode & 0o077
                  or any(root.iterdir()), "run root must be an empty private directory owned by the launcher")
    _check_chain(provisioning, base)
    return _Probed(provisioning, file_digest(qemu), file_digest(image_tool))


def _phase_paths(provisioning, phase):
    directory = local_path(provisioning.run_root) / phase.name
    return directory / "root.qcow2", directory / "evidence.raw"


def qmp_path(provisioning, phase):
    """Private QMP unix socket of one phase, inside the run directory this launcher created."""
    path = local_path(provisioning.run_root) / phase.name / "qmp.sock"
    qmp_witness.check_socket_path(str(path))
    return path


def expected_drives(provisioning, phase):
    """Image file -> read-only flag for the three drives of the canonical command."""
    overlay, evidence = _phase_paths(provisioning, phase)
    return {str(overlay): False, str(local_path(provisioning.input_image)): True, str(evidence): False}


def qemu_argv(provisioning, phase):
    """The only allowed QEMU invocation, with a dedicated overlay per boot."""
    binary = local_path(provisioning.qemu_binary)
    overlay, evidence = _phase_paths(provisioning, phase)
    paths = tuple(str(local_path(str(path))) for path in (overlay, provisioning.input_image, evidence))
    base = local_path(provisioning.guest_image)
    target.refuse(len({*paths, str(base)}) != 4, "guest drives and backing file must be distinct paths")
    root, inputs, output = paths
    firmware = local_path(provisioning.bios)
    socket_path = qmp_path(provisioning, phase)
    rtc = phase.rtc_base.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    if phase.name == "normal":
        rtc = "utc"
    return [
        str(binary), "-nodefaults", "-no-user-config", "-no-reboot",
        "-machine", "q35", "-accel", "kvm", "-cpu", "host,+invtsc", "-smp", str(CPUS), "-m", str(MEMORY_MIB),
        "-bios", str(firmware), "-rtc", f"base={rtc},clock=vm,driftfix=none", "-nic", "none",
        "-display", "none", "-monitor", "none",
        "-qmp", f"unix:{socket_path},server=on,wait=off", "-serial", "none", "-parallel", "none",
        "-drive", f"if=virtio,index=0,format=qcow2,file={root}",
        "-drive", f"if=virtio,index=1,format=raw,readonly=on,file={inputs}",
        "-drive", f"if=virtio,index=2,format=raw,file={output}",
    ]


def validate_argv(argv, provisioning, phase):
    expected = qemu_argv(provisioning, phase)
    target.refuse(type(argv) is not list or argv != expected, "QEMU argv differs from the canonical phase command")
    return expected


def _migration_chain(repo):
    return environment.migration_inputs(environment.migration_phases(repo, final_schema=True))


def _fixture_index(repo):
    raw, index, files = fixture.load(repo, fixture.load_manifest(repo))
    return fixture.digest(raw), index, files


def _case_manifest(repo):
    raw = fixture.read(repo, MANIFEST)
    manifest = json.loads(raw)
    target.refuse(manifest["mode"] != PROFILE or [(c["id"], c["expect"]) for c in manifest["cases"]] !=
                  [(case, "pass") for case in CASES], "time-shift case manifest differs")
    return fixture.digest(raw)


def plan_digest(value):
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")
    return sha256(raw).hexdigest()


def render_plan(candidate, provisioning=None, *, repo=REPO):
    """Render an offline blocked template or a plan backed by an actual probe."""
    target.refuse(not isinstance(candidate, str) or not environment.COMMIT.fullmatch(candidate),
                  "candidate must be an exact commit")
    ready = isinstance(provisioning, _Probed)
    requested = provisioning.requested if ready else None
    phases = []
    for phase in PHASES:
        phases.append({"name": phase.name, "rtc_base": phase.rtc_base.isoformat(),
                       "window_ist": [d.isoformat() for d in phase.window], "cases": list(phase.cases),
                       "argv": qemu_argv(requested, phase) if ready else None})
    migrations = _migration_chain(repo)
    fixture_pin = _fixture_index(repo)[0]
    plan = {
        "version": 1, "profile": PROFILE, "candidate": candidate, "status": "ready" if ready else "blocked",
        "blockers": [] if ready else ["attended QEMU version, /dev/kvm and pinned media probe required"],
        "target_day": TARGET_DAY.isoformat(), "horizon_days": HORIZON_DAYS, "sunrise_guard_seconds": 300,
        "adhika_profile": ADHIKA_PROFILE, "fixture_index_sha256": fixture_pin,
        "case_manifest_sha256": _case_manifest(repo), "migrations": migrations,
        "migration_chain_sha256": plan_digest(migrations),
        "guest": {"memory_mib": MEMORY_MIB, "cpus": CPUS, "network": "none",
                  "provisioning": asdict(requested) | {"qemu_sha256": provisioning.qemu_sha256,
                                                       "qemu_img_sha256": provisioning.qemu_img_sha256}
                  if ready else None, "evidence_bytes": EVIDENCE_BYTES},
        "limits": {"overall_seconds": OVERALL_SECONDS, "phase_seconds": PHASE_SECONDS,
                   "child_seconds": CHILD_SECONDS, "cleanup_reserve_seconds": CLEANUP_SECONDS,
                   "phases": len(PHASES), "retries": 0},
        "phases": phases,
    }
    return plan, plan_digest(plan)


def approve(plan, approved, provisioning=None, *, repo=REPO):
    """Re-probe approval inputs and hash the reconstructed exact plan."""
    target.refuse(plan.get("status") != "ready", "time-shift plan is blocked")
    expected, digest = render_plan(plan.get("candidate"), probe(provisioning), repo=repo)
    for phase, row in zip(PHASES, plan.get("phases", [])):
        validate_argv(row.get("argv"), provisioning, phase)
    target.refuse(plan != expected or plan_digest(plan) != digest or approved != digest,
                  "time-shift plan differs from the exact authorization")
    return digest


def _check_chain(provisioning, image, *, overlay=False):
    chain = json.loads(_tool([provisioning.qemu_img, "info", "--output=json", "--backing-chain", str(image)]))
    base = provisioning.guest_image
    expected = [str(image), base] if overlay else [base]
    target.refuse(not isinstance(chain, list) or len(chain) != len(expected), "unexpected qcow2 backing chain")
    for entry, name in zip(chain, expected, strict=True):
        details = entry.get("format-specific", {}).get("data", {})
        target.refuse(entry.get("filename") != name or entry.get("format") != "qcow2"
                      or "data-file" in details or details.get("corrupt", False),
                      "unexpected qcow2 image metadata")
    backing = ("backing-filename", "full-backing-filename", "backing-filename-format")
    target.refuse(any(key in chain[-1] for key in backing) or
                  (overlay and tuple(chain[0].get(key) for key in backing) != (base, base, "qcow2")),
                  "qcow2 backing file must be the exact standalone base")


def prepare_media(provisioning, phase):
    """Called under the grant inside a newly created, private phase directory."""
    overlay, evidence = _phase_paths(provisioning, phase)
    target.refuse(overlay.exists() or evidence.exists() or any(overlay.parent.iterdir()), "phase directory is not fresh")
    _tool([provisioning.qemu_img, "create", "-f", "qcow2", "-F", "qcow2", "-b",
           provisioning.guest_image, str(overlay)])
    _check_chain(provisioning, regular_file(str(overlay)), overlay=True)
    with evidence.open("xb") as handle:
        handle.truncate(EVIDENCE_BYTES)
    files = [regular_file(path) for path in (str(overlay), str(evidence),
                                             provisioning.guest_image, provisioning.input_image)]
    identities = {(st.st_dev, st.st_ino) for st in (path.stat() for path in files)}
    target.refuse(len(identities) != len(files), "guest media aliases another file")
    return evidence


def _finite(value):
    if type(value) is int:
        return -(2**63) <= value < 2**63
    return type(value) is float and math.isfinite(value)


def _utc_epoch(value):
    target.refuse(not _finite(value), "non-finite clock sample")
    try:
        return datetime.fromtimestamp(value, timezone.utc)
    except (ValueError, OverflowError, OSError) as exc:
        raise target.TargetRefused("clock sample outside datetime bounds") from exc


def check_clock_agreement(phase, samples, host_epoch):
    required = {"guest_realtime", "guest_rtc", "postgres", "application"}
    target.refuse(not isinstance(samples, dict) or set(samples) != required, "incomplete guest clock evidence")
    host = _utc_epoch(host_epoch)
    values = [_utc_epoch(value) for value in samples.values()]
    spread = (max(values) - min(values)).total_seconds()
    target.refuse(spread > CLOCK_TOLERANCE_SECONDS, "guest clocks disagree")
    day = _utc_epoch(samples["postgres"]).astimezone(IST).date()
    target.refuse(not all(phase.allows(value) and value.astimezone(IST).date() == day for value in values),
                  "guest clocks disagree on the IST day or lie outside the phase window")
    separation = abs((_utc_epoch(samples["guest_realtime"]) - host).total_seconds())
    target.refuse(separation < HOST_SEPARATION_DAYS * 86400, "guest clock is not separated from the host clock")
    return {"samples": samples, "host_epoch": host_epoch, "dispatcher_at_source": "postgres",
            "spread_seconds": round(spread, 6), "ist_date": day.isoformat(),
            "host_separation_seconds": separation, "host_separation_days": separation / 86400}


def check_host_clock_integrity(before, after, *, tolerance_seconds=2.0):
    """Host (realtime, monotonic) pairs before boot and after teardown."""
    target.refuse(not all(_finite(value) for value in (*before, *after, tolerance_seconds)),
                  "non-finite host clock pair")
    (real0, mono0), (real1, mono1) = before, after
    drift = abs((real1 - real0) - (mono1 - mono0))
    target.refuse(not _finite(drift) or mono1 < mono0 or drift > tolerance_seconds, "host realtime clock changed")
    return round(drift, 3)


def _write_frame(handle, offset, size, data):
    raw = json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")
    target.refuse(not 0 < len(raw) <= size - 4, "evidence frame exceeds its fixed bound")
    handle.seek(offset)
    handle.write(len(raw).to_bytes(4, "big") + raw + bytes(size - 4 - len(raw)))
    handle.flush()
    os.fsync(handle.fileno())


def _read_frame(handle, offset, size):
    handle.seek(offset)
    frame = handle.read(size)
    length = int.from_bytes(frame[:4], "big")
    target.refuse(len(frame) != size or not 0 < length <= size - 4 or any(frame[4 + length:]),
                  "invalid bounded evidence frame")
    try:
        data = json.loads(frame[4:4 + length].decode("ascii"), object_pairs_hook=_unique_fields)
        target.refuse(not isinstance(data, dict), "evidence frame must contain a JSON object")
        return data
    except (ValueError, RecursionError) as exc:
        raise target.TargetRefused("invalid evidence frame JSON") from exc


def _unique_fields(pairs):
    fields = dict(pairs)
    target.refuse(len(fields) != len(pairs), "duplicate fields in evidence frame")
    return fields


def clock_launch_request(phase, nonce, host_epoch, binding):
    return {"operation": CLOCK_OPERATION, "phase": phase.name, "nonce": nonce, "host_epoch": host_epoch,
            "binding": binding}


def launch_request(plan, phase, nonce, host_epoch, binding):
    return {"phase": phase.name, "nonce": nonce, "host_epoch": host_epoch, "binding": binding,
            **{key: plan[key] for key in INPUT_PINS}}


def read_launch_request(device):
    with Path(device).open("rb") as handle:
        request = _read_frame(handle, 0, CONTROL_BYTES)
    if request.get("operation") is not None:
        # Distinct infrastructure-only operation: never runs Adhika cases and carries no input pins.
        target.refuse(set(request) != {"operation", "phase", "nonce", "host_epoch", "binding"}
                      or not isinstance(request["binding"], str) or not DIGEST.fullmatch(request["binding"])
                      or request["operation"] != CLOCK_OPERATION
                      or request["phase"] not in ("normal", *PHASE_BY_NAME)
                      or not isinstance(request["nonce"], str) or not target.NONCE.fullmatch(request["nonce"]),
                      "unexpected guest launch request")
        _utc_epoch(request["host_epoch"])
        return request
    target.refuse(set(request) != {"phase", "nonce", "host_epoch", "binding", *INPUT_PINS}
                  or not isinstance(request["binding"], str) or not DIGEST.fullmatch(request["binding"])
                  or not isinstance(request["phase"], str) or request["phase"] not in PHASE_BY_NAME
                  or not isinstance(request["nonce"], str) or not target.NONCE.fullmatch(request["nonce"])
                  or any(not isinstance(request[key], str) or not DIGEST.fullmatch(request[key]) for key in INPUT_PINS),
                  "unexpected guest launch request")
    _utc_epoch(request["host_epoch"])
    return request


def _cluster_witness(request, system_identifier):
    target.refuse(not isinstance(system_identifier, str) or not target.SYSTEM_ID.fullmatch(system_identifier),
                  "invalid cluster system identifier")
    return {"phase": request["phase"], "nonce": request["nonce"], "system_identifier": system_identifier}


def record_cluster(device, request, system_identifier):
    """Guest bootstrap records the newly initialized cluster's control-file ID."""
    with Path(device).open("r+b") as handle:
        _write_frame(handle, CONTROL_BYTES, CONTROL_BYTES, _cluster_witness(request, system_identifier))


def record_report(device, report):
    with Path(device).open("r+b") as handle:
        _write_frame(handle, REPORT_OFFSET, REPORT_BYTES, report)


def seal_frame(request, system_identifier, report):
    """Completion seal. Written by the trusted guest only after PostgreSQL has stopped
    cleanly and the published report has been read back; it binds the exact report bytes."""
    return _cluster_witness(request, system_identifier) | {
        "request_sha256": plan_digest(request), "report_sha256": plan_digest(report),
        "postgres_state": "shut down", "seal": "complete"}


def record_seal(device, request, system_identifier, report):
    with Path(device).open("r+b") as handle:
        _write_frame(handle, SEAL_OFFSET, CONTROL_BYTES, seal_frame(request, system_identifier, report))


def read_seal(device):
    with Path(device).open("rb") as handle:
        return _read_frame(handle, SEAL_OFFSET, CONTROL_BYTES)


def run_guest_child(device, system_identifier, *, repo=REPO):
    """Child entry point for the installed guest bootstrap."""
    request = read_launch_request(device)
    with Path(device).open("rb") as handle:
        target.refuse(_read_frame(handle, CONTROL_BYTES, CONTROL_BYTES) !=
                      _cluster_witness(request, system_identifier), "guest cluster witness differs")
    report = run_phase(request, system_identifier, repo=repo)
    record_report(device, report)
    return report


def validate_report(report, request, system_identifier):
    phase = PHASE_BY_NAME[request["phase"]]
    expected = _cluster_witness(request, system_identifier) | {
        "profile": PROFILE, "evidence": "real-persistence-guest-clock", "child_cleanup": "closed",
        **{key: request[key] for key in INPUT_PINS},
    }
    target.refuse(not isinstance(report, dict) or any(report.get(k) != v for k, v in expected.items()),
                  "guest report binding or cleanup differs")
    rows = report.get("results")
    target.refuse(not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows)
                  or [row.get("id") for row in rows] != list(phase.cases)
                  or any(row.get("outcome") != "pass" or not isinstance(row.get("proof"), dict)
                         or not row["proof"] or "diagnostic" in row for row in rows),
                  "phase did not pass all required cases")
    clocks = rows[0]["proof"].get("clocks")
    target.refuse(not isinstance(clocks, dict) or
                  clocks != check_clock_agreement(phase, clocks.get("samples"), request["host_epoch"]),
                  "missing or inconsistent guest clock proof")
    return report


def read_sealed_evidence(process, evidence, request):
    """Return (report, system_identifier) only for a self-exited QEMU and a complete sealed set."""
    target.refuse(process.poll() != 0, "QEMU has not exited successfully")
    path = regular_file(str(evidence))
    with path.open("rb") as handle:
        target.refuse(os.fstat(handle.fileno()).st_size != EVIDENCE_BYTES, "unexpected raw evidence size")
        target.refuse(_read_frame(handle, 0, CONTROL_BYTES) != request, "launch request was modified")
        witness = _read_frame(handle, CONTROL_BYTES, CONTROL_BYTES)
        sysid = witness.get("system_identifier")
        target.refuse(witness != _cluster_witness(request, sysid), "cluster witness binding differs")
        report = _read_frame(handle, REPORT_OFFSET, REPORT_BYTES)
        seal = _read_frame(handle, SEAL_OFFSET, CONTROL_BYTES)
    target.refuse(seal != seal_frame(request, sysid, report), "evidence is unsealed or the seal differs from the report")
    return report, sysid


def media_digests(provisioning):
    """SHA-256 of the exact host artifacts a phase depends on (QEMU, qemu-img, firmware, guest image, input image)."""
    return {name: file_digest(regular_file(value)) for name, value in (
        ("qemu", provisioning.qemu_binary), ("qemu_img", provisioning.qemu_img), ("bios", provisioning.bios),
        ("image", provisioning.guest_image), ("input", provisioning.input_image))}


def phase_binding(phase, argv, digests, overlay_sha256):
    """Digest of everything a phase boots with. The host writes it into the launch request, the guest
    seal binds the request, and the host recomputes it from the artifacts after QEMU exits."""
    target.refuse(type(argv) is not list or set(digests) != set(ARTIFACTS)
                  or not all(isinstance(v, str) and DIGEST.fullmatch(v) for v in (*digests.values(), overlay_sha256)),
                  "phase binding inputs invalid")
    return plan_digest({"phase": phase.name, "rtc_base": phase.rtc_base.isoformat(), "argv": argv,
                        "media": dict(sorted(digests.items())), "overlay_sha256": overlay_sha256,
                        "evidence_bytes": EVIDENCE_BYTES, "evidence_blank_sha256": BLANK_EVIDENCE_SHA256})


def witness_exit(process, status, evidence, request, qmp, drives):
    """Host-side witness of guest completion, independent of the guest's seal: the exit status returned by
    wait() and the process state must both be exactly zero, the QMP record (``QmpWitness.finish``) must show one
    guest-initiated poweroff for this exact process and these exact media, and the evidence bytes are fingerprinted."""
    target.refuse(type(status) is not int or status != 0 or process.poll() != 0,
                  "QEMU exit was not independently witnessed as a clean self-exit")
    target.refuse(type(qmp) is not dict or type(process.pid) is not int or qmp.get("pid") != process.pid
                  or qmp.get("drives") != dict(sorted(drives.items())) or qmp.get("shutdown") != "guest-shutdown"
                  or qmp.get("events") is None or sorted(set(qmp["events"]) - {"RTC_CHANGE"}) != ["SHUTDOWN"]
                  or qmp["events"].count("SHUTDOWN") != 1,
                  "QMP shutdown evidence missing or not bound to this QEMU process and media")
    return {"phase": request["phase"], "nonce": request["nonce"], "binding": request["binding"],
            "exit_status": 0, "qmp_sha256": plan_digest(qmp),
            "evidence_sha256": file_digest(regular_file(str(evidence)))}


def ensure_blank_evidence(evidence):
    """The evidence media is hashed before the request is written: it must be the exact all-zero medium."""
    target.refuse(file_digest(regular_file(str(evidence))) != BLANK_EVIDENCE_SHA256,
                  "evidence media is not blank")


def artifact_record(digests, overlay_sha256, binding):
    """Final qualification evidence: every artifact hash that went into the phase binding."""
    return {"artifacts": dict(sorted(digests.items())), "overlay_sha256": overlay_sha256,
            "evidence_blank_sha256": BLANK_EVIDENCE_SHA256, "binding": binding}


def require_two_phases(names):
    target.refuse(list(names) != [phase.name for phase in PHASES], "both phases are mandatory and in order")


def confirm_witness(witness, evidence, request, expected_binding):
    """Refuse unless the evidence is byte-identical to the witnessed bytes and the binding recomputed from the
    actual artifacts equals the one the guest sealed."""
    target.refuse(witness.get("exit_status") != 0 or witness.get("nonce") != request["nonce"]
                  or witness.get("phase") != request["phase"]
                  or witness.get("binding") != request["binding"] or request["binding"] != expected_binding
                  or file_digest(regular_file(str(evidence))) != witness.get("evidence_sha256"),
                  "evidence or phase binding changed after the witnessed exit")
    return witness


def invalidate_evidence(evidence, owned):
    """Evidence is single-use: after consumption or on any failure, destroy it so it cannot be accepted later.
    Only inside the directory this run created (identity ``owned`` from its lstat); never through a symlink."""
    path = Path(evidence)
    try:
        parent = path.parent.lstat()
    except FileNotFoundError:
        return False
    if not stat.S_ISDIR(parent.st_mode) or (parent.st_dev, parent.st_ino) != (owned.st_dev, owned.st_ino):
        return False
    try:
        fd = os.open(path, os.O_WRONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except FileNotFoundError:
        return False
    except OSError as exc:
        raise target.TargetRefused("evidence could not be invalidated") from exc
    try:
        info = os.fstat(fd)
        target.refuse(not stat.S_ISREG(info.st_mode), "evidence is not a regular file")
        zeros = memoryview(bytes(info.st_size))
        while zeros:
            zeros = zeros[os.write(fd, zeros):]
        os.fsync(fd)
    except OSError as exc:
        raise target.TargetRefused("evidence could not be invalidated") from exc
    finally:
        os.close(fd)
    return True


def read_phase_evidence(process, evidence, request):
    """Parse raw evidence only after a self-exited QEMU and a verified completion seal."""
    report, sysid = read_sealed_evidence(process, evidence, request)
    return validate_report(report, request, sysid)


def _check_host_boundary():
    uid = os.geteuid()
    target.refuse(uid == 0 or pwd.getpwuid(uid).pw_name != RUN_ACCOUNT, "dedicated unprivileged account required")
    status = dict(line.split(":", 1) for line in Path("/proc/self/status").read_text().splitlines())
    target.refuse(int(status["CapEff"], 16) != 0 or status["NoNewPrivs"].strip() != "1",
                  "host launcher must run without capabilities or privilege gain")
    interfaces = {line.split(":", 1)[0].strip() for line in Path("/proc/net/dev").read_text().splitlines()[2:]}
    target.refuse(interfaces != {"lo"}, "host launcher must have a private network namespace with loopback only")


def reap_process(process, seconds=None):
    """Bounded guest cleanup: terminate, wait, kill, wait. True only when the child is confirmed gone."""
    seconds = REAP_SECONDS if seconds is None else seconds
    if process is None or process.poll() is not None:
        return True
    for stop in (process.terminate, process.kill):
        try:
            stop()
            process.wait(timeout=seconds)
        except subprocess.TimeoutExpired:
            continue
        except OSError:
            continue
        return True  # wait() returned: the child is reaped
    return False


def run_guests(plan, approved, provisioning, *, repo=REPO):
    """Single attended attempt under the external OD-09 grant and egress boundary."""
    _check_host_boundary()
    started = time.monotonic()
    before = (time.time(), started)
    approve(plan, approved, provisioning, repo=repo)
    phases, system_ids, artifacts = [], {}, []
    digests = media_digests(provisioning)
    target.refuse(digests["image"] != provisioning.guest_image_sha256 or digests["input"] != provisioning.input_image_sha256
                  or digests["bios"] != provisioning.bios_sha256, "media SHA-256 differs from the pin")
    guest = (plan.get("guest") or {}).get("provisioning") or {}
    target.refuse(any(guest.get(key) != digests[name] for key, name in (("qemu_sha256", "qemu"),
                                                                        ("qemu_img_sha256", "qemu_img"))),
                  "QEMU or qemu-img differs from the approved plan")
    for phase, entry in zip(PHASES, plan["phases"], strict=True):
        deadline = min(started + OVERALL_SECONDS - CLEANUP_SECONDS, time.monotonic() + PHASE_SECONDS)
        argv = validate_argv(entry["argv"], provisioning, phase)
        root, evidence_path = _phase_paths(provisioning, phase)
        root.parent.mkdir(mode=0o700)
        owned = root.parent.stat()
        process = qmp = None
        try:
            evidence = prepare_media(provisioning, phase)
            ensure_blank_evidence(evidence)
            overlay_sha = file_digest(root)
            binding = phase_binding(phase, argv, digests, overlay_sha)
            request = launch_request(plan, phase, secrets.token_hex(12), time.time(), binding)
            with evidence.open("r+b") as handle:
                _write_frame(handle, 0, CONTROL_BYTES, request)
            remaining = deadline - time.monotonic()
            target.refuse(remaining <= 0, "phase deadline expired before QEMU start")
            process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL, cwd="/", env=TOOL_ENV)
            drives = expected_drives(provisioning, phase)
            qmp = qmp_witness.QmpWitness(str(qmp_path(provisioning, phase)), process.pid, drives)
            qmp.open(alive=lambda: process.poll() is None)
            status = process.wait(timeout=max(0, deadline - time.monotonic()))
            witness = witness_exit(process, status, evidence, request, qmp.finish(), drives)
            report = read_phase_evidence(process, evidence, request)
            # Re-derive the binding from the artifacts as they are now and from the canonical argv.
            current = media_digests(provisioning)
            _check_chain(provisioning, root, overlay=True)
            confirm_witness(witness, evidence, request,
                            phase_binding(phase, qemu_argv(provisioning, phase), current, overlay_sha))
            sysid = report["system_identifier"]
            target.refuse(sysid in system_ids, "database cluster reused between phases")
            system_ids[sysid] = phase.name
            phases.append(report)
            artifacts.append(artifact_record(current, overlay_sha, binding))
        finally:
            if qmp is not None:
                qmp.close()
            try:
                reap_process(process, min(REAP_SECONDS, max(0, started + OVERALL_SECONDS - time.monotonic())))
            finally:
                # Evidence is single-use: consumed above or invalid. Never leave sealed bytes behind.
                invalidate_evidence(evidence_path, owned)
            # A successful wait must correspond to a reaped process. Retain
            # owned media on any uncertain exit or directory replacement.
            target.refuse(process is not None and process.poll() is None, "QEMU exit could not be verified")
            current = root.parent.lstat()
            target.refuse(not stat.S_ISDIR(current.st_mode) or
                          (current.st_dev, current.st_ino) != (owned.st_dev, owned.st_ino),
                          "owned phase directory changed before cleanup")
            shutil.rmtree(root.parent)
            after = (time.time(), time.monotonic())
            drift = check_host_clock_integrity(before, after)
    require_two_phases([report["phase"] for report in phases])
    return {"phases": phases, "artifacts": artifacts, "host_clock": {"before": before, "after": after, "drift_seconds": drift}}

# Guest child and independent SQL oracle.

RTC = Path("/sys/class/rtc/rtc0/since_epoch")


class TimeShiftAdhika(LunarFunctional):
    """The dispatcher and its clock witness run in the same guest process."""

    clock_refusal = "outside the reviewed time-shift phase window"

    @classmethod
    def for_phase(cls, phase):
        return type(f"TimeShiftAdhika_{phase.name.replace('-', '_')}", (cls,),
                    {"phase": phase, "allow_clock": staticmethod(phase.allows)})

    def exchange(self, methods, *, at=None, **kwargs):
        target.refuse(at is not None, "time-shift dispatcher cannot use an injected at")
        postgres, = self.h.admin.execute("SELECT clock_timestamp()").fetchone()
        samples = {
            "postgres": postgres.timestamp(),
            "guest_rtc": int(RTC.read_text(encoding="ascii").strip()),
            "guest_realtime": time.clock_gettime(time.CLOCK_REALTIME),
            "application": datetime.now(timezone.utc).timestamp(),
        }
        self.clocks = check_clock_agreement(self.phase, samples, self.host_epoch)
        target.refuse(self.clocks["ist_date"] != self.today.isoformat(), "dispatcher crossed the bound IST day")
        # CivilFunctional.exchange calls the real signed dispatcher in this process.
        return super().exchange(methods, at=postgres, **kwargs)

    def ask(self, title, kind):
        assert self.text(REQUEST.format(title, kind)) == CLARIFICATION

    def publish_forecast(self):
        pin = self.publication(ADHIKA_PROFILE)
        (forecast,) = tuple(self.state["lunar_forecast"].values())
        _fields(forecast, profile=pin, cycle=391, anchor=TARGET_DAY.isoformat(), selected_day=TARGET_DAY.isoformat(),
                disposition="selected", margin_seconds=24840, identity=FORECAST_IDENTITY)
        return pin

    def eligible_windows(self, cutoff, kind="adhika"):
        return self.h.admin.execute("""
            SELECT w.digest,w.first_day,w.end_day,
                   beta.lunar_window_first(w.digest,w.first_day,w.end_day,%s,%s)
            FROM beta.lunar_lookup_windows(%s,%s,%s,%s,%s,%s,%s,%s) w
            WHERE w.ordinal=7
        """, (wall_time(9), cutoff, *WINDOW_MATCH, kind, "review", "explicit_rule", cutoff)).fetchall()

    def out_of_horizon(self):
        pin = self.publish_forecast()
        cutoff = datetime.combine(PROFILE_WINDOW[0], wall_time.min, IST)
        phase_clock, = self.h.admin.execute("SELECT clock_timestamp()").fetchone()
        assert (TARGET_DAY - phase_clock.astimezone(IST).date()).days > HORIZON_DAYS
        assert self.eligible_windows(cutoff) == [(pin, *PROFILE_WINDOW, TARGET_DAY)]
        # The 400-day horizon already reaches the window's first day but not the forecast: listed, with no selectable day.
        assert self.eligible_windows(phase_clock) == [(pin, *PROFILE_WINDOW, None)]
        selected, = self.h.admin.execute("SELECT beta.lunar_window_first(%s,%s,%s,%s,%s)",
                                         (pin, *PROFILE_WINDOW, wall_time(9), phase_clock)).fetchone()
        assert selected is None
        self.ask("UAT Adhika", "Adhika")
        assert self.text(AUTOMATIC) == SINGLE
        assert not self.state["proposal"] and not self.state["occurrence"]
        return {"profile": pin, "published_forecast": TARGET_DAY.isoformat(),
                "selectable_at": cutoff.isoformat(), "refused_at": phase_clock.isoformat()}

    def ordinary_mismatch(self):
        pin = self.publish_forecast()
        self.ask("UAT Ordinary", "ordinary")
        assert self.text(AUTOMATIC) == SINGLE
        cutoff = _utc_epoch(self.clocks["samples"]["postgres"])
        # Both selectors use the actual PG cutoff sampled for the refusal.
        assert self.eligible_windows(cutoff, "ordinary") == []
        assert self.eligible_windows(cutoff) == [(pin, *PROFILE_WINDOW, TARGET_DAY)]
        assert not self.state["proposal"] and not self.state["occurrence"]
        return {"profile": pin, "cutoff": cutoff.isoformat(), "ordinary_matches": 0,
                "adhika_selected_day": TARGET_DAY.isoformat()}

    def positive(self):
        pin = self.index["files"][f"{ADHIKA_PROFILE}.profile"]
        assert pin in self.state["lunar_profile"], "ADH-TS-ORDINARY-MISMATCH must publish the profile first"
        assert 0 < (TARGET_DAY - self.today).days <= HORIZON_DAYS
        self.ask("UAT Adhika", "Adhika")
        spec = self.spec(TITLE, (TARGET_DAY.isoformat(),), 9, offsets=(OFFSET_MINUTES,))
        draft = self.calendar_draft(AUTOMATIC, spec, profiles=(pin,),
                                    contains=(BEFORE, PREVIEW_TIME, "Reminders: 15 min before"))
        proof = self.approve(draft)
        occurrence_id, = proof["occurrences"]
        binding, = (row for row in self.state["lunar_generic_occurrence"].values() if row["rule"] == draft.rule)
        _fields(binding, occurrence=occurrence_id, profile=pin, identity=FORECAST_IDENTITY)
        slot_id, = proof["slots"]
        slot = self.state["slot"][slot_id]
        due = datetime.combine(TARGET_DAY, wall_time(8, 45), IST)
        _fields(slot, occurrence=occurrence_id, minutes=OFFSET_MINUTES)
        assert datetime.fromisoformat(slot["due"]) == due
        return {"profile": pin, "selected_day": TARGET_DAY.isoformat(), "slot_due_ist": due.isoformat(),
                "approval": proof}


CASES = {
    "ADH-TS-BIND": None,
    "ADH-TS-OUT-OF-HORIZON": TimeShiftAdhika.out_of_horizon,
    "ADH-TS-ORDINARY-MISMATCH": TimeShiftAdhika.ordinary_mismatch,
    "ADH-TS-POSITIVE": TimeShiftAdhika.positive,
}


def guest_inputs(request, repo=REPO):
    """Verify every guest fixture and the ordered migration bytes before use."""
    index_pin, index, files = _fixture_index(repo)
    migrations = _migration_chain(repo)
    if (index_pin, _case_manifest(repo), plan_digest(migrations)) != tuple(request[key] for key in INPUT_PINS):
        raise lifecycle.HarnessBlocked("guest fixtures, manifest or migration chain differ from the plan")
    return index, files, migrations


def run_phase(request, system_identifier, *, repo=REPO):
    """Guest child. Set up the checked harness only after validating the fixture pack."""
    phase = PHASE_BY_NAME[request["phase"]]
    results = [{"id": case, "outcome": "not-run"} for case in phase.cases]
    report = _cluster_witness(request, system_identifier) | {
        "profile": PROFILE, "evidence": "real-persistence-guest-clock",
        **{key: request[key] for key in INPUT_PINS}, "results": results, "child_cleanup": "not-opened",
    }
    harness, row = None, results[0]
    try:
        if not __debug__ or version("psycopg") != "3.2.13":
            raise lifecycle.HarnessBlocked("assertions or reviewed psycopg version unavailable")
        index, files, _ = guest_inputs(request, repo)
        harness = pgharness.PgHarness(SOCKET, target.SYNTHETIC_OWNER, target.SYNTHETIC_BOT,
                                      target.DB_NAME, system_identifier)
        harness.bind()
        suite = TimeShiftAdhika.for_phase(phase)(harness, index, files)
        suite.host_epoch = request["host_epoch"]
        # The signed /date exchange supplies an application point of use and an independent SQL receipt.
        assert suite.text("/date") == f"{suite.today:%A, %d %B %Y} · IST"
        clocks = getattr(suite, "clocks", None)
        target.refuse(not clocks or
                      clocks != check_clock_agreement(phase, clocks.get("samples"), suite.host_epoch),
                      "ADH-TS-BIND requires independent clock proof")
        row.update(outcome="pass", proof={"epoch": harness.epoch, "clocks": clocks})
        for row in results[1:]:
            suite.same_database_day()
            row.update(outcome="pass", proof=CASES[row["id"]](suite))
    except Exception as exc:  # recorded, never retried
        row.update(outcome="blocked" if isinstance(exc, lifecycle.HarnessBlocked) else "fail",
                   diagnostic=_binding_diagnostic(row["id"], exc))
    finally:
        if harness is not None:
            try:
                harness.close()
                report["child_cleanup"] = "closed"
            except Exception:
                report["child_cleanup"] = "failed"
    return report
