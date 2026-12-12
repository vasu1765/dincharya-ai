"""The exact disposable-environment plan (argv lists + digest) and its refuse-by-default execution path.

The plan is a reviewable TEMPLATE: the nonce and temporary root are placeholders substituted from a validated
Target at execution time, so the digest is reproducible. Nothing here runs docker unless execute() passes the
two-factor gate (UAT_ISOLATED_PLAN_SHA256 equals the digest AND UAT_ISOLATED_ALLOW=disposable-only), and even then
it refuses while open decisions remain. execute() is not run under UAT-ISOLATED-01.
"""
import hashlib
import json
from pathlib import Path
import runpy
import sys

from . import target as tgt

REPO = Path(__file__).resolve().parents[3]
GATE_ENV, ALLOW_ENV, ALLOW_VALUE = "UAT_ISOLATED_PLAN_SHA256", "UAT_ISOLATED_ALLOW", "disposable-only"
EXIT_REFUSED, EXIT_BLOCKED = 64, 65
NONCE_T, ROOT_T, DB_T = "{NONCE}", "{ROOT}", "{DATABASE}"
CONTAINER = f"dincharya-uat-isolated-{NONCE_T}"
LABEL_ARG = f"{tgt.LABEL}={NONCE_T}"
BOUNDS = {"memory": "512m", "cpus": "1", "pids_limit": 128, "tmpfs_data": "/var/lib/postgresql/data:rw,size=384m",
          "workers": 1, "start_timeout_s": 60, "migration_step_timeout_s": 120, "suite_timeout_s": 900,
          "cleanup_timeout_s": 60}
OPEN_DECISIONS = (
    "PINNED-MIGRATION-DB-NAME: every pinned release migration (e0034_*, e0035_*, 0033 and most of 0001-0032) asserts "
    "current_database()='dincharya_personal_candidate'; the bound target database dincharya_uat_isolated_<nonce> is "
    "therefore refused by the pinned bytes. Executing the chain needs an explicit PM/owner decision (for example an "
    "isolated-cluster exception for that one name inside the no-network disposable container, or re-pinned migration "
    "bytes). It is not worked around here.",
    "SOCKET-OWNERSHIP: container user/permissions for the bind-mounted test-owned socket directory are unverified "
    "(no docker execution is permitted under this assignment).",
)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def rehearsal(repo=REPO):
    scripts = str(Path(repo) / "scripts")
    sys.path.insert(0, scripts)  # the script imports sibling modules; restored immediately
    try:
        return runpy.run_path(str(Path(scripts) / "rehearse-release-migration.py"), run_name="uat_isolated_rehearsal")
    finally:
        sys.path.remove(scripts)


def base_migrations(repo=REPO):
    """Pre-release chain 0001..0032 in file order (existing database/personal files, bytes pinned by digest)."""
    files = sorted(Path(repo, "database/personal").glob("[0-9][0-9][0-9][0-9]_*.sql"))
    wanted = [f for f in files if int(f.name[:4]) <= 32]
    if [int(f.name[:4]) for f in wanted] != list(range(1, 33)):
        raise ValueError("database/personal 0001..0032 is not contiguous")
    return [(f"database/personal/{f.name}", sha256(f.read_bytes())) for f in wanted]


def release_chain(repo=REPO):
    """Reuse the existing ordering and pin check (0033, e0034_00..09, e0035_00..09)."""
    chain = rehearsal(repo)["release_chain"](Path(repo))
    return [(name, digest) for name, digest, _ in chain]


def router_functions(repo=REPO):
    return tuple(rehearsal(repo)["ROUTER_FUNCTIONS"])


def docker_resource_listings():
    """Label-scoped inventory commands (containers, volumes, networks); never unscoped."""
    flt = ["--filter", f"label={LABEL_ARG}", "-q"]
    return [["docker", "container", "ls", "-a", "--no-trunc", *flt], ["docker", "volume", "ls", *flt],
            ["docker", "network", "ls", *flt]]


def psql(*extra):
    return ["docker", "exec", "-i", CONTAINER, "psql", "-X", "-q", "-v", "ON_ERROR_STOP=1", "-U", "postgres",
            "-h", "/var/run/postgresql", "-d", DB_T, *extra]


def build_plan(repo=REPO):
    base, chain, routers = base_migrations(repo), release_chain(repo), router_functions(repo)
    steps = [
        {"id": "inventory-before", "argv": docker_resource_listings(), "timeout_s": 30},
        {"id": "start-postgres", "timeout_s": BOUNDS["start_timeout_s"], "argv": [
            "docker", "run", "-d", "--pull", "never", "--network", "none", "--name", CONTAINER,
            "--label", LABEL_ARG, "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--memory", BOUNDS["memory"], "--cpus", BOUNDS["cpus"], "--pids-limit", str(BOUNDS["pids_limit"]),
            "--tmpfs", BOUNDS["tmpfs_data"], "--tmpfs", "/tmp:mode=1777,size=32m,nosuid,nodev,noexec",
            "--mount", f"type=bind,src={ROOT_T}/sock,dst=/var/run/postgresql",
            "-e", "POSTGRES_HOST_AUTH_METHOD=trust", "-e", f"POSTGRES_DB={DB_T}",
            tgt.PG_IMAGE, "-c", "listen_addresses="]},
        {"id": "wait-ready", "timeout_s": BOUNDS["start_timeout_s"], "argv": [
            "docker", "exec", CONTAINER, "pg_isready", "-h", "/var/run/postgresql", "-d", DB_T]},
        {"id": "identity-check", "timeout_s": 30, "argv": psql("-At", "-c", tgt.OBSERVE_SQL),
         "expect": "current_database() equals the bound target database; verified by target.verify_observed"},
    ]
    for kind, items in (("base", base), ("release", chain)):
        for name, digest in items:
            steps.append({"id": f"migrate-{kind}-{Path(name).name}", "timeout_s": BOUNDS["migration_step_timeout_s"],
                          "argv": psql("-f", "-"), "stdin_file": name if kind == "base" else None,
                          "stdin_sha256": digest, "blocked_by": "PINNED-MIGRATION-DB-NAME"})
    steps.append({"id": "router-function-check", "timeout_s": 30, "argv": psql(
        "-At", "-c", "SELECT bool_and(to_regprocedure(f) IS NOT NULL) FROM unnest(ARRAY[" +
        ",".join("'" + r + "'" for r in routers) + "]::text[]) f"), "expect": "t"})
    steps += [
        {"id": "run-suite", "timeout_s": BOUNDS["suite_timeout_s"], "argv": [
            "python3", "-B", "-m", "tools.uat.isolated", "functional", "--bound-root", ROOT_T, "--nonce", NONCE_T,
            "--persistence", "real"], "workers": 1},
        {"id": "inventory-after", "argv": docker_resource_listings(), "timeout_s": 30,
         "expect": "identical to inventory-before once own-nonce resources are removed"},
        {"id": "label-scoped-cleanup", "timeout_s": BOUNDS["cleanup_timeout_s"], "procedure":
         "list own-nonce containers/volumes/networks; re-inspect each id and remove it only if its label value "
         "equals the bound nonce; never remove unlabelled or other-nonce resources",
         "remove_argv": [["docker", "rm", "-f", "-v", "{ID}"], ["docker", "volume", "rm", "{ID}"],
                         ["docker", "network", "rm", "{ID}"]],
         "inspect_argv": [["docker", "inspect", "-f", "{{index .Config.Labels \"" + tgt.LABEL + "\"}}", "{ID}"],
                          ["docker", "volume", "inspect", "-f", "{{index .Labels \"" + tgt.LABEL + "\"}}", "{ID}"],
                          ["docker", "network", "inspect", "-f", "{{index .Labels \"" + tgt.LABEL + "\"}}", "{ID}"]]},
    ]
    return {"plan_version": 1, "assignment": "UAT-ISOLATED-01", "network": "none", "pull": "never",
            "bounds": BOUNDS, "pins": {"pg_image": tgt.PG_IMAGE, "app_image": tgt.APP_IMAGE},
            "database_template": tgt.DB_PREFIX + NONCE_T, "label": LABEL_ARG, "open_decisions": list(OPEN_DECISIONS),
            "steps": steps}


def canonical(plan):
    return json.dumps(plan, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def plan_digest(plan):
    return sha256(canonical(plan).encode("ascii"))


def render(plan, target):
    """Substitute a validated target into the template (argv lists only; no shell)."""
    text = canonical(plan).replace(NONCE_T, target.nonce).replace(ROOT_T, str(target.root)).replace(DB_T, target.database)
    return json.loads(text)


def gate(env, plan):
    """Return None when the two-factor gate passes, else an explanatory refusal."""
    if env.get(ALLOW_ENV) != ALLOW_VALUE:
        return f"{ALLOW_ENV} must equal {ALLOW_VALUE}"
    if env.get(GATE_ENV) != plan_digest(plan):
        return f"{GATE_ENV} must equal the reviewed plan digest"
    return None


def execute(plan, env, target=None, run=None):
    """Refuses (64) without the gate; refuses (65) while open decisions exist. Never exercised in this assignment."""
    reason = gate(env, plan)
    if reason:
        return EXIT_REFUSED, reason
    if plan["open_decisions"]:
        return EXIT_BLOCKED, "open decisions remain: " + "; ".join(d.split(":")[0] for d in plan["open_decisions"])
    if target is None or run is None:
        return EXIT_REFUSED, "a validated target and runner are required"
    raise NotImplementedError("execution is deliberately not implemented under UAT-ISOLATED-01")


def cleanup(target, run):
    """Label-scoped cleanup with before/after inventory. `run(argv)` returns stdout text (injected; docker in prod).

    Removes only resources whose own label value equals the target nonce, re-inspected per id."""
    kinds = (("container", ["docker", "container", "ls", "-a", "-q", "--no-trunc", "--filter", f"label={tgt.LABEL}={target.nonce}"],
              ["docker", "inspect", "-f", "{{index .Config.Labels \"" + tgt.LABEL + "\"}}"], ["docker", "rm", "-f", "-v"]),
             ("volume", ["docker", "volume", "ls", "-q", "--filter", f"label={tgt.LABEL}={target.nonce}"],
              ["docker", "volume", "inspect", "-f", "{{index .Labels \"" + tgt.LABEL + "\"}}"], ["docker", "volume", "rm"]),
             ("network", ["docker", "network", "ls", "-q", "--filter", f"label={tgt.LABEL}={target.nonce}"],
              ["docker", "network", "inspect", "-f", "{{index .Labels \"" + tgt.LABEL + "\"}}"], ["docker", "network", "rm"]))
    before, removed, skipped = {}, [], []
    for kind, listing, inspect, remove in kinds:
        ids = run(listing).split()
        before[kind] = list(ids)
        for resource in ids:
            if run(inspect + [resource]).strip() == target.nonce:
                run(remove + [resource])
                removed.append((kind, resource))
            else:
                skipped.append((kind, resource))
    after = {kind: run(listing).split() for kind, listing, _, _ in kinds}
    return {"nonce": target.nonce, "before": before, "after": after, "removed": removed,
            "skipped_foreign": skipped, "clean": not any(after.values())}
