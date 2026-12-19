"""Owner-supplied runtime inventory for the prepared Python and PostgreSQL trees.

Verification never executes a runtime binary. It checks, by lstat and SHA-256 only:
the complete file set of each pinned root (no missing or extra entries), exact mode and
ownership, no group/world-writable or setuid/setgid entry, symbolic links confined to the
verified roots (or /usr), and ELF dynamic dependencies (PT_INTERP, DT_NEEDED, DT_RPATH,
DT_RUNPATH with $ORIGIN) resolved against the verified trees and an owner-pinned set of
system libraries. Not covered: ld.so.cache/ld.so.conf search (the resolver follows the
documented RPATH/RUNPATH then default-directory order and requires /etc/ld.so.preload to
be absent or empty), libraries loaded by dlopen without DT_NEEDED, and hard-link aliases
outside the roots. Standard library only.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import struct
import time

HEX = re.compile(r"[0-9a-f]{64}")
MODE = re.compile(r"[0-7]{4}")
SYSTEM_LIB_DIRS = ("/lib/x86_64-linux-gnu", "/usr/lib/x86_64-linux-gnu", "/lib64", "/usr/lib64", "/lib", "/usr/lib")
LINK_EXTRA = ("/usr",)
REQUIRED_PREFIX = "/opt"
OWNER = 0
PT_LOAD, PT_DYNAMIC, PT_INTERP = 1, 2, 3
DT_NULL, DT_NEEDED, DT_STRTAB, DT_RPATH, DT_RUNPATH = 0, 1, 5, 15, 29
MAX_DYNAMIC = 4096


class InventoryRefused(RuntimeError):
    pass


def require(condition, reason):
    if not condition:
        raise InventoryRefused(reason)


def file_sha256(path):
    with open(path, "rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _pairs(pairs):
    values = dict(pairs)
    require(len(values) == len(pairs), "duplicate inventory key")
    return values


def load(path, expected_sha256):
    """Read the owner inventory only if its bytes match the SHA-256 argument."""
    path = Path(path)
    require(isinstance(expected_sha256, str) and HEX.fullmatch(expected_sha256)
            and path.is_file() and not path.is_symlink() and file_sha256(path) == expected_sha256,
            "runtime inventory hash differs")
    manifest = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_pairs)
    check_schema(manifest)
    return manifest


def check_schema(manifest, *, prefix=REQUIRED_PREFIX):
    require(isinstance(manifest, dict) and set(manifest) == {"version", "roots", "entries", "system_libs"}
            and manifest["version"] == 1, "inventory schema differs")
    roots, entries, libs = manifest["roots"], manifest["entries"], manifest["system_libs"]
    require(isinstance(roots, list) and roots == sorted(set(roots)) and len(roots) >= 3
            and all(isinstance(r, str) and r.startswith(prefix + "/") and os.path.normpath(r) == r for r in roots),
            "inventory roots invalid")
    require(not any(a != b and (b + "/").startswith(a + "/") for a in roots for b in roots),
            "inventory roots overlap")
    require(isinstance(entries, dict) and entries and isinstance(libs, dict)
            and all(isinstance(k, str) and "/" not in k and HEX.fullmatch(str(v)) for k, v in libs.items()),
            "inventory entries invalid")
    for name, row in entries.items():
        require(isinstance(name, str) and os.path.normpath(name) == name and
                any(name == r or name.startswith(r + "/") for r in roots) and
                isinstance(row, dict) and row.get("type") in ("dir", "file", "link")
                and not any(ord(c) < 32 for c in name), "inventory entry invalid")
        base = {"type", "uid", "gid"} | ({"mode"} if row["type"] != "link" else set())
        extra = {"dir": set(), "file": {"sha256", "size"}, "link": {"target"}}[row["type"]]
        require(set(row) == base | extra and type(row["uid"]) is int and type(row["gid"]) is int
                and (row["type"] == "link" or MODE.fullmatch(str(row["mode"]))), "inventory entry fields invalid")
        if row["type"] == "file":
            require(HEX.fullmatch(str(row["sha256"])) and type(row["size"]) is int and row["size"] >= 0,
                    "inventory file pin invalid")
        if row["type"] == "link":
            require(isinstance(row["target"], str) and row["target"], "inventory link target invalid")
    for root in roots:
        require(entries.get(root, {}).get("type") == "dir", "inventory root entry missing")
    return manifest


# Minimal ELF64 little-endian dynamic section reader.

def parse_elf(path):
    """Return None for non-ELF files, otherwise {'interp','needed','rpath','runpath'}."""
    with open(path, "rb") as handle:
        head = handle.read(64)
        if head[:4] != b"\x7fELF":
            return None
        require(len(head) == 64 and head[4] == 2 and head[5] == 1, "unsupported ELF class or endianness")
        phoff, = struct.unpack_from("<Q", head, 0x20)
        phentsize, phnum = struct.unpack_from("<HH", head, 0x36)
        require(phentsize == 56 and 0 < phnum <= 256, "unsupported ELF program header table")
        handle.seek(phoff)
        table = handle.read(phentsize * phnum)
        require(len(table) == phentsize * phnum, "truncated ELF program headers")
        loads, dynamic, interp = [], None, None
        for index in range(phnum):
            kind, _flags, offset, vaddr, _paddr, filesz, _memsz, _align = struct.unpack_from("<IIQQQQQQ", table, index * 56)
            if kind == PT_LOAD:
                loads.append((vaddr, offset, filesz))
            elif kind == PT_DYNAMIC:
                dynamic = (offset, filesz)
            elif kind == PT_INTERP:
                handle.seek(offset)
                raw = handle.read(min(filesz, 512))
                interp = raw.split(b"\0", 1)[0].decode("ascii")
        result = {"interp": interp, "needed": [], "rpath": [], "runpath": []}
        if dynamic is None:
            return result
        require(0 < dynamic[1] <= 16 * MAX_DYNAMIC, "ELF dynamic section size invalid")
        handle.seek(dynamic[0])
        raw = handle.read(dynamic[1])
        require(len(raw) == dynamic[1], "truncated ELF dynamic section")
        tags, strtab = [], None
        for offset in range(0, len(raw) - 15, 16):
            tag, value = struct.unpack_from("<qQ", raw, offset)
            if tag == DT_NULL:
                break
            if tag == DT_STRTAB:
                strtab = value
            if tag in (DT_NEEDED, DT_RPATH, DT_RUNPATH):
                tags.append((tag, value))
        if not tags:
            return result
        require(strtab is not None, "ELF string table missing")
        base = next((off + (strtab - va) for va, off, size in loads if va <= strtab < va + size), None)
        require(base is not None, "ELF string table unmapped")

        def string(index):
            handle.seek(base + index)
            chunk = handle.read(1024)
            require(b"\0" in chunk, "ELF string unterminated")
            return chunk.split(b"\0", 1)[0].decode("utf-8")
        for tag, value in tags:
            text = string(value)
            if tag == DT_NEEDED:
                result["needed"].append(text)
            else:
                result["rpath" if tag == DT_RPATH else "runpath"] = [p for p in text.split(":") if p]
        return result


def _search_dirs(info, origin, system_dirs):
    def expand(raw):
        value = raw.replace("${ORIGIN}", origin).replace("$ORIGIN", origin)
        require("$" not in value, "unsupported dynamic string token")
        return os.path.normpath(value)
    dirs = [] if info["runpath"] else [expand(p) for p in info["rpath"]]
    dirs += [expand(p) for p in info["runpath"]]
    return dirs + list(system_dirs)


def _within(path, roots):
    return any(path == r or path.startswith(r + "/") for r in roots)


def _resolve(entries, roots, system_dirs, pins, collect, cache, file, info):
    origin = os.path.dirname(file)
    requests = [(name, None) for name in info["needed"]]
    if info["interp"]:
        requests.append((info["interp"], None))
    for name, _ in requests:
        absolute = name.startswith("/")
        candidates = [name] if absolute else [os.path.join(d, name) for d in _search_dirs(info, origin, system_dirs)]
        found = next((c for c in candidates if os.path.lexists(c)), None)
        require(found is not None, "unresolved shared library dependency")
        if _within(os.path.normpath(found), roots):
            require(entries.get(os.path.normpath(found), {}).get("type") in ("file", "link")
                    and _within(os.path.realpath(found), roots), "dependency escapes verified trees")
            continue
        require(os.path.dirname(found) in system_dirs or absolute, "dependency outside trusted directories")
        real = os.path.realpath(found)
        require(not _within(real, roots) and os.path.isfile(real), "dependency target invalid")
        key = os.path.basename(name)
        if real not in cache:
            cache[real] = file_sha256(real)
        if collect:
            pins[key] = cache[real]
        else:
            require(pins.get(key) == cache[real], "system library not pinned or differs")


def _walk(root, deadline):
    stack = [root]
    while stack:
        current = stack.pop()
        with os.scandir(current) as it:
            children = sorted(it, key=lambda e: e.name)
        for child in children:
            if deadline is not None:
                require(time.monotonic() < deadline, "runtime inventory deadline expired")
            yield child.path, os.lstat(child.path)
            if child.is_dir(follow_symlinks=False):
                stack.append(child.path)


def _scan(roots, deadline):
    actual = {}
    for root in roots:
        info = os.lstat(root)
        require(stat.S_ISDIR(info.st_mode), "inventory root is not a real directory")
        actual[root] = info
        for path, lst in _walk(root, deadline):
            actual[path] = lst
    return actual


def _row(path, lst, roots, deadline=None):
    mode = lst.st_mode
    if stat.S_ISLNK(mode):
        return {"type": "link", "uid": lst.st_uid, "gid": lst.st_gid, "target": os.readlink(path)}
    row = {"type": "dir" if stat.S_ISDIR(mode) else "file", "uid": lst.st_uid, "gid": lst.st_gid,
           "mode": format(stat.S_IMODE(mode), "04o")}
    require(stat.S_ISDIR(mode) or stat.S_ISREG(mode), "special file in runtime tree")
    if stat.S_ISREG(mode):
        row |= {"sha256": file_sha256(path), "size": lst.st_size}
    return row


def build(roots, *, system_dirs=SYSTEM_LIB_DIRS, prefix=REQUIRED_PREFIX):
    """Owner-side generator. Review the output before pinning its SHA-256."""
    roots = sorted(set(roots))
    entries = {path: _row(path, lst, roots) for path, lst in _scan(roots, None).items()}
    pins, cache = {}, {}
    for path, row in entries.items():
        if row["type"] == "file":
            info = parse_elf(path)
            if info is not None:
                _resolve(entries, roots, tuple(system_dirs), pins, True, cache, path, info)
    manifest = {"version": 1, "roots": roots, "entries": entries, "system_libs": pins}
    check_schema(manifest, prefix=prefix)
    return manifest


def verify(manifest, *, system_dirs=SYSTEM_LIB_DIRS, owner=OWNER, prefix=REQUIRED_PREFIX,
           link_extra=LINK_EXTRA, deadline=None, ancestors=True, preload=Path("/etc/ld.so.preload")):
    """Raise InventoryRefused on any deviation. Executes nothing from the runtime trees."""
    check_schema(manifest, prefix=prefix)
    roots, entries, system_dirs = manifest["roots"], manifest["entries"], tuple(system_dirs)
    if ancestors:
        for root in roots:
            for parent in Path(root).parents:
                info = parent.lstat()
                require(info.st_uid == owner and not info.st_mode & 0o022 and not stat.S_ISLNK(info.st_mode),
                        "runtime ancestor directory is unsafe")
    require(not preload.exists() or preload.stat().st_size == 0, "ld.so.preload present")
    actual = _scan(roots, deadline)
    require(set(actual) == set(entries), "runtime tree has missing or extra entries")
    for path, lst in actual.items():
        want = entries[path]
        row = _row(path, lst, roots, deadline)
        require(row == want, "runtime entry differs from inventory")
        require(row["uid"] == owner, "runtime entry has unexpected owner")
        if row["type"] != "link":
            require(not lst.st_mode & 0o022 and not lst.st_mode & (stat.S_ISUID | stat.S_ISGID),
                    "runtime entry is writable or setuid/setgid")
        else:
            target = os.path.normpath(os.path.join(os.path.dirname(path), row["target"]))
            real = os.path.realpath(path)
            require(_within(target, roots) or _within(target, link_extra) or _within(real, roots + list(link_extra)),
                    "runtime link escapes its tree")
            require(_within(real, list(roots) + list(link_extra)), "runtime link resolves outside its tree")
            if _within(real, roots):
                require(real in entries, "runtime link target unverified")
    cache = {}
    for path, row in entries.items():
        if row["type"] == "file":
            if deadline is not None:
                require(time.monotonic() < deadline, "runtime inventory deadline expired")
            info = parse_elf(path)
            if info is not None:
                _resolve(entries, roots, system_dirs, manifest["system_libs"], False, cache, path, info)
    return {"roots": roots, "entries": len(entries), "system_libs": len(manifest["system_libs"])}
