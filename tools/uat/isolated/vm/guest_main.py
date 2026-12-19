"""In-guest control agent entry points: serve the control channel and stage the credential disk.

Credential-free boot is a normal state: a blank credential disk stages nothing. This module never
logs, prints or returns a credential and never accepts one on argv or in the environment.
"""

import os
from pathlib import Path
import stat
import sys

from . import ROLES, Refused, require
from .channel import FRAME_BYTES, Frames, GuestDispatcher, role_key
from .custody import FIELDS, read_credential_disk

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


def main(argv):
    """Native entry. Run-binding (nonce and channel key) delivery is a native-only owner gate."""
    return 64  # Fail closed until the reviewed run-binding delivery is accepted.
