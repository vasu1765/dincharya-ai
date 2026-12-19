"""Guest-side G-1 teardown witness: positive, credential-free evidence that nothing survives a stopped guest role.

`GuestTeardown.run(role)` first asks the role to stop (application worker or Telegram client), then reports six items.
An item is `removed` only when this module completed the scan and has positive evidence (`scanned` is the number of
directories, files, processes or checks it actually inspected, always at least 1); anything it could not read, remove or
prove is `uncertain`. It never reads or returns file contents, only names, types and counts, and never raises with
exception text: every OS error becomes `uncertain`.

Items (fixed schema, see `l2r_protocol.TEARDOWN_ITEMS`):

* processes        : no other process owned by a staged-credential consumer, none matching a worker marker, none (and not
                     this process) holding a descriptor inside the stage directory. A process whose descriptors cannot be
                     read and could be a holder (root or a consumer uid, not a kernel thread) is `uncertain`.
* credential_files : every staged field file overwritten with zeros, truncated, unlinked and re-checked with lstat; the
                     stage directory is empty afterwards.
* temporary_storage: declared tmpfs roots hold no credential-named file.
* session_persistence: no Telethon session file name anywhere under declared writable roots (the client uses MemorySession).
* persistent_copies: declared persistent writable mounts hold no credential-named file (the root file system is read-only
                     or an overlay and is deliberately not scanned).
* core_dumps       : `core_pattern` is the reviewed pipe to /bin/false, `suid_dumpable` is 0 and RLIMIT_CORE is (0, 0).

All file-system roots and the process table are parameters so offline tests use temporary directories.
"""
import os
import re
import resource
import stat

from ..telegram.l2r_protocol import TEARDOWN_ITEMS
from .custody import FIELDS

REMOVED, UNCERTAIN = "removed", "uncertain"
TMPFS_ROOTS = ("/tmp", "/dev/shm", "/run")
PERSISTENT_ROOTS = ("/var/tmp", "/var/lib/dincharya-l2", "/var/log")
CREDENTIAL_NAME = re.compile(r"(?i)^(?:bot-token|mtproto-(?:session|api)|.*api[_-]?hash.*|.*auth[_-]?key.*)$")
SESSION_NAME = re.compile(r"(?i)\.session(?:-journal|-wal|-shm)?$|^telethon.*\.sqlite")
CORE_PATTERN = "|/bin/false"
MAX_ENTRIES = 200_000
MAX_SCANNED = 10_000_000
ZERO_CHUNK = b"\x00" * 65536


def _item(state, scanned):
    return {"state": state if scanned > 0 else UNCERTAIN, "scanned": scanned}


class Walker:
    """Bounded, symlink-free walk. `matches` counts hits; `complete` is False after any error or on exceeding the bound."""

    def __init__(self, patterns):
        self.patterns, self.visited, self.matches, self.complete = patterns, 0, 0, True

    def run(self, root):
        try:
            info = os.lstat(root)
        except FileNotFoundError:
            self.visited += 1                      # a declared root that does not exist holds nothing
            return
        except OSError:
            self.complete = False
            return
        if not stat.S_ISDIR(info.st_mode):
            self.complete = False
            return
        stack = [root]
        while stack:
            directory = stack.pop()
            self.visited += 1
            if self.visited > MAX_ENTRIES:
                self.complete = False
                return
            try:
                with os.scandir(directory) as entries:
                    for entry in entries:
                        self.visited += 1
                        if self.visited > MAX_ENTRIES:
                            self.complete = False
                            return
                        if any(p.search(entry.name) for p in self.patterns):
                            self.matches += 1
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
            except OSError:
                self.complete = False

    def item(self):
        return _item(REMOVED if self.complete and self.matches == 0 else UNCERTAIN, self.visited)


class GuestTeardown:
    def __init__(self, *, stage_dir, stop, markers=(), consumer_uids=(), proc_root="/proc", tmpfs_roots=TMPFS_ROOTS,
                 persistent_roots=PERSISTENT_ROOTS, sys_root="/proc/sys", self_pid=None, getrlimit=resource.getrlimit):
        self.stage_dir, self.stop, self.markers = str(stage_dir), stop, tuple(markers)
        self.consumer_uids, self.proc_root, self.sys_root = frozenset(consumer_uids), str(proc_root), str(sys_root)
        self.tmpfs_roots, self.persistent_roots = tuple(tmpfs_roots), tuple(persistent_roots)
        self.self_pid = os.getpid() if self_pid is None else self_pid
        self.getrlimit = getrlimit

    # --- stop ---------------------------------------------------------------------------------------------------
    def _stop(self):
        try:
            return self.stop() is not False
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
                if pid == self.self_pid or uid == 0 or uid in self.consumer_uids:
                    bad = True                      # could hold a staged file and cannot be proven otherwise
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
    def credential_files(self, role):
        scanned, bad = 0, False
        for name, _ in FIELDS[role]:
            path = os.path.join(self.stage_dir, name)
            scanned += 1
            try:
                info = os.lstat(path)
            except FileNotFoundError:
                continue
            except OSError:
                bad = True
                continue
            try:
                if not stat.S_ISREG(info.st_mode):
                    bad = True
                    continue
                os.chmod(path, 0o600)               # staged files are 0400; the owner may restore write to destroy
                fd = os.open(path, os.O_WRONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
                try:
                    left = info.st_size
                    while left > 0:
                        left -= os.write(fd, ZERO_CHUNK[:min(left, len(ZERO_CHUNK))])
                    os.fsync(fd)
                    os.ftruncate(fd, 0)
                finally:
                    os.close(fd)
                os.unlink(path)
            except OSError:
                bad = True
                continue
            try:
                os.lstat(path)
                bad = True                          # still present after unlink
            except FileNotFoundError:
                pass
            except OSError:
                bad = True
        try:
            leftovers = os.listdir(self.stage_dir)
            scanned += 1
            bad = bad or bool(leftovers)
        except FileNotFoundError:
            scanned += 1                            # a removed runtime directory holds nothing
        except OSError:
            bad = True
        return _item(UNCERTAIN if bad else REMOVED, scanned)

    def credential_files_readback(self, role):
        """Read-only absence proof (the guard's `witness`): each staged name is absent and the directory is empty."""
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

    # --- storage scans -------------------------------------------------------------------------------------------------
    def _walk(self, roots, patterns):
        walker = Walker(patterns)
        for root in roots:
            walker.run(root)
        return walker.item()

    def temporary_storage(self):
        return self._walk(self.tmpfs_roots, (CREDENTIAL_NAME,))

    def session_persistence(self):
        return self._walk(self.tmpfs_roots + self.persistent_roots, (SESSION_NAME,))

    def persistent_copies(self):
        return self._walk(self.persistent_roots, (CREDENTIAL_NAME, SESSION_NAME))

    # --- core dumps ----------------------------------------------------------------------------------------------------
    def core_dumps(self):
        try:
            pattern = self._read(f"{self.sys_root}/kernel/core_pattern", 256).decode("ascii").strip()
            dumpable = self._read(f"{self.sys_root}/fs/suid_dumpable", 16).decode("ascii").strip()
            limits = self.getrlimit(resource.RLIMIT_CORE)
        except (OSError, ValueError):
            return _item(UNCERTAIN, 0)
        return _item(REMOVED if pattern == CORE_PATTERN and dumpable == "0" and tuple(limits) == (0, 0) else UNCERTAIN, 3)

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
    item is `uncertain` with `scanned` 0; nothing is ever reported removed without the guard's positive record.
    """

    def __init__(self, guard, stop):
        self.guard, self.stop = guard, stop

    def _stop(self):
        try:
            return self.stop() is not False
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
        try:
            unstaged = self.guard.call("unstage")["credential_files"]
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
                if other["state"] != REMOVED:
                    item = {"state": UNCERTAIN, "scanned": item["scanned"]}
            items[name] = item
        return {"role": role, "stopped": stopped, "items": items}


def consumer_uids(names, getpwnam=None):
    """Numeric uids of the guest's credential consumers (unknown names are skipped, never guessed)."""
    import pwd

    lookup = getpwnam or pwd.getpwnam
    uids = []
    for name in names:
        try:
            uids.append(lookup(name).pw_uid)
        except KeyError:
            pass
    return tuple(uids)


__all__ = ["GuestTeardown", "GuardedTeardown", "Walker", "consumer_uids", "REMOVED", "UNCERTAIN"]
