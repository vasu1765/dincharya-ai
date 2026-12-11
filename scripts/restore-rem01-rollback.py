"""Run a separately authorized pre-0033 restore into one disposable cluster."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from dincharya.authority_journal import _open_file, canonical
from dincharya.cms_restore import decrypt
from dincharya.daily_checkpoint import _ciphertext, _stopped
from dincharya.operational_custody import private_bytes, private_root
from rem01_rollback_verify import DB, HEX, LABEL, PG, Scratch, require, unsigned_handoff

ROLES = (
    "personal_backup", "personal_cutover_executor", "personal_cutover_reviewer",
    "personal_executor", "personal_gateway", "personal_journal_attestor",
    "personal_journal_runtime", "personal_lunar_publisher", "personal_lunar_reviewer",
    "personal_observer", "personal_operator", "personal_worker",
)
FIELDS = {
    "scope", "revision", "host", "opens", "expires", "operator_root", "capture",
    "capture_sha256", "archive_root", "archive_sha256", "recipient_pem",
    "recipient_sha256", "recovery_key", "output",
}


def protected(path, limit):
    return private_bytes(private_root(path.parent), path.name, limit)


def remaining(plan):
    now = time.time()
    require(plan["opens"] <= now < plan["expires"], "outside exact restore window")
    _stopped(plan["operator_root"])
    return plan["expires"] - now


def command(*argv, stdin=None, data=None, timeout=120):
    if stdin is None and data is None:
        stdin = subprocess.DEVNULL
    return subprocess.run(
        argv, stdin=stdin, input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        check=True, timeout=timeout,
    ).stdout.strip()


def read_plan(path, pin, checkout):
    raw = protected(path, 8192)
    plan = json.loads(raw)
    require(
        HEX.fullmatch(pin) and sha256(raw).hexdigest() == pin and canonical(plan) == raw
        and set(plan) == FIELDS and plan["scope"] == "pre-0033 rollback restore only"
        and type(plan["opens"]) is int and type(plan["expires"]) is int
        and 0 < plan["expires"] - plan["opens"] <= 7200,
        "exact owner-approved restore-only plan",
    )
    revision = command("git", "-C", checkout, "rev-parse", "HEAD").decode()
    require(
        re.fullmatch("[0-9a-f]{40}", revision) and revision == plan["revision"]
        and not command("git", "-C", checkout, "--no-optional-locks", "status", "--porcelain"),
        "exact clean restore source",
    )
    remaining(plan)
    require(command("docker", "info", "--format", "{{.ID}}").decode() == plan["host"], "exact Acer daemon")
    require(command("findmnt", "-n", "-M", "/dev/shm", "-o", "FSTYPE") == b"tmpfs", "protected tmpfs")
    return plan


def exclusive(path, data):
    with path.open("xb") as output:
        output.write(data)


def isolated_restore(plan, capture, output, checkout, passphrase):
    def run(*argv, stdin=None, data=None):
        return command(*argv, stdin=stdin, data=data, timeout=min(remaining(plan), 120))

    source = private_root(plan["archive_root"])
    cert = Path(plan["recipient_pem"])
    key = Path(plan["recovery_key"])
    digest = plan["archive_sha256"]
    filename = _ciphertext(source, digest)
    require(capture["artifact"] == filename and capture["schema"] == 32, "exact pre-0033 archive")
    nonce = secrets.token_hex(12)
    container = None
    before = after = None
    with TemporaryDirectory(prefix="rem01-scratch-", dir="/dev/shm") as temp:
        tmp = Path(temp)
        sealed = tmp / filename
        fd = _open_file(source, filename, os.O_RDONLY)
        with os.fdopen(fd, "rb") as original, sealed.open("xb") as copy:
            shutil.copyfileobj(original, copy)
        _ciphertext(tmp, digest)
        pinned_cert = tmp / "recipient.pem"
        certificate = protected(cert, 8192)
        require(sha256(certificate).hexdigest() == plan["recipient_sha256"], "exact CMS recipient")
        exclusive(pinned_cert, certificate)
        dump = tmp / "dump"
        require(remaining(plan) > 120, "allow the bounded CMS decrypt within the approved window")
        with dump.open("xb") as sink:
            decrypt(sealed, pinned_cert, key, passphrase, sink)
        bootstrap = tmp / "bootstrap"
        exclusive(bootstrap, secrets.token_hex(32).encode())

        def sql(statement):
            return run(
                "docker", "exec", "-i", container, "psql", "-XqAt", "-v", "ON_ERROR_STOP=1",
                "-U", "postgres", "-d", DB, data=statement.encode(),
            )

        def verify(phase, *args):
            return json.loads(run(
                sys.executable, "-B", str(checkout / "scripts/rem01_rollback_verify.py"),
                phase, container, nonce, plan["operator_root"], plan["capture"],
                plan["capture_sha256"], plan["archive_root"], digest, *args,
            ))

        try:
            container = run(
                "docker", "run", "--pull", "never", "--network", "none", "--tmpfs",
                "/var/lib/postgresql/data", "--mount",
                f"type=bind,src={bootstrap},dst=/run/restore-bootstrap,readonly",
                "--label", f"{LABEL}={nonce}", "-d", "-e",
                "POSTGRES_PASSWORD_FILE=/run/restore-bootstrap", "-e", f"POSTGRES_DB={DB}", PG,
            ).decode()
            Scratch(container, nonce)
            for _ in range(40):
                try:
                    if run("docker", "exec", container, "cat", "/proc/1/comm") == b"postgres" and sql("SELECT 1;") == b"1":
                        break
                except subprocess.CalledProcessError:
                    pass
                time.sleep(0.3)
            else:
                raise RuntimeError("disposable PostgreSQL readiness")
            sql(" ".join(f'CREATE ROLE "{role}" NOLOGIN;' for role in ROLES))
            with dump.open("rb") as stream:
                run("docker", "exec", "-i", container, "pg_restore", "-e", "-1", "-U", "postgres", "-d", DB, stdin=stream)
            before = verify("before")
            exclusive(output / "before.json", canonical(before))
            Scratch(container, nonce)
            sql("SELECT beta.fence_restore();")
            after = verify("after", "--before", str(output / "before.json"))
            exclusive(output / "after.json", canonical(after))
        finally:
            # Cleanup is required even when STOP or the owner's window expires.
            found = command("docker", "ps", "-aq", "--no-trunc", "--filter", f"label={LABEL}={nonce}").decode().splitlines()
            require(len(found) <= 1, "one disposable restore container")
            for disposable in found:
                require(HEX.fullmatch(disposable) and (container is None or disposable == container),
                        "cleanup container identity")
                label = command("docker", "inspect", "-f", '{{ index .Config.Labels "' + LABEL + '" }}', disposable)
                require(label.decode() == nonce, "cleanup container label")
                command("docker", "rm", "-f", disposable)
            require(not command("docker", "ps", "-aq", "--filter", f"label={LABEL}={nonce}"), "scratch cleanup")
    remaining(plan)
    payload, receipt = unsigned_handoff(capture, before, after, plan["revision"])
    exclusive(output / "verified-recovery.json", receipt)
    exclusive(output / f"{digest}.json", payload)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("owner_approved_plan_sha256")
    args = parser.parse_args()
    os.umask(0o077)
    checkout = Path(__file__).resolve().parents[1]
    os.chdir(checkout)
    # The verifier imports only the pinned checkout and pinned interpreter dependencies.
    os.environ["PYTHONPATH"] = str(checkout)
    plan = read_plan(args.plan, args.owner_approved_plan_sha256, checkout)
    raw = protected(Path(plan["capture"]), 65536)
    require(sha256(raw).hexdigest() == plan["capture_sha256"], "exact captured rollback evidence")
    capture = json.loads(raw)
    require(canonical(capture) == raw, "canonical retained capture")
    output = Path(plan["output"])
    private_root(output.parent)
    require(not output.resolve().is_relative_to(checkout), "separate restore output directory")
    output.mkdir(mode=0o700)
    # The recovery custodian supplies one passphrase on stdin, never in argv or an environment variable.
    require(not sys.stdin.isatty(), "protected recovery input pipe")
    passphrase = sys.stdin.buffer.readline(4097).removesuffix(b"\n")
    require(passphrase and len(passphrase) <= 4096, "protected recovery input pipe")
    isolated_restore(plan, capture, output, checkout, passphrase)
    print("PASS pre-0033 isolated restore, read-only comparisons, fenced authority and scratch cleanup")


def interrupted(signum, _frame):
    # The guarded finally path still owns scratch cleanup.
    raise RuntimeError(f"restore interrupted by signal {signum}")


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGHUP, interrupted)
    signal.signal(signal.SIGINT, interrupted)
    try:
        main()
    except (ValueError, OSError, RuntimeError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        raise SystemExit(f"STOP: isolated rollback restore failed ({type(exc).__name__})") from None
