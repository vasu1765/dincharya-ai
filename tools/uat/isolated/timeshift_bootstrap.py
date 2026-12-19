"""BOOT-01A: guest lifecycle core. Not an executable entry point or execution grant.

The future reviewed guest service must establish the disposable VM boundary,
mount the immutable input, reserve a fresh cluster directory and socket, and
supply a trusted backend. No host operations are authorized by this module.
"""
from hashlib import sha256
from pathlib import Path
import time

from . import environment, target, timeshift


def run_lifecycle(backend, device, repo, *, clock=time.monotonic):
    """Run one journey using a guest-only backend; never retry.

    Backend contract (not yet installed): initialize returns control-file ID;
    start starts only the owned cluster; stop verifies owned cluster shutdown
    even after partial startup. sql returns stripped stdout, migrate consumes
    validated bytes on stdin. Each receives a finite timeout in seconds.
    The service must enforce an independent process-group deadline.
    """
    if not __debug__:
        raise target.TargetRefused("assertions required")
    deadline = clock() + timeshift.CHILD_SECONDS

    def budget(cap=120):
        remaining = deadline - clock() - 15
        target.refuse(remaining <= 0, "guest journey deadline exhausted")
        return min(cap, remaining)

    request = timeshift.read_launch_request(device)
    _, _, migrations = timeshift.guest_inputs(request, repo)
    target.refuse(len(migrations) != 56 or
                  len({row["path"] for row in migrations}) != 56,
                  "migration chain incomplete")
    # Retain exactly the validated bytes; never reopen SQL after checking it.
    inputs = []
    for row in migrations:
        path = Path(repo, row["path"])
        raw = path.read_bytes()
        target.refuse(sha256(raw).hexdigest() != row["sha256"],
                      "migration bytes differ")
        inputs.append(raw)

    sysid = backend.initialize(timeout=budget(60))
    target.refuse(not isinstance(sysid, str) or not target.SYSTEM_ID.fullmatch(sysid),
                  "invalid control-file identity")
    timeshift.record_cluster(device, request, sysid)
    try:
        backend.start(timeout=budget(60))
        backend.create_database(target.DB_NAME, timeout=budget(15))
        expected = f"{target.DB_NAME}|{sysid}|/var/run/postgresql|true|0|true|170011"
        target.refuse(backend.sql(environment.IDENTITY_SQL, timeout=budget(15)) != expected,
                      "fresh cluster identity differs")
        target.refuse(backend.sql(
            "SELECT current_setting('server_encoding')||'|'||current_setting('client_encoding')",
            timeout=budget(15)) != "UTF8|UTF8", "UTF8 required")
        for raw in inputs:
            backend.migrate(raw, timeout=budget())
        target.refuse(backend.sql(environment.rehearsal(repo)["router_sql"](),
                                  timeout=budget(15)) != "t",
                      "router function check failed")
        # Backend must invoke the existing child in an assertions-enabled
        # process and enforce this timeout; report is returned, not fabricated.
        report = backend.child(device, sysid, repo=repo, timeout=budget(300))
        timeshift.validate_report(report, request, sysid)
    finally:
        # No success on a failed or unverified shutdown.
        backend.stop(timeout=15)
    target.refuse(clock() > deadline, "guest journey exceeded deadline")
    return report
