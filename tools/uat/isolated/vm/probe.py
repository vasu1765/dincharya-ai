"""Credential-free probe specification and readback checks. No probes run here."""

from dataclasses import dataclass

from . import COMMON_LOCK, CONNECTOR_LIMIT, ENVIRONMENT, PORT, ROLES, STORE, canonical, digest, finite, require
from .admission import endpoint_pins
from .plan import MEMORY_MIB, ROLE_LIMITS, render_units, runtime_path

_ALLOW = {"allowed": 1, "repeated": 2, "concurrent": 2}
_DENY = ("off-pin", "cross-role", "host", "lan", "dns", "ipv6", "docker", "dbus", "interop", "proxy", "abstract-unix")
_LINKS = ("guest", "host-unit")
_PROBE_LIMIT = ENVIRONMENT["probe_seconds"]


def probe_plan(admission, invocations):
    identities = admission.invocations(invocations)
    pins = endpoint_pins(admission.binding)
    return {
        "nonce": admission.nonce,
        "invocations": identities,
        "rendered_units_sha256": digest(render_units(pins)),
        "limits": {"seconds": _PROBE_LIMIT, "kvm_api": 12, "guest_memory_mib": MEMORY_MIB},
        "roles": {
            role: {
                "target": (pins[role], PORT),
                "cross_role_target": (pins[other], PORT),
                "allowed_guest_tcp_streams": dict(_ALLOW),
                "denied_paths": {link: list(_DENY) for link in _LINKS},
                "credential_free": True,
                "required_bpf": ["ingress", "egress"],
                "connector_limit": CONNECTOR_LIMIT,
            }
            for role, other in zip(ROLES, reversed(ROLES), strict=True)
        },
        "preconditions": {
            "shared_lock": f"{STORE}/{COMMON_LOCK}",
            "profile_a_lock_contends": True,
            "profile_a_honors_recovery_fence": True,
            "owner_and_agent_separate_principals": True,
            "boot_both_guests_concurrently": True,
            "probe_qemus_and_connectors_gone": True,
        },
        "run": "NOT EXECUTED",
    }


def _required_unit(admission, role, pin):
    return {
        "user": f"dincharya-l2-{role}",
        "ip_address_deny": ["any"],
        "ip_address_allow": [f"{pin}/32"],
        "restrict_address_families": ["AF_UNIX", "AF_INET"],
        "protect_system": "strict",
        "protect_home": True,
        "no_new_privileges": True,
        "effective_capabilities": [],
        "device_policy": "closed",
        "device_allow": ["/dev/kvm rw"],
        "kill_mode": "control-group",
        "runtime_max_seconds": max(ENVIRONMENT["run_seconds"].values()),
        "restart": "no",
        "core_limit": 0,
        "inherited_sockets": [],
        "resource_limits": dict(ROLE_LIMITS),
        "read_write_paths": [runtime_path(admission.nonce, role)],
        "kvm_only": True,
        "loaded_libslirp_sha256": admission.binding["artifacts"]["libslirp"],
    }


@dataclass(frozen=True)
class ProbePass:
    specification_sha256: str
    nonce: str
    invocations: tuple
    checked_at: float
    cgroups: tuple


def verify_probes(admission, invocations, report, *, now):
    spec = probe_plan(admission, invocations)
    require(type(report) is dict and set(report) == {"specification_sha256", "preconditions", "roles",
                                                  "started", "finished"}
            and report["specification_sha256"] == digest(spec)
            and canonical(report["preconditions"]) == canonical(spec["preconditions"]), "probe scope differs")
    start, finish = report["started"], report["finished"]
    require(all(finite(value) for value in (start, finish, now)) and admission.started <= start < finish <= now
            and finish - start <= _PROBE_LIMIT and now - finish <= ENVIRONMENT["rpc_seconds"]
            and now < admission.deadline, "probe result is stale or outside its time budget")
    require(type(report["roles"]) is dict and set(report["roles"]) == set(ROLES), "role probe missing")
    cgroups = []
    for role in ROLES:
        row = report["roles"][role]
        scope = spec["roles"][role]
        unit, invocation = spec["invocations"][role]
        require(type(row) is dict and set(row) == {"unit", "invocation", "cgroup", "readback",
                                                 "kvm_api", "booted", "credentials_absent", "bpf",
                                                 "connections", "denials", "excess_stream_denied"},
                "incomplete role readback")
        require(row["unit"] == unit and row["invocation"] == invocation and
                isinstance(row["cgroup"], str) and row["cgroup"] == f"/system.slice/{unit}"
                and canonical(row["readback"]) == canonical(_required_unit(admission, role, scope["target"][0])),
                "role boundary readback differs")
        require(type(row["kvm_api"]) is int and row["kvm_api"] == 12 and row["booted"] is True and
                row["credentials_absent"] is True, "credential-free KVM boot unproven")
        require(row["excess_stream_denied"] is True, "connector concurrency cap unproven")
        bpf = row["bpf"]
        require(type(bpf) is dict and set(bpf) == {"ingress", "egress"} and
                all(type(program) is int and program > 0 for program in bpf.values()),
                "effective cgroup BPF attachments unproven")
        denials = {link: {path: "verified-denied" for path in _DENY} for link in _LINKS}
        require(row["denials"] == denials, "probe denial unproven")
        _verify_streams(row["connections"], scope["target"], finish - start)
        cgroups.append(row["cgroup"])
    return ProbePass(digest(spec), admission.nonce, tuple(spec["invocations"].items()), finish, tuple(cgroups))


def _verify_streams(batches, target, duration):
    require(type(batches) is dict and set(batches) == set(_ALLOW), "allowed connection proof missing")
    used = set()
    for name, count in _ALLOW.items():
        rows = batches[name]
        require(type(rows) is list and len(rows) == count, "unexpected number of connector streams")
        for row in rows:
            require(type(row) is dict and set(row) == {"connection", "target", "opened", "closed"} and
                    type(row["connection"]) is int and row["connection"] > 0 and row["connection"] not in used
                    and canonical(row["target"]) == canonical(target)
                    and finite(row["opened"]) and finite(row["closed"]) and 0 <= row["opened"] < row["closed"] <= duration,
                    "allowed connector stream is not distinct and pinned")
            used.add(row["connection"])
        if name == "concurrent":
            require(max(row["opened"] for row in rows) < min(row["closed"] for row in rows),
                    "concurrent streams did not overlap")
        if name == "repeated":
            require(rows[0]["closed"] <= rows[1]["opened"], "repeated streams did not run serially")


def require_probes(admission, invocations, proof, *, now):
    spec = probe_plan(admission, invocations)
    require(isinstance(proof, ProbePass) and proof.specification_sha256 == digest(spec)
            and proof.invocations == tuple(spec["invocations"].items()) and proof.nonce == admission.nonce
            and finite(proof.checked_at) and admission.started <= proof.checked_at <= now < admission.deadline
            and now - proof.checked_at <= ENVIRONMENT["rpc_seconds"], "fresh boundary proof required")
