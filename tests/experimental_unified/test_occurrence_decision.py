from pathlib import Path
from tempfile import TemporaryDirectory
import re
import unittest
from uuid import uuid4

from dincharya.authority_journal import AuthorityJournal, DuplicateOperation, EncodingError
from dincharya.conflict_occurrence_decision import (OccurrenceGateway, OccurrenceRefused, occurrence_intent,
                                                    receipt_sha256)
from dincharya.journal_operations import JournalOperations, _SQL

try:
    from . import unified_sql as sql
    from .occurrence_fixtures import (BOT, EPOCH, FakeGateway, OFFER, ORIGIN, OWNER, RecordingOperations, REVIEW, RULE,
                                      SqlStateError, receipt)
except ImportError:  # discovered with tests/experimental_unified as the top-level directory
    import unified_sql as sql
    from occurrence_fixtures import (BOT, EPOCH, FakeGateway, OFFER, ORIGIN, OWNER, RecordingOperations, REVIEW, RULE,
                                     SqlStateError, receipt)

MIGRATION = "e0035_03_occurrence_decision.sql"
GOLDEN = "ad1c5b3326aa0008220c67d792766a44d699f6ba12d9a0f2313f22f5b8c8928f"


class ReceiptTests(unittest.TestCase):
    def test_golden_vector_matches_documented_field_order(self):
        self.assertEqual(receipt_sha256(receipt()), GOLDEN)

    def test_every_bound_field_changes_the_receipt(self):
        base = receipt_sha256(receipt())
        for change in (dict(offer_id=str(uuid4())), dict(review_id=str(uuid4())), dict(epoch=str(uuid4())),
                       dict(rule_id=str(uuid4())), dict(rule_revision=4), dict(chat=9003), dict(bot=9004),
                       dict(origin=556), dict(candidate_digest="d" * 64), dict(pair_set_digest="d" * 64),
                       dict(digest="d" * 64),
                       dict(conflict_start=receipt().conflict_start.replace(minute=31))):
            self.assertNotEqual(receipt_sha256(receipt(**change)), base, change)

    def test_sql_receipt_uses_the_same_field_order(self):
        body = sql.functions(MIGRATION)["beta.occurrence_receipt"][1]
        fields = re.search(r"concat_ws\(':',(.*?)\),'UTF8'", body, re.S).group(1)
        names = [part.strip() for part in re.split(r",(?![^()]*\))", fields.replace("\n", " "))]
        self.assertEqual(names, ["'occurrence-v1'", "o.id", "o.review", "o.epoch", "o.rule", "o.rule_revision",
                                 "(extract(epoch FROM o.conflict_start)*1000000)::bigint", "o.chat", "o.bot",
                                 "o.origin", "o.candidate_digest", "o.pair_set_digest", "o.digest"])

    def test_malformed_receipt_is_refused_at_construction(self):
        for change in (dict(origin=0), dict(chat=-1), dict(digest="xyz"), dict(offer_id="not-a-uuid"),
                       dict(conflict_start=receipt().conflict_start.replace(tzinfo=None))):
            with self.assertRaises(ValueError):
                receipt(**change)


class JournalEventTests(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(TemporaryDirectory())
        self.journal = self.enterContext(AuthorityJournal.create(Path(root) / "journal", b"s" * 32))

    def begin(self, rcpt=None, decision="accept_override", request=77):
        obj, evidence = occurrence_intent(rcpt or receipt(), decision, request)
        return self.journal.begin("occurrence_review", obj, evidence)

    def test_intent_commit_round_trip_uses_gateway_role(self):
        record = self.begin()
        self.assertEqual(record["writer_role"], "gateway")
        self.journal.finish(record["operation_id"], "commit")
        self.assertEqual(self.journal.operation(record["operation_id"])[-1]["phase"], "commit")

    def test_exact_field_sets_and_values_are_enforced(self):
        obj, evidence = occurrence_intent(receipt(), "skip", 5)
        for bad_object in ({**obj, "extra": 1}, {**obj, "decision": "accept"}, {**obj, "digest_version": 2},
                           {**obj, "rule_revision": 0}, {**obj, "offer_id": "x"},
                           {k: v for k, v in obj.items() if k != "review_id"}):
            with self.assertRaises(EncodingError):
                self.journal.begin("occurrence_review", bad_object, evidence)
        with self.assertRaises(EncodingError):
            self.journal.begin("occurrence_review", obj, {**evidence, "receipt_sha256": "zz"})

    def test_offer_and_request_are_burned_but_a_fresh_offer_for_the_same_review_is_not(self):
        first = self.begin(request=1)
        with self.assertRaises(DuplicateOperation):
            self.begin(request=2)                       # same offer reused
        with self.assertRaises(DuplicateOperation):
            self.begin(receipt(offer_id=str(uuid4())), request=1)   # same request reused
        self.journal.finish(first["operation_id"], "commit")
        second = self.begin(receipt(offer_id=str(uuid4())), request=3)   # same review, fresh offer and request
        self.assertEqual(second["object"]["review_id"], REVIEW)

    def test_abort_releases_the_burned_keys(self):
        record = self.begin(request=9)
        self.journal.finish(record["operation_id"], "abort")
        self.begin(request=9)

    def test_dispatch_table_routes_the_dedicated_event(self):
        self.assertIn("journal_decide_occurrence", _SQL["occurrence_review"])
        self.assertEqual(_SQL["occurrence_review"].count("%s"), 7)   # operation + six decision parameters


class GatewayDecisionTests(unittest.TestCase):
    def make(self, **kwargs):
        gateway = FakeGateway(**kwargs)
        operations = RecordingOperations()
        return OccurrenceGateway(operations, gateway, OWNER, BOT), gateway, operations

    def binding_for(self, decision="accept_override", request=11, **changes):
        obj, evidence = occurrence_intent(receipt(**changes), decision, request)
        return {"object": obj, "evidence": evidence}

    def test_approve_and_skip_are_journaled_with_the_exact_receipt(self):
        for decision, status in (("accept_override", "approved"), ("skip", "skipped")):
            subject, gateway, operations = self.make(binding=self.binding_for(decision))
            operations.result = (status, REVIEW, OFFER, 1)
            outcome = subject.decide(receipt(), ORIGIN, decision, 11)
            self.assertEqual((outcome.status, outcome.replayed), (status, False))
            (event, obj, evidence, parameters, _), = operations.calls
            self.assertEqual(event, "occurrence_review")
            self.assertEqual((obj["decision"], evidence["receipt_sha256"]), (decision, GOLDEN))
            self.assertEqual(parameters, (OWNER, BOT, OFFER, ORIGIN, decision, 11))

    def test_wrong_owner_bot_or_origin_is_refused_before_any_sql(self):
        for change in (dict(chat=9003), dict(bot=9004), dict(origin=999)):
            subject, gateway, operations = self.make(binding=self.binding_for())
            with self.assertRaises(OccurrenceRefused):
                subject.decide(receipt(**change), ORIGIN, "accept_override", 11)
            self.assertEqual((gateway.calls, operations.calls), ([], []))

    def test_unknown_decision_and_bad_request_identity_are_refused_with_no_effects(self):
        subject, gateway, operations = self.make(binding=self.binding_for())
        with self.assertRaises(OccurrenceRefused):
            subject.decide(receipt(), ORIGIN, "approve", 11)
        for request in (0, -1, "7", None, 2**63):
            with self.assertRaises(ValueError):
                subject.decide(receipt(), ORIGIN, "skip", request)
        self.assertEqual((gateway.calls, operations.calls), ([], []))

    def test_database_binding_that_differs_from_the_receipt_is_refused(self):
        subject, gateway, operations = self.make(binding=self.binding_for(digest="d" * 64))
        with self.assertRaises(OccurrenceRefused) as refused:
            subject.decide(receipt(), ORIGIN, "accept_override", 11)
        self.assertTrue(refused.exception.fresh_review)
        self.assertEqual(operations.calls, [])

    def test_terminal_or_unknown_offer_is_a_refusal_not_a_decision(self):
        subject, gateway, operations = self.make(binding_error=SqlStateError("P0002"))
        with self.assertRaises(OccurrenceRefused):
            subject.decide(receipt(), ORIGIN, "skip", 11)
        self.assertEqual(operations.calls, [])
        subject, gateway, operations = self.make(binding_error=SqlStateError("42501"))
        with self.assertRaises(SqlStateError):
            subject.decide(receipt(), ORIGIN, "skip", 11)


class MigrationShapeTests(unittest.TestCase):
    def setUp(self):
        self.functions = sql.functions(MIGRATION)
        self.text = sql.read(MIGRATION)

    def test_event_check_and_terminal_decision_invariants(self):
        self.assertIn("'occurrence_review')", self.text)
        self.assertIn("review uuid PRIMARY KEY REFERENCES beta.occurrence_review(id)", self.text)
        self.assertIn("CREATE UNIQUE INDEX occurrence_offer_one_open ON beta.occurrence_offer(review) WHERE state='offered'",
                      self.text)
        self.assertIn("CHECK(state NOT IN ('approved','skipped') OR (operation IS NOT NULL AND origin IS NOT NULL))",
                      self.text)

    def test_every_mutating_function_takes_the_writer_lock_first(self):
        for name in ("beta.reserve_occurrence_offer", "beta.finish_occurrence_offer",
                     "beta.journal_decide_occurrence", "beta.apply_occurrence_approval"):
            self.assertTrue(sql.lock_precedes_writes(self.functions[name][1]), name)

    def test_gateway_entry_points_check_ownership_and_isolation(self):
        for name in ("beta.reserve_occurrence_offer", "beta.journal_decide_occurrence"):
            body = self.functions[name][1]
            self.assertIn("beta.owned('personal_gateway')", body)
            self.assertIn("transaction_isolation')<>'read committed'", body)

    def test_approval_reuses_the_existing_guard_through_a_consumed_bridge_offer(self):
        body = self.functions["beta.apply_occurrence_approval"][1]
        self.assertIn("'consumed',op,pg_current_xact_id()", body)
        self.assertIn("INSERT INTO beta.override_pair", body)
        self.assertLess(body.index("INSERT INTO beta.override_pair"), body.index("beta.materialize_candidate(p,s,false)"))
        self.assertNotIn("DISABLE TRIGGER", self.text.upper())

    def test_grants_are_limited_to_the_gateway_and_internal_functions_are_revoked(self):
        grant = re.search(r"GRANT EXECUTE ON FUNCTION(.*?)TO personal_gateway", self.text, re.S).group(1)
        self.assertEqual(sorted(re.findall(r"beta\.(\w+)\(", grant)),
                         sorted(["reserve_occurrence_offer", "finish_occurrence_offer", "journal_occurrence_binding",
                                 "journal_decide_occurrence", "journal_replay_occurrence"]))
        revoke = re.search(r"REVOKE ALL ON FUNCTION(.*?)FROM PUBLIC", self.text, re.S).group(1)
        for name in self.functions:
            if name.startswith("beta."):
                self.assertIn(name + "(", revoke, name)
