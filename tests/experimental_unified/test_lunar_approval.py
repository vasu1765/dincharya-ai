import re
import unittest

try:
    from . import unified_sql as sql
except ImportError:  # discovered with tests/experimental_unified as the top-level directory
    import unified_sql as sql

MIGRATION = "e0035_05_lunar_approval.sql"
DECISION = "e0035_03_occurrence_decision.sql"
OLD_PREDICATE = "EXISTS(SELECT FROM beta.lunar_generic_occurrence o WHERE o.rule=p.id AND o.disposition='conflict')"


def squash(text):
    return re.sub(r"\s+", " ", text).strip()


class PairedWriterTests(unittest.TestCase):
    def setUp(self):
        self.new = sql.functions(MIGRATION)
        self.old = sql.functions("e0035_00_candidate_enumeration.sql")

    def test_paired_writers_differ_from_e0035_00_only_in_the_halt_predicate(self):
        for name in ("beta.project_lunar_members", "beta.recurring_occurrence_plan"):
            old_header, old_body = self.old[name]
            new_header, new_body = self.new[name]
            self.assertEqual(squash(new_header), squash(old_header), name)
            self.assertEqual(old_body.count(OLD_PREDICATE), 1, name)
            self.assertEqual(squash(new_body),
                             squash(old_body.replace(OLD_PREDICATE, "beta.lunar_conflict_unresolved(p.id)")), name)

    def test_qualification_and_atomicity_of_the_historical_writer_are_untouched(self):
        body = self.new["beta.project_lunar_members"][1]
        for token in ("'lunar recurrence needs review'", "ERRCODE='P2001'", "paired_lunar_window", "BEGIN\n   FOR f IN",
                      "EXCEPTION WHEN unique_violation OR exclusion_violation", "'lunar member preview expired'"):
            self.assertIn(token, body)

    def test_halt_lasts_only_while_a_conflict_marker_has_no_terminal_paired_decision(self):
        body = self.new["beta.lunar_conflict_unresolved"][1]
        self.assertIn("m.disposition='conflict'", body)
        self.assertIn("r.path='paired'", body)
        self.assertIn("r.candidates @> jsonb_build_array(jsonb_build_object('identity',m.identity))", body)
        self.assertIn("beta.occurrence_decision d", body)


class CandidateQualificationTests(unittest.TestCase):
    def setUp(self):
        self.body = sql.functions(MIGRATION)["beta.occurrence_review_candidates"][1]

    def test_calendar_qualification_and_sunrise_fences_are_rechecked_at_decision_time(self):
        for token in ("beta.lunar_rule_allowed(p.id)", "beta.lunar_profile_allowed(f.profile)",
                      "beta.lunar_profile_withdrawal", "beta.paired_lunar_window(p,true,cutoff)",
                      "f.disposition IN ('selected','repeated_selected')", "f.selected_day IS NOT NULL",
                      "'Asia/Kolkata'>cutoff", "bound.automatic"):
            self.assertIn(token, self.body)

    def test_the_whole_batch_or_nothing_is_offered(self):
        self.assertIn("IF matched<>wanted", self.body)
        self.assertIn("jsonb_array_length(rv.candidates)", self.body)
        self.assertEqual(self.body.count("RETURN '{}'::timestamptz[]"), 3)
        self.assertEqual(self.body.count("RETURN NULL;"), 1)   # only an unknown path; lunar never returns NULL
        self.assertIn("ELSIF rv.path NOT IN ('generic','paired') THEN\n   RETURN NULL;", self.body)

    def test_an_already_materialized_or_resolved_candidate_is_never_reoffered(self):
        self.assertIn("o.disposition='materialized'", self.body)
        self.assertIn("occ.starts=(f.selected_day+p.at_time) AT TIME ZONE 'Asia/Kolkata'", self.body)


class BatchAtomicityTests(unittest.TestCase):
    def setUp(self):
        self.apply = sql.functions(MIGRATION)["beta.apply_occurrence_approval"][1]
        self.decide = sql.functions(DECISION)["beta.journal_decide_occurrence"][1]
        self.text = sql.read(MIGRATION)

    def test_every_batch_start_is_materialized_through_one_loop_and_verified(self):
        self.assertEqual(self.apply.count("beta.materialize_candidate(p,s,false)"), 1)   # strict: a conflict raises
        self.assertIn("FOREACH s IN ARRAY cand_arr LOOP", self.apply)
        self.assertIn("IF written<>cardinality(cand_arr)", self.apply)
        self.assertIn("count(DISTINCT f.new_starts)", self.apply)
        self.assertTrue(sql.lock_precedes_writes(self.apply))

    def test_approval_and_all_decision_records_share_one_exception_block(self):
        block = self.decide[self.decide.index("BEGIN\n       done:=beta.apply_occurrence_approval"):]
        block = block[:block.index("END;")]
        apply_at = block.index("beta.apply_occurrence_approval(o,rv,r,op)")
        self.assertLess(apply_at, block.index("INSERT INTO beta.occurrence_decision("))
        self.assertLess(block.index("INSERT INTO beta.occurrence_decision("), block.index("INSERT INTO beta.occurrence_decision_row"))
        for state in ("P2103", "P2001", "unique_violation", "exclusion_violation"):
            self.assertIn(state, block)
        self.assertEqual(block.count("verdict:='stale'"), 3)
        # N2: only the two scheduling constraints are a stale refusal; any other integrity error is re-raised.
        integrity = block[block.index("WHEN unique_violation OR exclusion_violation THEN"):]
        self.assertIn("GET STACKED DIAGNOSTICS violated=CONSTRAINT_NAME;", integrity)
        self.assertIn("IF violated IS NULL OR violated NOT IN ('beta_active_start','beta_active_duration') THEN RAISE; END IF;",
                      integrity)
        self.assertLess(integrity.index("THEN RAISE;"), integrity.index("verdict:='stale'"))
        handlers = block[block.index("EXCEPTION\n       WHEN"):]
        self.assertNotIn("P2117", handlers)       # internal faults (P2117) are raised, never caught as a refusal
        self.assertNotIn("WHEN OTHERS", handlers)
        self.assertNotIn("verdict:='approved'", block[:block.index("INSERT INTO beta.occurrence_decision_row")])

    def test_conflict_marker_stays_immutable_and_other_identities_get_markers(self):
        self.assertEqual(self.apply.count("ON CONFLICT(rule,identity) DO NOTHING"), 1)
        self.assertIn("'materialized'", self.apply)
        self.assertNotRegex(self.text, r"UPDATE beta\.lunar_generic_occurrence|DELETE FROM beta\.lunar_generic_occurrence")

    def test_skipped_batch_identities_become_permanent_and_cannot_be_superseded(self):
        skip = sql.functions(MIGRATION)["beta.apply_occurrence_skip"][1]
        self.assertIn("NULL,'conflict') ON CONFLICT(rule,identity) DO NOTHING", skip)
        self.assertTrue(sql.lock_precedes_writes(skip))
        supersede = sql.functions(MIGRATION)["beta.supersede_occurrence_skip"][1]
        self.assertIn("ERRCODE='P2116'", supersede)
        self.assertLess(supersede.index("P2116"), supersede.index("INSERT INTO beta.occurrence_supersession"))


class FencesStayInPlaceTests(unittest.TestCase):
    def setUp(self):
        self.text = sql.read(MIGRATION)

    def test_no_lunar_editing_reenable_or_stage3_grant_model(self):
        self.assertNotRegex(self.text, r"UPDATE beta\.occurrence\b")
        self.assertNotRegex(self.text, r"(?i)\bDISABLE TRIGGER\b|\bALTER TABLE\b")
        for stage3 in ("lunar_grant", "authorize_qualified_lunar", "publish_qualified_lunar", "journal_authorize_lunar"):
            self.assertNotIn(stage3, self.text)
        grants = re.findall(r"GRANT EXECUTE ON FUNCTION (.*?) TO (\w+)", self.text, re.S)
        self.assertEqual(grants, [("beta.supersede_occurrence_skip(bigint,bigint,uuid)", "personal_gateway")])

    def test_accepted_guard_still_refuses_enabling_a_lunar_occurrence(self):
        guard = (sql.ROOT / "database/experimental/stage1/migration/e0034_05_guard_and_activation.sql").read_text()
        self.assertIn("generic lunar occurrence requires a new review", guard)
        self.assertIn("beta.lunar_rule_allowed(NEW.rule)", guard)

    def test_lunar_replace_remains_unoffered(self):
        offerable = (sql.ROOT / "database/experimental/stage1/migration/e0034_04_journal.sql").read_text()
        self.assertIn("OR EXISTS(SELECT FROM beta.lunar_generic_rule l WHERE l.rule=x.target)", offerable)
