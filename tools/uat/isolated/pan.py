"""PAN-14 / PAN-15 regression checks against the real application and calendar code (offline).

Expected values derive from the requirement, never from observed output. A case that needs the real astronomy
kernel or generated reviewed profiles (not in the repository, no network) is reported BLOCKED, never faked.
"""
from datetime import date, datetime, timezone
import json
from pathlib import Path
import sys

from tools.uat.comprehension import offline

REPO = Path(__file__).resolve().parents[3]
CATALOGUE = Path(__file__).with_name("catalogue-pan-regression.json")
PENDING = "OWNER-REPORTED-TEXT-PENDING"
RULE = dict(frequency="monthly", month=None, convention="amanta", intercalation="both", repeated="review",
            birth_basis="explicit_rule")
SOURCE = b"UAT-ISOLATED-01 coverage lookup input (pin only; not a qualification)"


def load():
    return json.loads(CATALOGUE.read_text(encoding="utf-8"))


def reviewed_windows():
    """The two actual adjacent reviewed windows: the incident window and the 2027 forecast manifest window."""
    sys.path.insert(0, str(REPO / "tests"))
    try:
        from calendar_publication_inventory import INCIDENT_WINDOW
    finally:
        sys.path.remove(str(REPO / "tests"))
    manifest = json.loads((REPO / "docs/evidence/forecast-2027/inventory.json").read_text())["window"]
    return INCIDENT_WINDOW, (date.fromisoformat(manifest["first"]), date.fromisoformat(manifest["end_exclusive"]))


def result(case, outcome, reason, observed=None):
    return {"id": case["id"], "outcome": outcome, "reason": reason, "observed": observed, "evidence": "offline-real-code",
            "area": case["area"], "seconds": 0.0}


def run_dispatch(case):
    now = datetime.fromisoformat(case["now"]).astimezone(timezone.utc)
    review, log = offline.make_dispatcher()
    obs = offline.run_turn(review, log, case["text"], 1, now)
    if obs["exception"]:
        return result(case, "fail", f"exception in the dispatch/emit path: {obs['exception']}", None)
    preview = obs["preview"]
    want = case["expect"]
    if preview is None:
        return result(case, "fail", f"no preview; reply={str(obs['reply'])[:90]!r} exception={obs['exception']}", None)
    got = {"frequency": preview["frequency"], "date": preview["date"], "time": preview["time"]}
    if got != want:
        return result(case, "fail", f"expected {want}, observed {got}", got)
    if obs["sql"] or obs["decision_attempted"]:
        return result(case, "fail", "state touched before confirm", got)
    return result(case, "pass", "Gregorian annual mode preserved and rolled to the next calendar date (not a lunar qualification)", got)


def run_conversation(case):
    """Real LiveReview dispatcher, deterministic clock (Dec 2026 IST). Passes only when the parsed intent reaches the
    lunar preview request with every expected field; the calendar-dependent profile selection is a separate blocked case."""
    now = datetime.fromisoformat(case["now"]).astimezone(timezone.utc)
    review, log = offline.make_dispatcher()
    last = None
    for number, text in enumerate(case["turns"], 1):
        last = offline.run_turn(review, log, text, number, now)
        if last["exception"]:
            return result(case, "fail", f"turn {number} exception: {last['exception']}", None)
        if last["needs_live"]:
            return result(case, "blocked", f"turn {number} needs live data: {last['needs_live']}", None)
    intent = last["lunar"]
    if intent is None:
        return result(case, "fail", f"no lunar preview request reached; last reply {str(last['reply'])[:100]!r}", None)
    wrong = {k: (v, intent.get(k)) for k, v in case["expect"].items() if intent.get(k) != v}
    if wrong:
        return result(case, "fail", f"intent mismatch (expected, observed): {wrong}", intent)
    return result(case, "pass", "dispatcher parsed the exact intent (offline, intent-parse only; no profile selection or preview)", intent)


def coverage_bytes(entries):
    from dincharya.lunar_candidate import _ENGINE_ROOT
    from dincharya.lunar_persistence import canonical, digest, engine_digest

    data = dict(version=1, engine_sha256=engine_digest(_ENGINE_ROOT), source_sha256=digest(SOURCE), location="delhi",
                timezone="Asia/Kolkata", guard_seconds=300, publisher_seconds=90, entries=entries)
    raw = canonical(data).encode("ascii")
    return raw, digest(raw)


def run_pair(case):
    from dincharya.lunar_candidate import prepare_pair

    (a_first, a_end), (b_first, b_end) = reviewed_windows()
    window = {"A": (a_first, a_end), "B": (b_first, b_end)}
    ordinal = case.get("krishna_ordinal", 26)
    shukla, krishna = dict(RULE, ordinal=11), dict(RULE, ordinal=ordinal)

    def entry(rule, which):
        first, end = window[which]
        return dict(rule=rule, first=first.isoformat(), end=end.isoformat(), evidence="partial")

    entries = [entry(dict(RULE, ordinal=o), w) for o, w in case["coverage"]]
    raw, raw_digest = coverage_bytes(entries)
    first, end = window[case["request_window"]]
    try:
        prepare_pair(shukla, krishna, first, end, coverage=raw, coverage_digest=raw_digest, source_manifest=SOURCE,
                     kernel=Path("/nonexistent-uat-kernel"), wheels={}, as_of=date(2026, 12, 12))
    except (ValueError, OSError) as exc:
        message = str(exc)
        if message in case["expect_error"]:
            return result(case, "pass", f"fail-closed as required: {message}", message)
        if case.get("reaches_kernel") and isinstance(exc, FileNotFoundError) and "nonexistent-uat-kernel" in message:
            return result(case, "blocked", "reached the astronomy kernel step; reviewed profiles and kernel are not "
                          "available offline, no qualification is fabricated", message)
        return result(case, "fail", f"expected one of {case['expect_error']!r}, observed {message!r}", message)
    return result(case, "fail", "accepted coverage that must be refused", None)


def run_window(case):
    a, b = reviewed_windows()
    today = date.fromisoformat(case.get("today", "2026-12-12"))
    checks = {"adjacent": a[1] == b[0], "contiguous_no_overlap": a[0] < a[1] == b[0] < b[1],
              "each_within_366_days": all((e - f).days <= 366 for f, e in (a, b))}
    if case["kind"] == "deployed-date":
        checks["today_in_incident_window"] = a[0] <= today < a[1]
    ok = all(checks.values())
    return result(case, "pass" if ok else "fail", "window-arithmetic only (not qualification evidence): "
                  + json.dumps(checks, sort_keys=True), checks)


def run_case(case):
    try:
        return _run_case(case)
    except Exception as exc:  # an unexpected exception is a failure, never blocked
        return result(case, "fail", f"unexpected {type(exc).__name__}: {str(exc)[:120]}", None)


def _run_case(case):
    kind = case["kind"]
    if kind == "dispatch":
        return run_dispatch(case)
    if kind == "conversation":
        return run_conversation(case)
    if kind == "pair":
        return run_pair(case)
    if kind in ("window", "deployed-date"):
        return run_window(case)
    if kind == "pending":
        return result(case, "not-run", f"{PENDING}: the exact owner-reported wording was not supplied")
    return result(case, "blocked", case["blocked_reason"])


def run_all():
    return [run_case(case) for case in load()]
