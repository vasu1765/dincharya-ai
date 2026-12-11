from types import SimpleNamespace
import re
import unittest
from uuid import uuid4

from dincharya.conflict_rule_transition import RuleTransitionGateway, TransitionPreview, TransitionRefused

try:
    from . import unified_sql as sql
    from .occurrence_fixtures import BOT, OWNER, RULE
except ImportError:  # discovered with tests/experimental_unified as the top-level directory
    import unified_sql as sql
    from occurrence_fixtures import BOT, OWNER, RULE

MIGRATION = "e0035_06_pause_resume_modify.sql"


def squash(text):
    return re.sub(r"\s+", " ", text).strip()


class Fake:
    autocommit = True
    info = SimpleNamespace(transaction_status=0)

    def __init__(self, preview=None, replay=None, apply=None):
        self.rows = {"preview_rule_transition": preview, "rule_transition_replay": replay,
                     "apply_rule_transition": apply}
        self.calls = []

    def execute(self, text, params=()):
        self.calls.append(text)
        name = next(key for key in self.rows if key in text)
        return SimpleNamespace(fetchone=lambda: self.rows[name])


PREVIEW = ("ok", None, 4, "a" * 64, "b" * 64, 0)


class TransitionGatewayTests(unittest.TestCase):
    def test_pause_and_resume_apply_the_reviewed_snapshot(self):
        for action, state in (("pause", "paused"), ("resume", "active")):
            fake = Fake(PREVIEW, None, ("applied", None, state))
            subject = RuleTransitionGateway(fake, OWNER, BOT)
            preview = subject.preview(RULE, action)
            self.assertEqual((preview.revision, preview.generation_digest), (4, "a" * 64))
            self.assertEqual(subject.apply(preview, 31), state)

    def test_changed_revision_generation_or_conflicts_require_fresh_review_without_retry(self):
        for reason in ("rule_revision_changed", "enabling_generation_changed", "conflict_set_changed"):
            fake = Fake(PREVIEW, None, ("fresh_review", reason, "paused"))
            subject = RuleTransitionGateway(fake, OWNER, BOT)
            with self.assertRaises(TransitionRefused) as refused:
                subject.apply(subject.preview(RULE, "resume"), 31)
            self.assertEqual((refused.exception.reason, refused.exception.fresh_review), (reason, True))
            self.assertEqual(sum("apply_rule_transition" in call for call in fake.calls), 1)

    def test_resume_into_a_conflict_and_lunar_resume_are_refused_not_overridden(self):
        for reason in ("conflict", "lunar_resume_fenced", "wrong_state"):
            fake = Fake(("refused", reason, None, None, None, 1))
            with self.assertRaises(TransitionRefused) as refused:
                RuleTransitionGateway(fake, OWNER, BOT).preview(RULE, "resume")
            self.assertEqual((refused.exception.reason, refused.exception.fresh_review), (reason, False))

    def test_replay_of_a_committed_transition_never_reenters_the_mutating_path(self):
        fake = Fake(PREVIEW, ("paused",), ("applied", None, "paused"))
        subject = RuleTransitionGateway(fake, OWNER, BOT)
        self.assertEqual(subject.apply(subject.preview(RULE, "pause"), 31), "paused")
        self.assertFalse(any("apply_rule_transition" in call for call in fake.calls))

    def test_malformed_requests_are_refused_with_no_sql(self):
        fake = Fake(PREVIEW)
        subject = RuleTransitionGateway(fake, OWNER, BOT)
        with self.assertRaises(TransitionRefused):
            subject.preview(RULE, "cancel")
        preview = TransitionPreview(str(uuid4()), "pause", 1, "a" * 64, "b" * 64)
        for request in (0, -4, "9", None):
            with self.assertRaises(ValueError):
                subject.apply(preview, request)
        with self.assertRaises(ValueError):
            TransitionPreview("bad", "pause", 1, "a" * 64, "b" * 64)
        self.assertEqual(fake.calls, [])


class TransitionSqlShapeTests(unittest.TestCase):
    def setUp(self):
        self.text = sql.read(MIGRATION)
        self.functions = sql.functions(MIGRATION)
        self.apply = self.functions["beta.apply_rule_transition"][1]

    def test_no_direct_write_exists_in_the_migration(self):
        self.assertNotRegex(self.text, r"\b(INSERT INTO|UPDATE|DELETE FROM) beta\.")
        self.assertNotIn("beta.slot", self.text)           # reminders stay with the historical apply_change
        self.assertIn("beta.review_change(actor,request_arg,rule_arg,action_arg)", self.apply)
        self.assertIn("beta.apply_change(actor,token)", self.apply)

    def test_apply_locks_first_validates_everything_then_writes_once(self):
        self.assertTrue(sql.lock_precedes_writes(self.apply))
        order = ["rule_transition_unsupported", "s.rule_revision<>expected_revision",
                 "s.generation_digest<>expected_generation", "s.conflict_digest<>expected_conflicts",
                 "s.conflict_count>0", "beta.review_change("]
        positions = [self.apply.index(token) for token in order]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("FOR UPDATE", self.apply)
        self.assertIn("transaction_isolation')<>'read committed'", self.apply)

    def test_every_refusal_path_returns_without_calling_the_writers(self):
        before = self.apply[:self.apply.index("token:=beta.review_change")]
        self.assertEqual(before.count("RETURN QUERY SELECT 'fresh_review'"), 3)
        self.assertEqual(before.count("RETURN QUERY SELECT 'refused'"), 2)
        self.assertNotRegex(before, r"beta\.(review_change|apply_change)\(")
        for reason in ("rule_revision_changed", "enabling_generation_changed", "conflict_set_changed", "conflict"):
            self.assertIn(f"'{reason}'", before)

    def test_snapshot_binds_rows_generations_and_conflicts_and_lunar_resume_is_fenced(self):
        snapshot = self.functions["beta.rule_transition_snapshot"][1]
        for token in ("o.generation", "o.enabled::text", "q.generation AS partner_generation", "NOT o.enabled",
                      "tstzrange(q.starts,q.ends,'[)') && tstzrange(o.starts,o.ends,'[)')"):
            self.assertIn(token, snapshot)
        self.assertIn("'lunar_resume_fenced'", self.functions["beta.rule_transition_unsupported"][1])

    def test_replay_is_stable_read_only_and_lock_free(self):
        body = self.functions["beta.rule_transition_replay"][1]
        self.assertIn("STABLE", self.text.split("CREATE FUNCTION beta.rule_transition_replay")[1][:300])
        for token in ("INSERT", "UPDATE", "DELETE", "pg_advisory", "FOR UPDATE", "apply_change"):
            self.assertNotIn(token, body)

    def test_gateway_grants_are_exactly_the_three_entry_points(self):
        grant = re.search(r"GRANT EXECUTE ON FUNCTION(.*?)TO personal_gateway", self.text, re.S).group(1)
        self.assertEqual(sorted(re.findall(r"beta\.(\w+)\(", grant)),
                         ["apply_rule_transition", "preview_rule_transition", "rule_transition_replay"])


class ModificationShapeTests(unittest.TestCase):
    def setUp(self):
        self.new = sql.functions(MIGRATION)
        self.old = sql.functions("e0035_04_skip_recovery_archive.sql")
        self.base = sql.functions("e0035_00_candidate_enumeration.sql")

    def test_exclusion_by_identity_replaces_exclusion_by_rule_and_time_only(self):
        old_header, old_body = self.base["beta.plan_occurrence_starts"]
        new_header, new_body = self.new["beta.plan_occurrence_starts_by_id"]
        self.assertIn("excluded bigint[]", new_header)
        predicate = "(replaced_rule IS NOT NULL AND o.rule=replaced_rule AND o.starts>as_of) AS skip"
        self.assertEqual(squash(new_body), squash(old_body.replace(predicate, "(o.id=ANY(excluded)) AS skip")))
        self.assertNotIn("o.rule=replaced_rule", new_body)

    def test_civil_enumerate_gains_only_the_source_check_and_identity_exclusion(self):
        _, old_body = self.old["beta.civil_enumerate"]
        _, new_body = self.new["beta.civil_enumerate"]
        added_check = squash("IF beta.modification_unsupported(replaced_rule,p.id,p.epoch) IS NOT NULL "
                             "THEN RAISE EXCEPTION 'replaced schedule is not a supported civil source' USING ERRCODE='22023'; END IF;")
        self.assertIn(added_check, squash(new_body))
        self.assertIn("beta.source_occurrence_ids(replaced_rule,as_of)", new_body)
        self.assertIn("beta.occurrence_skipped(p.id,e.s)", new_body)      # P3 skip filter preserved
        stripped = squash(new_body).replace(added_check + " ", "")
        stripped = stripped.replace("beta.plan_occurrence_starts_by_id(p, ARRAY(SELECT c.s FROM cand c ORDER BY c.s), "
                                    "CASE WHEN replaced_rule IS NULL THEN '{}'::bigint[] ELSE "
                                    "beta.source_occurrence_ids(replaced_rule,as_of) END, as_of)",
                                    "beta.plan_occurrence_starts(p, ARRAY(SELECT c.s FROM cand c ORDER BY c.s), replaced_rule, as_of)")
        self.assertEqual(stripped, squash(old_body))

    def test_source_support_rejects_self_lunar_and_foreign_epoch_and_ids_are_enabled_future_only(self):
        body = self.new["beta.modification_unsupported"][1]
        for reason in ("unknown_source", "self_reference", "epoch", "lunar_unsupported"):
            self.assertIn(f"'{reason}'", body)
        ids = self.new["beta.source_occurrence_ids"][1]
        self.assertIn("o.rule=source_rule AND o.enabled AND o.starts>as_of", ids)
        lunar = self.new["beta.rule_is_lunar"][1]
        for table in ("lunar_generic_rule", "lunar_schedule", "monthly_dashami_rule", "lunar_rule_member"):
            self.assertIn(f"beta.{table}", lunar)
