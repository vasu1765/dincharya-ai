"""G-1 credential-removal evaluation for one Profile B run (L2R-HOST-COMPLETE-02). Source only, FENCED, PROPOSED.

`evaluate(host_record, guest_teardowns)` joins the host witness record (`host_witness.collect`) with the two guests' typed
teardown results and answers one question: is there positive evidence, on the host AND inside both guests, that no
credential survives the run? It returns "removed" only when every host witness, every item of both guests, both guest
stops and the run nonce agree. Host media zeroization alone is never sufficient. It never raises, reads no file and no
credential; any absent, malformed, contradictory or unverifiable input yields "uncertain" with a fixed reason.

Nothing consumes the result yet: `e2e.cleanup_ok` is unchanged and the stack keeps reporting `secrets: "unverified"`
until review adopts docs/engineering/L2R-G1-EVIDENCE-CONTRACT.md.
"""

from . import ROLES, canonical, hex_value
from . import cleanup, custody, host_witness, provision

VERSION = 1
HOST_ITEMS = host_witness.WITNESSES
GUEST_ITEMS = ("processes", "credential_files", "temporary_storage", "session_persistence", "persistent_copies",
               "core_dumps")
MAX_SCANNED = 10_000_000
REMOVED, UNCERTAIN = "removed", "uncertain"


def _int(value, low=0, high=None):
    return type(value) is int and value >= low and (high is None or value <= high)


def _host_positive(name, row):
    """Reasons the host witness row does not carry the positive facts its state claims."""
    facts = row.get("facts")
    if type(facts) is not dict:
        return ["facts missing"]
    bad = []
    if name == "processes":
        if not _int(facts.get("processes_scanned"), 1) or any(
                facts.get(key) != [] for key in ("qemu_pids", "connector_pids", "supervisor_pids", "media_holders")):
            bad.append("process scan lacks positive evidence")
        if set(facts.get("roles", {})) != set(ROLES) or any(
                type(r) is not dict or r.get("cgroup_procs") != [] or r.get("cgroup_walk_complete") is not True
                for r in facts.get("roles", {}).values()):
            bad.append("role cgroups not proven empty")
    elif name == "overlays":
        roles = facts.get("roles")
        if facts.get("backing_identity_unchanged") is not True or type(roles) is not dict or set(roles) != set(ROLES) \
                or any(type(r) is not dict or r.get("removed") is not True or r.get("chain_validated") is not True
                       for r in roles.values()):
            bad.append("overlay chain or removal unproven")
    elif name == "temp_storage":
        if facts.get("run_tree_removed") is not True or facts.get("private_tmp_leftovers") != 0 \
                or facts.get("private_tmp_confined") is not True:
            bad.append("run tree or private temporary storage unproven")
    elif name == "snapshots":
        if facts.get("argv_snapshot_free") is not True:
            bad.append("snapshot-free invocation unproven")
    elif name == "credential_media":
        roles = facts.get("roles")
        if type(roles) is not dict or set(roles) != set(ROLES) or any(
                type(r) is not dict or set(r) != host_witness.CREDENTIAL_NAMES or any(
                    type(e) is not dict or e.get("zeroized_before_unlink") is not True or e.get("absent_after") is not True
                    or not _int(e.get("wipe_size"), 1)
                    or e.get("readback_zero_sha256") != cleanup.zero_digest(e["wipe_size"])
                    for e in r.values()) for r in roles.values()):
            bad.append("credential media zeroization or absence unproven")
    elif name == "persistent_copies":
        if facts.get("tmpfs") is not True or facts.get("dumps_disabled") is not True or facts.get("swap_off") is not True \
                or not _int(facts.get("roots_scanned"), 1):
            bad.append("persistent copy scan lacks positive evidence")
    return bad


def _host(record, nonce, reasons):
    items = {}
    ok = type(record) is dict and record.get("version") == host_witness.VERSION and type(record.get("witnesses")) is dict \
        and set(record["witnesses"]) == set(HOST_ITEMS)
    if not ok:
        reasons.append("host: witness record missing or malformed")
        return {name: UNCERTAIN for name in HOST_ITEMS}
    if record.get("nonce") != nonce:
        reasons.append("host: nonce differs")
    for name in HOST_ITEMS:
        row = record["witnesses"][name]
        state = UNCERTAIN
        if type(row) is not dict or row.get("state") not in (REMOVED, UNCERTAIN) or type(row.get("reasons")) is not list:
            reasons.append(f"host.{name}: malformed")
        elif row["state"] != REMOVED:
            reasons.append(f"host.{name}: uncertain")
        elif row["reasons"] or (bad := _host_positive(name, row)):
            reasons.append(f"host.{name}: {'contradictory reasons' if row['reasons'] else bad[0]}")
        else:
            state = REMOVED
        items[name] = state
    return items


def _guest(role, entry, nonce, reasons):
    blank = {name: {"state": UNCERTAIN, "scanned": 0} for name in GUEST_ITEMS}
    if type(entry) is not dict or set(entry) != {"nonce", "teardown"}:
        reasons.append(f"guest.{role}: teardown missing")
        return False, blank
    if entry["nonce"] != nonce:
        reasons.append(f"guest.{role}: nonce differs")
    result = entry["teardown"]
    if type(result) is not dict or set(result) != {"role", "stopped", "items"} or result["role"] != role \
            or type(result["items"]) is not dict or set(result["items"]) != set(GUEST_ITEMS):
        reasons.append(f"guest.{role}: teardown malformed")
        return False, blank
    stopped = result["stopped"] is True
    if not stopped:
        reasons.append(f"guest.{role}: not stopped")
    items = {}
    for name in GUEST_ITEMS:
        row = result["items"][name]
        if type(row) is not dict or set(row) != {"state", "scanned"} or row["state"] not in (REMOVED, UNCERTAIN) \
                or not _int(row["scanned"], 0, MAX_SCANNED):
            reasons.append(f"guest.{role}.{name}: malformed")
            items[name] = {"state": UNCERTAIN, "scanned": 0}
        elif row["state"] != REMOVED:
            reasons.append(f"guest.{role}.{name}: uncertain")
            items[name] = {"state": UNCERTAIN, "scanned": row["scanned"]}
        elif row["scanned"] < 1 or (name == "credential_files" and row["scanned"] != len(custody.FIELDS[role])):
            reasons.append(f"guest.{role}.{name}: removed without evidence")
            items[name] = {"state": UNCERTAIN, "scanned": row["scanned"]}
        else:
            items[name] = {"state": REMOVED, "scanned": row["scanned"]}
    return stopped, items


def evaluate(host_record, guest_teardowns):
    """`guest_teardowns` is {"app": {"nonce": N, "teardown": <typed result>}, "client": {...}}; the nonce is the run's,
    attached by the host that issued the command on the nonce-bound authenticated channel. Never raises."""
    reasons = []
    try:
        nonce = host_record.get("nonce") if type(host_record) is dict else None
        if not hex_value(nonce, 32):
            reasons.append("host: run nonce invalid")
            nonce = None
        items = {"host": _host(host_record, nonce, reasons), "guest": {}}
        stopped = {}
        grouped = guest_teardowns if type(guest_teardowns) is dict and set(guest_teardowns) == set(ROLES) else None
        if grouped is None:
            reasons.append("guest: teardown for both roles required")
        for role in ROLES:
            stopped[role], items["guest"][role] = _guest(role, (grouped or {}).get(role), nonce, reasons)
        removed = (nonce is not None and grouped is not None and not reasons
                   and all(state == REMOVED for state in items["host"].values())
                   and all(row["state"] == REMOVED for role in ROLES for row in items["guest"][role].values())
                   and all(stopped.values()))
        record = {"version": VERSION, "nonce": nonce if nonce else "invalid",
                  "status": REMOVED if removed else UNCERTAIN, "items": items,
                  "guests_stopped": {role: bool(stopped.get(role)) for role in ROLES}, "reasons": sorted(set(reasons))}
        if provision.scan_for_credentials(canonical(record).decode("ascii"), hashes=False):
            raise ValueError
    except Exception:
        record = {"version": VERSION, "nonce": "invalid", "status": UNCERTAIN,
                  "items": {"host": dict.fromkeys(HOST_ITEMS, UNCERTAIN),
                            "guest": {role: {name: {"state": UNCERTAIN, "scanned": 0} for name in GUEST_ITEMS}
                                      for role in ROLES}},
                  "guests_stopped": dict.fromkeys(ROLES, False), "reasons": ["record withheld"]}
    return record
