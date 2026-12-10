"""Offline tests for remediation B2 (owner-bound, journaled dismissal of an obsolete held paired review) and B4 (the
complete scope of a decision is disclosed before Skip). Fake collaborators and static SQL checks only; the SQL is
UNEXECUTED here and is exercised by the native group tests/experimental_unified/run_remediation.sql."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import re
import unittest
from uuid import uuid4

from dincharya.authority_journal import AuthorityJournal, DuplicateOperation, EncodingError
from dincharya.conflict_action_routing import MAX_SCOPE_STARTS, make_action_data, parse_action_data, scope_text
from dincharya.conflict_occurrence_decision import OccurrenceGateway, OccurrenceRefused
from dincharya.journal_operations import _SQL

try:
    from . import unified_sql as sql
    from .occurrence_fixtures import BOT, OFFER, ORIGIN, OWNER, REVIEW, RULE, RecordingOperations, Result, SqlStateError
    from .test_action_routing import ROW, SpyGateway, SpyOccurrence, build, update
except ImportError:  # discovered with tests/experimental_unified as the top-level directory
    import unified_sql as sql
    from occurrence_fixtures import BOT, OFFER, ORIGIN, OWNER, REVIEW, RULE, RecordingOperations, Result, SqlStateError
    from test_action_routing import ROW, SpyGateway, SpyOccurrence, build, update

MIGRATION = "e0035_09_held_batch_dismissal.sql"


def dismissal_binding(review=REVIEW, request=41):
    return {"object": {"review_id": review, "rule_id": RULE, "rule_revision": 3, "decision": "dismiss",
                       "candidates_sha256": "a" * 64, "digest_version": 1},
            "evidence": {"request_id": request, "receipt_sha256": "b" * 64}}


class DismissalJournalEventTests(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(TemporaryDirectory())
        self.journal = self.enterContext(AuthorityJournal.create(Path(root) / "journal", b"s" * 32))

    def test_intent_commit_round_trip_uses_gateway_role(self):
        b = dismissal_binding()
        record = self.journal.begin("occurrence_dismissal", b["object"], b["evidence"])
        self.assertEqual(record["writer_role"], "gateway")
        self.journal.finish(record["operation_id"], "commit")
        self.assertEqual(self.journal.operation(record["operation_id"])[-1]["phase"], "commit")

    def test_exact_field_sets_and_values_are_enforced(self):
        b = dismissal_binding()
        obj, evidence = b["object"], b["evidence"]
        for bad in ({**obj, "extra": 1}, {**obj, "decision": "skip"}, {**obj, "digest_version": 2},
                    {**obj, "digest_version": True}, {**obj, "rule_revision": 0}, {**obj, "review_id": "x"},
                    {**obj, "candidates_sha256": "zz"}, {k: v for k, v in obj.items() if k != "rule_id"}):
            with self.assertRaises(EncodingError):
                self.journal.begin("occurrence_dismissal", bad, evidence)
        for bad in ({**evidence, "receipt_sha256": "zz"}, {**evidence, "request_id": 0}, {"request_id": 41}):
            with self.assertRaises(EncodingError):
                self.journal.begin("occurrence_dismissal", obj, bad)

    def test_request_is_burned_and_abort_releases_it(self):
        b = dismissal_binding()
        first = self.journal.begin("occurrence_dismissal", b["object"], b["evidence"])
        with self.assertRaises(DuplicateOperation):
            self.journal.begin("occurrence_dismissal", b["object"], b["evidence"])
        self.journal.finish(first["operation_id"], "abort")
        self.journal.begin("occurrence_dismissal", b["object"], b["evidence"])

    def test_dispatch_table_routes_the_dedicated_function(self):
        self.assertEqual(_SQL["occurrence_dismissal"],
                         "SELECT * FROM beta.journal_dismiss_occurrence(%s,%s,%s,%s,%s,%s)")


class DismissGateway:
    autocommit = True

    def __init__(self, binding=None, error=None):
        from types import SimpleNamespace
        self.info = SimpleNamespace(transaction_status=0)
        self.binding, self.error, self.calls = binding, error, []

    def execute(self, text, params=()):
        self.calls.append((text, tuple(params)))
        if "journal_occurrence_dismissal_binding" in text:
            if self.error is not None:
                raise self.error
            return Result((self.binding,))
        raise AssertionError(f"unexpected SQL {text}")


class GatewayDismissTests(unittest.TestCase):
    def test_dismissal_is_journaled_with_the_database_binding(self):
        gateway = DismissGateway(dismissal_binding())
        operations = RecordingOperations(("dismissed", REVIEW, "no_conflict"))
        status = OccurrenceGateway(operations, gateway, OWNER, BOT).dismiss(REVIEW, ORIGIN, 41)
        self.assertEqual(status, ("dismissed", REVIEW, "no_conflict"))
        self.assertEqual(gateway.calls[0][1], (OWNER, BOT, REVIEW, ORIGIN, 41))
        event, obj, evidence, params, _ = operations.calls[0]
        self.assertEqual((event, obj, evidence, params),
                         ("occurrence_dismissal", dismissal_binding()["object"], dismissal_binding()["evidence"],
                          (OWNER, BOT, REVIEW, ORIGIN, 41)))

    def test_database_refusal_is_a_refusal_with_its_reason(self):
        for status, reason in (("refused", "decidable"), ("refused", "path_not_enabled"), ("duplicate", "decided"),
                               ("duplicate", "dismissed")):
            operations = RecordingOperations((status, REVIEW, reason))
            with self.assertRaises(OccurrenceRefused) as refused:
                OccurrenceGateway(operations, DismissGateway(dismissal_binding()), OWNER, BOT).dismiss(REVIEW, ORIGIN, 41)
            self.assertEqual((refused.exception.reason, refused.exception.status), (reason, status))

    def test_bad_input_foreign_review_or_differing_binding_never_reaches_the_journal(self):
        cases = ((DismissGateway(dismissal_binding()), 0, 41), (DismissGateway(dismissal_binding()), ORIGIN, 0),
                 (DismissGateway(error=SqlStateError("P0002")), ORIGIN, 41),
                 (DismissGateway(error=SqlStateError("42501")), ORIGIN, 41),
                 (DismissGateway(dismissal_binding(review=str(uuid4()))), ORIGIN, 41),
                 (DismissGateway(dismissal_binding(request=42)), ORIGIN, 41))
        for gateway, origin, request in cases:
            operations = RecordingOperations()
            with self.assertRaises(OccurrenceRefused):
                OccurrenceGateway(operations, gateway, OWNER, BOT).dismiss(REVIEW, origin, request)
            self.assertEqual(operations.calls, [])


class DismissOccurrence(SpyOccurrence):
    def __init__(self, result=None):
        super().__init__(reserve=ROW)
        self.result = result

    def notice_origin(self, review):
        return ORIGIN

    def dismiss(self, review, origin, request):
        self.events.append(("dismiss", review, origin, request))
        if isinstance(self.result, Exception):
            raise self.result
        return "dismissed", review, "no_conflict"


class DismissRoutingTests(unittest.TestCase):
    def test_dismiss_round_trips_and_routes_the_notice_origin_and_update_identity(self):
        self.assertEqual(parse_action_data(make_action_data("dismiss", REVIEW)), ("dismiss", REVIEW))
        occurrence = DismissOccurrence()
        router, _ = build(occurrence=occurrence, durable=True)
        result = router.route(update(make_action_data("dismiss", REVIEW)))
        self.assertEqual((result.ok, result.action, result.state), (True, "dismiss", "dismissed"))
        self.assertEqual(occurrence.events, [("dismiss", REVIEW, ORIGIN, 5001)])

    def test_another_message_or_a_database_refusal_is_a_plain_refusal(self):
        occurrence = DismissOccurrence()
        router, _ = build(occurrence=occurrence, durable=True)
        result = router.route(update(make_action_data("dismiss", REVIEW), origin=ORIGIN + 1))
        self.assertEqual((result.ok, result.reason), (False, "mismatch: origin"))
        self.assertEqual(occurrence.events, [])
        router, _ = build(occurrence=DismissOccurrence(OccurrenceRefused("decidable", status="refused")), durable=True)
        result = router.route(update(make_action_data("dismiss", REVIEW)))
        self.assertEqual((result.ok, result.reason), (False, "decidable"))


def starts(n):
    first = datetime(2027, 1, 1, 3, 30, tzinfo=timezone.utc)
    return [first + timedelta(days=15 * i) for i in range(n)]


class ScopeDisclosureTests(unittest.TestCase):
    """B4: before Skip the owner sees the complete batch size, every start and that Skip is permanent for ALL of them."""

    def test_scope_names_every_start_and_the_permanent_effect_on_the_whole_batch(self):
        text = scope_text("paired", starts(4))
        self.assertIn("This decision covers 4 occurrences:", text)
        for start in ("01 Jan 2027, 09:00 IST", "16 Jan 2027, 09:00 IST", "31 Jan 2027, 09:00 IST", "15 Feb 2027, 09:00 IST"):
            self.assertIn(start, text)
        self.assertIn("Approve schedules all 4 despite the conflict.", text)
        self.assertIn("Skip permanently suppresses all 4: they will never be scheduled.", text)
        self.assertIn("Skip permanently suppresses it: it will never be scheduled.", scope_text("generic", starts(1)))
        self.assertIn("unless you later reinstate it", scope_text("civil", starts(1)))

    def test_decision_message_carries_the_scope_and_fails_closed_without_it(self):
        router, parts = build()
        self.assertIsNotNone(router.present_offer(REVIEW))
        text = parts["transport"].sent[0][1]
        self.assertIn("This decision covers 4 occurrences:", text)
        self.assertIn("Skip permanently suppresses all 4", text)
        for scope in (None, ("paired", []), ("paired", starts(MAX_SCOPE_STARTS + 1)), RuntimeError("db")):
            occurrence = SpyOccurrence(reserve=ROW)
            occurrence.scope = (lambda offer, s=scope: (_ for _ in ()).throw(s)) if isinstance(scope, Exception) \
                else (lambda offer, s=scope: s)
            router, parts = build(occurrence=occurrence)
            self.assertIsNone(router.present_offer(REVIEW))
            self.assertEqual(parts["transport"].sent, [])

    def test_inspection_without_the_complete_scope_shows_nothing(self):
        start = starts(1)[0]
        rows = [(start, start, str(uuid4()), 2, "Dentist", start, start, [10], [5]),
                (start, start, str(uuid4()), 1, "Review", start, start, [10], [5])]   # ROW declares two pairs
        occurrence = SpyOccurrence(reserve=ROW)
        router, parts = build(occurrence=occurrence, gateway=SpyGateway(rows))
        router.present_offer(REVIEW)
        self.assertTrue(router.route(update(make_action_data("inspect", OFFER))).ok)   # complete disclosure renders
        occurrence.scope = lambda offer: ("paired", starts(MAX_SCOPE_STARTS + 1))
        result = router.route(update(make_action_data("inspect", OFFER)))
        self.assertEqual((result.ok, result.reason, result.texts), (False, "incomplete scope", ()))


def squash(text):
    return re.sub(r"\s+", " ", text).strip()


class DismissalMigrationShapeTests(unittest.TestCase):
    def setUp(self):
        self.text = sql.read(MIGRATION)
        self.fns = sql.functions(MIGRATION)

    def replaced(self, source, name, edits):
        """The e0035_09 copy equals its source with exactly the declared edits."""
        body = sql.functions(source)[name]
        expected = body[1]
        for old, new in edits:
            self.assertEqual(expected.count(old), 1, (name, old))
            expected = expected.replace(old, new)
        self.assertEqual(self.fns[name], (body[0], expected), name)
        self.assertIn(f"CREATE OR REPLACE FUNCTION {name}(", self.text)

    def test_replaced_functions_are_their_sources_with_only_the_declared_edits(self):
        released = " AND NOT beta.lunar_marker_released(rule_arg,m.identity))\n"
        self.replaced("e0035_05_lunar_approval.sql", "beta.lunar_conflict_unresolved", [(
            "jsonb_build_object('identity',m.identity))))\n", "jsonb_build_object('identity',m.identity)))\n  " + released)])
        self.replaced("e0035_03_occurrence_decision.sql", "beta.occurrence_review_snapshot", [(
            "THEN reason:='decided'; RETURN NEXT; RETURN; END IF;\n",
            "THEN reason:='decided'; RETURN NEXT; RETURN; END IF;\n IF EXISTS(SELECT 1 FROM beta.occurrence_dismissal x "
            "WHERE x.review=rv.id) THEN reason:='decided'; RETURN NEXT; RETURN; END IF;\n")])
        self.replaced("e0035_04_skip_recovery_archive.sql", "beta.occurrence_review_status", [
            ("     WHEN d.review IS NOT NULL THEN d.decision\n",
             "     WHEN d.review IS NOT NULL THEN d.decision\n     WHEN x.review IS NOT NULL THEN 'dismissed'\n"),
            (" LEFT JOIN beta.occurrence_supersession s ON s.review=r.id\n",
             " LEFT JOIN beta.occurrence_supersession s ON s.review=r.id\n"
             " LEFT JOIN beta.occurrence_dismissal x ON x.review=r.id\n")])
        guard = "IF NOT EXISTS(SELECT FROM beta.lunar_generic_occurrence g WHERE g.rule=p.id AND g.identity=f.identity) THEN"
        members = self.fns["beta.project_lunar_members"][1]
        self.assertEqual(members.count(guard), 2)
        self.assertEqual(squash(members.replace(guard, "")).replace(" END IF;", ""),
                         squash(sql.functions("e0035_05_lunar_approval.sql")["beta.project_lunar_members"][1])
                         .replace(" END IF;", ""))

    def test_released_markers_return_identities_to_normal_enumeration_and_never_duplicate(self):
        paired = self.fns["beta.paired_lunar_candidates"][1]
        self.assertIn("AND NOT (o.disposition='conflict' AND beta.lunar_marker_released(p.id,o.identity))", paired)
        self.assertIn("NOT EXISTS(SELECT FROM beta.occurrence occ WHERE occ.rule=p.id", paired)
        released = self.fns["beta.lunar_marker_released"][1]
        self.assertIn("r.path='paired'", released)
        self.assertIn("ORDER BY r.created_at DESC,r.round DESC,r.id DESC LIMIT 1", released)
        self.assertIn("SELECT EXISTS(SELECT 1 FROM beta.occurrence_dismissal x WHERE x.review=r.id)", released)
        self.assertNotRegex(self.text, r"UPDATE beta\.lunar_generic_occurrence|DELETE FROM beta\.lunar_generic_occurrence")

    def test_a_renewed_conflict_gets_a_new_review_round_and_a_new_notice(self):
        capture = self.fns["beta.capture_occurrence_review"][1]
        self.assertIn("ON CONFLICT(rule,rule_revision,conflict_start,round) DO NOTHING", capture)
        self.assertIn("1+(SELECT count(*) FROM beta.occurrence_review r JOIN beta.occurrence_dismissal x", capture)
        self.assertIn("UNIQUE(rule,rule_revision,conflict_start,round)", self.text)
        self.assertIn("pg_get_constraintdef(oid)='UNIQUE (rule, rule_revision, conflict_start)'", self.text)
        self.assertIn("pg_get_constraintdef(oid)='UNIQUE (rule, conflict_start)'", self.text)
        notice = self.fns["beta.reserve_occurrence_review_notice"][1]
        self.assertIn("AND NOT EXISTS(SELECT FROM beta.occurrence_dismissal x WHERE x.review=old.review))", notice)
        self.assertIn("AND NOT EXISTS(SELECT FROM beta.occurrence_dismissal x WHERE x.review=r.id)", notice)

    def test_dismissal_is_owner_bound_journaled_locked_and_materializes_nothing(self):
        body = self.fns["beta.journal_dismiss_occurrence"][1]
        self.assertTrue(sql.lock_precedes_writes(body))
        order = [body.index(s) for s in ("beta.owned('personal_gateway')", "read committed", sql.LOCK,
                                          "beta.ui_owner(actor,bot_id)", "FOR UPDATE",
                                          "beta.occurrence_dismissal_origin_ok(rv,actor,origin_arg)", "require_journal_intent",
                                          "INSERT INTO beta.occurrence_dismissal(")]
        self.assertEqual(order, sorted(order))
        self.assertIn("IF snap.qualified THEN verdict:='refused'; why:='decidable';", body)
        self.assertIn("ELSIF rv.path<>'paired' THEN verdict:='refused'; why:='path_not_enabled';", body)
        self.assertIn("snap.reason NOT IN ('no_conflict','candidate_unavailable')", body)
        for forbidden in ("lunar_generic_occurrence", "materialize", "INSERT INTO beta.occurrence(", "occurrence_decision("):
            self.assertNotIn(forbidden, body)
        self.assertEqual(body.count("INSERT INTO beta.journal_operation VALUES(op,verdict)"), 1)
        self.assertIn("UPDATE beta.occurrence_offer x SET state='cancelled' WHERE x.review=rv.id AND x.state='offered'",
                      body)
        self.assertIn("'occurrence_dismissal'));", self.text)        # journal event CHECK

    def test_receipt_formula_is_identical_in_live_and_restore_validation(self):
        def fields(body):
            return squash(body[body.index("concat_ws(':',"):]).replace("rv.id,", "review,").replace("rv.", "")
        self.assertEqual(fields(self.fns["beta.occurrence_dismissal_receipt"][1]),
                         fields(self.fns["e0035_restore.dismissal_receipt_of"][1]))

    def test_archive_validation_and_activation_see_dismissal_evidence(self):
        wrapper = self.fns["e0034_restore.violations"][1]
        for source in ("violations_stage1(arch)", "e0035_restore.occurrence_violations(arch)",
                       "e0035_restore.dismissal_violations(arch)"):
            self.assertIn(source, wrapper)
        body = self.fns["e0035_restore.dismissal_violations"][1]
        for reason in ("evidence_missing", "intent_unresolved", "dismissal_unjournaled", "receipt_mismatch",
                       "dismissed_and_decided", "dismissed_review_not_paired"):
            self.assertIn(f"'{reason}'", body)
        grant = re.search(r"GRANT EXECUTE ON FUNCTION(.*?)TO personal_gateway", self.text, re.S).group(1)
        self.assertNotIn("restore", grant)
        self.assertNotIn("violations", grant)
        self.assertNotIn("lunar_marker_released", grant)


if __name__ == "__main__":
    unittest.main()
