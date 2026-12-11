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
import hashlib
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import time

SCRUB_MAX_S = 24 * 60 * 60          # mirrors segmented_journal.SCRUB_MAX_AGE_NS
SCRUB_MARGIN_S = 2 * 60 * 60        # a run must start at least this long before expiry
IST = timezone(timedelta(hours=5, minutes=30))
STEPS = ("precheck", "park", "wait_exit", "scrub", "checkpoint", "backup", "health", "record", "restart")


class MaintenanceError(Exception):
    """A step failed. ``step`` is one of STEPS; ``reason`` is a fixed, non-sensitive phrase."""
    def __init__(self, step, reason):
        super().__init__(step + ": " + reason)
        self.step, self.reason = step, reason


# ---------------------------------------------------------------- configuration

_PATHS = ("CHECKOUT", "COMPOSE_ENV", "OPERATOR_ROOT", "SPOOL_DIR", "CERT", "JOURNAL", "TIP", "JOURNAL_CUSTODY",
          "STATE_DIR", "PYTHON")
_REQUIRED = _PATHS + ("REVISION", "CUSTODY_SHA256", "APPROVAL_SHA256", "DOCKER_ID", "DB_CONTAINER", "CERT_SHA256")
# MODEL_MODE is deliberately not configurable: the supervisor launcher is pinned to mock (see MODEL_MODE below).
_DEFAULTS = dict(MIN_INTERVAL_HOURS="12", LEAD_HOURS="4", DAY_START_IST="10:00", DAY_END_IST="18:00",
                 EXIT_WAIT_SECONDS="600", MAX_RESTARTS="5", HEALTHY_SECONDS="3600", STOP_GRACE_SECONDS="120",
                 DOCKER_WAIT_SECONDS="300", POLL_SECONDS="5", CHECKPOINT="skip", CHECKPOINT_CLOCK_IST="03:30",
                 PGDUMP_BINARY="", PGDUMP_SHA256="", PGDUMP_PASSFILE="", PGDUMP_HOST="", PGDUMP_PORT="5432",
                 TELEGRAM_TOKEN_FILE="")
_OPTIONAL_PATHS = ("PGDUMP_BINARY", "PGDUMP_PASSFILE", "TELEGRAM_TOKEN_FILE")
MODEL_MODE = "mock"                 # pinned, as activate.sh does; never read from configuration
# Per-step wall-clock limits (seconds). The scheduler limit must exceed their sum, the two bounded waits and cleanup.
STEP_TIMEOUTS = dict(precheck=300, scrub_age=120, scrub=1800, checkpoint=900, backup=1800, health=120)
TERMINATE_GRACE = (10, 30)          # SIGTERM then SIGKILL grace, as in rehearse-release-migration.backup
SCHEDULER_LIMIT_SECONDS = 3 * 3600


def worst_case_seconds(cfg):
    return (sum(STEP_TIMEOUTS.values()) + cfg.int("EXIT_WAIT_SECONDS") + 2 * cfg.int("DOCKER_WAIT_SECONDS")
            + len(STEP_TIMEOUTS) * sum(TERMINATE_GRACE))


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
    digests = ("CUSTODY_SHA256", "APPROVAL_SHA256", "CERT_SHA256", "DB_CONTAINER")
    if (not re.fullmatch(r"[0-9a-f]{40}", values["REVISION"]) or any(not re.fullmatch(r"[0-9a-f]{64}", values[k]) for k in digests)
            or not re.fullmatch(r"[0-9a-f-]{36}", values["DOCKER_ID"])):
        raise ValueError("Malformed identity pin")
    if values["CHECKPOINT"] not in ("required", "skip"):
        raise ValueError("Invalid mode")
    for key in ("CHECKPOINT_CLOCK_IST", "DAY_START_IST", "DAY_END_IST"):
        if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", values[key]):
            raise ValueError(f"Invalid {key}")
    for key in ("MIN_INTERVAL_HOURS", "LEAD_HOURS", "EXIT_WAIT_SECONDS", "MAX_RESTARTS", "HEALTHY_SECONDS", "STOP_GRACE_SECONDS",
                "DOCKER_WAIT_SECONDS", "POLL_SECONDS", "PGDUMP_PORT"):
        if not values[key].isdigit() or not 1 <= int(values[key]) <= 86400 * 2:
            raise ValueError(f"{key} out of range")
    if values["CHECKPOINT"] == "required" and not all(values[k] for k in
                                                       ("PGDUMP_BINARY", "PGDUMP_SHA256", "PGDUMP_PASSFILE", "PGDUMP_HOST")):
        raise ValueError("Checkpoint requires the reviewed pg_dump pin, passfile and host")
    config = Config(values, source)
    if worst_case_seconds(config) >= SCHEDULER_LIMIT_SECONDS:
        raise ValueError("Configured waits exceed the scheduler time limit")
    return config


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


def ist_clock(seconds):
    local = datetime.fromtimestamp(seconds, IST)
    return local.hour * 60 + local.minute


def _minutes(text):
    return int(text[:2]) * 60 + int(text[3:])


def eligible(cfg, status, scrubbed_ns, now_s):
    """Deadline-aware eligibility, for an hourly trigger. Returns (run, reason).

    A run is ALWAYS eligible within LEAD_HOURS of (or after) the latest start: no interval or daytime rule can suppress it.
    Otherwise it runs inside the IST daytime window once MIN_INTERVAL_HOURS have passed since the authenticated scrub, or
    when a required checkpoint for today (IST) is still outstanding.
    """
    if scrubbed_ns is None:
        return True, "no scrub record"
    if now_s >= next_latest_start(scrubbed_ns) - cfg.int("LEAD_HOURS") * 3600:
        return True, "latest start is near or past"
    today = datetime.fromtimestamp(now_s, IST).date().isoformat()
    in_day = _minutes(cfg["DAY_START_IST"]) <= ist_clock(now_s) < _minutes(cfg["DAY_END_IST"])
    if cfg["CHECKPOINT"] == "required" and status.get("checkpoint_done_ist_date") != today and ist_clock(now_s) >= _minutes(cfg["CHECKPOINT_CLOCK_IST"]) and in_day:
        return True, "checkpoint outstanding for today"
    if in_day and now_s - scrubbed_ns // 10**9 >= cfg.int("MIN_INTERVAL_HOURS") * 3600:
        return True, "daytime slot"
    return False, "not due"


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




class Pause:
    """Maintenance pause latch honoured by the supervisor. STOP is an owner-only latch; automation never removes it.

    Created exclusively with a random nonce; only the run that created it (inode and nonce) may clear it. The owner clears it
    with --clear-failure or --acknowledge-interrupted. It lives in STATE_DIR because the adopted runtime reads only STOP.
    """
    def __init__(self, directory):
        self.path = Path(directory) / "MAINTENANCE"

    def present(self):
        return os.path.lexists(self.path)

    def create(self):
        nonce = os.urandom(16).hex()
        try:
            fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        except FileExistsError:
            return None
        with os.fdopen(fd, "w") as handle:
            handle.write(nonce)
            handle.flush()
            os.fsync(handle.fileno())
            ino = os.fstat(handle.fileno()).st_ino
        return (ino, nonce)

    def clear_if_mine(self, token):
        try:
            info = self.path.lstat()
            if (not stat.S_ISREG(info.st_mode) or info.st_ino != token[0] or info.st_uid != os.geteuid()
                    or self.path.read_text() != token[1]):
                return False
        except OSError:
            return False
        self.path.unlink()
        return True

    def clear_owner(self):
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass


class Budget:
    """Per-approval restart budget persisted across supervisor restarts, with a terminal latch the owner clears."""
    def __init__(self, directory):
        self.path = Path(directory) / "restart-budget.json"

    def read(self, digest):
        try:
            value = json.loads(self.path.read_bytes())
            if type(value) is dict and value.get("approval_sha256") == digest:
                return value
        except (OSError, ValueError):
            if self.path.exists():
                return dict(approval_sha256=digest, failures=0, latched=True)      # corrupt fails closed
        return dict(approval_sha256=digest, failures=0, latched=False)

    def write(self, value):
        _atomic_private(self.path, json.dumps(value, sort_keys=True).encode())

    def clear(self):
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass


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
        self.pause = Pause(self.dir)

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

    def fenced(self):
        """Durable launch fence: a maintenance run that failed or was interrupted needs the owner."""
        return self.read().get("last_result") in ("failed", "running")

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

    def failure(self, step, reason, deadline_s=None, fences=""):
        text = f"Dincharya maintenance FAILED at step {step if step in STEPS else 'unknown'}."
        text += " " + (fences or "Fence state unknown") + "."
        if deadline_s:
            text += f" Next latest start {iso(deadline_s)}."
        text += " Owner action required; see the host maintenance log."
        self.state.log(f"ALERT {step}: {reason}", self.clock)
        self._deliver(text, alert=True)

    def window_event(self, text):
        self.state.log("ALERT " + text, self.clock)
        self._deliver("Dincharya runtime: " + text, alert=True)

    def _deliver(self, text, alert):
        _atomic_private(self.state.alert, (iso(self.clock()) + " " + text + "\n").encode())
        if self.sender is not None:
            try:
                self.sender(text)
                self.state.log("owner notice sent", self.clock)
            except Exception as exc:       # a failed notice must not mask the underlying failure
                self.state.log("owner notice not delivered: " + type(exc).__name__, self.clock)


def read_approval(cfg):
    """The exact approval bytes must match the reviewed digest. Returns the parsed approval."""
    raw = (cfg.path("OPERATOR_ROOT") / "approval.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != cfg["APPROVAL_SHA256"]:
        raise ValueError("approval digest mismatch")
    data = json.loads(raw)
    start, end = data["start"], data["end"]
    if type(start) is not int or type(end) is not int or end <= start or type(data["owner"]) is not int or type(data["bot"]) is not int:
        raise ValueError("approval fields")
    return data


def telegram_sender(cfg, client):
    """Owner notice through the Bot API with the existing bot token file and the digest-approved owner chat.

    The exact approval bytes are verified against APPROVAL_SHA256 before the owner and bot are read; the bot id is bound by
    the token prefix as in dincharya.attended_operator.Telegram. One request, no retry, text supplied only by Notifier templates.
    """
    token_file = cfg["TELEGRAM_TOKEN_FILE"]
    if not token_file:
        return None

    def send(text):
        approval = read_approval(cfg)
        owner, bot = approval["owner"], approval["bot"]
        path = Path(token_file)
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o600 or info.st_uid != os.geteuid():
            raise PermissionError("token file")
        token = path.read_text().strip()
        if not re.fullmatch(str(bot) + r":[A-Za-z0-9_-]{20,}", token):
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
    """Explicit argv, no shell, minimal environment (never ambient PG*, tokens or passwords).

    Every command runs in its own process group. On timeout the whole group gets SIGTERM then SIGKILL and, when
    ``cleanup_staging`` is set, plaintext staging directories created during the call (daily-backup.sh uses
    /dev/shm/dincharya-daily.*) are removed. This mirrors the guarded wrapper in rehearse-release-migration.backup.
    """
    def __init__(self, cfg, staging="/dev/shm"):
        self.cfg, self.staging = cfg, Path(staging)

    def run(self, argv, *, cwd=None, timeout=3600, stdin_path=None, stdout_path=None, python_path=None, cleanup_staging=False):
        env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "LC_ALL": "C"}
        if python_path:
            env["PYTHONPATH"] = python_path
        staged = set(self.staging.glob("dincharya-daily.*")) if cleanup_staging else set()
        stdin = open(stdin_path, "rb") if stdin_path else subprocess.DEVNULL
        out = open(stdout_path, "ab") if stdout_path else subprocess.PIPE
        process = None
        try:
            process = subprocess.Popen(argv, cwd=cwd, env=env, stdin=stdin, stdout=out, stderr=subprocess.DEVNULL,
                                       start_new_session=True)
            data, _ = process.communicate(timeout=timeout)
            return Result(process.returncode, "" if stdout_path else data.decode("utf-8", "replace"))
        except (OSError, subprocess.TimeoutExpired):
            return Result(255)
        finally:
            if process is not None and process.poll() is None:
                for sig, grace in zip((signal.SIGTERM, signal.SIGKILL), TERMINATE_GRACE):
                    try:
                        os.killpg(process.pid, sig)
                        process.wait(timeout=grace)
                        break
                    except (ProcessLookupError, subprocess.TimeoutExpired):
                        pass
            if process is not None:        # descendants of an already exited leader must not survive either
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    pass
            for handle in (stdin, out, getattr(process, "stdout", None)):
                if hasattr(handle, "close"):
                    handle.close()
            if cleanup_staging:
                for leftover in set(self.staging.glob("dincharya-daily.*")) - staged:
                    if leftover.is_dir() and not leftover.is_symlink() and leftover.stat().st_uid == os.getuid():
                        shutil.rmtree(leftover, ignore_errors=True)


# ---------------------------------------------------------------- commands and plan

def _checkout(cfg):
    return str(cfg.path("CHECKOUT"))


def commands(cfg, tools):
    """The exact argv of every external step. Pure and secret-free (digests and paths only)."""
    tools = Path(tools)
    py = cfg["PYTHON"]
    return {
        "scrub_age": [py, "-B", str(tools / "scripts/daily-scrub-age.py"), "--journal", cfg["JOURNAL"], "--tip", cfg["TIP"],
                      "--journal-custody", cfg["JOURNAL_CUSTODY"]],
        "scrub": [py, "-B", "scripts/rehearse-release-migration.py", "scrub", "--container", cfg["DB_CONTAINER"],
                  "--operator-root", cfg["OPERATOR_ROOT"], "--journal", cfg["JOURNAL"], "--tip", cfg["TIP"],
                  "--journal-custody", cfg["JOURNAL_CUSTODY"]],
        "checkpoint": [py, "-B", str(tools / "scripts/daily-checkpoint.py"), "--operator-root", cfg["OPERATOR_ROOT"],
                       "--journal", cfg["JOURNAL"], "--tip", cfg["TIP"], "--journal-custody", cfg["JOURNAL_CUSTODY"],
                       "--spool", cfg["SPOOL_DIR"], "--cert", cfg["CERT"], "--cert-sha256", cfg["CERT_SHA256"],
                       "--clock", cfg["CHECKPOINT_CLOCK_IST"], "--pgdump", cfg["PGDUMP_BINARY"] or "<unset>",
                       "--pgdump-sha256", cfg["PGDUMP_SHA256"] or "<unset>", "--passfile", cfg["PGDUMP_PASSFILE"] or "<unset>",
                       "--host", cfg["PGDUMP_HOST"] or "<unset>", "--port", cfg["PGDUMP_PORT"]],
        "backup": ["bash", "scripts/daily-backup.sh", "--spool", cfg["DB_CONTAINER"], cfg["SPOOL_DIR"], cfg["CERT"], cfg["CERT_SHA256"]],
        "health": ["docker", "exec", "-i", cfg["DB_CONTAINER"], "bash", "-s"],
        "worker": ["env", "-u", "PGHOST", "-u", "PGUSER", "-u", "PGPASSWORD", "-u", "PGPASSFILE", "-u", "PGDATABASE",
                   "DINCHARYA_MODEL_MODE=" + MODEL_MODE, "bash", "scripts/daily-host.sh", cfg["REVISION"],
                   cfg["COMPOSE_ENV"], "daily", cfg["CUSTODY_SHA256"]],
    }


def plan(cfg, tools):
    cmds = commands(cfg, tools)
    return [
        ("precheck", f"release {cfg['REVISION'][:12]} clean and manifest-verified in {_checkout(cfg)}; pinned docker daemon and database container; operator root private", None),
        ("park", "supervised: create the maintenance pause (STATE_DIR/MAINTENANCE) so the supervisor stops the operator; "
                 "unsupervised: create STOP if absent. STOP is never removed by automation.", None),
        ("wait_exit", f"bounded {cfg['EXIT_WAIT_SECONDS']}s: worker lock acquired and no operator container on the pinned daemon", None),
        ("scrub", "full parked journal scrub first (recovers a stale journal); timestamp must be new and from this run", cmds["scrub"]),
        ("checkpoint", "journal-bound checkpoint_pg.daily; 'deferred' before its IST gate is recorded as not completed"
                       if cfg["CHECKPOINT"] == "required" else "SKIPPED by configuration (reported)", cmds["checkpoint"]),
        ("backup", "encrypted pg_dump spool (plaintext only in /dev/shm; process group and staging cleaned on timeout)", cmds["backup"]),
        ("health", "beta.health() via bash in the database container; poller and worker must be exactly false", cmds["health"]),
        ("record", f"scrub-log entry; next latest start = scrub + {SCRUB_MAX_S // 3600}h - {SCRUB_MARGIN_S // 3600}h", None),
        ("restart", "supervised: clear the pause this run created (last, after all fallible work); the supervisor revalidates and "
                    "relaunches. STOP, if present, stays: only the owner removes it.", None),
    ]


def print_plan(cfg, tools, out=sys.stdout):
    print("DRY RUN: only the configuration file was read. No command ran; no state, lock, pause or STOP was touched.", file=out)
    for number, (step, text, argv) in enumerate(plan(cfg, tools), 1):
        print(f"{number}. {step}: {text}", file=out)
        if argv:
            print("     argv: " + " ".join(argv), file=out)
    print("On any failure: the pause or STOP stays, local log + ALERT file" + (" + owner Telegram notice" if cfg["TELEGRAM_TOKEN_FILE"] else "")
          + ", status latches until the owner acknowledges, no unattended retry.", file=out)


# ---------------------------------------------------------------- docker helpers

_ID = re.compile(r"[0-9a-f]{12,64}")


def docker_ready(cfg, runner):
    probe = runner.run(["docker", "info", "--format", "{{.ID}}"], timeout=30)
    return probe.rc == 0 and probe.out.strip() == cfg["DOCKER_ID"]


def wait_docker(cfg, runner, sleep, monotonic):
    end = monotonic() + cfg.int("DOCKER_WAIT_SECONDS")
    while not docker_ready(cfg, runner):
        if monotonic() >= end:
            return False
        sleep(cfg.int("POLL_SECONDS"))
    return True


def operator_ids(cfg, runner, step="wait_exit"):
    """Operator containers (project and service labels) on the pinned daemon, running or not yet exited."""
    if not docker_ready(cfg, runner):
        raise MaintenanceError(step, "docker daemon identity")
    result = runner.run(["docker", "ps", "-q", "--filter", "label=com.docker.compose.project=dincharya-personal",
                         "--filter", "label=com.docker.compose.service=operator"], timeout=60)
    ids = result.out.split()
    if result.rc or any(not _ID.fullmatch(i) for i in ids):
        raise MaintenanceError(step, "container listing failed")
    return ids


# ---------------------------------------------------------------- maintenance

def precheck(cfg, runner):
    checkout = _checkout(cfg)
    timeout = STEP_TIMEOUTS["precheck"] // 5
    head = runner.run(["git", "-C", checkout, "rev-parse", "HEAD"], timeout=timeout)
    if head.rc or head.out.strip() != cfg["REVISION"]:
        raise MaintenanceError("precheck", "checkout is not the approved revision")
    dirty = runner.run(["git", "-C", checkout, "status", "--porcelain"], timeout=timeout)
    if dirty.rc or dirty.out.strip():
        raise MaintenanceError("precheck", "checkout is not clean")
    if runner.run(["sha256sum", "--quiet", "-c", "docs/daily-release.sha256"], cwd=checkout, timeout=timeout).rc:
        raise MaintenanceError("precheck", "release manifest mismatch")
    if not docker_ready(cfg, runner):
        raise MaintenanceError("precheck", "docker daemon identity")
    db = runner.run(["docker", "inspect", "-f", "{{.Id}}", cfg["DB_CONTAINER"]], timeout=timeout)
    if db.rc or db.out.strip() != cfg["DB_CONTAINER"]:
        raise MaintenanceError("precheck", "database container identity")
    root = cfg.path("OPERATOR_ROOT")
    try:
        info = root.lstat()
    except OSError:
        raise MaintenanceError("precheck", "operator root unavailable") from None
    if root.is_symlink() or stat.S_IMODE(info.st_mode) != 0o700 or info.st_uid != os.geteuid():
        raise MaintenanceError("precheck", "operator root not private")


def authenticated_scrub_ns(cfg, runner, tools):
    """Authenticated journal manifest scrub time via the release code, or None when it cannot be read."""
    result = runner.run(commands(cfg, tools)["scrub_age"], cwd=_checkout(cfg), timeout=STEP_TIMEOUTS["scrub_age"],
                        python_path=_checkout(cfg))
    try:
        value = json.loads(result.out)["scrubbed_ns"] if result.rc == 0 else None
    except (ValueError, KeyError, TypeError):
        return None
    return value if type(value) is int and value > 0 else None


def fence_text(cfg, state):
    return "STOP " + ("present" if stop_present(cfg.path("OPERATOR_ROOT")) else "absent") + ", maintenance pause " + \
           ("present" if state.pause.present() else "absent")


def run_maintenance(cfg, runner, tools, *, state, notifier, clock=time.time, sleep=time.sleep, monotonic=time.monotonic,
                    force=False, clear_failure=False, acknowledge_interrupted=False):
    """Returns 0 pass, not due or acknowledged; 1 step failure; 3 fenced; 4 docker not ready (deferred); 75 busy."""
    state.ensure()
    lock = FileLock(state.dir / "maintenance.lock")
    if not lock.try_acquire():
        state.log("another maintenance run is active; refusing", clock)
        return 75
    try:
        previous = state.read()
        if clear_failure or acknowledge_interrupted:
            expected = "failed" if clear_failure else "running"
            if previous.get("last_result") != expected:
                state.log(f"nothing to acknowledge: last result is {previous.get('last_result')}", clock)
                return 3
            state.pause.clear_owner()
            if state.alert.exists():
                state.alert.unlink()
            state.write(dict(previous, last_result="cleared"))
            state.log(f"owner acknowledged {expected} maintenance; pause cleared (STOP, if present, is untouched)", clock)
            return 0
        if state.fenced():
            state.log("earlier maintenance failed or was interrupted and the owner has not acknowledged it; refusing", clock)
            return 3
        now = int(clock())
        authenticated = authenticated_scrub_ns(cfg, runner, tools)
        scrubbed = authenticated if authenticated is not None else previous.get("scrubbed_ns")
        run, why = eligible(cfg, previous, scrubbed, now)
        if not run and not force:
            state.log("not due: " + why, clock)
            return 0
        if not wait_docker(cfg, runner, sleep, monotonic):
            state.log("docker not ready within bound; deferred without latching", clock)
            if scrubbed is not None and now >= next_latest_start(scrubbed):
                notifier.window_event("maintenance deferred: Docker is not ready and the latest start has passed")
            return 4
        started = int(clock())
        if scrubbed is not None and started > next_latest_start(scrubbed):
            state.log("WARNING started after the latest-start deadline; the runtime may already have refused authority operations", clock)
        state.write(dict(previous, started=started, last_result="running", scrubbed_ns=previous.get("scrubbed_ns")))
        worker_lock = FileLock(state.dir / "worker.lock")
        pause_token = None
        step = "precheck"
        try:
            state.log(f"precheck ({why})", clock)
            precheck(cfg, runner)
            step = "park"
            root = cfg.path("OPERATOR_ROOT")
            if lock_is_held(state.dir / "supervisor.lock"):
                pause_token = state.pause.create()
                if pause_token is None:
                    raise MaintenanceError("park", "maintenance pause already exists")
                state.log("park: supervised; maintenance pause created", clock)
            else:
                created = create_stop(root)
                state.log("park: no supervisor; STOP " + ("created" if created else "already present") + " and it stays for the owner", clock)
            step = "wait_exit"
            if not worker_lock.acquire(cfg.int("EXIT_WAIT_SECONDS"), sleep, monotonic, cfg.int("POLL_SECONDS")):
                raise MaintenanceError("wait_exit", "supervised worker did not exit in time")
            end = monotonic() + cfg.int("EXIT_WAIT_SECONDS")
            while operator_ids(cfg, runner):
                if monotonic() >= end:
                    raise MaintenanceError("wait_exit", "operator container did not exit in time")
                sleep(cfg.int("POLL_SECONDS"))
            cmds = commands(cfg, tools)
            step = "scrub"
            state.log("scrub", clock)
            scrub = runner.run(cmds["scrub"], cwd=_checkout(cfg), timeout=STEP_TIMEOUTS["scrub"], python_path=_checkout(cfg))
            try:
                scrubbed_ns = json.loads(scrub.out)["scrubbed_ns"] if scrub.rc == 0 else None
            except (ValueError, KeyError, TypeError):
                scrubbed_ns = None
            if (type(scrubbed_ns) is not int or not started * 10**9 <= scrubbed_ns <= (clock() + 60) * 10**9
                    or scrubbed_ns <= (previous.get("scrubbed_ns") or 0)):
                raise MaintenanceError("scrub", "scrub failed or its timestamp is not new from this run")
            step = "checkpoint"
            checkpoint = "skipped"
            if cfg["CHECKPOINT"] == "required":
                state.log("checkpoint", clock)
                done = runner.run(cmds["checkpoint"], cwd=_checkout(cfg), timeout=STEP_TIMEOUTS["checkpoint"],
                                  python_path=_checkout(cfg))
                last = done.out.strip().splitlines()[-1] if done.out.strip() else ""
                if done.rc or last not in ("checkpoint sealed", "checkpoint deferred"):
                    raise MaintenanceError("checkpoint", "checkpoint step failed")
                checkpoint = last.split()[1]
            else:
                state.log("WARNING checkpoint skipped by configuration", clock)
            step = "backup"
            state.log("backup", clock)
            if runner.run(cmds["backup"], cwd=_checkout(cfg), timeout=STEP_TIMEOUTS["backup"], stdout_path=state.dir / "backup.out",
                          cleanup_staging=True).rc:
                raise MaintenanceError("backup", "encrypted backup failed")
            step = "health"
            state.log("health", clock)
            summary = check_health(runner.run(cmds["health"], stdin_path=str(Path(_checkout(cfg)) / "scripts/daily-health.sh"),
                                              timeout=STEP_TIMEOUTS["health"]))
            step = "record"
            now = clock()
            nxt = next_latest_start(scrubbed_ns)
            entry = (f"{iso(now)} scrubbed={iso(scrubbed_ns // 10**9)} next_latest_start={iso(nxt)} ({iso(nxt, IST)}) "
                     f"expiry={iso(scrub_expiry(scrubbed_ns))} checkpoint={checkpoint}")
            fd = os.open(state.scrub_log, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "a") as handle:
                handle.write(entry + "\n")
            done_date = datetime.fromtimestamp(now, IST).date().isoformat() if checkpoint == "sealed" else previous.get("checkpoint_done_ist_date")
            # "pass" means: fresh scrub from this run, encrypted backup exit 0, health clean and parked. The checkpoint field says
            # separately whether the journal-bound checkpoint was sealed, deferred (not completed; next due run performs it) or skipped.
            state.write(dict(started=started, finished=int(now), last_result="pass", scrubbed_ns=scrubbed_ns, next_latest_start=nxt,
                             scrub_expiry=scrub_expiry(scrubbed_ns), health=summary, checkpoint=checkpoint,
                             checkpoint_done_ist_date=done_date))
            state.log("record: " + entry, clock)
            if summary["oldest_due_seconds"] > 0:
                state.log(f"NOTE reminders due during downtime ({summary['pending']} pending, oldest {summary['oldest_due_seconds']}s); "
                          "the runtime cancels slots older than its 5 minute lookback instead of sending them late", clock)
            step = "restart"
            if pause_token is None:
                state.log("restart: no supervisor was running; STOP stays and only the owner removes it", clock)
            else:
                if not state.pause.clear_if_mine(pause_token):       # the last fallible action
                    raise MaintenanceError("restart", "maintenance pause changed; it remains")
                pause_token = None
                state.log("restart: maintenance pause cleared; the supervisor revalidates before relaunch", clock)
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
    state.write(dict(previous, started=started, finished=int(clock()), last_result="failed", failed_step=step))
    notifier.failure(step, reason, deadline, fence_text(cfg, state))
    return 1


def check_health(result):
    try:
        row = json.loads(result.out.strip().splitlines()[-1]) if result.rc == 0 else None
        ok = (isinstance(row, dict) and row["enabled"] is True and row["poller"] is False and row["worker"] is False
              and row["uncertain"] == 0 and row["ui_unsettled"] == 0
              and all(type(row[k]) is int and row[k] >= 0 for k in ("pending", "oldest_due_seconds", "uncertain", "ui_unsettled")))
    except (ValueError, KeyError, IndexError, TypeError):
        ok = False
    if not ok:
        raise MaintenanceError("health", "health probe failed, runtime not parked, or uncertain work")
    return dict(pending=row["pending"], oldest_due_seconds=row["oldest_due_seconds"])


# ---------------------------------------------------------------- supervisor

class StuckWorker(Exception):
    pass


def park_worker(cfg, runner, proc, sleep, clock, state):
    """Stop the operator container gracefully, end the launcher, then verify no operator container remains."""
    grace, poll = cfg.int("STOP_GRACE_SECONDS"), cfg.int("POLL_SECONDS")
    try:
        ids = operator_ids(cfg, runner, "park")
    except MaintenanceError:
        ids = []
    if ids:
        runner.run(["docker", "stop", "--time", str(grace)] + ids, timeout=grace + 60)
    end = clock() + grace
    while proc.poll() is None and clock() < end:
        sleep(poll)
    if proc.poll() is None:
        proc.terminate()
        sleep(poll)
        if proc.poll() is None:
            proc.kill()
    proc.wait()
    end = clock() + grace
    while True:
        try:
            if not operator_ids(cfg, runner, "park"):
                return
        except MaintenanceError:
            pass
        if clock() >= end:
            raise StuckWorker()
        sleep(poll)


def window_state(cfg, now):
    """'ok', 'expired' or 'invalid' (unreadable or digest mismatch: fail closed)."""
    try:
        approval = read_approval(cfg)
    except (OSError, ValueError, KeyError, TypeError):
        return "invalid"
    if now >= approval["end"]:
        return "expired"
    return "ok" if now >= approval["start"] else "early"


def launch_fence(cfg, state, now):
    """None when launch is allowed, 'expired' at window end, otherwise a short reason."""
    verdict = window_state(cfg, now)
    if verdict == "expired":
        return "expired"
    if verdict != "ok":
        return "approval " + verdict
    if stop_present(cfg.path("OPERATOR_ROOT")):
        return "STOP present"
    if state.pause.present():
        return "maintenance pause present"
    if state.fenced():
        return "maintenance failed or interrupted; owner acknowledgement required"
    return None


def supervise(cfg, runner, spawn, tools, *, state, notifier, clock=time.time, sleep=time.sleep, halt=lambda: False):
    """Keep exactly one worker alive inside the approval window. Returns a reason string."""
    state.ensure()
    root = cfg.path("OPERATOR_ROOT")
    singleton = FileLock(state.dir / "supervisor.lock")
    if not singleton.try_acquire():
        state.log("another supervisor is active", clock)
        return "already_running"
    poll, grace = cfg.int("POLL_SECONDS"), cfg.int("STOP_GRACE_SECONDS")
    budget = Budget(state.dir)
    try:
        while not halt():
            try:
                digest = cfg["APPROVAL_SHA256"]
                record = budget.read(digest)
            except (OSError, ValueError):
                record = dict(approval_sha256=cfg["APPROVAL_SHA256"], failures=0, latched=True)
            if record["latched"]:
                state.log("restart budget exhausted; the owner must clear the latch", clock)
                return "restart_latched"
            fence = launch_fence(cfg, state, clock())
            if fence == "expired":
                return _expire(root, notifier)
            if fence:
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
                fence = launch_fence(cfg, state, clock())     # revalidate under the lock, immediately before spawning
                if fence == "expired":
                    return _expire(root, notifier)
                if fence:
                    sleep(poll)
                    continue
                try:
                    existing = operator_ids(cfg, runner, "launch")
                except MaintenanceError:
                    existing = ["unknown"]
                if existing:
                    state.log("operator container already exists on the pinned daemon; not launching", clock)
                    sleep(poll)
                    continue
                state.log("starting operator", clock)
                proc = spawn(commands(cfg, tools)["worker"], _checkout(cfg))
                began = clock()
                parking = None
                verdict = "ok"
                while proc.poll() is None:
                    now = clock()
                    verdict = window_state(cfg, now)
                    if parking is None:
                        if halt() or verdict != "ok" or state.pause.present():
                            parking = now
                        elif stop_present(root):
                            parking = now + grace
                    if parking is not None and now >= parking:
                        try:
                            park_worker(cfg, runner, proc, sleep, clock, state)
                        except StuckWorker:
                            create_stop(root)
                            notifier.window_event("operator could not be confirmed stopped; STOP installed. Owner review required.")
                            return "worker_stuck"
                        break
                    sleep(poll)
                proc.wait()
                state.log(f"operator exited rc={proc.returncode}", clock)
                try:
                    leftover = operator_ids(cfg, runner, "park")
                except MaintenanceError:
                    leftover = ["unknown"]
                if leftover:
                    try:
                        park_worker(cfg, runner, proc, sleep, clock, state)
                    except StuckWorker:
                        create_stop(root)
                        notifier.window_event("operator container remains after exit; STOP installed. Owner review required.")
                        return "worker_stuck"
                if verdict == "expired" or window_state(cfg, clock()) == "expired":
                    return _expire(root, notifier)
                if halt() or stop_present(root) or state.pause.present() or verdict != "ok":
                    continue
                record = budget.read(digest)
                record["failures"] = 1 if clock() - began >= cfg.int("HEALTHY_SECONDS") else record["failures"] + 1
                if record["failures"] > cfg.int("MAX_RESTARTS"):
                    record["latched"] = True
                budget.write(record)
                if record["latched"]:
                    create_stop(root)
                    notifier.window_event(f"operator exited unexpectedly {record['failures']} times for this approval; "
                                          "STOP installed. Owner review required.")
                    return "restart_limit"
            finally:
                worker_lock.release()
            sleep(min(300, 10 * 2 ** (record["failures"] - 1)))
        return "halted"
    finally:
        singleton.release()


def _expire(root, notifier):
    create_stop(root)
    notifier.window_event("approval window ended; STOP installed. Renewal needs owner authorization.")
    return "window_ended"


def _docker_ready(cfg, runner, sleep, clock, halt, state):
    """Wait (bounded, not counted as a failure) for the pinned Docker daemon after login or reboot."""
    end = clock() + cfg.int("DOCKER_WAIT_SECONDS")
    while not halt():
        if docker_ready(cfg, runner):
            return True
        if clock() >= end:
            state.log("docker not ready within bound", clock)
            return False
        sleep(cfg.int("POLL_SECONDS"))
    return False
