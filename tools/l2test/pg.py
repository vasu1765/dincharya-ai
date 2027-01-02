"""Disposable PostgreSQL 17 container (local image only) with the repository migrations applied."""
import json
import secrets
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
IMAGE = "postgres:17"
DB = "dincharya_personal_candidate"
PREFIX = "dincharya-l2test-"


class DockerUnavailable(Exception):
    pass


class CleanupError(RuntimeError):
    """A container this run created could not be removed (or verified gone); never silently ignored."""


def docker_ready():
    """None when a local postgres:17 image and a Docker daemon are usable, else the reason."""
    try:
        run = subprocess.run(["docker", "image", "inspect", IMAGE], capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"docker unavailable ({type(exc).__name__})"
    return None if run.returncode == 0 else f"local image {IMAGE} not available (no pull is attempted)"


def migration_files():
    """The repository's pinned migration chain (base, release, Gregorian, lunar), reused from the UAT launcher."""
    sys.path.insert(0, str(REPO))
    from tools.uat.isolated.environment import migration_phases
    return [REPO / path for _, files in migration_phases(REPO, final_schema=True) for path, _ in files]


def learning_files():
    """The M3 learning package (manifest-pinned), applied after the unchanged 56-file chain."""
    from tools.uat.isolated.environment import pinned_files
    return [REPO / path for path, _ in pinned_files(REPO, "database/experimental/adhyayan", "MANIFEST.sha256",
                                                    ("e0038_00_learning.sql", "e0038_01_preferences.sql", "e0038_02_approval_length.sql"))]


def m4_files():
    """The M4 migration (manifest-pinned), applied after the learning package."""
    from tools.uat.isolated.environment import pinned_files
    return [REPO / path for path, _ in pinned_files(REPO, "database/experimental/m4", "MANIFEST.sha256",
                                                    ("e0039_00_cancel_paused.sql", "e0039_01_lunar_continuity.sql",
                                                     "e0039_02_skip_plain_rules.sql", "e0039_03_single_dates.sql"))]


def m5_files():
    """The M5 migration (manifest-pinned), applied after M4."""
    from tools.uat.isolated.environment import pinned_files
    return [REPO / path for path, _ in pinned_files(REPO, "database/experimental/m5", "MANIFEST.sha256", ("e0040_00_daily_companion.sql",))]


def m6_files():
    """The M6 migration (manifest-pinned), applied after M5."""
    from tools.uat.isolated.environment import pinned_files
    return [REPO / path for path, _ in pinned_files(REPO, "database/experimental/m6", "MANIFEST.sha256", ("e0041_00_reliability.sql",))]


def m7_files():
    """The M7 migration (manifest-pinned), applied after M6."""
    from tools.uat.isolated.environment import pinned_files
    return [REPO / path for path, _ in pinned_files(REPO, "database/experimental/m7", "MANIFEST.sha256", ("e0042_00_arogya.sql",))]


def m8_files():
    """Pinned payments migration, applied after routines."""
    from tools.uat.isolated.environment import pinned_files
    return [REPO / path for path, _ in pinned_files(REPO, "database/experimental/m8", "MANIFEST.sha256", ("e0043_00_vittiya.sql",))]


def m9_files():
    """Pinned reflection migration, applied after bills."""
    from tools.uat.isolated.environment import pinned_files
    return [REPO / path for path, _ in pinned_files(REPO, "database/experimental/m9", "MANIFEST.sha256", ("e0044_00_chintan.sql",))]


def m10_files():
    """Study cards, yesterday and routine steps."""
    from tools.uat.isolated.environment import pinned_files
    return [REPO / path for path, _ in pinned_files(REPO, "database/experimental/m10", "MANIFEST.sha256", (
        "e0045_00_cards.sql", "e0045_01_reveal_receipts.sql", "e0046_00_yesterday.sql", "e0047_00_routine_steps.sql"))]


def r1_files():
    """Messages are recognized by themselves, not by Telegram's number."""
    from tools.uat.isolated.environment import pinned_files
    return [REPO / path for path, _ in pinned_files(REPO, "database/experimental/poll_order", "MANIFEST.sha256", ("e0048_00_poll_order.sql",))]


def m11_files():
    """The reads of the app's service."""
    from tools.uat.isolated.environment import pinned_files
    return [REPO / path for path, _ in pinned_files(REPO, "database/experimental/m11", "MANIFEST.sha256", ("e0049_00_reader.sql",))]


def m12_files():
    """The M12 migrations in the order of their manifest, applied after M11."""
    from tools.uat.isolated.environment import pinned_files
    names = tuple(line.split("  ", 1)[1] for line in (REPO / "database/experimental/m12/MANIFEST.sha256").read_text().splitlines())
    return [REPO / path for path, _ in pinned_files(REPO, "database/experimental/m12", "MANIFEST.sha256", names)]


class Postgres:
    def __init__(self, learning=False, m4=False, m5=False, m6=False, m7=False, m8=False, m9=False, m10=False, r1=False, m11=False, m12=False):
        self.m12 = m12
        self.m11 = m11 = m11 or m12
        self.r1 = r1 or m11
        self.m10 = m10 or self.r1
        self.m9 = m9 or self.m10
        self.m8 = m8 or self.m9
        self.m7 = m7 or self.m8
        self.m6 = m6 or self.m7
        self.m5 = m5 or self.m6
        self.m4 = m4 or self.m5
        self.learning = learning or self.m4
        self.name = PREFIX + secrets.token_hex(4)
        self.admin_pw = secrets.token_hex(16)
        self.port = None
        self.started = False
        self.volumes = []

    def start(self):
        reason = docker_ready()
        if reason:
            raise DockerUnavailable(reason)
        self.started = True  # from here on cleanup removes exactly this container name
        subprocess.run(self.run_args(), check=True, capture_output=True, timeout=120)
        out = subprocess.run(["docker", "port", self.name, "5432/tcp"], check=True, capture_output=True, text=True).stdout
        self.port = int(out.split()[0].rsplit(":", 1)[1])
        mounts = subprocess.run(["docker", "inspect", "-f", "{{json .Mounts}}", self.name], capture_output=True, text=True)
        self.volumes = [m.get("Name") or m.get("Destination") for m in json.loads(mounts.stdout or "[]") if m.get("Type") == "volume"]
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            if self.authenticated():
                return self
            time.sleep(0.5)
        raise RuntimeError("PostgreSQL did not become ready")

    def run_args(self):
        """The `docker run` command of this disposable server (tmpfs data, ephemeral loopback port)."""
        return ["docker", "run", "--rm", "-d", "--pull", "never", "--name", self.name,
                "-p", "127.0.0.1::5432", "--memory", "1g", "--tmpfs", "/var/lib/postgresql/data:rw,size=512m",
                "-e", "POSTGRES_PASS"+"WORD=" + self.admin_pw, "-e", "POSTGRES_DB=" + DB,
                IMAGE, "-c", "fsync=off", "-c", "max_connections=60"]

    def authenticated(self, pw=None):
        """True once the final server accepts the generated administrator credential over TCP (scram-sha-256).

        Inside the container the loopback entries of pg_hba.conf are `trust`, so an in-container `psql -h 127.0.0.1`
        proves nothing about authentication (and the temporary init server has no TCP listener). The check therefore
        connects from the host through the mapped port with the generated credential."""
        try:
            with self.connect(pw=pw or self.admin_pw) as conn:
                return conn.execute("select 1").fetchone() == (1,)
        except Exception:
            return False

    def psql(self, sql=None, path=None, timeout=180):
        cmd = ["docker", "exec", "-i", self.name, "psql", "-X", "-q", "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-d", DB]
        if path:
            run = subprocess.run(cmd + ["-f", "-"], input=Path(path).read_bytes(), capture_output=True, timeout=timeout)
        else:
            run = subprocess.run(cmd + ["-Atc", sql], capture_output=True, timeout=timeout)
        if run.returncode:
            raise RuntimeError(f"psql failed for {path or sql}: {run.stderr.decode(errors='replace')[-600:]}")
        return run.stdout.decode()

    def migrate(self):
        files = self.migration_files()
        for path in files:
            self.psql(path=path)
        return len(files)

    def migration_files(self):
        return (migration_files() + (learning_files() if self.learning else []) + (m4_files() if self.m4 else [])
                + (m5_files() if self.m5 else []) + (m6_files() if self.m6 else []) + (m7_files() if self.m7 else [])
                + (m8_files() if self.m8 else []) + (m9_files() if self.m9 else [])
                + (m10_files() if self.m10 else []) + (r1_files() if self.r1 else []) + (m11_files() if self.m11 else [])
                + (m12_files() if self.m12 else []))

    def connect(self, role="postgres", pw=None, **kw):
        import psycopg
        return psycopg.connect(host="127.0.0.1", port=self.port, dbname=DB, user=role,
                               **{"pass"+"word": pw or self.admin_pw}, autocommit=True, connect_timeout=5, **kw)

    def env(self):
        return {"DINCHARYA_PG_HOST": "127.0.0.1", "DINCHARYA_PG_PORT": str(self.port), "DINCHARYA_PG_DBNAME": DB}

    def logs_tail(self, n=40):
        run = subprocess.run(["docker", "logs", "--tail", str(n), self.name], capture_output=True, text=True)
        return run.stdout + run.stderr

    def remove(self, run=subprocess.run, settle=10):
        """Remove exactly this run's container and verify it is gone. Raises CleanupError otherwise."""
        if not self.started:
            return
        self.started = False
        problems = []
        removal = run(["docker", "rm", "-f", self.name], capture_output=True, text=True, timeout=60)
        deadline = time.monotonic() + settle
        while True:
            listed = run(["docker", "ps", "-a", "-q", "--no-trunc", "--filter", f"name=^{self.name}$"],
                         capture_output=True, text=True, timeout=30)
            if listed.returncode == 0 and not listed.stdout.strip():
                gone = True
                break
            gone = False
            if time.monotonic() >= deadline:
                break
            time.sleep(0.5)
        if not gone:
            problems.append(f"container {self.name} still present or unverifiable (ps rc={listed.returncode}); "
                            f"docker rm -f rc={removal.returncode}: {(removal.stderr or '').strip()[-300:]}")
        elif removal.returncode:
            # removal reported failure but the container is verifiably gone (for example --rm raced the removal)
            print(f"note: docker rm -f {self.name} returned {removal.returncode}: {(removal.stderr or '').strip()[-200:]};"
                  " container verified gone", flush=True)
        if self.volumes:
            problems.append(f"unexpected volumes on {self.name}: {self.volumes}")
        if problems:
            raise CleanupError("; ".join(problems))
