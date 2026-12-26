#!/usr/bin/env python3
"""PAN-07: the four future-date Adhika cases in a disposable, software-emulated guest.

    python3 -B scripts/adhika-future-date.py --out DIR

QEMU TCG with instruction counting: no KVM, sudo, network, host clock change or personal data. The guest filesystem is
built in memory from two local images and a clean export of HEAD. Three boots: current time (clocks only), July 2030
(out of horizon) and August 2031 (in horizon). Every boot gets a fresh PostgreSQL 17 cluster, runs the reviewed guest
steps, and is judged here by the existing clock and report checks. DIR receives the consoles and result.json."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
from hashlib import file_digest
import json
import os
from pathlib import Path
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
import time

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from tools.uat.isolated import clock_qualification as clocks, timeshift as ts  # noqa: E402

QEMU = "/usr/bin/qemu-system-x86_64"
KERNEL = Path.home() / "dincharya-vm-build/images/vmlinuz"
POSTGRES = "sha256:ff87138949ad9a46f32ff23bd6852b52ce024a13dffe9b4087be98292cdd3b4f"
PYTHON = "sha256:fff0b1b58321339ad0de04804548cb8ff14c9a929e6eead08ce3cd96535493ca"
MARK = "ADHIKA-GUEST "
# With -icount the TSC, RTC and timers all derive from one counted virtual clock. TCG cannot advertise the hardware
# nonstop_tsc bit, so that single requirement is replaced by its absence. Every other clock check is unchanged.
EMULATED_TSC_FLAGS = ("constant_tsc",)
PHASES = ("normal", "out-of-horizon", "in-horizon")
SKIP = ("usr/share/doc/*", "usr/share/man/*", "usr/share/locale/*", "usr/lib/x86_64-linux-gnu/libLLVM*",
        "usr/lib/postgresql/17/lib/bitcode", "dev/*")
SOURCE = "opt/dincharya-uat/bootstrap"
VENV = "opt/dincharya-timeshift-venv"
INIT = """#!/bin/sh
export PATH=/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin
mount -t proc proc /proc; mount -t sysfs sys /sys; mount -t devtmpfs dev /dev
mkdir -p /dev/shm /run/postgresql; mount -t tmpfs shm /dev/shm; chmod 1777 /dev/shm /tmp
ln -s /proc/self/fd /dev/fd; exec </dev/null >/dev/ttyS0 2>&1
usermod -s /usr/sbin/nologin postgres
for word in $(cat /proc/cmdline); do case $word in adhika.*) set -- "$@" "${word#adhika.}";; esac; done
env -i PATH=/usr/bin:/bin LC_ALL=C /%s/bin/python -B /%s/tools/uat/isolated/tcg_guest.py "$@"
sync; echo o > /proc/sysrq-trigger; sleep 60
""" % (VENV, SOURCE)


def out(*argv):
    return subprocess.run(argv, check=True, stdout=subprocess.PIPE, text=True).stdout.strip()


def unpack(image, root, *options):
    container = out("docker", "create", "--network", "none", image)
    try:
        with subprocess.Popen(["docker", "export", container], stdout=subprocess.PIPE) as export:
            subprocess.run(["tar", "-x", "-C", root, *options], stdin=export.stdout, check=True)
        if export.returncode:
            raise RuntimeError("image export failed")
    finally:
        out("docker", "rm", "-v", container)      # -v: the PostgreSQL image declares a data volume


def pack(root, destination):
    """A root-owned initramfs (newc). Python, because this host has no cpio."""
    count = 0
    with gzip.open(destination, "wb", 1) as archive:
        def entry(name, mode, data=b"", device=(0, 0)):
            nonlocal count
            count += 1
            raw = name.encode() + b"\0"
            head = b"070701" + b"".join(b"%08x" % x for x in (count, mode, 0, 0, 1, 1, len(data), 0, 0, *device, len(raw), 0)) + raw
            archive.write(head + b"\0" * (-len(head) % 4) + data + b"\0" * (-len(data) % 4))
        for folder, directories, files in os.walk(root):
            for item in sorted(directories + files):
                path = Path(folder, item)
                mode, name = path.lstat().st_mode, str(path.relative_to(root))
                if stat.S_ISLNK(mode):
                    entry(name, mode, os.readlink(path).encode())
                elif stat.S_ISDIR(mode):
                    entry(name, mode | 0o555)
                elif stat.S_ISREG(mode):
                    entry(name, mode | (0o555 if mode & 0o111 else 0o444), path.read_bytes())
        entry("dev/console", stat.S_IFCHR | 0o600, device=(5, 1))
        entry("TRAILER!!!", 0)


def build(work, revision):
    root = work / "root"
    root.mkdir()
    unpack(POSTGRES, root, *("--exclude=" + item for item in SKIP))
    unpack(PYTHON, root, "--wildcards", "--exclude=__pycache__", "usr/local/*")
    source = root / SOURCE
    source.mkdir(parents=True)
    with subprocess.Popen(["git", "-C", REPO, "archive", revision], stdout=subprocess.PIPE) as export:
        subprocess.run(["tar", "-x", "-C", source], stdin=export.stdout, check=True)
    if export.returncode:
        raise RuntimeError("source export failed")
    (root / VENV / "bin").mkdir(parents=True)
    (root / VENV / "bin/python").symlink_to("/usr/local/bin/python3.12")
    (root / VENV / "pyvenv.cfg").write_text("home = /usr/local/bin\ninclude-system-site-packages = true\n")
    (root / "opt/dincharya-uat/runtime-python").symlink_to(f"/{VENV}/bin/python")
    (root / "opt/pg17").symlink_to("/usr/lib/postgresql/17")
    (root / "mnt/dincharya-uat-input").symlink_to("/" + SOURCE)
    (root / "var/lib/dincharya-uat").mkdir()
    (root / "dev").mkdir(exist_ok=True)
    (root / "init").write_text(INIT)
    (root / "init").chmod(0o755)
    pack(root, work / "guest.gz")
    shutil.rmtree(root)
    return work / "guest.gz"


def argv(phase, image, values):
    rtc = "utc" if phase == "normal" else clocks.PHASE_RTC[phase]
    words = " ".join(f"adhika.{key}={value}" for key, value in values.items())
    return [QEMU, "-nodefaults", "-no-user-config", "-no-reboot", "-machine", "q35", "-accel", "tcg",
            "-icount", "shift=1,sleep=on", "-cpu", "Skylake-Client-v4", "-smp", "1", "-m", "2048",
            "-rtc", f"base={rtc},clock=vm,driftfix=none", "-nic", "none", "-display", "none", "-monitor", "none",
            "-serial", "stdio", "-kernel", str(KERNEL), "-initrd", str(image),
            "-append", f"no-kvmclock console=ttyS0,115200n8 {words}"]


def judge(phase, values, console, before, after, status):
    """The existing host checks over one boot. Raises on any difference."""
    if status != 0:
        raise ValueError(f"guest did not power off by itself ({status})")
    lines = [line[len(MARK):] for line in console.split("\n") if line.startswith(MARK)]
    if len(lines) != 1:
        raise ValueError("guest result missing or repeated")
    result = json.loads(lines[0])
    if "error" in result or "refused" in result:
        raise ValueError(json.dumps(result.get("error") or result["refused"]["results"])[-1500:])
    expected = {"phase": phase, "nonce": values["nonce"], "host_epoch": float(values["epoch"]), "binding": values["binding"]}
    clock_request, sysid = dict(expected, operation=ts.CLOCK_OPERATION), result["system_identifier"]
    sample, log = clocks.validate_report(result["clock_report"], clock_request, sysid)
    if "nonstop_tsc" in sample.get("cpu_flags", ()):
        raise ValueError("CPU flags are not those of the emulated guest")
    record = {"system_identifier": sysid, "clock": clocks.check(phase, sample, before, after, after[1] - before[1], log,
                                                               nonce=values["nonce"])}
    if phase != "normal":
        request = dict(expected, fixture_index_sha256=ts._fixture_index(REPO)[0], case_manifest_sha256=ts._case_manifest(REPO),
                       migration_chain_sha256=ts.plan_digest(ts._migration_chain(REPO)))
        if result["request"] != request:
            raise ValueError("guest inputs differ from this checkout")
        record["cases"] = ts.validate_report(result["report"], request, sysid)["results"]
    return record


def boot(phase, image, binding, directory):
    values = {"phase": phase, "nonce": secrets.token_hex(12), "epoch": repr(time.time()), "binding": binding}
    before = (time.time(), time.monotonic())
    console = directory / f"{phase}.console.txt"
    with console.open("xb") as output:
        guest = subprocess.Popen(argv(phase, image, values), stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT)
        try:
            status = guest.wait(ts.PHASE_SECONDS)
        except subprocess.TimeoutExpired:
            status = "timeout"
        finally:
            guest.kill()
            guest.wait()
    after = (time.time(), time.monotonic())
    try:
        record = judge(phase, values, console.read_text(errors="replace").replace("\r", ""), before, after, status)
        record["outcome"] = "pass"
    except Exception as error:      # reported and refused, never retried
        record = {"outcome": "fail", "reason": f"{type(error).__name__}: {error}"}
    return dict(record, phase=phase, host_seconds=round(after[1] - before[1], 1))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, required=True, help="new directory for the evidence")
    directory = parser.parse_args().out.resolve()
    if out("git", "-C", REPO, "status", "--porcelain"):
        parser.error("a clean checkout is required")
    revision = out("git", "-C", REPO, "rev-parse", "HEAD")
    directory.mkdir(mode=0o700)
    clocks.REQUIRED_TSC_FLAGS = EMULATED_TSC_FLAGS      # this process only judges emulated guests
    with tempfile.TemporaryDirectory(prefix="adhika-") as work:
        image = build(Path(work), revision)
        inputs = {"revision": revision, "postgres_image": POSTGRES, "python_image": PYTHON}
        for name, path in (("qemu", QEMU), ("kernel", KERNEL), ("guest", image)):
            with open(path, "rb") as handle:
                inputs[name + "_sha256"] = file_digest(handle, "sha256").hexdigest()
        with ThreadPoolExecutor(2) as pool:         # two guests at a time fit beside Docker in 8 GB
            rows = list(pool.map(lambda phase: boot(phase, image, ts.plan_digest(inputs), directory), PHASES))
    identities = [row.get("system_identifier") for row in rows]
    passed = all(row["outcome"] == "pass" for row in rows) and len(set(identities)) == len(PHASES)
    (directory / "result.json").write_text(json.dumps({"passed": passed, "inputs": inputs, "boots": rows}, indent=1) + "\n")
    for row in rows:
        print(row["outcome"].upper(), row["phase"], f"{row['host_seconds']}s", row.get("reason", ""),
              " ".join(f"{case['id']}={case['outcome']}" for case in row.get("cases", [])))
    print("PASS" if passed else "FAIL", directory / "result.json")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
