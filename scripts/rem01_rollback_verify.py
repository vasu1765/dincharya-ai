"""Read-only pre-0033 evidence checks on a labeled, isolated scratch cluster."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
from uuid import UUID

from dincharya.attended_runtime import PG
from dincharya.authority_journal import canonical
from dincharya.checkpoint_pg import PG_HEAD, bind_checkpoint_history
from dincharya.daily_checkpoint import _ciphertext, _stopped
from dincharya.operational_custody import private_bytes, private_root

DB = "dincharya_personal_candidate"
LABEL = "org.dincharya.attended-maintenance-restore"
HEX = re.compile(r"[0-9a-f]{64}")
FENCE_TABLES = {
    "authority", "recovery_epoch_fence", "proposal", "preference_change",
    "slot", "occurrence", "ui_call",
}
FENCE_CHECK = """
SELECT jsonb_build_object(
 'authority', (SELECT jsonb_agg(jsonb_build_array(epoch, enabled)) FROM beta.authority),
 'fences', (SELECT jsonb_agg(jsonb_build_array(epoch, prior_epoch)) FROM beta.recovery_epoch_fence),
 'unfenced', (EXISTS(SELECT FROM beta.proposal WHERE state='pending')
   OR EXISTS(SELECT FROM beta.preference_change WHERE outcome IS NULL)
   OR EXISTS(SELECT FROM beta.slot WHERE state IN ('pending','sending'))
   OR EXISTS(SELECT FROM beta.ui_call WHERE state='reserved')
   OR EXISTS(SELECT FROM beta.occurrence WHERE enabled AND starts>clock_timestamp())))
"""


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def docker(*args, sql=None):
    result = subprocess.run(
        ["docker", *args], input=sql, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        text=True, timeout=75, check=True,
    )
    return result.stdout.strip()


class Scratch:
    def __init__(self, container, nonce):
        require(HEX.fullmatch(container) and re.fullmatch("[0-9a-f]{24}", nonce), "scratch identity")
        config, = json.loads(docker("inspect", container))
        host = config["HostConfig"]
        require(
            config["Id"] == container and config["Image"] == PG
            and config["Config"]["Labels"].get(LABEL) == nonce
            and host["NetworkMode"] == "none" and not host["PortBindings"]
            and not host["Privileged"] and not host.get("CapAdd")
            and set(host.get("Tmpfs") or {}) == {"/var/lib/postgresql/data"}
            and all(
                (m["Type"] == "tmpfs" and m["Destination"] == "/var/lib/postgresql/data")
                or (m["Type"] == "bind" and m["Destination"] == "/run/restore-bootstrap" and not m["RW"])
                for m in config["Mounts"]
            ),
            "scratch isolation",
        )
        self.container = container

    def query(self, statement):
        return docker(
            "exec", "-i", self.container, "psql", "-XqAt", "-v", "ON_ERROR_STOP=1",
            "-U", "postgres", "-d", DB,
            sql="BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY; SET LOCAL TIME ZONE 'UTC';\n"
            + statement.rstrip().rstrip(";") + ";\nROLLBACK;",
        )

    def execute(self, statement):
        raw = self.query(statement)
        if not raw:
            value = None
        elif raw in ("t", "f"):
            value = raw == "t"
        else:
            value = json.loads(raw)
        self.row = (value,)
        return self

    def fetchone(self):
        return self.row


def fingerprint_query(tables):
    require(tables and all(re.fullmatch("[a-z_]+", t) for t in tables), "table inventory")
    queries = (
        f"""SELECT '{table}' AS name,
                   jsonb_build_array(count(*),encode(sha256(convert_to(string_agg(d,'|' ORDER BY d),'UTF8')),'hex')) AS fp
            FROM (SELECT encode(sha256(convert_to(to_jsonb(r)::text,'UTF8')),'hex') AS d
                  FROM beta."{table}" r) rows"""
        for table in sorted(tables)
    )
    return "SELECT jsonb_object_agg(name,fp) FROM (" + " UNION ALL ".join(queries) + ") fingerprints"


def observe(scratch, cap, phase, before=None):
    require(cap["schema"] == 32 and cap["baseline"]["database"] == DB, "schema or database")
    origin = cap["baseline"]["system"]
    require(re.fullmatch("[1-9][0-9]{0,19}", origin), "origin cluster identity")
    cluster = scratch.query("SELECT system_identifier::text FROM pg_control_system()")
    require(re.fullmatch("[1-9][0-9]{0,19}", cluster) and cluster != origin, "distinct restore cluster")
    require(scratch.query(
        "SELECT current_setting('server_version_num')::int/10000=17"
        " AND to_regclass('beta.journal_grant_abort') IS NOT NULL"
        " AND to_regprocedure('beta.ui_decision_reminders(bigint,bigint,uuid)') IS NULL"
        " AND NOT EXISTS (SELECT FROM pg_roles WHERE left(rolname,9)='personal_' AND rolcanlogin)"
    ) == "t", "PG17, 0032 catalog, or NOLOGIN roles")
    names = scratch.query("SELECT tablename FROM pg_tables WHERE schemaname='beta'").splitlines()
    require(set(names) == set(cap["tables"]) and len(names) == len(cap["tables"]) > 50, "beta table inventory")
    selected = set(names) if phase == "before" else set(names) - FENCE_TABLES
    actual = json.loads(scratch.query(fingerprint_query(selected)))
    require(actual == {name: cap["tables"][name] for name in selected}, "restored table fingerprints")
    if phase == "before":
        # A parked rollback archive must have no attempt in flight. Fencing a
        # sending slot would also append an attempt row via log_closed_attempt.
        require(scratch.query("SELECT NOT EXISTS (SELECT FROM beta.slot WHERE state='sending')") == "t",
                "retained capture contains an in-flight delivery")
        epoch, database_head = scratch.query(PG_HEAD).split("|")
        restored = json.loads(scratch.query("SET LOCAL SESSION AUTHORIZATION personal_backup; SELECT beta.cutover_baseline()"))
        excluded = {"system", "database_oid"}
        require(
            epoch == cap["epoch"] == cap["baseline"]["epoch"] == cap["journal_head"]["authority_epoch"]
            and bind_checkpoint_history(scratch, database_head) == cap["database_head"]
            and restored["system"] == cluster
            and {k: v for k, v in restored.items() if k not in excluded}
            == {k: v for k, v in cap["baseline"].items() if k not in excluded},
            "pre-fence checkpoint head, epoch or baseline",
        )
        return {"cluster": cluster, "tables_verified": len(names)}
    require(before == {"cluster": cluster, "tables_verified": len(names)}, "same scratch as before fencing")
    fence = json.loads(scratch.query(FENCE_CHECK))
    (epoch, enabled), = fence["authority"]
    require(
        str(UUID(epoch)) == epoch and enabled is False and epoch != cap["epoch"]
        and [epoch, cap["epoch"]] in (fence["fences"] or []) and fence["unfenced"] is False,
        "authority and work must be fenced",
    )
    return {"cluster": cluster, "fenced_epoch": epoch, "unchanged_tables": len(selected)}



def unsigned_handoff(cap, before, after, revision):
    """Produce the legacy payload and a separate revision-bound verification receipt."""
    binding = before["binding"]
    prior = before["observation"]
    later = after["observation"]
    archive = binding["archive_sha256"]
    require(
        before["phase"] == "before" and after["phase"] == "after"
        and after["binding"] == binding and cap["artifact"] == archive + ".cms"
        and binding["capture_sha256"] == sha256(canonical(cap)).hexdigest()
        and re.fullmatch("[0-9a-f]{40}", revision) and prior["cluster"] == later["cluster"]
        and prior["cluster"] != cap["baseline"]["system"]
        and prior["tables_verified"] == len(cap["tables"])
        and later["fenced_epoch"] != cap["epoch"]
        and later["unchanged_tables"] == len(set(cap["tables"]) - FENCE_TABLES),
        "inconsistent verification observations",
    )
    payload = canonical(dict(
        version=1, scope="pre-0033 rollback", ciphertext_sha256=archive,
        trusted_tip_sha256=sha256(canonical(cap["journal_head"])).hexdigest(),
        database_head_sha256=cap["database_head"], history_sha256=cap["baseline"]["history_sha256"],
        epoch=cap["epoch"], restore_fenced=True, origin_cluster=cap["baseline"]["system"],
        restore_cluster=prior["cluster"], tables_verified=prior["tables_verified"],
    ))
    receipt = canonical(dict(
        sha256=archive, restored=True, restore_fenced=True, schema=32,
        tables_verified=prior["tables_verified"], revision=revision,
        payload_sha256=sha256(payload).hexdigest(),
        before_sha256=sha256(canonical(before)).hexdigest(),
        after_sha256=sha256(canonical(after)).hexdigest(),
    ))
    return payload, receipt

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("before", "after"))
    parser.add_argument("container")
    parser.add_argument("nonce")
    parser.add_argument("state", type=Path)
    parser.add_argument("capture", type=Path)
    parser.add_argument("capture_sha256")
    parser.add_argument("archive_root", type=Path)
    parser.add_argument("archive_sha256")
    parser.add_argument("--before", type=Path)
    args = parser.parse_args()
    require((args.phase == "after") == (args.before is not None), "before record required only after fencing")
    _stopped(args.state)
    raw = private_bytes(private_root(args.capture.parent), args.capture.name, 65536)
    cap = json.loads(raw)
    require(canonical(cap) == raw and sha256(raw).hexdigest() == args.capture_sha256, "exact capture digest")
    require(cap["artifact"] == args.archive_sha256 + ".cms", "exact archive identity")
    _ciphertext(private_root(args.archive_root), args.archive_sha256)
    binding = {"capture_sha256": args.capture_sha256, "archive_sha256": args.archive_sha256,
               "container": args.container, "nonce": args.nonce}
    before = None
    if args.before:
        saved = json.loads(private_bytes(private_root(args.before.parent), args.before.name, 4096))
        require(saved["binding"] == binding and saved["phase"] == "before", "exact before record")
        before = saved["observation"]
    observation = observe(Scratch(args.container, args.nonce), cap, args.phase, before)
    _stopped(args.state)
    print(canonical({"binding": binding, "phase": args.phase, "observation": observation}).decode())


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, RuntimeError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        raise SystemExit(f"STOP: rollback verification failed ({type(exc).__name__})") from None
