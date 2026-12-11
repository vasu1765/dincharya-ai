"""Catalogue accounting: every case has exactly one execution disposition (mirrors the runner's manifest rule)."""
from . import catalogue as cat

BUCKETS = ("live", "stage-A-superseded", "controlled-mutation", "offline-only")
LIVE_CLASSES = ("live-read", "live-preview", "live-conversation")


def disposition(case):
    """(bucket, reason). Order: stage A, then Stage G / controlled-mutation, then live B-F, else offline-only."""
    if case["stage"] == "A":
        return "stage-A-superseded", "replaced by the runner's fixed stage A checkpoint"
    if case["stage"] == "G" or case["execution"] == "controlled-mutation":
        return "controlled-mutation", "Stage G scope: needs a synthetic fixture, Confirm, pause/resume or delivery (separate authorization)"
    if case["execution"] in LIVE_CLASSES and case["stage"] in "BCDEF":
        return "live", f"Stage {case['stage']} manifest ({case['execution']})"
    if case["intent"] == "settings-change":
        reason = "settings changes need a preview and Confirm; never part of the non-mutating run"
    elif case["prerequisites"]:
        reason = "needs a fixture: " + case["prerequisites"]
    else:
        reason = case["rationale"].split(". ")[0][:110]
    return "offline-only", reason


def ambiguous(case):
    """True when more than one bucket's own criterion applies to the case."""
    criteria = (case["stage"] == "A", case["stage"] == "G" or case["execution"] == "controlled-mutation",
                case["execution"] in LIVE_CLASSES and case["stage"] in "BCDEF", case["execution"] == "offline-only")
    return sum(criteria) != 1


def reconcile(cases):
    rows = {b: [] for b in BUCKETS}
    for case in cases:
        bucket, reason = disposition(case)
        rows[bucket].append((case["id"], reason))
    return {"total": len(cases), "counts": {b: len(v) for b, v in rows.items()}, "cases": rows,
            "ambiguous": [c["id"] for c in cases if ambiguous(c)]}
