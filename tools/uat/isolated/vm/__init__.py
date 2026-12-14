"""Offline Profile B models. The executable fence lives in telegram.vmhost."""

from hashlib import sha256
from ipaddress import IPv4Address
import json
import math
import re

PROFILE = "vm-telegram"
ROLES = ("app", "client")
VIRTUAL = {"app": "10.0.2.100", "client": "10.0.2.101"}
PORT = 443
CONNECTOR_LIMIT = 2
STORE = "/var/lib/dincharya-uat-vm"
COMMON_LOCK = "vm-profile.lock"
RUNTIME = "/run/dincharya-l2"
INSTALL = "/opt/dincharya-uat-vm"
MANIFEST = "tools/uat/isolated/telegram-e2e-manifest.json"
RUN_SECONDS = {"main": 5400, "fault-presend": 1800, "fault-unknown": 2400}
ENVIRONMENT = {
    "profile": PROFILE,
    "clock": "CLOCK_MONOTONIC",
    "run_seconds": RUN_SECONDS,
    "boot_seconds": 120,
    "probe_seconds": 120,
    "preflight_seconds": 150,
    "postflight_seconds": 60,
    "cleanup_seconds": 90,
    "rpc_seconds": 60,
    "stream_seconds": 60,
    "stream_bytes": 8 * 1024 * 1024,
    "expiry_wait_seconds": 960,
    "lease_wait_seconds": 600,
    "unknown_observation_seconds": 180,
    "post_recovery_observation_seconds": 180,
    "clock_skew_seconds": 2,
    "clock_sample_seconds": 2,
}


class Refused(ValueError):
    """A fixed, non-sensitive VM boundary diagnostic."""


def require(condition, message):
    if not condition:
        raise Refused(message)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("ascii")


def decode(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, "duplicate JSON member")
            result[key] = value
        return result

    try:
        value = json.loads(raw, object_pairs_hook=unique)
        require(canonical(value) == raw, "noncanonical JSON")
        return value
    except (UnicodeError, OverflowError, RecursionError, ValueError):
        raise Refused("invalid canonical JSON") from None


def digest(value):
    return sha256(canonical(value)).hexdigest()


def hex_value(value, size):
    return isinstance(value, str) and re.fullmatch(rf"[0-9a-f]{{{size}}}", value) is not None


def finite(value):
    return type(value) in (int, float) and abs(value) < math.inf


def public_ipv4(value):
    require(isinstance(value, str), "invalid IPv4 pin")
    try:
        address = IPv4Address(value)
    except ValueError:
        raise Refused("invalid IPv4 pin") from None
    require(address.is_global and not address.is_multicast and not address.is_reserved,
            "IPv4 pin must be a public unicast address")
    return str(address)
