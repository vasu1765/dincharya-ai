"""Digest-bound launcher for the isolated PostgreSQL smoke."""
from contextlib import contextmanager
import hashlib
import io
import json
import os
import re
from pathlib import Path
import runpy
import sys
import stat
import subprocess
import tarfile
import time

from . import target as tgt, worker_source

REPO = Path(__file__).resolve().parents[3]
GATE_ENV, ALLOW_ENV, ALLOW_VALUE = "UAT_ISOLATED_PLAN_SHA256", "UAT_ISOLATED_ALLOW", "disposable-only"
EXIT_REFUSED, EXIT_BLOCKED = 64, 65
NONCE_T, ROOT_T, REPO_T, CID_T, SYSID_T, CAND_T = "{NONCE}", "{ROOT}", "{REPO}", "{CID}", "{SYSID}", "{CANDIDATE}"
DAEMON_ID = "44c1ef83-c50e-4ecc-8f19-4b112bc40f29"  # docker daemon pin copied from tests/native_fresh_recovery.sh
CONTAINER = f"dincharya-uat-isolated-{NONCE_T}"
APP_CID_T = "{APP_CID}"
SMOKE_CONTAINER = f"dincharya-uat-isolated-{NONCE_T}-smoke"
LABEL_ARG = f"{tgt.LABEL}={NONCE_T}"
DB = tgt.DB_NAME
BOUNDS = {"memory": "512m", "cpus": "1", "pids_limit": 128,
          "workers": 1, "start_timeout_s": 60, "migration_step_timeout_s": 120, "suite_timeout_s": 300,
          "cleanup_timeout_s": 60, "total_runtime_s": 900}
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
    """Use the reviewed Stage 1 bootstrap manifest, including all 32 base files."""
    pin_path = Path(repo, rehearsal(repo)["PINS"])
    files = []
    for line in pin_path.read_text().splitlines():
        if not line or line.startswith("#"):
            continue
        number, kind, digest, name = line.split("\t")
        if len(files) == 32:
            break
        position = len(files) + 1
        tgt.refuse(number != f"{position:02d}" or kind != "personal"
                   or not re.fullmatch(fr"{position:04d}_[a-z0-9_]+\.sql", name)
                   or not re.fullmatch(r"[0-9a-f]{64}", digest), "base migration pin invalid")
        path = f"database/personal/{name}"
        tgt.refuse(sha256(Path(repo, path).read_bytes()) != digest, "base migration differs from reviewed pin")
        files.append((path, digest))
    tgt.refuse(len(files) != 32, "incomplete base migration chain")
    return files


def release_chain(repo=REPO):
    """Reuse the existing ordering and pin check (0033, e0034_00..09, e0035_00..09); returns (repo-relative path, sha)."""
    out = []
    for name, digest, _ in rehearsal(repo)["release_chain"](Path(repo)):
        folder = ("database/personal" if name.startswith("0033_") else "database/experimental/stage1/migration"
                  if name.startswith("e0034_") else "database/experimental/unified")
        out.append((f"{folder}/{name}", digest))
    return out


def pinned_files(repo, directory, manifest, names):
    entries = [line.split("  ", 1) for line in Path(repo,directory,manifest).read_text().splitlines()]
    tgt.refuse([entry[1] for entry in entries if len(entry)==2] != list(names) or len(entries)!=len(names),
               "Gregorian candidate sequence differs")
    result = []
    for digest,name in entries:
        path = f"{directory}/{name}"
        tgt.refuse(not re.fullmatch(r"[0-9a-f]{64}",digest) or sha256(Path(repo,path).read_bytes())!=digest,
                   "Gregorian candidate pin differs")
        result.append((path,digest))
    return result


def migration_phases(repo, *, final_schema):
    phases = [("base", base_migrations(repo)), ("release", release_chain(repo))]
    if final_schema:
        gregorian = pinned_files(repo, "database/experimental/gregorian", "MANIFEST.sha256",
                                 ("e0036_00_gregorian_recurrence.sql", "e0036_01_occurrence_exceptions.sql"))
        lunar = pinned_files(repo, "database/experimental/panchang", "MANIFEST.sha256",
                             ("e0037_00_lunar_profile_windows.sql",))
        phases.extend((("gregorian", gregorian), ("lunar", lunar)))
        paths = [path for _, files in phases for path, _ in files]
        tgt.refuse(len(paths) != 56 or len(set(paths)) != 56, "incomplete migration chain")
    return phases


def migration_inputs(phases):
    return [{"path": path, "sha256": pin} for _, files in phases for path, pin in files]


def docker_resource_listings():
    """Label-scoped inventory commands (containers, volumes, networks); never unscoped."""
    flt = ["--filter", f"label={LABEL_ARG}", "-q"]
    return [["docker", "container", "ls", "-a", "--no-trunc", *flt], ["docker", "volume", "ls", *flt],
            ["docker", "network", "ls", *flt]]


def psql(*extra):
    return ["docker", "exec", "-i", CID_T, "psql", "-X", "-q", "-v", "ON_ERROR_STOP=1", "-U", "postgres",
            "-h", "/var/run/postgresql", "-d", DB, *extra]




SOCKET = "/var/run/postgresql"
SOCKET_MOUNTINFO_ALIAS = "/run/postgresql"
DATA = "/var/lib/postgresql/data"
PG_TMPFS = {DATA: "rw,size=384m,nosuid,nodev", "/tmp": "mode=1777,size=32m,nosuid,nodev,noexec"}
APP_TMPFS = {"/tmp": "mode=1777,size=64m,nosuid,nodev,noexec"}
PG_ENV = {"POSTGRES_HOST_AUTH_METHOD": "trust", "POSTGRES_DB": DB}
APP_ENV = {"PYTHONPATH": "/repo", "PYTHONDONTWRITEBYTECODE": "1"}
SMOKE_MODULE = "tools.uat.isolated.native_smoke"
FUNCTIONAL_MODE = "civil-functional"
CIVIL_MANIFEST = "civil-functional-manifest-v2.json"
WORKER_MODE = "civil-worker"
WORKER_PRE_SEND_MODE = "civil-worker-pre-send"
WORKER_UNKNOWN_MODE = "civil-worker-unknown"
WORKER_SOURCE_MODE = "worker-source"
WORKER_RESTART_MODE = "civil-worker-restart"
WORKER_EXPIRY_MODE = "civil-worker-expiry"
WORKER_MODES = (WORKER_MODE, WORKER_PRE_SEND_MODE, WORKER_UNKNOWN_MODE, WORKER_RESTART_MODE, WORKER_EXPIRY_MODE)
LUNAR_MODE = "lunar-functional"
L1_MODES = (FUNCTIONAL_MODE, *WORKER_MODES, WORKER_SOURCE_MODE, LUNAR_MODE)
NATIVE_MODES = ("smoke", *L1_MODES)
FUNCTIONAL_MODES = (FUNCTIONAL_MODE, *WORKER_MODES)
WORKER_ARCHIVE_LIMIT = 1024 * 1024
WORKER_ARCHIVE_NAME = "civil-worker.pgcustom"
WORKER_STATE = f"{ROOT_T}/state"
OPENSSL = "/usr/bin/openssl"
OPENSSL_VERSION = re.compile(r"OpenSSL (?P<major>[0-9]+)\.[0-9]+\.[0-9]+(?:\s[^\n]*)?")


def worker_manifest_name(mode):
    return "worker-functional-manifest.json" if mode == WORKER_MODE else f"{mode}-manifest.json"

IDENTITY_SQL = ("SELECT current_database()||'|'||(SELECT system_identifier::text FROM pg_control_system())||'|'||"
                "current_setting('unix_socket_directories')||'|'||(to_regnamespace('beta') IS NULL)::text||'|'||"
                "(SELECT count(*) FROM pg_database WHERE datname NOT IN ('postgres','template0','template1','" + DB + "'))"
                "||'|'||(inet_server_addr() IS NULL AND current_setting('listen_addresses')='')::text||'|'||current_setting('server_version_num')")


def _create_argv(role):
    pg = role == "pg"
    tmpfs, env = (PG_TMPFS, PG_ENV) if pg else (APP_TMPFS, APP_ENV)
    argv = ["docker", "create", "--pull", "never", "--network", "none",
            "--name", CONTAINER if pg else SMOKE_CONTAINER, "--label", LABEL_ARG,
            "--read-only", "--security-opt", "no-new-privileges", "--memory", BOUNDS["memory"],
            "--cpus", BOUNDS["cpus"], "--pids-limit", str(BOUNDS["pids_limit"])]
    for path, options in tmpfs.items():
        argv.extend(("--tmpfs", f"{path}:{options}"))
    argv.extend(("--mount", f"type=bind,src={ROOT_T}/sock,dst={SOCKET}" + ("" if pg else ",readonly")))
    for name, value in env.items():
        argv.extend(("-e", f"{name}={value}"))
    if pg:
        # The pinned PG entrypoint sets the socket owner and drops to postgres.
        return argv + [tgt.PG_IMAGE, "-c", "listen_addresses=", "-c", f"unix_socket_directories={SOCKET}"]
    return argv + ["--mount", f"type=bind,src={REPO_T},dst=/repo,readonly", "-w", "/repo",
                   "--user", "0:0", "--cap-drop", "ALL", "--entrypoint", "sleep", tgt.APP_IMAGE, "infinity"]


def _smoke_argv(mode, manifest):
    module = {LUNAR_MODE: "tools.uat.isolated.native_lunar"}.get(
        mode, "tools.uat.isolated.native_functional" if mode in FUNCTIONAL_MODES else SMOKE_MODULE)
    argv = ["docker", "exec", APP_CID_T, "python", "-B", "-m", module, mode,
            "--nonce", NONCE_T, "--expect-database", DB, "--expect-system-identifier", SYSID_T,
            "--owner-id", str(tgt.SYNTHETIC_OWNER), "--bot-id", str(tgt.SYNTHETIC_BOT)]
    if mode == LUNAR_MODE:
        argv.extend(("--fixture-index-sha256", manifest.get("fixture_index_sha256") or "unavailable"))
    if mode in WORKER_MODES:
        argv.insert(2, "-i")
        argv.extend(("--history-sha256", manifest.get("worker_history_sha256") or "unavailable",
                     "--raw-archive-sha256", manifest.get("worker_archive_sha256") or "unavailable",
                     "--candidate", CAND_T))
    return argv


def worker_archive_steps():
    root = WORKER_STATE
    cert, key, cms = (f"{root}/{name}" for name in ("fixture.crt", "fixture.key", "fixture.cms"))
    return [
        {"id": "worker-archive-recipient", "argv": [OPENSSL, "req", "-x509", "-newkey", "rsa:3072",
            "-nodes", "-days", "1", "-subj", "/CN=Dincharya isolated worker fixture", "-keyout", key, "-out", cert]},
        {"id": "worker-archive-encrypt", "argv": [OPENSSL, "cms", "-encrypt", "-binary", "-aes-256-gcm",
            "-outform", "DER", "-in", f"{root}/fixture-input", "-out", cms, cert]},
        {"id": "worker-archive-decrypt", "argv": [OPENSSL, "cms", "-decrypt", "-binary", "-inform", "DER",
            "-in", cms, "-recip", cert, "-inkey", key, "-out", f"{root}/fixture-restored"]},
        {"id": "worker-archive-toc", "argv": ["docker", "exec", "-i", CID_T, "pg_restore", "--list"],
         "capture": "worker-archive-toc", "stdin_worker": "fixture-restored"},
        {"id": "worker-archive-restore", "argv": ["docker", "exec", "-i", CID_T, "pg_restore",
            "--data-only", "--no-owner", "--no-privileges", "--single-transaction", "--exit-on-error",
            "--no-password", "-U", "postgres", "-h", SOCKET, "-d", DB], "stdin_worker": "fixture-restored"},
    ]


def worker_source_steps(seed_sha):
    parked = ("SELECT NOT EXISTS(SELECT FROM pg_roles WHERE rolname IN ('personal_gateway','personal_worker') "
              "AND rolcanlogin) AND NOT EXISTS(SELECT FROM pg_stat_activity WHERE datname=current_database() "
              "AND usename IN ('personal_gateway','personal_worker'))")
    return [
        {"id": "worker-source-migration-rows", "argv": psql("-w", "-c", worker_source.unseeded_tables_sql())},
        {"id": "worker-source-seed", "argv": psql("-w", "-f", "-"),
         "stdin_file": worker_source.SEED, "stdin_sha256": seed_sha},
        {"id": "worker-source-parked", "argv": psql("-w", "-At", "-c", parked), "expect_stdout": "t"},
        {"id": "worker-source-baseline", "argv": ["docker", "exec", CID_T, "psql", "-X", "-w", "-At",
            "-v", "ON_ERROR_STOP=1", "-U", "personal_backup", "-h", SOCKET, "-d", DB,
            "-c", "SELECT beta.cutover_baseline()"], "capture": "worker-source-baseline"},
        {"id": "worker-source-dump", "argv": ["docker", "exec", CID_T, "pg_dump", "--no-password",
            "--format=custom", "--data-only", "--schema=beta", "-U", "postgres", "-h", SOCKET, "-d", DB,
            *(f"--exclude-table-data={name}" for name in worker_source.MIGRATION_SEEDED)],
         "capture": "worker-source-archive"},
        {"id": "worker-source-toc", "argv": ["docker", "exec", "-i", CID_T, "pg_restore", "--list"],
         "capture": "worker-source-toc", "stdin_worker": "source-dump"},
        {"id": "worker-source-sql", "argv": ["docker", "exec", "-i", CID_T, "pg_restore", "--data-only",
            "--no-owner", "--no-privileges", "--file=-"],
         "capture": "worker-source-sql", "stdin_worker": "source-dump"},
    ]


def build_plan(repo=REPO, mode="smoke", *, worker_archive_sha256=None, worker_history_sha256=None):
    final_schema = mode in L1_MODES
    phases = migration_phases(repo, final_schema=final_schema)
    schema_pin = {"migration_chain_sha256": plan_digest(migration_inputs(phases))} if final_schema else {}
    manifest = {}
    if mode == FUNCTIONAL_MODE:
        before, after = pinned_files(repo, "tools/uat/isolated/fixtures", "gregorian-upgrade.sha256",
                                     ("gregorian-upgrade-before.sql", "gregorian-upgrade-after.sql"))
        base, release, gregorian, lunar = phases
        phases = [base, release, ("fixture-before", [before]), gregorian, ("fixture-after", [after]), lunar]
        raw = Path(repo, "tools/uat/isolated", CIVIL_MANIFEST).read_bytes()
        manifest = {"case_manifest_sha256":sha256(raw),"mandatory_cases":json.loads(raw)[mode]["cases"]}
    elif mode == LUNAR_MODE:
        from . import lunar_fixture

        manifest = lunar_fixture.plan_inputs(Path(repo))
    elif mode in WORKER_MODES:
        raw = Path(repo, "tools/uat/isolated", worker_manifest_name(mode)).read_bytes()
        manifest = {"case_manifest_sha256": sha256(raw), "mandatory_cases": json.loads(raw)[mode]["cases"],
                    "worker_archive_sha256": worker_archive_sha256, "worker_history_sha256": worker_history_sha256,
                    "worker_openssl": {"path": OPENSSL, "version_minimum": "3.0.0"}}
        if not all(isinstance(pin, str) and re.fullmatch(r"[0-9a-f]{64}", pin)
                   for pin in (worker_archive_sha256, worker_history_sha256)):
            manifest["fixture_blocker"] = "reviewed synthetic pg_dump and source history SHA-256 pins required"
    elif mode == WORKER_SOURCE_MODE:
        manifest = {"seed_sha256": sha256(Path(repo, worker_source.SEED).read_bytes()),
                    "excluded_table_data": list(worker_source.MIGRATION_SEEDED),
                    "outputs": [WORKER_ARCHIVE_NAME, worker_source.BASELINE_NAME, worker_source.TOC_NAME,
                                worker_source.SQL_NAME]}
    steps = [
        *([{"id": "worker-openssl-version", "argv": [OPENSSL, "version"], "capture": "worker-openssl"}]
          if mode in WORKER_MODES else []),
        {"id": "daemon-check", "argv": ["docker", "info", "--format", "{{.ID}}"], "expect_stdout": DAEMON_ID},
        *[{"id": f"image-check-{role}", "argv": ["docker", "image", "inspect", image], "image": image, "role": role}
          for role, image in (("pg", tgt.PG_IMAGE), ("app", tgt.APP_IMAGE))
          if role == "pg" or mode != WORKER_SOURCE_MODE],
        {"id": "inventory-before", "internal": "inventory"},
        {"id": "start-postgres", "argv": _create_argv("pg"), "create": "pg"},
        {"id": "wait-ready", "internal": "ready"},
        {"id": "socket-check", "internal": "socket"},
        {"id": "identity-check", "argv": psql("-At", "-c", IDENTITY_SQL), "capture": "identity"},
    ]
    for kind, items in phases:
        for name, digest in items:
            steps.append({"id": f"migrate-{kind}-{Path(name).name}", "timeout_s": BOUNDS["migration_step_timeout_s"],
                          "argv": psql("-f", "-"), "stdin_file": name, "stdin_sha256": digest})
    steps.append({"id": "router-function-check", "argv": psql("-At", "-c", rehearsal(repo)["router_sql"]()),
                  "expect_stdout": "t"})
    if mode == WORKER_SOURCE_MODE:
        steps.extend(worker_source_steps(manifest["seed_sha256"]))
    else:
        steps.extend([
            *(worker_archive_steps() if mode in WORKER_MODES else []),
            {"id": "start-app", "argv": _create_argv("app"), "create": "app"},
            {"id": f"harness-{mode}", "timeout_s": BOUNDS["suite_timeout_s"], "capture": "harness",
             "argv": _smoke_argv(mode, manifest),
             **({"stdin_worker": "fixture.cms"} if mode in WORKER_MODES else {})},
        ])
    steps.append({"id": "owned-cleanup", "internal": "cleanup"})
    assignment = "UAT-FUNCTIONAL-01" if mode in FUNCTIONAL_MODES else "UAT-ISOLATED-03"
    if mode == LUNAR_MODE:
        assignment = "M2-PANCHANG-CLOSURE-01"
    elif mode == WORKER_SOURCE_MODE:
        assignment = "M2-L1-L2-COMPLETION-01-A-SOURCE"
    return {"plan_version": 5, "assignment": assignment, "mode": mode, "network": "none", "pull": "never",
            "ports": "none", "bounds": BOUNDS, "pins": {"pg_image": tgt.PG_IMAGE, "app_image": tgt.APP_IMAGE, "daemon_id": DAEMON_ID},
            "database": DB, "label": LABEL_ARG, "candidate": CAND_T, "open_decisions": [],
            "source": "complete Git tree verified against git archive; export SHA-256 of git ls-tree -r -z; "
                      "0755 export directories inside the private run root; read-only source bind",
            "live_mounts": "exact socket destination with /var/run/postgresql and /run/postgresql equivalent in mountinfo",
            "readiness": "final postgres PID 1 and socket-local SELECT, monotonic 60 seconds",
            "cleanup": "positive ID ledger only; graceful postgres stop; label inventory and immutable ID absence",
            "steps": steps} | schema_pin | manifest


def canonical(plan):
    return json.dumps(plan, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def plan_digest(plan):
    """Digest of the TEMPLATE (placeholders for nonce/root/repo/candidate/container id/system identifier)."""
    return sha256(canonical(plan).encode("ascii"))


COMMIT = re.compile(r"[0-9a-f]{40}")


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
    if plan["mode"] in (LUNAR_MODE, *WORKER_MODES):
        return plan.get("fixture_blocker")
    return None


@contextmanager
def directory(path):
    """Walk every component through no-follow directory handles."""
    path = Path(path)
    tgt.refuse(not path.is_absolute() or ".." in path.parts, "expected an absolute directory")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open("/", flags)
    try:
        for name in path.parts[1:]:
            child = os.open(name, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def write_identity(target):
    """Publish evidence exclusively through the checked state-directory handle."""
    temp = f".{IDENTITY_FILE}.{os.getpid()}.tmp"
    try:
        with directory(target.state_dir) as fd:
            _private(fd)
            if os.path.lexists(f"/proc/self/fd/{fd}/{IDENTITY_FILE}"):
                raise tgt.TargetRefused("identity file already exists")
            file = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd)
            try:
                with os.fdopen(file, "w") as handle:
                    json.dump({"container_id": target.container_id, "system_identifier": target.system_identifier,
                               "nonce": target.nonce}, handle)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.link(temp, IDENTITY_FILE, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
            finally:
                os.unlink(temp, dir_fd=fd)
    except NotADirectoryError as exc:
        raise tgt.TargetRefused("identity directory contains a symlink or non-directory") from exc
    return target.state_dir / IDENTITY_FILE


def _private(fd):
    info = os.fstat(fd)
    tgt.refuse(info.st_uid != os.getuid() or info.st_mode & 0o077, "expected a private owner directory")


def read_identity_hint(root, nonce):
    """Evidence only. A file can never supply the observation used for binding."""
    with directory(Path(root) / "state") as fd:
        _private(fd)
        file = os.open(IDENTITY_FILE, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        with os.fdopen(file) as handle:
            info = os.fstat(handle.fileno())
            tgt.refuse(not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077
                       or info.st_size > 4096, "identity file is not a private regular file")
            data = json.load(handle)
    tgt.refuse(data.get("nonce") != nonce, "identity file belongs to another nonce")
    return data


def _worker_archive_bytes(path, limit=WORKER_ARCHIVE_LIMIT):
    with directory(path.parent) as fd:
        _private(fd)
        file = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        with os.fdopen(file, "rb") as handle:
            info = os.fstat(handle.fileno())
            tgt.refuse(not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077,
                       "worker archive must be a private owned regular file")
            raw = handle.read(limit + 1)
    tgt.refuse(not 1 <= len(raw) <= limit, "worker archive size outside bound")
    return raw


def read_worker_input(path, expected):
    tgt.refuse(path is None or not path.is_absolute() or path.name != WORKER_ARCHIVE_NAME
               or tgt.path_forbidden(path) or not tgt.SAFE_PATH.fullmatch(str(path)),
               "expected a dedicated absolute synthetic worker archive path")
    raw = _worker_archive_bytes(path)
    tgt.refuse(not raw.startswith(b"PGDMP") or sha256(raw) != expected,
               "worker archive format or bytes differ from reviewed pin")
    return raw


def remove_worker_key(target):
    with directory(target.state_dir) as fd:
        _private(fd)
        os.unlink("fixture.key", dir_fd=fd)


def export_source(repo, candidate, destination, run, checkpoint):
    """Extract only regular files whose names, modes and blob IDs match the exact commit tree."""
    def git(*args):
        rc, out = run(["git", "--no-replace-objects", "-C", str(repo), *args], timeout=30)
        tgt.refuse(rc != 0, "candidate source Git command failed")
        return out if isinstance(out, bytes) else out.encode()

    tgt.refuse(not COMMIT.fullmatch(str(candidate)), "candidate must be a full commit")
    tgt.refuse(git("cat-file", "-t", candidate).strip() != b"commit", "candidate is not a commit")
    tree = git("ls-tree", "-r", "-z", candidate)
    entries = {}
    for record in tree.split(b"\0")[:-1]:
        meta, raw_path = record.split(b"\t", 1)
        mode, kind, blob = meta.decode("ascii").split()
        name = raw_path.decode("utf-8")
        tgt.refuse(kind != "blob" or mode not in ("100644", "100755") or name in entries
                   or any(part in ("", ".", "..", ".git") for part in name.split("/")),
                   "candidate contains a non-regular or unsafe tracked path")
        entries[name] = (mode, blob)
    archive = git("archive", "--format=tar", candidate)
    destination.mkdir(mode=0o700)
    directories = {destination}
    seen = set()
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as source:
        for member in source:
            checkpoint()
            if member.isdir():
                continue
            expected = entries.get(member.name)
            tgt.refuse(not member.isfile() or expected is None or member.name in seen, "unexpected archive member")
            data = source.extractfile(member).read()
            blob = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
            mode = "100755" if member.mode & 0o111 else "100644"
            tgt.refuse((mode, blob) != expected, "archive bytes or file mode differ from the commit tree")
            path = destination / member.name
            parent = path.parent
            if parent not in directories:
                parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                while parent not in directories:
                    directories.add(parent)
                    parent = parent.parent
            with path.open("xb") as handle:
                handle.write(data)
            path.chmod(0o555 if mode == "100755" else 0o444)
            seen.add(member.name)
    tgt.refuse(not entries or seen != entries.keys(), "candidate archive is incomplete")
    # The app runs under a different UID with no DAC capabilities.
    for folder in directories:
        checkpoint()
        folder.chmod(0o755)
    return sha256(tree)


class Deadline:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.end = clock() + BOUNDS["total_runtime_s"]
        self.work = self.end - BOUNDS["cleanup_timeout_s"]

    def remaining(self, end):
        remaining = end - self.clock()
        if remaining <= 0:
            raise tgt.TargetRefused("monotonic deadline exhausted")
        return remaining

    def runner(self, run, end):
        def call(argv, *, timeout=30, stdin=None, binary=False):
            return run(argv, timeout=min(timeout, self.remaining(end)), stdin=stdin,
                       **({"binary": True} if binary else {}))
        return call


def _json_object(raw):
    data = json.loads(raw)
    tgt.refuse(not isinstance(data, list) or len(data) != 1 or not isinstance(data[0], dict), "invalid inspect output")
    return data[0]


def _env(items):
    pairs = [item.split("=", 1) for item in (items or [])]
    env = dict(pairs)
    tgt.refuse(len(env) != len(pairs), "duplicate container environment names")
    return env


def _ownership(doc, target, cid, role):
    name = f"/dincharya-uat-isolated-{target.nonce}" + ("" if role == "pg" else "-smoke")
    image = tgt.PG_IMAGE if role == "pg" else tgt.APP_IMAGE
    config = doc["Config"]
    tgt.refuse(doc.get("Id") != cid or doc.get("Name") != name or doc.get("Image") != image
               or (config.get("Labels") or {}).get(tgt.LABEL) != target.nonce,
               "immutable ID, name, image or ownership nonce mismatch")


def observe_container(raw, target, cid, role, source, image_env, running):
    doc = _json_object(raw)
    _ownership(doc, target, cid, role)
    host, config, state = doc["HostConfig"], doc["Config"], doc["State"]
    network = doc["NetworkSettings"]
    pg = role == "pg"
    labels = config.get("Labels") or {}
    tgt.refuse(any(key.startswith("com.docker.compose") for key in labels), "compose labels refused")
    tgt.refuse(host.get("NetworkMode") != "none" or not isinstance(network.get("Networks"), dict),
               "configured or observed network is missing or not none")
    attached = network["Networks"]
    tgt.refuse(set(attached) - {"none"} or (running and set(attached) != {"none"}), "unexpected network attachments")
    for endpoint in [network, *attached.values()]:
        tgt.refuse(not isinstance(endpoint, dict) or any(endpoint.get(k) for k in
                   ("IPAddress", "GlobalIPv6Address", "Gateway", "IPv6Gateway", "MacAddress", "Links")),
                   "networked address or link present")
    tgt.refuse(host.get("VolumesFrom") or host.get("Links"), "inherited mounts or links refused")
    tgt.refuse(any((network.get("Ports") or {}).values()) or host.get("PortBindings") or host.get("PublishAllPorts"),
               "container publishes ports")
    tgt.refuse(host.get("Privileged") is not False or host.get("ReadonlyRootfs") is not True
               or "no-new-privileges" not in (host.get("SecurityOpt") or [])
               or (not pg and host.get("CapDrop") != ["ALL"]) or state.get("Running") is not running,
               "container privilege or running state mismatch")
    tgt.refuse(_env(config.get("Env")) != (image_env | (PG_ENV if pg else APP_ENV)), "container environment mismatch")
    tmpfs = PG_TMPFS if pg else APP_TMPFS
    tgt.refuse(host.get("Tmpfs") != tmpfs, "configured tmpfs mismatch")
    expected = {SOCKET: (str(target.socket_dir), pg)}
    if not pg:
        expected["/repo"] = (str(source), False)
    mounts = doc["Mounts"]
    actual, observed_tmpfs = {}, set()
    for mount in mounts:
        where = mount["Destination"]
        tgt.refuse(where in actual or where in observed_tmpfs, "duplicate mount")
        if mount["Type"] == "tmpfs" and where in tmpfs and mount.get("Source", "") == "":
            observed_tmpfs.add(where)
        else:
            tgt.refuse(mount["Type"] != "bind" or mount.get("Propagation") != "rprivate", "unexpected mount type")
            actual[where] = (mount["Source"], mount["RW"])
    tgt.refuse(actual != expected, "actual bind mounts differ from plan")


def observe_live_mounts(raw, role):
    """Confirm mounts that the daemon reports in configuration only, from the running namespace."""
    expected = dict.fromkeys(PG_TMPFS if role == "pg" else APP_TMPFS, ("rw", "tmpfs"))
    expected[SOCKET] = ("rw" if role == "pg" else "ro", None)
    if role == "app":
        expected["/repo"] = ("ro", None)
    seen = set()
    for line in raw.splitlines():
        local, filesystem = line.split(" - ", 1)
        fields = local.split()
        path, options = fields[4:6]
        if path == SOCKET_MOUNTINFO_ALIAS or path.startswith(SOCKET_MOUNTINFO_ALIAS + "/"):
            path = SOCKET + path[len(SOCKET_MOUNTINFO_ALIAS):]
        if path in expected:
            mode, kind = expected[path]
            tgt.refuse(path in seen or mode not in options.split(",") or (kind and filesystem.split()[0] != kind),
                       "actual mount mode or filesystem differs from plan")
            seen.add(path)
        else:
            tgt.refuse(any(path.startswith(parent + "/") for parent in expected), "unexpected nested mount")
    tgt.refuse(seen != expected.keys(), "actual required mount missing")


def _read_inventory(target, run):
    commands = _sub(docker_resource_listings(), {NONCE_T: target.nonce})
    found = {}
    for kind, command in zip(("container", "volume", "network"), commands):
        rc, data = run(command)
        tgt.refuse(rc != 0, f"{kind} inventory failed")
        found[kind] = data.split()
    return found


def cleanup(target, run, owned=None, uncertain=False):
    """Only successful creates can populate the ledger. Inventory never grants deletion authority."""
    tgt.refuse(not tgt.NONCE.fullmatch(str(target.nonce)), "cleanup refused: bad nonce")
    owned = owned or {}
    result = {"ledger": dict(owned), "removed": [], "errors": [], "after": None, "uncertain_creation": uncertain}
    errors = result["errors"]
    if not owned and not uncertain:
        return result | {"clean": True}
    try:
        rc, out = run(["docker", "info", "--format", "{{.ID}}"])
        tgt.refuse(rc != 0 or out.strip() != DAEMON_ID, "cleanup daemon identity mismatch")
        for role, cid in reversed(list(owned.items())):
            try:
                tgt.refuse(not tgt.CONTAINER_ID.fullmatch(cid), "invalid owned container ID")
                rc, data = run(["docker", "inspect", cid])
                tgt.refuse(rc != 0, "owned container inspection failed")
                doc = _json_object(data)
                _ownership(doc, target, cid, role)
                if role == "pg" and doc["State"]["Running"]:
                    rc, _ = run(["docker", "stop", "--time", "15", cid], timeout=20)
                    tgt.refuse(rc != 0, "graceful PostgreSQL stop failed")
                rc, _ = run(["docker", "rm", "-f", cid])
                tgt.refuse(rc != 0, "owned container removal failed")
                result["removed"].append(cid)
            except (tgt.TargetRefused, OSError, ValueError, KeyError, TypeError, IndexError) as exc:
                errors.append(str(exc))
        result["after"] = _read_inventory(target, run)
        rc, data = run(["docker", "container", "ls", "-a", "--no-trunc", "-q"])
        tgt.refuse(rc != 0 or bool(set(data.split()) & set(owned.values())), "owned ID absence not established")
    except (tgt.TargetRefused, OSError, ValueError, KeyError, TypeError, IndexError) as exc:
        errors.append(str(exc))
    return result | {"clean": not uncertain and not errors and not any((result["after"] or {}).values())}


def execute(plan, env, target=None, run=None, repo=REPO, candidate=None, sleep=time.sleep, lstat=os.lstat,
            deadline=None, worker_archive=None, worker_source_out=None):
    reason = gate(env, plan, candidate)
    mode = plan["mode"]
    if reason or target is None or run is None or mode not in NATIVE_MODES:
        return EXIT_REFUSED, {"refused": reason or "a validated native target and runner are required"}
    if mode in WORKER_MODES:
        try:
            tgt.check_environment(env)
            archive_bytes = read_worker_input(worker_archive, plan["worker_archive_sha256"])
        except (OSError, tgt.TargetRefused):
            return EXIT_REFUSED, {"refused": "reviewed worker archive could not be verified"}
    if mode == WORKER_SOURCE_MODE:
        try:
            tgt.check_environment(env)
            worker_source.check_output(worker_source_out, repo)
            tgt.refuse(tgt.inside(worker_source_out, target.root), "worker source output overlaps scratch")
        except (OSError, tgt.TargetRefused):
            return EXIT_REFUSED, {"refused": "worker source output directory could not be verified"}
    deadline = deadline or Deadline()
    work = deadline.runner(run, deadline.work)
    source = target.root / "source"
    owned, environments = {}, {}
    scope = "native civil smoke only" if mode == "smoke" else f"native {mode} batch 1"
    summary = {"log": [], "harness": None, "scope": scope,
               "execution": "attended" if type(run) is SubprocessRunner else "offline command fixture"}
    uncertain = False
    code = 1
    step_id = "source-export"
    source_files = {}
    worker_key = False

    def command(argv, **kwargs):
        rc, out = work(argv, **kwargs)
        tgt.refuse(rc != 0, f"command failed rc={rc}")
        return out

    def observe(role, running):
        data = command(["docker", "inspect", owned[role]])
        observe_container(data, target, owned[role], role, source, environments[role], running)

    try:
        tgt.check_environment(env)
        target.validate_paths()
        with directory(target.root) as fd:
            _private(fd)
        with directory(target.socket_dir) as fd:
            _private(fd)
            tgt.refuse(bool(os.listdir(fd)), "socket directory is not fresh")
            os.fchmod(fd, 0o777)  # reviewed Stage 1 socket pattern, inside the private run root
        summary["source_sha256"] = export_source(repo, candidate, source, work, lambda: deadline.remaining(deadline.work))
        worker_pins = ({key: plan[key] for key in ("worker_archive_sha256", "worker_history_sha256")}
                       if mode in WORKER_MODES else {})
        tgt.refuse(build_plan(source, mode, **worker_pins) != plan, "launcher plan differs from the verified export")
        if mode in WORKER_MODES:
            with directory(target.state_dir) as state_fd:
                _private(state_fd)
                for name, data in (("fixture-input", archive_bytes), ("fixture-restored", b""), ("fixture.cms", b""),
                                   ("fixture.crt", b""), ("fixture.key", b"")):
                    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=state_fd)
                    if name == "fixture.key":
                        worker_key = True
                    with os.fdopen(fd, "wb") as handle:
                        handle.write(data)
        rendered = render(plan, target, source, candidate)
        summary["rendered_digest"] = plan_digest(rendered)
        summary["log"].append({"step": step_id, "ok": True})
        mapping = {}
        pg_identity = None
        worker_cms = None

        def confirm_migrated_cluster():
            observe("pg", True)
            parts = command(_sub(psql("-At", "-c", IDENTITY_SQL), mapping)).strip().split("|")
            tgt.refuse(parts != [DB, pg_identity, SOCKET, "false", "0", "true", "170011"],
                       "bound cluster identity changed after bootstrap")

        for step in rendered["steps"]:
            step_id = step["id"]
            deadline.remaining(deadline.work)
            if step_id == "owned-cleanup":
                break
            if step_id == "inventory-before":
                summary["inventory_before"] = _read_inventory(target, work)
                tgt.refuse(any(summary["inventory_before"].values()), "pre-existing nonce resources")
            elif role := step.get("create"):
                if role == "app":
                    confirm_migrated_cluster()
                uncertain = True
                cid = command(step["argv"], timeout=BOUNDS["start_timeout_s"]).strip()
                tgt.refuse(not tgt.CONTAINER_ID.fullmatch(cid) or cid in owned.values(), "ambiguous container creation")
                owned[role] = cid
                uncertain = False
                observe(role, False)
                command(["docker", "start", cid])
                observe(role, True)
                observe_live_mounts(command(["docker", "exec", cid, "cat", "/proc/self/mountinfo"]), role)
                mapping[CID_T if role == "pg" else APP_CID_T] = cid
            elif step_id == "wait-ready":
                ready_end = min(deadline.work, deadline.clock() + BOUNDS["start_timeout_s"])
                probe = deadline.runner(run, ready_end)
                while True:
                    rc, out = probe(["docker", "exec", owned["pg"], "cat", "/proc/1/comm"], timeout=3)
                    if rc == 0 and out.strip() == "postgres":
                        rc, out = probe(_sub(psql("-At", "-c", "SELECT 1"), mapping), timeout=3)
                        if rc == 0 and out.strip() == "1":
                            break
                    sleep(min(1, deadline.remaining(ready_end)))
            elif step_id == "socket-check":
                with directory(target.socket_dir):
                    tgt.refuse(not stat.S_ISSOCK(lstat(target.socket_path()).st_mode), "socket is missing or not a socket")
            else:
                if step_id == "worker-source-migration-rows":
                    confirm_migrated_cluster()
                argv = _sub(step["argv"], mapping)
                capture = step.get("capture")
                data = None
                if "stdin_file" in step:
                    data = (source / step["stdin_file"]).read_bytes()
                    tgt.refuse(sha256(data) != step["stdin_sha256"], "SQL input differs from verified pin")
                if name := step.get("stdin_worker"):
                    if name == "fixture-restored":
                        data = _worker_archive_bytes(target.state_dir / name)
                        tgt.refuse(sha256(data) != worker_pins["worker_archive_sha256"],
                                   "decrypted worker archive differs from reviewed input")
                        tgt.refuse(worker_cms != _worker_archive_bytes(
                            target.state_dir / "fixture.cms", WORKER_ARCHIVE_LIMIT + 4096),
                            "worker archive changed during roundtrip verification")
                    elif name == "fixture.cms":
                        tgt.refuse(worker_cms is None, "worker archive roundtrip was not verified")
                        data = worker_cms
                    elif name == "source-dump":
                        data = source_files[WORKER_ARCHIVE_NAME]
                    else:
                        raise tgt.TargetRefused("unrecognized worker archive input")
                if step_id == "worker-archive-decrypt":
                    worker_cms = _worker_archive_bytes(target.state_dir / "fixture.cms", WORKER_ARCHIVE_LIMIT + 4096)
                if capture == "harness" and mode in WORKER_MODES:
                    tgt.refuse(deadline.remaining(deadline.work) < BOUNDS["suite_timeout_s"],
                               "insufficient launcher budget for the worker child")
                rc, out = work(argv, timeout=step.get("timeout_s", 30), stdin=data,
                               binary=capture in ("worker-source-archive", "worker-source-sql"))
                if step_id == "worker-archive-decrypt":
                    remove_worker_key(target)
                    worker_key = False
                if capture == "harness":
                    if mode == "smoke":
                        from .native_smoke import validate_report
                        summary["harness"] = validate_report(out, target.nonce, pg_identity)
                        complete = all(row["outcome"] == "pass" for row in summary["harness"]["results"])
                    elif mode == LUNAR_MODE:
                        from . import native_lunar
                        summary["harness"] = native_lunar.validate_report(out, target.nonce, pg_identity, plan)
                        complete = native_lunar.complete(summary["harness"])
                    else:
                        from . import native_functional
                        archive_sha = sha256(data) if mode in WORKER_MODES else None
                        summary["harness"] = native_functional.validate_report(
                            out, target.nonce, pg_identity, mode, worker_archive_sha256=archive_sha,
                            worker_raw_archive_sha256=plan.get("worker_archive_sha256"),
                            worker_history_sha256=plan.get("worker_history_sha256"))
                        complete = native_functional.complete(summary["harness"])
                    tgt.refuse(not complete, "native child reported unsuccessful steps")
                tgt.refuse(rc != 0, f"command failed rc={rc}")
                if capture == "worker-openssl":
                    version = OPENSSL_VERSION.fullmatch(out.strip())
                    tgt.refuse(version is None or int(version["major"]) < 3, "worker requires OpenSSL >= 3.0")
                    summary["worker_openssl_version"] = out.strip()
                elif capture == "worker-source-baseline":
                    baseline = worker_source.verify_baseline(out, pg_identity)
                    source_files[worker_source.BASELINE_NAME] = (canonical(baseline) + "\n").encode("ascii")
                elif capture == "worker-source-archive":
                    tgt.refuse(not isinstance(out, bytes) or not out.startswith(b"PGDMP")
                               or len(out) > WORKER_ARCHIVE_LIMIT, "worker source archive format or size differs")
                    source_files[WORKER_ARCHIVE_NAME] = out
                elif capture in ("worker-archive-toc", "worker-source-toc"):
                    worker_source.verify_toc(out)
                    if capture == "worker-source-toc":
                        source_files[worker_source.TOC_NAME] = out.encode("ascii")
                elif capture == "worker-source-sql":
                    tgt.refuse(not isinstance(out, bytes) or len(out) > worker_source.SQL_LIMIT
                               or not out.startswith(b"--\n-- PostgreSQL database dump\n--\n") or b"\0" in out,
                               "worker archive review SQL format or size differs")
                    source_files[worker_source.SQL_NAME] = out
                if "expect_stdout" in step:
                    tgt.refuse(out.strip() != step["expect_stdout"], "command output differs from pin")
                if "image" in step:
                    image = _json_object(out)
                    tgt.refuse(image.get("Id") != step["image"], "image ID differs from pin")
                    role = step["role"]
                    config = image["Config"]
                    covered = set(PG_TMPFS if role == "pg" else APP_TMPFS) | {SOCKET}
                    if role == "app":
                        covered.add("/repo")
                    tgt.refuse(set(config.get("Volumes") or {}) - covered, "image would create an unowned volume")
                    environments[role] = _env(config["Env"])
                if capture == "identity":
                    parts = out.strip().split("|")
                    tgt.refuse(len(parts) != 7 or parts[0] != DB or parts[2:] != [SOCKET, "true", "0", "true", "170011"],
                               "cluster is not fresh pinned PG17 over the expected Unix socket")
                    pg_identity = parts[1]
                    bound = target.bind_cluster(owned["pg"], pg_identity)
                    write_identity(bound)
                    mapping[SYSID_T] = pg_identity
                    summary["system_identifier"] = pg_identity
            summary["log"].append({"step": step_id, "ok": True})
        tgt.refuse([row["step"] for row in summary["log"]] !=
                   ["source-export", *(s["id"] for s in rendered["steps"] if s["id"] != "owned-cleanup")],
                   "mandatory host steps missing")
        code = 0
    except (tgt.TargetRefused, OSError, ValueError, KeyError, TypeError, IndexError, KeyboardInterrupt) as exc:
        detail = str(exc) if isinstance(exc, tgt.TargetRefused) else type(exc).__name__
        summary["log"].append({"step": step_id, "ok": False, "detail": detail})
    finally:
        if worker_key:
            try:
                remove_worker_key(target)
            except (OSError, tgt.TargetRefused):
                summary["worker_key_cleanup"] = "failed"
                code = 1
        summary["cleanup"] = cleanup(target, deadline.runner(run, deadline.end), owned, uncertain)
    if code == 0 and summary["cleanup"]["clean"] and mode == WORKER_SOURCE_MODE:
        try:
            deadline.remaining(deadline.end)
            worker_source.check_output(worker_source_out, repo)
            worker_source.publish(worker_source_out, source_files)
            summary["worker_source"] = {"status": "pending independent review",
                                        "files_sha256": {name: sha256(raw) for name, raw in source_files.items()},
                                        "history_sha256": baseline["history_sha256"]}
        except (OSError, tgt.TargetRefused, KeyboardInterrupt) as exc:
            summary["worker_source"] = {"publication": type(exc).__name__}
            code = 1
    completed = {row["step"] for row in summary["log"]}
    for step in plan["steps"]:
        if step["id"] not in completed and step["id"] != "owned-cleanup":
            summary["log"].append({"step": step["id"], "ok": False, "detail": "not-run"})
    summary["log"].append({"step": "owned-cleanup", "ok": summary["cleanup"]["clean"]})
    return (code if summary["cleanup"]["clean"] else 1), summary


class SubprocessRunner:
    """Run only owned CLI processes with clean environments and bounded waits."""

    def __init__(self, root=None):
        self.env = {"PATH": "/usr/bin:/bin:/usr/local/bin", "LC_ALL": "C"}
        if root is not None:
            self.env.update(HOME=str(root), DOCKER_CONFIG=str(root / "docker-config"),
                            DOCKER_HOST="unix:///var/run/docker.sock", GIT_CONFIG_NOSYSTEM="1")

    def __call__(self, argv, *, timeout, stdin=None, binary=False):
        try:
            done = subprocess.run(argv, input=stdin, capture_output=True, timeout=timeout, env=self.env)
        except subprocess.TimeoutExpired:
            return 124, b"" if binary or argv[0] == "git" else ""
        output = done.stdout if binary or argv[0] == "git" else done.stdout.decode("utf-8", "strict")
        return done.returncode, output
