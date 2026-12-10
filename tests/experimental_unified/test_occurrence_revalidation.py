import re
import unittest

from dincharya.conflict_occurrence_decision import OccurrenceGateway, OccurrenceRefused, occurrence_intent

try:
    from . import unified_sql as sql
    from .occurrence_fixtures import (BOT, FakeGateway, OFFER, ORIGIN, OWNER, RecordingOperations, REVIEW,
                                      SqlStateError, receipt, stored_offer_row)
except ImportError:  # discovered with tests/experimental_unified as the top-level directory
    import unified_sql as sql
    from occurrence_fixtures import (BOT, FakeGateway, OFFER, ORIGIN, OWNER, RecordingOperations, REVIEW,
                                     SqlStateError, receipt, stored_offer_row)

MIGRATION = "e0035_03_occurrence_decision.sql"


def binding(decision="accept_override", request=11):
    obj, evidence = occurrence_intent(receipt(), decision, request)
    return {"object": obj, "evidence": evidence}


class FreshReviewTests(unittest.TestCase):
    def test_every_changed_dimension_refuses_and_offers_a_fresh_review(self):
        for status, reason in (("stale", "conflict_set_changed"), ("stale", "candidate_changed"),
                               ("stale", "plan_changed"), ("expired", "revision_changed"),
                               ("expired", "offer_expired"), ("expired", "rule_inactive")):
            gateway = FakeGateway(binding=binding(), reserve=("new-offer", 1, "d" * 64))
            operations = RecordingOperations((status, REVIEW, OFFER, 0, reason))
            subject = OccurrenceGateway(operations, gateway, OWNER, BOT)
            with self.assertRaises(OccurrenceRefused) as refused:
                subject.decide(receipt(), ORIGIN, "accept_override", 11)
            error = refused.exception
            self.assertEqual((error.reason, error.status, error.fresh_review), (reason, status, True))
            self.assertEqual(len(operations.calls), 1)       # refused once, never retried silently
            self.assertEqual(subject.fresh_review(REVIEW)[0], "new-offer")
            self.assertIn("reserve_occurrence_offer", gateway.calls[-1][0])

    def test_fresh_review_reserves_a_new_offer_and_reports_cleared_conflicts(self):
        subject = OccurrenceGateway(RecordingOperations(), FakeGateway(reserve=None), OWNER, BOT)
        self.assertIsNone(subject.fresh_review(REVIEW))


class ReplayTests(unittest.TestCase):
    def test_committed_decision_replays_stored_outcome_without_any_mutating_call(self):
        for stored in (("approved", REVIEW, OFFER, 2, None), ("skipped", REVIEW, OFFER, 0, None)):
            gateway = FakeGateway(replay=stored, binding=binding())
            operations = RecordingOperations()
            subject = OccurrenceGateway(operations, gateway, OWNER, BOT)
            outcome = subject.decide(receipt(), ORIGIN, "accept_override" if stored[0] == "approved" else "skip", 11)
            self.assertEqual((outcome.status, outcome.applied, outcome.replayed), (stored[0], stored[3], True))
            self.assertEqual(operations.calls, [])
            # Read-only only: the replay, then the stored offer whose receipt digest must equal the supplied one.
            self.assertEqual(len(gateway.calls), 2)
            self.assertIn("journal_replay_occurrence", gateway.calls[0][0])   # no binding, no attestation
            self.assertIn("occurrence_offer_lookup", gateway.calls[1][0])
            self.assertEqual(gateway.calls[1][1], (OWNER, BOT, OFFER, None))

    def test_replay_is_bound_to_the_receipt_digest_of_the_stored_offer(self):
        # A committed outcome is never returned for a receipt the owner was not shown: any field that differs from the
        # stored, acknowledged offer (here the offer, pair-set and candidate digests) changes receipt_sha256 and the replay is refused.
        for supplied in (receipt(digest="d" * 64), receipt(pair_set_digest="f" * 64), receipt(candidate_digest="e" * 64)):
            gateway = FakeGateway(replay=("approved", REVIEW, OFFER, 2, None), binding=binding())
            operations = RecordingOperations()
            subject = OccurrenceGateway(operations, gateway, OWNER, BOT)
            with self.assertRaises(OccurrenceRefused) as refused:
                subject.decide(supplied, ORIGIN, "accept_override", 11)
            self.assertEqual(refused.exception.reason, "database receipt differs")
            self.assertEqual(operations.calls, [])
        for missing in (None, stored_offer_row()[:8] + (None,) + stored_offer_row()[9:]):           # no stored or unacknowledged offer
            gateway = FakeGateway(replay=("skipped", REVIEW, OFFER, 0, None), binding=binding())
            gateway.stored = missing
            with self.assertRaises(OccurrenceRefused):
                OccurrenceGateway(RecordingOperations(), gateway, OWNER, BOT).decide(receipt(), ORIGIN, "skip", 11)

    def test_replay_of_a_stored_refusal_is_still_a_refusal(self):
        gateway = FakeGateway(replay=("stale", REVIEW, OFFER, 0, "conflict_set_changed"))
        subject = OccurrenceGateway(RecordingOperations(), gateway, OWNER, BOT)
        with self.assertRaises(OccurrenceRefused) as refused:
            subject.decide(receipt(), ORIGIN, "accept_override", 11)
        self.assertEqual(refused.exception.reason, "conflict_set_changed")

    def test_new_request_on_a_decided_offer_never_reenters_the_decision_path(self):
        gateway = FakeGateway(replay=None, binding_error=SqlStateError("P0002"))
        operations = RecordingOperations()
        subject = OccurrenceGateway(operations, gateway, OWNER, BOT)
        with self.assertRaises(OccurrenceRefused):
            subject.decide(receipt(), ORIGIN, "accept_override", 99)
        self.assertEqual(operations.calls, [])


class SqlRevalidationShapeTests(unittest.TestCase):
    def setUp(self):
        self.functions = sql.functions(MIGRATION)
        self.decide = self.functions["beta.journal_decide_occurrence"][1]

    def test_snapshot_is_recomputed_after_the_writer_lock_and_before_any_decision_write(self):
        lock = self.decide.index(sql.LOCK)
        snapshot = self.decide.index("beta.occurrence_review_snapshot(rv)")
        first_write = min(self.decide.index(token) for token in
                          ("INSERT INTO beta.occurrence_decision(", "beta.apply_occurrence_approval(o,rv,r,op)"))
        self.assertLess(lock, snapshot)
        self.assertLess(snapshot, first_write)
        self.assertLess(self.decide.index("FOR UPDATE"), snapshot)

    def test_each_changed_dimension_has_a_distinct_refusal_reason_in_the_check_list(self):
        reasons = set(re.findall(r"why:='(\w+)'", self.decide))
        check = re.search(r"reason IN \((.*?)\)\n\)", sql.read(MIGRATION), re.S).group(1)
        allowed = set(re.findall(r"'(\w+)'", check))
        self.assertTrue({"offer_expired", "revision_changed", "rule_inactive", "candidate_changed",
                         "conflict_set_changed", "plan_changed"} <= reasons)
        self.assertLessEqual(reasons, allowed)

    def test_snapshot_covers_candidate_timing_duration_offsets_and_partner_set(self):
        body = self.functions["beta.occurrence_review_snapshot"][1]
        for token in ("p.duration_minutes", "p.offsets", "rv.rule_revision", "rv.epoch", "plan_occurrence_starts",
                      "override_pairs_of", "pair_set_digest_of", "civil_plan_digest_of", "r.state='active'",
                      "r.revision=rv.rule_revision"):
            self.assertIn(token, body)

    def test_replay_is_stable_read_only_and_lock_free(self):
        header, body = self.functions["beta.journal_replay_occurrence"]
        self.assertIn("STABLE", sql.read(MIGRATION).split("CREATE FUNCTION beta.journal_replay_occurrence")[1][:900])
        for token in ("INSERT", "UPDATE", "DELETE", "FOR UPDATE", "pg_advisory", "PERFORM beta.require_journal_intent"):
            self.assertNotIn(token, body)
        self.assertNotIn("journal_decide_occurrence", body)

    def test_only_the_decision_function_writes_journal_markers(self):
        writers = [name for name, (_, body) in self.functions.items() if "INSERT INTO beta.journal_operation" in body]
        self.assertEqual(writers, ["beta.journal_decide_occurrence"])

    def test_stale_and_expired_close_only_the_offer_and_leave_the_review_open(self):
        self.assertNotIn("occurrence_decision(review,offer,decision,operation) VALUES(rv.id,o.id,'stale'", self.decide)
        update = re.search(r"UPDATE beta.occurrence_offer SET state=CASE.*?WHERE id=o.id;", self.decide, re.S).group(0)
        self.assertIn("'stale','expired'", update)
        self.assertIn("PRIMARY KEY REFERENCES beta.occurrence_review(id)", sql.read(MIGRATION))
