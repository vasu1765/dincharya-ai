"""One process-identification classifier for host and guest checks (TC03-A2, T-08a/T-08c).

Reviewed launchers are `#!/usr/bin/python3 -I` scripts, so a running launcher exposes the INTERPRETER as `argv[0]` and the
script path as the first non-option argument. Code that compares `argv[0]` with a script path therefore misidentifies
every real process: it never finds a connector or supervisor that is still running (a false "gone") and it rejects the
reviewed members of a role cgroup (a false "unexpected process").

* `program(argv)`        : the effective program path (strict identity): `argv[0]`, or, when `argv[0]` is a Python
                           interpreter, the first non-option argument.
* `is_program(argv, p)`  : strict identity, used where an unexpected process must be refused.
* `kind(argv, ...)`      : conservative presence classification (the path anywhere in the first four elements), used where
                           a process that may still hold a run must be COUNTED.
* `scan(proc_root, marker)`: every `/proc/<pid>/cmdline` carrying `marker`, classified; an entry that cannot be read for any
                           reason other than having exited makes the scan `unverified` (never silently omitted).
"""
import os
import re

_INTERPRETER = re.compile(r"/(?:usr/)?bin/python3(?:\.[0-9]+)?\Z")
QEMU_SUFFIX = "/qemu-system-x86_64"


def _read(path):
    with open(path, "rb") as stream:
        return stream.read()


def split(raw):
    return [part.decode("utf-8", "replace") for part in raw.split(b"\0")[:-1]]


def program(argv):
    """The effective program path of an argv list ("" when there is none)."""
    if not argv:
        return ""
    if _INTERPRETER.match(argv[0]):
        for item in argv[1:]:
            if not item.startswith("-"):
                return item
        return ""
    return argv[0]


def is_program(argv, path):
    return bool(path) and program(argv) == path


def kind(argv, *, connector, launcher):
    """`connector`, `supervisor`, `qemu` or `other`; the script path may be any of the first four elements."""
    names = argv[:4]
    if connector in names:
        return "connector"
    if launcher in names:
        return "supervisor"
    if argv[:1] and argv[0].endswith(QEMU_SUFFIX):
        return "qemu"
    return "other"


def scan(proc_root, marker, *, connector, launcher, listdir=os.listdir, read=None):
    """`({kind: [pid]}, unverified)` for every process whose command line contains `marker` (bytes or str)."""
    marker = marker.encode() if isinstance(marker, str) else marker
    read = read or _read
    classes = {"qemu": [], "connector": [], "supervisor": [], "other": []}
    try:
        entries = [name for name in listdir(proc_root) if name.isdecimal()]
    except OSError:
        return classes, True
    unverified = False
    for entry in entries:
        try:
            raw = read(f"{proc_root}/{entry}/cmdline")
        except FileNotFoundError:
            continue
        except OSError:
            unverified = True
            continue
        if marker in raw:
            classes[kind(split(raw), connector=connector, launcher=launcher)].append(int(entry))
    return classes, unverified


def cgroup_members(base):
    """`(sorted pids, unverified)` of every `cgroup.procs` below `base`. A subtree or file that cannot be read for any reason
    other than not existing makes the answer `unverified` (never silently an empty or partial membership)."""
    errors, pids, unverified = [], [], False
    for path, _, files in os.walk(base, onerror=errors.append):
        if "cgroup.procs" in files:
            try:
                with open(f"{path}/cgroup.procs", "rb") as stream:
                    pids += [int(item) for item in stream.read(1 << 20).split()]
            except FileNotFoundError:
                continue
            except (OSError, ValueError):
                unverified = True
    unverified = unverified or any(not isinstance(error, FileNotFoundError) for error in errors)
    return sorted(pids), unverified
