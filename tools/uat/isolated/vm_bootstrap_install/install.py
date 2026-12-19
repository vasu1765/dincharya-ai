#!/usr/bin/env python3
"""Owner-only installer for an independently verified disposable guest build copy."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import stat
import subprocess
import sys

try:  # imported as a package by tests; run as a plain script by the owner
    from . import runtime_inventory
except ImportError:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import runtime_inventory

RUNTIME_SHA = "ca9989dc7db1ac09397a79e58d326ab616c205c89592053aec88761196fe80ab"
ROOT = Path("/opt/dincharya-uat")
MARKER = Path("/etc/dincharya-uat-build-copy.json")
SYSTEMD = Path("/etc/systemd/system")
UNIT_NAMES = ("dincharya-uat-ready.service", "dincharya-uat-journey.service")
MASKS = (
    "ssh.service", "sshd.service", "ssh.socket", "getty@.service",
    "serial-getty@.service", "console-getty.service", "container-getty@.service",
    "systemd-timesyncd.service", "systemd-time-wait-sync.service",
    "systemd-networkd.service", "systemd-networkd.socket", "systemd-networkd-wait-online.service",
    "NetworkManager.service", "NetworkManager-wait-online.service", "networking.service",
    "cloud-init-local.service", "cloud-init.service", "cloud-config.service", "cloud-final.service",
    "qemu-guest-agent.service", "chrony.service", "chronyd.service", "ntp.service", "ntpsec.service",
    "postgresql.service", "postgresql@.service", "swap.target", "sleep.target", "suspend.target",
    "hibernate.target", "hybrid-sleep.target", "systemd-user-sessions.service",
)
ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"}
HEX = re.compile(r"[0-9a-f]{64}")
COPY_ID = re.compile(r"[0-9a-f]{32}")
WHEELS = {
    "psycopg": "3.2.13", "psycopg-binary": "3.2.13", "httpx": "0.28.1",
    "httpcore": "1.0.9", "anyio": "4.16.0", "certifi": "2026.10.23",
    "h11": "0.16.0", "idna": "3.20", "typing_extensions": "4.16.0",
}


class Refused(RuntimeError):
    pass


def require(condition, reason):
    if not condition:
        raise Refused(reason)


def run(argv, timeout=30):
    try:
        output = subprocess.run(argv, env=ENV, cwd="/", stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                text=True, check=True, timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise Refused("guest command failed: " + Path(argv[0]).name) from exc
    return output.strip()


def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def pairs_unique(pairs):
    values = dict(pairs)
    require(len(values) == len(pairs), "duplicate manifest path")
    return values


def checked_manifest(path, expected):
    require(HEX.fullmatch(expected) and path.is_file() and not path.is_symlink()
            and digest(path) == expected, "manifest hash differs")
    data = json.loads(path.read_text(), object_pairs_hook=pairs_unique)
    require(type(data) is dict and data, "manifest must be a nonempty path/hash map")
    for name, pin in data.items():
        require(type(name) is str and name and not name.startswith("/") and
                all(part not in ("", ".", "..") for part in name.split("/")) and
                not any(ord(char) < 32 for char in name) and
                ".git" not in name.split("/") and type(pin) is str and HEX.fullmatch(pin),
                "invalid manifest entry")
    return data


def verify_tree(root, manifest):
    require(root.is_dir() and root.resolve() == root, "source tree must be a real absolute directory")
    actual = set()
    for entry in root.rglob("*"):
        require(not entry.is_symlink(), "source tree contains symbolic link")
        if entry.is_dir():
            continue
        require(entry.is_file() and entry.stat().st_nlink == 1, "source contains nonregular file or alias")
        name = entry.relative_to(root).as_posix()
        require(name in manifest and digest(entry) == manifest[name], "source file differs from manifest")
        actual.add(name)
    require(actual == set(manifest), "source tree incomplete")


def check_marker(copy_id, marker=MARKER, owner=0):
    """Root-owned, mode 0600, regular, non-symlink marker whose exact content binds this build copy id."""
    require(isinstance(copy_id, str) and COPY_ID.fullmatch(copy_id), "build-copy id malformed")
    require(marker.is_file() and not marker.is_symlink()
            and marker.stat().st_uid == owner and stat.S_IMODE(marker.stat().st_mode) == 0o600,
            "owner build-copy marker missing or unsafe")
    value = json.loads(marker.read_text(), object_pairs_hook=pairs_unique)
    require(value == {"copy_id": copy_id, "runtime_sha256": RUNTIME_SHA, "purpose": "disposable-build-copy"},
            "build-copy marker differs")


def check_disposable_guest():
    require(run(["/usr/bin/systemd-detect-virt", "--vm"]) in ("kvm", "qemu"), "disposable VM required")
    require({path.name for path in Path("/sys/class/net").iterdir()} == {"lo"}, "guest has a network device")


def trusted_marker(copy_id, marker=MARKER):
    require(os.geteuid() == 0, "root build-copy invocation required")
    check_marker(copy_id, marker)
    check_disposable_guest()
    require(not ROOT.exists(), "bootstrap already installed or partial installer present")


def _interpreter_checks(interpreter, inventory):
    """Path and ownership checks by stat only; nothing is executed."""
    require(interpreter.is_absolute() and interpreter.is_file()
            and interpreter.parent.parent.is_relative_to("/opt"), "prepared /opt interpreter required")
    resolved = interpreter.resolve()
    require(resolved.is_relative_to("/opt"), "interpreter escapes /opt")
    roots = inventory.get("roots", [])
    require(any(interpreter.is_relative_to(r) for r in roots) and any(resolved.is_relative_to(r) for r in roots),
            "interpreter is outside the pinned runtime inventory")
    for root in (interpreter, resolved):
        for path in (root, *root.parents):
            info = path.stat()
            require(info.st_uid == 0 and not info.st_mode & 0o022, "prepared interpreter ownership is unsafe")


def runtime_probe(interpreter, inventory):
    """Verify the whole pinned runtime inventory BEFORE executing any runtime binary."""
    try:
        runtime_inventory.verify(inventory)
        runtime_inventory.check_coverage(inventory, interpreter)
    except (runtime_inventory.InventoryRefused, OSError) as exc:
        raise Refused("prepared runtime inventory differs") from exc
    _interpreter_checks(interpreter, inventory)
    code = ("import json,sys,importlib.metadata as m; "
            "import psycopg; "
            "print(json.dumps({'python':list(sys.version_info[:3]),"
            "'psycopg_impl':psycopg.pq.__impl__,"
            "'packages':{n:m.version(n) for n in " + repr(tuple(WHEELS)) + "}}))")
    result = json.loads(run([str(interpreter), "-I", "-B", "-c", code]))
    require(result == {"python": [3, 12, 3], "psycopg_impl": "binary", "packages": WHEELS},
            "prepared runtime versions differ")
    root_owned_tree(Path("/opt/pg17"))
    require(run(["/opt/pg17/bin/postgres", "--version"]) == "postgres (PostgreSQL) 17.11",
            "prepared PostgreSQL version differs")
    return result


def root_owned_tree(top, owner=0):
    """The journey trusts PostgreSQL tool output (control file state): no other identity may alter it."""
    require(top.is_dir() and not top.is_symlink() and top.resolve() == top, "prepared PostgreSQL tree missing")
    for path in top.parents:
        info = path.stat()
        require(info.st_uid in (0, owner) and (not info.st_mode & 0o022 or
                                               (info.st_uid == 0 and info.st_mode & stat.S_ISVTX)),
                "prepared PostgreSQL ownership is unsafe")
    info = top.stat()
    require(info.st_uid == owner and not info.st_mode & 0o022, "prepared PostgreSQL ownership is unsafe")
    for entry in top.rglob("*"):
        info = entry.lstat()
        require(info.st_uid == owner and (stat.S_ISLNK(info.st_mode) or not info.st_mode & 0o022)
                and not info.st_mode & (stat.S_ISUID | stat.S_ISGID), "prepared PostgreSQL ownership is unsafe")
        if stat.S_ISLNK(info.st_mode):
            require(entry.resolve().is_relative_to(top) or entry.resolve().is_relative_to("/usr"),
                    "prepared PostgreSQL link escapes its tree")


def remove_guest_ssh(accounts):
    ssh = Path("/etc/ssh")
    if ssh.is_dir():
        for path in ssh.glob("ssh_host_*"):
            require(path.is_file() and not path.is_symlink(), "unexpected guest SSH host key type")
            path.unlink()
    for account in accounts:
        home = Path(account.pw_dir)
        if not home.is_absolute() or home == Path("/"):
            continue
        path = home / ".ssh"
        if path.exists() or path.is_symlink():
            require(home.resolve() == home and path.is_dir() and not path.is_symlink()
                    and path.stat().st_dev == home.stat().st_dev, "unexpected guest SSH directory")
            shutil.rmtree(path)


def harden_guest():
    # Do not silently delete an unidentified database. A prepared base with any
    # unexplained test cluster is refused for attended rollback/disposal.
    for directory in (Path("/var/lib/postgresql"), Path("/var/lib/dincharya-uat")):
        require(not directory.exists() or (directory.is_dir() and not any(directory.iterdir())),
                "unexplained guest PostgreSQL residue")
    for directory in (Path("/var/lib/dincharya-uat"), Path("/mnt/dincharya-uat-input")):
        directory.mkdir(mode=0o755, exist_ok=True)
        require(directory.resolve() == directory and directory.stat().st_uid == 0
                and stat.S_IMODE(directory.stat().st_mode) == 0o755
                and not any(directory.iterdir()), "guest state or input mountpoint is unsafe")
    accounts = pwd.getpwall()
    postgres = [account for account in accounts if account.pw_name == "postgres"]
    if not postgres:
        run(["/usr/sbin/useradd", "--system", "--no-create-home", "--user-group",
             "--home-dir", "/nonexistent", "--shell", "/usr/sbin/nologin", "postgres"])
        accounts = pwd.getpwall()
    postgres = [account for account in accounts if account.pw_name == "postgres"]
    require(len(postgres) == 1 and postgres[0].pw_uid != 0, "dedicated PostgreSQL identity required")
    run(["/usr/bin/systemctl", "mask", *MASKS])
    run(["/usr/sbin/swapoff", "-a"])
    require(len(Path("/proc/swaps").read_text().splitlines()) == 1, "guest swap remains active")
    for account in accounts:
        if (account.pw_uid == 0 or account.pw_uid >= 1000 or account.pw_name == "postgres"
                or account.pw_shell not in ("/usr/sbin/nologin", "/sbin/nologin", "/bin/false", "/usr/bin/false")):
            run(["/usr/sbin/usermod", "--password", "!", "--shell", "/usr/sbin/nologin", account.pw_name])
    remove_guest_ssh(accounts)
    grub = Path("/etc/default/grub.d/99-dincharya-uat.cfg")
    require(grub.parent.is_dir() and not grub.exists(), "guest GRUB configuration unexpected")
    grub.write_text('GRUB_CMDLINE_LINUX_DEFAULT="$GRUB_CMDLINE_LINUX_DEFAULT no-kvmclock"\n')
    run(["/usr/sbin/update-grub"], timeout=60)
    # Disable persistent swap even if there is a generator or fstab entry.
    fstab = Path("/etc/fstab")
    lines = fstab.read_text().splitlines(keepends=True)
    sanitized = []
    for line in lines:
        fields = line.split()
        sanitized.append("# dincharya-uat disabled " + line if fields and not fields[0].startswith("#")
                         and len(fields) >= 3 and fields[2] == "swap" else line)
    fstab.write_text("".join(sanitized))


def install(args):
    trusted_marker(args.copy_id)
    source = checked_manifest(args.source_manifest, args.source_manifest_sha256)
    inputs = checked_manifest(args.input_manifest, args.input_manifest_sha256)
    verify_tree(args.source, source)
    require("tools/uat/isolated/vm_bootstrap.py" in source and
            "tools/uat/isolated/timeshift.py" in inputs, "bootstrap or input source missing")
    require(all(inputs.get(name) == pin for name, pin in source.items()),
            "mounted candidate manifest differs from bootstrap source")
    try:
        inventory = runtime_inventory.load(args.runtime_inventory, args.runtime_inventory_sha256)
    except (runtime_inventory.InventoryRefused, OSError, ValueError) as exc:
        raise Refused("runtime inventory missing or differs from its pin") from exc
    runtime = runtime_probe(args.python, inventory)
    unit_root = args.source / "tools/uat/isolated/vm_bootstrap_install"
    for unit in UNIT_NAMES:
        relative = (unit_root / unit).relative_to(args.source).as_posix()
        require(relative in source and not (SYSTEMD / unit).exists(), "unit source or destination invalid")
        try:
            runtime_inventory.check_unit_text((args.source / relative).read_text())
        except runtime_inventory.InventoryRefused as exc:
            raise Refused("unit source sets loader or other environment") from exc
    installer_relative = (unit_root / "install.py").relative_to(args.source).as_posix()
    require(installer_relative in source and digest(Path(__file__)) == source[installer_relative],
            "running installer differs from reviewed source")
    ROOT.mkdir(mode=0o755)
    bootstrap = ROOT / "bootstrap"
    bootstrap.mkdir(mode=0o755)
    for name in sorted(source):
        destination = bootstrap / name
        destination.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
        shutil.copyfile(args.source / name, destination)
        destination.chmod(0o444)
    verify_tree(bootstrap, source)
    (ROOT / "runtime-python").symlink_to(args.python)
    shutil.copyfile(args.runtime_inventory, ROOT / "runtime-inventory.json")
    (ROOT / "runtime-inventory.json").chmod(0o444)
    require(digest(ROOT / "runtime-inventory.json") == args.runtime_inventory_sha256,
            "installed runtime inventory bytes differ")
    for name, original, pin in (("input-manifest.json", args.input_manifest, args.input_manifest_sha256),
                                ("source-manifest.json", args.source_manifest, args.source_manifest_sha256)):
        destination = ROOT / name
        shutil.copyfile(original, destination)
        require(digest(destination) == pin, "installed manifest bytes differ")
        destination.chmod(0o444)
    harden_guest()
    for unit in UNIT_NAMES:
        destination = SYSTEMD / unit
        shutil.copyfile(bootstrap / (unit_root / unit).relative_to(args.source), destination)
        destination.chmod(0o644)
    run(["/usr/bin/systemctl", "daemon-reload"])
    run(["/usr/bin/systemctl", "enable", UNIT_NAMES[1]])
    report = {"status": "installed-not-executed", "runtime_sha256": RUNTIME_SHA,
              "source_manifest_sha256": args.source_manifest_sha256,
              "input_manifest_sha256": args.input_manifest_sha256, "runtime": runtime,
              "runtime_inventory_sha256": args.runtime_inventory_sha256,
              "unit_sha256": {unit: digest(SYSTEMD / unit) for unit in UNIT_NAMES},
              "copy_id": args.copy_id, "python": str(args.python)}
    (ROOT / "installation.json").write_text(json.dumps(report, sort_keys=True) + "\n")
    (ROOT / "installation.json").chmod(0o444)
    return report


# Read-only residual scan, residual removal and post-install readback (owner-run, root).

SYSTEM_ID = re.compile(r"[0-9]{10,25}")
SKIP_TOP = ("proc", "sys", "dev")
GRUB_DROPIN = 'GRUB_CMDLINE_LINUX_DEFAULT="$GRUB_CMDLINE_LINUX_DEFAULT no-kvmclock"\n'


def at(root, path):
    return Path(root) / str(path).lstrip("/")


def accounts(root):
    """Parse passwd and shadow text only; nothing is executed."""
    users, shadow = [], {}
    for line in at(root, "/etc/passwd").read_text().splitlines():
        fields = line.split(":")
        if len(fields) >= 7:
            users.append({"name": fields[0], "uid": int(fields[2]), "home": fields[5], "shell": fields[6]})
    shadow_file = at(root, "/etc/shadow")
    if shadow_file.exists():
        for line in shadow_file.read_text().splitlines():
            fields = line.split(":")
            if len(fields) >= 2:
                shadow[fields[0]] = fields[1]
    return users, shadow


def dpkg_owned(root):
    owned = set()
    info = at(root, "/var/lib/dpkg/info")
    if info.is_dir():
        for listing in info.glob("*.list"):
            owned.update(line.strip() for line in listing.read_text(errors="replace").splitlines())
    return owned


def control_identifier(cluster):
    """System identifier from the first eight bytes of global/pg_control (no PostgreSQL binary is run)."""
    control = Path(cluster) / "global" / "pg_control"
    if not control.is_file():
        return None
    head = control.read_bytes()[:8]
    return str(int.from_bytes(head, sys.byteorder)) if len(head) == 8 else None


def find_clusters(root):
    root = Path(root)
    device = root.stat().st_dev
    found = []
    for current, dirs, files in os.walk(root, followlinks=False):
        here = Path(current)
        dirs[:] = sorted(d for d in dirs if not (here == root and d in SKIP_TOP)
                         and not (here / d).is_symlink() and (here / d).stat().st_dev == device)
        if "PG_VERSION" in files or "postmaster.pid" in files or (here / "global" / "pg_control").is_file():
            pid_file = here / "postmaster.pid"
            alive = None
            if pid_file.is_file():
                text = pid_file.read_text(errors="replace").split()
                alive = bool(text and text[0].isdigit() and Path("/proc", text[0]).exists())
            version = here / "PG_VERSION"
            found.append({"path": "/" + here.relative_to(root).as_posix() if here != root else "/",
                          "pg_version": version.read_text(errors="replace").strip() if version.is_file() else None,
                          "postmaster_pid": pid_file.exists(), "pid_alive": alive,
                          "system_identifier": control_identifier(here)})
    return found


def residual(root=Path("/")):
    """Pre-install, read-only scan. Any non-empty section means the base is not clean."""
    root = Path(root)
    users, shadow = accounts(root)
    owned = dpkg_owned(root)

    def foreign(paths):
        return sorted(p for p in paths if "/" + p.relative_to(root).as_posix() not in owned)

    def listing(pattern_dir, pattern="*"):
        directory = at(root, pattern_dir)
        return [p for p in directory.glob(pattern) if p.is_file() or p.is_symlink()] if directory.is_dir() else []
    homes = {Path(u["home"]) for u in users if u["home"].startswith("/") and u["home"] != "/"} | {Path("/root")}
    keys, ssh_dirs = [], []
    for home in sorted(homes):
        ssh = at(root, home) / ".ssh"
        if ssh.is_dir() or ssh.is_symlink():
            ssh_dirs.append("/" + ssh.relative_to(root).as_posix())
            keys += ["/" + p.relative_to(root).as_posix() for p in sorted(ssh.glob("authorized_keys*"))]
    scheduled = [p for d in ("/etc/cron.d", "/etc/cron.hourly", "/etc/cron.daily", "/etc/cron.weekly",
                             "/etc/cron.monthly", "/var/spool/cron/crontabs", "/var/spool/cron/atjobs",
                             "/var/spool/at", "/var/spool/cron/atspool") for p in listing(d)]
    timers = [p for d in ("/etc/systemd/system", "/usr/local/lib/systemd/system", "/etc/systemd/user")
              if at(root, d).is_dir() for p in at(root, d).rglob("*.timer")]
    for home in sorted(homes):
        timers += list(at(root, home).glob(".config/systemd/user/*.timer"))
    report = {
        "clusters": find_clusters(root),
        "unlocked_accounts": sorted(name for name, value in shadow.items()
                                    if not value.startswith(("!", "*"))),
        "authorized_keys": keys, "ssh_directories": ssh_dirs,
        "ssh_host_keys": sorted("/" + p.relative_to(root).as_posix() for p in at(root, "/etc/ssh").glob("ssh_host_*")),
        "sudoers_d": ["/" + p.relative_to(root).as_posix() for p in foreign(listing("/etc/sudoers.d"))],
        "scheduled_jobs": ["/" + p.relative_to(root).as_posix() for p in foreign(scheduled + timers)],
    }
    report["clean"] = not any(report[k] for k in report if k != "clean")
    return report


MOUNTINFO = Path("/proc/self/mountinfo")
MAX_DEPTH = 64


def mount_points(mountinfo=MOUNTINFO):
    """Mount points from mountinfo (field 5, octal escapes decoded)."""
    points = []
    for line in Path(mountinfo).read_text().splitlines():
        fields = line.split(" ")
        require(len(fields) > 5, "mountinfo malformed")
        points.append(re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), fields[4]))
    return points


def _check_same_filesystem(top, device, depth=0):
    """Dry run: every entry below top is on the cluster's filesystem; symlinks are never followed."""
    require(depth <= MAX_DEPTH, "cluster tree too deep")
    with os.scandir(top) as entries:
        for entry in entries:
            info = entry.stat(follow_symlinks=False)
            require(info.st_dev == device, "cluster tree crosses a filesystem boundary")
            if stat.S_ISDIR(info.st_mode):
                _check_same_filesystem(entry.path, device, depth + 1)


def _empty_directory(fd, device, depth=0):
    require(depth <= MAX_DEPTH and os.fstat(fd).st_dev == device, "cluster tree crosses a filesystem boundary")
    with os.scandir(fd) as entries:
        children = [(entry.name, entry.stat(follow_symlinks=False)) for entry in entries]
    for name, info in children:
        require(info.st_dev == device, "cluster tree crosses a filesystem boundary")
        if stat.S_ISDIR(info.st_mode):
            child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=fd)
            try:
                require(os.fstat(child).st_dev == device and os.fstat(child).st_ino == info.st_ino,
                        "cluster entry changed during removal")
                _empty_directory(child, device, depth + 1)
            finally:
                os.close(child)
            os.rmdir(name, dir_fd=fd)
        else:
            os.unlink(name, dir_fd=fd)  # a symbolic link is unlinked itself, never followed


def remove_residual(cluster, system_id, copy_id, *, require_root=True, marker=MARKER, owner=0,
                    guest_check=None, mountinfo=MOUNTINFO):
    """Remove one stopped cluster inside the exact owner-authorized disposable build copy only."""
    require(not require_root or os.geteuid() == 0, "root invocation required")
    check_marker(copy_id, marker, owner)  # trusted build marker bound to the copy id
    (guest_check or check_disposable_guest)()
    require(isinstance(system_id, str) and SYSTEM_ID.fullmatch(system_id), "system identifier malformed")
    cluster = Path(cluster)
    require(cluster.is_absolute() and str(cluster) == os.path.normpath(str(cluster)) and len(cluster.parts) >= 3
            and cluster.resolve() == cluster and not cluster.is_symlink() and cluster.is_dir(),
            "cluster path must be a real normalized directory")
    protected = [Path(p) for p in ("/proc", "/sys", "/dev", "/boot", "/run", "/usr", "/etc", "/opt/pg17",
                                   "/opt/python312", str(ROOT))]
    require(not any(cluster.is_relative_to(p) for p in protected), "cluster path is protected")
    require((cluster / "PG_VERSION").is_file() and (cluster / "global" / "pg_control").is_file(),
            "not a PostgreSQL cluster")
    require(not (cluster / "postmaster.pid").exists(), "cluster appears to be running or has a stale pid file")
    require(control_identifier(cluster) == system_id, "cluster system identifier differs from the owner value")
    require(not os.path.ismount(cluster), "cluster is a mount point")
    require(not any(Path(point) == cluster or Path(point).is_relative_to(cluster) for point in mount_points(mountinfo)),
            "a mount point lies at or below the cluster")
    device = cluster.lstat().st_dev
    _check_same_filesystem(cluster, device)
    fd = os.open(cluster, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        _empty_directory(fd, device)
    finally:
        os.close(fd)
    os.rmdir(cluster)
    return {"removed": str(cluster), "system_identifier": system_id}


RECORD_FIELDS = {"status", "runtime_sha256", "source_manifest_sha256", "input_manifest_sha256", "runtime",
                 "runtime_inventory_sha256", "unit_sha256", "copy_id", "python"}
JOURNEY_LINK = str(SYSTEMD / UNIT_NAMES[1])


def readback(root=Path("/"), *, verify_runtime=None, owner=0, coverage=None):
    """Post-install readback. Every check is read-only; the caller exits nonzero unless all pass."""
    root = Path(root)
    checks = {}

    def record(name, ok, detail=None):
        checks[name] = {"ok": bool(ok)} | ({"detail": detail} if detail is not None else {})

    def guarded(name, function):
        try:
            record(name, *function())
        except (Refused, OSError, ValueError, KeyError, runtime_inventory.InventoryRefused) as exc:
            record(name, False, type(exc).__name__ + ": " + str(exc)[:120])
    install_root = at(root, ROOT)
    state = {}

    def installation():
        state["record"] = json.loads((install_root / "installation.json").read_text(), object_pairs_hook=pairs_unique)
        value = state["record"]
        return (type(value) is dict and set(value) == RECORD_FIELDS
                and value["status"] == "installed-not-executed" and value["runtime_sha256"] == RUNTIME_SHA
                and isinstance(value["copy_id"], str) and bool(COPY_ID.fullmatch(value["copy_id"]))
                and isinstance(value["python"], str) and value["python"].startswith("/opt/")
                and isinstance(value["unit_sha256"], dict) and set(value["unit_sha256"]) == set(UNIT_NAMES)
                and all(isinstance(value[k], str) and HEX.fullmatch(value[k])
                        for k in ("source_manifest_sha256", "input_manifest_sha256", "runtime_inventory_sha256"))), None
    guarded("installation_record", installation)
    record_value = state.get("record", {})

    def units():
        bad = []
        for unit in UNIT_NAMES:
            path = at(root, SYSTEMD / unit)
            info = path.lstat()
            if (path.is_symlink() or digest(path) != record_value["unit_sha256"][unit] or info.st_uid != owner
                    or stat.S_IMODE(info.st_mode) != 0o644):
                bad.append(unit)
            source = install_root / "bootstrap/tools/uat/isolated/vm_bootstrap_install" / unit
            if digest(source) != digest(path):
                bad.append(unit + ":source")
        return not bad, {"unit_sha256": record_value["unit_sha256"], "bad": bad}
    guarded("unit_hashes", units)

    def unit_environment():
        for unit in UNIT_NAMES:
            runtime_inventory.check_unit_text(at(root, SYSTEMD / unit).read_text())
        return True, None
    guarded("unit_environment", unit_environment)

    def enabled():
        wants = at(root, SYSTEMD) / "multi-user.target.wants"
        journey, ready = wants / UNIT_NAMES[1], wants / UNIT_NAMES[0]
        # The enabled symlink must be a symlink to exactly the installed journey unit, and no other
        # target may pull in either unit (the ready unit runs only as the journey's dependency).
        others = [p for pattern in ("*.wants", "*.requires") for d in at(root, SYSTEMD).glob(pattern)
                  for p in d.iterdir() if p.name in UNIT_NAMES and p != journey]
        return (journey.is_symlink() and os.readlink(journey) == JOURNEY_LINK
                and not ready.exists() and not ready.is_symlink() and not others), None
    guarded("enabled_state", enabled)

    def masked():
        bad = [name for name in MASKS if not (at(root, SYSTEMD) / name).is_symlink()
               or os.readlink(at(root, SYSTEMD) / name) != "/dev/null"]
        return not bad, bad
    guarded("masked_units", masked)

    def swap():
        fstab = at(root, "/etc/fstab").read_text().splitlines()
        active = [l for l in fstab if l.split() and not l.split()[0].startswith("#") and len(l.split()) >= 3
                  and l.split()[2] == "swap"]
        return len(at(root, "/proc/swaps").read_text().splitlines()) == 1 and not active, None
    guarded("swap", swap)

    scan = {}

    def scanned():
        scan.update(residual(root))
        return True, None
    guarded("residual_scan", scanned)
    record("ssh_keys_absent", bool(scan) and not (scan["authorized_keys"] or scan["ssh_directories"]
                                                  or scan["ssh_host_keys"]))
    record("passwords_locked", bool(scan) and not scan["unlocked_accounts"], scan.get("unlocked_accounts"))
    record("no_residual_clusters", bool(scan) and not scan["clusters"], scan.get("clusters"))
    record("no_foreign_sudoers_or_schedules", bool(scan) and not (scan["sudoers_d"] or scan["scheduled_jobs"]),
           {k: scan.get(k) for k in ("sudoers_d", "scheduled_jobs")})

    def grub():
        dropin = at(root, "/etc/default/grub.d/99-dincharya-uat.cfg").read_text() == GRUB_DROPIN
        config = at(root, "/boot/grub/grub.cfg")
        lines = [l for l in config.read_text(errors="replace").splitlines() if l.lstrip().startswith("linux")]
        return dropin and bool(lines) and all("no-kvmclock" in l for l in lines), None
    guarded("grub_configuration", grub)

    def empty_state():
        paths = [at(root, p) for p in ("/var/lib/dincharya-uat", "/mnt/dincharya-uat-input")]
        postgresql = at(root, "/var/lib/postgresql")
        return (all(p.is_dir() and not any(p.iterdir()) for p in paths)
                and (not postgresql.exists() or not any(postgresql.iterdir()))), None
    guarded("empty_state_directories", empty_state)

    def tree():
        pin = record_value["source_manifest_sha256"]
        manifest = checked_manifest(install_root / "source-manifest.json", pin)
        verify_tree(install_root / "bootstrap", manifest)
        return True, None
    guarded("bootstrap_source_tree", tree)

    def manifests():
        source = checked_manifest(install_root / "source-manifest.json", record_value["source_manifest_sha256"])
        inputs = checked_manifest(install_root / "input-manifest.json", record_value["input_manifest_sha256"])
        modes = {stat.S_IMODE((install_root / name).lstat().st_mode) for name in
                 ("source-manifest.json", "input-manifest.json", "runtime-inventory.json", "installation.json")}
        return (modes == {0o444} and "tools/uat/isolated/timeshift.py" in inputs
                and all(inputs.get(name) == pin for name, pin in source.items())), None
    guarded("installed_manifests", manifests)

    def interpreter():
        link = install_root / "runtime-python"
        return link.is_symlink() and os.readlink(link) == record_value["python"], None
    guarded("runtime_python_link", interpreter)

    def runtime():
        pin = record_value["runtime_inventory_sha256"]
        inventory = runtime_inventory.load(install_root / "runtime-inventory.json", pin)
        (verify_runtime or runtime_inventory.verify)(inventory)
        # The interpreter and PostgreSQL tools the guest executes must be files inside the pinned inventory.
        (coverage or runtime_inventory.check_coverage)(inventory, install_root / "runtime-python")
        return True, {"runtime_inventory_sha256": pin}
    guarded("runtime_inventory", runtime)
    return {"ok": all(c["ok"] for c in checks.values()), "checks": checks}


def add_install_arguments(parser):
    parser.add_argument("--copy-id", required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--source-manifest", type=Path, required=True)
    parser.add_argument("--source-manifest-sha256", required=True)
    parser.add_argument("--input-manifest", type=Path, required=True)
    parser.add_argument("--input-manifest-sha256", required=True)
    parser.add_argument("--runtime-inventory", type=Path, required=True)
    parser.add_argument("--runtime-inventory-sha256", required=True)
    parser.add_argument("--python", type=Path, required=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    add_install_arguments(modes.add_parser("install"))
    modes.add_parser("residual", help="read-only pre-install scan, JSON on stdout")
    cleaner = modes.add_parser("remove-residual")
    cleaner.add_argument("--cluster", type=Path, required=True)
    cleaner.add_argument("--system-id", required=True)
    cleaner.add_argument("--copy-id", required=True)
    modes.add_parser("readback", help="post-install readback, nonzero exit on any deviation")
    inventory = modes.add_parser("inventory", help="owner-side runtime inventory generator (executes nothing)")
    inventory.add_argument("--root", action="append", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        if args.mode == "install":
            result = install(args)
        elif args.mode == "residual":
            result = residual()
        elif args.mode == "remove-residual":
            result = remove_residual(args.cluster, args.system_id, args.copy_id)
        elif args.mode == "inventory":
            result = runtime_inventory.build([str(path) for path in args.root])
        else:
            result = readback()
            print(json.dumps(result, sort_keys=True))
            return 0 if result["ok"] else 1
        print(json.dumps(result, sort_keys=True))
    except (Refused, runtime_inventory.InventoryRefused, OSError, ValueError):
        print("BLOCKED: guest installer failed; retain build copy for owner disposition", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
