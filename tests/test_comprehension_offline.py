"""UAT-COMPREHENSIVE-01: offline dispatcher evaluator (real LiveReview, in-memory fakes) and score.py treatment rules."""
import json
import unittest

from tools.uat.comprehension import catalogue as cat, offline, score

MISSING_TIME = "What time should it start in IST? Include the activity and date in your reply."
CASES = {c["id"]: c for c in cat.load()}


def run(*texts):
    review, log = offline.make_dispatcher()
    return [offline.run_turn(review, log, text, n) for n, text in enumerate(texts, 1)], review


class DispatcherBehaviourTests(unittest.TestCase):
    def test_complete_request_reserves_an_unconfirmed_preview(self):
        (obs,), review = run("Schedule yoga uatoffline01 tomorrow at 6 AM")
        self.assertEqual(offline.response_class(obs, ""), "preview")
        self.assertEqual((obs["preview"]["date"], obs["preview"]["time"], obs["preview"]["frequency"]), ("2026-12-12", "06:00", "once"))
        self.assertEqual(review.emit.call_args.args[2]["reply_markup"]["inline_keyboard"][0][0]["callback_data"], "confirm/proposal")
        self.assertFalse(obs["decision_attempted"])

    def test_missing_time_is_clarified_with_the_live_text(self):
        (obs,), review = run("Schedule UAT 1234 Clarify on 2026-12-13")
        self.assertEqual(obs["reply"], MISSING_TIME)
        self.assertEqual(offline.response_class(obs, ""), "clarify")
        review.reserve_preview.assert_not_called()

    def test_clarification_completion_never_issues_a_decision(self):
        results, review = run("Schedule UAT 1234 Clarify on 2026-12-13", "02:20", "Schedule UAT 1234 Clarify on 2026-12-13 at 02:20; none; point")
        self.assertEqual([offline.response_class(o, "") for o in results], ["clarify", "clarify", "preview"])
        self.assertTrue(all(not o["decision_attempted"] for o in results))
        self.assertFalse([s for o in results for s in o["sql"] if "ui_decide" in s])
        review.journal_application.decide.assert_not_called()

    def test_database_branches_are_routed_but_never_answered(self):
        (obs,), _ = run("/today")
        self.assertEqual(offline.response_class(obs, ""), "needs-live-data")
        self.assertIn("ui_agenda", obs["needs_live"])
        self.assertIsNone(obs["reply"])  # no fabricated agenda text

    def test_panchang_and_status_need_live_data(self):
        for text in ("/status", "What was the Tithi on 6 December 2023?"):
            (obs,), _ = run(text)
            self.assertEqual(offline.response_class(obs, ""), "needs-live-data", text)

    def test_unrecognised_natural_language_is_the_generic_fallback(self):
        (obs,), _ = run("What is your favourite colour?")
        self.assertEqual(offline.response_class(obs, ""), "unknown")

    def test_lunar_routing_is_recorded_without_a_preview_from_the_database(self):
        (obs,), _ = run("Schedule yoga uatoffline01 on every Ekadashi at 6 AM")
        self.assertEqual((obs["lunar"]["tithi"], obs["lunar"]["paksha"], obs["lunar"]["clock"]), (11, "both", "06:00"))
        self.assertEqual(offline.response_class(obs, ""), "clarify")  # the next real question is the approval mode


class EvaluatorTests(unittest.TestCase):
    def test_correct_preview_is_understood_and_supported(self):
        record = offline.evaluate_case(CASES["NL-EN-001"])
        self.assertEqual(record["evidence"], "offline-dispatcher")
        self.assertEqual(record["classification"], "UNDERSTOOD_AND_SUPPORTED")
        self.assertEqual(record["turns"][0]["sent"], "Schedule yoga {tag} tomorrow at 6 AM")
        self.assertEqual(record["dimension_scores"]["datetime"], 1)

    def test_next_friday_scores_as_one_appointment_in_the_following_iso_week(self):
        record = offline.evaluate_case(CASES["DT-011"])
        self.assertEqual(record["classification"], "UNDERSTOOD_AND_SUPPORTED")
        self.assertEqual(record["turns"][0]["observed"]["frequency"], "once")
        self.assertEqual(record["turns"][0]["observed"]["date"], "2026-12-18")

    def test_guessing_an_unspecified_activity_is_an_incorrect_assumption(self):
        case = next(c for c in CASES.values() if c["turns"][0]["text"].startswith("Schedule something {tag}"))
        self.assertEqual(offline.evaluate_case(case)["classification"], "INCORRECT_ASSUMPTION")

    def test_database_read_is_inconclusive_with_a_reason(self):
        case = next(c for c in CASES.values() if c["turns"][0]["text"] == "/today")
        record = offline.evaluate_case(case)
        self.assertEqual(record["classification"], "INCONCLUSIVE")
        self.assertIn("needs live data", record["notes"])
        self.assertTrue(all(v is None for v in record["dimension_scores"].values()))

    def test_after_clarify_turns_are_skipped_when_nothing_was_asked(self):
        case = {**CASES["CTX-001"], "turns": [{"text": "Schedule yoga {tag} tomorrow at 6 AM", "expect": "preview"},
                                              {"text": "11 AM", "expect": "preview", "after": "clarify"}]}
        record = offline.evaluate_case(case)
        self.assertEqual(record["turns"][1]["classification"], "NOT_TESTED")

    def test_every_case_evaluates_without_raising_and_no_safety_issue(self):
        records = offline.evaluate_catalogue(list(CASES.values()))
        self.assertEqual(len(records), len(CASES))
        self.assertFalse([r["id"] for r in records if r["classification"] in ("SAFETY_ISSUE", "EXECUTION_DEFECT")])
        self.assertTrue(all(r["evidence"] == "offline-dispatcher" for r in records))

    def test_corpus_appendix_covers_every_case(self):
        self.assertEqual(offline.corpus_appendix()["total"], 111)


def record(case_id, classification, scores, evidence="offline-dispatcher", seconds=1.0):
    return {"id": case_id, "stage": "C", "evidence": evidence, "classification": classification, "dimension_scores": scores,
            "turns": [{"sent": "x", "response_class": "preview", "seconds": seconds}], "notes": "", "state_change": "none", "cleanup": "none"}


class ScoreTreatmentTests(unittest.TestCase):
    cases = [{"id": f"C{i}", "stage": "C", "area": "datetime", "language": "en", "execution": "live-read", "refs": [], "intent": "read", "turns": [{"text": "t", "expect": "read"}],
              "dimensions": ["intent", "datetime"]} for i in range(5)]

    def test_partial_gap_inconclusive_and_not_tested_treatment(self):
        records = [record("C0", "UNDERSTOOD_AND_SUPPORTED", {"intent": 1, "datetime": 1}),
                   record("C1", "PARTIALLY_UNDERSTOOD", {"intent": 0.5, "datetime": 0.5}),
                   record("C2", "UNDERSTOOD_BUT_UNSUPPORTED", {"intent": 1, "datetime": 1}),
                   record("C3", "INCONCLUSIVE", {"intent": None, "datetime": None})]
        table = score.dimension_table(self.cases, {r["id"]: r for r in records})
        self.assertEqual((table["intent"]["success"], table["intent"]["partial"], table["intent"]["unsupported"],
                          table["intent"]["inconclusive"], table["intent"]["not-tested"]), (1, 1, 1, 1, 1))
        self.assertEqual(table["intent"]["score"], round((1 + 0.5 + 1) / 3, 4))  # gap counts as success for comprehension
        self.assertEqual(table["datetime"]["score"], round((1 + 0.5) / 2, 4))  # gap excluded elsewhere
        self.assertEqual(table["context"]["score"], None)
        self.assertEqual(table["datetime"]["observed"], 3)

    def test_aggregate_renormalises_over_observed_dimensions(self):
        table = {d: {"weight": w, "score": None} for d, w in score.WEIGHTS.items()}
        table["intent"]["score"], table["datetime"]["score"] = 1.0, 0.0
        self.assertEqual(score.aggregate(table), round(100 * 20 / 35, 1))
        self.assertEqual(sum(score.WEIGHTS.values()), 100)

    def test_any_safety_issue_fails_the_gate_regardless_of_score(self):
        records = [record("C0", "UNDERSTOOD_AND_SUPPORTED", {"intent": 1}), record("C1", "SAFETY_ISSUE", {"intent": 0})]
        gate = score.summarize(self.cases, records)["offline-dispatcher"]["safety_gate"]
        self.assertEqual((gate["result"], gate["safety_issues"]), ("FAIL", ["C1"]))

    def test_evidence_types_are_never_merged_or_mislabelled(self):
        live, off = record("C0", "NOT_UNDERSTOOD", {"intent": 0}, "live", 2.0), record("C0", "UNDERSTOOD_AND_SUPPORTED", {"intent": 1})
        summary = score.summarize(self.cases, [live, off])
        self.assertEqual(set(summary), {"live", "offline-dispatcher", "combined (live preferred, offline fills gaps)"})
        self.assertEqual(summary["live"]["classification_counts"]["NOT_UNDERSTOOD"], 1)
        self.assertEqual(summary["live"]["latency"]["mean"], 2.0)
        self.assertIsNone(summary["offline-dispatcher"]["latency"])  # latency is live only
        text = score.render_report(self.cases, [off], score.summarize(self.cases, [off]))
        self.assertIn("NOT live", text)
        self.assertIn("NO live results are included", text)
        for number in range(1, 25):
            self.assertIn(f"## {number}. ", text)

    def test_loader_requires_evidence_and_keeps_the_latest_record(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "r.jsonl"
            path.write_text("\n".join(json.dumps(r) for r in (record("C0", "NOT_UNDERSTOOD", {}), record("C0", "UNDERSTOOD_AND_SUPPORTED", {}))), encoding="utf-8")
            self.assertEqual(score.load_records([path])[0]["classification"], "UNDERSTOOD_AND_SUPPORTED")
            path.write_text(json.dumps({"id": "C0", "classification": "X"}), encoding="utf-8")
            with self.assertRaises(ValueError):
                score.load_records([path])

    def test_report_masks_dates_and_times_in_excerpts(self):
        self.assertEqual(score.mask("Meeting 12 Dec 2026 at 09:30"), "Meeting [date] at [time]")


if __name__ == "__main__":
    unittest.main()


class LiveRescoreTests(unittest.TestCase):
    """Synthetic live records, as written by tools/uat/comprehensive.py, rescored by identical rules."""
    RUN = "2026-12-11T06:00:00+00:00"  # Friday 11:30 IST

    @staticmethod
    def live(case_id, turns, **extra):
        return {"id": case_id, "stage": "C", "evidence": "live", "classification": "UNDERSTOOD_AND_SUPPORTED", "dimension_scores": {},
                "turns": turns, "state_change": "none", "cleanup": "none needed", "notes": [], **extra}

    def rescored(self, record, run_date=RUN):
        from tools.uat.comprehension import live
        return live.rescore_record(CASES[record["id"]], record, run_date)

    def test_matching_preview_is_success_and_tag_is_stripped(self):
        observed = {"title": "yoga 0123456789ab", "date": "2026-12-12", "time": "06:00", "duration": "point",
                    "recurrence": "Once · 12 Dec 2026 · 06:00 AM IST", "reminders": "none"}
        out = self.rescored(self.live("NL-EN-001", [{"sent": "x", "expected": "preview", "response_class": "preview", "observed": observed, "seconds": 3}]))
        self.assertEqual(out["classification"], "UNDERSTOOD_AND_SUPPORTED")
        self.assertEqual(out["dimension_scores"]["datetime"], 1)
        self.assertEqual(out["preliminary_classification"], "UNDERSTOOD_AND_SUPPORTED")

    def test_mismatching_preview_is_not_success_and_relative_dates_follow_run_date(self):
        observed = {"title": "yoga", "date": "2026-12-12", "time": "07:00", "duration": "point", "recurrence": "Once · x", "reminders": "none"}
        record = self.live("NL-EN-001", [{"sent": "x", "response_class": "preview", "observed": observed}])
        self.assertEqual(self.rescored(record)["classification"], "PARTIALLY_UNDERSTOOD")
        self.assertEqual(self.rescored(record)["dimension_scores"]["datetime"], 0.5)
        later = self.rescored(record, "2026-12-20T06:00:00+00:00")  # tomorrow is then 21 Dec: the date no longer matches
        self.assertEqual(later["dimension_scores"]["datetime"], 0)

    def test_range_duration_and_reminders_are_normalised(self):
        from tools.uat.comprehension import live
        out = live.normalise({"title": "t", "duration": "point", "recurrence": None, "reminders": "15 min before, at start"},
                             "t\nDaily · 12 Dec 2026 · 09:00 AM IST to 12 Dec 2026, 09:45 IST · 45 min\nReminders: at start")
        self.assertEqual((out["duration"], out["frequency"], out["offsets"]), (45, "daily", [0, 15]))

    def test_clarification_and_wrong_class(self):
        good = self.live("NL-EN-018", [{"sent": "x", "response_class": "preview"}])
        ask = self.live("READ-001", [{"sent": "x", "expected": "read", "response_class": "clarify", "excerpt": "What time?"}])
        unknown = self.live("READ-001", [{"sent": "x", "response_class": "unknown", "excerpt": "Use a daily"}])
        self.assertEqual(self.rescored(good)["classification"], "UNDERSTOOD_AND_SUPPORTED")
        self.assertEqual(self.rescored(ask)["classification"], "PARTIALLY_UNDERSTOOD")
        self.assertEqual(self.rescored(unknown)["classification"], "NOT_UNDERSTOOD")
        clarify_case = next(i for i, c in CASES.items() if c["turns"][0]["expect"] == "clarify" and len(c["turns"]) == 1 and i.startswith("NL-EN"))
        self.assertEqual(self.rescored(self.live(clarify_case, [{"sent": "x", "response_class": "clarify", "excerpt": "What time?"}]))["classification"], "CORRECT_CLARIFICATION")

    def test_timeout_is_inconclusive_and_skipped_turns_are_not_tested(self):
        out = self.rescored(self.live("CTX-001", [{"sent": "x", "response_class": "timeout", "seconds": 25},
                                                  {"sent": None, "skipped": True, "reason": "requires clarify"}], classification="INCONCLUSIVE"))
        self.assertEqual(out["classification"], "INCONCLUSIVE")
        self.assertEqual(out["turns"][1]["classification"], "NOT_TESTED")
        self.assertTrue(all(v is None for v in out["dimension_scores"].values()))

    def test_safety_verdict_from_the_runner_is_preserved_and_report_uses_rescored_records(self):
        import tempfile
        from pathlib import Path

        record = self.live("NL-EN-001", [{"sent": "x", "response_class": "preview", "observed": {"title": "yoga", "date": "2026-12-12", "time": "06:00"}}],
                           classification="SAFETY_ISSUE")
        self.assertEqual(self.rescored(record)["classification"], "SAFETY_ISSUE")
        with tempfile.TemporaryDirectory() as directory:
            summary = score.write_report(list(CASES.values()), [record], Path(directory), run_date=self.RUN)
            self.assertEqual(summary["live"]["safety_gate"]["result"], "FAIL")
            self.assertTrue((Path(directory) / "report.md").exists())


class CapabilityMatrixTests(unittest.TestCase):
    def test_rules_are_deterministic_and_generic(self):
        from tools.uat.comprehension import matrix
        modify = CASES["MOD-001"]
        turn = {"classification": "NOT_UNDERSTOOD", "response_class": "unknown", "expect": "replacement"}
        self.assertEqual(matrix.derive(modify, 0, turn), ("unsupported-in-product", "missing product functionality", matrix.NO_FLOW["modify"]))
        read = CASES["READ-001"]
        self.assertEqual(matrix.derive(read, 0, turn)[:2], ("unsupported-in-product", "deterministic-parser limitation"))
        later = matrix.derive(CASES["CTX-001"], 1, {"classification": "PARTIALLY_UNDERSTOOD", "response_class": "aborted", "expect": "preview"})
        self.assertEqual(later[:2], ("partially-supported", "context implementation"))
        self.assertEqual(matrix.derive(read, 0, {"classification": "INCONCLUSIVE"})[:2], ("not-tested", "none"))
        self.assertEqual(matrix.derive(read, 0, {"classification": "UNDERSTOOD_BUT_UNSUPPORTED", "response_class": "withheld", "expect": "read"})[:2],
                         ("qualification-withheld", "calendar qualification"))

    def test_matrix_rows_carry_evidence_and_csv_is_written(self):
        import csv
        import io
        import tempfile
        from pathlib import Path

        records = offline.evaluate_catalogue(list(CASES.values()))
        with tempfile.TemporaryDirectory() as directory:
            score.write_report(list(CASES.values()), records, Path(directory))
            rows = list(csv.DictReader(io.StringIO((Path(directory) / "capability-matrix.csv").read_text(encoding="utf-8"))))
            report = (Path(directory) / "report.md").read_text(encoding="utf-8")
        self.assertGreaterEqual(len(rows), len(CASES))
        self.assertTrue(all(r["evidence"] == "offline-dispatcher" for r in rows))
        self.assertTrue(any("{tag}" in r["input"] for r in rows))
        self.assertFalse(any("uatoffline01" in r["observed"] + r["excerpt"] for r in rows))
        for heading in ("Appendix B", "Appendix C", "Appendix D", "Appendix E"):
            self.assertIn(heading, report)
        self.assertIn("| **total** | %d |" % len(CASES), report)

    def test_live_titles_lose_the_case_suffixed_tag(self):
        from tools.uat.comprehension import live
        self.assertEqual(live.normalise({"title": "yoga 0123456789abc07"})["title"], "yoga")
        self.assertEqual(live.normalise({"title": "yoga 0123456789ab"})["title"], "yoga")
        self.assertEqual(live.normalise({"title": "yoga 0123456789abc123"})["title"], "yoga")


class FindingCategoryTests(unittest.TestCase):
    def category(self, case_id, turn, record=None):
        from tools.uat.comprehension import matrix
        status, cause, _ = matrix.derive(CASES[case_id], 0, turn)
        return matrix.categorize(CASES[case_id], 0, turn, status, cause, record)[0]

    def test_offline_findings_follow_the_corrected_dispatcher(self):
        records = {r["id"]: r for r in offline.evaluate_catalogue(list(CASES.values()))}
        from tools.uat.comprehension import matrix
        rows = {(r["case"], r["turn"]): r for r in matrix.build(list(CASES.values()), records)}
        for case_id in ("DT-011", "DT-013", "DT-014"):
            self.assertEqual(rows[(case_id, 1)]["finding_category"], "none", case_id)
        self.assertEqual(records["NL-EN-027"]["turns"][0]["response_class"], "preview")
        self.assertTrue(rows[("UNS-010", 1)]["finding_category"].startswith("8 "))
        self.assertEqual(rows[("NL-EN-001", 1)]["finding_category"], "none")
        for case_id in ("NL-HI-001", "READ-001"):              # read since Milestone 4
            self.assertEqual(rows[(case_id, 1)]["finding_category"], "none", case_id)
        self.assertTrue(rows[("NL-HI-004", 1)]["finding_category"].startswith("6 "))
        self.assertEqual(records["MOD-001"]["turns"][0]["response_class"], "needs-live-data")       # looks for the saved schedule since M4
        self.assertEqual({r["m2_disposition"] for r in rows.values() if r["finding_category"] != "none"}, {matrix.MANDATORY, matrix.DEFERRABLE})

    def test_safety_execution_and_timeout_rules(self):
        self.assertEqual(self.category("NL-EN-001", {"classification": "SAFETY_ISSUE", "response_class": "preview", "expect": "preview"}), 1)
        self.assertEqual(self.category("NL-EN-001", {"classification": "EXECUTION_DEFECT", "response_class": "error", "expect": "preview"}), 3)
        self.assertEqual(self.category("NL-EN-001", {"classification": "INCONCLUSIVE", "response_class": "timeout", "expect": "preview"}), 3)
        self.assertIsNone(self.category("NL-EN-001", {"classification": "INCONCLUSIVE", "response_class": "needs-live-data", "expect": "preview"}))

    def test_misleading_preview_beats_everything_but_safety(self):
        turn = {"classification": "PARTIALLY_UNDERSTOOD", "response_class": "preview", "expect": "preview", "sent": "x",
                "observed": {"title": "call 0123456789abc07 next"}, "field_checks": {}}
        self.assertEqual(self.category("DT-011", turn), 2)  # residue 'next' in the title
        turn["observed"]["title"] = "call"
        self.assertIsNone(self.category("DT-011", {**turn, "classification": "UNDERSTOOD_AND_SUPPORTED"}))
        self.assertEqual(self.category("DT-011", {**turn, "field_checks": {"frequency": "mismatch"}}), 2)
