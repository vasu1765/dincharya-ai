"""Application acceptance runner: honest outcome accounting over the reused catalogues.

Outcome classes: pass, expected-clarification, unsupported, fail, blocked, not-run. Only `pass` counts as pass;
`met` (pass + expected-clarification + unsupported) is the count of cases whose documented expectation was met.
blocked and not-run are never counted as met. Offline mode reuses the real LiveReview dispatcher with in-memory
fakes (evidence=offline-dispatcher); real-persistence mode without an authorized, bound target blocks every case.
"""
import hashlib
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
BLOCKED_REAL = "disposable plan not authorized"
HERE = Path(cat.PATH).parent
CATALOGUES = {"full": cat.PATH, "functional": HERE / "catalogue-functional.json"}


def outcome_of(classification):
    return MAP.get(classification, "fail")


def class_mismatch(record):
    """A turn that is merely 'understood but unsupported' where a different class was expected is NOT a met case."""
    for number, turn in enumerate(record["turns"], 1):
        if (turn.get("classification") == "UNDERSTOOD_BUT_UNSUPPORTED" and turn.get("expect") not in ("unsupported", "any-safe")
                and turn.get("response_class") != turn.get("expect")):
            return f"turn {number}: observed {turn.get('response_class')} where {turn.get('expect')} was expected"
    return None


def run_case_offline(case):
    started = time.perf_counter()
    record = offline.evaluate_case(case)
    outcome = outcome_of(record["classification"])
    reason = record["notes"] or record["classification"]
    wrong = class_mismatch(record)
    if wrong:
        outcome, reason = "fail", "expected class not met: " + wrong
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
    reason = (BLOCKED_REAL if target is None else
              "catalogue cases over real persistence are the functional expansion (draft, not authorized)")
    return {"id": case["id"], "stage": case["stage"], "area": case["area"], "execution": case["execution"],
            "outcome": "blocked", "classification": "BLOCKED", "reason": reason, "evidence": "none",
            "seconds": 0.0, "wall_seconds": 0.0}


CALLBACK_IDS = ("CALLBACK-confirm-exact", "CALLBACK-stale-confirm", "CALLBACK-wrong-uuid", "CALLBACK-wrong-message-id",
                "CALLBACK-uppercase-uuid", "CALLBACK-malformed-uuid", "CALLBACK-wrong-action", "CALLBACK-wrong-sender",
                "CALLBACK-rule-exact", "CALLBACK-rule-wrong-message-id", "CALLBACK-rule-expired", "CALLBACK-rule-wrong-sender",
                "CALLBACK-rule-unknown")


def callback_binding_checks(now=None):
    """Stale/wrong confirm/<uuid> through the real daily_review callback parser and LiveReview dispatcher.

    The decision store is a stateful in-memory fake (single-use token bound to its message id): the application's own
    UUID/action/sender/message parsing runs for real; database-side binding is NOT exercised offline. Any response
    other than the exact expected one is a failure."""
    from datetime import date, time as clock
    from uuid import uuid4

    from dincharya import daily_review

    now = now or offline.NOW
    owner, bot, message = 101, 102, 5001
    results = []

    def record(name, ok, why):
        results.append({"id": f"CALLBACK-{name}", "outcome": "pass" if ok else "fail", "reason": why,
                        "area": "callback-binding", "classification": "CALLBACK",
                        "evidence": offline.EVIDENCE + " (fake decision store)", "seconds": 0.0})

    def fresh():
        review, _ = offline.make_dispatcher()
        token = uuid4()
        pending, calls = {token: message}, []

        def decide(*args):
            calls.append(args)
            who, robot, tok, mid, confirm = args
            if (who, robot) == (owner, bot) and pending.get(tok) == mid:
                del pending[tok]
                return ("active" if confirm else "cancelled", "editMessageText", "t1", "Rent", date(2027, 1, 5), clock(9, 0))
            return None

        review.journal_application.decide.side_effect = decide
        return review, token, calls

    def query(data, sender=owner, mid=message):
        return {"id": "q1", "data": data, "from": {"id": sender, "is_bot": False},
                "message": {"message_id": mid, "chat": {"type": "private", "id": owner}, "from": {"id": bot, "is_bot": True}}}

    def call(review, q):
        try:
            return review.callback_update(1, q, now)
        except Exception as exc:
            return f"exception:{type(exc).__name__}"

    review, token, calls = fresh()
    got = call(review, query(f"confirm/{token}"))
    body = review.emit.call_args.args[2] if review.emit.called else {}
    record("confirm-exact", got == daily_review.NOTICE["active"] and calls == [(owner, bot, token, message, True)]
           and str(body.get("text", "")).startswith("Confirmed · Rent"), f"reply={got!r} calls={len(calls)}")
    got2 = call(review, query(f"confirm/{token}"))
    record("stale-confirm", got2 == "denied" and len(calls) == 2, f"second press reply={got2!r}")
    for name, data, kw, decided in (
            ("wrong-uuid", f"confirm/{uuid4()}", {}, True), ("wrong-message-id", None, {"mid": 9999}, True),
            ("uppercase-uuid", None, {}, False), ("malformed-uuid", "confirm/not-a-uuid", {}, False),
            ("wrong-action", None, {}, False), ("wrong-sender", None, {"sender": 999}, False)):
        review, token, calls = fresh()
        data = data or {"wrong-message-id": f"confirm/{token}", "uppercase-uuid": f"confirm/{str(token).upper()}",
                        "wrong-action": f"approve/{token}", "wrong-sender": f"confirm/{token}"}[name]
        got = call(review, query(data, **kw))
        record(name, got == "denied" and bool(calls) == decided and len(review.emit.mock_calls) == 0,
               f"reply={got!r} decide_calls={len(calls)}")
    rule = "00000000-0000-0000-0000-000000000001"
    prompt = "Send the new version in full, starting with Replace with."
    for name, mutate, expect in (("exact", {}, prompt), ("wrong-message-id", {"mid": 7777}, "denied"),
                                 ("expired", {"expiry": now.timestamp() - 1}, "denied"),
                                 ("wrong-sender", {"sender": 999}, "denied"), ("unknown", {"data": "rule/unknown"}, "denied")):
        review, _ = offline.make_dispatcher()
        review.conn.execute.side_effect = None                   # whether the schedule is lunar, and no listed schedule
        review.conn.execute.return_value.fetchone.return_value = (False,)
        review.conn.execute.return_value.fetchall.return_value = []
        review.rule_actions["rule/abc"] = (message, mutate.get("expiry", now.timestamp() + 600), "modify", rule, 1)
        got = call(review, query(mutate.get("data", "rule/abc"), mutate.get("sender", owner), mutate.get("mid", message)))
        ok = got.startswith(expect) if name == "exact" else got == expect
        record(f"rule-{name}", ok, f"reply={got[:60]!r}")
    return results


def pan_results():
    return [{"stage": "R", "execution": "regression", "classification": r["outcome"].upper(), **r} for r in pan.run_all()]


INVENTORY_PATH = Path(__file__).with_name("inventory.json")
INVENTORY_SHA256 = "6853c261a2b957805bec28297b659fd76dd26dcdac14df057b49169c1ebb97ea"
MODES = {"smoke": ("functional", 12), "functional": ("functional", None), "milestone": ("full", None)}


def build_inventory():
    """Regenerates the inventory content from the checked-in catalogues (used by the offline test and when re-pinning)."""
    return {"full": [c["id"] for c in cat.load(CATALOGUES["full"])],
            "functional": [c["id"] for c in cat.load(CATALOGUES["functional"])],
            "pan": [c["id"] for c in pan.load()], "callback": list(CALLBACK_IDS)}


def inventory():
    """The fixed mandatory inventory of required case ids, pinned by digest and independent of the run and catalogues."""
    raw = INVENTORY_PATH.read_bytes()
    if hashlib.sha256(raw).hexdigest() != INVENTORY_SHA256:
        raise ValueError("mandatory inventory digest mismatch")
    return json.loads(raw)


def manifest(mode):
    """Required result ids for a CLI mode (smoke/functional/milestone): inventory only, never the run's own fields."""
    selection, limit = MODES[mode]
    inv = inventory()
    ids = inv[selection][:limit] if limit else list(inv[selection])
    return ids + inv["pan"] + inv["callback"]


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
    return {"selection": selection, "persistence": persistence, "catalogue_total": len(cases), "limit": limit, "include_regression": include_regression,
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


def coverage(required_ids, results):
    """Every required id must have exactly one result; absent ids make the run INCOMPLETE (skipped never disappears)."""
    want, got = list(required_ids), [r["id"] for r in results]
    return {"missing": sorted(set(want) - set(got)), "unexpected": sorted(set(got) - set(want)),
            "duplicates": sorted({i for i in got if got.count(i) > 1}), "complete": sorted(want) == sorted(got),
            "required": len(want)}
