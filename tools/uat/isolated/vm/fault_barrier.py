"""Settlement-barrier witness ordering and same-cluster continuity for the unknown-outcome fault (pure; no I/O).

The reviewed seam is EXTERNAL to the product. A guest-side transport wrapper forwards the worker's Bot API request,
observes the first upstream response byte (the transport acknowledgement) and then WITHHOLDS the response from the worker
(the settlement barrier). The worker therefore cannot commit a durable settlement. The process controller kills the exact
worker while the barrier is held. Both emit one totally ordered witness (`seq`). This module only judges that log:

    send-begin < transport-ack < barrier-held < kill-issued < process-gone

and no `settlement-commit` at all. (The reservation itself is
cross-checked against the independent SQL snapshot, since a transport wrapper cannot see the database.) A kill before the acknowledgement is a PRE-SEND window (uncertain quarantine, never the
unknown-outcome case), one after a settlement commit is POST-SETTLEMENT. Neither can support the unknown-outcome verdict.
Offline logic only: native timing of the real wrapper and controller needs independent qualification.
"""

from . import finite
from .fault import Inconclusive
from ..telegram import l2r_protocol

UNKNOWN_WINDOW, PRE_SEND, POST_SETTLEMENT, INVALID = "UNKNOWN-OUTCOME-WINDOW", "PRE-SEND", "POST-SETTLEMENT", "INVALID"
ORDER = ("send-begin", "transport-ack", "barrier-held", "kill-issued", "process-gone")


def _identity(handoff):
    return (handoff["operation"], handoff["attempt"], handoff["lease_token"])


def classify(events, handoff, killed_wall):
    """Return one window class. Anything not exactly the reviewed ordering for THIS lease is INVALID."""
    if type(events) is not list or not events:
        return INVALID
    try:
        for event in events:
            l2r_protocol.witness_event(event)
        seqs = [event["seq"] for event in events]
        kinds = [event["kind"] for event in events]
        if seqs != sorted(set(seqs)) or any(
                (event["operation"], event["attempt"], event["lease_token"]) != _identity(handoff) for event in events):
            return INVALID
        if "kill-issued" not in kinds:
            return INVALID
        killed = kinds.index("kill-issued")
        acked = kinds.index("transport-ack") if "transport-ack" in kinds else None
        if "settlement-commit" in kinds and kinds.index("settlement-commit") < killed:
            return POST_SETTLEMENT
        if acked is None or acked > killed:
            return PRE_SEND
        if tuple(kinds) != ORDER:
            return INVALID
        gone = events[-1]
        if (gone["pid"] != handoff["worker_pid"] or gone["start_ticks"] != handoff["worker_start_ticks"]
                or not finite(killed_wall) or gone["wall"] != killed_wall
                or any(event["pid"] not in (0, handoff["worker_pid"]) for event in events)):
            return INVALID
        return UNKNOWN_WINDOW
    except (KeyError, TypeError, l2r_protocol.ProtocolError):
        return INVALID


def require_unknown_window(events, handoff, killed_wall):
    window = classify(events, handoff, killed_wall)
    if window != UNKNOWN_WINDOW:
        raise Inconclusive(f"kill window is {window}: not strictly after transport acknowledgement and before settlement")
    return window


def require_same_cluster(before, after, handoff):
    """Recovery must act on the SAME running cluster: same system identifier AND the same postmaster instance."""
    keys = ("system_id", "postmaster_pid", "postmaster_start_ticks")
    try:
        ok = (all(before[k] == after[k] for k in keys) and before["system_id"] == handoff["database"]
              and all(type(before[k]) is not bool for k in keys))
    except (KeyError, TypeError):
        ok = False
    if not ok:
        raise Inconclusive("recovery cluster differs from the cluster at the verified kill (different or recreated)")
    return True
