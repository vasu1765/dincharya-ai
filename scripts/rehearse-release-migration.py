"""Rehearse the M2 release migrations on one fenced, disposable restore of a schema-0032 archive.

Restores the owner-approved encrypted archive into a networkless tmpfs PG17 scratch with NOLOGIN roles (the same
isolation as the pre-0033 restore runner), fences its authority, fingerprints every beta table, applies the pinned
0033, e0034_00..09 and e0035_00..09 files in order, and requires every pre-existing row to be unchanged, the added
columns to default, every constraint to validate and the conflict router's interface to be present for the gateway.
It never connects to the personal database, never reads a signing key and emits no signing payload.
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
from dincharya.daily_checkpoint import _ciphertext
from dincharya.operational_custody import private_root
from rem01_rollback_verify import DB, HEX, LABEL, PG, Scratch, require

_RESTORE = runpy.run_path(str(Path(__file__).with_name("restore-rem01-rollback.py")))
ROLES, command, protected, remaining, exclusive = (
    _RESTORE[name] for name in ("ROLES", "command", "protected", "remaining", "exclusive"))
SCOPE = "schema-0032 migration rehearsal"
FIELDS = {
    "scope", "revision", "host", "opens", "expires", "operator_root", "archive_root", "archive_sha256",
    "recipient_pem", "recipient_sha256", "recovery_key", "output",
}
IDENTIFIER = re.compile(r"[a-z_][a-z0-9_]*")
PINS = "database/experimental/stage1/archive_lifecycle/MIGRATION_PINS.txt"
UNIFIED = "database/experimental/unified"
# The exact attachment predicate of LiveReview.configure_conflict_router (asserted equal in the offline tests).
ROUTER_FUNCTIONS = (
    "beta.occurrence_offer_lookup(bigint,bigint,uuid,uuid)",
    "beta.occurrence_notice_origin(bigint,bigint,uuid)",
    "beta.ui_paused_conflict_rules(bigint,bigint,integer)",
    "beta.series_override_revision(bigint,bigint,uuid)",
    "beta.initial_lunar_plan(beta.proposal)",
)
SCHEMA_0032 = (
    "SELECT current_setting('server_version_num')::int/10000=17"
    " AND to_regclass('beta.journal_grant_abort') IS NOT NULL"
    " AND to_regprocedure('beta.ui_decision_reminders(bigint,bigint,uuid)') IS NULL"
    " AND to_regclass('beta.override_offer') IS NULL"
    " AND NOT EXISTS (SELECT FROM pg_roles WHERE left(rolname,9)='personal_' AND rolcanlogin);"
)
COLUMNS = (
    "SELECT c.table_name||' '||string_agg(c.column_name,' ' ORDER BY c.ordinal_position)"
    " FROM information_schema.columns c JOIN information_schema.tables t USING (table_schema,table_name)"
    " WHERE c.table_schema='beta' AND t.table_type='BASE TABLE' GROUP BY c.table_name;"
)
DEFAULTS = "SELECT count(*) FILTER (WHERE generation<>1 OR override_offer IS NOT NULL) FROM beta.occurrence;"
UNVALIDATED = "SELECT count(*) FROM pg_constraint WHERE connamespace='beta'::regnamespace AND NOT convalidated;"
AUTHORITY = "SELECT count(*) FILTER (WHERE enabled) || '|' || count(*) FROM beta.authority;"


def release_chain(checkout):
    """0033, then e0034_00..09, then e0035_00..09, each matching its pin before Docker starts."""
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
    for path, digest in ordered:
        require(HEX.fullmatch(digest) and sha256(path.read_bytes()).hexdigest() == digest, "pinned release migration")
    return ordered


def fingerprint_sql(columns):
    """Per table: row count and an order-independent digest over the given (pre-migration) columns only."""
    require(columns, "beta table inventory")
    parts = []
    for table in sorted(columns):
        names = columns[table]
        require(IDENTIFIER.fullmatch(table) and names and all(IDENTIFIER.fullmatch(c) for c in names),
                "table and column identifiers")
        row = ",".join(f'"{c}"' for c in names)
        parts.append(f"SELECT '{table}',count(*),encode(sha256(convert_to(coalesce(string_agg(r,E'\\n' ORDER BY r),''),"
                     f"'UTF8')),'hex') FROM (SELECT ROW({row})::text AS r FROM beta.\"{table}\") s")
    return "\nUNION ALL\n".join(parts) + ";"


def router_sql():
    checks = " AND ".join(
        f"to_regprocedure('{f}') IS NOT NULL AND has_function_privilege('personal_gateway','{f}','EXECUTE')"
        for f in ROUTER_FUNCTIONS)
    return f"SELECT {checks};"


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


def rehearse(plan, chain, output, passphrase):
    def run(*argv, stdin=None, data=None):
        return command(*argv, stdin=stdin, data=data, timeout=min(remaining(plan), 120))

    source = private_root(plan["archive_root"])
    digest = plan["archive_sha256"]
    filename = _ciphertext(source, digest)
    nonce = secrets.token_hex(12)
    container = None
    result = None
    with TemporaryDirectory(prefix="m2-rehearsal-", dir="/dev/shm") as temp:
        tmp = Path(temp)
        sealed = tmp / filename
        fd = _open_file(source, filename, os.O_RDONLY)
        with os.fdopen(fd, "rb") as original, sealed.open("xb") as copy:
            shutil.copyfileobj(original, copy)
        _ciphertext(tmp, digest)
        pinned_cert = tmp / "recipient.pem"
        certificate = protected(Path(plan["recipient_pem"]), 8192)
        require(sha256(certificate).hexdigest() == plan["recipient_sha256"], "exact CMS recipient")
        exclusive(pinned_cert, certificate)
        dump = tmp / "dump"
        require(remaining(plan) > 120, "allow the bounded CMS decrypt within the approved window")
        with dump.open("xb") as sink:
            decrypt(sealed, pinned_cert, Path(plan["recovery_key"]), passphrase, sink)
        bootstrap = tmp / "bootstrap"
        exclusive(bootstrap, secrets.token_hex(32).encode())

        def sql(statement):
            return run("docker", "exec", "-i", container, "psql", "-XqAt", "-v", "ON_ERROR_STOP=1",
                       "-U", "postgres", "-d", DB, data=statement.encode()).decode()

        def fingerprint(columns):
            rows = (line.split("|") for line in sql(fingerprint_sql(columns)).splitlines() if line)
            return {name: [int(count), value] for name, count, value in rows}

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
            require(sql(SCHEMA_0032) == "t", "restored archive is PG17 schema 0032 with NOLOGIN roles")
            Scratch(container, nonce)
            sql("SELECT beta.fence_restore();")
            require(sql(AUTHORITY) == "0|1", "fenced authority is disabled")
            columns = {name: cols for name, *cols in (line.split() for line in sql(COLUMNS).splitlines() if line.strip())}
            require(len(columns) > 50, "beta table inventory")
            before = fingerprint(columns)
            applied = []
            for path, pin in chain:
                Scratch(container, nonce)
                try:
                    sql(path.read_text())
                except subprocess.CalledProcessError:
                    raise RuntimeError(f"release migration {path.name} failed") from None
                applied.append([path.name, pin])
            after = fingerprint(columns)
            changed = sorted(name for name in before if after.get(name) != before[name])
            result = dict(
                scope=SCOPE, revision=plan["revision"], archive_sha256=digest, tables=len(before),
                rows=sum(count for count, _ in before.values()), applied=applied, changed_tables=changed,
                defaults_violations=int(sql(DEFAULTS)), unvalidated_constraints=int(sql(UNVALIDATED)),
                router_interface=sql(router_sql()) == "t", fingerprints_before=before, fingerprints_after=after,
            )
        finally:
            # Cleanup is required even when STOP or the owner's window expires.
            found = command("docker", "ps", "-aq", "--no-trunc", "--filter", f"label={LABEL}={nonce}").decode().splitlines()
            require(len(found) <= 1, "one disposable rehearsal container")
            for disposable in found:
                require(HEX.fullmatch(disposable) and (container is None or disposable == container),
                        "cleanup container identity")
                label = command("docker", "inspect", "-f", '{{ index .Config.Labels "' + LABEL + '" }}', disposable)
                require(label.decode() == nonce, "cleanup container label")
                command("docker", "rm", "-f", disposable)
            require(not command("docker", "ps", "-aq", "--filter", f"label={LABEL}={nonce}"), "scratch cleanup")
    remaining(plan)
    exclusive(output / "rehearsal.json", canonical(result))
    require(
        not result["changed_tables"] and result["defaults_violations"] == 0
        and result["unvalidated_constraints"] == 0 and result["router_interface"],
        "release migrations preserved every row, defaulted, validated and expose the conflict router",
    )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("owner_approved_plan_sha256")
    args = parser.parse_args()
    os.umask(0o077)
    checkout = Path(__file__).resolve().parents[1]
    os.chdir(checkout)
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
    print(f"PASS schema-0032 rehearsal: {result['tables']} tables and {result['rows']} rows unchanged across "
          f"{len(result['applied'])} release migrations; conflict router interface present; scratch removed")


def interrupted(signum, _frame):
    # The guarded finally path still owns scratch cleanup.
    raise RuntimeError(f"rehearsal interrupted by signal {signum}")


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGHUP, interrupted)
    signal.signal(signal.SIGINT, interrupted)
    try:
        main()
    except (ValueError, OSError, RuntimeError, KeyError, TypeError, JournalError, subprocess.SubprocessError) as exc:
        raise SystemExit(f"STOP: schema-0032 rehearsal failed ({type(exc).__name__}: {exc})") from None
