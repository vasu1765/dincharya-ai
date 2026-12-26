#!/usr/bin/python3 -IB
"""Fixed-policy privileged helper for the Level 2 egress boundaries. Standard library only; no repository imports.

The owner installs a byte-identical copy as root (`install -o root -g root -m 0755 <export>/.../netns_helper.py
/usr/local/libexec/dincharya-l2-netns`; the plan pins its SHA-256 and the host driver re-hashes the installed file).
It is the ONLY privileged entry point of the run. Exact argument vectors (anything else exits 64, nothing is run):

    apply    app|post <container-id:64hex> <nonce:12-24hex> <bot-api-ipv4> <challenge:16-64hex>
    readback app|post <container-id:64hex> <nonce:12-24hex> <challenge:16-64hex>
    readback client <nonce:12-24hex> <challenge:16-64hex>

Authorization (F2): every call needs the owner's root-owned record `/etc/dincharya-l2-netns/<nonce>.auth` (root:root,
not group/world writable, single link, parent directory root-owned and not writable by others) holding exactly
`{"nonce", "daemon", "approval_digest", "bot_api_ipv4", "not_after", "client_netns_inode"}` for THIS run. The helper
refuses unless the argument nonce, the pinned daemon, the Bot API address and (for `client`) the caller's own namespace
inode equal the record and `not_after` has not passed. The first `apply` of a role pins that role's container id, PID,
process start time and namespace inode in a root-only state file (`/run/dincharya-l2-netns/<nonce>-<role>.json`,
created exclusively); every later call must match it, so successive readbacks are bound to one namespace identity and
a second container can never take over a role. The container's networks must be exactly the run's labelled networks.
The policy lives in its own nft table `inet l2` that is replaced atomically (`table`/`delete table`/`table {...}`);
`flush ruleset` is never used. Output accepts loopback and the exact destination pairs only: no `ct state` exception.

`app` is the application container (Bot API + its own PostgreSQL and relay). `post` is the separately confined postflight
container that runs after the application has stopped (Bot API only; no database, relay or role key).

There is no caller-supplied rule text, PID, path or option. The policy is fixed in this file: default-deny output with
loopback and exactly three TCP destinations (the Bot API IPv4 inside the pinned Telegram ranges on
443, the run's own PostgreSQL container on 5432 and the run's own relay container on 5678; both private addresses are
derived HERE from the daemon, never taken from the caller). Before anything is applied the helper independently checks,
on a fresh view of the daemon: the pinned daemon id; the full container id; the run's name, label and image; that the
container is running; and the container's network namespace, which it opens ONCE and keeps as a file descriptor. The PID
is re-read after the open and must be unchanged (no PID-reuse race) and its cgroup must name the container. The target
namespace must differ from the init and the caller's namespaces. nft is entered ONLY through that descriptor
(`nsenter --net=/proc/self/fd/N`), so nothing can reach another namespace. Every call ends with a fresh
`nft -j list ruleset` taken through the same descriptor and a challenge echo, so a saved readback is never accepted.
The `client` readback lists the caller's own namespace (dedicated, owner-prepared) and refuses the init namespace.
"""
import ipaddress
import json
import os
import re
import stat
import subprocess
import sys
import time

DAEMON_ID = "44c1ef83-c50e-4ecc-8f19-4b112bc40f29"
APP_IMAGE = "sha256:fff0b1b58321339ad0de04804548cb8ff14c9a929e6eead08ce3cd96535493ca"
PG_IMAGE = "sha256:ff87138949ad9a46f32ff23bd6852b52ce024a13dffe9b4087be98292cdd3b4f"
LABEL_KEY = "org.dincharya.uat-telegram"
NAME_PREFIX = "dincharya-uat-telegram"
BOT_API_PORT, DB_PORT, RELAY_PORT = 443, 5432, 5678
TELEGRAM_CIDRS = ("149.154.160.0/20", "91.108.4.0/22", "91.108.8.0/22", "91.108.12.0/22", "91.108.16.0/22",
                  "91.108.20.0/22", "91.108.56.0/22", "91.105.192.0/23", "185.76.151.0/24")
DOCKER, NSENTER, NFT = "/usr/bin/docker", "/usr/bin/nsenter", "/usr/sbin/nft"
CID, NONCE, CHALLENGE = re.compile(r"[0-9a-f]{64}"), re.compile(r"[0-9a-f]{12,24}"), re.compile(r"[0-9a-f]{16,64}")
AUTH_DIR, STATE_DIR = "/etc/dincharya-l2-netns", "/run/dincharya-l2-netns"
AUTH_FIELDS = {"nonce", "daemon", "approval_digest", "bot_api_ipv4", "not_after", "client_netns_inode"}
MAX_AUTH_LIFETIME_S = 7200 + 3600
TABLE = "l2"
EXIT_REFUSED = 64


class Refused(Exception):
    """Argument, daemon, container, namespace or policy check failed; nothing was applied."""


def refuse(condition, message):
    if condition:
        raise Refused(message)


class System:
    """Everything with a side effect or a kernel view; replaced by a fake in the offline tests."""

    def run(self, argv, *, stdin=None, pass_fds=()):
        done = subprocess.run(argv, input=stdin, capture_output=True, timeout=30, env={}, pass_fds=pass_fds)
        return done.returncode, done.stdout.decode("utf-8", "replace")

    def open_ns(self, path):
        return os.open(path, os.O_RDONLY | os.O_CLOEXEC)

    def fd_inode(self, fd):
        return os.fstat(fd).st_ino

    def path_inode(self, path):
        return os.stat(path).st_ino

    def read(self, path):
        with open(path, encoding="ascii", errors="replace") as handle:
            return handle.read(4096)

    def close(self, fd):
        os.close(fd)

    def now(self):
        return time.time()

    def starttime(self, pid):
        """Process start time (clock ticks since boot, field 22 of /proc/<pid>/stat): with the PID it is a stable identity."""
        text = self.read(f"/proc/{pid}/stat")
        return int(text.rsplit(")", 1)[1].split()[19])

    def record_status(self, path):
        info = os.lstat(path)
        return {"regular": stat.S_ISREG(info.st_mode), "dir": stat.S_ISDIR(info.st_mode), "uid": info.st_uid,
                "mode": info.st_mode & 0o7777, "nlink": info.st_nlink, "size": info.st_size}

    def read_record(self, path):
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
        try:
            return os.read(fd, 8192)
        finally:
            os.close(fd)

    def create_state(self, path, data):
        """Exclusive create (never replaces); the state directory is root-only."""
        os.makedirs(STATE_DIR, mode=0o700, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        try:
            os.write(fd, data)
        finally:
            os.close(fd)


def bot_api_address(value):
    try:
        ip = ipaddress.IPv4Address(value)
    except (ipaddress.AddressValueError, ValueError):
        raise Refused("bot API address is not an IPv4 address") from None
    refuse(not ip.is_global or ip.is_multicast, "bot API address is not public unicast")
    refuse(not any(ip in ipaddress.IPv4Network(c) for c in TELEGRAM_CIDRS), "bot API address outside the Telegram ranges")
    return str(ip)


def ruleset_text(destinations):
    """The one fixed policy. `destinations` is [(ipv4, port)] produced only by this file's own derivations."""
    lines = [f"table inet {TABLE}", f"delete table inet {TABLE}", f"table inet {TABLE} {{", " chain out {",
             "  type filter hook output priority 0; policy drop;", '  oifname "lo" accept']
    lines += [f"  ip daddr {ip} tcp dport {port} accept" for ip, port in sorted(destinations)]
    return "\n".join(lines + [" }", "}", ""])


def _inspect(system, ref, template):
    rc, out = system.run([DOCKER, "inspect", "--format", template, ref])
    refuse(rc != 0, "container inspection failed")
    return out.strip().split("|")


FACTS = "{{.Id}}|{{.State.Running}}|{{.State.Pid}}|{{.Image}}|{{.Name}}|{{index .Config.Labels \"" + LABEL_KEY + "\"}}"
NETWORKS = "{{range $k, $v := .NetworkSettings.Networks}}{{$k}},{{end}}"


def facts(system, ref):
    parts = _inspect(system, ref, FACTS)
    refuse(len(parts) != 6 or not parts[2].isdigit(), "container facts malformed")
    return {"id": parts[0], "running": parts[1] == "true", "pid": int(parts[2]), "image": parts[3], "name": parts[4],
            "label": parts[5]}


def attached_networks(system, cid):
    parts = _inspect(system, cid, NETWORKS)
    return sorted(n for n in parts[0].split(",") if n)


def check_run_networks(system, nonce, role, cid):
    """The container's networks must be exactly the run's own labelled networks (app: private, then private+egress;
    post: none, then none+egress). A network is the run's only if its name carries the nonce AND its label reads back."""
    private, egress = f"{NAME_PREFIX}-{nonce}-private", f"{NAME_PREFIX}-{nonce}-egress"
    for name in (private, egress):
        rc, out = system.run([DOCKER, "network", "inspect", "--format", "{{index .Labels \"" + LABEL_KEY + "\"}}", name])
        refuse(rc != 0 or out.strip() != nonce, "a run network is missing or carries another run's label")
    allowed = ([sorted([private]), sorted([private, egress])] if role == "app"
               else [["none"], sorted(["none", egress])])
    refuse(attached_networks(system, cid) not in allowed, "container is attached to a network outside this run's set")


def private_address(system, nonce, role, image):
    """The run's own pg/relay container (exact name, label, image where pinned) and its IPv4 on the private network."""
    name = f"{NAME_PREFIX}-{nonce}-{role}"
    template = (FACTS + "|{{with index .NetworkSettings.Networks \"" + f"{NAME_PREFIX}-{nonce}-private" + "\"}}"
                "{{.IPAddress}}{{end}}")
    parts = _inspect(system, name, template)
    refuse(len(parts) != 7 or parts[4] != f"/{name}" or parts[5] != nonce or not parts[1] == "true"
           or (image is not None and parts[3] != image), f"{role} container is not this run's")
    ip = ipaddress.IPv4Address(parts[6])
    refuse(not ip.is_private or ip.is_loopback or ip.is_link_local, f"{role} address is not a private network address")
    return str(ip)


def authorization(system, nonce, bot_ipv4=None, client=False):
    """The owner's root-owned record for THIS run (nonce, daemon, Bot API address, expiry, client namespace)."""
    path = f"{AUTH_DIR}/{nonce}.auth"
    parent = system.record_status(AUTH_DIR)
    refuse(not parent["dir"] or parent["uid"] != 0 or parent["mode"] & 0o022, "authorization directory is not root-owned")
    try:
        info = system.record_status(path)
    except OSError:
        raise Refused("no authorization record for this run") from None
    refuse(not info["regular"] or info["uid"] != 0 or info["mode"] & 0o133 or info["nlink"] != 1 or info["size"] > 4096,
           "authorization record is not a root-owned private regular file")
    try:
        record = json.loads(system.read_record(path).decode("ascii"))
    except (ValueError, UnicodeDecodeError):
        raise Refused("authorization record malformed") from None
    refuse(not isinstance(record, dict) or set(record) != AUTH_FIELDS, "authorization fields differ")
    now = system.now()
    refuse(record["nonce"] != nonce or record["daemon"] != DAEMON_ID, "authorization names another run or daemon")
    refuse(type(record["not_after"]) is not int or not now < record["not_after"]
           or record["not_after"] - now > MAX_AUTH_LIFETIME_S, "authorization expired or too long-lived")
    refuse(not re.fullmatch(r"[0-9a-f]{64}", str(record["approval_digest"])), "authorization digest malformed")
    if bot_ipv4 is not None:
        refuse(record["bot_api_ipv4"] != bot_ipv4, "bot API address is not the authorized one")
    if client:
        refuse(type(record["client_netns_inode"]) is not int or record["client_netns_inode"] <= 0,
               "authorization names no client namespace")
    return record


def pin_identity(system, nonce, role, cid, pid, started, inode):
    """First call pins the role's identity (exclusive create); every later call must match it exactly."""
    path = f"{STATE_DIR}/{nonce}-{role}.json"
    want = json.dumps({"container": cid, "pid": pid, "started": started, "netns_inode": inode}, sort_keys=True)
    try:
        system.create_state(path, want.encode("ascii"))
        return
    except FileExistsError:
        pass
    refuse(system.read_record(path).decode("ascii") != want, "role is pinned to another container or namespace identity")


def check_daemon(system):
    rc, out = system.run([DOCKER, "info", "--format", "{{.ID}}"])
    refuse(rc != 0 or out.strip() != DAEMON_ID, "docker daemon is not the pinned daemon")


def open_app_namespace(system, cid, nonce, role="app"):
    """Verify the container independently, open its namespace once and return (fd, pid, inode, caller inode)."""
    check_daemon(system)
    check_run_networks(system, nonce, role, cid)
    before = facts(system, cid)
    refuse(before["id"] != cid or before["name"] != f"/{NAME_PREFIX}-{nonce}-{role}" or before["label"] != nonce
           or before["image"] != APP_IMAGE or not before["running"] or before["pid"] <= 1,
           "container is not this run's running application container")
    init, own = system.path_inode("/proc/1/ns/net"), system.path_inode("/proc/self/ns/net")
    started = system.starttime(before["pid"])
    fd = system.open_ns(f"/proc/{before['pid']}/ns/net")
    try:
        inode = system.fd_inode(fd)
        again = facts(system, cid)
        refuse(again != before or system.starttime(before["pid"]) != started,
               "container or process identity changed while its namespace was opened")
        refuse(system.path_inode(f"/proc/{before['pid']}/ns/net") != inode, "namespace changed while it was opened")
        refuse(cid not in system.read(f"/proc/{before['pid']}/cgroup"), "process is not in the container's cgroup")
        refuse(inode in (init, own), "application shares the init or the caller's network namespace")
    except Exception:
        system.close(fd)
        raise
    return fd, before["pid"], inode, own, started


def _nft_in(system, fd, args, stdin=None):
    rc, out = system.run([NSENTER, f"--net=/proc/self/fd/{fd}", "--", NFT, *args], stdin=stdin, pass_fds=(fd,))
    refuse(rc != 0, "nft failed inside the verified namespace")
    return out


def read_ruleset(system, fd=None):
    if fd is None:
        rc, out = system.run([NFT, "-j", "list", "ruleset"])
        refuse(rc != 0, "nft readback failed")
    else:
        out = _nft_in(system, fd, ["-j", "list", "ruleset"])
    try:
        return json.loads(out)
    except ValueError:
        raise Refused("nft readback is not JSON") from None


def app_report(system, cid, nonce, challenge, bot_ipv4, *, apply, role="app"):
    refuse(not (CID.fullmatch(cid) and NONCE.fullmatch(nonce) and CHALLENGE.fullmatch(challenge)), "argument malformed")
    authorization(system, nonce, bot_ipv4 if apply else None)
    destinations = []
    if apply:
        check_daemon(system)
        destinations = [(bot_api_address(bot_ipv4), BOT_API_PORT)]
        if role == "app":
            destinations += [(private_address(system, nonce, "pg", PG_IMAGE), DB_PORT),
                             (private_address(system, nonce, "relay", None), RELAY_PORT)]
    fd, pid, inode, own, started = open_app_namespace(system, cid, nonce, role)
    try:
        pin_identity(system, nonce, role, cid, pid, started, inode)
        if apply:
            _nft_in(system, fd, ["-f", "-"], stdin=ruleset_text(destinations).encode("ascii"))
        doc = read_ruleset(system, fd)
        refuse(system.starttime(pid) != started or system.path_inode(f"/proc/{pid}/ns/net") != inode,
               "process identity changed during the operation")
    finally:
        system.close(fd)
    return {"role": role, "container": cid, "nonce": nonce, "daemon": DAEMON_ID, "pid": pid, "netns_inode": inode,
            "caller_netns_inode": own, "challenge": challenge, "issued_at": system.now(), "ruleset": doc}


def client_report(system, nonce, challenge):
    refuse(not (NONCE.fullmatch(nonce) and CHALLENGE.fullmatch(challenge)), "argument malformed")
    record = authorization(system, nonce, client=True)
    fd = system.open_ns("/proc/self/ns/net")
    try:
        inode = system.fd_inode(fd)
        refuse(inode == system.path_inode("/proc/1/ns/net"), "client namespace is the init namespace")
        refuse(inode != record["client_netns_inode"], "caller is not in this run's dedicated client namespace")
        doc = read_ruleset(system)
        refuse(system.fd_inode(fd) != system.path_inode("/proc/self/ns/net"), "namespace changed during readback")
    finally:
        system.close(fd)
    return {"role": "client", "netns_inode": inode, "challenge": challenge, "issued_at": system.now(), "ruleset": doc}


def main(argv, system=None):
    system = system or System()
    try:
        if len(argv) == 6 and argv[0] == "apply" and argv[1] in ("app", "post"):
            report = app_report(system, argv[2], argv[3], argv[5], argv[4], apply=True, role=argv[1])
        elif len(argv) == 5 and argv[0] == "readback" and argv[1] in ("app", "post"):
            report = app_report(system, argv[2], argv[3], argv[4], None, apply=False, role=argv[1])
        elif len(argv) == 4 and argv[:2] == ["readback", "client"]:
            report = client_report(system, argv[2], argv[3])
        else:
            raise Refused("unsupported argument vector")
    except (Refused, OSError, ValueError) as exc:
        print(f"refused: {type(exc).__name__}", file=sys.stderr)
        return EXIT_REFUSED
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    if os.geteuid() != 0:
        print("refused: must run as root through the single sudoers rule", file=sys.stderr)
        sys.exit(EXIT_REFUSED)
    sys.exit(main(sys.argv[1:]))
