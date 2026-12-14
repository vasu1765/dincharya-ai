"""Host driver for the telegram-e2e live run. Executed ONLY as a file of the verified commit export:

    python3 -I -B <ROOT>/source/tools/uat/isolated/telegram/host.py --root <ROOT> --candidate ... (bindings)

`-I` drops PYTHONPATH, user site and the working directory from the import path; this file then puts exactly its own
export root first. The manifest bytes are read ONCE and both the manifest and the plan template are built from those
bytes and that export, so the approval digest binds the code that later reads credentials. Exit codes: 0 complete,
1 incomplete, 2 usage, 64 refused, 65 blocked (prerequisite fence, before any grant or credential use).
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import sys

SOURCE = Path(__file__).resolve().parents[4]


def git_tree_id(path):
    """Git tree object id of a directory of regular files (names, 100644/100755 modes and contents), computed here
    without git. Symlinks, special files and empty directories are refused: an export has none."""
    entries = []
    for name in os.listdir(path):
        full = os.path.join(path, name)
        info = os.lstat(full)
        if stat.S_ISDIR(info.st_mode):
            mode, oid, key = b"40000", git_tree_id(full), name + "/"
        elif stat.S_ISREG(info.st_mode):
            data = Path(full).read_bytes()
            mode = b"100755" if info.st_mode & 0o111 else b"100644"
            oid, key = hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest(), name
        else:
            raise ValueError("export holds a non-regular entry")
        entries.append((key.encode("utf-8"), mode, name.encode("utf-8"), oid))
    if not entries:
        raise ValueError("export holds an empty directory")
    body = b"".join(mode + b" " + name + b"\0" + bytes.fromhex(oid) for _, mode, name, oid in sorted(entries))
    return hashlib.sha1(b"tree %d\0" % len(body) + body).hexdigest()


def export_fingerprint(path):
    """Digest of every entry's identity and metadata (relative name, device, inode, mode, size, mtime). Taken after the
    tree is authenticated and made read-only; a later difference means the export was replaced or rewritten."""
    entries = []
    for base, dirs, files in os.walk(path, followlinks=False):
        dirs.sort()
        for name in sorted(dirs + files):
            full = os.path.join(base, name)
            info = os.lstat(full)
            entries.append((os.path.relpath(full, path), info.st_dev, info.st_ino, info.st_mode, info.st_size,
                            info.st_mtime_ns))
    return hashlib.sha256(json.dumps(entries).encode("utf-8")).hexdigest()


def _freeze(path):
    """Owner write bits are removed from the authenticated export (no kernel immutability without root: residual)."""
    for base, dirs, files in os.walk(path, topdown=False):
        for name in files:
            full = os.path.join(base, name)
            os.chmod(full, os.lstat(full).st_mode & 0o555)
        os.chmod(base, 0o500)


FINGERPRINT = None


def source_guard():
    from tools.uat.isolated import target as tgt
    if FINGERPRINT is None or export_fingerprint(SOURCE) != FINGERPRINT:
        raise tgt.TargetRefused("the exported candidate tree changed after it was authenticated")


def _confine(root, tree):
    global FINGERPRINT
    expected = (Path(root) / "source").resolve()
    if SOURCE != expected or not sys.flags.isolated or (SOURCE / ".git").exists():
        print("refused: host driver must run with -I from <root>/source (the verified export)", file=sys.stderr)
        sys.exit(64)
    try:
        authentic = git_tree_id(SOURCE) == tree
    except (OSError, ValueError):
        authentic = False
    if not authentic:
        print("refused: the export is not the approved candidate tree (authentication failed)", file=sys.stderr)
        sys.exit(64)
    _freeze(SOURCE)
    FINGERPRINT = export_fingerprint(SOURCE)
    sys.path[:] = [str(SOURCE)] + [p for p in sys.path if p and not p.startswith(str(SOURCE))]


def main(argv=None):
    p = argparse.ArgumentParser(prog="host.py")
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--candidate", required=True)
    p.add_argument("--run", required=True)
    p.add_argument("--bot-id", type=int, required=True)
    p.add_argument("--test-user-id", type=int, required=True)
    p.add_argument("--window-start", type=int, required=True)
    p.add_argument("--window-end", type=int, required=True)
    p.add_argument("--bot-api-ipv4", required=True)
    p.add_argument("--drain-start", action="store_true")
    p.add_argument("--tree", required=True, help="git tree id of the candidate; bound into the approval digest")
    a = p.parse_args(argv)
    _confine(a.root, a.tree)
    from tools.uat.isolated import environment
    from tools.uat.isolated import target as tgt
    from tools.uat.isolated.telegram import e2e, live

    values = {"candidate": a.candidate, "bot_id": a.bot_id, "user_id": a.test_user_id, "window_start": a.window_start,
              "window_end": a.window_end, "run": a.run, "bot_api_ipv4": a.bot_api_ipv4, "drain_start": a.drain_start, "tree": a.tree}
    try:
        raw = (SOURCE / e2e.MANIFEST).read_bytes()      # the one read of the manifest bytes
        plan, manifest = e2e.build_plan(SOURCE, raw)
        tgt.check_environment(os.environ)
        code, summary = live.run_live(plan, manifest, values, os.environ, home=Path.home(), repo=SOURCE, root=a.root,
                                      runner=environment.SubprocessRunner(), source_guard=source_guard)
    except e2e.Blocked as exc:
        print(f"blocked: {exc}", file=sys.stderr)
        return environment.EXIT_BLOCKED
    except tgt.TargetRefused as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return environment.EXIT_REFUSED
    print(json.dumps(summary, indent=1, default=str))
    return code


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(main())
