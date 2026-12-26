"""Guest-side G-1 teardown witness (TC03-B): positive, credential-free evidence that nothing survives a stopped guest role.

`GuestTeardown.run(role)` first asks the role to stop (application worker or Telegram client), then reports six items.
An item is `removed` only with positive evidence this module collected; anything it could not read, remove or prove is
`uncertain` (inaccessible /proc, mount, limit or unit evidence is never clean). No file NAME, pattern or "no *.session"
absence is ever used as proof, and no file content is read or returned.

* processes         : no process of a credential consumer (agent, application worker, Bot API forwarder uids), none matching
                      a worker marker, none holding a descriptor in the stage directory. The requesting agent is the only
                      exempt process (it is the caller) and is covered by core_dumps and by the host's QEMU-exit evidence.
                      A process whose descriptors cannot be read is `uncertain` (kernel threads excepted).
* credential_files  : every staged field must be present, overwritten with zeros, fsync'd, READ BACK as zeros, truncated and
                      unlinked: one verified wipe record per field (`scanned` is the number of verified records). A field
                      that was already absent has no record and is `uncertain`.
* temporary_storage : every declared tmpfs root and the stage directory is proven a memory file system by the mount table,
                      swap is proven off, and no entry exists that an exact inventory does not explain.
* session_persistence: every declared writable root is memory-backed, read-only or absent, and holds no unexplained entry.
* persistent_copies : declared persistent roots and the root file system are read-only, memory-backed (or an overlay whose
                      upper layer is memory-backed).
* core_dumps        : `core_pattern` pipe to /bin/false, `suid_dumpable` 0, RLIMIT_CORE (0, 0) of this process and of the
                      requesting agent, and `LimitCORE=0` read back for EVERY credential-consumer unit (the unit property
                      applies for the whole life of each consumer process).

All file-system roots, the mount table and the process table are parameters so offline tests use real temporary data.
"""
from hashlib import sha256
import os
import re
import resource
import stat

from ..telegram.l2r_protocol import TEARDOWN_ITEMS
from .custody import FIELDS

FORWARDER_USER = "dincharya-l2-botapi"          # equals botapi_forwarder.FORWARDER_USER (asserted in tests)
CONSUMER_UNITS = ("dincharya-l2-agent.service", "dincharya-l2-worker.service", "dincharya-l2-botapi.service")
MEMORY_FS = frozenset({"tmpfs", "ramfs"})
RUN_ALLOW = frozenset({"dincharya-l2-agent", "dincharya-l2-agent/witness.sock", "dincharya-l2-botapi",
                       "dincharya-l2-botapi/ca.pem", "dincharya-l2-guard.sock", "dincharya-l2-credential"})

REMOVED, UNCERTAIN = "removed", "uncertain"
TMPFS_ROOTS = ("/tmp", "/dev/shm", "/run")
PERSISTENT_ROOTS = ("/var/tmp", "/var/lib/dincharya-l2", "/var/log")
CORE_PATTERN = "|/bin/false"
MAX_ENTRIES = 200_000
MAX_SCANNED = 10_000_000
ZERO_CHUNK = b"\x00" * 65536


def _item(state, scanned):
    return {"state": state if scanned > 0 else UNCERTAIN, "scanned": scanned}


def zero_digest(size):
    digest, left = sha256(), size
    while left > 0:
        step = min(left, len(ZERO_CHUNK))
        digest.update(ZERO_CHUNK[:step])
        left -= step
    return digest.hexdigest()


def valid_wipe(record, name):
    """A wipe record is evidence only with its name, a positive size and a readback digest equal to the digest of that many
    zero bytes (recomputed here)."""
    return (type(record) is dict and set(record) == {"name", "size", "readback_sha256"} and record["name"] == name
            and type(record["size"]) is int and 0 < record["size"] <= 1 << 24
            and record["readback_sha256"] == zero_digest(record["size"]))


def mount_table(path):
    """[(mountpoint, fstype, options, super_options)] from a mountinfo file; raises OSError/ValueError if unreadable."""
    with open(path, "rb") as stream:
        return parse_mountinfo(stream.read(1 << 20).decode("utf-8", "replace"))


def parse_mountinfo(text):
    rows = []
    for line in text.splitlines():
        head, _, tail = line.partition(" - ")
        fields, rest = head.split(), tail.split()
        if len(fields) < 6 or len(rest) < 3:
            raise ValueError("mountinfo row")
        mountpoint = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), fields[4])
        rows.append((mountpoint, rest[0], frozenset(fields[5].split(",")), frozenset(rest[2].split(","))))
    if not rows:
        raise ValueError("empty mountinfo")
    return rows


def mount_of(table, path):
    best = None
    for row in table:
        point = row[0]
        if path == point or path.startswith(point.rstrip("/") + "/") or point == "/":
            if best is None or len(point) >= len(best[0]):
                best = row
    return best


class GuestTeardown:
    def __init__(self, *, stage_dir, stop, markers=(), consumer_uids=(), proc_root="/proc", tmpfs_roots=TMPFS_ROOTS,
                 persistent_roots=PERSISTENT_ROOTS, sys_root="/proc/sys", self_pid=None, getrlimit=resource.getrlimit,
                 mountinfo=None, swaps=None, lenient_roots=("/run",), allow=RUN_ALLOW, root_fs="/",
                 consumer_units=CONSUMER_UNITS, unit_show=None):
        self.stage_dir, self.stop, self.markers = str(stage_dir), stop, tuple(markers)
        self.consumer_uids, self.proc_root, self.sys_root = frozenset(consumer_uids), str(proc_root), str(sys_root)
        self.tmpfs_roots, self.persistent_roots = tuple(tmpfs_roots), tuple(persistent_roots)
        self.self_pid = os.getpid() if self_pid is None else self_pid
        self.getrlimit = getrlimit
        self.mountinfo = str(mountinfo) if mountinfo is not None else f"{self.proc_root}/self/mountinfo"
        self.swaps = str(swaps) if swaps is not None else f"{self.proc_root}/swaps"
        self.lenient_roots, self.allow, self.root_fs = tuple(lenient_roots), frozenset(allow), str(root_fs)
        self.consumer_units, self.unit_show = tuple(consumer_units), unit_show
        self.wipes = []

    # --- stop ---------------------------------------------------------------------------------------------------
    def _stop(self):
        try:
            return self.stop() is True        # None (no answer) is not a stop
        except Exception:
            return False

    # --- processes ------------------------------------------------------------------------------------------------
    def _read(self, path, limit=8192):
        with open(path, "rb") as stream:
            return stream.read(limit)

    def processes(self):
        scanned, bad = 0, False
        try:
            pids = [int(name) for name in os.listdir(self.proc_root) if name.isdigit()]
        except OSError:
            return _item(UNCERTAIN, 0)
        for pid in sorted(pids):
            base = f"{self.proc_root}/{pid}"
            try:
                status = self._read(f"{base}/status").decode("ascii", "replace")
            except FileNotFoundError:
                continue                            # exited between listing and reading
            except OSError:
                bad = True
                continue
            scanned += 1
            fields = dict(line.split(":\t", 1) for line in status.splitlines() if ":\t" in line)
            if fields.get("Kthread", "0").strip() == "1":
                continue
            try:
                uid = int(fields["Uid"].split()[0])
            except (KeyError, ValueError, IndexError):
                bad = True
                continue
            if pid != self.self_pid:
                try:
                    cmdline = self._read(f"{base}/cmdline").replace(b"\x00", b" ").decode("utf-8", "replace")
                except FileNotFoundError:
                    continue
                except OSError:
                    bad = True
                    continue
                if uid in self.consumer_uids or any(marker in cmdline for marker in self.markers):
                    bad = True
                    continue
            try:
                descriptors = os.listdir(f"{base}/fd")
            except FileNotFoundError:
                continue
            except OSError:
                bad = True                          # an unreadable descriptor table is UNVERIFIED, never clean
                continue
            for name in descriptors:
                try:
                    target = os.readlink(f"{base}/fd/{name}")
                except FileNotFoundError:
                    continue
                except OSError:
                    bad = True
                    continue
                if target.removesuffix(" (deleted)").startswith(self.stage_dir):
                    bad = True
        return _item(UNCERTAIN if bad else REMOVED, scanned)

    # --- staged credential files ---------------------------------------------------------------------------------------
    def _wipe(self, name):
        """Overwrite, fsync, read back, truncate, unlink and re-check one staged field. Returns its wipe record or None."""
        path = os.path.join(self.stage_dir, name)
        try:
            info = os.lstat(path)
            if not stat.S_ISREG(info.st_mode) or info.st_size <= 0 or info.st_nlink != 1:
                return None
            os.chmod(path, 0o600)                   # staged files are 0400; the owner may restore write to destroy
            fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC)
            try:
                opened = os.fstat(fd)
                if (opened.st_dev, opened.st_ino) != (info.st_dev, info.st_ino):
                    return None
                size, position = opened.st_size, 0
                while position < size:
                    position += os.pwrite(fd, ZERO_CHUNK[:min(len(ZERO_CHUNK), size - position)], position)
                os.fsync(fd)
                position, readback = 0, sha256()
                while position < size:
                    chunk = os.pread(fd, min(len(ZERO_CHUNK), size - position), position)
                    if not chunk or chunk.strip(b"\x00"):
                        return None
                    readback.update(chunk)
                    position += len(chunk)
                os.ftruncate(fd, 0)
            finally:
                os.close(fd)
            os.unlink(path)
        except OSError:
            return None
        try:
            os.lstat(path)
            return None                             # still present after unlink
        except FileNotFoundError:
            pass
        except OSError:
            return None
        return {"name": name, "size": size, "readback_sha256": readback.hexdigest()}

    def credential_files(self, role):
        """One verified wipe record per staged field; `scanned` is the number of verified records. A field that was already
        absent (nothing to wipe, nothing proving it ever held a credential or that a copy was not kept) is uncertain."""
        self.wipes, bad = [], False
        for name, _ in FIELDS[role]:
            record = self._wipe(name)
            if record is None:
                bad = True
            else:
                self.wipes.append(record)
        try:
            bad = bad or bool(os.listdir(self.stage_dir))      # nothing else may remain in the stage directory
        except FileNotFoundError:
            pass
        except OSError:
            bad = True
        return _item(UNCERTAIN if bad else REMOVED, len(self.wipes))

    def credential_files_readback(self, role):
        """Read-only absence readback (the guard's `witness`): each staged name is absent and the directory is empty. Used
        only as a second check beside the wipe records, never as proof by itself."""
        scanned, bad = 0, False
        for name, _ in FIELDS[role]:
            scanned += 1
            try:
                os.lstat(os.path.join(self.stage_dir, name))
                bad = True
            except FileNotFoundError:
                pass
            except OSError:
                bad = True
        try:
            bad = bad or bool(os.listdir(self.stage_dir))
            scanned += 1
        except FileNotFoundError:
            scanned += 1
        except OSError:
            bad = True
        return _item(UNCERTAIN if bad else REMOVED, scanned)

    # --- storage evidence ----------------------------------------------------------------------------------------------
    def _table(self):
        try:
            return mount_table(self.mountinfo)
        except (OSError, ValueError):
            return None

    def _memory_backed(self, table, path):
        row = mount_of(table, path)
        return row is not None and row[1] in MEMORY_FS

    def _writable_safe(self, table, path):
        """memory-backed, read-only, or absent: nothing written there can persist past the guest."""
        try:
            os.lstat(path)
        except FileNotFoundError:
            return True
        except OSError:
            return False
        row = mount_of(table, path)
        return row is not None and (row[1] in MEMORY_FS or "ro" in row[2])

    def _unexplained(self, root, scanned_box):
        """Entries under `root` that no exact inventory explains (content independent: any name). In a strict root every
        entry is unexplained unless allow-listed; elsewhere only consumer-owned entries are."""
        strict = root not in self.lenient_roots
        try:
            info = os.lstat(root)
        except FileNotFoundError:
            scanned_box[0] += 1
            return False
        except OSError:
            return True
        if not stat.S_ISDIR(info.st_mode):
            return True
        stack, bad = [(root, "")], False
        while stack:
            directory, rel = stack.pop()
            try:
                with os.scandir(directory) as entries:
                    for entry in entries:
                        scanned_box[0] += 1
                        if scanned_box[0] > MAX_ENTRIES:
                            return True
                        relative = f"{rel}/{entry.name}".lstrip("/")
                        try:
                            owner = entry.stat(follow_symlinks=False).st_uid
                        except OSError:
                            return True
                        if relative not in self.allow and (strict or owner in self.consumer_uids):
                            bad = True
                        if entry.is_dir(follow_symlinks=False):
                            stack.append((entry.path, relative))
            except OSError:
                return True
        scanned_box[0] += 1
        return bad

    def _swap_off(self):
        try:
            lines = [line for line in self._read(self.swaps, 1 << 16).decode("ascii", "replace").splitlines() if line.strip()]
        except OSError:
            return False
        return len(lines) <= 1               # only the header row

    def temporary_storage(self):
        table = self._table()
        if table is None:
            return _item(UNCERTAIN, 0)
        box, bad = [1], False
        if not self._memory_backed(table, self.stage_dir):
            bad = True
        for root in self.tmpfs_roots:
            if os.path.lexists(root) and not self._memory_backed(table, root):
                bad = True
            if self._unexplained(root, box):
                bad = True
        if not self._swap_off():
            bad = True
        return _item(UNCERTAIN if bad else REMOVED, box[0])

    def session_persistence(self):
        table = self._table()
        if table is None:
            return _item(UNCERTAIN, 0)
        box, bad = [1], False
        for root in self.tmpfs_roots + self.persistent_roots:
            if not self._writable_safe(table, root) or self._unexplained(root, box):
                bad = True
        return _item(UNCERTAIN if bad else REMOVED, box[0])

    def persistent_copies(self):
        table = self._table()
        if table is None:
            return _item(UNCERTAIN, 0)
        box, bad = [1], False
        for root in self.persistent_roots:
            if not self._writable_safe(table, root) or self._unexplained(root, box):
                bad = True
        row = mount_of(table, self.root_fs)
        if row is None:
            bad = True
        elif not (row[1] in MEMORY_FS or "ro" in row[2]):
            upper = next((o.split("=", 1)[1] for o in row[3] if o.startswith("upperdir=")), None)
            if row[1] != "overlay" or upper is None or not self._memory_backed(table, upper):
                bad = True
        return _item(UNCERTAIN if bad else REMOVED, box[0] + 1)

    # --- core dumps ----------------------------------------------------------------------------------------------------
    def _limit_zero(self, pid):
        try:
            for line in self._read(f"{self.proc_root}/{pid}/limits", 4096).decode("ascii", "replace").splitlines():
                if line.startswith("Max core file size"):
                    parts = line.split()
                    return parts[-3:-1] == ["0", "0"]
        except OSError:
            pass
        return False

    def core_dumps(self):
        try:
            pattern = self._read(f"{self.sys_root}/kernel/core_pattern", 256).decode("ascii").strip()
            dumpable = self._read(f"{self.sys_root}/fs/suid_dumpable", 16).decode("ascii").strip()
            limits = self.getrlimit(resource.RLIMIT_CORE)
        except (OSError, ValueError):
            return _item(UNCERTAIN, 0)
        ok = pattern == CORE_PATTERN and dumpable == "0" and tuple(limits) == (0, 0) and self._limit_zero(self.self_pid)
        count = 4
        # historical protection: each credential-consumer unit must read back LimitCORE=0 (enforced from process start)
        if not self.consumer_units or self.unit_show is None:
            ok = False
        else:
            for unit in self.consumer_units:
                count += 1
                try:
                    shown = self.unit_show(unit)
                except Exception:
                    shown = None
                if type(shown) is not dict or shown.get("LimitCORE") not in ("0", "0:0"):
                    ok = False
        return _item(REMOVED if ok else UNCERTAIN, count)

    # --- entry ---------------------------------------------------------------------------------------------------------
    def run(self, role):
        stopped = self._stop()
        items = {"processes": self.processes(), "credential_files": self.credential_files(role),
                 "temporary_storage": self.temporary_storage(), "session_persistence": self.session_persistence(),
                 "persistent_copies": self.persistent_copies(), "core_dumps": self.core_dumps()}
        assert tuple(items) == TEARDOWN_ITEMS
        return {"role": role, "stopped": stopped, "items": items}


class GuardedTeardown:
    """Agent-side G-1 witness that delegates every privileged step to the guest guard.

    Order: stop the role (worker through the guard, or the client disconnect), `unstage` (zero, fsync, unlink, readback
    absent), then `witness` (root /proc fd scan, tmpfs and persistent-root scans, core settings). `credential_files` is
    `removed` only when BOTH the unstage and the independent witness readback say so. A guard failure or a malformed
    item is `uncertain` with `scanned` 0; nothing is ever reported removed without the guard's positive record
    (one verified wipe record per staged field).
    """

    def __init__(self, guard, stop):
        self.guard, self.stop = guard, stop

    def _stop(self):
        try:
            return self.stop() is True
        except Exception:
            return False

    @staticmethod
    def _clean(item):
        ok = (type(item) is dict and set(item) == {"state", "scanned"} and item["state"] in (REMOVED, UNCERTAIN)
              and type(item["scanned"]) is int and 0 <= item["scanned"] <= MAX_SCANNED)
        if not ok:
            return {"state": UNCERTAIN, "scanned": 0}
        return {"state": item["state"] if item["scanned"] > 0 else UNCERTAIN, "scanned": item["scanned"]}

    def run(self, role):
        stopped = self._stop()
        unstaged = witness = None
        wipes = None
        try:
            reply = self.guard.call("unstage")
            unstaged, wipes = reply["credential_files"], reply.get("wipes")
        except Exception:
            pass
        try:
            witness = self.guard.call("witness")["items"]
        except Exception:
            pass
        items = {}
        for name in TEARDOWN_ITEMS:
            source = witness.get(name) if type(witness) is dict else None
            item = self._clean(source)
            if name == "credential_files":
                other = self._clean(unstaged)
                names = [field for field, _ in FIELDS[role]]
                records = wipes if type(wipes) is list and len(wipes) == len(names) else None
                proven = records is not None and all(valid_wipe(r, n) for r, n in zip(records, names))
                # the item is `removed` only with one verified wipe record per field AND the independent absence readback;
                # `scanned` is the number of verified wipe records, which the host contract compares to the field count
                done = proven and other["state"] == REMOVED and item["state"] == REMOVED
                item = {"state": REMOVED if done else UNCERTAIN, "scanned": len(names) if done else 0}
            items[name] = item
        return {"role": role, "stopped": stopped, "items": items}


def consumer_uids(names, getpwnam=None):
    """Numeric uids of the guest's credential consumers (unknown names are skipped, never guessed)."""
    import pwd

    lookup = getpwnam or pwd.getpwnam
    uids = []
    for name in (*names, FORWARDER_USER) if FORWARDER_USER not in names else names:
        try:
            uids.append(lookup(name).pw_uid)
        except KeyError:
            pass
    return tuple(uids)


__all__ = ["GuestTeardown", "GuardedTeardown", "Walker", "consumer_uids", "REMOVED", "UNCERTAIN"]
