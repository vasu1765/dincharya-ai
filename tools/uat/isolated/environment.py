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
import stat
import subprocess
import tempfile

from . import target as tgt

REPO = Path(__file__).resolve().parents[3]
GATE_ENV, ALLOW_ENV, ALLOW_VALUE = "UAT_ISOLATED_PLAN_SHA256", "UAT_ISOLATED_ALLOW", "disposable-only"
EXIT_REFUSED, EXIT_BLOCKED = 64, 65
NONCE_T, ROOT_T, REPO_T, CID_T, SYSID_T, CAND_T = "{NONCE}", "{ROOT}", "{REPO}", "{CID}", "{SYSID}", "{CANDIDATE}"
DAEMON_ID = "44c1ef83-c50e-4ecc-8f19-4b112bc40f29"  # docker daemon pin copied from tests/native_fresh_recovery.sh
CONTAINER = f"dincharya-uat-isolated-{NONCE_T}"
SMOKE_CONTAINER = f"dincharya-uat-isolated-{NONCE_T}-smoke"
LABEL_ARG = f"{tgt.LABEL}={NONCE_T}"
DB = tgt.DB_NAME
BOUNDS = {"memory": "512m", "cpus": "1", "pids_limit": 128, "tmpfs_data": "/var/lib/postgresql/data:rw,size=384m",
          "workers": 1, "start_timeout_s": 60, "migration_step_timeout_s": 120, "suite_timeout_s": 300,
          "cleanup_timeout_s": 60, "total_runtime_s": 900}
UNVERIFIED_ASSUMPTIONS = (
    "SOCKET-OWNERSHIP: container user/permissions for the bind-mounted test-owned socket directory are unverified "
    "(no docker execution is permitted); the first authorized execution must confirm them.",
    "RELEASE-BOOTSTRAP: the base 0001..0032 + release chain is applied exactly as pinned; whether the chain needs "
    "additional attended state (authority fences, runtime custody) is unverified until the first native run.",
    "RUNTIME-CUSTODY: the journal runtime custody binding of tests/native_recovery_receipt.py is not wired into PgHarness; "
    "if the release schema requires it the smoke reports blocked, never pass.",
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
    return ["docker", "exec", "-i", CID_T, "psql", "-X", "-q", "-v", "ON_ERROR_STOP=1", "-U", "postgres",
            "-h", "/var/run/postgresql", "-d", DB, *extra]




IDENTITY_SQL = ("SELECT current_database()||'|'||(SELECT system_identifier::text FROM pg_control_system())||'|'||"
                "current_setting('unix_socket_directories')||'|'||(to_regnamespace('beta') IS NULL)::text||'|'||"
                "(SELECT count(*) FROM pg_database WHERE datname NOT IN ('postgres','template0','template1','" + DB + "'))::text")
SMOKE_MODULE = "tools.uat.isolated.native_smoke"


def _pg_run_argv():
    return ["docker", "run", "-d", "--pull", "never", "--network", "none", "--name", CONTAINER,
            "--label", LABEL_ARG, "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--memory", BOUNDS["memory"], "--cpus", BOUNDS["cpus"], "--pids-limit", str(BOUNDS["pids_limit"]),
            "--tmpfs", BOUNDS["tmpfs_data"], "--tmpfs", "/tmp:mode=1777,size=32m,nosuid,nodev,noexec",
            "--mount", f"type=bind,src={ROOT_T}/sock,dst=/var/run/postgresql",
            "-e", "POSTGRES_HOST_AUTH_METHOD=trust", "-e", f"POSTGRES_DB={DB}",
            tgt.PG_IMAGE, "-c", "listen_addresses="]


def _smoke_argv(mode):
    """Harness inside the pinned app image, repository mounted read-only (pattern of tests/native_fresh_recovery.sh)."""
    return ["docker", "run", "--rm", "--name", SMOKE_CONTAINER, "--network", "none", "--pull", "never", "--read-only",
            "--user", "0:0", "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--label", LABEL_ARG,
            "--memory", BOUNDS["memory"], "--cpus", BOUNDS["cpus"], "--pids-limit", str(BOUNDS["pids_limit"]),
            "--tmpfs", "/tmp:mode=1777,size=64m,nosuid,nodev,noexec",
            "--mount", f"type=bind,src={ROOT_T}/sock,dst=/var/run/postgresql",
            "--mount", f"type=bind,src={REPO_T},dst=/repo,readonly", "-w", "/repo",
            "-e", "PYTHONPATH=/repo", "-e", "PYTHONDONTWRITEBYTECODE=1",
            "--entrypoint", "python", tgt.APP_IMAGE, "-B", "-m", SMOKE_MODULE, mode,
            "--nonce", NONCE_T, "--expect-database", DB, "--expect-system-identifier", SYSID_T,
            "--owner-id", str(tgt.SYNTHETIC_OWNER), "--bot-id", str(tgt.SYNTHETIC_BOT)]


def build_plan(repo=REPO, mode="smoke"):
    """mode 'smoke' is the minimal executable journey; 'functional' is a DRAFT (same harness, not authorized)."""
    base, chain, routers = base_migrations(repo), release_chain(repo), router_functions(repo)
    steps = [
        {"id": "daemon-check", "argv": ["docker", "info", "--format", "{{.ID}}"], "timeout_s": 30, "expect_stdout": DAEMON_ID},
        {"id": "image-check-pg", "argv": ["docker", "image", "inspect", "-f", "{{.Id}}", tgt.PG_IMAGE], "timeout_s": 30,
         "expect_stdout": tgt.PG_IMAGE},
        {"id": "image-check-app", "argv": ["docker", "image", "inspect", "-f", "{{.Id}}", tgt.APP_IMAGE], "timeout_s": 30,
         "expect_stdout": tgt.APP_IMAGE},
        {"id": "candidate-revision", "argv": ["git", "-C", REPO_T, "rev-parse", "HEAD"], "timeout_s": 30, "expect_stdout": CAND_T},
        {"id": "candidate-clean", "argv": ["git", "-C", REPO_T, "status", "--porcelain", "--untracked-files=no"],
         "timeout_s": 30, "expect_stdout": ""},
        {"id": "inventory-before", "argv": docker_resource_listings(), "timeout_s": 30, "expect_empty": True},
        {"id": "start-postgres", "timeout_s": BOUNDS["start_timeout_s"], "capture": "container_id", "argv": _pg_run_argv()},
        {"id": "inspect-id", "timeout_s": 30, "capture": "inspect_id", "argv": [
            "docker", "inspect", "-f", "{{.Id}}", CONTAINER]},
        {"id": "inspect-container", "timeout_s": 30, "capture": "inspect_json", "argv": ["docker", "inspect", CID_T]},
        {"id": "socket-check", "internal": "socket"},
        {"id": "wait-ready", "timeout_s": BOUNDS["start_timeout_s"], "retries": 30,
         "argv": ["docker", "exec", CID_T, "pg_isready", "-h", "/var/run/postgresql", "-d", DB]},
        {"id": "identity-check", "timeout_s": 30, "capture": "identity", "argv": psql("-At", "-c", IDENTITY_SQL)},
    ]
    for kind, items in (("base", base), ("release", chain)):
        for name, digest in items:
            steps.append({"id": f"migrate-{kind}-{Path(name).name}", "timeout_s": BOUNDS["migration_step_timeout_s"],
                          "argv": psql("-f", "-"), "stdin_file": name, "stdin_sha256": digest})
    steps.append({"id": "router-function-check", "timeout_s": 30, "argv": psql(
        "-At", "-c", "SELECT bool_and(to_regprocedure(f) IS NOT NULL) FROM unnest(ARRAY[" +
        ",".join("'" + r + "'" for r in routers) + "]::text[]) f"), "expect_stdout": "t"})
    steps += [
        {"id": f"harness-{mode}", "timeout_s": BOUNDS["suite_timeout_s"], "capture": "harness", "argv": _smoke_argv(mode),
         "workers": 1},
        {"id": "label-scoped-cleanup", "internal": "cleanup", "timeout_s": BOUNDS["cleanup_timeout_s"], "procedure":
         "always runs in finally: before/after label inventories; inventory or inspect failure is a failure; container "
         "`docker rm -f` (never -v); volume/network only after inspecting each one's own label"},
    ]
    return {"plan_version": 3, "assignment": "UAT-ISOLATED-02", "mode": mode, "network": "none", "pull": "never",
            "ports": "none", "bounds": BOUNDS, "pins": {"pg_image": tgt.PG_IMAGE, "app_image": tgt.APP_IMAGE, "daemon_id": DAEMON_ID},
            "database": DB, "label": LABEL_ARG, "candidate": CAND_T, "open_decisions": [],
            "unverified_assumptions": list(UNVERIFIED_ASSUMPTIONS), "steps": steps}


def canonical(plan):
    return json.dumps(plan, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def plan_digest(plan):
    """Digest of the TEMPLATE (placeholders for nonce/root/repo/candidate/container id/system identifier)."""
    return sha256(canonical(plan).encode("ascii"))


COMMIT = __import__("re").compile(r"[0-9a-f]{40}")


def approval_digest(plan, candidate):
    """What the owner approves: template digest bound to one immutable candidate commit."""
    tgt.refuse(not COMMIT.fullmatch(str(candidate)), "candidate must be a 40-hex commit")
    return sha256(canonical({"template": plan_digest(plan), "candidate": candidate}).encode("ascii"))


def _sub(value, mapping):
    if isinstance(value, str):
        for key, val in mapping.items():
            value = value.replace(key, val)
        return value
    if isinstance(value, list):
        return [_sub(v, mapping) for v in value]
    if isinstance(value, dict):
        return {k: _sub(v, mapping) for k, v in value.items()}
    return value


def render(plan, target, repo=REPO, candidate=None):
    """Substitute validated values per argv element (never text/JSON replacement); CID/SYSID stay placeholders until
    observed. Rendered-plan digest = sha256(canonical(render(...))): recorded in the evidence, never approved blindly."""
    tgt.refuse(not tgt.NONCE.fullmatch(str(target.nonce)), "nonce is empty or malformed")
    tgt.refuse(not tgt.SAFE_PATH.fullmatch(str(target.root)), "root contains unsafe characters")
    tgt.refuse(not tgt.SAFE_PATH.fullmatch(str(repo)) or tgt.path_forbidden(repo), "repository path unsafe or forbidden")
    target.validate_paths()
    mapping = {NONCE_T: target.nonce, ROOT_T: str(target.root), REPO_T: str(repo), CAND_T: str(candidate or "")}
    rendered = _sub(plan, mapping)
    for old, new in zip(plan["steps"], rendered["steps"]):
        if old.get("argv") and all(isinstance(a, str) for a in old["argv"]):
            tgt.refuse(len(old["argv"]) != len(new["argv"]), "rendering changed an argument count")
    return rendered


def rendered_digest(plan, target, repo=REPO, candidate=None):
    return plan_digest(render(plan, target, repo, candidate))


def gate(env, plan, candidate=None):
    """Two-factor gate: UAT_ISOLATED_ALLOW=disposable-only AND UAT_ISOLATED_PLAN_SHA256 == approval digest."""
    if env.get(ALLOW_ENV) != ALLOW_VALUE:
        return f"{ALLOW_ENV} must equal {ALLOW_VALUE}"
    try:
        wanted = approval_digest(plan, candidate)
    except tgt.TargetRefused as exc:
        return str(exc)
    if env.get(GATE_ENV) != wanted:
        return f"{GATE_ENV} must equal the approved digest for this candidate"
    return None


def observe_container(doc, target, cid):
    """Independent observation of the container: refuses anything but the planned isolation. Returns the observed socket dir."""
    tgt.refuse(not isinstance(doc, list) or len(doc) != 1 or not isinstance(doc[0], dict), "docker inspect output malformed")
    d = doc[0]
    host, conf, state = d.get("HostConfig") or {}, d.get("Config") or {}, d.get("State") or {}
    labels = conf.get("Labels") or {}
    tgt.refuse(d.get("Id") != cid, "container id differs from the recorded id")
    tgt.refuse(labels.get(tgt.LABEL) != target.nonce, "container label nonce mismatch")
    tgt.refuse(any(k.startswith("com.docker.compose") for k in labels), "container is compose-managed")
    tgt.refuse(host.get("NetworkMode") != "none", "container network is not none")
    ports = (d.get("NetworkSettings") or {}).get("Ports") or {}
    tgt.refuse(any(ports.values()) or host.get("PortBindings"), "container publishes ports")
    tgt.refuse(host.get("Privileged") or host.get("ReadonlyRootfs") is not True, "container not read-only/unprivileged")
    tgt.refuse(d.get("Image") != tgt.PG_IMAGE, "container image is not the pinned digest")
    tgt.refuse(state.get("Running") is not True, "container is not running")
    binds = [m for m in d.get("Mounts") or [] if m.get("Type") == "bind"]
    tgt.refuse(len(binds) != 1 or len(d.get("Mounts") or []) != 1, "unexpected mounts")
    mount = binds[0]
    tgt.refuse(mount.get("Destination") != "/var/run/postgresql" or mount.get("RW") is not True, "socket mount mismatch")
    tgt.refuse(Path(os.path.realpath(mount.get("Source", ""))) != Path(os.path.realpath(target.socket_dir)),
               "socket mount source is not the test-owned socket directory")
    return str(target.socket_dir)


def check_socket(target, lstat=os.lstat):
    st = lstat(target.socket_path())
    tgt.refuse(stat.S_ISLNK(st.st_mode) or not stat.S_ISSOCK(st.st_mode), "PostgreSQL socket is missing, a symlink or not a socket")


def execute(plan, env, target=None, run=None, repo=REPO, candidate=None, sleep=lambda s: None, lstat=os.lstat):
    """Run the plan through the injected `run(argv, *, timeout, stdin=None) -> (rc, stdout)`.

    Refuses (64) without the gate, a target and a runner. Every post-start operation is bound to the OBSERVED immutable
    container id (never the name). Migration bytes are read once, hashed and the same bytes are piped. Cleanup always
    runs in `finally`; failed inventory is a failure."""
    reason = gate(env, plan, candidate)
    if reason:
        return EXIT_REFUSED, {"refused": reason}
    if target is None or run is None:
        return EXIT_REFUSED, {"refused": "a validated target and a command runner are required"}
    try:
        rendered = render(plan, target, repo, candidate)
    except tgt.TargetRefused as exc:
        return EXIT_REFUSED, {"refused": str(exc)}
    log, state, code = [], {"target": target, "lstat": lstat}, 0
    try:
        for step in rendered["steps"]:
            if step.get("internal") == "cleanup":
                continue
            ok, detail = _run_step(step, state, run, repo, sleep)
            log.append({"step": step["id"], "ok": ok, "detail": detail})
            if not ok:
                code = 1
                break
    except (tgt.TargetRefused, OSError, ValueError, KeyError) as exc:
        log.append({"step": "exception", "ok": False, "detail": f"{type(exc).__name__}: {exc}"})
        code = 1
    finally:
        cleanup_report = cleanup(target, run)
    if not cleanup_report["clean"]:
        code = 1
    return code, {"log": log, "cleanup": cleanup_report, "rendered_digest": plan_digest(rendered),
                  "harness": state.get("harness")}


def _bound(argv, state):
    """After the container id is observed, no command may address the container by name; placeholders are filled."""
    cid, sysid = state.get("cid"), state.get("sysid")
    mapping = {}
    if cid:
        mapping[CID_T] = cid
    if sysid:
        mapping[SYSID_T] = sysid
    out = [_sub(a, mapping) for a in argv]
    tgt.refuse(any(CID_T in a or SYSID_T in a for a in out), "operation issued before the cluster identity was observed")
    if cid:
        name = f"dincharya-uat-isolated-{state['target'].nonce}"
        tgt.refuse(any(a == name for a in out), "operation addresses the container by name, not the observed id")
    return out


def _run_step(step, state, run, repo, sleep):
    internal = step.get("internal")
    if internal == "socket":
        check_socket(state["target"], state["lstat"])
        return True, "socket is a real socket under the test root"
    argv, tries = step["argv"], 1 + step.get("retries", 0)
    if argv and isinstance(argv[0], list):  # independent listing commands
        for one in argv:
            rc, out = run(one, timeout=step["timeout_s"], stdin=None)
            if rc != 0:
                return False, f"rc={rc}"
            if step.get("expect_empty") and out.strip():
                return False, "pre-existing labelled resources present"
        return True, "ok"
    argv = _bound(argv, state)
    stdin = None
    if step.get("stdin_file"):
        data = (Path(repo) / step["stdin_file"]).read_bytes()  # read ONCE: these exact bytes are verified and executed
        if sha256(data) != step["stdin_sha256"]:
            return False, "migration bytes differ from the pinned digest"
        stdin = data
    for _ in range(tries):
        rc, out = run(argv, timeout=step["timeout_s"], stdin=stdin)
        if rc == 0:
            break
        sleep(1)
    else:
        return False, f"rc={rc}"
    if "expect_stdout" in step and out.strip() != step["expect_stdout"]:
        return False, f"unexpected output {out.strip()[:40]!r}"
    capture, target = step.get("capture"), state["target"]
    if capture == "container_id":
        tgt.refuse(not tgt.CONTAINER_ID.fullmatch(out.strip()), "docker run did not return a full container id")
        state["run_id"] = out.strip()
    elif capture == "inspect_id":
        if out.strip() != state.get("run_id"):
            return False, "container id differs from docker run output"
        state["cid"] = out.strip()
    elif capture == "inspect_json":
        state["observed_socket_dir"] = observe_container(json.loads(out), target, state["cid"])
    elif capture == "identity":
        parts = out.strip().split("|")
        tgt.refuse(len(parts) != 5, "identity output malformed")
        db, sysid, sockdirs, beta_absent, others = parts
        tgt.refuse(db != DB or sockdirs != "/var/run/postgresql" or beta_absent != "true" or others != "0",
                   "cluster is not fresh/expected (database, socket dirs, beta schema or extra databases)")
        bound = target.bind_cluster(state["cid"], sysid)
        tgt.verify_observed(bound, {"database": db, "socket_dir": state["observed_socket_dir"], "owner_id": bound.owner_id,
                                    "bot_id": bound.bot_id, "label_nonce": target.nonce, "container_id": state["cid"],
                                    "system_identifier": sysid, "compose_project": bound.compose_project})
        state["target"], state["sysid"] = bound, sysid
        write_identity(bound)
    elif capture == "harness":
        lines = [x for x in out.strip().splitlines() if x.startswith("{")]
        tgt.refuse(not lines, "harness produced no JSON result")
        result = json.loads(lines[-1])
        state["harness"] = result
        bad = [r["id"] for r in result.get("results", []) if r.get("outcome") != "pass"]
        if bad or not result.get("results"):
            return False, f"harness outcomes not all pass: {bad[:5]}"
    return True, "ok"


def write_identity(target):
    """Evidence only (never trusted as observation): atomic, exclusive, owner-only; symlinks refused."""
    state_dir = target.state_dir
    tgt.refuse(state_dir.is_symlink() or not state_dir.is_dir(), "state directory missing or a symlink")
    final = state_dir / IDENTITY_FILE
    tgt.refuse(final.is_symlink(), "identity file is a symlink")
    temp = state_dir / f".{IDENTITY_FILE}.{os.getpid()}.tmp"
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, "w") as handle:
            json.dump({"container_id": target.container_id, "system_identifier": target.system_identifier,
                       "nonce": target.nonce}, handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, final)
    except BaseException:
        if temp.exists():
            temp.unlink()
        raise
    return final


def read_identity_hint(root, nonce):
    """A HINT only: never sufficient to bind a target (a fresh observation is required). Symlinks are refused."""
    path = Path(root) / "state" / IDENTITY_FILE
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)  # raises on a symlink: never opened
    with os.fdopen(fd) as handle:
        info = os.fstat(handle.fileno())
        tgt.refuse(not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077
                   or info.st_size > 4096, "identity file is not a private regular file")
        data = json.load(handle)
    tgt.refuse(data.get("nonce") != nonce, "identity file belongs to another nonce")
    return data


def cleanup(target, run):
    """Label-scoped cleanup with before/after inventory. `run(argv, *, timeout, stdin=None) -> (rc, stdout)`.

    Nonce validated before any command. Containers: `docker rm -f` (never -v). Volumes/networks only after inspecting
    each one's OWN label. Any listing, inspect or removal failure marks the cleanup as failed (clean=False)."""
    tgt.refuse(not isinstance(target.nonce, str) or not tgt.NONCE.fullmatch(target.nonce), "cleanup refused: bad nonce")
    flt = ["--filter", f"label={tgt.LABEL}={target.nonce}", "-q"]
    kinds = (("container", ["docker", "container", "ls", "-a", "--no-trunc", *flt],
              ["docker", "inspect", "-f", "{{index .Config.Labels \"" + tgt.LABEL + "\"}}"], ["docker", "rm", "-f"]),
             ("volume", ["docker", "volume", "ls", *flt],
              ["docker", "volume", "inspect", "-f", "{{index .Labels \"" + tgt.LABEL + "\"}}"], ["docker", "volume", "rm"]),
             ("network", ["docker", "network", "ls", *flt],
              ["docker", "network", "inspect", "-f", "{{index .Labels \"" + tgt.LABEL + "\"}}"], ["docker", "network", "rm"]))
    before, removed, skipped, errors = {}, [], [], []
    timeout = BOUNDS["cleanup_timeout_s"]

    def call(argv, what):
        rc, out = run(argv, timeout=timeout, stdin=None)
        if rc != 0:
            errors.append(f"{what} failed rc={rc}")
        return rc, out

    for kind, listing, inspect, remove in kinds:
        rc, out = call(listing, f"{kind} listing")
        ids = out.split() if rc == 0 else []
        before[kind] = list(ids)
        for resource in ids:
            rc, label = call(inspect + [resource], f"{kind} inspect")
            if rc == 0 and label.strip() == target.nonce:
                if call(remove + [resource], f"{kind} removal")[0] == 0:
                    removed.append((kind, resource))
            else:
                skipped.append((kind, resource))
    after = {}
    for kind, listing, _, _ in kinds:
        rc, out = call(listing, f"{kind} final inventory")
        after[kind] = out.split() if rc == 0 else ["<inventory-failed>"]
    return {"nonce": target.nonce, "before": before, "after": after, "removed": removed, "skipped_foreign": skipped,
            "errors": errors, "clean": not errors and not any(after.values())}


class SubprocessRunner:
    """The production command runner: argv lists only, no shell, minimal environment, hard timeouts."""

    def __init__(self, env=None):
        self.env = env or {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "DOCKER_CONFIG")}

    def __call__(self, argv, *, timeout, stdin=None):
        try:
            done = subprocess.run(argv, input=stdin, capture_output=True, timeout=timeout, env=self.env, shell=False)
        except subprocess.TimeoutExpired:
            return 124, ""
        return done.returncode, done.stdout.decode("utf-8", "replace")
