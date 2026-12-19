"""Owner-run provisioning models for the Profile B guests, identities and boundaries.

Offline logic only. Nothing here opens a network, starts a VM, runs systemd or reads a credential. All
commands go through an injected runner and all file writes through an injected file system, so the same
code is exercised by mocks in tests and by the owner on the native host. Mocked evidence never satisfies
Level 2: the native readbacks named below must be produced by the owner-run procedure.
"""

from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat

from . import (CONNECTOR_LIMIT, ENVIRONMENT, PORT, ROLES, VIRTUAL, Refused, canonical, hex_value,
               public_ipv4, require)
from .custody import FIELDS
from .botapi_forwarder import BRIDGE_PATH, CA_PATH, FORWARDER_USER, RUNTIME_DIR as BOTAPI_RUNTIME
from .plan import CONNECTOR, INSTALL, LAUNCHER, MEDIA, ROLE_LIMITS, RUN_BINDING, qemu_argv, render_units, runtime_path
from ..telegram.config import BOT_USERNAME
from ..telegram.credentials import API_HASH, BOT_URL, FIXTURE_IDS, TOKEN_ANYWHERE

# --------------------------------------------------------------------------------------------------------
# 2. Dedicated test-bot and test-user configuration (no credential values, references only)
# --------------------------------------------------------------------------------------------------------

IDENTITY_KEYS = {"version", "bot_id", "bot_username", "test_user_id", "api_id", "bot_api_host",
                 "mtproto_dc", "bot_api_ipv4", "mtproto_ipv4", "credential_disks"}
BOT_API_HOST = "api.telegram.org"
PERSONAL_MARKERS = ("personal", "prod", "private", "owner", "main", "real")
USERNAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{3,30}[Bb][Oo][Tt]")
# Credential disks are named by role. They are references to per-role media, never values.
CREDENTIAL_DISKS = {role: {"media": MEDIA[1], "fields": [name for name, _ in FIELDS[role]]} for role in ROLES}
SECRET_LIKE = re.compile(r"(?i)token|secret|hash|session|password|passwd|private|api[_-]?key")
MAX_ID = 2**52


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate JSON member")
        result[key] = value
    return result


def _loads(raw):
    require(type(raw) is bytes and 0 < len(raw) <= 16384, "invalid identity configuration size")
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs,
                           parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
    except (UnicodeError, ValueError, RecursionError):
        raise Refused("invalid identity configuration JSON") from None
    require(type(value) is dict, "identity configuration must be an object")
    return value


def scan_for_credentials(*values, hashes=True):
    """True when any text looks like a Telegram credential. Used on configs, argv, units and logs.

    `hashes=False` skips the bare 32-hex API-hash shape, for argv and environments where the
    32-hex run nonce is legitimate.
    """
    for value in values:
        text = value if isinstance(value, str) else json.dumps(value, sort_keys=True, default=str)
        if TOKEN_ANYWHERE.search(text) or BOT_URL.search(text) or (hashes and API_HASH.search(text)):
            return True
    return False


def _deny(deny):
    require(type(deny) is dict and set(deny) >= {"bot_ids", "user_ids"} and set(deny) <= {"bot_ids", "user_ids", "bot_usernames"},
            "owner deny pins are required")
    for key in ("bot_ids", "user_ids"):
        require(type(deny[key]) is list and deny[key] and all(type(v) is int and v > 0 for v in deny[key]),
                "owner deny pins are malformed")
    names = deny.get("bot_usernames", [])
    require(type(names) is list and all(isinstance(n, str) for n in names), "owner deny pins are malformed")
    return set(deny["bot_ids"]), set(deny["user_ids"]), {n.lower() for n in names}


@dataclass(frozen=True)
class IdentityConfig:
    bot_id: int
    bot_username: str
    test_user_id: int
    api_id: int
    bot_api_host: str
    mtproto_dc: int
    bot_api_ipv4: str
    mtproto_ipv4: str

    def grant_fragments(self):
        """The exact binding sections the owner record must carry (`admission.verify_record`)."""
        return {"identities": {"bot_id": self.bot_id, "test_user_id": self.test_user_id},
                "endpoints": {"bot_api_ipv4": self.bot_api_ipv4, "mtproto_ipv4": self.mtproto_ipv4,
                              "mtproto_dc": self.mtproto_dc, "port": PORT}}

    def endpoint_pins(self):
        return {"app": self.bot_api_ipv4, "client": self.mtproto_ipv4}


def parse_identity_config(raw, deny):
    """Strict schema. Unknown or secret-like members, personal identities and credential values are refused."""
    value = _loads(raw)
    require(not any(SECRET_LIKE.search(key) for key in value if key != "credential_disks"),
            "identity configuration must not name credential values")
    require(set(value) == IDENTITY_KEYS and type(value["version"]) is int and value["version"] == 1,
            "identity configuration members differ from the schema")
    require(not scan_for_credentials(raw.decode("utf-8")), "identity configuration contains a credential value")
    bot_ids, user_ids, names = _deny(deny)
    ids = {key: value[key] for key in ("bot_id", "test_user_id", "api_id")}
    require(all(type(v) is int and 0 < v < MAX_ID for v in ids.values()), "identity numbers out of range")
    require(ids["api_id"] < 2**31 and ids["bot_id"] != ids["test_user_id"], "identity numbers are inconsistent")
    require(not ({ids["bot_id"], ids["test_user_id"]} & FIXTURE_IDS), "fixture identities are never live pins")
    require(not ({ids["bot_id"], ids["test_user_id"]} & (bot_ids | user_ids)),
            "a pinned identity is on the personal/production deny list")
    username = value["bot_username"]
    require(isinstance(username, str) and USERNAME.fullmatch(username) and username == BOT_USERNAME
            and not any(marker in username.lower() for marker in PERSONAL_MARKERS)
            and username.lower() not in names, "bot username is not the dedicated test bot")
    require(value["bot_api_host"] == BOT_API_HOST, "Bot API host differs from the pinned domain")
    dc = value["mtproto_dc"]
    require(type(dc) is int and 1 <= dc <= 5, "MTProto DC outside 1..5")
    bot_ip, dc_ip = public_ipv4(value["bot_api_ipv4"]), public_ipv4(value["mtproto_ipv4"])
    require(bot_ip != dc_ip, "endpoint pins must be distinct")
    require(value["credential_disks"] == CREDENTIAL_DISKS, "credential disks must be per-role references")
    return IdentityConfig(ids["bot_id"], username, ids["test_user_id"], ids["api_id"], BOT_API_HOST, dc,
                          bot_ip, dc_ip)


def render_identity_config(config):
    """Canonical owner template. Contains identifiers and references only."""
    return canonical({"version": 1, "bot_id": config.bot_id, "bot_username": config.bot_username,
                      "test_user_id": config.test_user_id, "api_id": config.api_id,
                      "bot_api_host": config.bot_api_host, "mtproto_dc": config.mtproto_dc,
                      "bot_api_ipv4": config.bot_api_ipv4, "mtproto_ipv4": config.mtproto_ipv4,
                      "credential_disks": CREDENTIAL_DISKS})


# --------------------------------------------------------------------------------------------------------
# 3. Separation of application and client credentials
# --------------------------------------------------------------------------------------------------------

DISK_SERIAL = "l2r-2-credential"  # qemu_argv serial for the credential drive (index 2)
FIELD_WORDS = {"app": ("bot-token", "bot.token", "bot_token"),
               "client": ("mtproto-session", "mtproto-api", "mtproto", "api_hash", "session")}


def credential_plan(nonce):
    """Per-role credential disk references: own media file, own fields, own guest device."""
    return {role: {"disk": f"{runtime_path(nonce, role)}/{MEDIA[1]}", "serial": DISK_SERIAL,
                   "fields": [name for name, _ in FIELDS[role]], "guest_device": GUEST_CREDENTIAL_DEVICE,
                   "zeroize_then_unlink": True}
            for role in ROLES}


def validate_credential_separation(nonce, *, bundle, pins, guest_files=None):
    """Prove neither role's plan, unit, argv or guest files can reference the other's credential."""
    plan = credential_plan(nonce)
    require(plan["app"]["disk"] != plan["client"]["disk"], "credential disks alias")
    app_fields, client_fields = set(plan["app"]["fields"]), set(plan["client"]["fields"])
    require(app_fields == {"bot-token"} and not app_fields & client_fields and client_fields
            and "bot-token" not in client_fields, "application and client credential sets overlap")
    units = render_units(pins)
    for role, other in zip(ROLES, reversed(ROLES), strict=True):
        argv = qemu_argv(role, nonce=nonce, bundle=bundle, pin=pins[role])
        joined = "\0".join(argv)
        require(runtime_path(nonce, other) not in joined, "argv references the other role's media")
        require(plan[other]["disk"] not in joined and not scan_for_credentials(argv, hashes=False), "argv carries a credential")
        unit = units[f"dincharya-l2-{role}@.service"]
        require(f"/{other}" not in unit.replace(f"{INSTALL}/", "") and not scan_for_credentials(unit, hashes=False),
                "unit references the other role's media")
    for role, files in (guest_files or {}).items():
        require(role in ROLES, "unknown guest role")
        other = ROLES[1 - ROLES.index(role)]
        for entry in files:
            text = entry.content
            require(not scan_for_credentials(text), "guest file carries a credential value")
            lowered = text.lower()
            require(not any(word in lowered for word in FIELD_WORDS[other]),
                    "guest file references the other role's credential")
    return True


def zeroization_plan(nonce):
    """Ordered, per-role removal. Each step is verified by readback in `cleanup.cleanup_profile`."""
    return {role: ["stop-role-unit", "verify-qemu-and-connector-exit", "overwrite-zero-credential-media",
                   "overwrite-zero-run-binding", "fsync", "unlink-credential-media", "unlink-run-binding",
                   "remove-role-tree", "verify-absent"] for role in ROLES}


def assert_host_clean(environ, argv):
    """Host processes never carry credentials in argv or environment."""
    require(not scan_for_credentials(list(argv), dict(environ), hashes=False), "credential material in host argv or environment")
    require(not any(SECRET_LIKE.search(name) for name in environ), "credential-like host environment variable")


# --------------------------------------------------------------------------------------------------------
# 4. Restricted network and privilege boundary: unit readback and over-limit probe plan
# --------------------------------------------------------------------------------------------------------

def parse_unit(text):
    values = {}
    for line in text.splitlines():
        if "=" in line and not line.startswith(("[", "#")):
            key, _, value = line.partition("=")
            values.setdefault(key, []).append(value)
    return {key: " ".join(items) for key, items in values.items()}


def parse_show(text):
    """`systemctl show` KEY=VALUE output. A repeated key is a refusal (fail closed)."""
    result = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        key, sep, value = line.partition("=")
        require(sep == "=" and key and key not in result, "ambiguous systemctl readback")
        result[key] = value
    return result


def _yes(value):
    return value in ("yes", "true", "1", "on")


def _ip_set(value):
    return {item for item in value.split()}


def parse_exec(value):
    """The one command of a `systemctl show` ExecStart-like property as `(path, argv)`. Zero or several commands, a missing
    `path` or `argv[]`, or a path that is not `argv[0]` is a refusal. Arguments never contain a space in the reviewed units."""
    blocks = re.findall(r"\{([^{}]*)\}", value)
    require(len(blocks) == 1 and value.strip().startswith("{") and value.strip().endswith("}"),
            "exactly one effective command is required")
    fields = {}
    for part in blocks[0].strip().split(" ; "):
        key, sep, item = part.strip().partition("=")
        require(sep == "=" and key and key not in fields, "ambiguous effective command")
        fields[key] = item
    require("path" in fields and "argv[]" in fields, "effective command omits path or argv")
    argv = fields["argv[]"].split()
    require(argv and argv[0] == fields["path"], "effective command path differs from argv[0]")
    return fields["path"], argv


def verify_effective_unit(state, *, fragment, argv):
    """The effective configuration of one unit: its complete ExecStart argv, no other command hooks, an empty environment,
    no environment file and no drop-in, and the exact fragment the installer wrote."""
    for key in ("ExecStartPre", "ExecStartPost", "ExecStop", "ExecStopPost", "ExecReload", "ExecCondition"):
        require(state.get(key, "").strip() == "", f"unreviewed {key}")
    require("ExecStart" in state and parse_exec(state["ExecStart"])[1] == list(argv), "unexpected ExecStart argv")
    for key in ("Environment", "EnvironmentFiles", "DropInPaths"):
        require(key in state and state[key].strip() == "", f"unit {key} is not empty")
    require(state.get("FragmentPath") == fragment, "unit fragment differs from the installed plan")


def verify_unit_readback(role, show, pins):
    """Compare `systemctl show` for the instantiated role unit with the reviewed plan. Fail closed. The effective ExecStart is
    the complete reviewed argv (supervisor, role, this instance), not a substring."""
    require(role in ROLES, "invalid role")
    state = parse_show(show) if isinstance(show, str) else None
    require(state is not None, "systemctl readback required")
    want = parse_unit(render_units(pins)[f"dincharya-l2-{role}@.service"])
    pin = pins[role]

    def get(key):
        require(key in state, f"readback omits {key}")
        return state[key]

    for key in ("User", "Group", "ProtectSystem", "ProtectHome", "DevicePolicy", "KillMode", "Restart"):
        require(get(key) == want[key] or (key == "ProtectHome" and _yes(get(key)) and _yes(want[key])),
                f"unit {key} differs from plan")
    for key in ("NoNewPrivileges", "PrivateTmp", "PrivateMounts", "RestrictSUIDSGID", "LockPersonality"):
        require(_yes(get(key)) and _yes(want[key]), f"unit {key} differs from plan")
    require(get("CapabilityBoundingSet").strip() == "" and get("AmbientCapabilities").strip() == "",
            "capabilities are not empty")
    require(_ip_set(get("IPAddressDeny")) in ({"any"}, {"0.0.0.0/0", "::/0"}), "IPAddressDeny is not any")
    require(_ip_set(get("IPAddressAllow")) in ({pin}, {f"{pin}/32"}), "IPAddressAllow is not the exact pin")
    require(_ip_set(get("RestrictAddressFamilies")) == set(want["RestrictAddressFamilies"].split()),
            "address families differ from plan")
    for key, limit in ROLE_LIMITS.items():
        require(get(key) == str(limit), f"unit {key} differs from plan")
    require(get("LimitCORE") in ("0", "0:0") or get("LimitCORE") == "0", "core dumps not disabled")
    unit = re.fullmatch(rf"dincharya-l2-{role}@([0-9a-f]{{32}})\.service", get("Id"))
    require(unit is not None, "unit instance differs")
    verify_effective_unit(state, fragment=f"/etc/systemd/system/dincharya-l2-{role}@.service",
                          argv=[LAUNCHER, "--role", role, "--run", unit.group(1)])
    return {"role": role, "verified": sorted({*ROLE_LIMITS, "IPAddressAllow", "IPAddressDeny", "User",
                                               "NoNewPrivileges", "CapabilityBoundingSet", "ProtectSystem"})}


def over_limit_plan(role):
    """Native probe steps that must be refused. Offline code only specifies and verifies their report."""
    require(role in ROLES, "invalid role")
    steps = [
        {"name": "tasks", "limit": ROLE_LIMITS["TasksMax"], "attempt": ROLE_LIMITS["TasksMax"] + 1,
         "expect": "denied", "witness": "fork-eagain"},
        {"name": "nofile", "limit": ROLE_LIMITS["LimitNOFILE"], "attempt": ROLE_LIMITS["LimitNOFILE"] + 1,
         "expect": "denied", "witness": "emfile"},
        {"name": "nproc", "limit": ROLE_LIMITS["LimitNPROC"], "attempt": ROLE_LIMITS["LimitNPROC"] + 1,
         "expect": "denied", "witness": "fork-eagain"},
        {"name": "memory", "limit": ROLE_LIMITS["MemoryMax"], "attempt": ROLE_LIMITS["MemoryMax"] + 1,
         "expect": "denied", "witness": "cgroup-oom-kill-no-swap"},
        {"name": "streams", "limit": CONNECTOR_LIMIT, "attempt": CONNECTOR_LIMIT + 1,
         "expect": "denied", "witness": "connector-slot-refused"},
    ]
    return {"role": role, "steps": steps, "swap_max_readback": 0,
            "persistent_stream": {"seconds": ENVIRONMENT["stream_seconds"], "bytes": ENVIRONMENT["stream_bytes"],
                                  "reconnect_get_difference": "NATIVE-ONLY"}}


def verify_over_limit(role, report):
    plan = over_limit_plan(role)
    require(type(report) is dict and set(report) == {"role", "steps", "swap_max", "unit_survived"}
            and report["role"] == role and report["swap_max"] == 0 and report["unit_survived"] is True,
            "over-limit report incomplete")
    rows = report["steps"]
    require(type(rows) is list and len(rows) == len(plan["steps"]), "over-limit report incomplete")
    for want, row in zip(plan["steps"], rows, strict=True):
        require(type(row) is dict and set(row) == {"name", "attempt", "outcome", "witness"}
                and row["name"] == want["name"] and row["attempt"] == want["attempt"]
                and row["outcome"] == "denied" and row["witness"] == want["witness"],
                "over-limit probe was not refused")
    return True


# --------------------------------------------------------------------------------------------------------
# 1. Deterministic guest and host provisioning
# --------------------------------------------------------------------------------------------------------

GUEST_ROOT = "/opt/dincharya-uat-vm-guest"
GUEST_INPUT = "/opt/dincharya-uat-input"
GUEST_CONFIG = "/etc/dincharya-l2/agent.json"
GUEST_CREDENTIAL_DEVICE = "/dev/dincharya-l2/credential"
GUEST_CONTROL_DEVICE = "/dev/dincharya-l2/control"
STAGE_DIR = "/run/dincharya-l2-credential"
EVIDENCE_LOGIN = "dincharya_l2_evidence_ro"
EVIDENCE_SOCKET_DIR = "/var/run/postgresql"
EVIDENCE_DATABASE = "dincharya_personal_candidate"
AGENT_USER, WORKER_USER = "dincharya-l2-agent", "dincharya-l2-worker"
GUARD_SOCKET = "/run/dincharya-l2-guard.sock"                      # guest_guard.SOCKET_PATH (asserted equal by the tests)
AGENT_RUNTIME = BRIDGE_PATH.rsplit("/", 1)[0]
LOOPBACK = "127.0.0.1"
CONTROL_PORT = "org.dincharya.l2r.control"
GUEST_LIMITS = {"TasksMax": 32, "MemoryMax": 512 * 1024**2, "MemorySwapMax": 0, "LimitNOFILE": 128,
                "LimitNPROC": 32}
MASKS = ("ssh.service", "sshd.service", "ssh.socket", "getty@.service", "serial-getty@.service",
         "console-getty.service", "systemd-timesyncd.service", "systemd-time-wait-sync.service",
         "chrony.service", "chronyd.service", "ntp.service", "qemu-guest-agent.service", "swap.target",
         "sleep.target", "suspend.target", "hibernate.target", "hybrid-sleep.target",
         "cloud-init.service", "cloud-init-local.service")


@dataclass(frozen=True)
class FileSpec:
    path: str
    mode: int
    owner: str
    group: str
    content: str

    def digest(self):
        return sha256(self.content.encode("utf-8")).hexdigest()


def _service(lines):
    return "".join(f"{line}\n" for line in lines)


_GUEST_HARDENING = (
    "Type=exec", "NoNewPrivileges=yes", "CapabilityBoundingSet=", "AmbientCapabilities=",
    "ProtectSystem=strict", "ProtectHome=yes", "PrivateTmp=yes", "ProtectClock=yes",
    "ProtectKernelTunables=yes", "ProtectKernelModules=yes", "ProtectKernelLogs=yes",
    "ProtectControlGroups=yes", "RestrictSUIDSGID=yes", "RestrictNamespaces=yes", "LockPersonality=yes",
    "MemoryDenyWriteExecute=no", "UMask=0077", "LimitCORE=0", "Restart=no", "KillMode=control-group",
    "StandardInput=null", "StandardOutput=null", "StandardError=null", "DevicePolicy=closed",
    "SystemCallArchitectures=native",
)


# The reviewed live Telegram worker is `dincharya.daily_live` (the owner-provisioned release: real `DailyTelegram` over httpx,
# bot token from `<root>/bot.key`). `dincharya.personal_service --recorded` is NOT a Telegram worker: it replays a recorded SDK
# against `fixture.invalid` and has no live transport. The entry takes `--authorized-root ROOT --revision SHA --host HOSTNAME`
# (`daily_live.main`); revision and host are completed by `worker_argv` (the unit passes the systemd hostname specifier).
WORKER_ROOT = "/run/dincharya-l2-worker"
WORKER_MODULE = "dincharya.daily_live"
WORKER_ARGV = ("/usr/bin/python3", "-I", "-B", "-m", WORKER_MODULE, "--authorized-root", WORKER_ROOT)
WORKER_MARKER = WORKER_MODULE
WORKER_STAGED_FIELD = "bot-token"   # custody.FIELDS["app"]
WORKER_TOKEN_FILE = "bot.key"       # the file name `daily_live.run` reads under the root; staged as `bot-token`


def worker_argv(revision, host):
    """The complete worker argv (checked against the product's own argument parser by the offline tests)."""
    require(isinstance(revision, str) and re.fullmatch(r"[0-9a-f]{40}", revision) is not None
            and isinstance(host, str) and re.fullmatch(r"[A-Za-z0-9_.%-]{1,64}", host) is not None, "invalid worker invocation")
    return WORKER_ARGV + ("--revision", revision, "--host", host)
WORKER_LOGIN = "personal_worker"
POSTGRES_PORT = "5432"
KILL_WAIT_S = 10.0
SNAPSHOT_WINDOW_S = 10.0
SYSTEM_ID = re.compile(r"[1-9][0-9]{0,19}")
APP_CONFIG_KEYS = {"version", "role", "virtual", "port", "control_port", "credential_device", "stage_dir", "bot_id",
                   "bot_username", "bot_api_host", "evidence_login", "evidence_socket_dir", "evidence_database"}


def _path_preamble(source):
    """Shared wrapper prologue. The kernel passes everything after the interpreter path as ONE argument, so the shebang is
    exactly `#!/usr/bin/python3 -I` (isolated mode; `-B` cannot be added and is applied in code). The reviewed source root is
    inserted AFTER the standard library and before site-packages: it replaces nothing (no `sys.path[:] =`, which removed the
    standard library), cannot shadow a standard-library module, and cannot be shadowed by an installed package."""
    return ("import sys\n"
            "if sys.flags.isolated != 1:\n"
            "    raise SystemExit(70)\n"
            "sys.dont_write_bytecode = True\n"
            "_site = [i for i, p in enumerate(sys.path) if p.endswith(('site-packages', 'dist-packages'))]\n"
            f"sys.path.insert(_site[0] if _site else len(sys.path), '{source}')\n")


def _launcher():
    return ("#!/usr/bin/python3 -I\n" + _path_preamble(GUEST_INPUT) +
            "from tools.uat.isolated.vm.guest_main import main\n"
            "raise SystemExit(main(sys.argv[1:]))\n")


def _launcher_for(module, attribute="main"):
    return ("#!/usr/bin/python3 -I\n" + _path_preamble(GUEST_INPUT) +
            f"from tools.uat.isolated.vm.{module} import {attribute}\n"
            f"raise SystemExit({attribute}(sys.argv[1:]))\n")


def guard_units(role):
    """The root, network-less, socket-activated guard (`guest_guard`): one connection per service instance."""
    socket_unit = _service([
        "[Unit]", f"Description=Dincharya L2 {role} privileged guard socket", "[Socket]",
        f"ListenStream={GUARD_SOCKET}", "SocketMode=0600", f"SocketUser={AGENT_USER}", f"SocketGroup={AGENT_USER}",
        "Accept=yes", "MaxConnections=4", "[Install]", "WantedBy=sockets.target"])
    service = _service([
        "[Unit]", f"Description=Dincharya L2 {role} privileged guard", "[Service]",
        "Type=exec", "User=root", "StandardInput=socket", "StandardOutput=null", "StandardError=null",
        "NoNewPrivileges=yes", "CapabilityBoundingSet=CAP_DAC_OVERRIDE CAP_DAC_READ_SEARCH CAP_FOWNER CAP_KILL CAP_SYS_PTRACE",
        "AmbientCapabilities=", "ProtectSystem=strict", "ProtectHome=yes", f"ReadWritePaths={STAGE_DIR}",
        "PrivateTmp=no", "PrivateNetwork=yes", "IPAddressDeny=any", "RestrictAddressFamilies=AF_UNIX",
        "DevicePolicy=closed", "ProtectKernelModules=yes", "ProtectKernelLogs=yes", "ProtectControlGroups=yes",
        "RestrictSUIDSGID=yes", "RestrictNamespaces=yes", "LockPersonality=yes", "UMask=0077", "LimitCORE=0",
        "Restart=no", "KillMode=control-group", "RuntimeMaxSec=120", "TasksMax=16", "MemoryMax=134217728",
        "MemorySwapMax=0", "SystemCallArchitectures=native",
        f"ExecStart={GUEST_ROOT}/bin/l2r-guard serve --role {role}"])
    return socket_unit, service


def botapi_units(config):
    """The Bot API forwarder: its own user, loopback listener by socket activation, egress only to the pinned virtual
    address and the agent's witness socket. `ExecStartPre` publishes the per-boot public certificate before the worker runs."""
    virtual = VIRTUAL["app"]
    socket_unit = _service([
        "[Unit]", "Description=Dincharya L2 Bot API forwarder socket", "[Socket]",
        f"ListenStream={LOOPBACK}:443", "Accept=no", "NoDelay=yes", "BindIPv6Only=default",
        "[Install]", "WantedBy=sockets.target"])
    service = _service([
        "[Unit]", "Description=Dincharya L2 Bot API forwarder", "Requires=dincharya-l2-botapi.socket",
        "After=dincharya-l2-botapi.socket", "[Service]", *_GUEST_HARDENING, f"User={FORWARDER_USER}",
        f"Group={FORWARDER_USER}", *[f"{key}={value}" for key, value in GUEST_LIMITS.items()],
        "IPAddressDeny=any", f"IPAddressAllow={LOOPBACK}/32 {virtual}/32", "RestrictAddressFamilies=AF_UNIX AF_INET",
        f"RuntimeDirectory={BOTAPI_RUNTIME.rsplit('/', 1)[1]}", "RuntimeDirectoryMode=0755",
        f"ExecStartPre={GUEST_ROOT}/bin/l2r-botapi prepare", f"ExecStart={GUEST_ROOT}/bin/l2r-botapi serve",
        "[Install]", "WantedBy=multi-user.target"])
    return socket_unit, service


# The G-1 guest witness (`guest_witness.GuestTeardown`) accepts a root file system that is read-only or memory-backed and
# persistent roots that are memory-backed, read-only or absent; the guest image provides exactly that (TC03-A2, B-3):
# memory file systems for every persistent root and a read-only root, read back from the mount table.
PERSISTENT_ROOTS = ("/var/tmp", "/var/lib/dincharya-l2", "/var/log")      # guest_witness.PERSISTENT_ROOTS (asserted equal)
ROOT_RO_UNIT = "dincharya-l2-rootro.service"


def mount_unit_name(path):
    """The systemd mount unit name of an absolute path (`systemd-escape --path --suffix=mount`): '/' -> '-', '-' -> '\\x2d'."""
    require(isinstance(path, str) and re.fullmatch(r"/[A-Za-z0-9_/.-]+", path) is not None and ".." not in path, "invalid mount path")
    return path.strip("/").replace("-", "\\x2d").replace("/", "-") + ".mount"


def persistence_units():
    files = []
    for path in PERSISTENT_ROOTS:
        files.append(FileSpec(f"/etc/systemd/system/{mount_unit_name(path)}", 0o644, "root", "root", _service([
            "[Unit]", f"Description=Dincharya L2 memory-backed {path}", "DefaultDependencies=no",
            "Conflicts=umount.target", "Before=local-fs.target umount.target", "[Mount]", "What=tmpfs", f"Where={path}",
            "Type=tmpfs", "Options=mode=0755,nosuid,nodev,noexec,size=16M", "[Install]", "WantedBy=local-fs.target"])))
    files.append(FileSpec(f"/etc/systemd/system/{ROOT_RO_UNIT}", 0o644, "root", "root", _service([
        "[Unit]", "Description=Dincharya L2 read-only root file system", "After=local-fs.target systemd-tmpfiles-setup.service",
        "Before=dincharya-l2-credential-stage.service dincharya-l2-agent.service", "[Service]", "Type=oneshot",
        "RemainAfterExit=yes", "ExecStart=/usr/bin/mount -o remount,ro /", "[Install]", "WantedBy=multi-user.target"])))
    return files


def guest_enable(role):
    """Units the installer enables: the agent, the stage unit, the guard socket and (application) the forwarder, plus the
    memory-backed persistent roots and the read-only root."""
    units = ["dincharya-l2-agent.service", "dincharya-l2-credential-stage.service", "dincharya-l2-guard.socket",
             *[mount_unit_name(path) for path in PERSISTENT_ROOTS], ROOT_RO_UNIT]
    return units + (["dincharya-l2-botapi.socket", "dincharya-l2-botapi.service"] if role == "app" else [])


def run_names(role, config):
    """The names under `/run` the provisioned units create (relative), derived from the rendered unit text and constants."""
    names = {STAGE_DIR.removeprefix("/run/"), GUARD_SOCKET.removeprefix("/run/")}
    for spec in guest_files(role, config):
        if spec.path.endswith(".service") and "dincharya-l2-" in spec.path:
            names |= {line.partition("=")[2] for line in spec.content.splitlines() if line.startswith("RuntimeDirectory=")}
    if role == "app":
        names |= {BRIDGE_PATH.removeprefix("/run/"), CA_PATH.removeprefix("/run/")}
    return names


def verify_g1_image(role, config, mountinfo):
    """Read back that the image satisfies the G-1 guest witness: every `/run` name the units create is in the witness
    allow-list (and the list holds nothing the role does not provide), persistent roots are their own memory file systems,
    and the root file system is read-only or memory-backed. `mountinfo` is the text of `/proc/self/mountinfo`."""
    from .guest_witness import MEMORY_FS, RUN_ALLOW, mount_of, parse_mountinfo
    require(isinstance(mountinfo, str), "mount readback required")
    provided = run_names(role, config)
    require(provided <= RUN_ALLOW, "the image creates a /run entry the G-1 witness does not explain")
    expected_allow = {"dincharya-l2-guard.sock", "dincharya-l2-credential"} | (
        {"dincharya-l2-agent", "dincharya-l2-agent/witness.sock", "dincharya-l2-botapi", "dincharya-l2-botapi/ca.pem"}
        if role == "app" else set())
    require(provided == expected_allow, "the image does not provide the names the G-1 witness allows")
    try:
        table = parse_mountinfo(mountinfo)
    except ValueError:
        raise Refused("mount readback is malformed") from None
    for path in PERSISTENT_ROOTS:
        row = mount_of(table, path)
        require(row is not None and row[0] == path and row[1] in MEMORY_FS, f"{path} is not its own memory file system")
    root = mount_of(table, "/")
    require(root is not None and (root[1] in MEMORY_FS or "ro" in root[2]), "the root file system is writable and persistent")
    return True


def guest_files(role, config, worker_revision=None):
    """Credential-free, deterministic guest content for one role. No value of any credential appears."""
    require(role in ROLES and isinstance(config, IdentityConfig), "invalid guest provisioning input")
    virtual = VIRTUAL[role]
    base = {"version": 1, "role": role, "virtual": virtual, "port": PORT, "control_port": CONTROL_PORT,
            "credential_device": GUEST_CREDENTIAL_DEVICE, "stage_dir": STAGE_DIR,
            "bot_id": config.bot_id, "bot_username": config.bot_username}
    if role == "client":
        base |= {"test_user_id": config.test_user_id, "api_id": config.api_id, "mtproto_dc": config.mtproto_dc}
    else:
        base |= {"bot_api_host": config.bot_api_host, "evidence_login": EVIDENCE_LOGIN,
                 "evidence_socket_dir": EVIDENCE_SOCKET_DIR, "evidence_database": EVIDENCE_DATABASE}
    consumer = WORKER_USER if role == "app" else AGENT_USER
    limits = [f"{key}={value}" for key, value in GUEST_LIMITS.items()]
    if role == "app":
        network = ["PrivateNetwork=yes", "RestrictAddressFamilies=AF_UNIX", "IPAddressDeny=any"]
    else:
        network = ["IPAddressDeny=any", f"IPAddressAllow={virtual}/32", "RestrictAddressFamilies=AF_UNIX AF_INET"]
    agent = _service([
        "[Unit]", f"Description=Dincharya L2 {role} control agent",
        f"After=dincharya-l2-credential-stage.service dincharya-l2-guard.socket",
        "Requires=dincharya-l2-credential-stage.service dincharya-l2-guard.socket",
        f"RequiresMountsFor={GUEST_INPUT}", f"ConditionPathExists={GUEST_CONTROL_DEVICE}",
        "[Service]", *_GUEST_HARDENING, f"User={AGENT_USER}", f"Group={AGENT_USER}", *limits, *network,
        "DeviceAllow=char-virtio-portsdev rw", f"ReadOnlyPaths={STAGE_DIR}",
        *([f"RuntimeDirectory={AGENT_RUNTIME.rsplit('/', 1)[1]}", "RuntimeDirectoryMode=0755"] if role == "app" else []),
        f"LoadCredential={RUN_BINDING}",
        f"ExecStart={GUEST_ROOT}/bin/l2r-agent serve --role {role}",
        "[Install]", "WantedBy=multi-user.target",
    ])
    stage = _service([
        "[Unit]", f"Description=Stage the {role} credential from its dedicated disk",
        "Before=dincharya-l2-agent.service", "[Service]",
        "Type=oneshot", "RemainAfterExit=yes", "User=root", "NoNewPrivileges=yes",
        "CapabilityBoundingSet=CAP_CHOWN CAP_FOWNER", "ProtectSystem=strict", "ProtectHome=yes", "PrivateTmp=yes",
        "PrivateNetwork=yes", "IPAddressDeny=any", "RestrictAddressFamilies=AF_UNIX", "DevicePolicy=closed",
        "DeviceAllow=block-virtblk r", f"RuntimeDirectory={STAGE_DIR.rsplit('/', 1)[1]}",
        "RuntimeDirectoryMode=0750", "RuntimeDirectoryPreserve=yes", "UMask=0077", "LimitCORE=0",
        f"ExecStart={GUEST_ROOT}/bin/l2r-agent stage --role {role} --owner {consumer}",
        "[Install]", "WantedBy=multi-user.target",
    ])
    guard_socket, guard_service = guard_units(role)
    files = [*persistence_units(),
        FileSpec(GUEST_CONFIG, 0o644, "root", "root", canonical(base).decode("ascii") + "\n"),
        FileSpec(f"{GUEST_ROOT}/bin/l2r-agent", 0o755, "root", "root", _launcher()),
        FileSpec("/etc/systemd/system/dincharya-l2-agent.service", 0o644, "root", "root", agent),
        FileSpec("/etc/systemd/system/dincharya-l2-credential-stage.service", 0o644, "root", "root", stage),
        FileSpec("/etc/systemd/system/dincharya-l2-guard.socket", 0o644, "root", "root", guard_socket),
        FileSpec("/etc/systemd/system/dincharya-l2-guard@.service", 0o644, "root", "root", guard_service),
        FileSpec(f"{GUEST_ROOT}/bin/l2r-guard", 0o755, "root", "root", _launcher_for("guest_guard")),
        FileSpec("/etc/sysusers.d/dincharya-l2.conf", 0o644, "root", "root",
                 _service([f'u {AGENT_USER} - "L2 control agent" /nonexistent /usr/sbin/nologin']
                          + ([f'u {WORKER_USER} - "L2 application worker" /nonexistent /usr/sbin/nologin',
                              f'u {FORWARDER_USER} - "L2 Bot API forwarder" /nonexistent /usr/sbin/nologin']
                             if role == "app" else []))),
        FileSpec("/etc/udev/rules.d/90-dincharya-l2.rules", 0o644, "root", "root", _service([
            f'SUBSYSTEM=="block", ENV{{ID_SERIAL}}=="{DISK_SERIAL}", OWNER="root", MODE="0400", '
            f'SYMLINK+="dincharya-l2/credential"',
            f'SUBSYSTEM=="virtio-ports", ATTR{{name}}=="{CONTROL_PORT}", OWNER="{AGENT_USER}", MODE="0600", '
            f'SYMLINK+="dincharya-l2/control"'])),
        FileSpec("/etc/sysctl.d/90-dincharya-l2.conf", 0o644, "root", "root",
                 "kernel.core_pattern=|/bin/false\nvm.swappiness=0\nfs.suid_dumpable=0\n"),
        FileSpec("/etc/systemd/coredump.conf.d/90-dincharya-l2.conf", 0o644, "root", "root",
                 "[Coredump]\nStorage=none\nProcessSizeMax=0\n"),
    ]
    if role == "app":
        botapi_socket, botapi_service = botapi_units(config)
        files += [
            # The worker resolves the Bot API host to the loopback forwarder and trusts only the forwarder's per-boot
            # public certificate; its own egress is the loopback endpoint (PostgreSQL stays on its Unix socket).
            FileSpec("/etc/hosts", 0o644, "root", "root",
                     f"127.0.0.1 localhost {config.bot_api_host}\n"),
            FileSpec("/etc/systemd/system/dincharya-l2-botapi.socket", 0o644, "root", "root", botapi_socket),
            FileSpec("/etc/systemd/system/dincharya-l2-botapi.service", 0o644, "root", "root", botapi_service),
            FileSpec(f"{GUEST_ROOT}/bin/l2r-botapi", 0o755, "root", "root", _launcher_for("botapi_forwarder")),
            FileSpec("/etc/systemd/system/dincharya-l2-worker.service.d/10-l2-boundary.conf", 0o644, "root", "root",
                     _service(["[Unit]", "Requires=dincharya-l2-credential-stage.service dincharya-l2-botapi.service",
                               "After=dincharya-l2-credential-stage.service dincharya-l2-botapi.service",
                               "[Service]", f"User={WORKER_USER}", "IPAddressDeny=any",
                               f"IPAddressAllow={LOOPBACK}/32", "RestrictAddressFamilies=AF_UNIX AF_INET",
                               f"Environment=SSL_CERT_FILE={CA_PATH}",
                               "NoNewPrivileges=yes", "CapabilityBoundingSet=",
                               f"RuntimeDirectory={WORKER_ROOT.rsplit('/', 1)[1]}", "RuntimeDirectoryMode=0750",
                               f"BindReadOnlyPaths={STAGE_DIR}/{WORKER_STAGED_FIELD}:{WORKER_ROOT}/{WORKER_TOKEN_FILE}",
                               *(["ExecStart=", "ExecStart=" + " ".join(worker_argv(worker_revision, "%H"))]
                                 if worker_revision else []),
                               f"ReadOnlyPaths={STAGE_DIR}", "LimitCORE=0", "MemorySwapMax=0"])),
            FileSpec("/etc/dincharya-l2/evidence/pg_hba.conf.fragment", 0o644, "root", "root",
                     f"local {EVIDENCE_DATABASE} {EVIDENCE_LOGIN} peer map=l2evidence\n"),
            FileSpec("/etc/dincharya-l2/evidence/pg_ident.conf.fragment", 0o644, "root", "root",
                     f"l2evidence {AGENT_USER} {EVIDENCE_LOGIN}\n"),
            FileSpec("/etc/dincharya-l2/evidence/readonly-role.sql", 0o640, "root", "postgres", EVIDENCE_SQL),
        ]
    return files


def _norm_ips(value):
    return {item[:-3] if item.endswith("/32") else item for item in value.split()}


def _caps(value):
    return {item.lower() for item in value.split()}


GUEST_UNIT_FILES = {"agent": "dincharya-l2-agent.service", "guard": "dincharya-l2-guard@.service",
                    "botapi": "dincharya-l2-botapi.service", "worker": "dincharya-l2-worker.service.d/10-l2-boundary.conf"}


def verify_guest_unit_readback(role, config, kind, show):
    """Compare `systemctl show` of one guest unit (agent, guard instance, Bot API forwarder, or the worker with its
    drop-in) with the reviewed text of `guest_files`. Fail closed: a missing or extra property differs."""
    require(role in ROLES and kind in GUEST_UNIT_FILES and (role == "app" or kind in ("agent", "guard")),
            "invalid guest unit")
    state = parse_show(show) if isinstance(show, str) else None
    require(state is not None, "systemctl readback required")
    path = f"/etc/systemd/system/{GUEST_UNIT_FILES[kind]}"
    spec = next((f for f in guest_files(role, config) if f.path == path), None)
    require(spec is not None, "guest unit is not part of this role")
    want = parse_unit(spec.content)

    def get(key):
        require(key in state, f"readback omits {key}")
        return state[key]

    require(get("User") == want["User"] if "User" in want else True, "unit User differs from plan")
    if kind != "worker":
        for key in ("ProtectSystem", "DevicePolicy", "KillMode", "Restart"):
            if key in want:
                require(get(key) == want[key], f"unit {key} differs from plan")
        require(get("LimitCORE") in ("0", "0:0"), "core dumps not disabled")
    require(_yes(get("NoNewPrivileges")) and _yes(want["NoNewPrivileges"]), "NoNewPrivileges differs from plan")
    require(_caps(get("CapabilityBoundingSet")) == _caps(want.get("CapabilityBoundingSet", "")),
            "capability bounding set differs from plan")
    require(_ip_set(get("IPAddressDeny")) in ({"any"}, {"0.0.0.0/0", "::/0"}), "IPAddressDeny is not any")
    require(_norm_ips(get("IPAddressAllow")) == _norm_ips(want.get("IPAddressAllow", "")), "IPAddressAllow differs from plan")
    require(_ip_set(get("RestrictAddressFamilies")) == set(want["RestrictAddressFamilies"].split()),
            "address families differ from plan")
    if "PrivateNetwork" in want:
        require(_yes(get("PrivateNetwork")), "PrivateNetwork differs from plan")
    if kind == "worker":
        require(f"SSL_CERT_FILE={CA_PATH}" in get("Environment").split(), "worker trust anchor differs from plan")
    else:
        require(want["ExecStart"].split()[0] in get("ExecStart"), "unexpected ExecStart")
    return {"role": role, "unit": kind, "verified": sorted(k for k in want if k in state or k == "ExecStart")}


EVIDENCE_SQL = f"""CREATE ROLE {EVIDENCE_LOGIN} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
ALTER ROLE {EVIDENCE_LOGIN} SET default_transaction_read_only = on;
ALTER ROLE {EVIDENCE_LOGIN} SET statement_timeout = '30s';
REVOKE ALL ON DATABASE {EVIDENCE_DATABASE} FROM {EVIDENCE_LOGIN};
GRANT CONNECT ON DATABASE {EVIDENCE_DATABASE} TO {EVIDENCE_LOGIN};
GRANT USAGE ON SCHEMA beta TO {EVIDENCE_LOGIN};
GRANT SELECT ON ALL TABLES IN SCHEMA beta TO {EVIDENCE_LOGIN};
"""
# The reader's write privileges, role attributes and socket directory are read back, not assumed.
EVIDENCE_READBACK_SQL = (
    f"SELECT jsonb_build_object('login', rolname, 'super', rolsuper, 'createdb', rolcreatedb, "
    f"'createrole', rolcreaterole, 'replication', rolreplication, 'bypassrls', rolbypassrls, "
    f"'can_login', rolcanlogin, 'read_only', COALESCE((SELECT bool_or(s = 'default_transaction_read_only=on') "
    f"FROM unnest(rolconfig) s), false), "
    f"'can_write', EXISTS (SELECT 1 FROM information_schema.role_table_grants WHERE grantee = rolname "
    f"AND privilege_type IN ('INSERT','UPDATE','DELETE','TRUNCATE'))) FROM pg_roles WHERE rolname = '{EVIDENCE_LOGIN}'"
)
EVIDENCE_EXPECTED = {"login": EVIDENCE_LOGIN, "super": False, "createdb": False, "createrole": False,
                     "replication": False, "bypassrls": False, "can_login": True, "read_only": True,
                     "can_write": False}


def verify_evidence_readback(role_row, socket_stat, worker_login_row=None):
    """Real permission readback: role attributes (from SQL) and the Unix socket directory stat."""
    require(type(role_row) is dict and canonical(role_row) == canonical(EVIDENCE_EXPECTED),
            "evidence reader role is not read-only")
    require(type(socket_stat) is dict and set(socket_stat) == {"path", "mode", "owner", "group"}
            and socket_stat["path"] == EVIDENCE_SOCKET_DIR and socket_stat["owner"] == "postgres"
            and type(socket_stat["mode"]) is int and not socket_stat["mode"] & 0o002,
            "evidence reader socket directory permissions differ")
    require(worker_login_row is None or worker_login_row.get("login") != EVIDENCE_LOGIN,
            "application worker shares the evidence login")
    return True


# The root-owned checkout of the candidate commit the host launchers import from (the reviewed repository; its HEAD, tree and
# clean status are verified by `vm_native.NativeVmOps.verified_source` before any run).
HOST_SOURCE = f"{INSTALL}/source"
HOST_LAUNCHERS = {LAUNCHER: "tools.uat.isolated.telegram.vmhost", CONNECTOR: "tools.uat.isolated.vm.connector"}


def host_launcher(module, source=HOST_SOURCE):
    """Root-owned wrapper: the reviewed interpreter in isolated mode (`-I`; bytecode writing is disabled in code) runs the exact module entry with `-m` semantics
    (`runpy.run_module(..., run_name="__main__")`; `-I` ignores PYTHONPATH and the working directory, so the one source root is
    set explicitly). Every argument is forwarded untouched; nothing is read from the environment."""
    require(re.fullmatch(r"[A-Za-z0-9_.]+", module) is not None and re.fullmatch(r"/[A-Za-z0-9_./-]+", source) is not None,
            "invalid host launcher")
    return ("#!/usr/bin/python3 -I\n" + _path_preamble(source) +
            "import runpy\n"
            f"runpy.run_module('{module}', run_name='__main__', alter_sys=True)\n")


def verify_installed_launchers(read, source=HOST_SOURCE):
    """The installed launcher bytes are exactly the rendered ones (digest equality, per path). `read(path) -> bytes`."""
    for path, module in sorted(HOST_LAUNCHERS.items()):
        try:
            installed = read(path)
        except OSError:
            raise Refused("installed launcher is unreadable") from None
        require(type(installed) is bytes and sha256(installed).digest() == sha256(
            host_launcher(module, source).encode("utf-8")).digest(), "installed launcher differs from the rendered plan")
    return True


def host_files(config, source=HOST_SOURCE):
    """Host-side deterministic content: the reviewed unit texts, the two executable launchers (`bin/vmhost` for every unit
    ExecStart, `bin/connector` for the QEMU guestfwd command), role identities and runtime directory."""
    units = render_units(config.endpoint_pins())
    files = [FileSpec(f"/etc/systemd/system/{name}", 0o644, "root", "root", text) for name, text in sorted(units.items())]
    files += [FileSpec(path, 0o755, "root", "root", host_launcher(module, source))
              for path, module in sorted(HOST_LAUNCHERS.items())]
    files.append(FileSpec("/etc/sysusers.d/dincharya-l2-roles.conf", 0o644, "root", "root", _service(
        [f'u dincharya-l2-{role} - "L2 {role} role" /nonexistent /usr/sbin/nologin' for role in ROLES])))
    files.append(FileSpec("/etc/tmpfiles.d/dincharya-l2.conf", 0o644, "root", "root", "d /run/dincharya-l2 0755 root root -\n"))
    return files


class RealFs:
    """Filesystem adapter rooted at `root` (a staging directory in tests; '/' natively)."""

    def __init__(self, root="/", *, chown=os.chown):
        self.root, self._chown = Path(root), chown

    def _path(self, path):
        require(isinstance(path, str) and path.startswith("/") and ".." not in path.split("/"), "invalid install path")
        return self.root / path.lstrip("/")

    def exists(self, path):
        return os.path.lexists(self._path(path))

    def read(self, path):
        return self._path(path).read_text()

    def write(self, path, content, mode, owner, group):
        target = self._path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        require(not os.path.lexists(target), "install target already present")
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode)
        with os.fdopen(fd, "w") as stream:
            stream.write(content)
        os.chmod(target, mode)
        self._chown(target, owner, group)

    def symlink(self, path, target):
        link = self._path(path)
        link.parent.mkdir(parents=True, exist_ok=True)
        require(not os.path.lexists(link), "install target already present")
        os.symlink(target, link)

    def remove(self, path):
        target = self._path(path)
        if os.path.lexists(target):
            target.unlink()

    def stat(self, path):
        info = os.lstat(self._path(path))
        return {"mode": stat.S_IMODE(info.st_mode), "uid": info.st_uid, "gid": info.st_gid, "regular": stat.S_ISREG(info.st_mode)}


class Installer:
    """Write, enable and read back one file set. Any failure rolls back what this run created."""

    def __init__(self, fs, run):
        self.fs, self.run, self.applied = fs, run, []

    def _command(self, argv):
        self.run(argv)
        self.applied.append(("command", tuple(argv)))

    def install(self, files, *, enable=(), masks=()):
        paths = [entry.path for entry in files]
        require(len(set(paths)) == len(paths), "duplicate install path")
        require(not any(scan_for_credentials(entry.content) for entry in files), "install content carries a credential")
        try:
            for entry in files:
                require(not self.fs.exists(entry.path), "install target already present")
            for entry in files:
                self.fs.write(entry.path, entry.content, entry.mode, entry.owner, entry.group)
                self.applied.append(("file", entry.path))
            for name in masks:
                path = f"/etc/systemd/system/{name}"
                if not self.fs.exists(path):
                    self.fs.symlink(path, "/dev/null")
                    self.applied.append(("file", path))
            self._command(["systemd-sysusers"])
            self._command(["systemctl", "daemon-reload"])
            self._command(["udevadm", "control", "--reload-rules"])
            for unit in enable:
                self._command(["systemctl", "enable", unit])
            return self.readback(files, enable=enable, masks=masks)
        except Exception:
            rolled = self.rollback()
            raise Refused("provisioning failed and was rolled back" if rolled else
                          "provisioning failed and rollback is incomplete") from None

    def readback(self, files, *, enable=(), masks=()):
        rows = {}
        for entry in files:
            info = self.fs.stat(entry.path)
            require(info["regular"] and info["mode"] == entry.mode and sha256(self.fs.read(entry.path).encode()).hexdigest()
                    == entry.digest(), "installed file differs from plan")
            rows[entry.path] = {"sha256": entry.digest(), "mode": oct(entry.mode), "owner": entry.owner, "group": entry.group}
        states = {}
        for unit in enable:
            state = self.run(["systemctl", "is-enabled", unit]).strip()
            require(state == "enabled", "unit is not enabled")
            states[unit] = state
        for name in masks:
            require(self.fs.exists(f"/etc/systemd/system/{name}"), "mask missing")
        return {"files": rows, "enabled": states, "masked": sorted(masks), "credential_free": True,
                "complete": True}

    def rollback(self):
        """Reverse order. Returns True only when every created path is gone and daemon state refreshed."""
        clean = True
        for kind, item in reversed(self.applied):
            if kind == "file":
                try:
                    self.fs.remove(item)
                except OSError:
                    clean = False
            elif item[:2] == ("systemctl", "enable"):
                try:
                    self.run(["systemctl", "disable", item[2]])
                except Exception:
                    clean = False
        try:
            self.run(["systemctl", "daemon-reload"])
        except Exception:
            clean = False
        self.applied.clear()
        return clean


def readback_json(report):
    return canonical(report).decode("ascii")


# --------------------------------------------------------------------------------------------------------
# Root-owned run tree, relay slots (host side)
# --------------------------------------------------------------------------------------------------------

def provision_run_tree(runtime_fd, nonce, *, uids, gids, owner=0, chown=os.chown):
    """Create /run/dincharya-l2/<nonce>/<role>/{control,relay/stream-N} with the reviewed ownership.

    The role directory is setgid to the role group, the control directory is the only role-writable
    location, and the relay slots are root-owned regular files the connector can lock but not mutate.
    """
    require(hex_value(nonce, 32) and set(uids) == set(gids) == set(ROLES), "invalid run tree parameters")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    os.mkdir(nonce, 0o755, dir_fd=runtime_fd)
    run = os.open(nonce, flags, dir_fd=runtime_fd)
    try:
        for role in ROLES:
            os.mkdir(role, 0o2750, dir_fd=run)
            directory = os.open(role, flags, dir_fd=run)
            try:
                os.fchmod(directory, 0o2750)
                chown(directory, owner, gids[role])
                os.mkdir("control", 0o700, dir_fd=directory)
                control = os.open("control", flags, dir_fd=directory)
                try:
                    chown(control, uids[role], gids[role])
                finally:
                    os.close(control)
                os.mkdir("relay", 0o755, dir_fd=directory)
                relay = os.open("relay", flags, dir_fd=directory)
                try:
                    os.fchmod(relay, 0o755)
                    chown(relay, owner, gids[role])
                    for slot in range(CONNECTOR_LIMIT):
                        fd = os.open(f"stream-{slot}", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                                     0o644, dir_fd=relay)
                        try:
                            os.fchmod(fd, 0o644)
                            chown(fd, owner, gids[role])
                        finally:
                            os.close(fd)
                finally:
                    os.close(relay)
            finally:
                os.close(directory)
    finally:
        os.close(run)
    return verify_run_tree(runtime_fd, nonce, uids=uids, gids=gids, owner=owner)


def verify_run_tree(runtime_fd, nonce, *, uids, gids, owner=0):
    """Readback of ownership, modes and slot inventory. Raises on any difference."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    report = {}
    run = os.open(nonce, flags, dir_fd=runtime_fd)
    try:
        for role in ROLES:
            directory = os.open(role, flags, dir_fd=run)
            try:
                info = os.fstat(directory)
                require(info.st_uid == owner and info.st_gid == gids[role] and info.st_mode & stat.S_ISGID
                        and stat.S_IMODE(info.st_mode) & 0o002 == 0, "role directory ownership differs")
                control = os.stat("control", dir_fd=directory, follow_symlinks=False)
                require(control.st_uid == uids[role] and control.st_gid == gids[role], "control directory ownership differs")
                relay = os.open("relay", flags, dir_fd=directory)
                try:
                    rinfo = os.fstat(relay)
                    require(rinfo.st_uid == owner and not rinfo.st_mode & 0o022, "relay directory is mutable")
                    slots = sorted(os.listdir(relay))
                    require(slots == [f"stream-{i}" for i in range(CONNECTOR_LIMIT)], "relay slot inventory differs")
                    for name in slots:
                        slot = os.stat(name, dir_fd=relay, follow_symlinks=False)
                        require(stat.S_ISREG(slot.st_mode) and slot.st_uid == owner and slot.st_nlink == 1
                                and not slot.st_mode & 0o022, "relay slot is not root-owned and fixed")
                finally:
                    os.close(relay)
                report[role] = {"slots": slots, "control_uid": control.st_uid, "gid": info.st_gid}
            finally:
                os.close(directory)
    finally:
        os.close(run)
    return report


# --------------------------------------------------------------------------------------------------------
# Runtime port factory wiring (host side)
# --------------------------------------------------------------------------------------------------------

def make_guest_port(admission, key, role_uids, *, deadline, monotonic=None, dial=None):
    """GuestPort bound to the exact run, the oracle's ChannelValidator and verified role UIDs."""
    from ..telegram.l2r_protocol import ChannelValidator
    from . import channel
    kwargs = {} if monotonic is None else {"monotonic": monotonic}
    return channel.GuestPort(nonce=admission.nonce, key=key, dial=dial or channel.unix_dialer(role_uids),
                             validator=ChannelValidator(), deadline=deadline, **kwargs)
