"""Default-deny egress boundary verification (pure; the privileged readback itself is `netns_helper.py`).

Two network principals exist in a Level 2 run and both must be confined BEFORE any credential is opened:

* `app`    - the application container. It talks to the Bot API (the application itself AND the bot preflight, which
             runs inside it via `docker exec`). Allowed: TCP 443 to the single approved `api.telegram.org` IPv4 pinned
             with `--add-host`, TCP 5432 to the run's own PostgreSQL container and TCP 5678 to the run's own relay
             container (both on the internal private network, addresses derived by the privileged helper itself).
* `client` - the owner-prepared network namespace in which the host driver (Telethon test-user client) runs. Allowed:
             TCP 443 to the approved MTProto data-centre IPv4 addresses only.

A readback is FRESH: the root-owned helper (fixed policy, no caller-supplied rule text) opens the target namespace as a
file descriptor, verifies the exact container/daemon/run label there and lists `nft -j list ruleset` through that same
descriptor, echoing a per-call challenge and an issue time. The host never accepts a saved readback: the challenge must
equal the one it just generated, the issue time must be within `MAX_AGE_S`, and the namespace identities must match
(the client's inode equals this process's own namespace; the application's differs from the driver's and the helper's
observed caller namespace equals the driver's own). The verifier accepts ONLY: one `inet` table, one `filter` chain on
the `output` hook with policy `drop`, and rules of exactly two shapes (loopback accept and
`ip daddr <approved> tcp dport <approved port> accept`; NO `ct state` exception: replies are input, and flows to other
destinations stay cut) whose (destination, port) set equals the approved set.
"""
import ipaddress
import json
import os

from .. import target as tgt

ROLES = ("app", "post", "client")


class BoundaryRefused(tgt.TargetRefused):
    """The observed egress boundary is not the approved default-deny boundary."""


def refuse(condition, message):
    if condition:
        raise BoundaryRefused(message)


def approved_ipv4(value, cidrs):
    """A public unicast IPv4 inside the reviewed Telegram ranges."""
    try:
        ip = ipaddress.IPv4Address(value)
    except (ipaddress.AddressValueError, ValueError, TypeError):
        raise BoundaryRefused("destination is not an IPv4 address") from None
    refuse(not ip.is_global or ip.is_multicast, "destination is not a public unicast address")
    refuse(not any(ip in ipaddress.IPv4Network(c) for c in cidrs), "destination outside the reviewed Telegram ranges")
    return str(ip)


def _shape(expr):
    """Return 'lo' | ('dest', ip, port) for an accepted rule shape, else None."""
    if not isinstance(expr, list) or not expr or expr[-1] != {"accept": None}:
        return None
    body = expr[:-1]
    if body == [{"match": {"op": "==", "left": {"meta": {"key": "oifname"}}, "right": "lo"}}]:
        return "lo"
    if len(body) == 2 and all(isinstance(b, dict) and set(b) == {"match"} for b in body):
        ip, port = body[0]["match"], body[1]["match"]
        if (ip.get("op") == "==" and ip.get("left") == {"payload": {"protocol": "ip", "field": "daddr"}}
                and isinstance(ip.get("right"), str) and port.get("op") == "=="
                and port.get("left") == {"payload": {"protocol": "tcp", "field": "dport"}}
                and type(port.get("right")) is int):
            return ("dest", ip["right"], port["right"])
    return None


MAX_AGE_S = 30
APP_PORTS = {"bot_api": 443, "db": 5432, "relay": 5678}   # pinned; the helper's policy uses the same three ports


def approved_private(value):
    """A private (internal docker network) unicast IPv4; never loopback, link-local or public."""
    try:
        ip = ipaddress.IPv4Address(value)
    except (ipaddress.AddressValueError, ValueError, TypeError):
        raise BoundaryRefused("private destination is not an IPv4 address") from None
    refuse(not ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified,
           "private destination is not a private unicast address")
    return str(ip)


def _pairs(allowed):
    return {(item, 443) if isinstance(item, str) else tuple(item) for item in allowed}


def verify_ruleset(doc, allowed):
    """`allowed`: iterable of ip strings (port 443) or (ip, port). Returns the sorted accepted (ip, port) list."""
    allowed = _pairs(allowed)
    refuse(not allowed, "no approved destination")
    items = doc.get("nftables") if isinstance(doc, dict) else None
    refuse(not isinstance(items, list), "ruleset readback malformed")
    tables, chains, rules = [], [], []
    for item in items:
        refuse(not isinstance(item, dict) or len(item) != 1, "ruleset item malformed")
        (kind, body), = item.items()
        if kind == "metainfo":
            continue
        refuse(kind not in ("table", "chain", "rule"), f"unexpected ruleset object {kind}")
        {"table": tables, "chain": chains, "rule": rules}[kind].append(body)
    refuse(len(tables) != 1 or tables[0].get("family") != "inet", "exactly one inet table is required")
    table = tables[0].get("name")
    refuse(len(chains) != 1, "exactly one chain is required")
    chain = chains[0]
    refuse(chain.get("family") != "inet" or chain.get("table") != table or chain.get("type") != "filter"
           or chain.get("hook") != "output" or chain.get("policy") != "drop", "output chain must default to drop")
    seen, fixed = [], []
    for rule in rules:
        refuse(rule.get("family") != "inet" or rule.get("table") != table or rule.get("chain") != chain.get("name"),
               "rule outside the boundary chain")
        shape = _shape(rule.get("expr"))
        refuse(shape is None, "rule shape outside the reviewed allowlist")
        if isinstance(shape, tuple):
            refuse((shape[1], shape[2]) not in allowed, "rule accepts an unapproved destination or port")
            seen.append((shape[1], shape[2]))
        else:
            fixed.append(shape)
    refuse(fixed != ["lo"], "exactly one loopback rule is required (no connection-state exception exists)")
    refuse(len(set(seen)) != len(seen) or set(seen) != allowed, "accepted destinations differ from the approved set")
    return sorted(seen)


def verify_fresh_readback(raw, *, role, allowed, challenge, now, own_inode, expect=None, netns=None):
    """A readback is accepted only when it answers THIS call's challenge, is recent, and names the expected namespace.

    client: `netns_inode` must equal this process's own network namespace (`own_inode`).
    app/post: `expect` = {"container", "nonce", "pid"}; the namespace must differ from the driver's, and the helper's
            observed caller namespace must be the driver's own.
    netns: the namespace inode pinned by the FIRST readback of this principal; a later readback must name the same one."""
    refuse(role not in ROLES, "unknown boundary principal")
    try:
        doc = json.loads(raw)
    except (ValueError, TypeError):
        raise BoundaryRefused("boundary readback is not JSON") from None
    fields = {"role", "netns_inode", "challenge", "issued_at", "ruleset"}
    if role in ("app", "post"):
        fields |= {"container", "nonce", "daemon", "pid", "caller_netns_inode"}
    refuse(not isinstance(doc, dict) or set(doc) != fields, "boundary readback fields")
    refuse(doc["role"] != role, "boundary readback names another principal")
    refuse(doc["challenge"] != challenge, "readback does not answer this call's challenge (stale or saved evidence)")
    issued = doc["issued_at"]
    refuse(type(issued) not in (int, float) or not abs(now - issued) <= MAX_AGE_S, "readback is not fresh")
    refuse(type(doc["netns_inode"]) is not int or type(own_inode) is not int, "namespace identity malformed")
    refuse(netns is not None and doc["netns_inode"] != netns, "readback names another namespace than the first one")
    if role == "client":
        refuse(doc["netns_inode"] != own_inode, "readback belongs to a different network namespace")
    else:
        refuse(expect is None or any(doc[k] != expect[k] for k in ("container", "nonce", "pid")),
               "readback names another container, run or process")
        refuse(doc["caller_netns_inode"] != own_inode or doc["netns_inode"] == own_inode,
               "application namespace is not distinct from the driver's")
    return {"role": role, "destinations": verify_ruleset(doc["ruleset"], allowed), "netns_inode": doc["netns_inode"]}


def own_netns_inode(stat=os.stat):
    return stat("/proc/self/ns/net").st_ino
