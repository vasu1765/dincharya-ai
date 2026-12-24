"""Attended owner launcher for the sealed future-date VM, under the existing host service boundary."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from . import clock_qualification as clocks, environment, target, timeshift as ts
from .__main__ import _clean_checkout, consumed_dir


def candidate_checkout(candidate):
    """Explicitly trust only this protected service checkout (owned by root, run as the VM account)."""
    ts.protected_artifact(ts.REPO)
    runner = environment.SubprocessRunner()

    def git(argv, *, timeout):
        return runner(["git", "-c", "safe.directory=" + str(ts.REPO), *argv[1:]], timeout=timeout)

    _clean_checkout(ts.REPO, candidate, git)


def clock_plan(candidate, provisioning):
    return {"candidate": candidate, "profile": "clock-qualification",
            "provisioning": vars(provisioning), "boots": ["normal", *clocks.PHASE_RTC],
            "shifted_rtc": clocks.PHASE_RTC, "retries": 0}


def claim(digest, directory):
    """Consume one exact authorization, including an interrupted or unsuccessful attempt."""
    target.refuse(os.environ.get(environment.ALLOW_ENV) != environment.ALLOW_VALUE
                  or os.environ.get(environment.GATE_ENV) != digest, "exact disposable VM grant required")
    marker = directory / (digest + ".consumed")
    with marker.open('x') as output:
        output.write(digest + '\n')


def qualify(p):
    return clocks.run(qemu=p.qemu_binary, qemu_img=p.qemu_img, bios=p.bios, bios_sha256=p.bios_sha256,
                      image=p.guest_image, image_sha256=p.guest_image_sha256,
                      input_image=p.input_image, input_sha256=p.input_image_sha256,
                      run_root=p.run_root, include_normal=True)


def require_clocks(records, probed):
    clocks.qualification_verdict(records, include_normal=True)
    p = probed.requested
    pins = {"qemu": probed.qemu_sha256, "qemu_img": probed.qemu_img_sha256,
            "bios": p.bios_sha256, "image": p.guest_image_sha256, "input": p.input_image_sha256}
    target.refuse(any(row["artifacts"] != pins for row in records), "clock media differ")


def invoke(mode, candidate, p):
    target.refuse(not environment.COMMIT.fullmatch(candidate), "full candidate commit required")
    candidate_checkout(candidate)
    ts._check_host_boundary()
    target.refuse(not all(isinstance(value, str) and value for value in vars(p).values()),
                  "complete provisioning fields required")
    plan = clock_plan(candidate, p)
    clock_digest = ts.plan_digest(plan)
    if mode == "clock-plan":
        return {"plan": plan, "approval_digest": clock_digest}
    if mode == "plans":
        # Probe once for a consolidated request. Actual acceptance still requires the clock receipt.
        acceptance, digest = ts.render_plan(candidate, ts.probe(p))
        return {"clock": {"plan": plan, "approval_digest": clock_digest},
                "acceptance": {"plan": acceptance, "approval_digest": digest}}
    ledger = consumed_dir()
    receipt = ledger / (clock_digest + ".clocks.json")
    if mode == "clock":
        claim(clock_digest, ledger)
        probed = ts.probe(p)
        records = qualify(p)
        require_clocks(records, probed)
        target.refuse(any(Path(p.run_root).iterdir()), "qualification retained media")
        with receipt.open('x') as output:
            json.dump(records, output, sort_keys=True)
        return {"clock_digest": clock_digest, "records": records}
    records = json.loads(receipt.read_text())
    probed = ts.probe(p)
    require_clocks(records, probed)
    plan, digest = ts.render_plan(candidate, probed)
    if mode == "plan":
        return {"plan": plan, "approval_digest": digest}
    target.refuse(mode != "run", "unknown VM operation")
    target.refuse(plan["status"] != "ready", "blocked Adhika plan")
    claim(digest, ledger)
    report = ts.run_guests(plan, digest, p)
    target.refuse(any(Path(p.run_root).iterdir()), "acceptance retained media")
    return {"approval_digest": digest, "candidate": candidate, "report": report}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('plans', 'clock-plan', 'clock', 'plan', 'run'))
    parser.add_argument('--candidate', required=True)
    parser.add_argument('--media', required=True, type=Path, help='Provisioning JSON')
    args = parser.parse_args(argv)
    try:
        media = json.loads(args.media.read_text())
        print(json.dumps(invoke(args.mode, args.candidate, ts.Provisioning(**media)), sort_keys=True))
    except (OSError, ValueError, TypeError, target.TargetRefused, clocks.Unqualified, subprocess.SubprocessError) as error:
        print('VM qualification blocked: ' + type(error).__name__, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
