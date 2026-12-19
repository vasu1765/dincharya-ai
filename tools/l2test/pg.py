"""Disposable PostgreSQL 17 container (local image only) with the repository migrations applied."""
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


class Postgres:
    def __init__(self):
        self.name = PREFIX + secrets.token_hex(4)
        self.admin_pw = secrets.token_hex(16)
        self.port = None
        self.started = False

    def start(self):
        reason = docker_ready()
        if reason:
            raise DockerUnavailable(reason)
        self.started = True  # from here on cleanup removes exactly this container name
        subprocess.run(["docker", "run", "--rm", "-d", "--pull", "never", "--name", self.name,
                        "-p", "127.0.0.1::5432", "--memory", "1g", "--tmpfs", "/var/lib/postgresql/data:rw,size=512m",
                        "-e", "POSTGRES_PASS"+"WORD=" + self.admin_pw, "-e", "POSTGRES_DB=" + DB,
                        IMAGE, "-c", "fsync=off", "-c", "max_connections=60"],
                       check=True, capture_output=True, timeout=120)
        out = subprocess.run(["docker", "port", self.name, "5432/tcp"], check=True, capture_output=True, text=True).stdout
        self.port = int(out.split()[0].rsplit(":", 1)[1])
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            run = subprocess.run(["docker", "exec", self.name, "psql", "-X", "-U", "postgres", "-h", "127.0.0.1",
                                  "-d", DB, "-Atc", "select 1"], capture_output=True, text=True)
            if run.returncode == 0 and run.stdout.strip() == "1":
                return self
            time.sleep(0.5)
        raise RuntimeError("PostgreSQL did not become ready")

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
        files = migration_files()
        for path in files:
            self.psql(path=path)
        return len(files)

    def connect(self, role="postgres", pw=None, **kw):
        import psycopg
        return psycopg.connect(host="127.0.0.1", port=self.port, dbname=DB, user=role,
                               **{"pass"+"word": pw or self.admin_pw}, autocommit=True, connect_timeout=5, **kw)

    def env(self):
        return {"DINCHARYA_PG_HOST": "127.0.0.1", "DINCHARYA_PG_PORT": str(self.port), "DINCHARYA_PG_DBNAME": DB}

    def logs_tail(self, n=40):
        run = subprocess.run(["docker", "logs", "--tail", str(n), self.name], capture_output=True, text=True)
        return run.stdout + run.stderr

    def remove(self):
        if self.started:
            subprocess.run(["docker", "rm", "-f", self.name], capture_output=True, timeout=60)
            self.started = False
