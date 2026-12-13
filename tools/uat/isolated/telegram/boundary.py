"""Default-deny egress boundary readback verification (pure; the readback itself is a privileged plan step).

Two network principals exist in a Level 2 run and both must be confined BEFORE any credential is opened:

* `app`    — the application container. It is the only process that talks to the Bot API (the application itself
             AND the bot preflight/postflight, which run inside it via `docker exec`). Allowed: TCP 443 to the single
             approved, independently verified `api.telegram.org` IPv4, pinned with `--add-host` (no DNS).
* `client` — the network namespace in which the host driver (Telethon test-user client) runs. Allowed: TCP 443 to
             the approved MTProto data-centre IPv4 addresses only.

A readback is `{"role", "netns_inode", "ruleset"}` where `ruleset` is `nft -j list ruleset` captured inside that
namespace by the owner-run privileged step. The verifier accepts ONLY: one `inet` table, one `filter` chain on the
`output` hook with policy `drop`, and rules of exactly three shapes (loopback accept, established/related accept,
`ip daddr <approved> tcp dport 443 accept`) whose destination set equals the approved set. The namespace inode must
equal the one observed for the principal (the driver's own `/proc/self/ns/net`, or the app container's init PID).
"""
import ipaddress
import json
import os

from .. import target as tgt

ROLES = ("app", "client")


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
    """Return ('lo'|'established'|('dest', ip)) for an accepted rule shape, else None."""
    if not isinstance(expr, list) or not expr or expr[-1] != {"accept": None}:
        return None
    body = expr[:-1]
    if body == [{"match": {"op": "==", "left": {"meta": {"key": "oifname"}}, "right": "lo"}}]:
        return "lo"
    if body == [{"match": {"op": "in", "left": {"ct": {"key": "state"}}, "right": ["established", "related"]}}]:
        return "established"
    if (len(body) == 2 and body[1] == {"match": {"op": "==", "left": {"payload": {"protocol": "tcp", "field": "dport"}},
                                                 "right": 443}}
            and isinstance(body[0], dict) and set(body[0]) == {"match"}):
        m = body[0]["match"]
        if m.get("op") == "==" and m.get("left") == {"payload": {"protocol": "ip", "field": "daddr"}} \
                and isinstance(m.get("right"), str):
            return ("dest", m["right"])
    return None


def verify_ruleset(doc, allowed):
    allowed = set(allowed)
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
    seen = set()
    for rule in rules:
        refuse(rule.get("family") != "inet" or rule.get("table") != table or rule.get("chain") != chain.get("name"),
               "rule outside the boundary chain")
        shape = _shape(rule.get("expr"))
        refuse(shape is None, "rule shape outside the reviewed allowlist")
        if isinstance(shape, tuple):
            refuse(shape[1] not in allowed, "rule accepts an unapproved destination")
            seen.add(shape[1])
    refuse(seen != allowed, "accepted destinations differ from the approved set")
    return sorted(seen)


def verify_readback(raw, role, allowed, observed_netns_inode):
    refuse(role not in ROLES, "unknown boundary principal")
    try:
        doc = json.loads(raw)
    except (ValueError, TypeError):
        raise BoundaryRefused("boundary readback is not JSON") from None
    refuse(not isinstance(doc, dict) or set(doc) != {"role", "netns_inode", "ruleset"}, "boundary readback fields")
    refuse(doc["role"] != role, "boundary readback names another principal")
    refuse(type(doc["netns_inode"]) is not int or type(observed_netns_inode) is not int
           or doc["netns_inode"] != observed_netns_inode, "readback belongs to a different network namespace")
    return {"role": role, "destinations": verify_ruleset(doc["ruleset"], allowed), "netns_inode": doc["netns_inode"]}


def own_netns_inode(stat=os.stat):
    return stat("/proc/self/ns/net").st_ino


def pid_netns_inode(pid, stat=os.stat):
    refuse(type(pid) is not int or pid <= 1, "container init PID invalid")
    inode = stat(f"/proc/{pid}/ns/net").st_ino
    refuse(inode == own_netns_inode(stat), "application shares the driver's network namespace")
    return inode
