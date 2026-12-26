"""In-guest control agent entry points: serve the control channel and stage the credential disk.

Credential-free boot is a normal state: a blank credential disk stages nothing. This module never
logs, prints or returns a credential and never accepts one on argv or in the environment.
"""

import json
import os
from pathlib import Path
import stat
import sys

from . import ROLES, Refused, hex_value, require
from .channel import FRAME_BYTES, Frames, GuestDispatcher, role_key
from .custody import CREDENTIAL_DISK_BYTES, FIELDS, read_credential_disk
from .plan import _CONTROL, RUN_BINDING

BINDING_FIELDS = {"version", "role", "nonce", "key"}

STAGE_NAMES = frozenset(name for fields in FIELDS.values() for name, _ in fields)


def stage_credentials(role, data, directory, *, owner_uid, owner_gid, chown=os.chown):
    """Write each field of this role's credential disk to its own 0400 file; return only the field names."""
    fields = read_credential_disk(data, role)
    require(set(fields) <= STAGE_NAMES, "unexpected credential field")
    staged = []
    for name, value in fields.items():
        fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                     0o400, dir_fd=directory)
        try:
            os.write(fd, value)
            os.fchmod(fd, 0o400)
            chown(fd, owner_uid, owner_gid)
            os.fsync(fd)
        finally:
            os.close(fd)
        staged.append(name)
    return {"role": role, "staged": staged, "credentials_absent": not staged}


def serve(role, nonce, key, handler, source, sink, *, max_frames=None):
    """One authenticated request per line. Any refusal ends the stream (fenced); nothing is echoed."""
    require(role in ROLES, "invalid guest role")
    dispatcher = GuestDispatcher(Frames(role_key(key, nonce, role), nonce, role), handler)
    handled = 0
    while max_frames is None or handled < max_frames:
        line = source.readline(FRAME_BYTES + 1)
        if not line:
            return handled
        try:
            reply = dispatcher.exchange(line)
        except Refused:
            return handled
        sink.write(reply)
        sink.flush()
        handled += 1
    return handled


def binding_document(role, nonce, secret):
    """Host side: the guest receives only its own role-derived key, never the run secret,
    so neither guest can authenticate frames for the other role."""
    return (json.dumps({"version": 1, "role": role, "nonce": nonce,
                        "key": role_key(secret, nonce, role).hex()}, sort_keys=True) + "\n").encode("ascii")


def write_binding(path, role, nonce, secret):
    """Create the host binding file exclusively, owner-only (0600), fsynced."""
    data = binding_document(role, nonce, secret)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        os.write(fd, data)
        os.fsync(fd)
    finally:
        os.close(fd)
    return len(data)


def load_binding(directory, role):
    """Guest side: read the imported systemd credential; return (nonce, derived key). Values never logged."""
    require(role in ROLES and isinstance(directory, str) and directory.startswith("/"),
            "credentials directory unavailable")
    path = Path(directory) / RUN_BINDING
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and not info.st_mode & 0o077 and info.st_size <= 512,
            "run binding is not a private regular file")
    try:
        value = json.loads(path.read_bytes().decode("ascii"))
    except (UnicodeError, ValueError) as exc:
        raise Refused("run binding is not JSON") from exc
    require(type(value) is dict and set(value) == BINDING_FIELDS and value["version"] == 1 and
            value["role"] == role and hex_value(value["nonce"], 32) and hex_value(value["key"], 64),
            "run binding fields differ")
    return value["nonce"], bytes.fromhex(value["key"])


def serve_bound(role, nonce, derived_key, handler, source, sink, *, max_frames=None):
    """`serve` with the delivered role-derived key."""
    require(role in ROLES and type(derived_key) is bytes and len(derived_key) == 32, "invalid run binding")
    dispatcher = GuestDispatcher(Frames(derived_key, nonce, role), handler)
    handled = 0
    while max_frames is None or handled < max_frames:
        line = source.readline(FRAME_BYTES + 1)
        if not line:
            return handled
        try:
            reply = dispatcher.exchange(line)
        except Refused:
            return handled
        sink.write(reply)
        sink.flush()
        handled += 1
    return handled


def native_handler(role):
    """Role handler bound to native guest adapters. None until the reviewed adapters and staged credentials exist."""
    from .guest_native import handler_for
    return handler_for(role)


CREDENTIAL_DEVICE = "/dev/dincharya-l2/credential"      # provision.GUEST_CREDENTIAL_DEVICE
STAGE_DIRECTORY = "/run/dincharya-l2-credential"        # provision.STAGE_DIR


def read_device(path, limit):
    """Bounded read of the dedicated credential disk (never logged, never returned to a caller that prints)."""
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC)
    try:
        data = b""
        while len(data) <= limit:
            chunk = os.read(fd, min(65536, limit + 1 - len(data)))
            if not chunk:
                break
            data += chunk
        return data
    finally:
        os.close(fd)


# The reviewed credential consumer account of each role (`provision.guest_files` renders it into the stage unit's ExecStart;
# systemd cannot expand another account's UID, so the unit names the account and the root stage process resolves it).
STAGE_CONSUMERS = {"app": "dincharya-l2-worker", "client": "dincharya-l2-agent"}


def stage_main(argv, *, device=CREDENTIAL_DEVICE, stage_dir=STAGE_DIRECTORY, chown=os.chown, getpwuid=None,
               getpwnam=None):
    """`stage --role ROLE --owner OWNER`: run once as root by the stage unit; prints and logs nothing.

    OWNER is a numeric UID (1..2**31-1) or exactly the reviewed consumer account of ROLE (`STAGE_CONSUMERS`), resolved here."""
    if (len(argv) != 5 or argv[1] != "--role" or argv[2] not in ROLES or argv[3] != "--owner"
            or not argv[4].isascii() or not (argv[4].isdigit() and 0 < int(argv[4]) < 2**31
                                             or argv[4] == STAGE_CONSUMERS[argv[2]])):
        return 64
    import pwd

    role = argv[2]
    try:
        if argv[4].isdigit():
            uid = int(argv[4])
            gid = (getpwuid or pwd.getpwuid)(uid).pw_gid
        else:
            entry = (getpwnam or pwd.getpwnam)(argv[4])
            uid, gid = entry.pw_uid, entry.pw_gid
            if not 0 < uid < 2**31:
                return 64
        data = read_device(device, CREDENTIAL_DISK_BYTES)
        directory = os.open(stage_dir, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except (KeyError, OSError):
        return 69
    try:
        stage_credentials(role, data, directory, owner_uid=uid, owner_gid=gid, chown=chown)
    except Refused:
        return 65
    except OSError:
        return 69
    finally:
        os.close(directory)
    return 0


def probe_only_handler(role):
    """Credential-free boot: only `clock` and `probe` (None unless the stage directory is positively empty)."""
    from .guest_native import probe_handler
    return probe_handler(role)


def main(argv, *, environ=os.environ, handler_factory=native_handler,
         port=f"/dev/virtio-ports/{_CONTROL}", stager=None, probe_factory=probe_only_handler):
    """Native entry: `serve --role ROLE` or `stage --role ROLE --owner UID`. Run binding comes only from the systemd credential."""
    if argv[:1] == ["stage"]:
        return (stager or stage_main)(argv)
    if len(argv) != 3 or argv[0] != "serve" or argv[1] != "--role" or argv[2] not in ROLES:
        return 64
    role = argv[2]
    try:
        nonce, key = load_binding(environ.get("CREDENTIALS_DIRECTORY", ""), role)
    except (Refused, OSError):
        return 65
    handler = handler_factory(role)
    if handler is None:
        handler = probe_factory(role)
    if handler is None:
        return 69  # EX_UNAVAILABLE: native handler adapters are a native-only owner gate
    with open(port, "rb", buffering=0) as source, open(port, "wb", buffering=0) as sink:
        serve_bound(role, nonce, key, handler, source, sink)
    return 0
