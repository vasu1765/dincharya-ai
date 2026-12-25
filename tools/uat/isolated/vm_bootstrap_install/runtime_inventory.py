"""Owner-supplied runtime inventory (schema version 2) for the prepared Python and PostgreSQL trees.

Verification never executes a runtime binary. It checks, by lstat and SHA-256 only:
the complete file set of each pinned root (no missing or extra entries), exact mode, ownership,
inode and link count, no group/world-writable or setuid/setgid entry, symbolic links confined to
the verified roots (or /usr, with out-of-root link targets pinned by hash), and ELF dynamic
dependencies (PT_INTERP, DT_NEEDED, DT_RPATH, DT_RUNPATH with $ORIGIN) resolved in glibc order:
RPATH, RUNPATH, the pinned /etc/ld.so.cache, then the default directories. The DT_NEEDED closure
is followed through every pinned system library.

Version 2 adds: (1) the dynamic linker configuration (/etc/ld.so.cache, ld.so.conf and
ld.so.conf.d/*) pinned by hash, and /etc/ld.so.preload required absent; (2) a `loadable` list of
every ELF or .so object under the roots (Python extension modules, libpq, PostgreSQL pkglibdir and
extension modules) that must match exactly, plus pinned external dlopen scopes (NSS modules,
gconv, nsswitch.conf); (3) per-file (st_dev, st_ino, st_nlink), refusing any hard link whose
links are not all inside the inventoried roots; (4) refusal of LD_* and related loader
environment in the verifying process and the service manager. Version 1 manifests are refused.
Residual that cannot be enumerated statically is listed in docs/engineering/VM-INTEGRITY-01.md.
Standard library only.
"""
import fnmatch
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import struct
import time

VERSION = 2
HEX = re.compile(r"[0-9a-f]{64}")
MODE = re.compile(r"[0-7]{4}")
SYSTEM_LIB_DIRS = ("/lib/x86_64-linux-gnu", "/usr/lib/x86_64-linux-gnu", "/lib64", "/usr/lib64", "/lib", "/usr/lib")
LINK_EXTRA = ("/usr",)
REQUIRED_PREFIX = "/opt"
OWNER = 0
ETC = Path("/etc")
PROC_INIT_ENVIRON = Path("/proc/1/environ")
SO_NAME = re.compile(r"\.so(\.[0-9A-Za-z_-]+)*$")
ENV_EXACT = frozenset(("GCONV_PATH", "LOCPATH", "NLSPATH", "HOSTALIASES", "RESOLV_HOST_CONF", "PYTHONPATH",
                       "PYTHONHOME", "PYTHONSTARTUP", "PYTHONUSERBASE", "PYTHONPLATLIBDIR", "PYTHONEXECUTABLE"))
LINKER_REQUIRED = ("ld.so.cache", "ld.so.conf")
CACHE_OLD, CACHE_NEW = b"ld.so-1.7.0", b"glibc-ld.so.cache1.1"
ET_REL = 1
PT_LOAD, PT_DYNAMIC, PT_INTERP = 1, 2, 3
DT_NULL, DT_NEEDED, DT_STRTAB, DT_RPATH, DT_RUNPATH = 0, 1, 5, 15, 29
MAX_DYNAMIC = 4096
FILE_FIELDS = {"sha256", "size", "dev", "ino", "nlink"}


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


def _pin_row_ok(row, keys):
    return (isinstance(row, dict) and set(row) == keys and type(row["uid"]) is int and type(row["gid"]) is int
            and type(row["mode"]) is str and MODE.fullmatch(row["mode"])
            and type(row["sha256"]) is str and HEX.fullmatch(row["sha256"])
            and type(row["size"]) is int and row["size"] >= 0 and type(row["nlink"]) is int and row["nlink"] >= 1)


def check_schema(manifest, *, prefix=REQUIRED_PREFIX):
    require(isinstance(manifest, dict) and manifest.get("version") == VERSION
            and set(manifest) == {"version", "roots", "entries", "system_libs", "linker", "loadable", "external"},
            "inventory schema differs")
    roots, entries, libs = manifest["roots"], manifest["entries"], manifest["system_libs"]
    require(isinstance(roots, list) and roots == sorted(set(roots)) and len(roots) >= 3
            and all(isinstance(r, str) and r.startswith(prefix + "/") and os.path.normpath(r) == r for r in roots),
            "inventory roots invalid")
    require(not any(a != b and (b + "/").startswith(a + "/") for a in roots for b in roots),
            "inventory roots overlap")
    require(isinstance(entries, dict) and entries and isinstance(libs, dict)
            and all(isinstance(k, str) and "/" not in k and type(v) is str and HEX.fullmatch(v) for k, v in libs.items()),
            "inventory entries invalid")
    for name, row in entries.items():
        require(isinstance(name, str) and os.path.normpath(name) == name and
                any(name == r or name.startswith(r + "/") for r in roots) and
                isinstance(row, dict) and row.get("type") in ("dir", "file", "link")
                and not any(ord(c) < 32 for c in name), "inventory entry invalid")
        base = {"type", "uid", "gid"} | ({"mode"} if row["type"] != "link" else set())
        extra = {"dir": set(), "file": FILE_FIELDS, "link": {"target"}}[row["type"]]
        require(set(row) == base | extra and type(row["uid"]) is int and type(row["gid"]) is int
                and (row["type"] == "link" or (type(row["mode"]) is str and MODE.fullmatch(row["mode"]))),
                "inventory entry fields invalid")
        if row["type"] == "file":
            require(type(row["sha256"]) is str and HEX.fullmatch(row["sha256"]) and type(row["size"]) is int and row["size"] >= 0
                    and all(type(row[k]) is int and row[k] >= 0 for k in ("dev", "ino"))
                    and type(row["nlink"]) is int and row["nlink"] >= 1, "inventory file pin invalid")
        if row["type"] == "link":
            require(isinstance(row["target"], str) and row["target"], "inventory link target invalid")
    for root in roots:
        require(entries.get(root, {}).get("type") == "dir", "inventory root entry missing")
    linker = manifest["linker"]
    require(isinstance(linker, dict) and set(linker) == {"files"} and isinstance(linker["files"], dict)
            and set(LINKER_REQUIRED) <= set(linker["files"])
            and all(k in LINKER_REQUIRED or (k.startswith("ld.so.conf.d/") and "/" not in k[13:] and len(k) > 13)
                    for k in linker["files"])
            and all(_pin_row_ok(r, {"type", "uid", "gid", "mode", "sha256", "size", "nlink"})
                    and r["type"] == "file" for r in linker["files"].values()), "inventory linker pins invalid")
    loadable = manifest["loadable"]
    require(isinstance(loadable, list) and loadable == sorted(set(loadable))
            and all(isinstance(p, str) and p in entries for p in loadable), "inventory loadable list invalid")
    external = manifest["external"]
    require(isinstance(external, dict) and set(external) == {"files", "scopes"}
            and isinstance(external["files"], dict) and isinstance(external["scopes"], list)
            and all(isinstance(k, str) and k.startswith("/") and os.path.normpath(k) == k and type(v) is str
                    and HEX.fullmatch(v)
                    for k, v in external["files"].items())
            and all(isinstance(s, list) and len(s) == 3 and isinstance(s[0], str) and s[0].startswith("/")
                    and isinstance(s[1], str) and type(s[2]) is bool for s in external["scopes"]),
            "inventory external pins invalid")
    return manifest


PG_BIN = "/opt/pg17/bin"
PG_TOOLS = ("initdb", "pg_ctl", "pg_controldata", "psql", "createdb", "postgres")


def check_coverage(manifest, python, *, pg_bin=PG_BIN, tools=PG_TOOLS):
    """Every runtime binary the guest will execute must resolve to a regular file inside the pinned inventory.
    The inventory is verified over its own roots only, so an interpreter or PostgreSQL tool that resolves
    elsewhere (or whose roots are not those of the pinned set) would otherwise run without any pin."""
    entries = manifest["entries"]
    for name, path in [("interpreter", str(python))] + [(t, os.path.join(pg_bin, t)) for t in tools]:
        real = os.path.realpath(path)
        row = entries.get(real)
        require(row is not None and row["type"] == "file" and _within(real, manifest["roots"])
                and os.path.isfile(real)
                and int(row["mode"], 8) & 0o111, f"{name} is not covered by the pinned runtime inventory")


def check_environment(env, *, init_environ=PROC_INIT_ENVIRON):
    """Refuse loader-altering environment in this process and in the service manager."""
    def bad(key):
        return key.startswith("LD_") or key in ENV_EXACT
    require(not any(bad(k) for k in env), "loader or interpreter environment variable present")
    try:
        raw = Path(init_environ).read_bytes()
    except FileNotFoundError:
        return
    except OSError as exc:
        raise InventoryRefused("service manager environment unreadable") from exc
    names = [item.split(b"=", 1)[0].decode("utf-8", "replace") for item in raw.split(b"\0") if item]
    require(not any(bad(k) for k in names), "service manager has loader environment")


def check_unit_text(text):
    """Journey and ready units must not set any environment (reviewed text has none)."""
    for line in text.splitlines():
        key = line.split("=", 1)[0].strip()
        require(key not in ("Environment", "EnvironmentFile", "PassEnvironment", "UnsetEnvironment")
                and "LD_" not in line, "unit sets environment")


def parse_ld_cache(data):
    """Parse a glibc ld.so.cache (new format, optionally behind the legacy header) to name -> [paths]."""
    require(isinstance(data, (bytes, bytearray)) and len(data) >= 20, "ld.so.cache truncated")
    pos = 0
    if data.startswith(CACHE_OLD):
        require(len(data) >= 16, "ld.so.cache truncated")
        count, = struct.unpack_from("<I", data, 12)
        pos = (16 + 12 * count + 7) & ~7
    require(data[pos:pos + 20] == CACHE_NEW and len(data) >= pos + 48, "unsupported ld.so.cache format")
    count, strings = struct.unpack_from("<II", data, pos + 20)
    require(count <= 1_000_000 and pos + 48 + 24 * count <= len(data), "ld.so.cache entries truncated")

    def string(offset):
        start = pos + offset
        require(0 <= start < len(data), "ld.so.cache string out of range")
        end = data.find(b"\0", start)
        require(end != -1, "ld.so.cache string unterminated")
        return bytes(data[start:end]).decode("utf-8")
    result = {}
    for index in range(count):
        _flags, key, value = struct.unpack_from("<iII", data, pos + 48 + 24 * index)
        result.setdefault(string(key), []).append(string(value))
    return result


# Minimal ELF64 little-endian dynamic section reader.

def parse_elf(path):
    """Return None for non-ELF files and relocatable objects, otherwise {'interp','needed','rpath','runpath'}."""
    try:
        return _parse_elf(path)
    except InventoryRefused as exc:
        raise InventoryRefused(f"{exc}: {path}") from None


def _parse_elf(path):
    with open(path, "rb") as handle:
        head = handle.read(64)
        if head[:4] != b"\x7fELF":
            return None
        require(len(head) == 64 and head[4] == 2 and head[5] == 1, "unsupported ELF class or endianness")
        e_type, = struct.unpack_from("<H", head, 0x10)
        phoff, = struct.unpack_from("<Q", head, 0x20)
        phentsize, phnum = struct.unpack_from("<HH", head, 0x36)
        if e_type == ET_REL and phnum == 0:
            # A relocatable object (e.g. CPython's config-3.12-*/python.o) is never mapped by the loader: inventoried
            # and hashed as data, with no program headers and no dependencies.
            return None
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


def _within(path, roots):
    return any(path == r or path.startswith(r + "/") for r in roots)


def _search_dirs(info, origin):
    def expand(raw):
        value = raw.replace("${ORIGIN}", origin).replace("$ORIGIN", origin)
        require("$" not in value, "unsupported dynamic string token")
        return _reachable_dir(value)
    dirs = [] if info["runpath"] else [expand(p) for p in info["rpath"]]
    return [d for d in dirs + [expand(p) for p in info["runpath"]] if d is not None]


def _reachable_dir(path):
    """The directory the kernel reaches for `path` (each symlink resolved before a following ".."), or None when any
    component is missing or not traversable: the loader then skips it, so the inventory must too."""
    if not os.path.isdir(path):      # the kernel's own traversal of the raw path (refuses missing/.., file/..)
        return None
    try:
        real = os.path.realpath(path, strict=True)
    except OSError:
        return None
    return real if os.path.isdir(real) else None


class _Unresolved(InventoryRefused):
    """A dependency that no search path reaches (deferrable only outside any loading chain)."""


def _lookup(name, origin, info, system_dirs, cache_map, inherited=()):
    """glibc order: RPATH, then (without RUNPATH) the RPATHs inherited from the loading chain, RUNPATH, ld.so.cache,
    default directories. An object with RUNPATH searches only its RUNPATH among these paths."""
    if name.startswith("/"):
        directory = _reachable_dir(os.path.dirname(name))
        if directory is None:
            return None
        name = os.path.join(directory, os.path.basename(name))
        return name if os.path.lexists(name) else None
    dirs = _search_dirs(info, origin) + ([] if info["runpath"] else list(inherited))
    for directory in dirs:
        if os.path.lexists(os.path.join(directory, name)):
            return os.path.join(directory, name)
    for candidate in cache_map.get(name, ()):
        if os.path.lexists(candidate):
            return candidate
    for directory in system_dirs:
        if os.path.lexists(os.path.join(directory, name)):
            return os.path.join(directory, name)
    return None


MAX_CLOSURE_VISITS = 200_000


def _closure(entries, roots, system_dirs, cache_map, infos, pins, collect):
    """Resolve DT_NEEDED/PT_INTERP of every in-root ELF and, transitively, of its dependencies, as glibc does: each
    dependency is searched with its requester's paths plus the DT_RPATHs inherited from the chain that loaded it, and
    $ORIGIN is the directory of the path the loader opened (an alias, not its target).

    A library that resolves only through an inherited DT_RPATH (an auditwheel ".libs" member, e.g. psycopg-binary's
    libssl needing its bundled libcrypto through libpq's $ORIGIN) cannot be loaded on its own. Only that refusal, and
    only for the standalone analysis, is deferred: the library is accepted only if another inventoried object loads it
    and every dependency resolves in every such chain. Any refusal inside a chain and every integrity refusal is final."""
    hashes, parsed = {}, {}
    deferred, chained = {}, set()
    # (opened path, identity (real file), info, inherited RPATH dirs, standalone)
    stack = [(path, os.path.realpath(path), info, (), True) for path, info in sorted(infos.items()) if info is not None]
    visited = set()
    while stack:
        opened, identity, info, inherited, top = stack.pop()
        if (opened, inherited, top) in visited:
            continue
        visited.add((opened, inherited, top))
        require(len(visited) <= MAX_CLOSURE_VISITS, "shared library dependency graph too large")
        origin = os.path.dirname(opened)
        own = [] if info["runpath"] else _search_dirs(info, origin)
        # Duplicates add nothing to the search order; dropping them keeps every chain (and RPATH cycles) finite.
        passed = tuple(dict.fromkeys(own + list(inherited)))
        requests = list(info["needed"]) + ([info["interp"]] if info["interp"] else [])
        try:
            for name in requests:
                found = _lookup(name, origin, info, system_dirs, cache_map, inherited)
                if found is None:
                    raise _Unresolved(f"unresolved shared library dependency: {name} (needed by {opened})")
                found = os.path.normpath(found)
                real = os.path.realpath(found)
                if _within(found, roots):
                    require(entries.get(found, {}).get("type") in ("file", "link") and _within(real, roots),
                            "dependency escapes verified trees")
                    if infos.get(real) is not None and name != info["interp"]:
                        stack.append((found, real, infos[real], passed, False))
                    continue
                require(os.path.dirname(found) in system_dirs and _within(real, system_dirs),
                        f"dependency outside trusted directories: {found}")
                require(not _within(real, roots) and os.path.isfile(real), "dependency target invalid")
                if real not in hashes:
                    if not collect:
                        require(os.stat(real).st_nlink == 1, "system library has additional hard links")
                    parsed[real] = parse_elf(real)
                    hashes[real] = file_sha256(real)
                key = os.path.basename(name)
                if collect:
                    require(pins.setdefault(key, hashes[real]) == hashes[real], "conflicting system library names")
                else:
                    require(pins.get(key) == hashes[real], "system library not pinned or differs")
                if parsed[real] is not None:
                    stack.append((found, real, parsed[real], passed, False))
        except _Unresolved as exc:
            if top:
                deferred.setdefault(identity, exc)
                continue
            raise
        if not top and _within(opened, roots):
            chained.add(identity)
    for identity in sorted(deferred):
        if identity not in chained:
            raise deferred[identity]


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


def _row(path, lst):
    mode = lst.st_mode
    if stat.S_ISLNK(mode):
        return {"type": "link", "uid": lst.st_uid, "gid": lst.st_gid, "target": os.readlink(path)}
    row = {"type": "dir" if stat.S_ISDIR(mode) else "file", "uid": lst.st_uid, "gid": lst.st_gid,
           "mode": format(stat.S_IMODE(mode), "04o")}
    require(stat.S_ISDIR(mode) or stat.S_ISREG(mode), f"special file in runtime tree: {path}")
    if stat.S_ISREG(mode):
        row |= {"sha256": file_sha256(path), "size": lst.st_size, "dev": lst.st_dev, "ino": lst.st_ino,
                "nlink": lst.st_nlink}
    return row


def _pinned_row(path, lst):
    """Row for out-of-root files (linker configuration): no inode, so a rewrite with equal bytes is harmless."""
    require(stat.S_ISREG(lst.st_mode), "pinned system file is not a regular file")
    return {"type": "file", "uid": lst.st_uid, "gid": lst.st_gid, "mode": format(stat.S_IMODE(lst.st_mode), "04o"),
            "sha256": file_sha256(path), "size": lst.st_size, "nlink": lst.st_nlink}


def _stable(row):
    return {k: v for k, v in row.items() if k != "dev"}


def _is_loadable(name, row, info):
    return (row["type"] == "file" and info is not None) or (row["type"] in ("file", "link") and bool(SO_NAME.search(name)))


def _infos(entries, deadline=None):
    result = {}
    for path, row in entries.items():
        if row["type"] == "file":
            if deadline is not None:
                require(time.monotonic() < deadline, "runtime inventory deadline expired")
            result[path] = parse_elf(path)
    return result


# Dynamic linker configuration.

def _linker_scan(etc):
    etc = Path(etc)
    found = {}
    for name in LINKER_REQUIRED:
        if os.path.lexists(etc / name):
            found[name] = etc / name
    directory = etc / "ld.so.conf.d"
    if os.path.lexists(directory):
        require(stat.S_ISDIR(directory.lstat().st_mode), "ld.so.conf.d is not a real directory")
        for child in sorted(directory.iterdir()):
            found["ld.so.conf.d/" + child.name] = child
    return found


def _linker_build(etc):
    found = _linker_scan(etc)
    require(set(LINKER_REQUIRED) <= set(found), "linker configuration incomplete")
    return {"files": {name: _pinned_row(path, path.lstat()) for name, path in found.items()}}


def _linker_verify(pinned, etc, owner):
    etc = Path(etc)
    require(not os.path.lexists(etc / "ld.so.preload"), "ld.so.preload present")
    for directory in (etc, etc / "ld.so.conf.d"):
        if os.path.lexists(directory):
            info = directory.lstat()
            require(stat.S_ISDIR(info.st_mode) and info.st_uid == owner and not info.st_mode & 0o022,
                    "linker configuration directory is unsafe")
    found = _linker_scan(etc)
    require(set(found) == set(pinned["files"]), "linker configuration has missing or extra files")
    for name, path in found.items():
        row = _pinned_row(path, path.lstat())
        require(row == pinned["files"][name], "linker configuration differs from inventory")
        require(row["uid"] == owner and not int(row["mode"], 8) & 0o022 and row["nlink"] == 1,
                "linker configuration file is unsafe")
    return parse_ld_cache((etc / "ld.so.cache").read_bytes())


# External dlopen scopes (NSS modules, gconv) and out-of-root link targets.

def _in_scope(path, scope):
    directory, pattern, recursive = scope
    parent = os.path.dirname(path)
    return ((parent == directory) or (recursive and parent.startswith(directory + "/"))) \
        and fnmatch.fnmatchcase(os.path.basename(path), pattern)


def _scope_matches(scope):
    directory, pattern, recursive = scope
    found = set()
    if not os.path.isdir(directory):
        return found
    for current, dirs, names in os.walk(directory, followlinks=False):
        dirs[:] = sorted(dirs) if recursive else []
        for name in names:
            if fnmatch.fnmatchcase(name, pattern):
                found.add(os.path.join(current, name))
    return found


def _external_build(system_dirs, etc, link_targets):
    scopes = []
    for directory in system_dirs:
        scopes += [[directory, "libnss_*.so*", False], [directory + "/gconv", "*", True]]
    files = {}
    for scope in scopes:
        for path in _scope_matches(scope):
            files[path] = file_sha256(path)
    nsswitch = str(Path(etc) / "nsswitch.conf")
    if os.path.isfile(nsswitch):
        files[nsswitch] = file_sha256(nsswitch)
    for target in link_targets:
        files[target] = file_sha256(target)
    return {"files": dict(sorted(files.items())), "scopes": sorted(scopes)}


def _external_verify(external, owner):
    for path, pin in external["files"].items():
        real = os.path.realpath(path)
        try:
            info = os.stat(real)
        except OSError as exc:
            raise InventoryRefused("pinned system file missing") from exc
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == owner
                and not info.st_mode & 0o022 and file_sha256(real) == pin, "pinned system file differs or is unsafe")
    for scope in external["scopes"]:
        expected = {p for p in external["files"] if _in_scope(p, scope)}
        require(_scope_matches(scope) == expected, "dlopen scope has missing or extra modules")


def build(roots, *, system_dirs=SYSTEM_LIB_DIRS, prefix=REQUIRED_PREFIX, etc=ETC, link_extra=LINK_EXTRA):
    """Owner-side generator. Review the output before pinning its SHA-256."""
    roots, system_dirs = sorted(set(roots)), tuple(system_dirs)
    actual = _scan(roots, None)
    entries = {path: _row(path, lst) for path, lst in actual.items()}
    infos = _infos(entries)
    loadable = sorted(p for p, row in entries.items() if _is_loadable(p, row, infos.get(p)))
    link_targets = sorted({os.path.realpath(p) for p, row in entries.items() if row["type"] == "link"
                           and not _within(os.path.realpath(p), roots) and _within(os.path.realpath(p), link_extra)
                           and os.path.isfile(os.path.realpath(p))})
    linker = _linker_build(etc)
    cache_map = parse_ld_cache((Path(etc) / "ld.so.cache").read_bytes())
    pins = {}
    _closure(entries, roots, system_dirs, cache_map, infos, pins, True)
    manifest = {"version": VERSION, "roots": roots, "entries": entries, "system_libs": dict(sorted(pins.items())),
                "linker": linker, "loadable": loadable,
                "external": _external_build(system_dirs, etc, link_targets)}
    check_schema(manifest, prefix=prefix)
    return manifest


def verify(manifest, *, system_dirs=SYSTEM_LIB_DIRS, owner=OWNER, prefix=REQUIRED_PREFIX,
           link_extra=LINK_EXTRA, deadline=None, ancestors=True, preload=None, etc=ETC, env=None,
           init_environ=PROC_INIT_ENVIRON):
    """Raise InventoryRefused on any deviation. Executes nothing from the runtime trees."""
    check_schema(manifest, prefix=prefix)
    check_environment(os.environ if env is None else env, init_environ=init_environ)
    roots, entries, system_dirs = manifest["roots"], manifest["entries"], tuple(system_dirs)
    if ancestors:
        for root in roots:
            for parent in Path(root).parents:
                info = parent.lstat()
                require(info.st_uid == owner and not info.st_mode & 0o022 and not stat.S_ISLNK(info.st_mode),
                        "runtime ancestor directory is unsafe")
    require(not os.path.lexists(preload if preload is not None else Path(etc) / "ld.so.preload"),
            "ld.so.preload present")
    cache_map = _linker_verify(manifest["linker"], etc, owner)
    actual = _scan(roots, deadline)
    require(set(actual) == set(entries), "runtime tree has missing or extra entries")
    groups = {}
    external_files = manifest["external"]["files"]
    for path, lst in actual.items():
        want = entries[path]
        row = _row(path, lst)
        require(_stable(row) == _stable(want) and row.get("ino") == want.get("ino"),
                "runtime entry differs from inventory")
        require(row["uid"] == owner, "runtime entry has unexpected owner")
        if row["type"] == "file":
            groups.setdefault((lst.st_dev, lst.st_ino), []).append(path)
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
            else:
                require(real in external_files, "runtime link target outside the roots is not pinned")
    for path, lst in actual.items():
        if stat.S_ISREG(lst.st_mode) and lst.st_nlink > 1:
            require(len(groups[(lst.st_dev, lst.st_ino)]) == lst.st_nlink,
                    "hard link to an inventoried file exists outside the inventoried roots")
    _external_verify(manifest["external"], owner)
    infos = _infos(entries, deadline)
    loadable = sorted(p for p, row in entries.items() if _is_loadable(p, row, infos.get(p)))
    require(loadable == manifest["loadable"], "loadable object set differs from inventory")
    _closure(entries, roots, system_dirs, cache_map, infos, manifest["system_libs"], False)
    return {"roots": roots, "entries": len(entries), "system_libs": len(manifest["system_libs"]),
            "loadable": len(loadable), "external_files": len(external_files)}
