"""Fail-closed target binding for the isolated acceptance suite.

A Target is only constructed through Target.create(), which validates every field together. Any ambiguity,
production-looking name, inherited production environment or path outside a test-owned temporary root raises
TargetRefused. Nothing here connects to anything; verify_observed() checks identity that a caller observed.
"""
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import secrets
import tempfile

DB_PREFIX = "dincharya_uat_isolated_"
LABEL = "org.dincharya.uat-isolated"
NONCE = re.compile(r"[0-9a-f]{12,24}")
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
# Image pins copied from tests/native_fresh_recovery.sh (checked against that file by the offline tests).
PG_IMAGE = "sha256:ff87138949ad9a46f32ff23bd6852b52ce024a13dffe9b4087be98292cdd3b4f"
APP_IMAGE = "sha256:fff0b1b58321339ad0de04804548cb8ff14c9a929e6eead08ce3cd96535493ca"
# Reserved synthetic Telegram id range (real ids are far below 9e11): owner and bot ids must be inside it.
SYNTHETIC = range(900_000_000_000, 900_001_000_000)
SYNTHETIC_OWNER, SYNTHETIC_BOT = 900_000_000_101, 900_000_000_102
PRODUCTION_ENV_PREFIXES = ("DINCHARYA_", "TELEGRAM_", "PG", "N8N_")
PRODUCTION_ENV_NAMES = ("DATABASE_URL",)
FORBIDDEN_DB = re.compile(r"personal", re.I)
FORBIDDEN_COMPOSE = ("dincharya-personal",)
SOCKET_LIMIT = 100  # sun_path is 108 bytes on Linux


class TargetRefused(Exception):
    """The target is not an authorized disposable isolated target."""


def refuse(condition, message):
    if condition:
        raise TargetRefused(message)


def forbidden_roots(home=None):
    home = Path(home or os.path.expanduser("~"))
    return (home / ".local" / "state", home / ".dincharya-uat")


def inside(path, root):
    path, root = Path(os.path.realpath(path)), Path(os.path.realpath(root))
    return path == root or root in path.parents


def check_environment(env, runner_set=None):
    """Refuse inherited production-looking variables unless the runner itself set that exact value."""
    runner_set = dict(runner_set or {})
    for name, value in env.items():
        looks = name.startswith(PRODUCTION_ENV_PREFIXES) or name in PRODUCTION_ENV_NAMES
        if looks and runner_set.get(name) != value:
            raise TargetRefused(f"inherited production-looking environment variable {name} refused")


def load_deny_pins(path):
    """Owner-supplied, untracked file {"user_ids": [...], "bot_ids": [...]} of production numeric ids."""
    refuse(path is None or not Path(path).is_file(), "deny-pins file absent: live mode refused")
    refuse(Path(path).stat().st_mode & 0o077, "deny-pins file must be owner-only (0600)")
    data = json.loads(Path(path).read_text())
    refuse(not isinstance(data, dict) or set(data) != {"user_ids", "bot_ids"}
           or not all(isinstance(data[k], list) and data[k] and all(type(i) is int for i in data[k]) for k in data),
           "deny-pins file malformed or empty")
    return {"user_ids": frozenset(data["user_ids"]), "bot_ids": frozenset(data["bot_ids"])}


@dataclass(frozen=True)
class Target:
    nonce: str
    database: str
    root: Path
    socket_dir: Path
    label: str
    pg_image: str
    app_image: str
    owner_id: int
    bot_id: int
    state_dir: Path
    stop_file: Path
    journal_dir: Path
    keys_dir: Path
    compose_project: str

    @staticmethod
    def new_nonce():
        return secrets.token_hex(12)

    @classmethod
    def create(cls, root, nonce=None, *, env=None, runner_set=None, owner_id=SYNTHETIC_OWNER, bot_id=SYNTHETIC_BOT,
               pg_image=PG_IMAGE, app_image=APP_IMAGE, database=None, label=None, compose_project=None,
               allowed_base=None, home=None):
        check_environment(os.environ if env is None else env, runner_set)
        nonce = nonce or cls.new_nonce()
        refuse(not isinstance(nonce, str) or not NONCE.fullmatch(nonce), "nonce must be 12-24 lowercase hex")
        database = DB_PREFIX + nonce if database is None else database
        refuse(database != DB_PREFIX + nonce or FORBIDDEN_DB.search(database),
               "database name must be exactly dincharya_uat_isolated_<nonce>")
        label = nonce if label is None else label
        refuse(label != nonce, "container label nonce must equal the target nonce")
        compose_project = f"dincharya-uat-isolated-{nonce}" if compose_project is None else compose_project
        refuse(compose_project in FORBIDDEN_COMPOSE or compose_project != f"dincharya-uat-isolated-{nonce}",
               "compose project must be dincharya-uat-isolated-<nonce>, never a personal project")
        refuse(pg_image != PG_IMAGE or app_image != APP_IMAGE, "image digests must equal the pinned digests")
        refuse(type(owner_id) is not int or type(bot_id) is not int or owner_id not in SYNTHETIC
               or bot_id not in SYNTHETIC or owner_id == bot_id, "owner and bot ids must be distinct synthetic ids")
        root = Path(root)
        refuse(not root.is_absolute() or ".." in root.parts or root.is_symlink() or not root.is_dir(),
               "root must be an absolute existing non-symlink directory")
        refuse(root.name != f"uat-isolated-{nonce}", "root directory name must be uat-isolated-<nonce>")
        base = Path(allowed_base) if allowed_base else Path(tempfile.gettempdir())
        refuse(not inside(root, base) or Path(os.path.realpath(root)) == Path(os.path.realpath(base)),
               "root must be inside the test-owned temporary base")
        for forbidden in forbidden_roots(home):
            refuse(inside(root, forbidden), f"path under {forbidden} refused")
        refuse(root.stat().st_uid != os.getuid() or root.stat().st_mode & 0o077, "root must be owner-only (0700)")
        target = cls(nonce, database, root, root / "sock", label, pg_image, app_image, owner_id, bot_id,
                     root / "state", root / "state" / "STOP", root / "journal", root / "keys", compose_project)
        target.validate_paths(home)
        return target

    def socket_path(self):
        return self.socket_dir / ".s.PGSQL.5432"

    def validate_paths(self, home=None):
        for path in (self.socket_dir, self.state_dir, self.stop_file, self.journal_dir, self.keys_dir):
            refuse(".." in path.parts or not inside(path, self.root), f"{path.name} escapes the test root")
            for forbidden in forbidden_roots(home):
                refuse(inside(path, forbidden), f"path under {forbidden} refused")
        refuse(len(str(self.socket_path())) > SOCKET_LIMIT, "socket path too long for a Unix socket")

    def prepare_directories(self):
        """Create test-only directories and fresh test-only authority key material (owner-only)."""
        self.validate_paths()
        for path in (self.socket_dir, self.state_dir, self.journal_dir, self.keys_dir):
            path.mkdir(mode=0o700, exist_ok=True)
            os.chmod(path, 0o700)
        for name in ("journal-signing.key", "gateway.key"):
            key = self.keys_dir / name
            fd = os.open(key, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(secrets.token_bytes(32))
        return self

    def stopped(self):
        return self.stop_file.exists()

    def describe(self):
        return {"nonce": self.nonce, "database": self.database, "socket": str(self.socket_path()),
                "label": f"{LABEL}={self.label}", "pg_image": self.pg_image, "app_image": self.app_image,
                "owner_id": self.owner_id, "bot_id": self.bot_id, "compose_project": self.compose_project}


OBSERVE_SQL = "SELECT current_database(), current_setting('unix_socket_directories'), current_setting('server_version_num')"


def verify_observed(target, observed):
    """Compare identity observed at connect time with the bound target; any mismatch refuses."""
    expected = {"database": target.database, "socket_dir": str(target.socket_dir), "owner_id": target.owner_id,
                "bot_id": target.bot_id, "label_nonce": target.nonce}
    refuse(not isinstance(observed, dict) or set(observed) != set(expected), "observed identity is partial or ambiguous")
    for key, value in expected.items():
        refuse(observed[key] != value, f"identity mismatch at connect time: {key}")
    refuse(FORBIDDEN_DB.search(str(observed["database"])), "connected to a personal-looking database")
    return True


def verify_live_ids(bot_id, user_id, pinned_bot_id, pinned_user_id, deny):
    """Live-mode id check: pins must match and neither id may be a production-denied id."""
    refuse(not deny, "deny pins absent: live mode refused")
    refuse(bot_id != pinned_bot_id or user_id != pinned_user_id, "numeric bot/user id differs from the pin")
    refuse(bot_id in deny["bot_ids"] or user_id in deny["user_ids"], "id is on the production deny list")
    return True
