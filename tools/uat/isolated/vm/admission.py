"""Owner authority, immutable artifact readback and one-shot Profile B admission."""

from contextlib import contextmanager
from dataclasses import dataclass
import fcntl
from hashlib import file_digest, sha256
import hmac
import os
import secrets
import stat
import time

from . import (COMMON_LOCK, ENVIRONMENT, PORT, PROFILE, ROLES, RUN_SECONDS, STORE,
               canonical, decode, digest, finite, hex_value, public_ipv4, require)
from .plan import artifact_paths, media_components, template_digest

_RECORD_LIMIT = 16384
_DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
_READ = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
_WRITE = os.O_WRONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_CREAT | os.O_EXCL
_SCOPE = {
    "profile", "run", "candidate", "tree", "bundle", "artifacts", "endpoints",
    "identities", "limits", "template_sha256", "manifest_sha256", "review_sha256",
    "consumer_custody", "drain_start", "recovery",
}


def file_identity(info):
    return info.st_dev, info.st_ino


def file_snapshot(info):
    return (file_identity(info), info.st_mode, info.st_uid, info.st_gid, info.st_nlink, info.st_size,
            info.st_mtime_ns, info.st_ctime_ns)


def directory_info(fd, uid, *, private=False):
    info = os.fstat(fd)
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == uid and not info.st_mode & 0o022
            and (not private or stat.S_IMODE(info.st_mode) == 0o700),
            "untrusted directory ownership or mode")
    return info


@contextmanager
def secure_directory(path, *, private=False):
    """Walk installed paths from / without following symlinks."""
    require(isinstance(path, str) and path.startswith("/"), "absolute owner directory required")
    fd = os.open("/", _DIR)
    try:
        directory_info(fd, 0)
        for part in media_components(path[1:]):
            child = os.open(part, _DIR, dir_fd=fd)
            os.close(fd)
            fd = child
            directory_info(fd, 0)
        directory_info(fd, 0, private=private)
        yield fd
    finally:
        os.close(fd)


@contextmanager
def child_directory(parent, name, uid):
    require(media_components(name) == [name], "invalid owner directory name")
    fd = os.open(name, _DIR, dir_fd=parent)
    try:
        directory_info(fd, uid, private=True)
        yield fd
    finally:
        os.close(fd)


def read_record(fd, uid):
    info = os.fstat(fd)
    require(stat.S_ISREG(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o600 and info.st_uid == uid
            and info.st_nlink == 1 and 0 < info.st_size <= _RECORD_LIMIT, "untrusted owner record")
    raw = os.pread(fd, _RECORD_LIMIT + 1, 0)
    require(len(raw) == info.st_size and file_snapshot(info) == file_snapshot(os.fstat(fd)),
            "owner record changed during read")
    return raw


def create_record(parent, name, value):
    require(media_components(name) == [name], "invalid record name")
    fd = os.open(name, _WRITE, 0o600, dir_fd=parent)
    with os.fdopen(fd, "wb") as stream:
        stream.write(canonical(value))
        stream.flush()
        os.fsync(stream.fileno())
    os.fsync(parent)


def limits_for(run):
    require(isinstance(run, str) and run in RUN_SECONDS, "unknown live run")
    return {name: value for name, value in ENVIRONMENT.items() if name.endswith("_seconds")
            and name != "run_seconds"} | {"runtime_seconds": RUN_SECONDS[run]}


def endpoint_pins(binding):
    endpoints = binding["endpoints"]
    require(type(endpoints) is dict and set(endpoints) == {"bot_api_ipv4", "mtproto_ipv4", "mtproto_dc", "port"},
            "invalid endpoint pin set")
    require(type(endpoints["port"]) is int and endpoints["port"] == PORT and
            type(endpoints["mtproto_dc"]) is int and 1 <= endpoints["mtproto_dc"] <= 5,
            "incorrect port or MTProto DC pin")
    return {"app": public_ipv4(endpoints["bot_api_ipv4"]), "client": public_ipv4(endpoints["mtproto_ipv4"])}


def verify_record(raw, selector, expected, *, now):
    require(hex_value(selector, 64) and hmac.compare_digest(sha256(raw).hexdigest(), selector),
            "owner record selector mismatch")
    record = decode(raw)
    require(type(record) is dict and set(record) == {"version", "binding", "not_before", "expires_at", "rotated_at"}
            and type(record["version"]) is int and record["version"] == 1, "invalid owner record")
    binding = record["binding"]
    require(type(binding) is dict and set(binding) == _SCOPE and canonical(binding) == canonical(expected),
            "binding differs from the installed reviewed plan")
    run = binding["run"]
    require(binding["profile"] == PROFILE and isinstance(run, str) and run in RUN_SECONDS,
            "invalid admission profile or run")
    require(all(hex_value(binding[key], 40) for key in ("candidate", "tree"))
            and all(hex_value(binding[key], 64) for key in ("bundle", "manifest_sha256", "review_sha256")),
            "invalid source or review pins")
    artifacts = binding["artifacts"]
    require(type(artifacts) is dict and set(artifacts) == set(artifact_paths(binding["bundle"]))
            and all(hex_value(pin, 64) for pin in artifacts.values()) and digest(artifacts) == binding["bundle"],
            "invalid immutable artifact pins")
    identities = binding["identities"]
    require(type(identities) is dict and set(identities) == {"bot_id", "test_user_id"}
            and all(type(value) is int and 0 < value < 2**52 for value in identities.values())
            and len(set(identities.values())) == 2, "invalid dedicated Telegram identities")
    require(binding["template_sha256"] == template_digest(endpoint_pins(binding)), "service or argv pin differs")
    require(canonical(binding["limits"]) == canonical(limits_for(run)) and type(binding["drain_start"]) is bool
            and binding["recovery"] is (run == "fault-unknown")
            and binding["consumer_custody"] == "exclusive-after-rotation", "unreviewed limits, custody or operation")
    start, end, rotated = (record[key] for key in ("not_before", "expires_at", "rotated_at"))
    require(all(type(value) is int and 0 < value < 2**53 for value in (start, end, rotated)) and finite(now)
            and start <= now < end and now + RUN_SECONDS[run] <= end
            and end - start <= 86400 and 0 <= end - rotated <= 7 * 86400,
            "owner window or token rotation does not cover the run")
    return record


def verify_artifacts(binding):
    """Check the exact installed files whose paths are rendered into QEMU argv."""
    identities = set()
    for role, path in artifact_paths(binding["bundle"]).items():
        parent, name = path.rsplit("/", 1)
        with secure_directory(parent) as root:
            with os.fdopen(os.open(name, _READ, dir_fd=root), "rb") as stream:
                before = os.fstat(stream.fileno())
                require(stat.S_ISREG(before.st_mode) and before.st_uid == 0 and before.st_size > 0
                        and before.st_nlink == 1 and not before.st_mode & 0o222
                        and file_identity(before) not in identities, "unstable or aliased artifact")
                actual = file_digest(stream, "sha256").hexdigest()
                after = os.fstat(stream.fileno())
                require(file_snapshot(before) == file_snapshot(after)
                        and actual == binding["artifacts"][role], "immutable artifact pin differs")
                identities.add(file_identity(before))


def invocation_map(value, nonce):
    require(type(value) is dict and set(value) == {"owner", *ROLES} and hex_value(nonce, 32),
            "incomplete systemd invocation witness")
    units = {"owner": "dincharya-l2@", **{role: f"dincharya-l2-{role}@" for role in ROLES}}
    result = {}
    for role, prefix in units.items():
        pair = value[role]
        require(type(pair) in (list, tuple) and len(pair) == 2, "invalid systemd invocation pair")
        unit, identifier = pair
        valid_unit = (isinstance(unit, str) and unit.startswith(prefix) and unit.endswith(".service")
                      and (hex_value(unit[len(prefix):-8], 64) if role == "owner"
                           else unit == f"{prefix}{nonce}.service"))
        require(valid_unit and hex_value(identifier, 32) and identifier != "0" * 32,
                "invalid systemd invocation witness")
        result[role] = (unit, identifier)
    require(len({identifier for _, identifier in result.values()}) == len(result),
            "systemd invocation IDs are not distinct")
    return result


@dataclass(frozen=True)
class Admission:
    selector: str
    nonce: str
    _record: bytes
    started: float
    deadline: float
    owner_invocation: str

    @property
    def binding(self):
        return decode(self._record)["binding"]

    def invocations(self, values):
        result = invocation_map(values, self.nonce)
        expected = (f"dincharya-l2@{self.selector}.service", self.owner_invocation)
        require(result["owner"] == expected, "owner systemd invocation changed")
        return result


class LockedStore:
    """Owner store paths stay bound to descriptors throughout a single invocation."""

    def __init__(self, root, uid):
        self.root = root
        self.uid = uid

    def consume(self, selector, expected, owner_invocation, *, wall=time.time, monotonic=time.monotonic,
                artifacts=verify_artifacts, nonce_factory=lambda: secrets.token_hex(16)):
        from .cleanup import require_clear

        require(hex_value(selector, 64) and hex_value(owner_invocation, 32) and owner_invocation != "0" * 32,
                "invalid approval selector or systemd invocation ID")
        require_clear(self)
        started = monotonic()
        require(finite(started), "invalid monotonic admission clock")
        name = f"{selector}.json"
        with child_directory(self.root, "pending", self.uid) as pending, \
             child_directory(self.root, "consumed", self.uid) as consumed:
            try:
                os.stat(name, dir_fd=consumed, follow_symlinks=False)
            except FileNotFoundError:
                pass
            else:
                require(False, "owner record already consumed")
            fd = os.open(name, _READ, dir_fd=pending)
            try:
                raw = read_record(fd, self.uid)
                record = verify_record(raw, selector, expected, now=wall())
                artifacts(record["binding"])
                verify_record(raw, selector, expected, now=wall())
                require(started <= monotonic() < started + ENVIRONMENT["probe_seconds"],
                        "artifact readback exceeded the admission budget")
                nonce = nonce_factory()
                require(hex_value(nonce, 32) and nonce != "0" * 32, "invalid fresh run nonce")
                # linkat without replacement gives a durable tombstone before any
                # side effect. A crash between link and unlink still burns it.
                os.link(name, name, src_dir_fd=pending, dst_dir_fd=consumed, follow_symlinks=False)
                linked = os.stat(name, dir_fd=consumed, follow_symlinks=False)
                require(file_identity(linked) == file_identity(os.fstat(fd))
                        and os.pread(fd, _RECORD_LIMIT + 1, 0) == raw, "owner record replaced during consume")
                os.fsync(consumed)
                os.unlink(name, dir_fd=pending)
                os.fsync(pending)
            finally:
                os.close(fd)
        return Admission(selector, nonce, raw, started, started + RUN_SECONDS[record["binding"]["run"]],
                         owner_invocation)


@contextmanager
def lock_store_fd(root, *, uid=0):
    """The same precreated inode must be held by the external Profile A launcher."""
    directory_info(root, uid, private=True)
    fd = os.open(COMMON_LOCK, os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK, dir_fd=root)
    try:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_uid == uid and stat.S_IMODE(info.st_mode) == 0o600
                and info.st_nlink == 1, "unsafe cross-profile lock")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            require(False, "a VM profile already holds the shared lock")
        store = LockedStore(root, uid)
        try:
            yield store
        finally:
            store.root = -1
    finally:
        os.close(fd)


def admit(store, runtime_fd, selector, expected, owner_invocation, **kwargs):
    """The only reviewed admission path: under the shared lock (held by `store`), refuse while any
    interrupted run left recovery state or runtime residue, then consume the one-shot record."""
    from .cleanup import startup_gate

    startup_gate(store, runtime_fd)
    return store.consume(selector, expected, owner_invocation, **kwargs)


@contextmanager
def owner_store():
    with secure_directory(STORE, private=True) as root, lock_store_fd(root) as store:
        yield store
