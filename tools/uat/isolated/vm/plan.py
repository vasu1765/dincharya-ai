"""Canonical Profile B service and QEMU templates."""

import json
from pathlib import PurePosixPath
import re

from . import (COMMON_LOCK, ENVIRONMENT, INSTALL, PORT, PROFILE, ROLES, RUNTIME, STORE,
               VIRTUAL, digest, hex_value, public_ipv4, require)

ARTIFACT_FILES = {
    "base_qcow2": "base.qcow2",
    "input_image": "input.raw",
    "qemu": "qemu-system-x86_64",
    "qemu_img": "qemu-img",
    "libslirp": "libslirp.so",
    "wheelhouse": "wheelhouse.tar",
    "bootstrap": "bootstrap.tar",
    "deny_pins": "deny-pins.json",
}
ARTIFACT_ROOT = f"{INSTALL}/artifacts"
MEDIA = ("root.qcow2", "credential.raw", "evidence.raw")
_CONTROL = "org.dincharya.l2r.control"
# Per-run channel binding (role, nonce, role-derived key). Delivered as a systemd
# credential through QEMU fw_cfg from a host file, never on argv and never on
# the Telegram credential disk; imported by systemd (>= 252) at guest boot.
RUN_BINDING = "dincharya-l2r-binding"
FW_CFG_BINDING = f"opt/io.systemd.credentials/{RUN_BINDING}"
BINDING_FILE = "control/binding.json"
# The credential-free probe guest of one role lives in its own subtree of the role directory: its own media, its own
# per-probe binding, its own launch record and its own control socket, so the real boot's paths (and the stale-socket
# rule applied to them) never see it. Removed, zeroized and witnessed before the real boot proceeds.
PROBE_DIR = "probe"
CONNECTOR = f"{INSTALL}/bin/connector"
LAUNCHER = f"{INSTALL}/bin/vmhost"
MEMORY_MIB = 1536
CPUS = 2
ROLE_LIMITS = {"TasksMax": 64, "MemoryMax": 2 * 1024**3, "MemorySwapMax": 0,
               "LimitNOFILE": 256, "LimitNPROC": 64}


def artifact_paths(bundle):
    require(hex_value(bundle, 64), "invalid immutable bundle identifier")
    return {name: f"{ARTIFACT_ROOT}/{bundle}/{file}" for name, file in ARTIFACT_FILES.items()}


def runtime_path(nonce, role):
    require(hex_value(nonce, 32) and role in ROLES, "invalid run or role")
    return f"{RUNTIME}/{nonce}/{role}"


def _block(name, filename, driver, *, read_only=False, backing=None):
    value = {"driver": driver, "node-name": name, "read-only": read_only,
             "file": {"driver": "file", "filename": filename}}
    if driver == "qcow2":
        value["backing"] = backing
    return ["-blockdev", json.dumps(value, sort_keys=True, separators=(",", ":"))]


def qemu_argv(role, *, nonce, bundle, pin, probe=False):
    """Both roles use one explicit drive chain and one independent cmd: forward. `probe=True` is the credential-free
    probe guest: the same invocation rooted at `<role>/probe`, so media, binding, launch record and socket are its own."""
    root = runtime_path(nonce, role) + (f"/{PROBE_DIR}" if probe else "")
    paths = artifact_paths(bundle)
    address = public_ipv4(pin)
    virtual = VIRTUAL[role]
    argv = [
        paths["qemu"], "-nodefaults", "-no-user-config", "-no-reboot",
        "-machine", "q35", "-accel", "kvm", "-cpu", "host", "-smp", str(CPUS),
        "-m", str(MEMORY_MIB), "-rtc", "base=utc,clock=host,driftfix=none",
        "-display", "none", "-monitor", "none", "-serial", "none", "-parallel", "none",
        "-netdev", f"user,id=egress,restrict=on,ipv6=off,guestfwd=tcp:{virtual}:{PORT}"
        f"-cmd:{CONNECTOR} {address} {nonce} {role}",
        "-device", "virtio-net-pci,netdev=egress",
        "-device", "virtio-serial-pci,id=control",
        "-chardev", f"socket,id=guest-control,path={root}/control/agent.sock,server=on,wait=off",
        "-device", f"virtserialport,bus=control.0,chardev=guest-control,name={_CONTROL}",
        "-fw_cfg", f"name={FW_CFG_BINDING},file={root}/{BINDING_FILE}",
        *_block("base", paths["base_qcow2"], "qcow2", read_only=True),
        *_block("overlay", f"{root}/{MEDIA[0]}", "qcow2", backing="base"),
        *_block("input", paths["input_image"], "raw", read_only=True),
        *_block("credential", f"{root}/{MEDIA[1]}", "raw", read_only=True),
        *_block("evidence", f"{root}/{MEDIA[2]}", "raw"),
    ]
    for index, name in enumerate(("overlay", "input", "credential", "evidence")):
        argv.extend(("-device", f"virtio-blk-pci,drive={name},serial=l2r-{index}-{name}"))
    return argv


def validate_argv(argv, role, **bindings):
    require(type(argv) is list and argv == qemu_argv(role, **bindings), "noncanonical QEMU invocation")


# The role supervisor is the only ExecStart. It starts probe and live boots in
# the same service invocation once the entry point has passed independent review.
_SHARED = """[Service]
Type=exec
NoNewPrivileges=yes
CapabilityBoundingSet=
AmbientCapabilities=
ProtectSystem=strict
ProtectHome=yes
ProtectClock=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectKernelLogs=yes
ProtectControlGroups=yes
PrivateTmp=yes
PrivateMounts=yes
RestrictSUIDSGID=yes
LockPersonality=yes
UMask=0077
DevicePolicy=closed
IPAddressDeny=any
KillMode=control-group
SendSIGKILL=yes
TimeoutStopSec=15s
Restart=no
LimitCORE=0
StandardInput=null
StandardOutput=null
StandardError=null
FileDescriptorStoreMax=0
UnsetEnvironment=LISTEN_PID LISTEN_FDS LISTEN_FDNAMES NOTIFY_SOCKET DBUS_SESSION_BUS_ADDRESS DBUS_SYSTEM_BUS_ADDRESS WSL_INTEROP WSLENV SSH_AUTH_SOCK HTTP_PROXY HTTPS_PROXY ALL_PROXY NO_PROXY http_proxy https_proxy all_proxy no_proxy PYTHONPATH PYTHONHOME LD_PRELOAD LD_LIBRARY_PATH
InaccessiblePaths=-/mnt -/init -/var/lib/docker -/var/lib/containerd -/run/docker.sock -/run/containerd -/run/user -/run/WSL
"""


def render_units(pins):
    require(type(pins) is dict and set(pins) == set(ROLES), "both endpoint pins are required")
    addresses = {role: public_ipv4(pins[role]) for role in ROLES}
    require(len(set(addresses.values())) == len(ROLES), "endpoint pins must be distinct")
    runtime_max = max(ENVIRONMENT["run_seconds"].values())
    units = {
        "dincharya-l2@.service": (
            "[Unit]\nDescription=Owner admission for Dincharya Profile B\n"
            f"{_SHARED}"
            "User=root\nCapabilityBoundingSet=CAP_CHOWN CAP_DAC_OVERRIDE\n"
            "RestrictAddressFamilies=AF_UNIX\nPrivateNetwork=yes\n"
            f"ReadWritePaths={STORE} {RUNTIME}\n"
            f"RuntimeMaxSec={runtime_max}\nExecStart={LAUNCHER} --approval %i\n"
        )
    }
    for role in ROLES:
        root = f"{RUNTIME}/%i/{role}"
        units[f"dincharya-l2-{role}@.service"] = (
            f"[Unit]\nDescription=Dincharya Profile B {role} guest\n"
            f"{_SHARED}"
            + "".join(f"{name}={value}\n" for name, value in ROLE_LIMITS.items())
            + f"User=dincharya-l2-{role}\nGroup=dincharya-l2-{role}\nSupplementaryGroups=kvm\n"
            f"IPAddressAllow={addresses[role]}/32\nRestrictAddressFamilies=AF_UNIX AF_INET\n"
            "DeviceAllow=/dev/kvm rw\nTemporaryFileSystem=/run:ro\n"
            f"BindPaths={root}\nReadWritePaths={root}\n"
            "InaccessiblePaths=-/var/run/dbus -/var/run/docker.sock -/var/run/podman -/var/lib/dincharya-uat-vm\n"
            f"RuntimeMaxSec={runtime_max}\nExecStart={LAUNCHER} --role {role} --run %i\n"
        )
    return units


def template_digest(pins=None):
    """Unbound policy pin by default, or exact rendered-service/argv pin."""
    # Documentation addresses are intentionally excluded by public_ipv4. Render
    # against fixed structural exemplars and replace them before hashing.
    examples = {"app": "8.8.8.8", "client": "1.1.1.1"} if pins is None else pins
    units = render_units(examples)
    argv = {role: qemu_argv(role, nonce="0" * 32, bundle="0" * 64, pin=examples[role]) for role in ROLES}
    for role in ROLES:
        name = f"dincharya-l2-{role}@.service"
        if pins is None:
            replacement = f"<{role}-ipv4>"
            units[name] = units[name].replace(examples[role], replacement)
            argv[role] = [value.replace(examples[role], replacement) for value in argv[role]]
    return digest({"profile": PROFILE, "units": units, "argv": argv, "limits": ENVIRONMENT,
                   "cross_profile_lock": f"{STORE}/{COMMON_LOCK}"})


def media_components(value):
    """Reject path traversal, expansion and special QEMU filename characters."""
    require(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*", value),
            "invalid relative pathname")
    parts = value.split("/")
    require(all(part not in {".", ".."} for part in parts) and str(PurePosixPath(value)) == value,
            "invalid relative pathname")
    return parts


def validate_qcow_chain(chain, *, nonce, role, bundle, probe=False):
    """Readback from pinned qemu-img, for a fresh overlay and its standalone base."""
    base = artifact_paths(bundle)["base_qcow2"]
    overlay = f"{runtime_path(nonce, role)}{'/' + PROBE_DIR if probe else ''}/{MEDIA[0]}"
    require(type(chain) is list and len(chain) == 2, "unexpected backing chain")
    for row, path in zip(chain, (overlay, base), strict=True):
        require(type(row) is dict and row.get("filename") == path and row.get("format") == "qcow2",
                "incorrect overlay or base format")
        data = row.get("format-specific", {}).get("data", {})
        require(type(data) is dict and "data-file" not in row and "data-file" not in data
                and not data.get("corrupt", False), "invalid qcow2 chain metadata")
    keys = ("backing-filename", "full-backing-filename", "backing-filename-format")
    require(tuple(chain[0].get(key) for key in keys) == (base, base, "qcow2")
            and not any(key in chain[1] for key in keys), "chain must have exactly the pinned standalone base")
