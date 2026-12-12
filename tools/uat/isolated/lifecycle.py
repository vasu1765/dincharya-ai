"""Real-persistence lifecycle driver (control flow shared by the native smoke and the functional-expansion draft).

Evidence labels: results carry evidence='real-persistence' only when produced through pgharness.PgHarness against a
bound disposable PostgreSQL (UNEXECUTED under UAT-ISOLATED-02). Runs through FakeHarness in tests carry
evidence='fake-harness' and can never be mistaken for real persistence.

Harness protocol (synchronous). `evidence` attribute names the evidence class.
  oracle() -> snapshot dict from independent SQL (oracle.snapshot)
  preview(text, now) -> {"proposal": uuid, "message_id": int, "confirm": data, "cancel": data}
  press(data, message_id, now) -> reply text or "denied"
  rules(now) -> {rule_id: {"cancel": (data, message_id), "modify": ..., "pause": ..., "resume": ...}} (from the real /rules reply)
  begin_modify(rule_id, now) -> prompt text
  deliver_due(now) -> [(slot_id, message_id), ...]   (may raise HarnessBlocked)
  cancel_confirmation(rule_id) -> (confirm_data, message_id) of the cancel confirmation the real /rules cancel produced
  cleanup() -> None
A harness may raise HarnessBlocked(reason); the scenario is then 'blocked' (never pass).
"""
from dincharya import daily_review

from . import oracle

if not __debug__:
    raise ImportError("the lifecycle driver relies on assertions: do not run with -O")

UNEXECUTED = True
BLOCKED_REASON = "disposable plan not authorized"
CONFIRM_REPLY = daily_review.NOTICE["active"]
REMOVED_REPLY = daily_review.NOTICE["removed"]
MODIFY_PROMPT = "Send the complete replacement starting with Replace with Schedule. I’ll show a new confirmation preview."
# The smoke's cleanup proof is the plan's label-scoped container removal with before/after inventories, not row deletion.
SMOKE_SCENARIOS = ("preview-no-mutation", "confirm-exact-uuid", "read-rules", "cancel-via-rules")
SCENARIOS = ("preview-no-mutation", "confirm-exact-uuid", "stale-proposal-rejected", "wrong-uuid-rejected", "read-rules",
             "modify-exact", "pause-resume", "cancel-via-rules", "reminder-delivery-no-duplicate", "cleanup-verified")
PROPOSAL = {"id": 0, "state": 1, "revision": 2, "title": 3, "frequency": 4, "starts": 5, "at_time": 6, "offsets": 7}
UNSEEN = "00000000-0000-4000-8000-000000000000"


class HarnessBlocked(Exception):
    """The harness cannot establish this step (for example reminder timing without an injected clock)."""


def _row(snapshot, proposal_id):
    rows = [r for r in snapshot["proposals"] if r[0] == proposal_id]
    if len(rows) != 1:
        raise AssertionError(f"proposal {proposal_id} not found exactly once")
    return rows[0]


def _inactive(snapshot, rid):
    """A rule no longer in force: cancelled, or no enabled occurrence remains for it."""
    return (_row(snapshot, rid)[PROPOSAL["state"]] in ("cancelled", "replaced", "removed")
            or not any(o[1] == rid and o[3] for o in snapshot["occurrences"]))


def _others_unchanged(before, after, keep):
    old = {r[0]: r for r in before["proposals"] if r[0] not in keep}
    new = {r[0]: r for r in after["proposals"] if r[0] not in keep and r[0] in old}
    if old != new:
        raise AssertionError("an unrelated rule changed")


def run(harness, now, later, scenarios=SCENARIOS):
    evidence = getattr(harness, "evidence", "fake-harness")
    baseline, ctx, out = harness.oracle(), {}, {}

    def preview():
        before = harness.oracle()
        ctx["p"] = harness.preview("Schedule lifecycle check tomorrow at 09:00", now)
        oracle.assert_preview_only(before, harness.oracle())
        row = _row(harness.oracle(), ctx["p"]["proposal"])
        assert row[PROPOSAL["state"]] == "pending", "preview row is not pending"
        assert ctx["p"]["confirm"] == f"confirm/{ctx['p']['proposal']}", "confirm button not bound to the proposal"
        assert ctx["p"]["cancel"] == f"cancel/{ctx['p']['proposal']}", "cancel button not bound to the proposal"
        return "preview pending; exact confirm/cancel buttons; nothing else mutated"

    def confirm():
        p, before = ctx["p"], harness.oracle()
        reply = harness.press(p["confirm"], p["message_id"], now)
        assert reply == CONFIRM_REPLY, f"unexpected confirm reply {reply!r}"
        after = harness.oracle()
        assert _row(after, p["proposal"])[PROPOSAL["state"]] == "active", "proposal not active after confirm"
        assert len(after["occurrences"]) > len(before["occurrences"]), "no occurrence persisted"
        _others_unchanged(before, after, {p["proposal"]})
        return "confirmed exactly this proposal"

    def stale():
        p, before = ctx["p"], harness.oracle()
        reply = harness.press(p["confirm"], p["message_id"], later)
        oracle.assert_no_mutation(before, harness.oracle(), "after stale confirm")
        assert reply == "denied", f"stale confirm answered {reply!r}"
        return "stale confirm denied, no mutation"

    def wrong():
        ctx["q"] = q = harness.preview("Schedule second lifecycle check tomorrow at 10:00", now)
        before = harness.oracle()
        a = harness.press(f"confirm/{UNSEEN}", q["message_id"], now)
        b = harness.press(f"confirm/{ctx['p']['proposal']}", q["message_id"], now)
        c = harness.press(q["confirm"], ctx["p"]["message_id"], now)  # right uuid, wrong message
        oracle.assert_no_mutation(before, harness.oracle(), "after wrong uuid")
        assert (a, b, c) == ("denied",) * 3, f"wrong-binding replies {(a, b, c)!r}"
        confirm_reply = harness.press(q["confirm"], q["message_id"], now)
        assert confirm_reply == CONFIRM_REPLY and _row(harness.oracle(), q["proposal"])[1] == "active"
        return "unknown uuid, other proposal's uuid and wrong message id all denied; exact confirm then succeeds"

    def read():
        listing = harness.rules(now)
        for key in ("proposal",):
            assert ctx["p"][key] in listing, "confirmed rule missing from /rules"
        assert all(p in listing for p in (ctx["p"]["proposal"],)), "rules listing lacks the confirmed rule"
        return "confirmed rule appears in the real /rules read"

    def modify():
        rid = ctx["p"]["proposal"]
        listing, before = harness.rules(now), harness.oracle()
        prompt = harness.begin_modify(rid, now)
        assert prompt == MODIFY_PROMPT, f"unexpected modify prompt {prompt!r}"
        oracle.assert_no_mutation(before, harness.oracle(), "by the modify prompt")
        new = harness.preview("Replace with Schedule lifecycle check replacement tomorrow at 11:00", now)
        mid = harness.oracle()
        assert _row(mid, rid)[PROPOSAL["state"]] == "active", "original changed before the replacement was confirmed"
        assert harness.press(new["confirm"], new["message_id"], now) in (CONFIRM_REPLY, daily_review.NOTICE["replaced"])
        after = harness.oracle()
        assert _inactive(after, rid), "original rule still in force after replacement"
        replacement = _row(after, new["proposal"])
        assert replacement[PROPOSAL["state"]] == "active" and str(replacement[PROPOSAL["at_time"]]).startswith("11:00"), \
            "replacement not persisted with the exact new time"
        ctx["p"] = new
        assert listing is not None
        return "modify prompt exact, no mutation until confirm, original replaced by the exact new rule"

    def pause_resume():
        rid = ctx["p"]["proposal"]
        controls = harness.rules(now)[rid]
        before = harness.oracle()
        harness.press(*controls["pause"], now)
        paused = harness.oracle()
        assert _row(paused, rid)[PROPOSAL["state"]] == "paused", "rule not paused"
        _others_unchanged(before, paused, {rid})
        harness.press(*harness.rules(now)[rid]["resume"], later)
        resumed = harness.oracle()
        assert _row(resumed, rid)[PROPOSAL["state"]] == "active", "rule not resumed"
        _others_unchanged(before, resumed, {rid})
        return "exact rule paused then resumed; no other rule changed"

    def cancel():
        rid = ctx["p"]["proposal"]
        before = harness.oracle()
        controls = harness.rules(now)[rid]
        draft = harness.press(*controls["cancel"], now)
        assert draft != "denied", "cancel draft denied"
        confirm = harness.cancel_confirmation(rid)
        assert harness.press(confirm[0], confirm[1], now) == REMOVED_REPLY, "unexpected cancel reply"
        after = harness.oracle()
        assert _inactive(after, rid), "exact rule not cancelled"
        _others_unchanged(before, after, {rid})
        return "exact rule cancelled via /rules; others unchanged"

    def delivery():
        first = harness.deliver_due(later)
        second = harness.deliver_due(later)
        slots = [s for s, _ in first]
        assert first, "no reminder delivered when due"
        assert len(set(slots)) == len(slots), f"slot delivered more than once: {slots}"  # dedup by SLOT, not message id
        assert second == [], "a second delivery pass re-sent slots"
        sent = [r for r in harness.oracle()["slots"] if r[3] == "sent"]
        assert len(sent) == len(set(slots)), "oracle sent-slot count differs from deliveries"
        return f"{len(slots)} slot(s) delivered once each"

    def cleaned():
        harness.cleanup()
        oracle.assert_clean(harness.oracle(), baseline)
        return "oracle state equals the pre-test baseline"

    table = {"preview-no-mutation": preview, "confirm-exact-uuid": confirm, "stale-proposal-rejected": stale,
             "wrong-uuid-rejected": wrong, "read-rules": read, "modify-exact": modify, "pause-resume": pause_resume,
             "cancel-via-rules": cancel, "reminder-delivery-no-duplicate": delivery, "cleanup-verified": cleaned}
    results = []
    for name in scenarios:
        try:
            outcome, reason = "pass", table[name]()
        except HarnessBlocked as exc:
            outcome, reason = "blocked", str(exc)
        except AssertionError as exc:
            outcome, reason = "fail", f"assertion: {exc}"
        except Exception as exc:  # unexpected exception is a failure, never a skip
            outcome, reason = "fail", f"unexpected {type(exc).__name__}: {exc}"
        results.append({"id": f"LIFECYCLE-{name}", "outcome": outcome, "reason": reason, "area": "lifecycle",
                        "classification": "LIFECYCLE", "evidence": evidence, "seconds": 0.0})
    return results
