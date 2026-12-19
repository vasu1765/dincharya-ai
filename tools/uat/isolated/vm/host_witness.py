"""Host-side G-1 credential-removal witnesses for one Profile B run. Source only, FENCED.

Six structured, credential-free witnesses (processes, overlays, temp_storage, snapshots, credential_media,
persistent_copies). Each is "removed" only with positive evidence read back from the host; every absent, unreadable,
unobserved or contradictory input yields "uncertain". Nothing here reads a credential value, scans a home directory or
changes state: file contents are never opened (names, identities and sizes only), the only external action is the
injected `execute(argv) -> stdout` (qemu-img and findmnt, no shell), and `collect` never raises.

TC03-B: no witness treats the absence of a file name as proof. Credential media need a WIPE RECORD per file (size,
inode, readback digest of zeroes); snapshot freedom is read from the argv the supervisor actually launched; storage is
proven tmpfs-without-swap and a unit-confined private tmp; process, cgroup and descriptor evidence that cannot be read is
`uncertain`. See docs/engineering/L2R-G1-EVIDENCE-CONTRACT.md.

Usage: `observed = observe(...)` while the media still exist (after the guests stopped, before `RunMedia.remove`), then
`collect(..., observed=observed)` after removal. A missing observation makes the affected witness "uncertain".
"""

from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import stat

from . import ROLES, canonical, hex_value
from . import plan, provision

VERSION = 1
WITNESSES = ("processes", "overlays", "temp_storage", "snapshots", "credential_media", "persistent_copies")
CREDENTIAL_NAMES = frozenset({plan.MEDIA[1], "binding.json", "launch.json"})
SNAPSHOT_FLAGS = frozenset({"-snapshot", "-incoming", "-loadvm", "-savevm"})
SCAN_DEPTH, SCAN_ENTRIES = 6, 5000


@dataclass(frozen=True)
class Policy:
    """The only places a copy may be looked for. Never a home or data directory."""

    runtime_root: str = plan.RUNTIME
    owned_roots: tuple = ()                    # extra roots owned by the profile (names are scanned, not contents)
    crash_dirs: tuple = ("/var/crash", "/var/lib/systemd/coredump")
    tmp_roots: tuple = ("/tmp", "/var/tmp")
    proc_root: str = "/proc"
    cgroup_root: str = "/sys/fs/cgroup"


def _identity(info):
    return [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns]


def _lstat(path):
    try:
        return os.lstat(path)
    except FileNotFoundError:
        return None


def _walk_names(root):
    """(names, complete). Names only, symlinks never followed, bounded depth and count."""
    found, complete, stack = [], True, [(str(root), 0)]
    while stack:
        path, depth = stack.pop()
        try:
            with os.scandir(path) as entries:
                for entry in entries:
                    found.append(entry.name)
                    if len(found) > SCAN_ENTRIES:
                        return found, False
                    if entry.is_dir(follow_symlinks=False):
                        if depth + 1 > SCAN_DEPTH:
                            complete = False
                        else:
                            stack.append((entry.path, depth + 1))
        except FileNotFoundError:
            continue
        except OSError:
            complete = False
    return found, complete


def _row(state, reasons, **facts):
    return {"state": state, "reasons": sorted(reasons), "facts": facts}


def _verdict(reasons, **facts):
    return _row("uncertain" if reasons else "removed", reasons, **facts)


# ---- observation (before removal) ----------------------------------------------------------------------------------

def observe(*, nonce, bundle, execute, policy=Policy(), qemu_argv=None, launched_argv=None, units=None):
    """Identity-checked readback of the overlays, their backing chains, internal snapshots and credential media.

    `qemu_argv` is the EXPECTED canonical argv per role; `launched_argv` is the argv the supervisor actually executed
    (read from the launch record before it was scrubbed). Snapshot freedom is only ever proven from the latter."""
    out = {"version": VERSION, "nonce": nonce, "roles": {}, "base": None, "tmpfs": None, "swap_off": None,
           "dumps_disabled": None, "argv_snapshot_free": None, "private_tmp": {}, "crash": {}, "errors": []}
    base = plan.artifact_paths(bundle)["base_qcow2"]
    info = _lstat(base)
    out["base"] = _identity(info) if info is not None and stat.S_ISREG(info.st_mode) else None
    tree = f"{policy.runtime_root}/{nonce}"
    try:
        mount = execute(["findmnt", "--noheadings", "--output", "FSTYPE,OPTIONS", "--target", tree]).split()
        out["tmpfs"] = bool(mount) and mount[0] == "tmpfs" and len(mount) <= 2
        noswap = len(mount) == 2 and "noswap" in mount[1].split(",")
    except Exception:
        noswap = False
        out["errors"].append("mount readback failed")
    try:     # tmpfs pages can be swapped out: the run tree is only memory-confined with swap off (or a noswap mount)
        lines = Path(policy.proc_root, "swaps").read_text().splitlines()
        out["swap_off"] = len([line for line in lines if line.strip()]) <= 1 or noswap
    except OSError:
        out["swap_off"] = True if noswap else None
    try:
        dumps = (Path(policy.proc_root, "sys/kernel/core_pattern").read_text().strip(),
                 Path(policy.proc_root, "sys/fs/suid_dumpable").read_text().strip())
        out["dumps_disabled"] = dumps == ("|/bin/false", "0")
    except OSError:
        out["errors"].append("dump policy unreadable")
    if qemu_argv is not None and type(launched_argv) is dict and set(launched_argv) == set(ROLES):
        out["argv_snapshot_free"] = all(
            launched_argv[role] == qemu_argv.get(role) and not SNAPSHOT_FLAGS & set(launched_argv[role])
            and "-monitor" in launched_argv[role]
            and launched_argv[role][launched_argv[role].index("-monitor") + 1] == "none" for role in ROLES)
    for crash in policy.crash_dirs:
        try:
            out["crash"][crash] = sorted(os.listdir(crash))
        except FileNotFoundError:
            out["crash"][crash] = []
        except OSError:
            out["crash"][crash] = None
    for role in ROLES if units else ():
        try:
            show = execute(["systemctl", "show", "--no-pager", "-p", "PrivateTmp", "--", units[role][0]]).split()
            out["private_tmp"][role] = show == ["PrivateTmp=yes"]
        except Exception:
            out["private_tmp"][role] = None
    for role in ROLES:
        directory = f"{tree}/{role}"
        names = None
        try:
            names = sorted(os.listdir(directory))
        except OSError:
            out["errors"].append(f"{role} media directory unreadable")
        row = {"listed": names is not None, "overlay": None, "chain_ok": None, "internal_snapshots": None,
               "credential": {}, "unexpected": []}
        if names is not None:
            row["unexpected"] = sorted(set(names) - {*plan.MEDIA, "control", "relay"})
            for name in sorted(CREDENTIAL_NAMES):
                path = directory + ("/control/" if name != plan.MEDIA[1] else "/") + name
                found = _lstat(path)
                row["credential"][name] = _identity(found) if found is not None and stat.S_ISREG(found.st_mode) \
                    else (None if found is None else "unexpected")
            overlay = f"{directory}/{plan.MEDIA[0]}"
            found = _lstat(overlay)
            if found is not None:
                row["overlay"] = _identity(found) if stat.S_ISREG(found.st_mode) and found.st_nlink == 1 else "unexpected"
                try:
                    chain = json.loads(execute([qemu_img(bundle), "info", "--output=json", "--backing-chain", overlay]))
                    plan.validate_qcow_chain(chain, nonce=nonce, role=role, bundle=bundle)
                    row["chain_ok"] = True
                    row["internal_snapshots"] = int(bool(chain[0].get("snapshots")))
                    listing = execute([qemu_img(bundle), "snapshot", "-l", overlay]).strip()
                    row["internal_snapshots"] += int(listing != "")
                except Exception:
                    row["chain_ok"] = False
                    out["errors"].append(f"{role} overlay chain unproven")
        out["roles"][role] = row
    return out


def qemu_img(bundle):
    return plan.artifact_paths(bundle)["qemu_img"]


# ---- witnesses (after removal) -------------------------------------------------------------------------------------

def _processes(nonce, units, policy, readback):
    reasons, facts = set(), {"roles": {}}
    marker, tree = nonce.encode(), f"{policy.runtime_root}/{nonce}/"
    classes = {"qemu": [], "connector": [], "supervisor": [], "other": []}
    holders, scanned = [], 0
    try:
        entries = [name for name in os.listdir(policy.proc_root) if name.isdecimal()]
    except OSError:
        return _row("uncertain", ["process table unreadable"], roles={})
    for entry in entries:
        base = Path(policy.proc_root, entry)
        try:
            argv = base.joinpath("cmdline").read_bytes().split(b"\0")[:-1]
        except FileNotFoundError:
            continue
        except OSError:
            reasons.add("a process command line is unreadable")
            continue
        scanned += 1
        if marker in b"\0".join(argv):
            # interpreter-backed processes expose the interpreter as argv[0]; the script path is a later element
            names = [part.decode("utf-8", "replace") for part in argv[:4]]
            kind = ("connector" if plan.CONNECTOR in names else "supervisor" if plan.LAUNCHER in names else
                    "qemu" if any(n.endswith("/qemu-system-x86_64") for n in names[:1]) else "other")
            classes[kind].append(int(entry))
        try:
            names = os.listdir(base / "fd")
        except FileNotFoundError:
            continue                                   # the process itself is gone
        except OSError:
            reasons.add("a process handle table is unreadable")
            continue
        links = []
        for fd in names:
            try:
                links.append(os.readlink(base / "fd" / fd))
            except FileNotFoundError:
                if base.exists():                      # only that descriptor closed meanwhile; re-list once is not
                    continue                           # needed: a closed descriptor holds nothing
            except OSError:
                reasons.add("a process handle table is unreadable")
        if any(link.startswith(tree) for link in links):
            holders.append(int(entry))
    for kind, label in (("qemu", "QEMU process"), ("connector", "connector process"),
                        ("supervisor", "supervisor process"), ("other", "unclassified process")):
        if classes[kind]:
            reasons.add(f"{label} still holds the run")
    if holders:
        reasons.add("a process still holds run media")
    for role in ROLES:
        unit = units[role][0]
        group = Path(policy.cgroup_root, "system.slice", unit)
        members = []
        walk_errors = []
        if group.exists():
            for path, _, files in os.walk(group, onerror=walk_errors.append):
                if "cgroup.procs" in files:
                    try:
                        members += [int(x) for x in Path(path, "cgroup.procs").read_text().split()]
                    except (OSError, ValueError):
                        reasons.add(f"{role} cgroup membership unreadable")
        if walk_errors:
            reasons.add(f"{role} cgroup tree could not be fully read")
        row = readback.get(role) if type(readback) is dict else None
        if type(row) is dict and (row.get("unit"), row.get("invocation")) != tuple(units[role]):
            reasons.add(f"{role} stop readback is bound to a different invocation")
            row = None
        if type(row) is not dict or row.get("populated") is not False or row.get("state") not in ("inactive", "failed") \
                or row.get("recursive_members") != [] or row.get("media_handles") != []:
            reasons.add(f"{role} systemd stop readback is missing")
        if members:
            reasons.add(f"{role} cgroup is populated")
        facts["roles"][role] = {"unit": unit, "cgroup_present": group.exists(), "cgroup_procs": sorted(members),
                                "cgroup_walk_complete": not walk_errors}
    facts |= {"qemu_pids": sorted(classes["qemu"]), "connector_pids": sorted(classes["connector"]),
              "supervisor_pids": sorted(classes["supervisor"]), "media_holders": sorted(holders),
              "processes_scanned": scanned}
    return _verdict(reasons, **facts)


def _overlays(nonce, bundle, observed, policy):
    reasons, facts = set(), {"roles": {}}
    if observed is None:
        return _row("uncertain", ["overlays were not observed before removal"], roles={})
    base = _lstat(plan.artifact_paths(bundle)["base_qcow2"])
    if observed["base"] is None or base is None or _identity(base) != observed["base"]:
        reasons.add("backing base identity differs or is unreadable")
    for role in ROLES:
        row = observed["roles"].get(role, {})
        path = f"{policy.runtime_root}/{nonce}/{role}/{plan.MEDIA[0]}"
        present = row.get("listed") and row.get("overlay") not in (None,)
        if not row.get("listed"):
            reasons.add(f"{role} overlay was not observed")
        if row.get("overlay") == "unexpected" or row.get("chain_ok") is False:
            reasons.add(f"{role} overlay chain or file type unproven")
        if present and row.get("chain_ok") is not True:
            reasons.add(f"{role} overlay chain unproven")
        gone = _lstat(path) is None
        if not gone:
            reasons.add(f"{role} overlay still exists")
        facts["roles"][role] = {"present_before": bool(present), "chain_validated": row.get("chain_ok"),
                                "removed": gone}
    facts["backing_identity_unchanged"] = not any("backing base" in item for item in reasons)
    return _verdict(reasons, **facts)


def _temp_storage(nonce, units, policy, observed):
    reasons, tree = set(), f"{policy.runtime_root}/{nonce}"
    gone = _lstat(tree) is None
    if not gone:
        reasons.add("run tree still exists")
    leftovers = []
    for root in policy.tmp_roots:
        try:
            names = os.listdir(root)
        except FileNotFoundError:
            continue
        except OSError:
            reasons.add("host temporary directory unreadable")
            continue
        leftovers += [name for name in names if any(f"-{units[role][0]}-" in name for role in ROLES)]
    if leftovers:
        reasons.add("unit private temporary storage remains")
    confined = type(observed) is dict and type(observed.get("private_tmp")) is dict \
        and set(observed["private_tmp"]) == set(ROLES) and all(v is True for v in observed["private_tmp"].values())
    if not confined:      # a leftover-name scan is never proof; the units must be read back as PrivateTmp-confined
        reasons.add("unit private temporary storage confinement is unproven")
    return _verdict(reasons, run_tree_removed=gone, private_tmp_leftovers=len(leftovers), private_tmp_confined=confined)


def _snapshots(nonce, observed, policy):
    reasons = set()
    if observed is None:
        return _row("uncertain", ["snapshots were not observed"], argv_snapshot_free=None)
    if observed["argv_snapshot_free"] is not True:
        reasons.add("snapshot-free canonical invocation unproven")
    for role in ROLES:
        row = observed["roles"].get(role, {})
        if not row.get("listed"):
            reasons.add(f"{role} snapshot state was not observed")
        if row.get("internal_snapshots") not in (None, 0):
            reasons.add(f"{role} overlay carries internal snapshots")
        if row.get("overlay") not in (None, "unexpected") and row.get("internal_snapshots") is None:
            reasons.add(f"{role} snapshot listing unproven")
        if any(name.endswith((".vmstate", ".snap", ".sav")) for name in row.get("unexpected", ())):
            reasons.add(f"{role} snapshot artefact present")
    if _lstat(f"{policy.runtime_root}/{nonce}") is not None:
        reasons.add("run tree still exists")
    return _verdict(reasons, argv_snapshot_free=observed["argv_snapshot_free"])


def _wipe_ok(record, name, before):
    """A wipe record is positive evidence only if it names the medium, has bytes, and its readback digest is the digest of
    exactly `size` zero bytes (recomputed here, never trusted from the record); for a medium observed before removal the
    wiped inode must be the observed one."""
    if type(record) is not dict or set(record) != {"name", "size", "inode", "readback_sha256", "zero_sha256"} \
            or record["name"] != name or type(record["size"]) is not int or not 0 < record["size"] <= 1 << 31 \
            or type(record["inode"]) is not list or len(record["inode"]) != 2:
        return False
    zero = _zero_digest(record["size"])
    if record["readback_sha256"] != zero or record["zero_sha256"] != zero:
        return False
    if type(before) is list:
        return record["inode"] == before[:2] and record["size"] == before[2]
    return before is None


def _zero_digest(size):
    digest, left = sha256(), size
    while left > 0:
        step = min(left, 65536)
        digest.update(b"\x00" * step)
        left -= step
    return digest.hexdigest()


def _credential_media(nonce, observed, wipes, policy):
    reasons, facts = set(), {"roles": {}}
    if observed is None:
        return _row("uncertain", ["credential media were not observed"], roles={})
    wipes = wipes if type(wipes) is dict else {}
    for role in ROLES:
        row = observed["roles"].get(role, {})
        creds = row.get("credential", {})
        if not row.get("listed") or set(creds) != CREDENTIAL_NAMES:
            reasons.add(f"{role} credential media were not observed")
            continue
        entry = {}
        for name in sorted(CREDENTIAL_NAMES):
            before = creds[name]
            path = f"{policy.runtime_root}/{nonce}/{role}/" + ("" if name == plan.MEDIA[1] else "control/") + name
            absent = _lstat(path) is None
            if before == "unexpected":
                reasons.add(f"{role} {name} is not a regular file")
            if not absent:
                reasons.add(f"{role} {name} still exists")
            record = wipes.get(f"{role}/{name}")
            wiped = before != "unexpected" and _wipe_ok(record, name, before)
            if name == plan.MEDIA[1] and before is None:
                wiped = False                  # the credential medium always exists; a never-seen one is not "clean"
            if not wiped:      # absence is never proof: every credential medium needs its own zeroed-readback record
                reasons.add(f"{role} {name} has no valid wipe record")
            entry[name] = {"present_before": before not in (None,), "zeroized_before_unlink": wiped,
                           "absent_after": absent,
                           "wipe_size": record["size"] if wiped else 0,
                           "readback_zero_sha256": record["readback_sha256"] if wiped else ""}
        facts["roles"][role] = entry
    return _verdict(reasons, **facts)


def _persistent_copies(nonce, observed, policy):
    """Persistent storage evidence without any file-name test: the only writable store the run owns is the run tree, which
    must be proven tmpfs, swap-free and removed; core dumps must be disabled; and the crash directories must hold no entry
    that was not already there before the run's observation (content-independent identity diff)."""
    reasons = set()
    if observed is None:
        return _row("uncertain", ["storage was not observed"], roots_scanned=0)
    if observed["tmpfs"] is not True:
        reasons.add("run tree is not proven to be tmpfs")
    if observed.get("swap_off") is not True:
        reasons.add("host swap is not proven off for the memory-backed run tree")
    if observed["dumps_disabled"] is not True:
        reasons.add("core dumps are not proven disabled")
    scanned = 1
    for crash, before in sorted(observed.get("crash", {}).items()):
        try:
            names = os.listdir(crash)
        except FileNotFoundError:
            names = []
        except OSError:
            reasons.add("a crash directory is unreadable")
            continue
        if before is None:
            reasons.add("a crash directory was unreadable before the run")
            continue
        scanned += 1
        if set(names) - set(before):
            reasons.add("a crash or core artefact appeared during the run")
    if not observed.get("crash") and policy.crash_dirs:
        reasons.add("crash directories were not observed")
    return _verdict(reasons, roots_scanned=scanned, tmpfs=observed["tmpfs"], swap_off=observed.get("swap_off"),
                    dumps_disabled=observed["dumps_disabled"])


def collect(*, nonce, bundle, units, readback, observed, zeroized=(), binding_zeroized=None, wipes=None,
            policy=Policy()):
    """One credential-free record. `status` is "removed" only when all six witnesses are. Never raises.

    `wipes` maps "<role>/<medium>" to the wipe record `cleanup.zeroize` returned. `zeroized` and `binding_zeroized` are
    legacy boolean claims and are NOT evidence any more (accepted and ignored)."""
    checks = {
        "processes": lambda: _processes(nonce, units, policy, readback),
        "overlays": lambda: _overlays(nonce, bundle, observed, policy),
        "temp_storage": lambda: _temp_storage(nonce, units, policy, observed),
        "snapshots": lambda: _snapshots(nonce, observed, policy),
        "credential_media": lambda: _credential_media(nonce, observed, wipes, policy),
        "persistent_copies": lambda: _persistent_copies(nonce, observed, policy),
    }
    witnesses = {}
    for name in WITNESSES:
        try:
            witnesses[name] = checks[name]()
        except Exception:
            witnesses[name] = _row("uncertain", ["witness could not be evaluated"])
    if observed is not None:
        for message in observed.get("errors", ()):
            row = witnesses["overlays"]
            row["reasons"] = sorted({*row["reasons"], message})
            row["state"] = "uncertain"
    record = {"version": VERSION, "nonce": nonce if hex_value(nonce, 32) else "invalid", "witnesses": witnesses,
              "status": "removed" if all(item["state"] == "removed" for item in witnesses.values()) else "uncertain"}
    if provision.scan_for_credentials(canonical(record).decode("ascii"), hashes=False):
        record = {"version": VERSION, "nonce": record["nonce"], "status": "uncertain",
                  "witnesses": {name: _row("uncertain", ["record withheld"]) for name in WITNESSES}}
    return record
