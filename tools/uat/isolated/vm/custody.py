"""Deferred role-only, descriptor-based credential disk population."""

import os
import re
import stat
import struct

from ..telegram.credentials import redact
from . import ROLES, Refused, canonical, require
from .admission import _WRITE, file_identity, file_snapshot
from .plan import MEDIA
from .probe import require_probes

CREDENTIAL_DISK_BYTES = 1024 * 1024
FIELDS = {
    "app": (("bot-token", 256),),
    "client": (("mtproto-session", 768 * 1024), ("mtproto-api", 4096)),
}
_MAGIC = b"L2RCRED1"


def redact_bot_api(text):
    return redact(re.sub(r"(?i)(api\.telegram\.org(?::443)?/bot)[^/\s?#]+", r"\1<redacted>", str(text)))


def _owner_sources(role, inputs, uid):
    require(type(inputs) is dict and set(inputs) == {name for name, _ in FIELDS[role]},
            "incorrect role credential set")
    sources = []
    for name, limit in FIELDS[role]:
        fd = inputs[name]
        require(type(fd) is int and fd >= 3, "owner credential descriptor required")
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_uid == uid and
                stat.S_IMODE(info.st_mode) in (0o400, 0o600) and info.st_nlink == 1 and 0 < info.st_size <= limit,
                "unsafe owner credential descriptor")
        sources.append((fd, info))
    return sources


def _copy(source, destination, length):
    buffer = bytearray(min(length, 16384))
    view = memoryview(buffer)
    position = 0
    try:
        while position < length:
            count = os.preadv(source, [view[:min(len(view), length - position)]], position)
            require(count > 0, "credential source truncated")
            require(destination.write(view[:count]) == count, "credential disk write failed")
            position += count
    finally:
        view[:] = b"\x00" * len(view)


MEDIA_MODE = 0o660


def require_prepared_media(directory):
    """The real disposable overlay and evidence medium must exist (fresh regular files, role group mode, one link) before any
    credential medium is populated or attested: storage attestation reads the overlay's backing chain."""
    for name in (MEDIA[0], MEDIA[2]):
        try:
            info = os.stat(name, dir_fd=directory, follow_symlinks=False)
        except OSError:
            raise Refused("disposable media not prepared") from None
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and stat.S_IMODE(info.st_mode) == MEDIA_MODE
                and info.st_size > 0, "disposable media not prepared")


def inject(admission, recovery, media, invocations, proof, open_owner_sources, verify_storage, *, role, now):
    """The owner adapter opens descriptors lazily and qualifies storage by fd."""
    require(role in ROLES and media.nonce == recovery.nonce == admission.nonce, "credential role or nonce differs")
    require_probes(admission, invocations, proof, now=now)
    opening, units = recovery.witnesses()
    require(opening["selector"] == admission.selector and units == admission.invocations(invocations),
            "persistent recovery witness required before credential loading")
    directory = media.open_role(role)
    try:
        media.verify_role(role, directory)
        require_prepared_media(directory)
        require(os.fstat(directory).st_mode & stat.S_ISGID, "credential directory lacks role group")
        # This check must attest the same mount, no swap and dumps on the host
        # and guests, and no snapshots or other credential media export paths.
        expected = {"role": role, "tmpfs": True, "mount_noswap": True, "host_swap_disabled": True,
                    "guest_swap_disabled": True, "dumps_disabled": True, "snapshots_disabled": True,
                    "role_isolated": True, "probe_guests_gone": True}
        require(canonical(verify_storage(directory, role)) == canonical(expected),
                "credential storage safeguards unproven")
        with open_owner_sources(role) as inputs:
            sources = _owner_sources(role, inputs, recovery.store.uid)
            require(len({file_identity(info) for _, info in sources}) == len(sources),
                    "credential descriptors alias one another")
            media.verify_role(role, directory)
            fd = os.open(MEDIA[1], _WRITE, 0o400, dir_fd=directory)
            with os.fdopen(fd, "wb") as stream:
                stream.write(_MAGIC + struct.pack(">I", len(sources)))
                for _, info in sources:
                    stream.write(struct.pack(">I", info.st_size))
                for source, info in sources:
                    _copy(source, stream, info.st_size)
                    after = os.fstat(source)
                    require(file_snapshot(info) == file_snapshot(after),
                            "owner credential descriptor changed")
                stream.truncate(CREDENTIAL_DISK_BYTES)
                # The dedicated QEMU group owns read access only. Native
                # provisioning verifies the directory's setgid/group mapping.
                require(os.fstat(fd).st_gid == os.fstat(directory).st_gid, "credential disk group differs")
                stream.flush()
                os.fchmod(fd, 0o440)
                os.fsync(fd)
            os.fsync(directory)
    except Exception:
        raise Refused("credential custody refused") from None
    finally:
        os.close(directory)


def read_credential_disk(data, role):
    """Guest-side parse of one role's credential disk. Blank media (credential-free boot) returns {}.

    Values are returned as bytes keyed by field name; callers hold them in memory only. Sizes, field set
    and zero padding are strict so the other role's fields can never be accepted.
    """
    require(role in ROLES and type(data) in (bytes, bytearray, memoryview), "invalid credential disk read")
    data = bytes(data)
    require(len(data) <= CREDENTIAL_DISK_BYTES, "credential disk exceeds its size")
    if not data.strip(b"\x00"):
        return {}
    require(data[:len(_MAGIC)] == _MAGIC and len(data) >= len(_MAGIC) + 4, "credential disk header invalid")
    (count,) = struct.unpack(">I", data[len(_MAGIC):len(_MAGIC) + 4])
    fields = FIELDS[role]
    require(count == len(fields), "credential disk holds the wrong role's fields")
    offset = len(_MAGIC) + 4
    sizes = struct.unpack(f">{count}I", data[offset:offset + 4 * count])
    offset += 4 * count
    result = {}
    for (name, limit), size in zip(fields, sizes, strict=True):
        require(0 < size <= limit and offset + size <= len(data), "credential field size invalid")
        result[name] = data[offset:offset + size]
        offset += size
    require(not data[offset:].strip(b"\x00"), "credential disk has trailing data")
    return result
