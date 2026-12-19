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


def trusted_marker(copy_id, marker=MARKER):
    require(os.geteuid() == 0 and COPY_ID.fullmatch(copy_id), "root build-copy invocation required")
    require(marker.is_file() and not marker.is_symlink()
            and marker.stat().st_uid == 0 and stat.S_IMODE(marker.stat().st_mode) == 0o600,
            "owner build-copy marker missing or unsafe")
    value = json.loads(marker.read_text(), object_pairs_hook=pairs_unique)
    require(value == {"copy_id": copy_id, "runtime_sha256": RUNTIME_SHA, "purpose": "disposable-build-copy"},
            "build-copy marker differs")
    require(run(["/usr/bin/systemd-detect-virt", "--vm"]) in ("kvm", "qemu"), "disposable VM required")
    require({path.name for path in Path("/sys/class/net").iterdir()} == {"lo"}, "guest has a network device")
    require(not ROOT.exists(), "bootstrap already installed or partial installer present")


def runtime_probe(interpreter):
    require(interpreter.is_absolute() and interpreter.is_file()
            and interpreter.parent.parent.is_relative_to("/opt"), "prepared /opt interpreter required")
    require(interpreter.resolve().is_relative_to("/opt"), "interpreter escapes /opt")
    for root in (interpreter, interpreter.resolve()):
        for path in (root, *root.parents):
            info = path.stat()
            require(info.st_uid == 0 and not info.st_mode & 0o022, "prepared interpreter ownership is unsafe")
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
    runtime = runtime_probe(args.python)
    unit_root = args.source / "tools/uat/isolated/vm_bootstrap_install"
    for unit in UNIT_NAMES:
        relative = (unit_root / unit).relative_to(args.source).as_posix()
        require(relative in source and not (SYSTEMD / unit).exists(), "unit source or destination invalid")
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
              "unit_sha256": {unit: digest(SYSTEMD / unit) for unit in UNIT_NAMES},
              "copy_id": args.copy_id}
    (ROOT / "installation.json").write_text(json.dumps(report, sort_keys=True) + "\n")
    (ROOT / "installation.json").chmod(0o444)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--copy-id", required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--source-manifest", type=Path, required=True)
    parser.add_argument("--source-manifest-sha256", required=True)
    parser.add_argument("--input-manifest", type=Path, required=True)
    parser.add_argument("--input-manifest-sha256", required=True)
    parser.add_argument("--python", type=Path, required=True)
    try:
        print(json.dumps(install(parser.parse_args()), sort_keys=True))
    except (Refused, OSError, ValueError):
        print("BLOCKED: guest installer failed; retain build copy for owner disposition", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
