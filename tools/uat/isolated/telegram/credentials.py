"""Runtime credential boundary for the dedicated Telegram Level 2 run.

Nothing in this module reads a credential at import time, in tests of the real path, or outside an approved run:
`read_bot_token` and `read_mtproto` require an active RunAuthority (exact approval digest, candidate and time window).
Before any open the file is checked with lstat() only: exact expected path, regular file, single link, owner uid,
mode 0600, parent directory 0700 and owner uid, bounded size, outside the repository. The read uses O_NOFOLLOW and
re-checks the opened inode. Values are held in `Secret` objects whose repr/str never reveal them; every message that
may leave the process goes through `redact` (Bot API URLs carry the token in the path).
"""
from dataclasses import dataclass
import json
import logging
import os
from pathlib import Path
import re
import stat

from .. import target as tgt
from .config import BOT_USERNAME

CREDENTIAL_DIR = Path(".local/state/dincharya-acceptance")   # relative to $HOME, owner-provisioned, mode 0700
TOKEN_NAME, MTPROTO_NAME, SESSION_NAME = "bot.token", "mtproto.json", "test-user.session"
DENY_PINS = Path(".config/dincharya-acceptance/deny-pins.json")  # relative to $HOME, owner-provisioned, mode 0600
TOKEN = re.compile(r"([1-9][0-9]{4,14}):([A-Za-z0-9_-]{30,64})")
TOKEN_SIZE = (36, 82)          # bytes, including at most one trailing newline
MTPROTO_SIZE = (40, 256)
SESSION_SIZE = (1, 4 * 1024 * 1024)
# Fixture identities used elsewhere in this repository; a live run must never be pinned to them.
FIXTURE_IDS = frozenset({93001, 93002, 101, 102}) | frozenset(range(900_000_000_000, 900_001_000_000))

BOT_URL = re.compile(r"(?i)(/bot)[0-9]{3,}:[A-Za-z0-9_-]{8,}")
TOKEN_ANYWHERE = re.compile(r"(?<![0-9])[0-9]{5,}:[A-Za-z0-9_-]{30,}")
API_HASH = re.compile(r"(?i)(?<![0-9a-f])[0-9a-f]{32}(?![0-9a-f])")
REDACTED = "<redacted>"


class CredentialRefused(tgt.TargetRefused):
    """A credential path, file, value or identity is not the approved dedicated test credential."""


def refuse(condition, message):
    if condition:
        raise CredentialRefused(message)


class Secret:
    """Opaque in-memory value. repr/str/format never reveal it; pickling and copying are refused."""
    __slots__ = ("_value",)

    def __init__(self, value):
        refuse(not isinstance(value, str) or not value, "empty secret")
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


class RedactingFilter(logging.Filter):
    """Attach to httpx/httpcore/telethon loggers for the run: every record is redacted before any handler sees it."""

    def __init__(self, *secrets):
        super().__init__()
        self.secrets = secrets

    def filter(self, record):
        try:
            message = record.getMessage()
        except Exception:  # malformed record: drop rather than risk leaking arguments
            return False
        record.msg, record.args = redact(message, *self.secrets), ()
        return True


def install_log_redaction(*secrets, names=("httpx", "httpcore", "telethon", "urllib3")):
    filt = RedactingFilter(*secrets)
    for name in names:
        logger = logging.getLogger(name)
        logger.addFilter(filt)
        logger.setLevel(max(logger.level, logging.WARNING))
    return filt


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
            "deny": home / DENY_PINS}


def check_private_file(path, *, expected, repo, size, lstat=os.lstat, uid=None):
    """lstat-only validation (never opens the file). Returns the stat result of the file."""
    uid = os.getuid() if uid is None else uid
    path, expected = Path(path), Path(expected)
    refuse(path != expected, f"{expected.name}: only the exact owner-provisioned path is accepted")
    refuse(not path.is_absolute() or ".." in path.parts, f"{path.name}: path must be absolute and normalized")
    refuse(tgt.inside(path, repo), f"{path.name}: must be outside the git repository")
    try:
        parent, info = lstat(path.parent), lstat(path)
    except FileNotFoundError:
        raise CredentialRefused(f"{path.name}: not provisioned") from None
    refuse(not stat.S_ISDIR(parent.st_mode) or parent.st_uid != uid or stat.S_IMODE(parent.st_mode) != 0o700,
           f"{path.name}: parent directory must be an owner-only 0700 directory")
    refuse(not stat.S_ISREG(info.st_mode), f"{path.name}: must be a regular file (no symlink)")
    refuse(info.st_uid != uid or stat.S_IMODE(info.st_mode) != 0o600, f"{path.name}: must be owner-only mode 0600")
    refuse(info.st_nlink != 1, f"{path.name}: hard links refused")
    refuse(not size[0] <= info.st_size <= size[1], f"{path.name}: size outside the expected bounds")
    for ancestor in path.parents:
        try:
            refuse(stat.S_ISLNK(lstat(ancestor).st_mode), f"{path.name}: symlinked ancestor refused")
        except FileNotFoundError:
            raise CredentialRefused(f"{path.name}: ancestor missing") from None
    return info


def describe_token_file(home, repo, **kw):
    """Stat-only provisioning check (used by the offline preflight and plan): never opens the token."""
    paths = expected_paths(home)
    info = check_private_file(paths["token"], expected=paths["token"], repo=repo, size=TOKEN_SIZE, **kw)
    return {"path": "$HOME/" + str(CREDENTIAL_DIR / TOKEN_NAME), "mode": "0600", "owner": "current uid",
            "size_ok": True, "inode_checked": bool(info.st_ino)}


def _read_exact(path, info, size, opener=os.open):
    fd = opener(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NOCTTY)
    try:
        now = os.fstat(fd)
        refuse((now.st_dev, now.st_ino) != (info.st_dev, info.st_ino) or now.st_mode != info.st_mode
               or now.st_size != info.st_size, f"{Path(path).name}: file changed between check and open")
        raw = os.read(fd, size[1] + 1)
    finally:
        os.close(fd)
    refuse(len(raw) > size[1] or len(raw) != info.st_size, f"{Path(path).name}: size changed while reading")
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError:
        raise CredentialRefused(f"{Path(path).name}: not ASCII") from None
    return text[:-1] if text.endswith("\n") else text


@dataclass(frozen=True)
class BotCredential:
    bot_id: int
    value: Secret

    def __repr__(self):
        return f"BotCredential(bot_id={self.bot_id}, value={REDACTED})"


def read_bot_token(authority, pins, deny, *, home, repo, now, lstat=os.lstat, opener=os.open, uid=None):
    """Read the dedicated bot token ONLY inside the approved run; the value never leaves the returned Secret."""
    authority.require_active(now)
    pins.validate(deny)
    paths = expected_paths(home)
    info = check_private_file(paths["token"], expected=paths["token"], repo=repo, size=TOKEN_SIZE, lstat=lstat, uid=uid)
    text = _read_exact(paths["token"], info, TOKEN_SIZE, opener)
    match = TOKEN.fullmatch(text)
    refuse(match is None, "bot token file is malformed")  # never echo the content
    refuse(int(match.group(1)) != pins.bot_id, "token belongs to a different bot than the numeric pin")
    return BotCredential(pins.bot_id, Secret(text))


@dataclass(frozen=True)
class MTProtoCredentials:
    api_id: int
    api_hash: Secret

    def __repr__(self):
        return f"MTProtoCredentials(api_id=<set>, api_hash={REDACTED})"


def read_mtproto(authority, *, home, repo, now, lstat=os.lstat, opener=os.open, uid=None):
    authority.require_active(now)
    paths = expected_paths(home)
    info = check_private_file(paths["mtproto"], expected=paths["mtproto"], repo=repo, size=MTPROTO_SIZE,
                              lstat=lstat, uid=uid)
    try:
        value = json.loads(_read_exact(paths["mtproto"], info, MTPROTO_SIZE, opener))
    except ValueError:
        raise CredentialRefused("mtproto credential file is malformed") from None
    refuse(not isinstance(value, dict) or set(value) != {"api_id", "api_hash"} or type(value["api_id"]) is not int
           or not 0 < value["api_id"] < 2**31 or not isinstance(value["api_hash"], str)
           or not re.fullmatch(r"[0-9a-f]{32}", value["api_hash"]), "mtproto credential file is malformed")
    return MTProtoCredentials(value["api_id"], Secret(value["api_hash"]))


def check_session_file(home, repo, *, lstat=os.lstat, uid=None):
    """The dedicated test-user Telethon session: exact path, 0600, 0700 parent, outside Git. Never created here."""
    paths = expected_paths(home)
    check_private_file(paths["session"], expected=paths["session"], repo=repo, size=SESSION_SIZE, lstat=lstat, uid=uid)
    return paths["session"]


def load_deny(home, *, loader=tgt.load_deny_pins):
    """Deny pins (personal bot and personal user ids) via the existing reviewed loader: 0600, non-empty, exact keys."""
    return loader(expected_paths(home)["deny"])
