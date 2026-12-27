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
from dincharya.conflict_action_routing import (MAX_SCOPE_STARTS, dismissal_prompt_text, make_action_data,
                                               parse_action_data, scope_text)
from dincharya.conflict_occurrence_decision import OccurrenceGateway, OccurrenceRefused
from dincharya.journal_operations import _SQL

try:
    from . import unified_sql as sql
    from .occurrence_fixtures import BOT, OFFER, ORIGIN, OWNER, REVIEW, RULE, RecordingOperations, Result, SqlStateError
    from .test_action_routing import ROW, SpyGateway, SpyOccurrence, SpyTransport, build, update
except ImportError:  # discovered with tests/experimental_unified as the top-level directory
    import unified_sql as sql
    from occurrence_fixtures import BOT, OFFER, ORIGIN, OWNER, REVIEW, RULE, RecordingOperations, Result, SqlStateError
    from test_action_routing import ROW, SpyGateway, SpyOccurrence, SpyTransport, build, update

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

    PROMPT = (REVIEW, "33333333-3333-4333-8333-333333333333", "Paired rule",
              datetime(2027, 1, 1, 10, 0, tzinfo=timezone.utc), 4, "candidate_unavailable")

    def notice_origin(self, review):
        return ORIGIN

    def dismissal_origins(self, review):          # read-only; not recorded in `events`
        return {ORIGIN} | getattr(self, "prompt_origins", set())

    def reserve_dismissal_prompt(self):
        self.events.append("reserve_prompt")
        return getattr(self, "prompt_row", self.PROMPT)

    def reserve_held_question(self):
        return None

    def finish_dismissal_prompt(self, ticket, message):
        self.events.append(("finish_prompt", ticket, message))
        if getattr(self, "prompt_ack", True):
            self.prompt_origins = getattr(self, "prompt_origins", set()) | {message}
            return True
        return False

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


class HeldReviewRecoveryTests(unittest.TestCase):
    """B2.1: the owner can obtain a fresh dismissal confirmation without the original notice or offer acknowledgement."""

    def test_prompt_discloses_the_effect_and_carries_one_dismiss_button(self):
        occurrence = DismissOccurrence()
        router, parts = build(occurrence=occurrence, durable=True)
        self.assertEqual(router.present_held_review(), REVIEW)
        owner, text, buttons = parts["transport"].sent[0]
        self.assertEqual(buttons, [("Dismiss", f"ovd|{REVIEW}")])
        self.assertIn("On hold: Paired rule", text)
        self.assertIn("Fri, 1 Jan 2027, 3:30 PM (IST), 4 dates", text)
        self.assertIn("It does not approve, skip or schedule any date.", text)
        self.assertIn("because it has passed", text)
        self.assertEqual(occurrence.events[:2], ["reserve_prompt", ("finish_prompt", DismissOccurrence.PROMPT[1], ORIGIN)])

    def test_dismissal_from_the_prompt_is_accepted_and_foreign_messages_are_refused(self):
        occurrence = DismissOccurrence()
        router, parts = build(occurrence=occurrence, durable=True, transport=SpyTransport(ORIGIN + 7))
        router.present_held_review()
        result = router.route(update(make_action_data("dismiss", REVIEW), origin=ORIGIN + 7))
        self.assertEqual((result.ok, result.state), (True, "dismissed"))
        refused = router.route(update(make_action_data("dismiss", REVIEW), origin=ORIGIN + 8))
        self.assertEqual((refused.ok, refused.reason), (False, "mismatch: origin"))
        self.assertEqual([e for e in occurrence.events if e[0] == "dismiss"], [("dismiss", REVIEW, ORIGIN + 7, 5001)])
        # Another process (durable restart) accepts the prompt origin through the database, not process memory.
        restarted, _ = build(occurrence=occurrence, durable=True)
        self.assertTrue(restarted.route(update(make_action_data("dismiss", REVIEW), origin=ORIGIN + 7)).ok)

    def test_nothing_held_send_failure_or_lost_acknowledgement_never_registers_an_origin(self):
        occurrence = DismissOccurrence()
        occurrence.prompt_row = None
        router, parts = build(occurrence=occurrence)
        self.assertIsNone(router.present_held_review())
        self.assertEqual(parts["transport"].sent, [])
        for transport, ack in ((SpyTransport(ORIGIN, error=RuntimeError("down")), True), (SpyTransport(ORIGIN + 3), False)):
            occurrence = DismissOccurrence()
            occurrence.prompt_ack = ack
            router, _ = build(occurrence=occurrence, transport=transport)
            self.assertIsNone(router.present_held_review())
            self.assertEqual(router._dismissal_prompts, {})
            # The owner may simply ask again: each request reserves a fresh prompt.
            self.assertEqual(occurrence.events.count("reserve_prompt"), 1)

    def test_prompt_text_names_both_undecidable_reasons(self):
        start = datetime(2027, 3, 4, 4, 0, tzinfo=timezone.utc)
        self.assertIn("the conflict has cleared", dismissal_prompt_text("T", start, 1, "no_conflict"))
        self.assertIn("9:30 AM (IST), 1 date,", dismissal_prompt_text("T", start, 1, "no_conflict"))


class PromptGatewayTests(unittest.TestCase):
    def test_prompt_reservation_acknowledgement_and_origins_are_owner_bound_calls(self):
        calls = []

        class Gateway:
            autocommit = True
            from types import SimpleNamespace as _NS
            info = _NS(transaction_status=0)

            def execute(self, text, params=()):
                calls.append((text, tuple(params)))
                if "reserve_occurrence_dismissal_prompt" in text:
                    return Result((REVIEW, "33333333-3333-4333-8333-333333333333", "T",
                                   datetime(2027, 1, 1, tzinfo=timezone.utc), 4, "no_conflict"))
                if "finish_occurrence_dismissal_prompt" in text:
                    return Result((True,))
                from types import SimpleNamespace
                return SimpleNamespace(fetchall=lambda: [(ORIGIN,), (ORIGIN + 1,), (None,)])

        subject = OccurrenceGateway(RecordingOperations(), Gateway(), OWNER, BOT)
        self.assertEqual(subject.reserve_dismissal_prompt()[:2], (REVIEW, "33333333-3333-4333-8333-333333333333"))
        self.assertTrue(subject.finish_dismissal_prompt("33333333-3333-4333-8333-333333333333", ORIGIN))
        self.assertFalse(subject.finish_dismissal_prompt("33333333-3333-4333-8333-333333333333", 0))
        self.assertEqual(subject.dismissal_origins(REVIEW), {ORIGIN, ORIGIN + 1})
        self.assertEqual([c[1][:2] for c in calls], [(OWNER, BOT)] * 3)


def starts(n):
    first = datetime(2027, 1, 1, 3, 30, tzinfo=timezone.utc)
    return [first + timedelta(days=15 * i) for i in range(n)]


class ScopeDisclosureTests(unittest.TestCase):
    """B4: before Skip the owner sees the complete batch size, every start and that Skip is permanent for ALL of them."""

    def test_scope_names_every_start_and_the_permanent_effect_on_the_whole_batch(self):
        text = scope_text("paired", starts(4))
        self.assertIn("This decision covers 4 dates:", text)
        for start in ("Fri, 1 Jan 2027, 9:00 AM", "Sat, 16 Jan 2027, 9:00 AM", "Sun, 31 Jan 2027, 9:00 AM", "Mon, 15 Feb 2027, 9:00 AM"):
            self.assertIn(start, text)
        self.assertIn("Approve schedules all 4 despite the overlap.", text)
        self.assertIn("Skip leaves all 4 out for good: they will never be scheduled.", text)
        self.assertIn("Skip leaves it out for good: it will never be scheduled.", scope_text("generic", starts(1)))
        self.assertIn("It does not come back by itself.", scope_text("civil", starts(1)))

    def test_decision_message_carries_the_scope_and_fails_closed_without_it(self):
        router, parts = build()
        self.assertIsNotNone(router.present_offer(REVIEW))
        text = parts["transport"].sent[0][1]
        self.assertIn("This decision covers 4 dates:", text)
        self.assertIn("Skip leaves all 4 out for good", text)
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
                       "dismissed_and_decided", "dismissed_review_not_paired", "dismissal_missing",
                       "dismissal_incomplete", "dismissal_intent_invalid"):
            self.assertIn(f"'{reason}'", body)
        grant = re.search(r"GRANT EXECUTE ON FUNCTION(.*?)TO personal_gateway", self.text, re.S).group(1)
        self.assertNotIn("restore", grant)
        self.assertNotIn("violations", grant)
        self.assertNotIn("lunar_marker_released", grant)


    def test_every_dismissed_operation_requires_its_matching_complete_row(self):
        body = squash(self.fns["e0035_restore.dismissal_violations"][1])
        intents = body[body.index("WITH jb AS"):body.index("mk AS")]
        self.assertIn("CASE WHEN j.binding_text IS JSON OBJECT THEN j.binding_text::jsonb END AS b", intents)
        self.assertIn("FROM @S@.journal_intent j WHERE j.event='occurrence_dismissal'", intents)
        dismissed = body[body.index("dismissed AS"):body.index("dismissals AS")]
        for needle in ("FROM mk m LEFT JOIN jb ON jb.operation=m.operation",
                       "LEFT JOIN @S@.occurrence_review r ON r.id::text=jb.b->'object'->>'review_id' AND r.epoch=jb.epoch",
                       "WHERE m.outcome='dismissed'"):
            self.assertIn(needle, dismissed)
        invalid = body[body.index("'dismissal_intent_invalid'"):body.index("'dismissal_missing'")]
        self.assertIn("FROM dismissed d WHERE d.review IS NULL", invalid)
        missing = body[body.index("'dismissal_missing'"):body.index("'dismissal_incomplete'")]
        self.assertIn("FROM dismissed d WHERE NOT EXISTS(SELECT 1 FROM dismissals x", missing)
        self.assertIn("WHERE x.operation=d.operation AND x.review=d.review AND x.complete", missing)
        complete = body[body.index("dismissals AS"):body.index("'intent_unresolved'")]
        for column in ("x.review", "x.operation", "x.chat", "x.bot", "x.origin", "x.dismissed_at", "x.reason"):
            self.assertIn(f"{column} IS NOT NULL", complete)
        self.assertIn("x.reason IN ('no_conflict','candidate_unavailable')) AS complete", complete)
        incomplete = body[body.index("'dismissal_incomplete'"):body.index("'dismissed_and_decided'")]
        self.assertIn("FROM dismissals x WHERE NOT x.complete", incomplete)

    def test_missing_dismissal_tables_fail_closed_on_either_journal_signal(self):
        body = squash(self.fns["e0035_restore.dismissal_violations"][1])
        absent = body[body.index("IF NOT e0034_restore.has_rel"):body.index("WITH jb AS")]
        self.assertIn("has_rel(arch,'occurrence_dismissal') OR NOT e0034_restore.has_rel(arch,'occurrence_review')",
                      absent)
        self.assertIn("'evidence_missing'", absent)
        self.assertIn("WHERE EXISTS(SELECT 1 FROM @S@.journal_intent j WHERE j.event='occurrence_dismissal') "
                      "OR EXISTS(SELECT 1 FROM @S@.journal_operation m WHERE m.outcome='dismissed')", absent)

    def test_recoverable_prompt_is_owner_bound_locked_and_independent_of_notice_and_conflict_row(self):
        reserve = self.fns["beta.reserve_occurrence_dismissal_prompt"][1]
        order = [reserve.index(s) for s in ("beta.owned('personal_gateway')", "read committed", sql.LOCK,
                                            "beta.ui_owner(actor,bot_id)", "FOR UPDATE", "beta.occurrence_review_held(rv)",
                                            "beta.occurrence_review_snapshot(rv)", "INSERT INTO beta.occurrence_dismissal_prompt")]
        self.assertEqual(order, sorted(order))
        self.assertIn("CONTINUE WHEN snap.qualified OR snap.reason NOT IN ('no_conflict','candidate_unavailable');", reserve)
        for absent in ("projection_conflict", "occurrence_review_notice", "clock_timestamp()", "occurrence_offer"):
            self.assertNotIn(absent, reserve)
        held = self.fns["beta.occurrence_review_held"][1]
        for needle in ("rv.path='paired'", "beta.occurrence_decision", "beta.occurrence_dismissal",
                       "(later.created_at,later.round,later.id)>(rv.created_at,rv.round,rv.id)",
                       "beta.lunar_conflict_unresolved(rv.rule)"):
            self.assertIn(needle, held)
        origin = self.fns["beta.occurrence_dismissal_origin_ok"][1]
        self.assertIn("beta.occurrence_dismissal_prompt q WHERE q.review=rv.id AND q.chat=actor AND q.message=origin_arg",
                      origin)
        finish = self.fns["beta.finish_occurrence_dismissal_prompt"][1]
        self.assertTrue(sql.lock_precedes_writes(finish))
        self.assertIn("q.message IS NULL", finish)
        grant = re.search(r"GRANT EXECUTE ON FUNCTION(.*?)TO personal_gateway", self.text, re.S).group(1)
        for name in ("reserve_occurrence_dismissal_prompt", "finish_occurrence_dismissal_prompt",
                     "occurrence_dismissal_origins"):
            self.assertIn(name, grant)
        self.assertNotIn("occurrence_review_held", grant)


if __name__ == "__main__":
    unittest.main()
