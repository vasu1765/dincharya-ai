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
BOOTSTRAP_PYTHON = "/usr/bin/python3"
GATE = str(ROOT / "bootstrap/tools/uat/isolated/vm_bootstrap_install/runtime_gate.py")
# The only effective service commands: the trusted bootstrap verifies, then executes the pinned runtime.
EXPECTED_EXEC = {
    UNIT_NAMES[0]: {"ExecStart": [f"{BOOTSTRAP_PYTHON} -I -S -B {GATE} ready"]},
    UNIT_NAMES[1]: {"ExecStart": [f"{BOOTSTRAP_PYTHON} -I -S -B {GATE} journey"],
                    "ExecStopPost": [f"{BOOTSTRAP_PYTHON} -I -S -B {GATE} failure-cleanup"]},
}
# Unit load path of the system manager, highest precedence first (systemd.unit(5)).
SYSTEMD_SEARCH = (
    "/etc/systemd/system.control", "/run/systemd/system.control", "/run/systemd/transient",
    "/run/systemd/generator.early", "/etc/systemd/system", "/etc/systemd/system.attached", "/run/systemd/system",
    "/run/systemd/system.attached", "/run/systemd/generator", "/usr/local/lib/systemd/system",
    "/usr/lib/systemd/system", "/lib/systemd/system", "/run/systemd/generator.late",
)
LIST_KEYS = frozenset(("ExecStart", "ExecStartPre", "ExecStartPost", "ExecStop", "ExecStopPost", "ExecReload",
                       "ExecCondition", "Environment", "EnvironmentFile", "PassEnvironment", "UnsetEnvironment",
                       "RestrictAddressFamilies", "CapabilityBoundingSet"))
HARMLESS_EXTRA = frozenset(("TimeoutAbortSec",))  # shipped by systemd in service.d/10-timeout-abort.conf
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
    except subprocess.CalledProcessError as exc:
        raise Refused(f"guest command failed: {Path(argv[0]).name} {' '.join(map(str, argv[1:2]))} "
                      f"(exit {exc.returncode})") from exc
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
        raise Refused("prepared runtime inventory differs: " + str(exc)[:160]) from exc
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


def clear_mask_targets(systemd=SYSTEMD, root=Path("/")):
    """`systemctl mask` refuses a name that already has a link in /etc/systemd/system, e.g. the sshd.service alias an
    enabled Debian openssh-server leaves there. Remove only such package unit links (aliases or enablement links to a
    unit under /lib or /usr/lib/systemd/system); an existing mask stays; anything else is refused."""
    owned = dpkg_owned(root)
    for name in MASKS:
        path = Path(systemd) / name
        if not path.is_symlink():
            require(not path.exists(), "unexpected local unit file: " + name)
            continue
        target = os.readlink(path)
        if target == "/dev/null":
            continue
        unit = Path(target)
        forms = {target, target.removeprefix("/usr"), "/usr" + target}
        require(str(unit.parent) in PACKAGE_UNIT_DIRS and ".." not in unit.parts
                and at(root, target).is_file() and not at(root, target).is_symlink()
                and any(form in owned for form in forms), "unexpected unit link: " + name)
        path.unlink()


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
    clear_mask_targets()
    run(["/usr/bin/systemctl", "mask", *MASKS])
    run(["/usr/sbin/swapoff", "-a"])
    require(len(Path("/proc/swaps").read_text().splitlines()) == 1, "guest swap remains active")
    for name in accounts_to_lock(accounts, parse_accounts(Path("/"))[1]):
        run(["/usr/sbin/usermod", "--password", "!", "--shell", "/usr/sbin/nologin", name])
    remove_guest_ssh(accounts)
    grub = Path(GRUB_DROPIN_PATH)
    grub.parent.mkdir(mode=0o755, exist_ok=True)
    require(grub.parent.is_dir() and not grub.parent.is_symlink() and not grub.exists(),
            "guest GRUB configuration unexpected")
    grub.write_text(GRUB_DROPIN)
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


def parse_unit(text):
    """Systemd unit syntax: comments, backslash continuations, sections, Key=Value in file order."""
    entries, section, pending = [], None, ""
    for raw in text.split("\n"):
        line = pending + raw
        pending = ""
        if line.endswith("\\"):
            pending = line[:-1] + " "
            continue
        line = line.strip()
        if not line or line[0] in "#;":
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
            continue
        require(section is not None and "=" in line, "unit syntax unexpected")
        key, value = line.split("=", 1)
        entries.append((section, key.strip(), value.strip()))
    return entries


def merge_unit(*texts):
    """Effective settings: list keys accumulate and an empty assignment resets them; others take the last value."""
    merged = {}
    for text in texts:
        for section, key, value in parse_unit(text):
            slot = merged.setdefault(section, {})
            if key in LIST_KEYS:
                if value == "":
                    slot[key] = []
                else:
                    slot.setdefault(key, []).append(value)
            else:
                slot[key] = [value]
    return merged


def unit_dropin_directories(unit):
    """Directories whose *.conf files apply to this unit: its own, each dashed prefix, and the type-wide one."""
    stem, _, kind = unit.rpartition(".")
    parts = stem.split("-")
    names = [f"{unit}.d", f"{kind}.d"]
    names += [f"{'-'.join(parts[:i])}-.{kind}.d" for i in range(len(parts) - 1, 0, -1)]
    return names


def effective_unit(root, unit):
    """Fragment plus every drop-in in all systemd search paths, in precedence order; refuses a shadowing or
    duplicate fragment (a higher-precedence copy replaces the reviewed one)."""
    fragments = [at(root, d) / unit for d in SYSTEMD_SEARCH
                 if (at(root, d) / unit).exists() or (at(root, d) / unit).is_symlink()]
    expected = at(root, SYSTEMD) / unit
    require(fragments == [expected] and expected.is_file() and not expected.is_symlink(),
            "unit fragment missing, shadowed or duplicated in the systemd search path")
    dropins = {}
    for directory in reversed(SYSTEMD_SEARCH):  # lowest precedence first; a same-named higher one replaces it
        for name in unit_dropin_directories(unit):
            folder = at(root, directory) / name
            if folder.is_dir():
                for conf in folder.iterdir():
                    require(conf.name.endswith(".conf") and conf.is_file() and not conf.is_symlink(),
                            "unexpected drop-in entry")
                    dropins[conf.name] = conf
    texts = [expected.read_text()] + [dropins[name].read_text() for name in sorted(dropins)]
    return merge_unit(*texts), merge_unit(texts[0]), sorted(str(p) for p in dropins.values())


def check_effective_unit(root, unit):
    """The effective ExecStart, ExecStopPost and Environment settings are exactly the reviewed ones."""
    merged, own, dropins = effective_unit(root, unit)
    service = merged.get("Service", {})
    for key, value in EXPECTED_EXEC[unit].items():
        require(service.get(key) == value, f"effective {key} differs from the reviewed command")
    for key in ("ExecStartPre", "ExecStartPost", "ExecStop", "ExecReload", "ExecCondition", "Environment",
                "EnvironmentFile", "PassEnvironment", "UnsetEnvironment"):
        require(not service.get(key), f"effective {key} is set")
    require(not any("LD_" in v for values in service.values() for v in values), "effective unit mentions LD_")
    extra = {(section, key) for section, keys in merged.items() for key in keys
             if keys[key] != own.get(section, {}).get(key)}
    require(all(key in HARMLESS_EXTRA for _, key in extra), "a drop-in changes the effective unit")
    return dropins


def parse_show(text):
    values = {}
    for line in text.splitlines():
        key, sep, value = line.partition("=")
        require(sep == "=" and key not in values, "systemctl show output malformed")
        values[key] = value
    return values


def check_show(unit, text, root=Path("/")):
    """``systemctl show -p FragmentPath,DropInPaths,Environment,EnvironmentFiles,ExecStart[,ExecStopPost]`` of the
    live manager must agree with the reviewed command."""
    values = parse_show(text)
    require(values.get("FragmentPath") == str(SYSTEMD / unit), "loaded fragment is not the installed unit")
    for key in ("Environment", "EnvironmentFiles", "PassEnvironment", "UnsetEnvironment", "ExecStartPre", "ExecStartPost"):
        require(values.get(key, "") == "", f"loaded {key} is set")
    require(all(Path(p).name.endswith("10-timeout-abort.conf") for p in values.get("DropInPaths", "").split()),
            "loaded unit has drop-ins")
    for key, want in EXPECTED_EXEC[unit].items():
        calls = [part for part in re.findall(r"argv\[\]=([^;]*?) ;", values.get(key, ""))]
        require([c.strip() for c in calls] == want, f"loaded {key} differs from the reviewed command")


def check_bootstrap_python(path=BOOTSTRAP_PYTHON):
    """The distribution interpreter that runs the gate: resolved, root-owned, not writable by anyone else."""
    resolved = Path(path).resolve()
    require(resolved.is_file() and os.access(resolved, os.X_OK), "bootstrap interpreter missing")
    for item in (resolved, *resolved.parents):
        info = item.stat()
        require(info.st_uid == 0 and not info.st_mode & 0o022, "bootstrap interpreter ownership is unsafe")
    return str(resolved), digest(resolved)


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
        merged = merge_unit((args.source / relative).read_text()).get("Service", {})
        require(all(merged.get(k) == v for k, v in EXPECTED_EXEC[unit].items()),
                "unit source command differs from the trusted-bootstrap command")
    bootstrap_python, bootstrap_sha = check_bootstrap_python()
    require("tools/uat/isolated/vm_bootstrap_install/runtime_gate.py" in source, "trusted bootstrap gate missing")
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
              "copy_id": args.copy_id, "python": str(args.python),
              "bootstrap_python": bootstrap_python, "bootstrap_python_sha256": bootstrap_sha}
    (ROOT / "installation.json").write_text(json.dumps(report, sort_keys=True) + "\n")
    (ROOT / "installation.json").chmod(0o444)
    return report


# Read-only residual scan, residual removal and post-install readback (owner-run, root).
PACKAGE_UNIT_DIRS = ("/lib/systemd/system", "/usr/lib/systemd/system")
# Sourced after every other drop-in (C and locale collation: letters after digits): the prepared runtime already
# ships /etc/default/grub.d/99-dincharya-uat.cfg (no-kvmclock, console=ttyS0), which is kept. This file removes
# every no-kvmclock token and sets it exactly once, whatever the earlier files contain.
GRUB_DROPIN_PATH = "/etc/default/grub.d/zz-dincharya-uat.cfg"

SYSTEM_ID = re.compile(r"[0-9]{10,25}")
SKIP_TOP = ("proc", "sys", "dev")
# Sourced by grub-mkconfig (POSIX sh) after /etc/default/grub. The prepared runtime may already carry no-kvmclock in
# either variable; recovery entries use GRUB_CMDLINE_LINUX only. Remove every existing token from both variables and add
# it to GRUB_CMDLINE_LINUX exactly once, so every generated linux line has it exactly once.
GRUB_DROPIN = (
    'GRUB_CMDLINE_LINUX_DEFAULT="$(set -f; for t in $GRUB_CMDLINE_LINUX_DEFAULT; do [ "$t" = no-kvmclock ] || '
    'printf \'%s \' "$t"; done)"\n'
    'GRUB_CMDLINE_LINUX="$(set -f; for t in $GRUB_CMDLINE_LINUX; do [ "$t" = no-kvmclock ] || '
    'printf \'%s \' "$t"; done)no-kvmclock"\n'
)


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


parse_accounts = accounts   # harden_guest has a local `accounts` (pwd entries)


def accounts_to_lock(entries, shadow):
    """Root, people, postgres, any login shell, and every account with a usable password whatever its shell
    (the readback requires all locked)."""
    unlocked = {name for name, value in shadow.items() if not value.startswith(("!", "*"))}
    return [a.pw_name for a in entries
            if a.pw_uid == 0 or a.pw_uid >= 1000 or a.pw_name == "postgres" or a.pw_name in unlocked
            or a.pw_shell not in ("/usr/sbin/nologin", "/sbin/nologin", "/bin/false", "/usr/bin/false")]


def dpkg_owned(root):
    owned = set()
    info = at(root, "/var/lib/dpkg/info")
    if info.is_dir():
        for listing in info.glob("*.list"):
            owned.update(line.strip() for line in listing.read_text(errors="replace").splitlines())
    return owned


PG_CONTROL_FILE_BYTES = 8192
PG_CONTROL_VERSION = 1700                       # PostgreSQL 17
CATALOG_VERSIONS = range(202406000, 202413000)  # 17.x catalog version numbers
DB_STATES = range(0, 7)                         # DB_STARTUP .. DB_IN_PRODUCTION
CLUSTER_DIRECTORIES = ("base", "global", "pg_wal", "pg_xact", "pg_multixact", "pg_subtrans", "pg_tblspc",
                       "pg_twophase")
CLUSTER_FILES = ("PG_VERSION", "postgresql.conf", "pg_hba.conf", "pg_ident.conf", "global/pg_control")


def _crc32c_table():
    table = []
    for byte in range(256):
        value = byte
        for _ in range(8):
            value = (value >> 1) ^ (0x82F63B78 if value & 1 else 0)
        table.append(value)
    return table


_CRC_TABLE = _crc32c_table()


def crc32c(data):
    """CRC-32C (Castagnoli) exactly as PostgreSQL's COMP_CRC32C / FIN_CRC32C (check value 0xE3069283)."""
    value = 0xFFFFFFFF
    for byte in data:
        value = _CRC_TABLE[(value ^ byte) & 0xFF] ^ (value >> 8)
    return value ^ 0xFFFFFFFF


def parse_pg_control(data):
    """Validate genuine pg_control bytes and return the fields; refuses anything that is not a PG17 control file.

    The file is exactly 8192 bytes; the ControlFileData struct ends in a CRC-32C over every preceding byte and is
    followed only by zero padding. The CRC position depends on the struct size, so exactly one 4-byte aligned
    offset must carry a matching CRC with nothing but zeros after it."""
    require(isinstance(data, (bytes, bytearray)) and len(data) == PG_CONTROL_FILE_BYTES, "pg_control size differs")
    candidates = [offset for offset in range(24, 1024, 4)
                  if int.from_bytes(data[offset:offset + 4], sys.byteorder) == crc32c(data[:offset])
                  and not any(data[offset + 4:])]
    require(len(candidates) == 1, "pg_control CRC check failed")
    control_version = int.from_bytes(data[8:12], sys.byteorder)
    catalog_version = int.from_bytes(data[12:16], sys.byteorder)
    state = int.from_bytes(data[16:20], sys.byteorder)
    require(control_version == PG_CONTROL_VERSION, "pg_control version is not PostgreSQL 17")
    require(catalog_version in CATALOG_VERSIONS, "catalog version is not PostgreSQL 17")
    require(state in DB_STATES, "pg_control cluster state invalid")
    return {"system_identifier": str(int.from_bytes(data[:8], sys.byteorder)), "pg_control_version": control_version,
            "catalog_version_no": catalog_version, "state": state, "crc_offset": candidates[0],
            "control_sha256": hashlib.sha256(bytes(data)).hexdigest()}


def read_control(cluster):
    """Authenticated control-file facts of one data directory; nothing is executed and no name is trusted."""
    control = Path(cluster) / "global" / "pg_control"
    require(control.is_file() and not control.is_symlink(), "pg_control missing")
    return parse_pg_control(control.read_bytes())


def check_cluster_structure(cluster):
    """PG_VERSION says 17 and the data directory has the structure initdb creates (regular files, real dirs)."""
    cluster = Path(cluster)
    version = cluster / "PG_VERSION"
    require(version.is_file() and not version.is_symlink() and version.read_text() == "17\n",
            "PG_VERSION is not PostgreSQL 17")
    for name in CLUSTER_DIRECTORIES:
        path = cluster / name
        require(path.is_dir() and not path.is_symlink(), "cluster directory structure differs")
    for name in CLUSTER_FILES:
        path = cluster / name
        require(path.is_file() and not path.is_symlink(), "cluster file structure differs")
    require((cluster / "base" / "1").is_dir() and not (cluster / "base" / "1").is_symlink(),
            "template1 directory missing")


def control_identifier(cluster):
    """System identifier, but only from a CRC-verified PostgreSQL 17 pg_control; otherwise None."""
    try:
        return read_control(cluster)["system_identifier"]
    except (Refused, OSError):
        return None


def _control_summary(cluster):
    try:
        info = read_control(cluster)
    except (Refused, OSError):
        return None
    return {key: info[key] for key in ("pg_control_version", "catalog_version_no", "control_sha256")}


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
                          "system_identifier": control_identifier(here),
                          "control": _control_summary(here)})
    return found


def residual(root=Path("/")):
    """Pre-install, read-only scan. Any non-empty section means the base is not clean."""
    root = Path(root)
    users, shadow = accounts(root)
    owned = dpkg_owned(root)

    def package_timer(path):
        """Only a deb-systemd-helper enablement link: a same-named absolute link in timers.target.wants to a timer unit
        directly under /lib or /usr/lib/systemd/system that a package owns. The link itself is in no dpkg list, but it
        schedules nothing a package did not. Cron, at and sudoers keep the plain ownership rule."""
        if not path.is_symlink() or path.parent.name != "timers.target.wants" or not path.name.endswith(".timer"):
            return False
        target = os.readlink(path)
        if Path(target).name != path.name or str(Path(target).parent) not in PACKAGE_UNIT_DIRS:
            return False
        forms = {target, target.removeprefix("/usr"), "/usr" + target}
        return any(form in owned for form in forms) and at(root, target).is_file() and not at(root, target).is_symlink()

    def foreign(paths, allow=lambda path: False):
        return sorted(p for p in paths if "/" + p.relative_to(root).as_posix() not in owned and not allow(p))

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
    unit_roots = [at(root, d) for d in ("/etc/systemd/system", "/usr/local/lib/systemd/system", "/etc/systemd/user")]
    unit_roots += [at(root, home) / user for home in sorted(homes)
                   for user in (".config/systemd/user", ".local/share/systemd/user")]
    # A linked unit directory could hold schedules anywhere: it is itself foreign, never silently skipped.
    linked_roots = [d for d in unit_roots if d.is_symlink()]
    unit_roots = [d for d in unit_roots if d.is_dir() and not d.is_symlink()]
    timers = [p for d in unit_roots for p in d.rglob("*.timer") if not p.is_dir()]
    # Local schedule overrides of any timer (per-unit and type-wide drop-ins) are foreign unless a package ships them.
    overrides = [p for d in unit_roots for pattern in ("*.timer.d/*.conf", "timer.d/*.conf") for p in d.rglob(pattern)]
    overrides += linked_roots
    report = {
        "clusters": find_clusters(root),
        "unlocked_accounts": sorted(name for name, value in shadow.items()
                                    if not value.startswith(("!", "*"))),
        "authorized_keys": keys, "ssh_directories": ssh_dirs,
        "ssh_host_keys": sorted("/" + p.relative_to(root).as_posix() for p in at(root, "/etc/ssh").glob("ssh_host_*")),
        "sudoers_d": ["/" + p.relative_to(root).as_posix() for p in foreign(listing("/etc/sudoers.d"))],
        "scheduled_jobs": sorted("/" + p.relative_to(root).as_posix()
                                 for p in foreign(scheduled + overrides) + foreign(timers, package_timer)),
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


def remove_residual(cluster, system_id, copy_id, control_sha256, *, require_root=True, marker=MARKER, owner=0,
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
    require(isinstance(control_sha256, str) and HEX.fullmatch(control_sha256), "control file digest malformed")
    check_cluster_structure(cluster)
    require(not (cluster / "postmaster.pid").exists(), "cluster appears to be running or has a stale pid file")
    control = read_control(cluster)  # CRC, control and catalog version of a genuine PostgreSQL 17 pg_control
    require(control["system_identifier"] == system_id, "cluster system identifier differs from the owner value")
    require(control["control_sha256"] == control_sha256,
            "cluster control file differs from the owner-recorded scan")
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
                 "runtime_inventory_sha256", "unit_sha256", "copy_id", "python", "bootstrap_python",
                 "bootstrap_python_sha256"}
JOURNEY_LINK = str(SYSTEMD / UNIT_NAMES[1])


def readback(root=Path("/"), *, verify_runtime=None, owner=0, coverage=None, show=None, bootstrap_check=None):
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
                        for k in ("source_manifest_sha256", "input_manifest_sha256", "runtime_inventory_sha256",
                                  "bootstrap_python_sha256"))
                and isinstance(value["bootstrap_python"], str)), None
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
        dropins = {}
        for unit in UNIT_NAMES:
            runtime_inventory.check_unit_text(at(root, SYSTEMD / unit).read_text())
            dropins[unit] = check_effective_unit(root, unit)  # fragment, every drop-in, exact commands
            if show is not None:
                check_show(unit, show(unit), root)
        return True, dropins
    guarded("unit_environment", unit_environment)

    def bootstrap_python():
        path, sha = (bootstrap_check or check_bootstrap_python)()
        return path == record_value["bootstrap_python"] and sha == record_value["bootstrap_python_sha256"], None
    guarded("bootstrap_python", bootstrap_python)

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
        dropin = at(root, GRUB_DROPIN_PATH).read_text() == GRUB_DROPIN
        config = at(root, "/boot/grub/grub.cfg")
        lines = [l for l in config.read_text(errors="replace").splitlines() if l.lstrip().startswith("linux")]
        # Exact whitespace-separated token, exactly once: no substring or prefix acceptance.
        return dropin and bool(lines) and all(l.split().count("no-kvmclock") == 1 for l in lines), None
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


def systemctl_show(unit):
    return run(["/usr/bin/systemctl", "show", "-p", "FragmentPath", "-p", "DropInPaths", "-p", "Environment",
                "-p", "EnvironmentFiles", "-p", "PassEnvironment", "-p", "UnsetEnvironment", "-p", "ExecStartPre",
                "-p", "ExecStart", "-p", "ExecStartPost", "-p", "ExecStopPost", unit])


def add_install_arguments(parser, *, generate=False):
    parser.add_argument("--copy-id", required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--source-manifest", type=Path, required=True)
    parser.add_argument("--source-manifest-sha256", required=True)
    parser.add_argument("--input-manifest", type=Path, required=True)
    parser.add_argument("--input-manifest-sha256", required=True)
    parser.add_argument("--runtime-inventory", type=Path, required=True)
    if not generate:
        parser.add_argument("--runtime-inventory-sha256", required=True)
    parser.add_argument("--python", type=Path, required=True)


def share_runtime(roots, owner=0):
    """The journey runs the runtime interpreter and PostgreSQL tools as the unprivileged postgres user. A runtime
    prepared under a private umask (the v3 venv) is root-only, so grant read (and search/execute where the owner has
    it) to group and others. Never adds write, setuid or setgid, and only to root-owned entries; done before the
    inventory pins the final modes."""
    for top in roots:
        top = Path(top)
        require(top.is_dir() and not top.is_symlink() and top.stat().st_uid == owner, "prepared runtime root missing")
        for path in (top, *top.rglob("*")):
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode):
                continue
            require(info.st_uid == owner and not info.st_mode & (0o022 | stat.S_ISUID | stat.S_ISGID),
                    "prepared runtime ownership is unsafe")
            mode = stat.S_IMODE(info.st_mode) | 0o044
            if stat.S_ISDIR(info.st_mode) or info.st_mode & 0o100:
                mode |= 0o011
            if mode != stat.S_IMODE(info.st_mode):
                # A hard link may lead outside the runtime trees: never change such a file's mode.
                require(stat.S_ISDIR(info.st_mode) or info.st_nlink == 1, "multiply linked runtime file is private")
                path.chmod(mode)


def provision(args):
    """One attended command on a marked disposable guest. Stop before install on cluster residue."""
    trusted_marker(args.copy_id)
    scan = residual()
    require(not scan["clusters"] and not scan["sudoers_d"] and not scan["scheduled_jobs"],
            "unresolved guest residues")
    roots = ["/opt/python312", "/opt/pg17", str(args.python.parent.parent)]
    share_runtime(roots)
    inventory = runtime_inventory.build(roots)
    with args.runtime_inventory.open("x") as output:
        json.dump(inventory, output, sort_keys=True)
    args.runtime_inventory_sha256 = digest(args.runtime_inventory)
    record = install(args)
    checks = readback(show=systemctl_show)
    if not checks["ok"]:
        rows = checks.get("checks", {})
        print("READBACK FAILED: " + ",".join(sorted(name for name, check in rows.items() if not check.get("ok"))),
              file=sys.stderr)
    require(checks["ok"], "guest installation readback failed")
    return {"installation": record, "readback": checks}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    add_install_arguments(modes.add_parser("install"))
    add_install_arguments(modes.add_parser("provision"), generate=True)
    modes.add_parser("residual", help="read-only pre-install scan, JSON on stdout")
    cleaner = modes.add_parser("remove-residual")
    cleaner.add_argument("--cluster", type=Path, required=True)
    cleaner.add_argument("--system-id", required=True)
    cleaner.add_argument("--copy-id", required=True)
    cleaner.add_argument("--control-sha256", required=True,
                         help="control_sha256 recorded for this cluster by the read-only residual scan")
    modes.add_parser("readback", help="post-install readback, nonzero exit on any deviation")
    inventory = modes.add_parser("inventory", help="owner-side runtime inventory generator (executes nothing)")
    inventory.add_argument("--root", action="append", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        if args.mode == "install":
            result = install(args)
        elif args.mode == "provision":
            result = provision(args)
        elif args.mode == "residual":
            result = residual()
        elif args.mode == "remove-residual":
            result = remove_residual(args.cluster, args.system_id, args.copy_id, args.control_sha256)
        elif args.mode == "inventory":
            result = runtime_inventory.build([str(path) for path in args.root])
        else:
            result = readback(show=systemctl_show)
            print(json.dumps(result, sort_keys=True))
            return 0 if result["ok"] else 1
        print(json.dumps(result, sort_keys=True))
    except (Refused, runtime_inventory.InventoryRefused, OSError, ValueError) as exc:
        # The refusal reasons are fixed installer text; OSError/ValueError carry only a class and a path.
        print("BLOCKED: guest installer failed (" + type(exc).__name__ + ": " + str(exc)[:300] + "); "
              "retain build copy for owner disposition", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
