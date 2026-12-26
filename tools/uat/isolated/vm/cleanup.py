"""Persistent recovery fence and descriptor-relative cleanup of owned media."""

from dataclasses import dataclass
from hashlib import sha256
import os
import stat

from . import CONNECTOR_LIMIT, ROLES, canonical, decode, digest, hex_value, require
from .admission import (_DIR, _READ, child_directory, create_record, directory_info, file_identity,
                        invocation_map, read_record)
from .plan import MEDIA, PROBE_DIR as PROBE

_PHASES = {"open", "units", "closed"}
EVIDENCE_INCOMPLETE = "credential-removal evidence incomplete; the recovery fence stays open"


def _load(root, uid, name):
    fd = os.open(name, _READ, dir_fd=root)
    try:
        return decode(read_record(fd, uid))
    finally:
        os.close(fd)


def _opening(value, nonce):
    require(type(value) is dict and set(value) == {"version", "selector", "nonce", "owner_invocation"}
            and type(value["version"]) is int and value["version"] == 1 and value["nonce"] == nonce
            and hex_value(value["selector"], 64) and hex_value(value["owner_invocation"], 32),
            "invalid recovery opening record")
    return value


def require_clear(store):
    """The cross-profile lock must be held during every read or write."""
    with child_directory(store.root, "recovery", store.uid) as root:
        rows = {}
        for name in os.listdir(root):
            nonce, _, phase = name.partition(".")
            require(hex_value(nonce, 32) and phase in _PHASES, "unknown recovery state")
            rows.setdefault(nonce, {})[phase] = _load(root, store.uid, name)
        for nonce, records in rows.items():
            require(set(records) == _PHASES, "unresolved VM cleanup fences admission")
            opening = _opening(records["open"], nonce)
            units = invocation_map(records["units"], nonce)
            _owner_invocation(opening, units)
            require(records["closed"] == _closing(opening, units), "unresolved VM cleanup fences admission")


def _owner_invocation(opening, units):
    require(units["owner"] == (f"dincharya-l2@{opening['selector']}.service", opening["owner_invocation"]),
            "recovery owner invocation differs")


def _closing(opening, units):
    return {"status": "media-removed", "opening_sha256": digest(opening), "invocations_sha256": digest(units)}


@dataclass(frozen=True)
class Recovery:
    store: object
    nonce: str

    @classmethod
    def begin(cls, store, admission):
        nonce = admission.nonce
        row = _opening({"version": 1, "selector": admission.selector, "nonce": nonce,
                       "owner_invocation": admission.owner_invocation}, nonce)
        with child_directory(store.root, "recovery", store.uid) as root:
            create_record(root, f"{nonce}.open", row)
        return cls(store, nonce)

    def record_units(self, invocations):
        with child_directory(self.store.root, "recovery", self.store.uid) as root:
            opening = _opening(_load(root, self.store.uid, f"{self.nonce}.open"), self.nonce)
            units = invocation_map(invocations, self.nonce)
            _owner_invocation(opening, units)
            create_record(root, f"{self.nonce}.units", units)

    def witnesses(self):
        with child_directory(self.store.root, "recovery", self.store.uid) as root:
            opening = _opening(_load(root, self.store.uid, f"{self.nonce}.open"), self.nonce)
            units = invocation_map(_load(root, self.store.uid, f"{self.nonce}.units"), self.nonce)
            _owner_invocation(opening, units)
        return opening, units

    def finish(self, readback, media, evidence=None):
        """Remove the media, then close the fence. `evidence` (G-1, TC03-B; mandatory since TC03-A2) is a callable evaluated
        AFTER the media are gone and BEFORE the closing record is written: the host witnesses need the removed state, and
        closure must never precede complete credential-removal evidence. It must return exactly True; anything else, an
        exception, or NO evidence callable at all leaves the fence open with the media already removed. There is no path
        that closes the fence without the combined host and guest evidence."""
        opening, units = self.witnesses()
        require(media.nonce == self.nonce, "cleanup media belongs to another run")
        verify_stopped(units, readback)
        with child_directory(self.store.root, "recovery", self.store.uid) as root:
            require(f"{self.nonce}.closed" not in os.listdir(root), "VM cleanup already closed")
            media.remove()
            try:
                complete = evidence is not None and evidence() is True
            except Exception:
                complete = False
            require(complete, EVIDENCE_INCOMPLETE)
            create_record(root, f"{self.nonce}.closed", _closing(opening, units))


def verify_stopped(units, readback):
    require(type(readback) is dict and set(readback) == set(ROLES), "both role shutdown witnesses required")
    for role in ROLES:
        unit, invocation = units[role]
        row = readback[role]
        require(type(row) is dict and row.get("state") in ("inactive", "failed"), "role service still active")
        expected = {"unit": unit, "invocation": invocation, "state": row["state"],
                    "restart_disabled": True, "pending_job": False, "populated": False,
                    "recursive_members": [], "media_handles": []}
        require(canonical(row) == canonical(expected), "QEMU or connector teardown is unproven")


def zeroize(directory, name):
    """Overwrite a credential medium with zeros, flush and read it back before it is unlinked, and return the WIPE RECORD.

    The record is the positive evidence of what was overwritten: `{"name", "size", "inode": [dev, ino],
    "readback_sha256", "zero_sha256"}`; the readback digest is of the bytes actually read back from the medium after the
    fsync and equals the digest of `size` zero bytes only when every byte read back was zero. A medium with no bytes is
    refused (nothing could be overwritten or read back). Best effort on tmpfs by design (the media are never on persistent
    storage); a failure refuses cleanup so the recovery fence stays open.
    """
    info = os.stat(name, dir_fd=directory, follow_symlinks=False)
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "credential medium is not a single regular file")
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=directory)
    try:
        os.fchmod(fd, 0o600)
    finally:
        os.close(fd)
    fd = os.open(name, os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=directory)
    try:
        opened = os.fstat(fd)
        require((opened.st_dev, opened.st_ino) == (info.st_dev, info.st_ino), "credential medium was replaced")
        size, block = opened.st_size, b"\x00" * 65536
        require(size > 0, "credential medium holds no bytes to overwrite")
        position = 0
        while position < size:
            position += os.pwrite(fd, block[:min(len(block), size - position)], position)
        os.fsync(fd)
        position, readback = 0, sha256()
        while position < size:
            chunk = os.pread(fd, min(len(block), size - position), position)
            require(chunk and not chunk.strip(b"\x00"), "credential medium zeroization unverified")
            readback.update(chunk)
            position += len(chunk)
    finally:
        os.close(fd)
    return {"name": name, "size": size, "inode": [opened.st_dev, opened.st_ino], "readback_sha256": readback.hexdigest(),
            "zero_sha256": zero_digest(size)}


def zero_digest(size):
    digest, left = sha256(), size
    while left > 0:
        step = min(left, 65536)
        digest.update(b"\x00" * step)
        left -= step
    return digest.hexdigest()


PROBE_CONTROL = ("agent.sock", "binding.json", "launch.json")


def remove_probe(role_fd, uid, role):
    """Zeroize and remove one role's credential-free probe guest subtree (`<role>/probe`) with a witness.

    The credential medium (blank) and the per-probe binding (a role-derived key) are overwritten with zeros and read back
    before they are unlinked; overlay and evidence are unlinked; the control socket and launch record are unlinked; both
    directories are removed. Any unexpected entry, type or link count refuses (media stay) and the witness is never produced
    for a partial removal. Returns {"role", "present", "media", "credential_zeroized", "binding_zeroized", "socket",
    "launch", "removed"}; an absent subtree is `present: False`."""
    witness = {"role": role, "present": False, "media": [], "credential_zeroized": False, "binding_zeroized": False,
               "socket": "absent", "launch": "absent", "removed": False}
    try:
        probe = os.open(PROBE, _DIR, dir_fd=role_fd)
    except FileNotFoundError:
        witness["removed"] = True
        return witness
    witness["present"] = True
    try:
        names = set(os.listdir(probe))
        require(names <= {*MEDIA, "control"}, "unowned probe guest entry")
        for name in sorted(names & set(MEDIA)):
            info = os.stat(name, dir_fd=probe, follow_symlinks=False)
            require(stat.S_ISREG(info.st_mode) and info.st_uid == uid and info.st_nlink == 1,
                    "probe guest medium is an unexpected file")
            if name == MEDIA[1]:
                zeroize(probe, name)
                witness["credential_zeroized"] = True
            os.unlink(name, dir_fd=probe)
            witness["media"].append(name)
        if "control" in names:
            control = os.open("control", _DIR, dir_fd=probe)
            try:
                entries = set(os.listdir(control))
                require(entries <= set(PROBE_CONTROL), "unowned probe control entry")
                for name in sorted(entries):
                    info = os.stat(name, dir_fd=control, follow_symlinks=False)
                    require(info.st_nlink == 1 and (stat.S_ISSOCK(info.st_mode) if name == "agent.sock"
                                                    else stat.S_ISREG(info.st_mode)), "unexpected probe control file")
                    if name == "binding.json":
                        zeroize(control, name)
                        witness["binding_zeroized"] = True
                    os.unlink(name, dir_fd=control)
                    if name == "agent.sock":
                        witness["socket"] = "removed"
                    elif name == "launch.json":
                        witness["launch"] = "removed"
                os.fsync(control)
            finally:
                os.close(control)
            os.rmdir("control", dir_fd=probe)
        os.fsync(probe)
    finally:
        os.close(probe)
    os.rmdir(PROBE, dir_fd=role_fd)
    os.fsync(role_fd)
    witness["removed"] = True
    return witness


class RunMedia:
    """Root-owned run/role directories with only the control subdir role writable."""

    def __init__(self, runtime_fd, nonce, *, uid=0):
        require(hex_value(nonce, 32), "invalid media run")
        directory_info(runtime_fd, uid)
        self.runtime_fd, self.nonce, self.uid = runtime_fd, nonce, uid
        self.zeroized, self.probe_witness, self.wipes = [], {}, {}

    def _open(self, parent, name):
        fd = os.open(name, _DIR, dir_fd=parent)
        try:
            directory_info(fd, self.uid)
            return fd
        except BaseException:
            os.close(fd)
            raise

    def open_role(self, role):
        require(role in ROLES, "invalid media role")
        run = self._open(self.runtime_fd, self.nonce)
        try:
            return self._open(run, role)
        finally:
            os.close(run)

    def verify_role(self, role, fd):
        current = self.open_role(role)
        try:
            require(file_identity(os.fstat(current)) == file_identity(os.fstat(fd)), "role media directory replaced")
        finally:
            os.close(current)

    def residue(self):
        """Names still present under this run's media tree, or [] once it is gone."""
        try:
            run = self._open(self.runtime_fd, self.nonce)
        except FileNotFoundError:
            return []
        try:
            return sorted(os.listdir(run))
        finally:
            os.close(run)

    def remove(self):
        try:
            run = self._open(self.runtime_fd, self.nonce)
        except FileNotFoundError:
            return  # A prior cleanup may have removed the owned run directory.
        try:
            require(set(os.listdir(run)) <= set(ROLES), "unowned run directory entry")
            for role in ROLES:
                try:
                    directory = self._open(run, role)
                except FileNotFoundError:
                    continue
                try:
                    self._remove_role(role, directory)
                finally:
                    os.close(directory)
                os.rmdir(role, dir_fd=run)
            os.fsync(run)
        finally:
            os.close(run)
        os.rmdir(self.nonce, dir_fd=self.runtime_fd)
        os.fsync(self.runtime_fd)

    def _remove_role(self, role, directory):
        self.verify_role(role, directory)
        names = set(os.listdir(directory))
        require(names <= {*MEDIA, "control", "relay", PROBE}, "unowned role media entry")
        if PROBE in names:      # a probe guest subtree left by an interrupted or refused probe: same removal and witness
            self.probe_witness[role] = remove_probe(directory, self.uid, role)
            names.discard(PROBE)
        for name in sorted(names & set(MEDIA)):
            info = os.stat(name, dir_fd=directory, follow_symlinks=False)
            require(stat.S_ISREG(info.st_mode) and info.st_uid == self.uid and info.st_nlink == 1,
                    "role media is an unexpected file")
            if name == MEDIA[1]:
                self.wipes[f"{role}/{name}"] = zeroize(directory, name)
                self.zeroized.append(role)
            os.unlink(name, dir_fd=directory)
        if "control" in names:
            control = os.open("control", _DIR, dir_fd=directory)
            try:
                sockets = set(os.listdir(control))
                require(sockets <= {"agent.sock"}, "unowned control directory entry")
                if sockets:
                    info = os.stat("agent.sock", dir_fd=control, follow_symlinks=False)
                    require(stat.S_ISSOCK(info.st_mode) and info.st_nlink == 1, "unexpected control socket")
                    os.unlink("agent.sock", dir_fd=control)
            finally:
                os.close(control)
            os.rmdir("control", dir_fd=directory)
        if "relay" in names:
            relay = self._open(directory, "relay")
            try:
                info = os.fstat(relay)
                require(info.st_uid == self.uid and not info.st_mode & 0o022, "untrusted connector slot directory")
                slots = set(os.listdir(relay))
                require(slots <= {f"stream-{i}" for i in range(CONNECTOR_LIMIT)}, "unowned connector slot entry")
                for name in sorted(slots):
                    info = os.stat(name, dir_fd=relay, follow_symlinks=False)
                    require(stat.S_ISREG(info.st_mode) and info.st_uid == self.uid and info.st_nlink == 1,
                            "unexpected connector slot file")
                    os.unlink(name, dir_fd=relay)
            finally:
                os.close(relay)
            os.rmdir("relay", dir_fd=directory)
        os.fsync(directory)


# ----------------------------------------------------------------------------------------------------
# Verified cleanup record and interrupted-run recovery
# ----------------------------------------------------------------------------------------------------

def _witness_ok(row, role, unit_pair):
    unit, invocation = unit_pair
    expected = {"role": role, "unit": unit, "invocation": invocation, "owned_pid_alive": False,
                "cgroup_procs": [], "connector_procs": []}
    return type(row) is dict and canonical(row) == canonical(expected)


def cleanup_profile(recovery, media, *, run, readback, process, evidence=None):
    """Verify exit and removal per role and return one structured record for the profile.

    `readback` is the systemd witness `verify_stopped` accepts. `process` maps each role to the
    owned-PID/cgroup witness {role, unit, invocation, owned_pid_alive, cgroup_procs, connector_procs}.
    Any missing or contradictory witness yields status "uncertain": media are kept and the recovery
    fence stays open. The record only ever adds fields; nothing in it is a credential.

    `evidence` (G-1, TC03-B) is the credential-removal gate `Recovery.finish` evaluates after the media are removed and
    before the fence closes; without a complete answer the status stays "uncertain" and `recovery_closed` False.
    """
    opening, units = recovery.witnesses()
    record = {"version": 1, "profile": run, "nonce": recovery.nonce, "status": "uncertain",
              "recovery_closed": False, "reasons": [],
              "roles": {role: {"unit_stopped": False, "qemu_exited": False, "connector_gone": False,
                                "credential_media": "unverified", "scratch": "unverified"} for role in ROLES}}
    try:
        verify_stopped(units, readback)
        for role in ROLES:
            record["roles"][role]["unit_stopped"] = True
    except Exception:
        record["reasons"].append("role service stop unproven")
    for role in ROLES:
        row = process.get(role) if type(process) is dict else None
        if _witness_ok(row, role, units[role]):
            record["roles"][role]["qemu_exited"] = True
            record["roles"][role]["connector_gone"] = True
        else:
            record["reasons"].append(f"{role} owned process or connector exit unproven")
    if record["reasons"]:
        return record  # never remove media while any process may still hold them
    try:
        recovery.finish(readback, media, evidence)
    except Exception as error:
        record["reasons"].append("credential removal evidence incomplete" if str(error) == EVIDENCE_INCOMPLETE
                                 else "media removal refused or incomplete")
        return record
    if media.residue():
        record["reasons"].append("scratch storage residue remains")
        return record
    for role in ROLES:
        record["roles"][role]["credential_media"] = "zeroized-removed" if role in media.zeroized else "absent"
        record["roles"][role]["scratch"] = "removed"
    record["status"], record["recovery_closed"] = "clean", True
    return record


def owner_confirm_cleanup(store, runtime_fd, nonce, readback, process, *, uid=0, evidence=None):
    """Owner-run confirmation for one unresolved run whose unit witness was recorded.

    An interrupted run has no live guest to produce the combined host and guest credential-removal evidence, so this path
    can never close the recovery fence by itself. With the units stopped and every process witness holding it removes the
    media and returns status `owner-confirmed-interrupted` with `recovery_closed` False: the run stays unresolved and
    admission stays blocked. The fence closes only when the owner supplies `evidence`, a callable returning exactly True
    after the same complete combined credential-removal evaluation a normal run needs."""
    recovery = Recovery(store, nonce)
    media = RunMedia(runtime_fd, nonce, uid=uid)
    record = cleanup_profile(recovery, media, run="interrupted", readback=readback, process=process, evidence=evidence)
    if record["status"] == "uncertain" and record["reasons"] == ["credential removal evidence incomplete"]:
        record["status"] = "owner-confirmed-interrupted"
    return record


def scan_residue(store, runtime_fd):
    """Interrupted-run detection. Call under the cross-profile lock before any admission."""
    unresolved = set()
    with child_directory(store.root, "recovery", store.uid) as root:
        phases = {}
        for name in os.listdir(root):
            nonce, _, phase = name.partition(".")
            require(hex_value(nonce, 32) and phase in _PHASES, "unknown recovery state")
            phases.setdefault(nonce, set()).add(phase)
        unresolved |= {nonce for nonce, found in phases.items() if "closed" not in found}
        closed = {nonce for nonce, found in phases.items() if "closed" in found}
    names = os.listdir(runtime_fd)
    unknown = sorted(name for name in names if not hex_value(name, 32))
    runs = {name for name in names if hex_value(name, 32)}
    return {"unresolved_recovery": sorted(unresolved), "orphan_runtime": sorted(runs - closed - unresolved),
            "closed_with_media": sorted(runs & closed), "unknown_entries": unknown}


def startup_gate(store, runtime_fd):
    """Refuse a new run while any interrupted run left state, until the owner confirms cleanup."""
    found = scan_residue(store, runtime_fd)
    require(not any(found.values()), "interrupted run residue; owner-confirmed cleanup required")
    require_clear(store)
    return found
