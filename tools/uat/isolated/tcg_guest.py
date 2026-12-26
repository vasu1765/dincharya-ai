"""Guest side of scripts/adhika-future-date.py. Runs as root in a disposable emulated guest without a network.

It drives the reviewed bootstrap steps (GuestBackend) with their existing guest deadlines and prints one JSON line.
"""
import json
import os
from pathlib import Path
import sys
import traceback

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    __package__ = "tools.uat.isolated"

from . import clock_qualification as clocks, target, timeshift as ts, vm_bootstrap as vb

MARK = "ADHIKA-GUEST "


def frame(request):
    vb.EVIDENCE.write_bytes(bytes(ts.EVIDENCE_BYTES))
    with vb.EVIDENCE.open("r+b") as handle:
        ts._write_frame(handle, 0, ts.CONTROL_BYTES, request)
    return ts.read_launch_request(vb.EVIDENCE)


def run(values):
    vb.require("QEMU" in Path("/sys/class/dmi/id/sys_vendor").read_text(), "QEMU guest required")
    vb.require({x.name for x in Path("/sys/class/net").iterdir()} == {"lo"}, "unexpected guest network interface")
    target.check_environment(os.environ)
    common = {"phase": values["phase"], "nonce": values["nonce"], "host_epoch": float(values["epoch"]), "binding": values["binding"]}
    clock_request = dict(common, operation=ts.CLOCK_OPERATION)
    if values["phase"] == "normal":
        request, migrations = frame(clock_request), None
    else:
        chain = ts._migration_chain(vb.INPUT)
        request = frame(dict(common, fixture_index_sha256=ts._fixture_index(vb.INPUT)[0],
                             case_manifest_sha256=ts._case_manifest(vb.INPUT), migration_chain_sha256=ts.plan_digest(chain)))
        _, _, migrations = ts.guest_inputs(request, vb.INPUT)
        vb.require(len(migrations) == 56, "migration count differs")
    backend = vb.GuestBackend()
    backend.begin(vb.JOURNEY_SECONDS - vb.STOP_SECONDS - 5)
    sysid = backend.init()
    backend.record_cluster(request, sysid)
    result = {"system_identifier": sysid, "request": request, "clock_request": clock_request, "report": None}
    try:
        backend.start()
        value = backend.clock_sample(sysid)
        if migrations is not None:
            backend.database(sysid)
            backend.migrate(migrations)
            try:
                result["report"] = backend.child(request, sysid)
            except Exception:       # keep the failing case's diagnostic; the host refuses the run
                with vb.STAGED.open("rb") as staged:
                    result["refused"] = ts._read_frame(staged, ts.REPORT_OFFSET, ts.REPORT_BYTES)
    finally:
        backend.stop()
    # Read last, so the judged kernel log covers the whole run.
    result["clock_report"] = clocks.guest_report(clock_request, sysid, value, clocks.collect_kernel_log(clock_request))
    return result


if __name__ == "__main__":
    try:
        if not __debug__:
            raise RuntimeError("assertions required")
        output = run(dict(item.split("=", 1) for item in sys.argv[1:]))
    except Exception:
        output = {"error": traceback.format_exc()[-1500:]}
    print("\n" + MARK + json.dumps(output, sort_keys=True), flush=True)
