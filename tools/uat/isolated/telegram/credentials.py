"""Runtime credential boundary for the dedicated Telegram Level 2 run.

Nothing here reads a credential at import time or outside an approved run. Every private file (token, MTProto
credentials, Telethon session, deny pins, single-use grant) is validated AT OPEN TIME through directory file
descriptors: the parent is opened with O_DIRECTORY|O_NOFOLLOW and fstat-checked (owner, 0700), the file is opened
relative to it with O_NOFOLLOW and fstat-checked (regular, owner, 0600, one link, bounded size), and exactly the
checked inode is read. Nothing is reopened by pathname afterwards (the Telethon session is deserialized into memory).
Values are held in `Secret`; diagnostics are fixed codes or redacted text; log records from the transport libraries
and all their child loggers go through one redacting handler that never formats a traceback.
"""
from dataclasses import dataclass
import fcntl
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
import stat
import sys

from .. import target as tgt
from .config import BOT_USERNAME

CREDENTIAL_DIR = Path(".local/state/dincharya-acceptance")   # relative to $HOME, owner-provisioned, mode 0700
TOKEN_NAME, MTPROTO_NAME, SESSION_NAME = "bot.token", "mtproto.json", "test-user.session"
CONFIG_DIR = Path(".config/dincharya-acceptance")             # relative to $HOME, owner-provisioned, mode 0700
DENY_PINS = CONFIG_DIR / "deny-pins.json"
GRANT_DIR, CONSUMED_DIR = CONFIG_DIR / "grants", CONFIG_DIR / "grants" / "consumed"
RECOVERY_DIR = CONFIG_DIR / "recovery"                        # owner-provisioned 0700; one record per approval digest
TOKEN = re.compile(r"([1-9][0-9]{4,14}):([A-Za-z0-9_-]{30,64})")
TOKEN_SIZE = (36, 82)
MTPROTO_SIZE = (40, 256)
SESSION_SIZE = (4096, 4 * 1024 * 1024)
DENY_SIZE = (20, 65536)
GRANT_SIZE = (60, 4096)
FIXTURE_IDS = frozenset({93001, 93002, 101, 102}) | frozenset(range(900_000_000_000, 900_001_000_000))

BOT_URL = re.compile(r"(?i)(/bot)[0-9]{3,}:[A-Za-z0-9_-]{8,}")
TOKEN_ANYWHERE = re.compile(r"(?<![0-9])[0-9]{5,}:[A-Za-z0-9_-]{30,}")
API_HASH = re.compile(r"(?i)(?<![0-9a-f])[0-9a-f]{32}(?![0-9a-f])")
REDACTED = "<redacted>"


class CredentialRefused(tgt.TargetRefused):
    """A credential path, file, value, grant or identity is not the approved dedicated test credential."""


def refuse(condition, message):
    if condition:
        raise CredentialRefused(message)


class Secret:
    """Opaque in-memory value (str or bytes). repr/str/format never reveal it; pickling and copying are refused."""
    __slots__ = ("_value",)

    def __init__(self, value):
        refuse(not isinstance(value, (str, bytes)) or not value, "empty secret")
        object.__setattr__(self, "_value", value)

    def __setattr__(self, *_):
        raise AttributeError("Secret is immutable")

    def reveal(self):
        return self._value

    def __repr__(self):
        return f"Secret({REDACTED})"

    __str__ = __repr__

    def __format__(self, _spec):
        return repr(self)

    def __reduce__(self):
        raise TypeError("Secret values are never serialized")

    def __copy__(self):
        raise TypeError("Secret values are never copied")

    def __deepcopy__(self, _memo):
        raise TypeError("Secret values are never copied")


def redact(text, *secrets):
    """Remove exact secret values, Bot API token path segments, any token-shaped value and api_hash-shaped values."""
    text = "" if text is None else str(text)
    for secret in secrets:
        value = secret.reveal() if isinstance(secret, Secret) else secret
        if isinstance(value, str) and len(value) >= 8:
            text = text.replace(value, REDACTED)
    text = BOT_URL.sub(lambda m: m.group(1) + REDACTED, text)
    text = TOKEN_ANYWHERE.sub(REDACTED, text)
    return API_HASH.sub(REDACTED, text)


def safe_error(exc, *secrets, limit=160):
    """Exception summary safe for logs and evidence: class name plus redacted, truncated first line; no cause chain."""
    first = (str(exc).splitlines() or [""])[0]
    return f"{type(exc).__name__}: {redact(first, *secrets)[:limit]}".rstrip(": ")


def fixed_error(operation, exc):
    """Fixed transport-boundary diagnostic: operation name and exception class only, never exception text."""
    return f"{operation}: transport-error {type(exc).__name__}"


class RedactingHandler(logging.Handler):
    """Terminal handler for the transport loggers (and, by propagation, every child logger). It renders only the
    redacted message and the exception CLASS; tracebacks, stack info and exception text are never formatted."""

    def __init__(self, *secrets, stream=None):
        super().__init__(logging.WARNING)
        self.secrets, self.stream = secrets, stream

    def emit(self, record):
        try:
            message = redact(record.getMessage(), *self.secrets)[:300]
        except Exception:
            message = "<unrenderable log record>"
        exc = record.exc_info[0].__name__ if record.exc_info and record.exc_info[0] else None
        record.exc_info = record.exc_text = record.stack_info = None
        line = f"{record.levelname} {record.name.split('.')[0]}: {message}" + (f" exception={exc}" if exc else "")
        try:
            (self.stream or sys.stderr).write(line + "\n")
        except (OSError, ValueError):
            pass


def install_log_redaction(*secrets, names=("httpx", "httpcore", "telethon", "urllib3", "asyncio"), stream=None):
    """Each named logger gets ONLY the redacting handler and stops propagating: records from child loggers
    (e.g. telethon.network.mtprotosender) reach this handler through propagation and never the root handlers."""
    handler = RedactingHandler(*secrets, stream=stream)
    for name in names:
        logger = logging.getLogger(name)
        for old in list(logger.handlers):
            logger.removeHandler(old)
        logger.addHandler(handler)
        logger.propagate = False
        logger.setLevel(logging.WARNING)
    return handler


@dataclass(frozen=True)
class RunAuthority:
    """Proof that this process runs inside the approved window for the exact candidate and approval digest."""
    approval_digest: str
    candidate: str
    window_start: int
    window_end: int

    def require_active(self, now):
        refuse(not re.fullmatch(r"[0-9a-f]{64}", str(self.approval_digest))
               or not re.fullmatch(r"[0-9a-f]{40}", str(self.candidate)), "run authority is not digest-bound")
        refuse(type(self.window_start) is not int or type(self.window_end) is not int
               or not 0 < self.window_end - self.window_start <= 7200, "run window invalid (max two hours)")
        refuse(not self.window_start <= now < self.window_end, "outside the approved run window")
        return True


@dataclass(frozen=True)
class Pins:
    bot_username: str
    bot_id: int
    user_id: int

    def validate(self, deny):
        refuse(self.bot_username != BOT_USERNAME, "only dincharya_acceptance_test_bot may be used")
        refuse(type(self.bot_id) is not int or type(self.user_id) is not int or self.bot_id <= 0 or self.user_id <= 0
               or self.bot_id == self.user_id, "numeric bot and test-user pins are required and must differ")
        refuse(self.bot_id in FIXTURE_IDS or self.user_id in FIXTURE_IDS, "fixture identities are never live pins")
        refuse(not deny or not deny.get("bot_ids") or not deny.get("user_ids"), "deny pins absent: live mode refused")
        refuse(self.bot_id in deny["bot_ids"] or self.user_id in deny["user_ids"]
               or self.user_id in deny["bot_ids"] or self.bot_id in deny["user_ids"],
               "a pinned identity is on the personal/production deny list")
        return True


def expected_paths(home):
    home = Path(home)
    refuse(not home.is_absolute(), "home must be absolute")
    base = home / CREDENTIAL_DIR
    return {"dir": base, "token": base / TOKEN_NAME, "mtproto": base / MTPROTO_NAME, "session": base / SESSION_NAME,
            "deny": home / DENY_PINS, "grants": home / GRANT_DIR, "consumed": home / CONSUMED_DIR, "recovery": home / RECOVERY_DIR}


def _check_location(path, expected, repo, lstat):
    path, expected = Path(path), Path(expected)
    refuse(path != expected, f"{expected.name}: only the exact owner-provisioned path is accepted")
    refuse(not path.is_absolute() or ".." in path.parts, f"{path.name}: path must be absolute and normalized")
    refuse(tgt.inside(path, repo), f"{path.name}: must be outside the git repository")
    for ancestor in path.parents:
        try:
            refuse(stat.S_ISLNK(lstat(ancestor).st_mode), f"{path.name}: symlinked ancestor refused")
        except FileNotFoundError:
            raise CredentialRefused(f"{path.name}: not provisioned") from None
    return path


def _check_dir(info, name, uid):
    refuse(not stat.S_ISDIR(info.st_mode) or info.st_uid != uid or stat.S_IMODE(info.st_mode) != 0o700,
           f"{name}: parent directory must be an owner-only 0700 directory")


def _check_file(info, name, size, uid):
    refuse(not stat.S_ISREG(info.st_mode), f"{name}: must be a regular file (no symlink)")
    refuse(info.st_uid != uid or stat.S_IMODE(info.st_mode) != 0o600, f"{name}: must be owner-only mode 0600")
    refuse(info.st_nlink != 1, f"{name}: hard links refused")
    refuse(not size[0] <= info.st_size <= size[1], f"{name}: size outside the expected bounds")


def check_private_file(path, *, expected, repo, size, lstat=os.lstat, uid=None):
    """Stat-only provisioning check (never opens the file). The authoritative check is `open_private`."""
    uid = os.getuid() if uid is None else uid
    path = _check_location(path, expected, repo, lstat)
    try:
        parent, info = lstat(path.parent), lstat(path)
    except FileNotFoundError:
        raise CredentialRefused(f"{path.name}: not provisioned") from None
    _check_dir(parent, path.name, uid)
    _check_file(info, path.name, size, uid)
    return info


def open_private(path, *, expected, repo, size, uid=None, opener=os.open, with_stat=False):
    """Open-time private-file boundary; returns the exact bytes of the checked inode (and, on request, its fstat)."""
    uid = os.getuid() if uid is None else uid
    path = _check_location(path, expected, repo, os.lstat)
    try:
        dfd = opener(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except (FileNotFoundError, NotADirectoryError):
        raise CredentialRefused(f"{path.name}: not provisioned") from None
    except OSError:
        raise CredentialRefused(f"{path.name}: parent directory refused") from None
    try:
        _check_dir(os.fstat(dfd), path.name, uid)
        try:
            fd = opener(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NOCTTY | os.O_NONBLOCK, dir_fd=dfd)
        except FileNotFoundError:
            raise CredentialRefused(f"{path.name}: not provisioned") from None
        except OSError:
            raise CredentialRefused(f"{path.name}: open refused (symlink or special file)") from None
        try:
            info = os.fstat(fd)
            _check_file(info, path.name, size, uid)
            chunks, total = [], 0
            while total <= size[1]:
                chunk = os.read(fd, size[1] + 1 - total)
                if not chunk:
                    break
                chunks.append(chunk)
                total += len(chunk)
        finally:
            os.close(fd)
    finally:
        os.close(dfd)
    raw = b"".join(chunks)
    refuse(len(raw) != info.st_size, f"{path.name}: size changed while reading")
    return (raw, info) if with_stat else raw


def _ascii(raw, name):
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError:
        raise CredentialRefused(f"{name}: not ASCII") from None
    return text[:-1] if text.endswith("\n") else text


def describe_token_file(home, repo, **kw):
    """Stat-only provisioning check (used by the offline preflight and plan): never opens the token."""
    paths = expected_paths(home)
    info = check_private_file(paths["token"], expected=paths["token"], repo=repo, size=TOKEN_SIZE, **kw)
    return {"path": "$HOME/" + str(CREDENTIAL_DIR / TOKEN_NAME), "mode": "0600", "owner": "current uid",
            "size_ok": True, "inode_checked": bool(info.st_ino)}


@dataclass(frozen=True)
class BotCredential:
    bot_id: int
    value: Secret

    def __repr__(self):
        return f"BotCredential(bot_id={self.bot_id}, value={REDACTED})"


def parse_bot_token(text, bot_id):
    match = TOKEN.fullmatch(text)
    refuse(match is None, "bot token file is malformed")  # never echo the content
    refuse(int(match.group(1)) != bot_id, "token belongs to a different bot than the numeric pin")
    return BotCredential(bot_id, Secret(text))


def read_bot_token(authority, pins, deny, *, home, repo, now, opener=os.open, uid=None):
    """Read the dedicated bot token ONLY inside the approved run; the value never leaves the returned Secret."""
    authority.require_active(now)
    pins.validate(deny)
    paths = expected_paths(home)
    raw = open_private(paths["token"], expected=paths["token"], repo=repo, size=TOKEN_SIZE, uid=uid, opener=opener)
    return parse_bot_token(_ascii(raw, TOKEN_NAME), pins.bot_id)


@dataclass(frozen=True)
class MTProtoCredentials:
    api_id: int
    api_hash: Secret

    def __repr__(self):
        return f"MTProtoCredentials(api_id=<set>, api_hash={REDACTED})"


def read_mtproto(authority, *, home, repo, now, opener=os.open, uid=None):
    authority.require_active(now)
    paths = expected_paths(home)
    raw = open_private(paths["mtproto"], expected=paths["mtproto"], repo=repo, size=MTPROTO_SIZE, uid=uid, opener=opener)
    try:
        value = json.loads(_ascii(raw, MTPROTO_NAME))
    except ValueError:
        raise CredentialRefused("mtproto credential file is malformed") from None
    refuse(not isinstance(value, dict) or set(value) != {"api_id", "api_hash"} or type(value["api_id"]) is not int
           or not 0 < value["api_id"] < 2**31 or not isinstance(value["api_hash"], str)
           or not re.fullmatch(r"[0-9a-f]{32}", value["api_hash"]), "mtproto credential file is malformed")
    return MTProtoCredentials(value["api_id"], Secret(value["api_hash"]))


@dataclass(frozen=True)
class SessionMaterial:
    """The test-user Telethon session, read once through the open-time boundary and held only in memory."""
    dc_id: int
    server_address: str
    port: int
    auth_key: Secret

    def __repr__(self):
        return f"SessionMaterial(dc_id={self.dc_id}, server={self.server_address}:{self.port}, auth_key={REDACTED})"


def read_session(authority, *, home, repo, now, opener=os.open, uid=None):
    """Deserialize the owner-provisioned SQLite session into memory; the file is never reopened or written."""
    authority.require_active(now)
    paths = expected_paths(home)
    raw = open_private(paths["session"], expected=paths["session"], repo=repo, size=SESSION_SIZE, uid=uid, opener=opener)
    refuse(not raw.startswith(b"SQLite format 3\x00"), "test-user session is not a SQLite session")
    db = sqlite3.connect(":memory:")
    try:
        db.deserialize(raw)
        rows = db.execute("SELECT dc_id, server_address, port, auth_key FROM sessions").fetchall()
    except sqlite3.Error:
        raise CredentialRefused("test-user session is malformed") from None
    finally:
        db.close()
    refuse(len(rows) != 1, "test-user session must hold exactly one data-centre authorization")
    dc_id, address, port, key = rows[0]
    refuse(type(dc_id) is not int or not 1 <= dc_id <= 5 or not isinstance(address, str)
           or not re.fullmatch(r"(?:[0-9]{1,3}\.){3}[0-9]{1,3}", address) or port != 443
           or not isinstance(key, bytes) or len(key) != 256, "test-user session is not a usable IPv4 authorization")
    return SessionMaterial(dc_id, address, port, Secret(key))


def check_session_file(home, repo, *, lstat=os.lstat, uid=None):
    """Stat-only provisioning check of the session file (never opens it)."""
    paths = expected_paths(home)
    check_private_file(paths["session"], expected=paths["session"], repo=repo, size=SESSION_SIZE, lstat=lstat, uid=uid)
    return paths["session"]


def load_deny(home, *, repo=None, uid=None, opener=os.open):
    """Deny pins (personal bot and user ids) through the open-time boundary: exact keys, non-empty integer lists."""
    paths = expected_paths(home)
    repo = repo or Path(__file__).resolve().parents[4]
    raw = open_private(paths["deny"], expected=paths["deny"], repo=repo, size=DENY_SIZE, uid=uid, opener=opener)
    try:
        data = json.loads(_ascii(raw, "deny-pins.json"))
    except ValueError:
        raise CredentialRefused("deny-pins file malformed") from None
    refuse(not isinstance(data, dict) or set(data) != {"user_ids", "bot_ids"}
           or not all(isinstance(data[k], list) and data[k] and all(type(i) is int and i > 0 for i in data[k]) for k in data),
           "deny-pins file malformed or empty")
    return {"user_ids": frozenset(data["user_ids"]), "bot_ids": frozenset(data["bot_ids"])}


GRANT_FIELDS = {"approval_digest", "run", "not_after", "token_rotated_at", "consumer_custody", "drain_start", "issued_by"}


def consume_grant(home, approval_digest, run, now, *, repo=None, uid=None):
    """Atomically consume the owner-provisioned single-use grant BEFORE any credential or network use.

    `grants/<digest>.grant` (0600, dir 0700) is validated at open time, then hard-linked (no replace) into `grants/consumed/<digest>`
    through directory file descriptors. The link is never reversed: an interrupted or uncertain attempt leaves the
    grant consumed, and an existing consumed marker refuses the digest, so one digest can never start a second run."""
    uid = os.getuid() if uid is None else uid
    repo = repo or Path(__file__).resolve().parents[4]
    refuse(not re.fullmatch(r"[0-9a-f]{64}", str(approval_digest)), "grant digest malformed")
    paths = expected_paths(home)
    name = f"{approval_digest}.grant"
    raw, validated = open_private(paths["grants"] / name, expected=paths["grants"] / name, repo=repo, size=GRANT_SIZE,
                                  uid=uid, with_stat=True)
    try:
        grant = json.loads(_ascii(raw, "grant"))
    except ValueError:
        raise CredentialRefused("grant malformed") from None
    refuse(not isinstance(grant, dict) or set(grant) != GRANT_FIELDS, "grant fields differ")
    refuse(grant["approval_digest"] != approval_digest or grant["run"] != run or grant["issued_by"] != "owner",
           "grant does not name this exact approval digest and run")
    refuse(type(grant["not_after"]) is not int or not now < grant["not_after"], "grant expired")
    refuse(type(grant["token_rotated_at"]) is not int or not 0 < now - grant["token_rotated_at"] <= 7 * 86400,
           "token rotation attestation missing or older than seven days")
    refuse(grant["consumer_custody"] != "exclusive-after-rotation", "exclusive consumer custody not attested")
    refuse(type(grant["drain_start"]) is not bool, "drain_start decision missing")
    gfd = os.open(paths["grants"], os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        _check_dir(os.fstat(gfd), "grants", uid)
        try:
            cfd = os.open("consumed", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=gfd)
        except OSError:
            raise CredentialRefused("consumed-grant directory not provisioned") from None
        try:
            _check_dir(os.fstat(cfd), "consumed", uid)
            # NO-REPLACE consume bound to the VALIDATED bytes: link (fails if the marker exists), then re-read the
            # marker through the directory descriptor and require the validated inode and identical bytes, then drop
            # the source name. A swap between validation and consume leaves a consumed marker and refuses the run.
            try:
                os.link(name, approval_digest, src_dir_fd=gfd, dst_dir_fd=cfd, follow_symlinks=False)
            except FileExistsError:
                raise CredentialRefused("this approval digest was already consumed") from None
            except OSError:
                raise CredentialRefused("grant could not be consumed atomically") from None
            try:
                mfd = os.open(approval_digest, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=cfd)
                try:
                    marker = os.fstat(mfd)
                    again = os.read(mfd, GRANT_SIZE[1] + 1)
                finally:
                    os.close(mfd)
                refuse((marker.st_dev, marker.st_ino) != (validated.st_dev, validated.st_ino) or again != raw,
                       "the grant changed between validation and consumption")
            finally:
                try:
                    os.unlink(name, dir_fd=gfd)
                except FileNotFoundError:
                    pass
        finally:
            os.close(cfd)
    finally:
        os.close(gfd)
    return {k: grant[k] for k in ("run", "not_after", "token_rotated_at", "consumer_custody", "drain_start")}


class RecoveryRecord:
    """Owner-controlled record of the docker objects a run has created so far (ids and run label only, no secrets).

    Written through a directory descriptor to `recovery/<approval digest>.json` (0600) by an exclusive temporary file and
    an atomic rename, after EVERY creation and again at teardown. If the process dies before cleanup, the owner (or
    the owner) removes exactly the recorded ids whose label still reads back as this run's nonce."""

    def __init__(self, home, digest, run, candidate, nonce, *, uid=None):
        refuse(not re.fullmatch(r"[0-9a-f]{64}", str(digest)), "recovery digest malformed")
        self.uid = os.getuid() if uid is None else uid
        self.dir = expected_paths(home)["recovery"]
        self.name = f"{digest}.json"
        self.base = {"digest": digest, "run": run, "candidate": candidate, "nonce": nonce}
        fd = self._open_dir()
        os.close(fd)

    def _open_dir(self):
        try:
            fd = os.open(self.dir, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
        except OSError:
            raise CredentialRefused("recovery directory not provisioned (owner-only 0700)") from None
        try:
            _check_dir(os.fstat(fd), "recovery", self.uid)
        except CredentialRefused:
            os.close(fd)
            raise
        return fd

    def initialize(self):
        """Create the record exclusively (no replace): a retry for a digest that already has a record is refused and
        the earlier evidence stays untouched."""
        fd = self._open_dir()
        try:
            raw = json.dumps(dict(self.base, containers=[], networks=[], phase="provision", status="open"),
                             sort_keys=True, separators=(",", ":")).encode("ascii")
            try:
                out = os.open(self.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600,
                              dir_fd=fd)
            except FileExistsError:
                raise CredentialRefused("a recovery record for this approval digest already exists") from None
            try:
                os.write(out, raw)
                os.fsync(out)
            finally:
                os.close(out)
        finally:
            os.close(fd)

    def save(self, created, phase, status="open"):
        refuse(phase not in ("provision", "arm", "run", "stop", "teardown") or status not in ("open", "clean", "residual"),
               "recovery state malformed")
        record = dict(self.base, containers=list(created["containers"]), networks=list(created["networks"]),
                      phase=phase, status=status)
        raw = json.dumps(record, sort_keys=True, separators=(",", ":")).encode("ascii")
        fd = self._open_dir()
        lock = os.open(self.name + ".lock", os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600, dir_fd=fd)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX)     # updates of the active record are serialized
            try:
                os.stat(self.name, dir_fd=fd, follow_symlinks=False)
            except FileNotFoundError:
                raise CredentialRefused("the recovery record was never initialized for this run") from None
            tmp = self.name + ".tmp"
            try:
                os.unlink(tmp, dir_fd=fd)
            except FileNotFoundError:
                pass
            out = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600, dir_fd=fd)
            try:
                os.write(out, raw)
                os.fsync(out)
            finally:
                os.close(out)
            os.rename(tmp, self.name, src_dir_fd=fd, dst_dir_fd=fd)
        finally:
            os.close(lock)
            os.close(fd)
        return record
