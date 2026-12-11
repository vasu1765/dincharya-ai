"""Daily maintenance sequencer and runtime supervisor for the personal M2 deployment.

Orchestration only. Every step delegates to an existing reviewed mechanism (daily-host.sh,
daily-backup.sh, rehearse-release-migration.py scrub, checkpoint_pg.daily, daily-health.sh) through an
injected runner. Nothing here changes approval, authority, journal semantics or the database schema.
Secrets are never read into argv, environment or logs. The only secret this module can touch is an
existing Telegram bot token file, and only when the owner names it in the configuration.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
import fcntl
import json
import os
import re
import stat
import subprocess
import sys
import time

SCRUB_MAX_S = 24 * 60 * 60          # mirrors segmented_journal.SCRUB_MAX_AGE_NS
SCRUB_MARGIN_S = 2 * 60 * 60        # a run must start at least this long before expiry
IST = timezone(timedelta(hours=5, minutes=30))
STEPS = ("precheck", "park", "wait_exit", "checkpoint", "backup", "scrub", "health", "record", "restart")


class MaintenanceError(Exception):
    """A step failed. ``step`` is one of STEPS; ``reason`` is a fixed, non-sensitive phrase."""
    def __init__(self, step, reason):
        super().__init__(step + ": " + reason)
        self.step, self.reason = step, reason


# ---------------------------------------------------------------- configuration

_PATHS = ("CHECKOUT", "COMPOSE_ENV", "OPERATOR_ROOT", "SPOOL_DIR", "CERT", "JOURNAL", "TIP", "JOURNAL_CUSTODY",
          "STATE_DIR", "PYTHON")
_REQUIRED = _PATHS + ("REVISION", "CUSTODY_SHA256", "DOCKER_ID", "DB_CONTAINER", "CERT_SHA256")
_DEFAULTS = dict(MIN_INTERVAL_HOURS="12", EXIT_WAIT_SECONDS="600", RESTART_MODE="none", MAX_RESTARTS="5",
                 RESTART_WINDOW_SECONDS="3600", STOP_GRACE_SECONDS="120", DOCKER_WAIT_SECONDS="300",
                 POLL_SECONDS="5", CHECKPOINT="required", CHECKPOINT_CLOCK_IST="03:30", MODEL_MODE="mock",
                 PGDUMP_BINARY="", PGDUMP_SHA256="", PGDUMP_PASSFILE="", PGDUMP_HOST="", PGDUMP_PORT="5432",
                 TELEGRAM_TOKEN_FILE="")
_OPTIONAL_PATHS = ("PGDUMP_BINARY", "PGDUMP_PASSFILE", "TELEGRAM_TOKEN_FILE")


@dataclass(frozen=True)
class Config:
    values: dict
    source: str = ""

    def __getitem__(self, key):
        return self.values[key]

    def path(self, key):
        return Path(self.values[key])

    def int(self, key):
        return int(self.values[key])


def parse_config(text, source=""):
    """KEY=VALUE lines only. No expansion, quoting or shell evaluation."""
    values = dict(_DEFAULTS)
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        if not sep or key not in _REQUIRED + tuple(_DEFAULTS) or any(c in value for c in "$`\"'\\;|&<>\n"):
            raise ValueError(f"Invalid configuration line {number}")
        values[key] = value
    missing = [k for k in _REQUIRED if not values.get(k)]
    if missing:
        raise ValueError("Missing configuration: " + ",".join(missing))
    for key in _PATHS + _OPTIONAL_PATHS:
        if values[key] and (not values[key].startswith("/") or ".." in values[key].split("/")):
            raise ValueError(f"{key} must be an absolute path")
    if (not re.fullmatch(r"[0-9a-f]{40}", values["REVISION"]) or not re.fullmatch(r"[0-9a-f]{64}", values["CUSTODY_SHA256"])
            or not re.fullmatch(r"[0-9a-f]{64}", values["CERT_SHA256"]) or not re.fullmatch(r"[0-9a-f]{64}", values["DB_CONTAINER"])
            or not re.fullmatch(r"[0-9a-f-]{36}", values["DOCKER_ID"])):
        raise ValueError("Malformed identity pin")
    if values["RESTART_MODE"] not in ("none", "supervisor") or values["CHECKPOINT"] not in ("required", "skip"):
        raise ValueError("Invalid mode")
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", values["CHECKPOINT_CLOCK_IST"]):
        raise ValueError("Invalid checkpoint clock")
    for key in ("MIN_INTERVAL_HOURS", "EXIT_WAIT_SECONDS", "MAX_RESTARTS", "RESTART_WINDOW_SECONDS", "STOP_GRACE_SECONDS",
                "DOCKER_WAIT_SECONDS", "POLL_SECONDS", "PGDUMP_PORT"):
        if not values[key].isdigit() or not 1 <= int(values[key]) <= 86400 * 2:
            raise ValueError(f"{key} out of range")
    if values["CHECKPOINT"] == "required" and not all(values[k] for k in
                                                       ("PGDUMP_BINARY", "PGDUMP_SHA256", "PGDUMP_PASSFILE", "PGDUMP_HOST")):
        raise ValueError("Checkpoint requires the reviewed pg_dump pin, passfile and host")
    return Config(values, source)


def load_config(path):
    path = Path(path)
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o022:
        raise PermissionError("Configuration must be an owned regular file that is not group or world writable")
    return parse_config(path.read_text(), str(path))


# ---------------------------------------------------------------- scrub-deadline arithmetic

def next_latest_start(scrubbed_ns):
    """Latest epoch second at which the next run may start: scrub time + 24 h - 2 h."""
    return scrubbed_ns // 10**9 + SCRUB_MAX_S - SCRUB_MARGIN_S


def scrub_expiry(scrubbed_ns):
    return scrubbed_ns // 10**9 + SCRUB_MAX_S


def run_is_due(scrubbed_ns, now_s, min_interval_s):
    """A catch-up trigger after a fresh run must not park the operator again."""
    return scrubbed_ns is None or now_s - scrubbed_ns // 10**9 >= min_interval_s


def iso(seconds, zone=timezone.utc):
    return datetime.fromtimestamp(seconds, zone).strftime("%Y-%m-%dT%H:%M:%SZ" if zone is timezone.utc else "%Y-%m-%d %H:%M IST")


# ---------------------------------------------------------------- locks and STOP

class FileLock:
    """flock on a private file. Held for the lifetime of the object; children never inherit it."""
    def __init__(self, path):
        self.path, self.fd = Path(path), None

    def try_acquire(self):
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(fd)
            return False
        self.fd = fd
        return True

    def acquire(self, timeout, sleep=time.sleep, clock=time.monotonic, poll=2):
        deadline = clock() + timeout
        while not self.try_acquire():
            if clock() >= deadline:
                return False
            sleep(poll)
        return True

    def release(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.release()


def lock_is_held(path):
    """True when another process holds the lock (a supervisor is alive)."""
    probe = FileLock(path)
    try:
        if probe.try_acquire():
            return False
        return True
    finally:
        probe.release()


def stop_present(root):
    return os.path.lexists(Path(root) / "STOP")


def create_stop(root):
    """Create STOP exclusively. Returns its identity, or None if it already existed."""
    path = Path(root) / "STOP"
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    except FileExistsError:
        return None
    try:
        info = os.fstat(fd)
    finally:
        os.close(fd)
    return (info.st_dev, info.st_ino, info.st_mtime_ns)


def remove_own_stop(root, identity):
    """Remove STOP only if it is still the exact private regular file this run created."""
    path = Path(root) / "STOP"
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    if (not stat.S_ISREG(info.st_mode) or (info.st_dev, info.st_ino, info.st_mtime_ns) != tuple(identity)
            or stat.S_IMODE(info.st_mode) != 0o600 or info.st_uid != os.geteuid()):
        return False
    path.unlink()
    return True


# ---------------------------------------------------------------- state, log and notification

def _atomic_private(path, data):
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


class State:
    def __init__(self, directory, echo=True):
        self.dir, self.echo = Path(directory), echo
        self.status, self.alert, self.log_path = self.dir / "status.json", self.dir / "ALERT", self.dir / "maintenance.log"
        self.scrub_log = self.dir / "scrub-log.txt"

    def ensure(self):
        self.dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = self.dir.lstat()
        if self.dir.is_symlink() or info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise PermissionError("State directory must be private")

    def read(self):
        try:
            value = json.loads(self.status.read_bytes())
        except FileNotFoundError:
            return {}
        except ValueError:
            return {"last_result": "failed", "failed_step": "state"}      # corrupt state fails closed
        return value if isinstance(value, dict) else {"last_result": "failed", "failed_step": "state"}

    def write(self, value):
        _atomic_private(self.status, json.dumps(value, sort_keys=True).encode())

    def log(self, message, clock=time.time):
        line = f"{iso(clock())} {message}\n"
        fd = os.open(self.log_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "a") as handle:
            handle.write(line)
        if self.echo:
            print(line, end="", file=sys.stderr)


class Notifier:
    """Local log and ALERT file always; optional owner notice. Messages come from fixed templates only."""
    def __init__(self, state, sender=None, clock=time.time):
        self.state, self.sender, self.clock = state, sender, clock

    def failure(self, step, reason, deadline_s=None):
        text = f"Dincharya maintenance FAILED at step {step if step in STEPS else 'unknown'}. STOP remains in place."
        if deadline_s:
            text += f" Next latest start {iso(deadline_s)}."
        text += " Owner action required; see the host maintenance log."
        self.state.log(f"ALERT {step}: {reason}", self.clock)
        _atomic_private(self.state.alert, (iso(self.clock()) + " " + text + "\n").encode())
        if self.sender is not None:
            try:
                self.sender(text)
                self.state.log("owner notice sent", self.clock)
            except Exception as exc:       # a failed notice must not mask the maintenance failure
                self.state.log("owner notice not delivered: " + type(exc).__name__, self.clock)

    def window_event(self, text):
        self.state.log("ALERT " + text, self.clock)
        _atomic_private(self.state.alert, (iso(self.clock()) + " " + text + "\n").encode())
        if self.sender is not None:
            try:
                self.sender("Dincharya runtime: " + text)
            except Exception as exc:
                self.state.log("owner notice not delivered: " + type(exc).__name__, self.clock)


def telegram_sender(cfg, client):
    """Owner notice through the Bot API with the existing bot token file and the approved owner chat.

    Mirrors dincharya.attended_operator.Telegram: bot identity is bound by the token prefix, the destination is
    the approval's owner, one request, no retry. The token is read here and never logged or placed in argv.
    """
    token_file = cfg["TELEGRAM_TOKEN_FILE"]
    if not token_file:
        return None

    def send(text):
        approval = json.loads((cfg.path("OPERATOR_ROOT") / "approval.json").read_bytes())
        owner, bot = approval["owner"], approval["bot"]
        path = Path(token_file)
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o600 or info.st_uid != os.geteuid():
            raise PermissionError("token file")
        token = path.read_text().strip()
        if type(owner) is not int or type(bot) is not int or not re.fullmatch(str(bot) + r":[A-Za-z0-9_-]{20,}", token):
            raise ValueError("token identity")
        reply = client.post("https://api.telegram.org/bot" + token + "/sendMessage", json={"chat_id": owner, "text": text})
        reply.raise_for_status()
        if reply.json().get("ok") is not True:
            raise RuntimeError("not acknowledged")
    return send


# ---------------------------------------------------------------- runner

@dataclass
class Result:
    rc: int
    out: str = ""


class SubprocessRunner:
    """Explicit argv, no shell, minimal environment (never ambient PG*, tokens or passwords)."""
    def __init__(self, cfg):
        self.cfg = cfg

    def run(self, argv, *, cwd=None, timeout=3600, stdin_path=None, stdout_path=None, python_path=None):
        env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "LC_ALL": "C"}
        if python_path:
            env["PYTHONPATH"] = python_path
        stdin = open(stdin_path, "rb") if stdin_path else subprocess.DEVNULL
        out = open(stdout_path, "ab") if stdout_path else subprocess.PIPE
        try:
            done = subprocess.run(argv, cwd=cwd, env=env, stdin=stdin, stdout=out, stderr=subprocess.DEVNULL, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired):
            return Result(255)
        finally:
            for handle in (stdin, out):
                if hasattr(handle, "close"):
                    handle.close()
        return Result(done.returncode, "" if stdout_path else done.stdout.decode("utf-8", "replace"))


# ---------------------------------------------------------------- commands and plan

def _checkout(cfg):
    return str(cfg.path("CHECKOUT"))


def commands(cfg, tools):
    """The exact argv of every external step. Pure and secret-free (digests and paths only)."""
    checkout, tools = _checkout(cfg), Path(tools)
    py = cfg["PYTHON"]
    return {
        "backup": ["bash", "scripts/daily-backup.sh", "--spool", cfg["DB_CONTAINER"], cfg["SPOOL_DIR"], cfg["CERT"], cfg["CERT_SHA256"]],
        "scrub": [py, "-B", "scripts/rehearse-release-migration.py", "scrub", "--container", cfg["DB_CONTAINER"],
                  "--operator-root", cfg["OPERATOR_ROOT"], "--journal", cfg["JOURNAL"], "--tip", cfg["TIP"],
                  "--journal-custody", cfg["JOURNAL_CUSTODY"]],
        "checkpoint": [py, "-B", str(tools / "scripts/daily-checkpoint.py"), "--config", cfg.source or "<config>"],
        "health": ["docker", "exec", "-i", cfg["DB_CONTAINER"], "sh", "-s"],
        "worker": ["env", "-u", "PGHOST", "-u", "PGUSER", "-u", "PGPASSWORD", "-u", "PGPASSFILE", "-u", "PGDATABASE",
                   "DINCHARYA_MODEL_MODE=" + cfg["MODEL_MODE"], "bash", "scripts/daily-host.sh", cfg["REVISION"],
                   cfg["COMPOSE_ENV"], "daily", cfg["CUSTODY_SHA256"]],
    }


def plan(cfg, tools, restart_allowed=True):
    cmds = commands(cfg, tools)
    lines = [
        ("precheck", f"release {cfg['REVISION'][:12]} clean and manifest-verified in {_checkout(cfg)}; docker identity; operator root private", None),
        ("park", f"create {cfg['OPERATOR_ROOT']}/STOP exclusively (remember whether this run created it)", None),
        ("wait_exit", f"bounded {cfg['EXIT_WAIT_SECONDS']}s: worker lock acquired and no operator container", None),
        ("checkpoint", "journal-bound checkpoint_pg.daily" if cfg["CHECKPOINT"] == "required" else "SKIPPED by configuration (reported)", cmds["checkpoint"]),
        ("backup", "encrypted pg_dump spool (plaintext only in /dev/shm)", cmds["backup"]),
        ("scrub", "full journal scrub; records scrubbed_ns", cmds["scrub"]),
        ("health", "beta.health() in the database container; no uncertain delivery or settlement", cmds["health"]),
        ("record", f"scrub-log entry; next latest start = scrub + {SCRUB_MAX_S // 3600}h - {SCRUB_MARGIN_S // 3600}h", None),
        ("restart", "remove STOP only if this run created it, every step passed, RESTART_MODE=supervisor and a supervisor holds its lock"
                    if cfg["RESTART_MODE"] == "supervisor" else "STOP remains (RESTART_MODE=none)", None),
    ]
    return lines


def print_plan(cfg, tools, out=sys.stdout):
    print("DRY RUN: nothing executed, no file read or written, STOP untouched.", file=out)
    for number, (step, text, argv) in enumerate(plan(cfg, tools), 1):
        print(f"{number}. {step}: {text}", file=out)
        if argv:
            print("     argv: " + " ".join(argv), file=out)
    print("On any failure: STOP stays, local log + ALERT file" + (" + owner Telegram notice" if cfg["TELEGRAM_TOKEN_FILE"] else "")
          + ", no unattended retry.", file=out)


# ---------------------------------------------------------------- maintenance

def precheck(cfg, runner):
    checkout = _checkout(cfg)
    head = runner.run(["git", "-C", checkout, "rev-parse", "HEAD"], timeout=30)
    if head.rc or head.out.strip() != cfg["REVISION"]:
        raise MaintenanceError("precheck", "checkout is not the approved revision")
    dirty = runner.run(["git", "-C", checkout, "status", "--porcelain"], timeout=60)
    if dirty.rc or dirty.out.strip():
        raise MaintenanceError("precheck", "checkout is not clean")
    if runner.run(["sha256sum", "--quiet", "-c", "docs/daily-release.sha256"], cwd=checkout, timeout=120).rc:
        raise MaintenanceError("precheck", "release manifest mismatch")
    docker = runner.run(["docker", "info", "--format", "{{.ID}}"], timeout=60)
    if docker.rc or docker.out.strip() != cfg["DOCKER_ID"]:
        raise MaintenanceError("precheck", "docker daemon identity")
    root = cfg.path("OPERATOR_ROOT")
    try:
        info = root.lstat()
    except OSError:
        raise MaintenanceError("precheck", "operator root unavailable") from None
    if root.is_symlink() or stat.S_IMODE(info.st_mode) != 0o700 or info.st_uid != os.geteuid():
        raise MaintenanceError("precheck", "operator root not private")


def operator_running(cfg, runner):
    result = runner.run(["docker", "ps", "-q", "--filter", "label=com.docker.compose.project=dincharya-personal",
                         "--filter", "label=com.docker.compose.service=operator"], timeout=60)
    if result.rc:
        raise MaintenanceError("wait_exit", "container listing failed")
    return bool(result.out.strip())


def run_maintenance(cfg, runner, tools, *, state, notifier, clock=time.time, sleep=time.sleep, monotonic=time.monotonic,
                    force=False, clear_failure=False):
    """Returns 0 pass or not due, 1 step failure, 3 refused after earlier failure, 75 busy."""
    state.ensure()
    lock = FileLock(state.dir / "maintenance.lock")
    if not lock.try_acquire():
        state.log("another maintenance run is active; refusing", clock)
        return 75
    try:
        previous = state.read()
        if clear_failure:
            for item in (state.alert,):
                if item.exists():
                    item.unlink()
            previous = dict(previous, last_result="cleared")
            state.write(previous)
        if previous.get("last_result") == "failed":
            state.log("earlier maintenance failure is not cleared by the owner; refusing to run unattended", clock)
            return 3
        due = run_is_due(previous.get("scrubbed_ns"), int(clock()), cfg.int("MIN_INTERVAL_HOURS") * 3600)
        if not due and not force:
            state.log("not due: last scrub is recent", clock)
            return 0
        started = int(clock())
        if previous.get("scrubbed_ns") and started > next_latest_start(previous["scrubbed_ns"]):
            state.log("WARNING started after the latest-start deadline; the runtime may already have refused authority operations", clock)
        outcome = dict(started=started, last_result="running", scrubbed_ns=previous.get("scrubbed_ns"))
        state.write(outcome)
        created = None
        worker_lock = FileLock(state.dir / "worker.lock")
        step = "precheck"
        try:
            state.log("precheck", clock)
            precheck(cfg, runner)
            step = "park"
            created = create_stop(cfg.path("OPERATOR_ROOT"))
            state.log("park: STOP " + ("created by this run" if created else "already present; it will remain"), clock)
            step = "wait_exit"
            if not worker_lock.acquire(cfg.int("EXIT_WAIT_SECONDS"), sleep, monotonic, cfg.int("POLL_SECONDS")):
                raise MaintenanceError("wait_exit", "supervised worker did not exit in time")
            end = monotonic() + cfg.int("EXIT_WAIT_SECONDS")
            while operator_running(cfg, runner):
                if monotonic() >= end:
                    raise MaintenanceError("wait_exit", "operator container did not exit in time")
                sleep(cfg.int("POLL_SECONDS"))
            cmds = commands(cfg, tools)
            logs = state.dir
            step = "checkpoint"
            if cfg["CHECKPOINT"] == "required":
                state.log("checkpoint", clock)
                if runner.run(cmds["checkpoint"], cwd=_checkout(cfg), timeout=1800, python_path=_checkout(cfg)).rc:
                    raise MaintenanceError("checkpoint", "checkpoint step failed")
            else:
                state.log("WARNING checkpoint skipped by configuration", clock)
            step = "backup"
            state.log("backup", clock)
            if runner.run(cmds["backup"], cwd=_checkout(cfg), timeout=3600, stdout_path=logs / "backup.out").rc:
                raise MaintenanceError("backup", "encrypted backup failed")
            step = "scrub"
            state.log("scrub", clock)
            scrub = runner.run(cmds["scrub"], cwd=_checkout(cfg), timeout=3600, python_path=_checkout(cfg))
            try:
                scrubbed_ns = int(json.loads(scrub.out)["scrubbed_ns"]) if scrub.rc == 0 else None
            except (ValueError, KeyError, TypeError):
                scrubbed_ns = None
            now = clock()
            if scrubbed_ns is None or not 0 <= now - scrubbed_ns / 1e9 <= 3600:
                raise MaintenanceError("scrub", "scrub failed or did not refresh the journal age")
            step = "health"
            state.log("health", clock)
            health = runner.run(cmds["health"], stdin_path=str(Path(_checkout(cfg)) / "scripts/daily-health.sh"), timeout=120)
            summary = check_health(health)
            step = "record"
            nxt = next_latest_start(scrubbed_ns)
            entry = (f"{iso(now)} scrubbed={iso(scrubbed_ns // 10**9)} next_latest_start={iso(nxt)} ({iso(nxt, IST)}) "
                     f"expiry={iso(scrub_expiry(scrubbed_ns))}")
            fd = os.open(state.scrub_log, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "a") as handle:
                handle.write(entry + "\n")
            state.write(dict(started=started, finished=int(now), last_result="pass", scrubbed_ns=scrubbed_ns,
                             next_latest_start=nxt, scrub_expiry=scrub_expiry(scrubbed_ns), health=summary,
                             checkpoint=cfg["CHECKPOINT"], stop_created_by_run=bool(created)))
            state.log("record: " + entry, clock)
            if summary["oldest_due_seconds"] > 0:
                state.log(f"NOTE reminders due during downtime ({summary['pending']} pending, oldest {summary['oldest_due_seconds']}s); "
                          "the runtime cancels slots older than its 5 minute lookback instead of sending them late", clock)
            step = "restart"
            if not created:
                state.log("restart: STOP was not created by this run; it remains", clock)
            elif cfg["RESTART_MODE"] != "supervisor":
                state.log("restart: RESTART_MODE=none; STOP remains (start the runtime manually)", clock)
            elif not lock_is_held(state.dir / "supervisor.lock"):
                state.log("restart: no live supervisor; STOP remains", clock)
            elif remove_own_stop(cfg.path("OPERATOR_ROOT"), created):
                state.log("restart: STOP removed; the supervisor will start the operator inside its approval window", clock)
            else:
                state.log("restart: STOP changed since creation; it remains", clock)
            return 0
        except MaintenanceError as failure:
            return _failed(cfg, state, notifier, started, failure.step, failure.reason, previous, clock)
        except Exception as exc:
            return _failed(cfg, state, notifier, started, step, "unexpected " + type(exc).__name__, previous, clock)
        finally:
            worker_lock.release()
    finally:
        lock.release()


def _failed(cfg, state, notifier, started, step, reason, previous, clock):
    deadline = next_latest_start(previous["scrubbed_ns"]) if previous.get("scrubbed_ns") else None
    state.write(dict(started=started, finished=int(clock()), last_result="failed", failed_step=step,
                     scrubbed_ns=previous.get("scrubbed_ns"), next_latest_start=deadline))
    notifier.failure(step, reason, deadline)
    return 1


def check_health(result):
    try:
        row = json.loads(result.out.strip().splitlines()[-1]) if result.rc == 0 else None
        ok = (isinstance(row, dict) and row["enabled"] is True and row["uncertain"] == 0 and row["ui_unsettled"] == 0
              and all(type(row[k]) is int and row[k] >= 0 for k in ("pending", "oldest_due_seconds")))
    except (ValueError, KeyError, IndexError, TypeError):
        ok = False
    if not ok:
        raise MaintenanceError("health", "health probe failed or reports uncertain work")
    return dict(pending=row["pending"], oldest_due_seconds=row["oldest_due_seconds"])


# ---------------------------------------------------------------- supervisor

def approval_window(root):
    """(start, end) epoch seconds from the operator root's approval.json. Unreadable means fail closed."""
    data = json.loads((Path(root) / "approval.json").read_bytes())
    start, end = data["start"], data["end"]
    if type(start) is not int or type(end) is not int or end <= start:
        raise ValueError("approval window")
    return start, end


def supervise(cfg, runner, spawn, tools, *, state, notifier, clock=time.time, sleep=time.sleep, halt=lambda: False):
    """Keep exactly one worker alive inside the approval window. Returns a reason string."""
    state.ensure()
    root = cfg.path("OPERATOR_ROOT")
    singleton = FileLock(state.dir / "supervisor.lock")
    if not singleton.try_acquire():
        state.log("another supervisor is active", clock)
        return "already_running"
    poll, grace = cfg.int("POLL_SECONDS"), cfg.int("STOP_GRACE_SECONDS")
    failures = []
    try:
        while not halt():
            try:
                start, end = approval_window(root)
            except (OSError, ValueError, KeyError, TypeError):
                state.log("approval window unreadable; waiting under fail-closed", clock)
                sleep(poll)
                continue
            now = clock()
            if now >= end:
                create_stop(root)
                notifier.window_event("approval window ended; STOP installed. Renewal needs owner authorization.")
                return "window_ended"
            if now < start or stop_present(root):
                sleep(poll)
                continue
            if not _docker_ready(cfg, runner, sleep, clock, halt, state):
                sleep(poll)
                continue
            worker_lock = FileLock(state.dir / "worker.lock")
            if not worker_lock.try_acquire():          # maintenance, or another worker, owns the runtime
                sleep(poll)
                continue
            try:
                state.log("starting operator", clock)
                proc = spawn(commands(cfg, tools)["worker"], _checkout(cfg))
                stopping = None
                while proc.poll() is None:
                    if halt():
                        stopping = clock() if stopping is None or stopping > clock() else stopping
                    elif stopping is None and stop_present(root):
                        stopping = clock() + grace
                    if stopping is not None and clock() >= stopping:
                        proc.terminate()
                        sleep(poll)
                        if proc.poll() is None:
                            proc.kill()
                        break
                    sleep(poll)
                proc.wait()
                state.log(f"operator exited rc={proc.returncode}", clock)
            finally:
                worker_lock.release()
            if halt() or stop_present(root):
                continue
            now = clock()
            failures = [t for t in failures if now - t < cfg.int("RESTART_WINDOW_SECONDS")] + [now]
            if len(failures) > cfg.int("MAX_RESTARTS"):
                create_stop(root)
                notifier.window_event(f"operator exited unexpectedly {len(failures)} times within "
                                      f"{cfg['RESTART_WINDOW_SECONDS']}s; STOP installed. Owner review required.")
                return "restart_limit"
            sleep(min(300, 10 * 2 ** (len(failures) - 1)))
        return "halted"
    finally:
        singleton.release()


def _docker_ready(cfg, runner, sleep, clock, halt, state):
    """Wait (bounded, not counted as a failure) for Docker to be the approved daemon after login/reboot."""
    end = clock() + cfg.int("DOCKER_WAIT_SECONDS")
    while not halt():
        probe = runner.run(["docker", "info", "--format", "{{.ID}}"], timeout=30)
        if probe.rc == 0 and probe.out.strip() == cfg["DOCKER_ID"]:
            return True
        if clock() >= end:
            state.log("docker not ready within bound", clock)
            return False
        sleep(cfg.int("POLL_SECONDS"))
    return False


# ---------------------------------------------------------------- checkpoint wiring

def run_checkpoint(cfg, *, open_journal, connect, daily, adapter_type, dump_type, now):
    """Wire the reviewed checkpoint_pg.daily to configured custody. Dependencies are injected for tests."""
    h, m = cfg["CHECKPOINT_CLOCK_IST"].split(":")
    from datetime import time as dtime
    with open_journal() as journal, connect() as connection:
        dump = dump_type(Path(cfg["PGDUMP_BINARY"]), cfg["PGDUMP_SHA256"], Path(cfg["PGDUMP_PASSFILE"]),
                         cfg["PGDUMP_HOST"], cfg.int("PGDUMP_PORT"))
        adapter = adapter_type(connection, cfg.path("OPERATOR_ROOT"), dump)
        return daily(journal, adapter, now=now, clock=dtime(int(h), int(m)), spool=cfg.path("SPOOL_DIR"),
                     certificate=cfg.path("CERT"), certificate_sha256=cfg["CERT_SHA256"])
