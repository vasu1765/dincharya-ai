"""Capture the parked schema-0032 database and rehearse the M2 release migrations on a disposable restore of it.

``capture``: with STOP present, fingerprints every beta table of the parked personal database in a read-only
REPEATABLE READ transaction as ``personal_backup``, seals a fresh archive with the existing ``daily-backup.sh --spool``,
fingerprints again and requires both to match. It writes ``<archive>.capture.json`` binding the archive digest to the
live inventory. It changes nothing in the database.

``rehearse``: restores the owner-approved archive into a networkless tmpfs PG17 scratch with NOLOGIN roles (the same
isolation as the pre-0033 restore runner), requires the restored inventory to equal the capture, and applies the exact
pinned bytes of 0033, e0034_00..09 and e0035_00..09 to that unfenced state, exactly as production will. It requires
every pre-existing row to be unchanged, the added columns to default, every constraint to validate and the conflict
router to attach for the gateway. It never connects to the personal database, never reads a signing key and emits no
signing payload.
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import shutil
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from dincharya.authority_journal import JournalError, _open_file, canonical
from dincharya.cms_restore import decrypt
from dincharya.daily_checkpoint import _ciphertext, _stopped
from dincharya.operational_custody import private_root
from rem01_rollback_verify import DB, HEX, LABEL, PG, Scratch, require

_RESTORE = runpy.run_path(str(Path(__file__).with_name("restore-rem01-rollback.py")))
ROLES, command, protected, remaining, exclusive = (
    _RESTORE[name] for name in ("ROLES", "command", "protected", "remaining", "exclusive"))
SCOPE = "schema-0032 migration rehearsal"
FIELDS = {
    "scope", "revision", "host", "opens", "expires", "operator_root", "archive_root", "archive_sha256",
    "capture_sha256", "recipient_pem", "recipient_sha256", "recovery_key", "recovery_key_sha256", "output",
}
IDENTIFIER = re.compile(r"[a-z_][a-z0-9_]*")
PINS = "database/experimental/stage1/archive_lifecycle/MIGRATION_PINS.txt"
UNIFIED = "database/experimental/unified"
STAGING = Path("/dev/shm")  # daily-backup.sh stages its plaintext dump here
PERSONAL_DB = ("sha256:ff87138949ad9a46f32ff23bd6852b52ce024a13dffe9b4087be98292cdd3b4f", "dincharya-personal", "db")
# LiveReview.configure_conflict_router attaches when these exist for the gateway connection (asserted equal offline).
ROUTER_FUNCTIONS = (
    "beta.occurrence_offer_lookup(bigint,bigint,uuid,uuid)",
    "beta.occurrence_notice_origin(bigint,bigint,uuid)",
    "beta.ui_paused_conflict_rules(bigint,bigint,integer)",
    "beta.series_override_revision(bigint,bigint,uuid)",
    "beta.initial_lunar_plan(beta.proposal)",
)
# The gateway calls the first four; initial_lunar_plan is an internal helper (public access revoked in e0035_08).
GATEWAY_ENTRY_POINTS = ROUTER_FUNCTIONS[:4]
SETTINGS = ("SET TIME ZONE 'UTC'; SET DateStyle TO 'ISO, YMD'; SET IntervalStyle TO 'postgres';"
            " SET extra_float_digits TO 3; SET bytea_output TO 'hex';\n")
SCHEMA_0032 = (
    "SELECT current_setting('server_version_num')::int/10000=17"
    " AND to_regclass('beta.journal_grant_abort') IS NOT NULL"
    " AND to_regprocedure('beta.ui_decision_reminders(bigint,bigint,uuid)') IS NULL"
    " AND to_regclass('beta.override_offer') IS NULL;"
)
NOLOGIN = "SELECT NOT EXISTS (SELECT FROM pg_roles WHERE left(rolname,9)='personal_' AND rolcanlogin);"
COLUMNS = (
    "SELECT c.table_name||' '||string_agg(c.column_name,' ' ORDER BY c.ordinal_position)"
    " FROM information_schema.columns c JOIN information_schema.tables t USING (table_schema,table_name)"
    " WHERE c.table_schema='beta' AND t.table_type='BASE TABLE' GROUP BY c.table_name;"
)
SEQUENCES = (
    "SELECT sequencename||'|'||CASE WHEN has_sequence_privilege(format('%I.%I',schemaname,sequencename),'SELECT')"
    " THEN coalesce(last_value::text,'not called') ELSE 'denied' END FROM pg_sequences WHERE schemaname='beta';"
)
DEFAULTS = "SELECT count(*) FILTER (WHERE generation<>1 OR override_offer IS NOT NULL) FROM beta.occurrence;"
UNVALIDATED = "SELECT count(*) FROM pg_constraint WHERE connamespace='beta'::regnamespace AND NOT convalidated;"


def release_chain(checkout):
    """0033, then e0034_00..09, then e0035_00..09: the exact pinned bytes, read and checked once."""
    ordered = []
    for line in (checkout / PINS).read_text().splitlines():
        if line.strip() and not line.startswith("#"):
            _, kind, digest, name = line.split("\t")
            if kind == "personal" and name.startswith("0033_"):
                ordered.append((checkout / "database/personal" / name, digest))
            elif kind == "experimental":
                ordered.append((checkout / "database/experimental/stage1/migration" / name, digest))
    for line in (checkout / UNIFIED / "MANIFEST.sha256").read_text().splitlines():
        digest, name = line.split("  ", 1)
        ordered.append((checkout / UNIFIED / name, digest))
    expected = ["0033_"] + [f"e0034_{n:02d}" for n in range(10)] + [f"e0035_{n:02d}" for n in range(10)]
    require([path.name[:len(prefix)] for (path, _), prefix in zip(ordered, expected)] == expected
            and len(ordered) == 21, "release chain is 0033, e0034_00..09, e0035_00..09")
    chain = []
    for path, digest in ordered:
        data = path.read_bytes()
        require(HEX.fullmatch(digest) and sha256(data).hexdigest() == digest, "pinned release migration")
        chain.append((path.name, digest, data))
    return chain


def fingerprint_sql(columns):
    """Per table: row count and an order-independent digest over the given (pre-migration) columns only."""
    require(columns, "beta table inventory")
    parts = []
    for table in sorted(columns):
        names = columns[table]
        require(IDENTIFIER.fullmatch(table) and names and all(IDENTIFIER.fullmatch(c) for c in names),
                "table and column identifiers")
        row = ",".join(f'"{c}"' for c in names)
        parts.append(f"SELECT '{table}',count(*),encode(sha256(convert_to(coalesce(string_agg(r,E'\\n' ORDER BY r COLLATE \"C\"),''),"
                     f"'UTF8')),'hex') FROM (SELECT ROW({row})::text AS r FROM beta.\"{table}\") s")
    return "\nUNION ALL\n".join(parts) + ";"


def router_sql():
    exists = " AND ".join(f"to_regprocedure('{f}') IS NOT NULL" for f in ROUTER_FUNCTIONS)
    execute = " AND ".join(f"has_function_privilege('{f}','EXECUTE')" for f in GATEWAY_ENTRY_POINTS)
    return f"SET SESSION AUTHORIZATION personal_gateway; SELECT {exists} AND {execute};"


def parse_columns(raw):
    return {name: cols for name, *cols in (line.split() for line in raw.splitlines() if line.strip())}


def parse_fingerprints(raw):
    rows = (line.split("|") for line in raw.splitlines() if line)
    return {name: [int(count), value] for name, count, value in rows}


def inventory(sql):
    """Columns, row fingerprints and sequence positions through one ``sql(statement) -> str`` reader."""
    columns = parse_columns(sql(COLUMNS))
    require(len(columns) > 50, "beta table inventory")
    sequences = dict(line.split("|", 1) for line in sql(SEQUENCES).splitlines() if line)
    require(sequences and "denied" not in sequences.values(), "readable beta sequence positions")
    return columns, parse_fingerprints(sql(SETTINGS + fingerprint_sql(columns))), sequences


def backup(checkout, container, spool, certificate, certificate_sha256):
    """Run the existing daily-backup.sh; on timeout stop its whole process group and remove its plaintext staging."""
    staged = set(STAGING.glob("dincharya-daily.*"))
    process = subprocess.Popen(
        ["bash", str(checkout / "scripts/daily-backup.sh"), "--spool", container, str(spool), str(certificate),
         certificate_sha256], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        start_new_session=True)
    try:
        out, _ = process.communicate(timeout=600)
        if process.returncode:
            raise subprocess.CalledProcessError(process.returncode, "daily-backup.sh")
        return out
    finally:
        if process.poll() is None:
            for sig, grace in ((signal.SIGTERM, 10), (signal.SIGKILL, 30)):
                try:
                    os.killpg(process.pid, sig)
                    process.wait(timeout=grace)
                    break
                except (ProcessLookupError, subprocess.TimeoutExpired):
                    pass
        for leftover in set(STAGING.glob("dincharya-daily.*")) - staged:
            if leftover.is_dir() and not leftover.is_symlink() and leftover.stat().st_uid == os.getuid():
                shutil.rmtree(leftover, ignore_errors=True)


# ---------------------------------------------------------------- capture of the parked personal database

def capture(container, spool, certificate, certificate_sha256, operator_root, checkout):
    require(HEX.fullmatch(container) and HEX.fullmatch(certificate_sha256), "capture identities")
    _stopped(private_root(operator_root))
    revision = command("git", "-C", checkout, "rev-parse", "HEAD").decode()
    require(not command("git", "-C", checkout, "--no-optional-locks", "status", "--porcelain"), "exact clean source")
    labels = '{{.Image}} {{index .Config.Labels "com.docker.compose.project"}} {{index .Config.Labels "com.docker.compose.service"}}'
    require(tuple(command("docker", "inspect", "-f", labels, container).decode().split()) == PERSONAL_DB,
            "pinned parked personal database container")
    services = command("docker", "ps", "--format", '{{ index .Labels "com.docker.compose.service" }}',
                       "--filter", "label=com.docker.compose.project=dincharya-personal").decode().split()
    require(set(services) <= {"db", "relay"}, "parked: no application container is running")

    def live(statement):
        # Read-only snapshot as the backup role; nothing is committed.
        return command("docker", "exec", "-i", container, "psql", "-XqAt", "-v", "ON_ERROR_STOP=1",
                       "-U", "personal_backup", "-d", DB,
                       data=("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;\n" + statement
                             + "\nROLLBACK;\n").encode(), timeout=120).decode()

    require(live(SCHEMA_0032) == "t", "parked database is PG17 schema 0032")
    columns, before, sequences = inventory(live)
    sealed = backup(checkout, container, spool, certificate, certificate_sha256)
    digest = json.loads(sealed.decode().strip().splitlines()[-1])["ciphertext_sha256"]
    _ciphertext(private_root(spool), digest)
    require(inventory(live) == (columns, before, sequences), "parked database changed during the archive")
    _stopped(private_root(operator_root))
    record = canonical(dict(scope="parked schema-0032 capture", revision=revision, container=container,
                            archive_sha256=digest, captured_ns=time.time_ns(), columns=columns, fingerprints=before,
                            sequences=sequences))
    exclusive(Path(spool) / f"{digest}.capture.json", record)
    return digest, sha256(record).hexdigest(), sum(count for count, _ in before.values())


# ---------------------------------------------------------------- rehearsal on a disposable restore

def read_plan(path, pin, checkout):
    raw = protected(path, 8192)
    plan = json.loads(raw)
    require(
        HEX.fullmatch(pin) and sha256(raw).hexdigest() == pin and canonical(plan) == raw
        and set(plan) == FIELDS and plan["scope"] == SCOPE
        and type(plan["opens"]) is int and type(plan["expires"]) is int
        and 0 < plan["expires"] - plan["opens"] <= 7200,
        "exact owner-approved rehearsal plan",
    )
    revision = command("git", "-C", checkout, "rev-parse", "HEAD").decode()
    require(
        re.fullmatch("[0-9a-f]{40}", revision) and revision == plan["revision"]
        and not command("git", "-C", checkout, "--no-optional-locks", "status", "--porcelain"),
        "exact clean rehearsal source",
    )
    remaining(plan)
    require(command("docker", "info", "--format", "{{.ID}}").decode() == plan["host"], "exact Acer daemon")
    require(command("findmnt", "-n", "-M", "/dev/shm", "-o", "FSTYPE") == b"tmpfs", "protected tmpfs")
    return plan


def read_capture(plan):
    source = private_root(plan["archive_root"])
    raw = protected(Path(source) / f"{plan['archive_sha256']}.capture.json", 1 << 20)
    record = json.loads(raw)
    require(sha256(raw).hexdigest() == plan["capture_sha256"] and canonical(record) == raw
            and record["scope"] == "parked schema-0032 capture" and record["archive_sha256"] == plan["archive_sha256"],
            "exact capture of the approved archive")
    return record


def remove_scratch(nonce, name, container):
    """Remove only the labelled scratch; retry until it is confirmed absent or report its exact identity."""
    residual = [container or "unknown"]
    for attempt in range(6):
        try:
            found = set(command("docker", "ps", "-aq", "--no-trunc", "--filter", f"label={LABEL}={nonce}").decode().split())
            found |= set(command("docker", "ps", "-aq", "--no-trunc", "--filter", f"name=^/{name}$").decode().split())
        except subprocess.SubprocessError:
            time.sleep(1)
            continue
        if not found:
            if attempt:
                return
            time.sleep(1)  # a timed-out creation may still be completing on the daemon
            continue
        residual = sorted(found)
        for disposable in residual:
            try:
                require(HEX.fullmatch(disposable) and (container is None or disposable == container),
                        "cleanup container identity")
                label = command("docker", "inspect", "-f", '{{ index .Config.Labels "' + LABEL + '" }}', disposable)
                require(label.decode() == nonce, "cleanup container label")
                command("docker", "rm", "-f", disposable)
            except (subprocess.SubprocessError, ValueError):
                pass
        time.sleep(1)
    raise RuntimeError(f"scratch cleanup incomplete: {name} " + " ".join(residual))


def rehearse(plan, chain, output, passphrase):
    def run(*argv, stdin=None, data=None):
        return command(*argv, stdin=stdin, data=data, timeout=min(remaining(plan), 120))

    source = private_root(plan["archive_root"])
    digest = plan["archive_sha256"]
    filename = _ciphertext(source, digest)
    captured = read_capture(plan)
    nonce = secrets.token_hex(12)
    name = f"m2-rehearsal-{nonce}"
    container = None
    result = None
    with TemporaryDirectory(prefix="m2-rehearsal-", dir="/dev/shm") as temp:
        tmp = Path(temp)
        sealed = tmp / filename
        fd = _open_file(source, filename, os.O_RDONLY)
        with os.fdopen(fd, "rb") as original, sealed.open("xb") as copy:
            shutil.copyfileobj(original, copy)
        _ciphertext(tmp, digest)
        pinned_cert, pinned_key = tmp / "recipient.pem", tmp / "recovery.pem"
        certificate = protected(Path(plan["recipient_pem"]), 8192)
        require(sha256(certificate).hexdigest() == plan["recipient_sha256"], "exact CMS recipient")
        exclusive(pinned_cert, certificate)
        key = protected(Path(plan["recovery_key"]), 16384)
        require(sha256(key).hexdigest() == plan["recovery_key_sha256"], "exact approved recovery key")
        exclusive(pinned_key, key)
        del key
        dump = tmp / "dump"
        require(remaining(plan) > 120, "allow the bounded CMS decrypt within the approved window")
        with dump.open("xb") as sink:
            decrypt(sealed, pinned_cert, pinned_key, passphrase, sink)
        pinned_key.unlink()
        bootstrap = tmp / "bootstrap"
        exclusive(bootstrap, secrets.token_hex(32).encode())

        def sql(statement):
            return run("docker", "exec", "-i", container, "psql", "-XqAt", "-v", "ON_ERROR_STOP=1",
                       "-U", "postgres", "-d", DB, data=statement.encode()).decode()

        try:
            container = run(
                "docker", "run", "--name", name, "--pull", "never", "--network", "none", "--tmpfs",
                "/var/lib/postgresql/data", "--mount",
                f"type=bind,src={bootstrap},dst=/run/restore-bootstrap,readonly",
                "--label", f"{LABEL}={nonce}", "-d", "-e",
                "POSTGRES_PASSWORD_FILE=/run/restore-bootstrap", "-e", f"POSTGRES_DB={DB}", PG,
            ).decode()
            Scratch(container, nonce)
            for _ in range(40):
                try:
                    if run("docker", "exec", container, "cat", "/proc/1/comm") == b"postgres" and sql("SELECT 1;") == "1":
                        break
                except subprocess.CalledProcessError:
                    pass
                time.sleep(0.3)
            else:
                raise RuntimeError("disposable PostgreSQL readiness")
            sql(" ".join(f'CREATE ROLE "{role}" NOLOGIN;' for role in ROLES))
            with dump.open("rb") as stream:
                run("docker", "exec", "-i", container, "pg_restore", "-e", "-1", "-U", "postgres", "-d", DB, stdin=stream)
            require(sql(SCHEMA_0032) == "t" and sql(NOLOGIN) == "t",
                    "restored archive is PG17 schema 0032 with NOLOGIN roles")
            # No fence: production migrates the parked, unfenced state, so the rehearsal does too. The scratch stays
            # networkless with NOLOGIN roles and is destroyed afterwards.
            columns, before, sequences = inventory(sql)
            require((columns, before, sequences) == (captured["columns"], captured["fingerprints"], captured["sequences"]),
                    "restored archive equals the captured parked database")
            applied = []
            for filename_, pin, data in chain:
                Scratch(container, nonce)
                try:
                    run("docker", "exec", "-i", container, "psql", "-XqAt", "-v", "ON_ERROR_STOP=1",
                        "-U", "postgres", "-d", DB, data=data)
                except subprocess.CalledProcessError:
                    raise RuntimeError(f"release migration {filename_} failed") from None
                applied.append([filename_, sha256(data).hexdigest()])
            after = parse_fingerprints(sql(SETTINGS + fingerprint_sql(columns)))
            changed = sorted(table for table in before if after.get(table) != before[table])
            result = dict(
                scope=SCOPE, revision=plan["revision"], archive_sha256=digest, capture_sha256=plan["capture_sha256"],
                tables=len(before), rows=sum(count for count, _ in before.values()), applied=applied,
                changed_tables=changed, defaults_violations=int(sql(DEFAULTS)),
                unvalidated_constraints=int(sql(UNVALIDATED)), router_attaches=sql(router_sql()) == "t",
                fingerprints_after=after,
            )
        finally:
            # Cleanup is required even when STOP or the owner's window expires.
            remove_scratch(nonce, name, container)
    remaining(plan)
    exclusive(output / "rehearsal.json", canonical(result))
    require(
        not result["changed_tables"] and result["defaults_violations"] == 0
        and result["unvalidated_constraints"] == 0 and result["router_attaches"],
        "release migrations preserved every row, defaulted, validated and attach the conflict router",
    )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    cap = sub.add_parser("capture")
    for name in ("container", "spool", "certificate", "certificate_sha256", "operator_root"):
        cap.add_argument(name)
    reh = sub.add_parser("rehearse")
    reh.add_argument("plan", type=Path)
    reh.add_argument("owner_approved_plan_sha256")
    args = parser.parse_args()
    os.umask(0o077)
    checkout = Path(__file__).resolve().parents[1]
    os.chdir(checkout)
    if args.action == "capture":
        digest, record, rows = capture(args.container, Path(args.spool), Path(args.certificate),
                                       args.certificate_sha256, Path(args.operator_root), checkout)
        print(json.dumps({"archive_sha256": digest, "capture_sha256": record, "rows": rows}))
        return
    plan = read_plan(args.plan, args.owner_approved_plan_sha256, checkout)
    chain = release_chain(checkout)
    output = Path(plan["output"])
    private_root(output.parent)
    require(not output.resolve().is_relative_to(checkout), "separate rehearsal output directory")
    output.mkdir(mode=0o700)
    # The recovery custodian supplies one passphrase on stdin, never in argv or an environment variable.
    require(not sys.stdin.isatty(), "protected recovery input pipe")
    passphrase = sys.stdin.buffer.readline(4097).removesuffix(b"\n")
    require(passphrase and len(passphrase) <= 4096, "protected recovery input pipe")
    result = rehearse(plan, chain, output, passphrase)
    print(f"PASS schema-0032 rehearsal: restored archive equals the capture; {result['tables']} tables and "
          f"{result['rows']} rows unchanged across {len(result['applied'])} release migrations; conflict router "
          "attaches; scratch removed")


def interrupted(signum, _frame):
    # The guarded finally path still owns scratch cleanup.
    raise RuntimeError(f"interrupted by signal {signum}")


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGHUP, interrupted)
    signal.signal(signal.SIGINT, interrupted)
    try:
        main()
    except (ValueError, OSError, RuntimeError, KeyError, TypeError, JournalError, subprocess.SubprocessError) as exc:
        raise SystemExit(f"STOP: schema-0032 capture or rehearsal failed ({type(exc).__name__}: {exc})") from None
