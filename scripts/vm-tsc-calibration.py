#!/usr/bin/env python3
"""Count early-boot printk clock reversals on the guest's exact kernel. Not an acceptance run.

Linux stamps early log records from jiffies until the TSC is calibrated. When fast calibration fails, that switch
happens late and the log clock steps back to zero, which the strict clock qualification refuses. This boots only the
unsealed Debian installer kernel, stopping each guest just after the switch. It uses no sealed media, disk,
network, grant or ledger. It is a controlled comparison, not a failure rate for the sealed guest. Needs /dev/kvm: `sudo -g kvm python3 -B scripts/vm-tsc-calibration.py`."""
import argparse
import json
import os
from pathlib import Path
import re
import select
import subprocess
import time

IMAGES = Path.home() / "dincharya-vm-build/images"
RECORD = re.compile(rb"\[ *(\d+)\.(\d{6})\] (.*)")
KERNEL = b"Linux version 6.1.0-29-amd64 "
PASSED = b"Calibrating delay loop"       # always logged just after the switch, before a second CPU starts


def judge(console):
    """The outcome of the one transition pair; a boot that does not show it on the expected kernel is not a sample."""
    records = [(int(m[1]) * 10**6 + int(m[2]), m[3]) for m in RECORD.finditer(console)]
    if not any(KERNEL in text for _, text in records):
        raise SystemExit("not the guest's kernel")
    failed = any(b"Fast TSC calibration failed" in text for _, text in records)
    if not failed and not any(b"Fast TSC calibration using PIT" in text for _, text in records):
        raise SystemExit("no fast calibration outcome was logged")
    enabled = [i for i, (_, text) in enumerate(records) if text.startswith(b"tsc: Detected")]
    if not enabled or enabled[-1] + 1 >= len(records):
        raise SystemExit("the TSC transition pair was not logged")
    before, after = records[enabled[-1]][0], records[enabled[-1] + 1][0]
    return failed, max(0, before - after)


def boot(cpus, images, accel, seconds=30):
    # Same machine, CPU, memory and RTC options as the sealed guest (tools/uat/isolated/timeshift.py).
    cpu = "host,+invtsc" if accel == "kvm" else "max"
    argv = ["qemu-system-x86_64", "-nodefaults", "-no-user-config", "-no-reboot", "-machine", "q35", "-accel", accel,
            "-cpu", cpu, "-smp", str(cpus), "-m", "2048", "-rtc", "base=utc,clock=vm,driftfix=none", "-nic", "none",
            "-display", "none", "-monitor", "none", "-serial", "stdio", "-kernel", str(images / "vmlinuz"),
            "-initrd", str(images / "initrd.gz"), "-append", "no-kvmclock console=ttyS0,115200n8 ignore_loglevel"]
    guest = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    console, deadline = b"", time.monotonic() + seconds
    try:
        while not re.search(re.escape(PASSED) + rb"[^\n]*\n", console):
            if time.monotonic() > deadline:
                raise SystemExit("guest did not pass the TSC switch: " + repr(console[-300:]))
            if select.select([guest.stdout], [], [], 0.2)[0]:
                chunk = os.read(guest.stdout.fileno(), 65536)
                if not chunk:
                    raise SystemExit("QEMU stopped: " + repr(console[-300:]))
                console += chunk
    finally:
        guest.kill()
        guest.wait()
    return judge(console)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--boots", type=int, default=15, help="boots per topology")
    parser.add_argument("--images", type=Path, default=IMAGES)
    parser.add_argument("--accel", choices=("kvm", "tcg"), default="kvm")
    args = parser.parse_args()
    rows = {1: [], 2: []}
    for _ in range(args.boots):
        for cpus in rows:                       # alternate, so host load affects both alike
            rows[cpus].append(boot(cpus, args.images, args.accel))
    for cpus, results in rows.items():
        table = {}
        for name, outcome in (("calibration_failed", True), ("calibration_passed", False)):
            steps = [step for failed, step in results if failed is outcome]
            table[name] = {"boots": len(steps), "stepped_back": sum(step > 0 for step in steps),
                           "largest_us": max(steps, default=0)}
        print(json.dumps({"cpus": cpus, **table}))


if __name__ == "__main__":
    main()
