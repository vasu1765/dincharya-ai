#!/usr/bin/env python3
"""M2-FINAL-02 owner-attended future-date VM qualification (extends the v3 runtime automation).

    python3 -B scripts/vm-final02.py prepare
        Verify the retained v3 runtime, build one standalone disposable copy, install the reviewed guest bootstrap
        through the existing provision-guest.sh (guest credentials typed locally, never stored), seal the image and
        the read-only input, and render both exact approval digests with `vm plans` inside the dedicated service.

    python3 -B scripts/vm-final02.py resume-plans
        For an attempt that sealed its media but stopped before the plans (state step `provisioned`): verify the sealed
        media, candidate and runtime again, rebuild the service checkout and render both approval digests.

    python3 -B scripts/vm-final02.py execute --clock-grant <sha256> --adhika-grant <sha256>
        After the owner approves both digests: one clock qualification (normal, July 2030, August 2031), then one
        positive Adhika acceptance (two boots), each consuming its single-use grant, then the cleanup readback.

    python3 -B scripts/vm-final02.py renew-clock
        After a clock qualification that consumed its grant and failed (state step `plans-rendered`): verify that no
        guest or unit remains, the run roots are empty, the ledger holds exactly the consumed clock grants, and the
        sealed media are unchanged; then give the next qualification a fresh run root and render two new digests.
        Nothing is installed, provisioned or sealed again; the consumed grant is never reused.

    python3 -B scripts/vm-final02.py status
        Print the recorded state (paths, pins, digests, results) without privilege.

Run as the normal WSL user from a clean checkout. `sudo -v` asks for the host password; every privileged step is
`sudo -n`. The host clock, the production horizon and the preserved runtime are never changed. Any failure stops
and retains the disposable copy for inspection; no step is retried and no grant is reused.
"""
import argparse
import datetime
import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import select
import shutil
import subprocess
import sys
import tempfile
import time

REPO = Path(__file__).resolve().parent.parent
CANDIDATE = "07f717da7b8fcc7935d3e460216c508ef57d2ad8"   # FINAL-02: installer, review and boot-path corrections (FINAL-02-VM)
EVIDENCE_HOME = Path.home() / "dincharya-vm-build" / "evidence"
STAGE_HOME = Path("/var/lib/dincharya-vm-build")
RUNTIME = STAGE_HOME / "auto-20261214T214420Z-e033e9f0" / "runtime.qcow2"
RUNTIME_SHA = "ca9989dc7db1ac09397a79e58d326ab616c205c89592053aec88761196fe80ab"
ACCOUNT = "dincharya-vm-time"
QEMU, QEMU_IMG, QEMU_VERSION = "/usr/bin/qemu-system-x86_64", "/usr/bin/qemu-img", "8.2.2"
QEMU_SHA = "774bfda7b6e41beece5b3abff3568b08b268e0df126eb3b301c1d533a25f2510"      # v3 pins
QEMU_IMG_SHA = "2009372c8d815295cb54d3866cf55b045433e478fef971475b863ac3dbfb9682"
BIOS = "/usr/share/seabios/bios-256k.bin"
VENV_PYTHON = "/opt/dincharya-timeshift-venv/bin/python"
PROVISION = "tools/uat/isolated/vm_bootstrap_install/provision-guest.sh"
INSTALLER = "tools/uat/isolated/vm_bootstrap_install/install.py"
# Read-only guest survey printed before installation, so any stop is diagnosable from the serial evidence: the
# installer's own residue scan, runtime tree modes, the kernel command line and GRUB settings, and unit links that a
# mask would meet. Never fails the command (each part ends with `|| true`).
SURVEY = ("{ echo SURVEY-BEGIN; "
          "printf 'TSC constant_tsc=%s nonstop_tsc=%s clocksource=%s\\n' "
          "\"$(grep -m1 '^flags' /proc/cpuinfo | grep -cw constant_tsc)\" "
          "\"$(grep -m1 '^flags' /proc/cpuinfo | grep -cw nonstop_tsc)\" "
          "\"$(cat /sys/devices/system/clocksource/clocksource0/current_clocksource 2>/dev/null)\" || true; "
          "/usr/bin/python3 -I -S -B $INSTALLER residual | /usr/bin/python3 -I -S -c "
          "'import json,sys; r=json.load(sys.stdin); print(json.dumps({k: len(v) if isinstance(v, list) else v "
          "for k, v in r.items()}, sort_keys=True)); print(json.dumps({k: r[k] for k in (\"sudoers_d\", "
          "\"scheduled_jobs\")}, sort_keys=True))' || true; "
          "stat -c '%a %U %n' /opt /opt/python312 /opt/pg17 /opt/dincharya-timeshift-venv "
          "/opt/dincharya-timeshift-venv/bin /opt/dincharya-timeshift-venv/lib || true; "
          "for f in /proc/cmdline /etc/default/grub /etc/default/grub.d/*.cfg; do "
          "[ -r \"$f\" ] && printf '%s no-kvmclock=%s console=%s clocksource=%s\\n' \"$f\" "
          "\"$(grep -o 'no-kvmclock' \"$f\" | wc -l)\" \"$(grep -o 'console=[^ \\\"]*' \"$f\" | tr '\\n' ,)\" "
          "\"$(grep -o 'clocksource=[^ \\\"]*' \"$f\" | tr '\\n' ,)\"; done || true; "
          "ls -ld /etc/default/grub.d 2>&1 || true; "
          "for d in /var/lib/postgresql /var/lib/dincharya-uat /mnt/dincharya-uat-input; do "
          "printf 'STATE %s entries=%s\\n' \"$d\" \"$(ls -A \"$d\" 2>/dev/null | wc -l)\"; done || true; "
          "for u in ssh.service sshd.service systemd-timesyncd.service networking.service; do "
          "ls -l /etc/systemd/system/$u 2>/dev/null || true; done; echo SURVEY-END; :; } 2>&1 | head -c 6000 && ")
HEX = re.compile(r"[0-9a-f]{64}")
# The dedicated launcher boundary of NATIVE-TIMESHIFT.md step 4 (the probe re-checks uid, capabilities, NoNewPrivs and
# a loopback-only namespace). Write access is limited to the empty run root and the private grant ledger.
SERVICE = ("User=" + ACCOUNT, "SupplementaryGroups=kvm", "DevicePolicy=closed", "DeviceAllow=/dev/kvm rw",
           "PrivateNetwork=yes", "RestrictAddressFamilies=AF_UNIX", "NoNewPrivileges=yes", "CapabilityBoundingSet=",
           "ProtectClock=yes", "IPAddressDeny=any", "ProtectHome=yes", "ProtectSystem=strict", "PrivateTmp=yes",
           "KillMode=control-group", "RuntimeMaxSec=900", "TimeoutStopSec=5s", "SendSIGKILL=yes", "MemoryMax=4G")
BUILD = ("User=" + ACCOUNT, "SupplementaryGroups=kvm", "NoNewPrivileges=yes", "PrivateNetwork=yes",
         "ProtectSystem=strict", "ProtectHome=yes", "PrivateTmp=yes", "DevicePolicy=closed", "DeviceAllow=/dev/kvm rw",
         "MemoryMax=3G", "RuntimeMaxSec=900s", "TimeoutStopSec=5s", "KillMode=control-group", "ProtectClock=yes",
         "RestrictAddressFamilies=AF_UNIX", "IPAddressDeny=any", "CapabilityBoundingSet=")


class Stop(RuntimeError):
    pass


def require(ok, message):
    if not ok:
        raise Stop(message)


def sha(path):
    with open(path, "rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def run(argv, **kw):
    return subprocess.run([str(a) for a in argv], check=True, **kw)


def out(argv, **kw):
    return run(argv, stdout=subprocess.PIPE, text=True, **kw).stdout.strip()


def sudo(*argv, **kw):
    return run(["sudo", "-n", *argv], **kw)


def sudo_out(*argv):
    return out(["sudo", "-n", *argv])


def sudo_names(directory):
    """Entry names of a root-only directory, boundaries preserved (NUL-separated, nothing stripped)."""
    listing = run(["sudo", "-n", "find", directory, "-mindepth", "1", "-maxdepth", "1", "-printf", "%P\\0"],
                  stdout=subprocess.PIPE).stdout.decode("utf-8", "surrogateescape")
    return sorted(listing.split("\0")[:-1])


def sudo_sha(path):
    return sudo_out("sha256sum", path).split()[0]


# -- unprivileged staging --------------------------------------------------------------------------------------
def tree_manifest(root):
    """README procedure: every relative POSIX regular-file path -> SHA-256; links and nonregular files refused."""
    root = Path(root).resolve(strict=True)
    entries = {}
    for path in sorted(root.rglob("*")):
        require(not path.is_symlink(), f"symlink in reviewed tree: {path.relative_to(root)}")
        if path.is_dir():
            continue
        require(path.is_file() and path.stat().st_nlink == 1, f"nonregular or linked file: {path.relative_to(root)}")
        entries[path.relative_to(root).as_posix()] = sha(path)
    require(entries, "empty reviewed tree")
    return json.dumps(entries, sort_keys=True, separators=(",", ":")).encode()


def export_candidate(repo, candidate, destination):
    """The exact committed tree (no working-tree bytes): `git archive` of the full candidate commit."""
    found = subprocess.run(["git", "-C", str(repo), "rev-parse", "--verify", "--quiet", candidate + "^{commit}"],
                           capture_output=True, text=True)
    require(found.returncode == 0 and found.stdout.strip() == candidate, "candidate commit missing")
    destination.mkdir(mode=0o700)
    archive = subprocess.Popen(["git", "-C", str(repo), "archive", "--format=tar", candidate], stdout=subprocess.PIPE)
    with archive.stdout:   # umask 022: the guest's unprivileged PostgreSQL and child must be able to read the export
        run(["tar", "-x", "--no-same-owner", "-C", destination], stdin=archive.stdout, preexec_fn=world_readable)
    require(archive.wait() == 0, "git archive failed")


def world_readable():
    os.umask(0o022)


def ext4_image(path, source, label, size_mib):
    with open(path, "xb") as handle:
        handle.truncate(size_mib * 1024 * 1024)
    run(["mkfs.ext4", "-q", "-F", "-L", label, "-d", source, path])


def stage_inputs(work, candidate, repo=REPO):
    """Build the provisioning staging disk (source/, source.json, input.json) and the acceptance input disk (the
    export itself). The bootstrap source and the guest input are the same reviewed export, so input.json equals
    source.json and the installer's `inputs ⊇ source` binding holds exactly."""
    export = work / "export"
    export_candidate(repo, candidate, export)
    manifest = tree_manifest(export)
    stage = work / "stage-tree"
    stage.mkdir(mode=0o700)
    shutil.copytree(export, stage / "source")
    for name in ("source.json", "input.json"):
        (stage / name).write_bytes(manifest)
    ext4_image(work / "stage.raw", stage, "DCA_STAGE", 128)
    ext4_image(work / "input.raw", export, "DCA_INPUT", 96)
    digest = hashlib.sha256(manifest).hexdigest()
    return {"manifest_sha256": digest, "files": len(json.loads(manifest)),
            "stage_raw_sha256": sha(work / "stage.raw"), "input_raw_sha256": sha(work / "input.raw")}


def marker_json(copy_id):
    """Exact content check_marker() accepts."""
    require(re.fullmatch(r"[0-9a-f]{32}", copy_id), "copy id malformed")
    return json.dumps({"copy_id": copy_id, "runtime_sha256": RUNTIME_SHA, "purpose": "disposable-build-copy"})


def guest_command(copy_id, manifest_sha, begin, rc_marker):
    """One root shell line on the build copy: owner marker, provision-guest.sh copied from the read-only staging
    disk to /run, then the reviewed one-shot installer, which prints its JSON and powers the guest off on success.
    The markers are split so the echoed command line never matches them."""
    require(HEX.fullmatch(manifest_sha), "manifest digest malformed")
    marker = marker_json(copy_id)
    return ("umask 077; dmesg -n 1; printf '\\n%s%s\\n' '" + begin[:10] + "' '" + begin[10:] + "'; "
            "test -x /usr/bin/python3 && test -x " + VENV_PYTHON + " && "
            "printf '%s' '" + marker + "' > /etc/dincharya-uat-build-copy.json && "
            "chmod 0600 /etc/dincharya-uat-build-copy.json && M=$(mktemp -d) && "
            "mount -o ro,noload,nodev,nosuid,noexec /dev/vdb \"$M\" && "
            "cp \"$M/source/" + PROVISION + "\" /run/provision-guest.sh && "
            + SURVEY.replace("$INSTALLER", "\"$M/source/" + INSTALLER + "\"") +
            "umount \"$M\" && rmdir \"$M\" && "
            "/bin/sh /run/provision-guest.sh " + copy_id + " " + manifest_sha + " " + manifest_sha + "; "
            "rc=$?; printf '\\n%s%s:%s\\n' '" + rc_marker[:10] + "' '" + rc_marker[10:] + "' \"$rc\"")


def judge_build(captured, begin, rc_marker):
    """Verdict on the serial bytes after the begin marker. The installer prints its JSON before unmount, sync and
    poweroff, so the JSON alone is not enough: the guest kernel must also report its own power-down (a reset after the
    JSON also ends QEMU with status 0 under -no-reboot), and any status line must be 0."""
    returned = re.search(re.escape(rc_marker.encode()) + rb":([0-9]+)", captured)
    require(returned is None or returned.group(1) == b"0", "provision-guest.sh failed in the guest; see build-serial.txt")
    require(b"reboot: Restarting system" not in captured, "the guest reset instead of powering off")
    require(b"reboot: Power down" in captured, "the guest did not report its own power-down")
    # The acceptance boots use the same -cpu host,+invtsc; clock qualification requires nonstop_tsc. Checked here,
    # before any grant exists, instead of discovering it by spending the clock grant.
    require(re.search(rb"^TSC constant_tsc=1 nonstop_tsc=1 ", captured, re.M),
            "the guest has no invariant TSC (nonstop_tsc) under -cpu host,+invtsc: this host cannot qualify the clock")
    return parse_provision(captured, begin)


def evidence_bytes(buffer, begin):
    """Only serial output from the begin marker on is kept: nothing typed during login (a prompt that echoes after a
    console reset could otherwise put a password into the log)."""
    index = buffer.find(begin.encode())
    return buffer[index:] if index >= 0 else b"(no serial output kept: provisioning never started)\n"


def parse_provision(serial, begin):
    """The installer's single JSON line after the begin marker; requires readback.ok and an uninstalled journey."""
    text = serial.decode("utf-8", "replace")
    tail = text.split(begin, 1)
    require(len(tail) == 2, "provisioning never started")
    match = re.search(r"^\{\"installation\":.*\}\s*$", tail[1], re.M)
    require(match, "installer JSON missing from the serial console")
    result = json.loads(match.group(0).strip())
    require(result.get("readback", {}).get("ok") is True, "guest readback failed")
    require(result["installation"].get("status") == "installed-not-executed", "unexpected installation status")
    return result


# -- privileged host steps -------------------------------------------------------------------------------------
def no_qemu():
    for argv in (["pgrep", "-x", "qemu-system-x86"], ["pgrep", "-f", "^/usr/bin/qemu-system-x86_64"]):
        require(subprocess.run(argv, stdout=subprocess.DEVNULL).returncode == 1, "a QEMU process is running")


def standalone(image):
    chain = json.loads(sudo_out(QEMU_IMG, "info", "--output=json", "--backing-chain", image))
    require(len(chain) == 1 and chain[0].get("format") == "qcow2"
            and not any(k in chain[0] for k in ("backing-filename", "full-backing-filename"))
            and "data-file" not in chain[0].get("format-specific", {}).get("data", {}), "image is not standalone qcow2")


def service_argv(unit, properties, argv, *, setenv=(), pipe=True):
    return ["sudo", "-n", "systemd-run", "--unit=" + unit, "--wait", "--collect", "--quiet",
            *(["--pipe"] if pipe else []), *[f"--property={p}" for p in properties],
            *[f"--setenv={e}" for e in setenv], *argv]


def build_boot(unit, copy, stage_raw):
    return service_argv(unit, (*BUILD, "ReadWritePaths=" + str(copy)), [
        QEMU, "-machine", "q35,accel=kvm", "-cpu", "host,-kvmclock,+invtsc", "-m", "2048", "-smp", "2", "-nic", "none",
        "-display", "none", "-serial", "stdio", "-monitor", "none", "-no-reboot", "-rtc", "base=utc,clock=vm",
        "-drive", f"file={copy},format=qcow2,if=virtio", "-drive", f"file={stage_raw},format=raw,if=virtio,readonly=on",
        "-boot", "c"])


class Serial:
    def __init__(self, proc):
        self.proc, self.buf = proc, b""

    def expect(self, pattern, timeout):
        deadline = time.monotonic() + timeout
        while True:
            match = re.search(pattern, self.buf)
            if match:
                before, self.buf = self.buf[:match.end()], self.buf[match.end():]
                return before
            require(time.monotonic() < deadline, "guest serial step timed out")
            if select.select([self.proc.stdout], [], [], 1)[0]:
                chunk = os.read(self.proc.stdout.fileno(), 65536)
                require(chunk, "guest serial stream ended")
                self.buf += chunk
                require(len(self.buf) < 8 * 1024 * 1024, "serial output limit")

    def send(self, line):
        self.proc.stdin.write((line + "\n").encode())
        self.proc.stdin.flush()

    def until_exit(self, failure, seconds):
        """Collect serial output until QEMU exits (the installer powers the guest off on success). A nonzero
        status line matching `failure` means the installer returned with an error: stop waiting at once.
        Returns everything after the last expect()."""
        deadline = time.monotonic() + seconds
        while True:
            returned = re.search(failure, self.buf)
            if returned and returned.group(1) != b"0":
                return self.buf
            ready = select.select([self.proc.stdout], [], [], 1)[0]
            chunk = os.read(self.proc.stdout.fileno(), 65536) if ready else b""
            if ready and not chunk:
                return self.buf          # serial closed: QEMU exited after the guest poweroff
            self.buf += chunk
            require(len(self.buf) < 8 * 1024 * 1024, "serial output limit")
            require(time.monotonic() < deadline, "guest provisioning timed out")


def contain(unit):
    subprocess.run(["sudo", "-n", "systemctl", "stop", unit], timeout=20, check=False)
    state = subprocess.run(["sudo", "-n", "systemctl", "show", unit, "-p", "LoadState", "-p", "ActiveState"],
                           capture_output=True, text=True, check=False)
    print("Containment readback:", state.stdout.strip().replace("\n", " "), file=sys.stderr)


# The candidate's own launcher (`-m tools.uat.isolated.vm_qualification`) reports a refusal by its class name only, and
# each clock phase invalidates its evidence disk and deletes its directory, so the attempt-3 clock run ("blocked:
# Unqualified") left nothing that names the failing phase or assertion. Changing the candidate would change the
# guest's source export and force a rebuild, so this launcher runs the candidate's own code from the same verified
# checkout: the same argument parsing, the same `invoke` call and output, the same exception classes. On a refusal it
# also prints the reason, the line that raised it, the clock phase, and for a clock-check refusal a bounded
# observation of the guest sample and kernel log (synthetic VM data, no credentials). The two tracing wrappers pass
# every argument, result and exception through unchanged.
LAUNCHER = r'''
import argparse, json, math, re, subprocess, sys, traceback
from pathlib import Path
from tools.uat.isolated import clock_qualification as clocks, target, timeshift as ts, vm_qualification as q

PICK = re.compile(r"clocksource|tsc|watchdog|timekeeping|command line|linux version|kvm|hpet|rtc|unstable|skew|"
                  r"dincharya-uat", re.IGNORECASE)
seen = {}


def short(text, limit):
    return text if len(text) <= limit else text[:limit] + "..."


def plain(item):
    if isinstance(item, bool) or item is None:
        return item
    if isinstance(item, int):
        return item if -10**18 < item < 10**18 else "out-of-range int"
    if isinstance(item, float):
        return round(item, 6) if math.isfinite(item) and abs(item) < 1e18 else repr(item)[:40]
    if isinstance(item, str):
        return short(item, 80)
    if isinstance(item, list):
        return [short(str(x), 40) for x in item[:16]]
    return type(item).__name__


def timestamp_reversals(matches):
    """Summarize adjacent printk records in original order, including non-clock messages."""
    count = largest = 0
    first = previous = None
    for index, match in enumerate(matches):
        if not match or len(match[2]) > 18 or int(match[2]) != index or len(match[3]) > 18:
            previous = None
            continue
        stamp = int(match[3])  # /dev/kmsg timestamps are microseconds
        if previous is not None and stamp < previous:
            count += 1
            delta = previous - stamp
            largest = max(largest, delta)
            if first is None:
                first = {"seq": index, "usec": stamp, "previous_seq": index - 1,
                         "previous_usec": previous, "backward_us": delta,
                         "previous_message": short(matches[index - 1][5], 120), "message": short(match[5], 120)}
        previous = stamp
    return {"count": count, "largest_us": largest, "first": first}


def observe(value, host_before, host_after, boot_seconds, kernel_log):
    result = {"boot_seconds": plain(boot_seconds)}
    try:
        (real0, mono0), (real1, mono1) = host_before, host_after
        result["host"] = {"interval": round(mono1 - mono0, 3), "launch_epoch": round(real0, 3),
                          "drift": round(abs((real1 - real0) - (mono1 - mono0)), 3)}
    except (TypeError, ValueError):
        result["host"] = None
    if type(value) is dict:
        sample = {key: plain(value.get(key)) for key in sorted(clocks.SAMPLE_FIELDS)}
        times = [value.get(k) for k in ("guest_realtime", "guest_rtc", "application", "postgres")]
        if all(type(t) in (int, float) and abs(t) < 1e18 for t in times):
            sample["spread"] = plain(float(max(times)) - float(min(times)))
        result["sample"] = sample
    else:
        result["sample"] = type(value).__name__
    text = kernel_log if isinstance(kernel_log, str) else ""
    heads = [line for line in text.split("\n") if line and not line.startswith(" ")]
    matches = [clocks.KMSG.fullmatch(line) for line in heads]
    gaps = [i for i, m in enumerate(matches) if m and (len(m[2]) > 18 or int(m[2]) != i)]
    relevant = [short(m[5], 200) for m in matches if m and PICK.search(m[5])]
    result["kernel"] = {
        "bytes": len(text), "records": len(heads), "ends_with_newline": text.endswith("\n"),
        "first": short(heads[0], 120) if heads else None, "last": short(heads[-1], 160) if heads else None,
        "malformed_headers": [short(h.split(";", 1)[0], 60) for h, m in zip(heads, matches) if not m][:5],
        "first_sequence_gap": gaps[0] if gaps else None, "timestamp_reversals": timestamp_reversals(matches),
        "relevant_total": len(relevant), "relevant": relevant[:60]}
    return result


def diagnostic_plan(candidate, media):
    return {"profile": "FINAL-03-printk-diagnostic", "candidate": candidate, "media": vars(media),
            "phase": "normal", "vcpu_order": [2, 1], "retries": 0, "clock_receipt": False}


def single_vcpu():
    """One host-side topology for all five boots, explicitly bound into both fresh plans.

    The sealed implementation already renders and validates acceptance argv from ts.CPUS.
    Its shifted qualification renderer spells the same count as a literal. Adapt that
    copy too, then let the existing canonical argv check independently compare them.
    This service process handles just one invocation. The checkout and media stay sealed.
    """
    if ts.CPUS != 2:
        raise ValueError("unexpected baseline VM topology")
    baseline_clock = q.clock_plan
    baseline_argv = clocks.sealed_qemu_argv

    def clock_plan(candidate, media):
        return dict(baseline_clock(candidate, media), cpus=1)

    def sealed_argv(*args, **kwargs):
        argv = baseline_argv(*args, **kwargs)
        index = argv.index("-smp") + 1
        if argv.count("-smp") != 1 or argv[index] != "2":
            raise ValueError("unexpected sealed VM topology")
        argv[index] = "1"
        return argv

    ts.CPUS = 1
    q.clock_plan = clock_plan
    clocks.sealed_qemu_argv = sealed_argv


def diagnose(candidate, media):
    # No application run, acceptance marker, qualification receipt or grant retry.
    import time
    q.candidate_checkout(candidate)
    ts._check_host_boundary()
    digest = ts.plan_digest(diagnostic_plan(candidate, media))
    ledger = q.consumed_dir()
    q.claim(digest, ledger)
    results = []
    for cpus in (2, 1):
        if cpus == 1:
            single_vcpu()
        ts.probe(media)
        seen.clear()
        try:
            record = clocks._run_phase(ts, "normal", media, ts.media_digests(media),
                                       clocks.SubprocessRunner(), time, time.monotonic())
            result = {"checks": "normal completed", "shutdown": record["shutdown"]}
        except clocks.Unqualified as error:
            # Stop on equipment or shutdown errors. A sampled clock refusal is a probe result.
            if not seen.get("sample_refused") or "kernel" not in seen.get("observation", {}):
                raise
            result = {"checks": "refused", "reason": short(str(error), 240)}
        target.refuse(any(Path(media.run_root).iterdir()), "diagnostic retained media")
        row = dict(result, cpus=cpus, observation=seen["observation"])
        print("diagnostic: " + json.dumps(row, sort_keys=True), file=sys.stderr, flush=True)
        results.append(row)
    return {"diagnostic_digest": digest, "observations": results, "acceptance": False}


def install(diagnostic=False):
    run_phase, check = clocks._run_phase, clocks.check

    def traced_run_phase(*args, **kwargs):
        seen["phase"] = args[1] if len(args) > 1 else kwargs.get("name")
        result = run_phase(*args, **kwargs)
        del seen["phase"]                   # named only when the refusal comes from inside a phase
        return result

    def traced_check(phase, value, host_before, host_after, boot_seconds, kernel_log, *, nonce):
        try:
            result = check(phase, value, host_before, host_after, boot_seconds, kernel_log, nonce=nonce)
            if diagnostic:
                seen["observation"] = observe(value, host_before, host_after, boot_seconds, kernel_log)
            return result
        except clocks.Unqualified:
            seen["sample_refused"] = True
            try:      # best effort: the candidate's own refusal is always the one that propagates
                seen["observation"] = observe(value, host_before, host_after, boot_seconds, kernel_log)
            except Exception as error:
                seen["observation"] = {"unavailable": type(error).__name__}
            raise

    clocks._run_phase, clocks.check = traced_run_phase, traced_check


def raised_at(error):
    for frame in reversed(traceback.extract_tb(error.__traceback__)):
        if frame.name not in ("require", "refuse"):
            return f"{Path(frame.filename).name}:{frame.lineno} in {frame.name}"
    return None


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("plans", "clock-plan", "clock", "plan", "run", "diagnose"))
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--media", required=True, type=Path)
    parser.add_argument("--single-vcpu", action="store_true")
    args = parser.parse_args(argv)
    install(diagnostic=args.mode == "diagnose")
    try:
        if args.single_vcpu:
            single_vcpu()
        media = json.loads(args.media.read_text())
        provisioning = ts.Provisioning(**media)
        if args.mode == "diagnose":
            target.refuse(args.single_vcpu, "probe requires the approved pair")
            result = diagnose(args.candidate, provisioning)
        else:
            result = q.invoke(args.mode, args.candidate, provisioning)
        print(json.dumps(result, sort_keys=True))
    except (OSError, ValueError, TypeError, target.TargetRefused, clocks.Unqualified, subprocess.SubprocessError) as error:
        print("VM qualification blocked: " + type(error).__name__, file=sys.stderr)
        print("reason: " + short(str(error), 300), file=sys.stderr)
        print("raised at: " + str(raised_at(error)), file=sys.stderr)
        if "phase" in seen:
            print("phase: " + str(seen["phase"]), file=sys.stderr)
        if "observation" in seen:
            print("observation: " + json.dumps(seen["observation"], sort_keys=True), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
'''


def vm(state, mode, *, grant=None):
    """One launcher call inside the dedicated service; returns its JSON."""
    unit = f"dincharya-vm-final02-{mode}-{state['tag'].lower()}"
    env = ["UAT_ISOLATED_CONSUMED_DIR=" + state["consumed"], "PYTHONDONTWRITEBYTECODE=1", "LC_ALL=C.UTF-8"]
    if grant:
        env += ["UAT_ISOLATED_ALLOW=disposable-only", "UAT_ISOLATED_PLAN_SHA256=" + grant]
    props = (*SERVICE, "WorkingDirectory=" + state["checkout"],
             "ReadWritePaths=" + state["run_root"] + " " + state["consumed"])
    command = ["/usr/bin/python3", "-B", "-c", LAUNCHER, mode,
               "--candidate", state["candidate"], "--media", state["media"]]
    if state.get("single_vcpu"):
        command.append("--single-vcpu")
    argv = service_argv(unit, props, command, setenv=env)
    done = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=1000)
    (Path(state["evidence"]) / f"vm-{mode}.stderr.txt").write_text(done.stderr)
    summary = " | ".join(line for line in done.stderr.strip().splitlines() if not line.startswith(("observation: ", "diagnostic: ")))
    require(done.returncode == 0, f"vm {mode} failed (exit {done.returncode}): {summary[-600:]}"
            + (f" (observation in vm-{mode}.stderr.txt)" if "observation: " in done.stderr else ""))
    (Path(state["evidence"]) / f"vm-{mode}.json").write_text(done.stdout)
    return json.loads(done.stdout)


def save(state):
    """Atomic: an interruption leaves either the previous or the new state.json, never a partial one."""
    path = Path(state["evidence"]) / "state.json"
    partial = path.with_name("state.json.partial")
    partial.write_text(json.dumps(state, indent=1, sort_keys=True) + "\n")
    os.replace(partial, path)


def read_state(path=None):
    """(state file, state): the named file, or the newest attempt's."""
    if path is None:
        candidates = sorted(EVIDENCE_HOME.glob("final02-*/state.json"))
        require(candidates, "no FINAL-02 state; run prepare first")
        path = candidates[-1]
    return Path(path), json.loads(Path(path).read_text())


def load_state(path=None):
    return read_state(path)[1]


def preflight():
    os.umask(0o077)
    require(os.geteuid() != 0, "run as the normal WSL user, not root")
    require("microsoft" in Path("/proc/sys/kernel/osrelease").read_text().lower(), "expected the Acer WSL host")
    require(sha(QEMU) == QEMU_SHA and sha(QEMU_IMG) == QEMU_IMG_SHA, "QEMU executable differs from the v3 pins")
    require(out([QEMU, "--version"]).startswith(f"QEMU emulator version {QEMU_VERSION}"), "QEMU version differs")
    require(Path(BIOS).is_file() and not Path(BIOS).is_symlink() and os.stat(BIOS).st_nlink == 1, "firmware missing")


def prepare(args):
    preflight()
    require(not out(["git", "-C", REPO, "status", "--porcelain", "--untracked-files=no"]), "checkout has changes")
    tag = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + secrets.token_hex(4)
    evidence = EVIDENCE_HOME / ("final02-" + tag)
    evidence.mkdir(parents=True)
    stage = STAGE_HOME / ("final02-" + tag)
    state = {"tag": tag, "candidate": CANDIDATE, "evidence": str(evidence), "stage": str(stage),
             "checkout": str(stage / "checkout"), "run_root": str(stage / "run"), "consumed": str(stage / "consumed"),
             "media": str(stage / "media.json"), "step": "staging"}
    save(state)
    print("Evidence:", evidence, flush=True)
    with tempfile.TemporaryDirectory(dir=evidence) as tmp:
        work = Path(tmp)
        state["inputs"] = stage_inputs(work, CANDIDATE)
        print("Staged the reviewed export:", state["inputs"]["files"], "files, manifest",
              state["inputs"]["manifest_sha256"], flush=True)
        print("Host sudo authorization is required for the disposable copy, its boot and sealing.", flush=True)
        run(["sudo", "-v"])
        no_qemu()
        standalone(RUNTIME)
        require(sudo_sha(RUNTIME) == RUNTIME_SHA, "retained v3 runtime differs from its recorded SHA-256")
        sudo("install", "-d", "-m", "0750", "-o", "root", "-g", ACCOUNT, stage)
        sudo("install", "-d", "-m", "0750", "-o", "root", "-g", ACCOUNT, stage / "build")
        copy, stage_raw = stage / "build" / "copy.qcow2", stage / "build" / "stage.raw"
        sudo(QEMU_IMG, "convert", "-O", "qcow2", RUNTIME, copy)
        standalone(copy)
        sudo("chown", f"{ACCOUNT}:{ACCOUNT}", copy)
        sudo("chmod", "0600", copy)
        sudo("install", "-m", "0440", "-o", "root", "-g", ACCOUNT, work / "stage.raw", stage_raw)
        require(sudo_sha(stage_raw) == state["inputs"]["stage_raw_sha256"], "staging disk copy differs")
        require(sudo_sha(RUNTIME) == RUNTIME_SHA, "retained runtime changed")
        state["step"] = "copied"
        save(state)
        state["provision"] = provision_copy(state, copy, stage_raw, evidence)
        state["step"] = "provisioned"
        save(state)
        seal(state, copy, work / "input.raw")
    run(["sudo", "-v"])
    state["plans"] = render_plans(state)
    state["step"] = "plans-rendered"
    save(state)
    packet(state)


def provision_copy(state, copy, stage_raw, evidence):
    copy_id = secrets.token_hex(16)
    begin, rc_marker = "DCAB_" + secrets.token_hex(12), "DCAR_" + secrets.token_hex(12)
    print("The preserved runtime is unchanged. Enter the guest credentials locally (not saved).", flush=True)
    user_pw = getpass.getpass("Debian uatadmin password: ")
    root_pw = getpass.getpass("Debian root password: ")
    require(all(v and "\n" not in v and "\r" not in v for v in (user_pw, root_pw)), "invalid password input")
    run(["sudo", "-v"])
    unit = "dincharya-vm-final02-build-" + state["tag"].lower()
    proc = subprocess.Popen(build_boot(unit, copy, stage_raw), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, bufsize=0)
    log = evidence / "build-serial.txt"
    serial = Serial(proc)
    authenticated = False
    try:
        print("Booting the disposable copy (no network) ...", flush=True)
        serial.expect(rb"dincharya-uat login:\s*", 240)
        serial.send("uatadmin")
        serial.expect(rb"Password:\s*", 30)
        serial.send(user_pw)
        user_pw = None
        serial.expect(rb"uatadmin@dincharya-uat:[^\r\n]*\$\s*", 60)
        serial.send("su -")
        serial.expect(rb"Password:\s*", 30)
        serial.send(root_pw)
        root_pw = None
        serial.expect(rb"root@dincharya-uat:[^\r\n]*#\s*", 60)
        authenticated = True
        print("Installing the reviewed guest bootstrap (provision-guest.sh) ...", flush=True)
        serial.send(guest_command(copy_id, state["inputs"]["manifest_sha256"], begin, rc_marker))
        serial.expect(re.escape(begin.encode()), 120)
        serial.buf = begin.encode() + serial.buf     # keep the marker so failure evidence starts here
        captured = serial.until_exit(re.escape(rc_marker.encode()) + rb":([0-9]+)", 900)
        log.write_bytes(captured)
        result = judge_build(captured, begin, rc_marker)
        require(proc.wait(timeout=30) == 0, "build boot did not end with a clean guest poweroff")
    except BaseException:
        user_pw = root_pw = None
        if not log.exists():
            log.write_bytes(evidence_bytes(serial.buf, begin)[-262144:])
        print("STOP: the disposable copy is retained for inspection:", copy, file=sys.stderr)
        if proc.poll() is None and authenticated:
            try:                       # the installer returned: power the guest off from its own shell first
                serial.send("sync; poweroff")
                proc.wait(timeout=90)
            except (OSError, subprocess.TimeoutExpired):
                pass
        if proc.poll() is None:
            contain(unit)
        raise
    (evidence / "provision.json").write_text(json.dumps(result, indent=1, sort_keys=True) + "\n")
    print("PASS guest installation and readback; guest powered itself off.", flush=True)
    return {"copy_id": copy_id, "installation": result["installation"],
            "readback_ok": result["readback"]["ok"]}


def seal(state, copy, input_raw):
    run(["sudo", "-v"])               # the provisioning boot may have outlived the sudo timestamp
    stage = Path(state["stage"])
    sealed = stage / "sealed"
    standalone(copy)
    sudo("install", "-d", "-m", "0755", "-o", "root", "-g", "root", sealed)
    guest = sealed / "guest.qcow2"
    sudo("mv", "-n", copy, guest)
    sudo("chown", "root:root", guest)
    sudo("chmod", "0644", guest)
    sudo("install", "-m", "0644", "-o", "root", "-g", "root", input_raw, sealed / "input.raw")
    standalone(guest)
    pins = {"guest_image_sha256": sudo_sha(guest), "input_image_sha256": sudo_sha(sealed / "input.raw"),
            "bios_sha256": sha(BIOS)}
    require(pins["input_image_sha256"] == state["inputs"]["input_raw_sha256"], "sealed input differs")
    require(sudo_sha(RUNTIME) == RUNTIME_SHA, "retained runtime changed")
    service_checkout(state)
    for directory in (state["run_root"], state["consumed"]):
        sudo("install", "-d", "-m", "0700", "-o", ACCOUNT, "-g", ACCOUNT, directory)
    media = {"qemu_binary": QEMU, "qemu_version": QEMU_VERSION, "qemu_img": QEMU_IMG, "bios": BIOS,
             "bios_sha256": pins["bios_sha256"], "guest_image": str(guest),
             "guest_image_sha256": pins["guest_image_sha256"], "input_image": str(sealed / "input.raw"),
             "input_image_sha256": pins["input_image_sha256"], "run_root": state["run_root"]}
    local = Path(state["evidence"]) / "media.json"
    local.write_text(json.dumps(media, indent=1, sort_keys=True) + "\n")
    sudo("install", "-m", "0644", "-o", "root", "-g", "root", local, state["media"])
    state["sealed"] = pins | {"guest_image": str(guest), "input_image": str(sealed / "input.raw")}
    save(state)
    print("Sealed guest", pins["guest_image_sha256"], "input", pins["input_image_sha256"], flush=True)


def service_checkout(state, destination=None):
    """Root-owned clean checkout of exactly the candidate (the launcher refuses anything else).

    Attempt 3: `cp --no-preserve=mode` created every file 0644, so git saw the 29 tracked executables as modified and
    the launcher refused the checkout (TargetRefused before any plan). The copy now keeps the mode bits (the clone was
    made under umask 077, so executables are 0700) and chmod u=rwX,go=rX turns them into 0755 and the rest into 0644.
    The result is checked as root, exactly as the launcher will check it, before the launcher is called."""
    destination = destination or state["checkout"]
    clone = Path(state["evidence"]) / "checkout-src"
    if clone.exists():
        shutil.rmtree(clone)          # a partial clone of an interrupted earlier call (user-owned evidence)
    run(["git", "clone", "--quiet", "--no-local", "--no-checkout", REPO, clone])
    run(["git", "-C", clone, "-c", "advice.detachedHead=false", "checkout", "--quiet", state["candidate"]])
    sudo("cp", "-r", "--no-preserve=ownership", clone, destination)
    shutil.rmtree(clone)
    sudo("chown", "-R", "root:root", destination)
    # Readable by the launch account, writable by nobody but root.
    sudo("chmod", "-R", "u=rwX,go=rX", destination)
    git = ["git", "--no-replace-objects", "--no-optional-locks", "-C", str(destination)]
    require(sudo_out(*git, "rev-parse", "HEAD").strip() == state["candidate"], "service checkout is not the candidate")
    dirty = sudo_out(*git, "status", "--porcelain", "--untracked-files=all").splitlines()
    require(not dirty, f"service checkout is not clean: {len(dirty)} paths differ")


TAG = re.compile(r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}")


def attempt_paths(tag):
    """Every path of one attempt, derived from its tag exactly as prepare() derives them."""
    require(isinstance(tag, str) and TAG.fullmatch(tag), "attempt tag is malformed")
    stage = STAGE_HOME / ("final02-" + tag)
    return {"evidence": str(EVIDENCE_HOME / ("final02-" + tag)), "stage": str(stage),
            "checkout": str(stage / "checkout"), "run_root": str(stage / "run"), "consumed": str(stage / "consumed"),
            "media": str(stage / "media.json")}


def expected_media(state):
    """The media record seal() writes, rebuilt from the pinned tools and the sealed state."""
    stage, sealed = Path(state["stage"]), state["sealed"]
    return {"qemu_binary": QEMU, "qemu_version": QEMU_VERSION, "qemu_img": QEMU_IMG, "bios": BIOS,
            "bios_sha256": sealed["bios_sha256"], "guest_image": str(stage / "sealed" / "guest.qcow2"),
            "guest_image_sha256": sealed["guest_image_sha256"], "input_image": str(stage / "sealed" / "input.raw"),
            "input_image_sha256": sealed["input_image_sha256"], "run_root": state["run_root"]}


def resume_plans(args):
    """Render the two approval digests from an already sealed attempt (state step `provisioned`) without repeating the
    copy, provisioning or sealing. Every path is derived from the attempt tag; the sealed media, the full media record,
    the candidate and the retained runtime are verified again; no grant exists yet, so the grant ledger must be empty.
    A new service checkout is built and verified beside the earlier one, which is then kept aside as evidence."""
    preflight()
    require(not out(["git", "-C", REPO, "status", "--porcelain", "--untracked-files=no"]), "checkout has changes")
    source, state = read_state(args.state)
    paths = attempt_paths(state.get("tag"))
    require(all(state.get(key) == value for key, value in paths.items()), "state paths differ from the attempt tag")
    require(source.resolve() == Path(paths["evidence"]) / "state.json",
            "state file is not inside its attempt's evidence directory")
    require(state.get("step") == "provisioned" and "plans" not in state and "sealed" in state,
            f"resume-plans needs a sealed attempt without plans (step {state.get('step')})")
    require(state["candidate"] == CANDIDATE, "the sealed attempt was built for another candidate")
    sealed, stage = state["sealed"], Path(paths["stage"])
    require(sealed["guest_image"] == str(stage / "sealed" / "guest.qcow2")
            and sealed["input_image"] == str(stage / "sealed" / "input.raw"), "sealed media paths differ")
    print("Host sudo authorization is required to verify the sealed media and rebuild the service checkout.",
          flush=True)
    run(["sudo", "-v"])
    no_qemu()
    standalone(sealed["guest_image"])
    require(sudo_sha(sealed["guest_image"]) == sealed["guest_image_sha256"], "sealed guest image differs")
    require(sudo_sha(sealed["input_image"]) == sealed["input_image_sha256"] == state["inputs"]["input_raw_sha256"],
            "sealed input image differs")
    require(sha(BIOS) == sealed["bios_sha256"], "firmware differs")
    require(sudo_sha(RUNTIME) == RUNTIME_SHA, "retained runtime changed")
    expected = expected_media(state)
    require(json.loads(sudo_out("cat", paths["media"])) == expected
            and json.loads((Path(paths["evidence"]) / "media.json").read_text()) == expected,
            "media record differs from the sealed state and pinned tools")
    for directory in (paths["run_root"], paths["consumed"]):
        require(not sudo_out("ls", "-A", directory).strip(), f"{directory} is not empty")
    fresh = paths["checkout"] + ".next"
    listing = sudo_out("ls", "-A", str(stage)).split()
    if "checkout.next" in listing:
        sudo("rm", "-rf", "--one-file-system", fresh)      # left by an interrupted earlier resume (our own copy)
    service_checkout(state, fresh)
    # Reconcile with an interrupted earlier resume: keep only recorded backups that exist. The backup path is
    # recorded (atomically) before the move, so an interruption never leaves a moved checkout unrecorded.
    state["refused_checkouts"] = [kept for kept in state.get("refused_checkouts", [])
                                  if Path(kept).parent == stage and Path(kept).name in listing]
    if "checkout" in listing:
        kept = f"{paths['checkout']}.refused-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}"
        require(Path(kept).name not in listing, "backup name already exists")
        state["refused_checkouts"].append(kept)
        save(state)
        sudo("mv", "-n", "-T", paths["checkout"], kept)
    else:
        require(state["refused_checkouts"], "service checkout missing without a recorded backup")
    sudo("mv", "-n", "-T", fresh, paths["checkout"])
    print("Service checkout rebuilt and verified clean at", state["candidate"], flush=True)
    run(["sudo", "-v"])
    state["plans"] = render_plans(state)
    state["step"] = "plans-rendered"
    save(state)
    packet(state)


def renew_clock(args):
    """A clock qualification whose exact grant was consumed without a receipt (a failed `execute`) can never run
    again under that grant, and the Adhika digest rendered beside it is unusable because its clock receipt can never
    exist. Without repeating installation, provisioning or sealing, this gives the next qualification a fresh, empty
    run root -- a new provisioning record, hence new exact digests -- after verifying that no guest or unit remains,
    that every earlier run root is empty, that the ledger holds exactly the consumed clock grants (no receipt, no
    Adhika grant), and that the sealed media, firmware, runtime and media record are unchanged. The service checkout
    is kept: every launcher call verifies it clean at the candidate. The failed run's evidence files are kept aside
    and the superseded digests stay recorded in the state."""
    preflight()
    require(not out(["git", "-C", REPO, "status", "--porcelain", "--untracked-files=no"]), "checkout has changes")
    source, state = read_state(args.state)
    paths = attempt_paths(state.get("tag"))
    require(all(state.get(key) == value for key, value in paths.items() if key != "run_root"),
            "state paths differ from the attempt tag")
    require(source.resolve() == Path(paths["evidence"]) / "state.json",
            "state file is not inside its attempt's evidence directory")
    require(state.get("candidate") == CANDIDATE, "the sealed attempt was built for another candidate")
    single = getattr(args, "single_vcpu", False) is True
    step = state.get("step")
    if step == "renewing":
        require(single == state.get("single_vcpu", False), "resume with the recorded CPU selection")
    renewals = state.setdefault("clock_renewals", [])
    stage = Path(paths["stage"])
    roots = [paths["run_root"]] + [entry["run_root"] for entry in renewals]
    require(step in ("plans-rendered", "renewing") and "clock" not in state and "sealed" in state,
            f"renew-clock needs a sealed attempt whose clock qualification failed (step {step})")
    if step == "plans-rendered":
        require(state["run_root"] == roots[-1] and "plans" in state, "run root differs from the renewal record")
        consumed = [entry["consumed_clock_digest"] for entry in renewals] + [state["plans"]["clock_digest"]]
    else:
        require(renewals and "plans" not in state and state["run_root"] in roots[-2:],
                "interrupted renewal record is inconsistent")
        consumed = [entry["consumed_clock_digest"] for entry in renewals]
    print("Host sudo authorization is required to read the grant ledger and verify the sealed media.", flush=True)
    run(["sudo", "-v"])
    no_qemu()
    units = out(["systemctl", "list-units", "--all", "--no-legend", "--plain", "dincharya-vm-final02-*"])
    require(not units, "a FINAL-02 transient unit is still present")
    sealed = state["sealed"]
    require(sealed["guest_image"] == str(stage / "sealed" / "guest.qcow2")
            and sealed["input_image"] == str(stage / "sealed" / "input.raw"), "sealed media paths differ")
    standalone(sealed["guest_image"])
    require(sudo_sha(sealed["guest_image"]) == sealed["guest_image_sha256"], "sealed guest image differs")
    require(sudo_sha(sealed["input_image"]) == sealed["input_image_sha256"] == state["inputs"]["input_raw_sha256"],
            "sealed input image differs")
    require(sha(BIOS) == sealed["bios_sha256"], "firmware differs")
    require(sudo_sha(RUNTIME) == RUNTIME_SHA, "retained runtime changed")
    # An interrupted renewal may already have written the record for its own new run root.
    allowed = [expected_media(dict(state, run_root=root))
               for root in ([state["run_root"]] + ([renewals[-1]["run_root"]] if step == "renewing" else []))]
    require(json.loads(sudo_out("cat", paths["media"])) in allowed
            and json.loads((Path(paths["evidence"]) / "media.json").read_text()) in allowed,
            "media record differs from the sealed state and pinned tools")
    ledger = sudo_names(paths["consumed"])
    diagnostics = state.get("diagnostics", [])
    probe = probe_digest(dict(state, run_root=str(stage / "run-2")))
    if not diagnostics and "before_probe" in state and probe + ".consumed" in ledger:
        # The probe was claimed, but its cleanup readback stopped before recording the spent marker. The marker proves
        # consumption only. This function repeats every check of that readback, so the exact marker is recorded here.
        diagnostics = state["diagnostics"] = [probe]
    if diagnostics:
        require(diagnostics == [probe], "unrecognized probe marker")
    require(ledger == sorted(digest + ".consumed" for digest in consumed + diagnostics),
            f"grant ledger is not exactly the consumed clock grants: {ledger}")
    listing = sudo_names(str(stage))
    for root in roots[:-1] if step == "renewing" else roots:
        require(not sudo_names(root), f"{root} is not empty")
    if step == "plans-rendered":
        fresh = str(stage / f"run-{len(renewals) + 2}")
        require(Path(fresh).name not in listing, "the next run root already exists")
        renewals.append({"consumed_clock_digest": state["plans"]["clock_digest"],
                         "superseded_adhika_digest": state["plans"]["adhika_digest"],
                         "previous_run_root": state["run_root"], "run_root": fresh, "ledger": ledger,
                         "renewed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
        state["single_vcpu"] = single
        del state["plans"]
        state["step"] = "renewing"
        save(state)
    entry = renewals[-1]
    kept = Path(paths["evidence"]) / f"renewal-{len(renewals)}"
    kept.mkdir(exist_ok=True)
    for name in ("vm-plans.json", "vm-plans.stderr.txt", "vm-clock.stderr.txt", "vm-clock.json", "APPROVAL-PACKET.txt"):
        if (Path(paths["evidence"]) / name).exists() and not (kept / name).exists():
            os.replace(Path(paths["evidence"]) / name, kept / name)
    sudo("install", "-d", "-m", "0700", "-o", ACCOUNT, "-g", ACCOUNT, entry["run_root"])
    require(not sudo_names(entry["run_root"]), f"{entry['run_root']} is not empty")
    state["run_root"] = entry["run_root"]
    media = expected_media(state)
    # Both records are replaced atomically (staged beside their destination), so a retry always reads a complete one.
    local = Path(paths["evidence"]) / "media.json"
    staged = local.with_name("media.json.partial")
    staged.write_text(json.dumps(media, indent=1, sort_keys=True) + "\n")
    os.replace(staged, local)
    sudo("install", "-m", "0644", "-o", "root", "-g", "root", local, paths["media"] + ".next")
    sudo("mv", "-f", "-T", paths["media"] + ".next", paths["media"])
    save(state)
    print("Fresh run root", entry["run_root"], "; consumed clock grants", len(consumed), flush=True)
    run(["sudo", "-v"])
    plans = render_plans(state)
    require(plans["clock_digest"] not in consumed
            and plans["adhika_digest"] not in [e["superseded_adhika_digest"] for e in renewals],
            "renewed plans repeat a consumed or superseded digest")
    state["plans"] = plans
    state["step"] = "plans-rendered"
    save(state)
    packet(state)


def render_plans(state):
    result = vm(state, "plans")
    clock, acceptance = result["clock"], result["acceptance"]
    require(acceptance["plan"]["status"] == "ready", "Adhika plan is blocked")
    return {"clock_digest": clock["approval_digest"], "adhika_digest": acceptance["approval_digest"]}


def packet(state):
    cpus = 1 if state.get("single_vcpu") else 2
    text = (f"FINAL-02 owner approval packet\n\ncandidate {state['candidate']}\n"
            f"virtual CPUs per boot: {cpus} (all five boots)\n"
            f"sealed guest image sha256 {state['sealed']['guest_image_sha256']}\n"
            f"sealed input image sha256 {state['sealed']['input_image_sha256']}\n"
            f"firmware sha256 {state['sealed']['bios_sha256']}\n\n"
            f"CLOCK_GRANT  {state['plans']['clock_digest']}  (one clock qualification: normal, 2030-07, 2031-08)\n"
            f"ADHIKA_GRANT {state['plans']['adhika_digest']}  (one positive Adhika acceptance: two boots)\n\n"
            + "".join(f"Supersedes CLOCK_GRANT {e['consumed_clock_digest']} (consumed, no receipt) and ADHIKA_GRANT "
                      f"{e['superseded_adhika_digest']} (never used; its clock receipt cannot exist)\n"
                      for e in state.get("clock_renewals", []))
            + ("\n" if state.get("clock_renewals") else "") +
            "After approval:\n  python3 -B scripts/vm-final02.py execute --clock-grant <CLOCK_GRANT> "
            "--adhika-grant <ADHIKA_GRANT>\n")
    (Path(state["evidence"]) / "APPROVAL-PACKET.txt").write_text(text)
    print("\n" + text)


def cleanup_readback(state):
    leftovers = sudo_out("find", state["run_root"], "-mindepth", "1", "-printf", "%P\\n")
    no_qemu()
    units = subprocess.run(["systemctl", "list-units", "--all", "--no-legend", "--plain", "dincharya-vm-final02-*"],
                           capture_output=True, text=True, check=True).stdout.strip()
    sealed_ok = (sudo_sha(state["sealed"]["guest_image"]) == state["sealed"]["guest_image_sha256"]
                 and sudo_sha(state["sealed"]["input_image"]) == state["sealed"]["input_image_sha256"])
    consumed = sorted(sudo_out("ls", state["consumed"]).split())
    result = {"run_root_empty": not leftovers, "qemu_processes": 0, "transient_units": units or None,
              "sealed_media_unchanged": sealed_ok, "runtime_unchanged": sudo_sha(RUNTIME) == RUNTIME_SHA,
              "consumed": consumed}
    require(result["run_root_empty"] and not units and sealed_ok and result["runtime_unchanged"], f"cleanup {result}")
    return result


def summarize_clock(records):
    keys = ("phase", "system_identifier", "spread_seconds", "elapsed_from_rtc_base", "clocksource",
            "host_drift_seconds", "host_separation_days", "watchdog_lines", "shutdown", "qualified")
    return [{k: row.get(k) for k in keys} for row in records]


def execute(args):
    preflight()
    state = load_state(args.state)
    require(state.get("step") in ("plans-rendered", "clock-passed"), f"unexpected step {state.get('step')}")
    require(args.clock_grant == state["plans"]["clock_digest"], "clock grant is not the rendered clock digest")
    require(args.adhika_grant == state["plans"]["adhika_digest"], "Adhika grant is not the rendered Adhika digest")
    run(["sudo", "-v"])
    no_qemu()
    if state["step"] == "plans-rendered":
        print("Clock qualification (3 serial boots) ...", flush=True)
        clock = vm(state, "clock", grant=args.clock_grant)
        state["clock"] = {"digest": clock["clock_digest"], "phases": summarize_clock(clock["records"])}
        state["step"] = "clock-passed"
        save(state)
        print("PASS clock qualification", flush=True)
    run(["sudo", "-v"])               # each launcher call can outlive the sudo timestamp
    plan = vm(state, "plan")
    require(plan["approval_digest"] == args.adhika_grant, "the Adhika plan changed after the clock receipt")
    print("Positive Adhika acceptance (2 serial boots) ...", flush=True)
    state["step"] = "adhika-started"
    save(state)
    report = vm(state, "run", grant=args.adhika_grant)
    state["adhika"] = {"digest": report["approval_digest"], "report": report["report"]}
    state["step"] = "adhika-passed"
    save(state)
    run(["sudo", "-v"])
    state["cleanup"] = cleanup_readback(state)
    state["step"] = "complete"
    save(state)
    print("PASS clock qualification, positive Adhika acceptance and cleanup. Evidence:", state["evidence"])


def probe_digest(state):
    # Same canonical JSON as the native isolated host.
    scope = {"profile": "FINAL-03-printk-diagnostic", "candidate": state["candidate"],
             "media": expected_media(state), "phase": "normal", "vcpu_order": [2, 1],
             "retries": 0, "clock_receipt": False}
    return hashlib.sha256(json.dumps(scope, sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()


def diagnose(args):
    source, state = read_state(args.state)
    paths = attempt_paths(state["tag"])
    require(source.resolve() == Path(paths["evidence"]) / "state.json" and
            all(state.get(k) == v for k, v in paths.items() if k != "run_root"), "unexpected probe paths")
    previous = state.get("clock_renewals", [])
    require(state["candidate"] == CANDIDATE and state["step"] == "plans-rendered" and len(previous) == 1
            and state["run_root"] == str(Path(paths["stage"]) / "run-2") and "clock" not in state
            and not state.get("single_vcpu"), "diagnosis requires the refused two-CPU renewal")
    digest = probe_digest(state)
    if not args.probe_grant:
        print("Normal only, 2 then 1 vCPU, no receipt. PROBE_GRANT", digest)
        return
    require(not out(["git", "-C", REPO, "status", "--porcelain", "--untracked-files=no"]), "checkout has changes")
    preflight()
    require(args.probe_grant == digest and not state.get("diagnostics"), "wrong or spent probe grant")
    run(["sudo", "-v"])
    grants = sorted([previous[0]["consumed_clock_digest"], state["plans"]["clock_digest"]])
    require(json.loads(sudo_out("cat", state["media"])) == expected_media(state), "diagnostic media differ")
    sealed = state["sealed"]
    require(sealed["guest_image"] == str(Path(paths["stage"]) / "sealed/guest.qcow2")
            and sealed["input_image"] == str(Path(paths["stage"]) / "sealed/input.raw")
            and sha(BIOS) == sealed["bios_sha256"], "probe seal paths or BIOS differ")
    before = cleanup_readback(state)
    require(sudo_names(state["consumed"]) == before["consumed"] == [x + ".consumed" for x in grants]
            and not sudo_names(paths["run_root"]), "check the two spent clocks and both run roots")
    state["before_probe"] = before
    save(state)
    try:
        result = vm(state, "diagnose", grant=digest)
        require(result.get("diagnostic_digest") == digest and result.get("acceptance") is False
                and [r["cpus"] for r in result["observations"]] == [2, 1], "diagnostic evidence differs")
        for row in result["observations"]:
            print(row["cpus"], "vCPUs:", row["checks"], row.get("reason", ""),
                  json.dumps(row["observation"]["kernel"]["timestamp_reversals"]))
    finally:
        run(["sudo", "-v"])
        after = cleanup_readback(state)
        if digest + ".consumed" in after["consumed"]:
            state["diagnostics"] = [digest]
        state["after_probe"] = after
        save(state)
        require(after["consumed"] == sorted(before["consumed"] + [digest + ".consumed"]),
                "probe ledger differs: inspect before proceeding")
        print("Probe cleanup and consumption verified.")


def status(args):
    print(json.dumps(load_state(args.state), indent=1, sort_keys=True))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="mode", required=True)
    sub.add_parser("prepare")
    resume = sub.add_parser("resume-plans", help="render the approval digests from a sealed attempt (step provisioned)")
    ex = sub.add_parser("execute")
    ex.add_argument("--clock-grant", required=True)
    ex.add_argument("--adhika-grant", required=True)
    renew = sub.add_parser("renew-clock", help="fresh run root and digests after a consumed, failed clock grant")
    renew.add_argument("--single-vcpu", action="store_true",
                       help="request one virtual CPU for all five boots in the new plan pair")
    diag = sub.add_parser("diagnose", help="normal-only clock comparison, no qualification receipt")
    diag.add_argument("--probe-grant", help="single-use digest, omit to preview offline")
    for p in (ex, resume, renew, diag, sub.add_parser("status")):
        p.add_argument("--state", type=Path, help="state.json (default: newest FINAL-02 evidence)")
    args = parser.parse_args(argv)
    try:
        {"prepare": prepare, "execute": execute, "status": status, "resume-plans": resume_plans,
         "renew-clock": renew_clock, "diagnose": diagnose}[args.mode](args)
    except (Stop, subprocess.SubprocessError, OSError, ValueError, KeyError) as error:
        print("STOP:", type(error).__name__, error, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("STOP: interrupted; inspect transient units and retained media before any new attempt", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
