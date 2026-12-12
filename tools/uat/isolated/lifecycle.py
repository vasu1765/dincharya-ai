"""Real-persistence lifecycle driver (UNEXECUTED under UAT-ISOLATED-01).

The control flow below is written against a narrow Harness protocol and is unit-tested only with fakes that model a
correct application and several deliberately broken ones. NOTHING here has run against PostgreSQL or the real
LiveReview callback path: no database access is permitted under this assignment.

Missing (not stubbed): PgHarness, the concrete Harness binding the real LiveReview (daily_review callback path) to a
bound disposable PostgreSQL connection with RecordedTransport, following tests/experimental_unified/gateway_journey.py
(connect/role switching, AuthorityJournal, JournalOperations) and occurrence_fixtures.py (synthetic occurrences).
Also missing: the deterministic clock seam wiring for reminder delivery (only where the application already injects a
clock) and oracle execution against a live cursor.

Harness protocol (all methods synchronous):
  oracle() -> snapshot dict (oracle.snapshot over an independent SQL cursor)
  send(text, now) -> {"proposal": uuid-str, "message_id": int, "buttons": [callback_data, ...]}
  press(callback_data, message_id, now) -> reply text or "denied"
  command(text, now) -> {"rule": uuid-str, "message_id": int, "buttons": {...}}   (/rules etc.)
  deliver_due(now) -> list of (slot_id, message_id)   (the delivery worker run once)
  cleanup() -> None
"""
from . import oracle

UNEXECUTED = True
BLOCKED_REASON = "disposable plan not authorized"
SCENARIOS = ("preview-no-mutation", "confirm-exact-uuid", "stale-proposal-rejected", "wrong-uuid-rejected",
             "cancel-via-rules", "modify", "pause-resume", "reminder-delivery-no-duplicate", "cleanup-verified")


def _result(name, ok, reason):
    return {"id": f"LIFECYCLE-{name}", "outcome": "pass" if ok else "fail", "reason": reason, "area": "lifecycle",
            "classification": "LIFECYCLE", "evidence": "real-persistence (UNEXECUTED driver)" , "seconds": 0.0}


def _expect(harness, name, check):
    try:
        ok, reason = check()
    except AssertionError as exc:
        ok, reason = False, f"oracle assertion: {exc}"
    except Exception as exc:  # an unexpected exception is a failure, never a skip
        ok, reason = False, f"unexpected {type(exc).__name__}: {exc}"
    return _result(name, ok, reason)


def run(harness, now, later):
    """Run every scenario in order against a bound harness; returns one result per scenario in SCENARIOS order."""
    results, baseline = [], harness.oracle()
    ctx = {}

    def preview():
        before = harness.oracle()
        ctx["p"] = harness.send("Schedule lifecycle check tomorrow at 09:00", now)
        oracle.assert_preview_only(before, harness.oracle())
        confirm = [b for b in ctx["p"]["buttons"] if b.startswith("confirm/")]
        return (len(confirm) == 1, "preview issued, no mutation before confirm" if confirm else "no confirm button")

    def confirm_exact():
        p = ctx["p"]
        reply = harness.press(f"confirm/{p['proposal']}", p["message_id"], now)
        oracle.assert_exact_binding(harness.oracle(), p["proposal"], "active")
        return (reply != "denied", f"confirm accepted: {reply!r}")

    def stale():
        p = ctx["p"]
        before = harness.oracle()
        reply = harness.press(f"confirm/{p['proposal']}", p["message_id"], later)  # already decided
        oracle.assert_no_mutation(before, harness.oracle(), "after stale confirm")
        return (reply == "denied", f"stale confirm reply {reply!r}")

    def wrong():
        q = harness.send("Schedule second lifecycle check tomorrow at 10:00", now)
        ctx["q"] = q
        before = harness.oracle()
        bogus = "00000000-0000-4000-8000-000000000000"
        reply = harness.press(f"confirm/{bogus}", q["message_id"], now)
        reply2 = harness.press(f"confirm/{ctx['p']['proposal']}", q["message_id"], now)  # other proposal's uuid
        oracle.assert_no_mutation(before, harness.oracle(), "after wrong uuid")
        return (reply == "denied" and reply2 == "denied", f"wrong uuid replies {reply!r}, {reply2!r}")

    def cancel():
        q = ctx["q"]
        harness.press(f"confirm/{q['proposal']}", q["message_id"], now)
        rules = harness.command("/rules", now)
        reply = harness.press(rules["buttons"]["cancel"], rules["message_id"], now)
        oracle.assert_exact_binding(harness.oracle(), q["proposal"], "cancelled")
        return (reply != "denied", f"cancel via /rules: {reply!r}")

    def modify():
        rules = harness.command("/rules", now)
        reply = harness.press(rules["buttons"]["modify"], rules["message_id"], now)
        return (reply != "denied", f"modify prompt: {reply!r}")

    def pause_resume():
        rules = harness.command("/rules", now)
        a = harness.press(rules["buttons"]["pause"], rules["message_id"], now)
        mid = harness.oracle()
        b = harness.press(rules["buttons"]["resume"], rules["message_id"], later)
        return (a != "denied" and b != "denied" and mid != harness.oracle(), f"pause {a!r} resume {b!r}")

    def delivery():
        first = harness.deliver_due(later)
        second = harness.deliver_due(later)
        if not first:
            return (False, "no reminder delivered when due")
        ids = [m for _, m in first]
        return (len(set(ids)) == len(ids) and second == [], f"delivered {len(first)}; second pass delivered {len(second)}")

    def cleaned():
        harness.cleanup()
        oracle.assert_clean(harness.oracle(), baseline)
        return (True, "oracle state equals the pre-test baseline")

    for name, check in zip(SCENARIOS, (preview, confirm_exact, stale, wrong, cancel, modify, pause_resume, delivery, cleaned)):
        results.append(_expect(harness, name, check))
    return results
