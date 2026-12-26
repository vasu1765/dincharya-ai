"""Trusted bootstrap gate (TC03-C V-2). Standard library only; started as
``/usr/bin/python3 -I -S -B runtime_gate.py <ready|journey|failure-cleanup>`` by the guest units.

The pinned runtime (``/opt/dincharya-uat/runtime-python`` and the PostgreSQL tools) must never execute before its
inventory has been verified, and the verifier must not run under the interpreter or libraries it verifies. This
gate therefore runs under the distribution Python, whose resolved path and SHA-256 were recorded at install time:

1. the bootstrap interpreter and this gate are checked against the installation record and the pinned source manifest,
2. the runtime inventory (every entry, dependency, loader file, dlopen scope and hard link) is verified and the
   interpreter and PostgreSQL tools are proven to be covered by it,
3. only then is the runtime executed (``execve``) with an empty, fixed environment, so no loader variable survives.

``failure-cleanup`` needs no runtime: it zeroes the report and seal regions of the evidence device here.
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import stat
import sys
import time

INSTALL = Path("/opt/dincharya-uat")
STATE = Path("/var/lib/dincharya-uat")
RUN = Path("/run")
BOOT_ID = Path("/proc/sys/kernel/random/boot_id")
PG_BIN = "/opt/pg17/bin"
MODES = ("ready", "journey", "failure-cleanup")
ENV = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "HOME": "/nonexistent"}
VERIFY_SECONDS = 55
# Evidence layout (asserted equal to timeshift's by the tests).
CONTROL_BYTES = 4096
EVIDENCE_BYTES = 65536
REPORT_OFFSET = 2 * CONTROL_BYTES
HEX = set("0123456789abcdef")


class GateRefused(RuntimeError):
    pass


def require(condition, reason):
    if not condition:
        raise GateRefused(reason)


def digest(path):
    with open(path, "rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _pairs(pairs):
    values = dict(pairs)
    require(len(values) == len(pairs), "duplicate JSON field")
    return values


def _hex64(value):
    return type(value) is str and len(value) == 64 and set(value) <= HEX


def load_record(install):
    record = json.loads(Path(install, "installation.json").read_text(), object_pairs_hook=_pairs)
    require(type(record) is dict and all(_hex64(record.get(k)) for k in (
        "source_manifest_sha256", "runtime_inventory_sha256", "bootstrap_python_sha256"))
        and type(record.get("bootstrap_python")) is str, "installation record incomplete")
    return record


def verify_bootstrap(record, install, *, interpreter=None, gate_file=None):
    """The interpreter running this gate and the gate itself are exactly what the installer recorded."""
    interpreter = os.path.realpath(interpreter or sys.executable)
    require(interpreter == record["bootstrap_python"] and digest(interpreter) == record["bootstrap_python_sha256"],
            "bootstrap interpreter differs from the installation record")
    manifest_file = Path(install, "source-manifest.json")
    require(digest(manifest_file) == record["source_manifest_sha256"], "source manifest differs from the record")
    manifest = json.loads(manifest_file.read_text(), object_pairs_hook=_pairs)
    tree = Path(install, "bootstrap")
    gate = Path(gate_file or __file__).resolve()
    inventory_module = tree / "tools/uat/isolated/vm_bootstrap_install/runtime_inventory.py"
    for path in (gate, inventory_module):
        relative = path.relative_to(tree).as_posix()
        require(manifest.get(relative) == digest(path), "trusted bootstrap source differs from the manifest")
    return inventory_module


def verify_runtime(record, install, inventory_module, *, clock=time.monotonic):
    spec = importlib.util.spec_from_file_location("dincharya_uat_runtime_inventory", inventory_module)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    try:
        inventory = module.load(Path(install, "runtime-inventory.json"), record["runtime_inventory_sha256"])
        module.verify(inventory, deadline=clock() + VERIFY_SECONDS)
        module.check_coverage(inventory, Path(install, "runtime-python"), pg_bin=PG_BIN)
    except (module.InventoryRefused, OSError, ValueError) as exc:
        raise GateRefused("runtime inventory verification failed") from exc


def attest(mode, record, run=RUN, boot_id=BOOT_ID):
    """One verified start per mode and boot; the guest reads this instead of re-running the verifier."""
    value = {"mode": mode, "runtime_inventory_sha256": record["runtime_inventory_sha256"],
             "boot_id": Path(boot_id).read_text().strip()}
    fd = os.open(Path(run, f"dincharya-uat-gate-{mode}.json"), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as handle:
        handle.write(json.dumps(value, sort_keys=True) + "\n")


def cleanup(device="/dev/vdc", sysfs="/sys/class/block", state=STATE, environ=os.environ):
    """ExecStopPost without any runtime: zero the report and seal regions after a failed journey."""
    require(environ.get("SERVICE_RESULT"), "systemd service result required")
    if environ["SERVICE_RESULT"] == "success" or not Path(state, "consumed").is_file():
        return
    name = Path(device).name
    require(stat.S_ISBLK(os.lstat(device).st_mode), "expected block device missing")
    block = Path(sysfs, name)
    require((block / "ro").read_text().strip() == "0"
            and (block / "size").read_text().strip() == str(EVIDENCE_BYTES // 512), "evidence device differs")
    fd = os.open(device, os.O_WRONLY | os.O_NOFOLLOW)
    try:
        os.lseek(fd, REPORT_OFFSET, os.SEEK_SET)
        zeros = memoryview(bytes(EVIDENCE_BYTES - REPORT_OFFSET))
        while zeros:
            zeros = zeros[os.write(fd, zeros):]
        os.fsync(fd)
    finally:
        os.close(fd)


def gate(mode, *, install=INSTALL, execve=os.execve, **kwargs):
    require(mode in MODES, "invalid gate mode")
    require(os.geteuid() == 0 or kwargs.get("unprivileged", False), "root required")
    if mode == "failure-cleanup":
        cleanup(**kwargs.get("cleanup", {}))
        return
    record = load_record(install)
    inventory_module = verify_bootstrap(record, install, interpreter=kwargs.get("interpreter"),
                                        gate_file=kwargs.get("gate_file"))
    verify_runtime(record, install, inventory_module)
    # Python finds pyvenv.cfg next to the path it was started from: start the venv interpreter the link names
    # (one level, as pinned in the record), never the link outside the venv, or the venv packages are not used.
    try:
        runtime = os.readlink(Path(install, "runtime-python"))
    except OSError as exc:
        raise GateRefused("runtime interpreter link missing") from exc
    require(os.path.isabs(runtime) and runtime == record.get("python"), "runtime interpreter differs from the record")
    attest(mode, record, **kwargs.get("attest", {}))
    script = str(Path(install, "bootstrap/tools/uat/isolated/vm_bootstrap.py"))
    execve(runtime, [runtime, "-I", "-B", script, mode], dict(ENV))


def main(argv):
    if sys.flags.isolated != 1 or sys.flags.no_site != 1:
        print("GATE REFUSED: bootstrap interpreter must run with -I -S", file=sys.stderr)
        return 1
    try:
        require(len(argv) == 1, "exactly one mode required")
        gate(argv[0])
        return 0
    except Exception as exc:
        print("GATE REFUSED: " + type(exc).__name__, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
