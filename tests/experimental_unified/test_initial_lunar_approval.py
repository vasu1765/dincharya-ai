"""Static integration checks for the pending lunar offer extension."""

import unittest

from tests.experimental_unified import native_inventory
from tests.experimental_unified import unified_sql


MIGRATION = "e0035_08_initial_lunar_approval.sql"


class InitialLunarApprovalTests(unittest.TestCase):
    def test_planner_preserves_qualification_and_pending_lunar_provenance(self):
        functions = unified_sql.functions(MIGRATION)
        candidate_body = functions["beta.initial_lunar_candidates"][1]
        for predicate in (
            "p.state IS DISTINCT FROM 'pending'",
            "beta.lunar_rule_allowed(p.id)",
            "beta.lunar_profile_withdrawal",
            "beta.paired_lunar_window(p,false,cutoff)",
            "beta.paired_lunar_candidates",
            "beta.single_lunar_candidates",
            "(c.profile,c.identity)=(m.profile,m.first_identity)",
            "beta.monthly_dashami_calendar",
            "beta.lunar_reference",
        ):
            self.assertIn(predicate, candidate_body)
        plan_body = functions["beta.initial_lunar_plan"][1]
        self.assertIn("c.profile,c.identity", plan_body)
        self.assertIn("NULL,now()", plan_body)

    def test_approval_checks_the_same_digest_before_any_materialization(self):
        functions = unified_sql.functions(MIGRATION)
        preview_body = functions["beta.override_snapshot"][1]
        consume_body = functions["beta.apply_initial_lunar_override"][1]
        for body in (preview_body, consume_body):
            self.assertIn("beta.initial_lunar_plan", body)
            self.assertIn("beta.snapshot_override_plan", body)
        for prerequisite in (
            "o.consumed_xid=pg_current_xact_id_if_assigned()",
            "j.event='approval_consumption'",
            "snapshot.digest IS DISTINCT FROM expected",
        ):
            self.assertLess(consume_body.index(prerequisite), consume_body.index("beta.materialize_candidate"))
        self.assertNotIn("UPDATE beta.occurrence", consume_body)
        self.assertNotIn("GRANT EXECUTE", unified_sql.read(MIGRATION))

    def test_native_fixture_uses_existing_series_journal_and_exact_labels(self):
        group = "run_initial_lunar_approval.sql"
        labels, rejections = native_inventory.header(group)
        self.assertEqual(labels, [label for _, label, _ in native_inventory.calls(group)])
        self.assertEqual(len(labels), 12)
        self.assertEqual(rejections, {"UD-initial-unqualified-lunar-offer-rejected-P2105": "P2105"})
        offer = (native_inventory.HERE / "_initial_lunar_offer.sql").read_text()
        decide = (native_inventory.HERE / "_initial_lunar_decide.sql").read_text()
        self.assertIn("beta.offer_override", offer)
        self.assertIn("beta.journal_override_binding", offer)
        self.assertIn("contract/_attest.sql", decide)
        self.assertIn("beta.journal_decide(", decide)
