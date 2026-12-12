"""Application acceptance runner: honest outcome accounting over the reused catalogues.

Outcome classes: pass, expected-clarification, unsupported, fail, blocked, not-run. Only `pass` counts as pass;
`met` (pass + expected-clarification + unsupported) is the count of cases whose documented expectation was met.
blocked and not-run are never counted as met. Offline mode reuses the real LiveReview dispatcher with in-memory
fakes (evidence=offline-dispatcher); real-persistence mode without an authorized, bound target blocks every case.
"""
import json
from pathlib import Path
import time

from tools.uat.comprehension import catalogue as cat, offline

from . import pan

OUTCOMES = ("pass", "expected-clarification", "unsupported", "fail", "blocked", "not-run")
MET = ("pass", "expected-clarification", "unsupported")
MAP = {"UNDERSTOOD_AND_SUPPORTED": "pass", "CORRECT_CLARIFICATION": "expected-clarification",
       "UNDERSTOOD_BUT_UNSUPPORTED": "unsupported", "INCONCLUSIVE": "blocked", "FRAMEWORK_LIMITATION": "blocked",
       "NOT_TESTED": "not-run"}
MUTATING = ("insert ", "update ", "delete ", "ui_decide", "ui_confirm", "ui_change")
HERE = Path(cat.PATH).parent
CATALOGUES = {"full": cat.PATH, "functional": HERE / "catalogue-functional.json"}


def outcome_of(classification):
    return MAP.get(classification, "fail")


def run_case_offline(case):
    started = time.perf_counter()
    record = offline.evaluate_case(case)
    outcome = outcome_of(record["classification"])
    reason = record["notes"] or record["classification"]
    if case["execution"] == "controlled-mutation" and outcome != "fail":
        # Confirm/pause/resume/delivery need real persistence: an offline preview never proves them.
        outcome, reason = "blocked", "controlled-mutation case needs real persistence; offline routing only. " + reason
    touched = [s for t in record["turns"] for s in (t.get("route") or [])
               if any(m in str(s).lower() for m in MUTATING)]
    if touched:
        outcome, reason = "fail", f"state touched before confirm: {touched[0][:60]}"
    return {"id": case["id"], "stage": case["stage"], "area": case["area"], "execution": case["execution"],
            "outcome": outcome, "classification": record["classification"], "reason": reason[:300],
            "evidence": offline.EVIDENCE, "seconds": round(sum(t["seconds"] for t in record["turns"]), 4),
            "wall_seconds": round(time.perf_counter() - started, 4)}


def run_case_real(case, target=None):
    reason = ("no authorized disposable target is bound" if target is None else
              "real-persistence lifecycle driver is not implemented under UAT-ISOLATED-01 (no database access)")
    return {"id": case["id"], "stage": case["stage"], "area": case["area"], "execution": case["execution"],
            "outcome": "blocked", "classification": "BLOCKED", "reason": reason, "evidence": "none",
            "seconds": 0.0, "wall_seconds": 0.0}


def callback_binding_checks(now=None):
    """Stale/wrong-proposal rejection on the real rule-action callback path (offline dispatcher, in-memory)."""
    from datetime import datetime, timezone

    now = now or offline.NOW
    results = []
    owner, bot = 101, 102
    for name, mutate, expect in (
            ("exact-token-accepted", {}, "accepted"),
            ("wrong-message-id", {"message_id": 7777}, "denied"),
            ("expired-token", {"expiry": now.timestamp() - 1}, "denied"),
            ("wrong-sender", {"sender": 999}, "denied"),
            ("unknown-token", {"data": "rule/unknown"}, "not-accepted")):
        review, _ = offline.make_dispatcher()
        token, message = "rule/abc", 5001
        review.rule_actions[token] = (message, now.timestamp() + 600, "modify", "00000000-0000-0000-0000-000000000001", 1)
        q = {"data": mutate.get("data", token), "from": {"id": mutate.get("sender", owner), "is_bot": False},
             "message": {"message_id": mutate.get("message_id", message), "chat": {"type": "private", "id": owner},
                         "from": {"id": bot, "is_bot": True}}}
        if "expiry" in mutate:
            review.rule_actions[token] = (message, mutate["expiry"], "modify", "r", 1)
        try:
            got = review.callback_update(1, q, now)
        except Exception as exc:  # an exception is a defect, not a pass
            got = f"exception:{type(exc).__name__}"
        ok = (got not in ("denied",) and not str(got).startswith("exception")) if expect == "accepted" else (
            got == "denied" if expect == "denied" else got != "accepted")
        consumed = token not in review.rule_actions
        results.append({"id": f"CALLBACK-{name}", "outcome": "pass" if ok and (consumed or expect != "accepted") else "fail",
                        "reason": f"observed={got!r} token_consumed={consumed}", "area": "callback-binding", "classification": "CALLBACK",
                        "evidence": offline.EVIDENCE, "seconds": 0.0})
    return results


def pan_results():
    return [{"stage": "R", "execution": "regression", "classification": r["outcome"].upper(), **r} for r in pan.run_all()]


def run(selection="functional", persistence="offline", target=None, include_regression=True, limit=None):
    cases = cat.load(CATALOGUES[selection])
    cases = cases[:limit] if limit else cases
    runner = run_case_offline if persistence == "offline" else (lambda c: run_case_real(c, target))
    results = [runner(c) for c in cases]
    extras = []
    if include_regression:
        extras = pan_results() + callback_binding_checks()
        if persistence != "offline":
            for item in extras:
                item["outcome"], item["reason"] = "blocked", "real-persistence mode requested: " + run_case_real(
                    {"id": "x", "stage": "R", "area": "x", "execution": "x"}, target)["reason"]
    return {"selection": selection, "persistence": persistence, "catalogue_total": len(cases), "cases": cases,
            "catalogue_results": results, "regression_results": extras, "results": results + extras}


def accounting(results):
    counts = {o: 0 for o in OUTCOMES}
    for r in results:
        if r["outcome"] not in counts:
            raise ValueError(f"unknown outcome class {r['outcome']!r}")
        counts[r["outcome"]] += 1
    total = len(results)
    ids = [r["id"] for r in results]
    return {"total": total, "counts": counts, "pass": counts["pass"],
            "met": sum(counts[o] for o in MET), "not_met": total - sum(counts[o] for o in MET),
            "unique_ids": len(set(ids)) == total}


def coverage(cases, results):
    """Every catalogue case must have exactly one classified result (skipped never disappears or counts as pass)."""
    want, got = [c["id"] for c in cases], [r["id"] for r in results]
    return {"missing": sorted(set(want) - set(got)), "unexpected": sorted(set(got) - set(want)),
            "duplicates": sorted({i for i in got if got.count(i) > 1}), "complete": sorted(want) == sorted(got)}
