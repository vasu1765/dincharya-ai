from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import re
import unittest
from unittest.mock import patch
from uuid import uuid4

from dincharya.authority_journal import AuthorityJournal, InvalidTransition
from dincharya.conflict_occurrence_decision import OccurrenceGateway, occurrence_intent
from dincharya.journal_operations import JournalOperations

try:
    from . import unified_sql as sql
    from .occurrence_fixtures import BOT, FakeGateway, OWNER, RecordingOperations, REVIEW, receipt
except ImportError:  # discovered with tests/experimental_unified as the top-level directory
    import unified_sql as sql
    from occurrence_fixtures import BOT, FakeGateway, OWNER, RecordingOperations, REVIEW, receipt

MIGRATION = "e0035_04_skip_recovery_archive.sql"
STAGE1_VALIDATOR = sql.ROOT / "database/experimental/stage1/migration/e0034_00_restore_validator.sql"


def squash(text):
    return re.sub(r"\s+", " ", text).strip()


class FakeDatabase:
    """Both the attestor and the application connection; records every statement and writes markers like the SQL would."""
    autocommit = True
    info = SimpleNamespace(transaction_status=0)

    def __init__(self, markers, trace, fail_decide=False):
        self.markers, self.trace, self.fail_decide, self.pending = markers, trace, fail_decide, None

    @contextmanager
    def transaction(self):
        yield
        if self.pending:
            self.markers[self.pending[0]] = self.pending[1]
            self.trace.append("committed:" + self.pending[1])
            self.pending = None

    def execute(self, sql_text, params=()):
        if "attest_journal" in sql_text:
            self.trace.append("attested")
            return SimpleNamespace(fetchone=lambda: None)
        if "journal_operation_outcome" in sql_text:
            return SimpleNamespace(fetchone=lambda: (self.markers.get(params[0]),))
        if "recover_occurrence_intent" in sql_text:
            self.trace.append("recover_sql")
            self.pending = (params[0], "orphaned")
        elif "journal_decide_occurrence" in sql_text:
            self.trace.append("decide_sql")
            if self.fail_decide:
                raise OSError("injected crash before commit")
            self.pending = (params[0], "approved")
        else:
            raise AssertionError(sql_text)
        return SimpleNamespace(fetchone=lambda: ("ok",))


class SkipEnforcementShapeTests(unittest.TestCase):
    def setUp(self):
        self.new = sql.functions(MIGRATION)
        self.old = sql.functions("e0035_00_candidate_enumeration.sql")

    def test_projection_sources_differ_from_e0035_00_by_exactly_the_skip_predicate(self):
        for name, anchor, predicate in (
                ("beta.civil_enumerate", "AND NOT EXISTS (SELECT 1 FROM beta.occurrence o WHERE o.rule=p.id AND o.starts=e.s)",
                 "AND NOT beta.occurrence_skipped(p.id,e.s)"),
                ("beta.legacy_lunar_candidates", "AND NOT EXISTS(SELECT FROM beta.occurrence o WHERE o.rule=p.id AND o.starts=e.starts)",
                 "AND NOT beta.occurrence_skipped(p.id,e.starts)")):
            old_header, old_body = self.old[name]
            new_header, new_body = self.new[name]
            self.assertEqual(squash(new_header), squash(old_header), name)
            self.assertEqual(squash(new_body), squash(old_body.replace(anchor, anchor + " " + predicate)), name)

    def test_skip_is_lifted_only_by_an_explicit_supersession_row(self):
        body = self.new["beta.occurrence_skipped"][1]
        self.assertIn("d.decision='skipped'", body)
        self.assertIn("NOT EXISTS(SELECT 1 FROM beta.occurrence_supersession s WHERE s.review=d.review)", body)
        text = sql.read(MIGRATION)
        self.assertIn("occurrence_supersession_immutable BEFORE UPDATE OR DELETE OR TRUNCATE", text)
        self.assertEqual(re.findall(r"INSERT INTO beta.occurrence_supersession", text).__len__(), 1)
        supersede = self.new["beta.supersede_occurrence_skip"][1]
        self.assertTrue(sql.lock_precedes_writes(supersede))
        self.assertIn("beta.ui_owner(actor,bot_id)", supersede)

    def test_nothing_else_writes_or_deletes_decisions(self):
        for name in ("e0035_03_occurrence_decision.sql", MIGRATION):
            for fn, (_, body) in sql.functions(name).items():
                if fn != "beta.journal_decide_occurrence":
                    self.assertNotIn("INSERT INTO beta.occurrence_decision(", body, fn)
                self.assertNotRegex(body, r"(UPDATE|DELETE FROM) beta\.occurrence_decision", fn)


class RecoveryShapeTests(unittest.TestCase):
    def setUp(self):
        self.recover = sql.functions(MIGRATION)["beta.recover_occurrence_intent"][1]

    def test_recovery_never_applies_a_decision_or_touches_the_intent(self):
        self.assertTrue(sql.lock_precedes_writes(self.recover))
        for token in ("materialize_candidate", "INSERT INTO beta.occurrence(", "INSERT INTO beta.override_",
                      "INSERT INTO beta.occurrence_decision", "journal_intent SET", "DELETE FROM beta.journal_intent",
                      "UPDATE beta.journal_intent", "INSERT INTO beta.journal_intent"):
            self.assertNotIn(token, self.recover)
        self.assertIn("INSERT INTO beta.journal_operation VALUES(op,verdict)", self.recover)
        self.assertIn("IS DISTINCT FROM beta.occurrence_binding_for(o,", self.recover)
        self.assertIn("P2111", self.recover)

    def test_status_is_read_only(self):
        body = sql.functions(MIGRATION)["beta.occurrence_review_status"][1]
        for token in ("INSERT", "UPDATE", "DELETE", "pg_advisory", "FOR UPDATE"):
            self.assertNotIn(token, body)
        self.assertIn("STABLE", sql.read(MIGRATION).split("CREATE FUNCTION beta.occurrence_review_status")[1][:400])


class ArchiveValidationShapeTests(unittest.TestCase):
    def setUp(self):
        self.text = sql.read(MIGRATION)
        self.stage1 = STAGE1_VALIDATOR.read_text()

    def test_patch_anchors_occur_exactly_once_in_the_pinned_stage1_validator(self):
        self.assertEqual(self.stage1.count("jb.event='approval_consumption'"), 1)
        self.assertEqual(self.stage1.count("f.id,f.digest)) AS intent_ok"), 1)
        self.assertIn("RAISE EXCEPTION 'installed e0034_restore.violations differs from the pinned Stage 1 text'", self.text)
        self.assertIn("ALTER FUNCTION e0034_restore.violations(name) RENAME TO violations_stage1", self.text)

    def test_wrapper_returns_stage1_and_occurrence_findings(self):
        wrapper = sql.functions(MIGRATION)["e0034_restore.violations"][1]
        self.assertIn("violations_stage1(arch)", wrapper)
        self.assertIn("e0035_restore.occurrence_violations(arch)", wrapper)

    def test_approved_is_accepted_only_for_an_occurrence_review_operation(self):
        # B1: the Stage 1 accepting outcomes stay exactly ['active','replaced']; 'approved' is bound to the event.
        self.assertNotIn("ARRAY['active','replaced','approved']", self.text)
        self.assertNotRegex(self.text, r"FUNCTION e0034_restore\.accepting_outcomes")
        self.assertIn("IF e0034_restore.accepting_outcomes() IS DISTINCT FROM ARRAY['active','replaced'] THEN", self.text)
        self.assertIn("a3 text:='AND m.outcome=ANY(e0034_restore.accepting_outcomes())) AS marker_ok'", self.text)
        self.assertIn("IF n1<>1 OR n2<>1 OR n3<>1 THEN", self.text)
        patch = self.text[self.text.index("d:=replace(d,a3,"):]
        patch = patch[:patch.index("EXECUTE d;")]
        self.assertIn("m.outcome=''approved'' AND EXISTS(SELECT 1", patch)
        self.assertIn("jb.operation=f.operation AND jb.epoch=f.epoch AND jb.event=''occurrence_review''", patch)
        body = sql.functions(MIGRATION)["e0035_restore.occurrence_violations"][1]
        bridge = body[body.index("'bridge_without_decision'"):]
        for needle in ("j.event='occurrence_review'", "d.decision='approved'", "o.state='approved'", "o.digest=f.digest",
                       "d.operation=f.operation"):
            self.assertIn(needle, bridge)

    def test_skipped_lunar_review_requires_a_conflict_marker_for_every_identity(self):
        # B3: a skipped generic or paired review with any captured identity lacking its 'conflict' marker is a violation,
        # and an archive without the marker table reports every lunar skip.
        body = sql.functions(MIGRATION)["e0035_restore.occurrence_violations"][1]
        self.assertEqual(body.count("'incomplete_skip_markers'"), 2)
        marker = body[body.index("IF e0034_restore.has_rel(arch,'lunar_generic_occurrence')"):]
        for needle in ("d.decision='skipped' AND r.path IN ('generic','paired')", "jsonb_array_elements(r.candidates)",
                       "m.identity=c.e->'identity' AND m.disposition='conflict'"):
            self.assertIn(needle, marker)

    def test_every_new_event_failure_mode_has_a_named_violation(self):
        body = sql.functions(MIGRATION)["e0035_restore.occurrence_violations"][1]
        for reason in ("intent_unresolved", "decision_unjournaled", "receipt_mismatch",
                       "terminal_offer_without_decision", "approved_without_stamped_rows", "stamp_mismatch",
                       "evidence_missing", "bridge_without_decision", "incomplete_skip_markers"):
            self.assertIn(f"'{reason}'", body)

    def test_restore_receipt_formula_has_the_same_field_order_as_the_live_receipt(self):
        live = sql.functions("e0035_03_occurrence_decision.sql")["beta.occurrence_receipt"][1]
        restore = sql.functions(MIGRATION)["e0035_restore.occurrence_receipt_of"][1]

        def fields(body):
            raw = re.search(r"concat_ws\(':',(.*?)\),'UTF8'", body, re.S).group(1)
            raw = squash(raw).replace("(extract(epoch FROM o.conflict_start)", "(extract(epoch FROM conflict_start)")
            return [part.strip().replace("o.", "") for part in re.split(r",(?![^()]*\))", raw)]
        self.assertEqual(fields(live), fields(restore))

    def test_restore_helpers_are_not_executable_by_the_gateway(self):
        grant = re.search(r"GRANT EXECUTE ON FUNCTION(.*?)TO personal_gateway", self.text, re.S).group(1)
        self.assertNotIn("restore", grant)
        self.assertNotIn("violations", grant)


class RecoveryJournalTests(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(TemporaryDirectory())
        self.journal = self.enterContext(AuthorityJournal.create(Path(root) / "journal", b"s" * 32))
        self.markers, self.trace = {}, []
        self.attestor = FakeDatabase(self.markers, self.trace)
        self.application = FakeDatabase(self.markers, self.trace, fail_decide=True)
        self.ops = JournalOperations(self.journal, self.attestor, self.application)
        self.operation = str(uuid4())
        self.obj, self.evidence = occurrence_intent(receipt(), "accept_override", 41)

    def crash_during_decision(self):
        with self.assertRaises(OSError):
            self.ops.execute("occurrence_review", self.obj, self.evidence,
                             (OWNER, BOT, receipt().offer_id, receipt().origin, "accept_override", 41),
                             operation_id=self.operation)

    def test_orphan_is_closed_by_a_marker_and_the_intent_is_finished_not_discarded(self):
        self.crash_during_decision()
        self.assertEqual(self.journal.operation(self.operation)[-1]["phase"], "intent")
        self.assertEqual(self.ops.recover_occurrence_review(self.operation, OWNER, BOT), "orphaned")
        original, latest = self.journal.operation(self.operation)
        self.assertEqual((original["phase"], latest["phase"]), ("intent", "commit"))
        self.assertEqual(original["object"], self.obj)
        self.assertIn("recover_sql", self.trace)

    def test_recovery_is_idempotent_and_replays_the_stored_marker_without_new_writes(self):
        self.crash_during_decision()
        self.ops.recover_occurrence_review(self.operation, OWNER, BOT)
        before = list(self.trace)
        self.assertEqual(self.ops.recover_occurrence_review(self.operation, OWNER, BOT), "orphaned")
        self.assertEqual(self.trace, before)

    def test_explicit_resume_reapplies_the_original_attested_decision(self):
        self.crash_during_decision()
        self.application.fail_decide = False
        with patch.object(self.application, "execute", wraps=self.application.execute) as spy:
            outcome = self.ops.recover_occurrence_review(self.operation, OWNER, BOT, resume=receipt().origin)
        self.assertEqual(outcome, "approved")
        decide = [c for c in spy.call_args_list if "journal_decide_occurrence" in c.args[0]]
        self.assertEqual(decide[0].args[1], (self.operation, OWNER, BOT, receipt().offer_id, receipt().origin,
                                             "accept_override", 41))
        self.assertEqual(self.journal.operation(self.operation)[-1]["phase"], "commit")

    def test_other_events_and_bad_resume_are_refused(self):
        self.crash_during_decision()
        with self.assertRaises(ValueError):
            self.ops.recover_occurrence_review(self.operation, OWNER, BOT, resume=0)
        with self.assertRaises(Exception):
            self.ops.recover_occurrence_review(str(uuid4()), OWNER, BOT)


class GatewayReadOnlyTests(unittest.TestCase):
    def test_status_and_recovery_do_not_enter_the_decision_path(self):
        gateway = FakeGateway()
        gateway_calls = []
        operations = RecordingOperations()
        subject = OccurrenceGateway(operations, gateway, OWNER, BOT)
        gateway.execute = lambda sql_text, params=(): (gateway_calls.append(sql_text) or
                                                       SimpleNamespace(fetchone=lambda: ("lapsed", None, 0)))
        self.assertEqual(subject.status(REVIEW)[0], "lapsed")
        self.assertEqual(len(gateway_calls), 1)
        self.assertIn("occurrence_review_status", gateway_calls[0])
        self.assertEqual(operations.calls, [])
