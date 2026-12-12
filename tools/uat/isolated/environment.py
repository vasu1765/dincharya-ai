"""The exact disposable-environment plan (argv lists + digest) and its refuse-by-default execution path.

The plan is a reviewable TEMPLATE: the nonce and temporary root are placeholders substituted from a validated
Target at execution time per argv element (never by text replacement), so the template digest is reproducible and
the rendered plan has its own digest. execute() runs the plan through an INJECTED command runner only when the
two-factor gate passes (UAT_ISOLATED_PLAN_SHA256 equals the template digest AND UAT_ISOLATED_ALLOW=disposable-only),
with label-scoped cleanup in `finally`. It is UNEXECUTED under UAT-ISOLATED-01: tests use a fake runner only.
"""
import hashlib
import json
import os
from pathlib import Path
import runpy
import sys

from . import target as tgt

REPO = Path(__file__).resolve().parents[3]
GATE_ENV, ALLOW_ENV, ALLOW_VALUE = "UAT_ISOLATED_PLAN_SHA256", "UAT_ISOLATED_ALLOW", "disposable-only"
EXIT_REFUSED, EXIT_BLOCKED = 64, 65
NONCE_T, ROOT_T = "{NONCE}", "{ROOT}"
CONTAINER = f"dincharya-uat-isolated-{NONCE_T}"
LABEL_ARG = f"{tgt.LABEL}={NONCE_T}"
DB = tgt.DB_NAME
BOUNDS = {"memory": "512m", "cpus": "1", "pids_limit": 128, "tmpfs_data": "/var/lib/postgresql/data:rw,size=384m",
          "workers": 1, "start_timeout_s": 60, "migration_step_timeout_s": 120, "suite_timeout_s": 900,
          "cleanup_timeout_s": 60}
UNVERIFIED_ASSUMPTIONS = (
    "SOCKET-OWNERSHIP: container user/permissions for the bind-mounted test-owned socket directory are unverified "
    "(no docker execution is permitted under UAT-ISOLATED-01); the first authorized execution must confirm them.",
    "ISOLATION-BY-CLUSTER-IDENTITY: the database is named dincharya_personal_candidate (required by the pinned migrations); "
    "isolation rests on nonce label + container id + PG system_identifier + test-owned socket, checked by target.verify_observed.",
)
IDENTITY_FILE = "identity.json"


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
    """Reuse the existing ordering and pin check (0033, e0034_00..09, e0035_00..09); returns (repo-relative path, sha)."""
    out = []
    for name, digest, _ in rehearsal(repo)["release_chain"](Path(repo)):
        folder = ("database/personal" if name.startswith("0033_") else "database/experimental/stage1/migration"
                  if name.startswith("e0034_") else "database/experimental/unified")
        out.append((f"{folder}/{name}", digest))
    return out


def router_functions(repo=REPO):
    return tuple(rehearsal(repo)["ROUTER_FUNCTIONS"])


def docker_resource_listings():
    """Label-scoped inventory commands (containers, volumes, networks); never unscoped."""
    flt = ["--filter", f"label={LABEL_ARG}", "-q"]
    return [["docker", "container", "ls", "-a", "--no-trunc", *flt], ["docker", "volume", "ls", *flt],
            ["docker", "network", "ls", *flt]]


def psql(*extra):
    return ["docker", "exec", "-i", CONTAINER, "psql", "-X", "-q", "-v", "ON_ERROR_STOP=1", "-U", "postgres",
            "-h", "/var/run/postgresql", "-d", DB, *extra]


def build_plan(repo=REPO):
    base, chain, routers = base_migrations(repo), release_chain(repo), router_functions(repo)
    steps = [
        {"id": "inventory-before", "argv": docker_resource_listings(), "timeout_s": 30},
        {"id": "start-postgres", "timeout_s": BOUNDS["start_timeout_s"], "capture": "container_id", "argv": [
            "docker", "run", "-d", "--pull", "never", "--network", "none", "--name", CONTAINER,
            "--label", LABEL_ARG, "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--memory", BOUNDS["memory"], "--cpus", BOUNDS["cpus"], "--pids-limit", str(BOUNDS["pids_limit"]),
            "--tmpfs", BOUNDS["tmpfs_data"], "--tmpfs", "/tmp:mode=1777,size=32m,nosuid,nodev,noexec",
            "--mount", f"type=bind,src={ROOT_T}/sock,dst=/var/run/postgresql",
            "-e", "POSTGRES_HOST_AUTH_METHOD=trust", "-e", f"POSTGRES_DB={DB}",
            tgt.PG_IMAGE, "-c", "listen_addresses="]},
        {"id": "wait-ready", "timeout_s": BOUNDS["start_timeout_s"], "retries": 30, "argv": [
            "docker", "exec", CONTAINER, "pg_isready", "-h", "/var/run/postgresql", "-d", DB]},
        {"id": "inspect-id", "timeout_s": 30, "capture": "inspect_id", "argv": [
            "docker", "inspect", "-f", "{{.Id}}", CONTAINER]},
        {"id": "inspect-label", "timeout_s": 30, "capture": "inspect_label", "argv": [
            "docker", "inspect", "-f", "{{index .Config.Labels \"" + tgt.LABEL + "\"}}", CONTAINER]},
        {"id": "identity-check", "timeout_s": 30, "capture": "identity", "argv": psql("-At", "-c", tgt.OBSERVE_SQL),
         "expect": "database equals dincharya_personal_candidate; system_identifier recorded in the target; "
                   "verified by target.verify_observed"},
    ]
    for kind, items in (("base", base), ("release", chain)):
        for name, digest in items:
            steps.append({"id": f"migrate-{kind}-{Path(name).name}", "timeout_s": BOUNDS["migration_step_timeout_s"],
                          "argv": psql("-f", "-"), "stdin_file": name, "stdin_sha256": digest})
    steps.append({"id": "router-function-check", "timeout_s": 30, "argv": psql(
        "-At", "-c", "SELECT bool_and(to_regprocedure(f) IS NOT NULL) FROM unnest(ARRAY[" +
        ",".join("'" + r + "'" for r in routers) + "]::text[]) f"), "expect_stdout": "t"})
    steps += [
        {"id": "run-suite", "timeout_s": BOUNDS["suite_timeout_s"], "argv": [
            "python3", "-B", "-m", "tools.uat.isolated", "functional", "--persistence", "real",
            "--bound-root", ROOT_T, "--nonce", NONCE_T], "workers": 1},
        {"id": "inventory-after", "argv": docker_resource_listings(), "timeout_s": 30,
         "expect": "identical to inventory-before once own-nonce resources are removed"},
        {"id": "label-scoped-cleanup", "timeout_s": BOUNDS["cleanup_timeout_s"], "procedure":
         "(also runs in finally) list own-nonce containers/volumes/networks; re-inspect each id; remove a container with "
         "`docker rm -f` (never -v), and a volume or network only after inspecting its OWN label equals the nonce"},
    ]
    return {"plan_version": 2, "assignment": "UAT-ISOLATED-01", "network": "none", "pull": "never",
            "bounds": BOUNDS, "pins": {"pg_image": tgt.PG_IMAGE, "app_image": tgt.APP_IMAGE},
            "database": DB, "label": LABEL_ARG, "open_decisions": [], "unverified_assumptions": list(UNVERIFIED_ASSUMPTIONS),
            "steps": steps}


def canonical(plan):
    return json.dumps(plan, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def plan_digest(plan):
    return sha256(canonical(plan).encode("ascii"))


def _sub(value, target):
    if isinstance(value, str):
        return value.replace(NONCE_T, target.nonce).replace(ROOT_T, str(target.root))
    if isinstance(value, list):
        return [_sub(v, target) for v in value]
    if isinstance(value, dict):
        return {k: _sub(v, target) for k, v in value.items()}
    return value


def render(plan, target):
    """Substitute a validated target per argv element (no text/JSON replacement, so no argument can be split).

    The target is re-validated and every rendered argv keeps its template length."""
    tgt.refuse(not tgt.NONCE.fullmatch(str(target.nonce)), "nonce is empty or malformed")
    tgt.refuse(not tgt.SAFE_PATH.fullmatch(str(target.root)), "root contains unsafe characters")
    target.validate_paths()
    rendered = _sub(plan, target)
    for old, new in zip(plan["steps"], rendered["steps"]):
        if old.get("argv") and all(isinstance(a, str) for a in old["argv"]):
            tgt.refuse(len(old["argv"]) != len(new["argv"]), "rendering changed an argument count")
    return rendered


def rendered_digest(plan, target):
    return plan_digest(render(plan, target))


def gate(env, plan):
    """Return None when the two-factor gate passes, else an explanatory refusal."""
    if env.get(ALLOW_ENV) != ALLOW_VALUE:
        return f"{ALLOW_ENV} must equal {ALLOW_VALUE}"
    if env.get(GATE_ENV) != plan_digest(plan):
        return f"{GATE_ENV} must equal the reviewed plan digest"
    return None


def execute(plan, env, target=None, run=None, repo=REPO, sleep=lambda s: None):
    """Run the plan through the injected `run(argv, *, timeout, stdin_path=None) -> (rc, stdout)`.

    Refuses (64) without the two-factor gate, a target and a runner. Cleanup always runs in `finally`.
    UNEXECUTED under UAT-ISOLATED-01: only fake runners are used by the tests."""
    reason = gate(env, plan)
    if reason:
        return EXIT_REFUSED, {"refused": reason}
    if target is None or run is None:
        return EXIT_REFUSED, {"refused": "a validated target and a command runner are required"}
    try:
        rendered = render(plan, target)
    except tgt.TargetRefused as exc:
        return EXIT_REFUSED, {"refused": str(exc)}
    log, state, code = [], {"target": target}, 0
    try:
        for step in rendered["steps"]:
            if step["id"] in ("label-scoped-cleanup", "inventory-after"):
                continue  # performed by cleanup() below, always
            ok, detail = _run_step(step, state, run, repo, sleep)
            log.append({"step": step["id"], "ok": ok, "detail": detail})
            if not ok:
                code = 1
                break
    except (tgt.TargetRefused, OSError, ValueError) as exc:
        log.append({"step": "exception", "ok": False, "detail": f"{type(exc).__name__}: {exc}"})
        code = 1
    finally:
        cleanup_report = cleanup(target, lambda argv: run(argv, timeout=BOUNDS["cleanup_timeout_s"])[1])
    if code == 0 and not cleanup_report["clean"]:
        code = 1
    return code, {"log": log, "cleanup": cleanup_report, "rendered_digest": plan_digest(rendered)}


def _run_step(step, state, run, repo, sleep):
    argv, tries = step["argv"], 1 + step.get("retries", 0)
    if argv and isinstance(argv[0], list):  # a list of independent commands (inventory listings)
        outputs = []
        for one in argv:
            rc, out = run(one, timeout=step["timeout_s"], stdin_path=None)
            if rc != 0:
                return False, f"rc={rc}"
            outputs.append(out.split())
        state[step["id"]] = outputs
        return True, "ok"
    stdin_path = None
    if step.get("stdin_file"):
        stdin_path = Path(repo) / step["stdin_file"]
        if sha256(stdin_path.read_bytes()) != step["stdin_sha256"]:
            return False, "migration bytes differ from the pinned digest"
    for attempt in range(tries):
        rc, out = run(argv, timeout=step["timeout_s"], stdin_path=stdin_path)
        if rc == 0:
            break
        sleep(1)
    else:
        return False, f"rc={rc}"
    if step.get("expect_stdout") and out.strip() != step["expect_stdout"]:
        return False, f"unexpected output {out.strip()[:40]!r}"
    capture, target = step.get("capture"), state["target"]
    if capture == "container_id":
        state["container_id"] = out.strip()
    elif capture == "inspect_id":
        if out.strip() != state.get("container_id"):
            return False, "container id differs from docker run output"
        state["inspected_id"] = out.strip()
    elif capture == "inspect_label":
        if out.strip() != target.nonce:
            return False, "container label nonce mismatch"
    elif capture == "identity":
        ident = tgt.parse_identity(out)
        bound = target.bind_cluster(state["inspected_id"], ident["system_identifier"])
        tgt.verify_observed(bound, {"database": ident["database"], "socket_dir": str(bound.socket_dir),
                                    "owner_id": bound.owner_id, "bot_id": bound.bot_id, "label_nonce": target.nonce,
                                    "container_id": state["inspected_id"], "system_identifier": ident["system_identifier"],
                                    "compose_project": bound.compose_project})
        state["target"] = bound
        write_identity(bound)
    return True, "ok"


def write_identity(target):
    path = target.state_dir / IDENTITY_FILE
    path.parent.mkdir(mode=0o700, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as handle:
        json.dump({"container_id": target.container_id, "system_identifier": target.system_identifier,
                   "nonce": target.nonce}, handle)
    return path


def load_identity(root, nonce):
    """Rebuild a bound target from the identity file written by execute() (used by the in-plan suite step)."""
    target = tgt.Target.create(Path(root), nonce, env={})
    data = json.loads((target.state_dir / IDENTITY_FILE).read_text())
    tgt.refuse(data.get("nonce") != nonce, "identity file belongs to another nonce")
    return target.bind_cluster(data["container_id"], data["system_identifier"])


def cleanup(target, run):
    """Label-scoped cleanup with before/after inventory. `run(argv)` returns stdout text (injected; docker in prod).

    The nonce is validated before any command. Containers are removed with `docker rm -f` (never -v); volumes and
    networks are removed only after inspecting each one's OWN label."""
    tgt.refuse(not isinstance(target.nonce, str) or not tgt.NONCE.fullmatch(target.nonce), "cleanup refused: bad nonce")
    flt = ["--filter", f"label={tgt.LABEL}={target.nonce}", "-q"]
    kinds = (("container", ["docker", "container", "ls", "-a", "--no-trunc", *flt],
              ["docker", "inspect", "-f", "{{index .Config.Labels \"" + tgt.LABEL + "\"}}"], ["docker", "rm", "-f"]),
             ("volume", ["docker", "volume", "ls", *flt],
              ["docker", "volume", "inspect", "-f", "{{index .Labels \"" + tgt.LABEL + "\"}}"], ["docker", "volume", "rm"]),
             ("network", ["docker", "network", "ls", *flt],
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
