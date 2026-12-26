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
QEMU = "/usr/bin/qemu-system-x86_64"
RECORD = re.compile(rb"\[ *(\d+)\.(\d{6})\] (.*)")
KERNEL = b"Linux version 6.1.0-29-amd64 "
OUTCOMES = (("failed", b"Fast TSC calibration failed"), ("passed", b"Fast TSC calibration using PIT"))
PASSED = b"Calibrating delay loop"       # always logged just after the switch, before a second CPU starts


def judge(console):
    """(calibration outcome, microseconds the log clock stepped back at the one transition pair).

    The step decides whether the strict log check would refuse the boot, so it is measured whether or not the kernel
    logged a fast-calibration outcome. A boot without the kernel or the pair is unreadable, never a clean sample."""
    records = [(int(m[1]) * 10**6 + int(m[2]), m[3]) for m in RECORD.finditer(console)]
    outcome = next((name for name, text in OUTCOMES if any(text in line for _, line in records)), "not_logged")
    enabled = [i for i, (_, text) in enumerate(records) if text.startswith(b"tsc: Detected")]
    if not any(KERNEL in text for _, text in records) or not enabled or enabled[-1] + 1 >= len(records):
        return "unreadable", None
    return outcome, max(0, records[enabled[-1]][0] - records[enabled[-1] + 1][0])


def boot(cpus, images, accel, log, seconds=30):
    # Same machine, CPU, memory and RTC options as the sealed guest (tools/uat/isolated/timeshift.py).
    cpu = "host,+invtsc" if accel == "kvm" else "max"
    argv = [QEMU, "-nodefaults", "-no-user-config", "-no-reboot", "-machine", "q35", "-accel", accel,
            "-cpu", cpu, "-smp", str(cpus), "-m", "2048", "-rtc", "base=utc,clock=vm,driftfix=none", "-nic", "none",
            "-display", "none", "-monitor", "none", "-serial", "stdio", "-kernel", str(images / "vmlinuz"),
            "-initrd", str(images / "initrd.gz"), "-append", "no-kvmclock console=ttyS0,115200n8 ignore_loglevel"]
    guest = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    console, deadline = b"", time.monotonic() + seconds
    try:
        while not re.search(re.escape(PASSED) + rb"[^\n]*\n", console):
            if time.monotonic() > deadline:
                break
            if select.select([guest.stdout], [], [], 0.2)[0]:
                chunk = os.read(guest.stdout.fileno(), 65536)
                if not chunk:
                    break
                console += chunk
    finally:
        guest.kill()
        guest.wait()
        guest.stdout.close()
        log.write_bytes(console)            # kept, so an unexpected boot can be explained
    return judge(console)


def host_offset():
    return time.time() - time.monotonic()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--boots", type=int, default=15, help="boots per topology")
    parser.add_argument("--images", type=Path, default=IMAGES)
    parser.add_argument("--accel", choices=("kvm", "tcg"), default="kvm")
    parser.add_argument("--host-seconds", type=float, default=70, help="minimum time to watch the host clock")
    parser.add_argument("--logs", type=Path, help="new directory for the boot logs")
    args = parser.parse_args()
    logs = args.logs or IMAGES.parent / f"evidence/tsc-calibration-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}"
    logs.mkdir(mode=0o700)
    started = time.monotonic()
    rows, offsets = {1: [], 2: []}, [host_offset()]
    for n in range(args.boots):
        for cpus in rows:                       # alternate, so host load affects both alike
            rows[cpus].append(boot(cpus, args.images, args.accel, logs / f"cpus{cpus}-{n:02d}.log"))
            offsets.append(host_offset())
    while len(offsets) < 2 or time.monotonic() - started < args.host_seconds:
        time.sleep(0.5)
        offsets.append(host_offset())
    for cpus, results in rows.items():
        table = {name: {"boots": len(steps), "stepped_back": sum(step > 0 for step in steps), "largest_us": max(steps)}
                 for name in ("passed", "failed", "not_logged")
                 if (steps := [step for outcome, step in results if outcome == name])}
        print(json.dumps({"cpus": cpus, "boots": len(results), "stepped_back": sum(bool(step) for _, step in results),
                          "unreadable": sum(step is None for _, step in results), "by_fast_calibration": table}))
    clean = all(step == 0 for _, step in rows[1])
    moved = max(offsets) - min(offsets)         # the qualification refuses a boot when the host clock moves over 2 s
    steady = moved < 0.5
    print(f"ONE CPU: {'CLEAN' if clean else 'NOT CLEAN'}\nHOST CLOCK: {'STEADY' if steady else 'STEPPING'} "
          f"({moved:.3f} s in {time.monotonic() - started:.0f} s)\nBoot logs: {logs}")
    return 0 if clean and steady else 1


if __name__ == "__main__":
    raise SystemExit(main())
