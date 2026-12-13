"""Offline checks for the PAN-15 window decision and the gated native manifest."""
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from tools.uat.isolated import environment, lunar_fixture, native_lunar, target

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "database/experimental/panchang/e0037_00_lunar_profile_windows.sql"


class LunarWindowSelectionTests(TestCase):
    def setUp(self):
        # Exercise the exact relational ranking suffix over deterministic eligible
        # rows. PostgreSQL eligibility/locks and publication belong to native UAT.
        sql = MIGRATION.read_text().split("), earliest AS (", 1)[1].split(";", 1)[0]
        self.ranking = "WITH earliest AS (" + sql
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.execute("CREATE TABLE windows(digest TEXT, first_day TEXT, end_day TEXT, day TEXT)")

    def select(self, rows):
        self.db.executemany("INSERT INTO windows VALUES(?,?,?,?)", rows)
        return [r[0] for r in self.db.execute(self.ranking)]

    def test_adjacent_windows_reproduce_old_two_row_ambiguity(self):
        earlier = ("a", "2026-12-04", "2027-03-16", "2026-12-20")
        refresh = ("b", "2027-03-16", "2028-01-01", "2027-03-18")
        self.assertEqual(self.select([refresh, earlier]), ["a"])
        self.assertEqual(self.db.execute("SELECT digest FROM windows WHERE day IS NOT NULL ORDER BY digest LIMIT 2").fetchall(),
                         [("a",), ("b",)])

    def test_overlapping_eligible_profiles_remain_ambiguous(self):
        self.assertEqual(self.select([("a", "2026-12-04", "2027-03-16", "2027-01-19"),
                                      ("b", "2026-12-12", "2027-02-01", "2026-12-20"),
                                      ("c", "2027-03-16", "2028-01-01", "2027-03-18")]), ["b", "a"])

    def test_empty_eligibility_never_selects_profile(self):
        self.assertEqual(self.select([]), [])

    def test_collectively_withheld_overlapping_window_remains_ambiguous(self):
        self.assertEqual(self.select([("a", "2026-12-04", "2027-03-16", "2027-01-19"),
                                      ("b", "2026-12-12", "2027-02-01", None)]), ["a", "b"])


class PairWindowSelectionTests(TestCase):
    def test_staggered_exhaustion_keeps_only_a_compatible_subsequent_pair(self):
        # Run the actual ranking and ambiguity predicate with SQLite scalar
        # expressions substituted for its PostgreSQL-specific LATERAL clause.
        sql = MIGRATION.read_text().split("), first_pair AS (", 1)[1].split("$$;", 1)[0]
        sql = sql.replace("   CROSS JOIN LATERAL (SELECT greatest(s.first_day,k.first_day) AS lo,least(s.end_day,k.end_day) AS hi) common\n", "")
        sql = sql.replace("common.lo", "max(s.first_day,k.first_day)").replace("common.hi", "min(s.end_day,k.end_day)")
        sql = sql.replace("beta.lunar_window_first", "lunar_window_first").replace("SELECT FROM windows", "SELECT 1 FROM windows")
        sql = ("WITH first_pair AS (" + sql).replace("=tithi", "=:tithi").replace(",tod,cutoff)", ",:tod,:cutoff)")
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE windows(digest, ordinal, first_day, end_day, provenance)")
        first, end, next_end = "2026-12-04", "2027-03-16", "2028-01-01"
        dates = {"s1": "2027-02-17", "k1": "2027-02-02", "s2": "2027-03-18", "k2": "2027-04-03"}
        db.create_function("lunar_window_first", 5, lambda digest, start, end, tod, cutoff:
                           dates[digest] if cutoff < dates.get(digest, "") and start <= dates[digest] < end else None)
        db.executemany("INSERT INTO windows VALUES(?,?,?,?,?)", [
            ("s1", 11, first, end, "a"), ("k2", 26, end, next_end, "a")])
        def pairs_on(day):
            return db.execute(sql, {"tithi": 11, "cutoff": day, "tod": "06:00"}).fetchall()

        self.assertEqual(pairs_on("2027-02-01"), [])
        db.executemany("INSERT INTO windows VALUES(?,?,?,?,?)", [
            ("k1", 26, first, end, "a"), ("s2", 11, end, next_end, "a")])
        self.assertEqual(pairs_on("2027-02-01"), [("s1", "k1")])
        self.assertEqual(pairs_on("2027-02-03"), [("s2", "k2")])
        self.assertEqual(pairs_on("2027-02-18"), [("s2", "k2")])
        db.execute("INSERT INTO windows VALUES(?,?,?,?,?)", ("overlap", 11, end, "2027-07-01", "b"))
        self.assertEqual(pairs_on("2027-02-03"), [])


class LunarPlanTests(TestCase):
    def test_exact_mandatory_manifest_and_separate_migration_plan(self):
        plan = environment.build_plan(mode=environment.LUNAR_MODE)
        self.assertEqual(plan["case_manifest_sha256"], sha256((ROOT/lunar_fixture.MANIFEST).read_bytes()).hexdigest())
        self.assertEqual([(case["id"], case["expect"]) for case in plan["mandatory_cases"]],
                         [(case, "pass") for case in native_lunar.CASES])
        self.assertEqual(plan["bounds"], environment.build_plan(mode=environment.FUNCTIONAL_MODE)["bounds"])
        self.assertEqual(plan["pins"], environment.build_plan(mode=environment.FUNCTIONAL_MODE)["pins"])
        sql = [s["stdin_file"] for s in plan["steps"] if "stdin_file" in s]
        self.assertEqual(len(sql), 56)
        self.assertEqual(sql[-1], str(MIGRATION.relative_to(ROOT)))
        self.assertIn("tools.uat.isolated.native_lunar", plan["steps"][-2]["argv"])
        self.assertIn("never", plan["steps"][4]["argv"])
        self.assertIn("none", plan["steps"][4]["argv"])

    def test_exact_digest_cannot_authorize_missing_lunar_fixtures(self):
        revision = "b" * 40
        with patch.object(lunar_fixture, "load", side_effect=FileNotFoundError):
            plan = environment.build_plan(mode=environment.LUNAR_MODE)
        env = {environment.ALLOW_ENV: environment.ALLOW_VALUE,
               environment.GATE_ENV: environment.approval_digest(plan, revision)}
        self.assertIsNone(plan["fixture_index_sha256"])
        self.assertIn("unavailable", environment.gate(env, plan, revision))

    def test_fixture_refuses_manifest_path_escape(self):
        with TemporaryDirectory() as tmp:
            with self.assertRaises(target.TargetRefused):
                lunar_fixture.read(Path(tmp), "../index.json")

    def test_clock_boundary(self):
        self.assertTrue(lunar_fixture.allow_clock(datetime.fromisoformat("2026-12-12T00:00:00+05:30")))
        self.assertFalse(lunar_fixture.allow_clock(datetime.fromisoformat("2026-12-20T00:00:00+05:30")))

    def test_report_refuses_missing_cases_and_silent_skips(self):
        plan = {"fixture_index_sha256": "b" * 64}
        rows = [{"id": case, "outcome": "pass", "proof": {"record": case}} for case in native_lunar.CASES]
        report = {"profile": environment.LUNAR_MODE, "nonce": "a" * 16, "system_identifier": "123456789012",
                  "evidence": "real-persistence", "child_cleanup": "closed",
                  "fixture_index_sha256": "b" * 64, "results": rows}
        def verify():
            return native_lunar.validate_report(json.dumps(report), report["nonce"], report["system_identifier"], plan)

        self.assertTrue(native_lunar.complete(verify()))
        lost = rows.pop()
        with self.assertRaises(target.TargetRefused):
            verify()
        rows.append(lost)
        lost.update(outcome="not-run")
        with self.assertRaises(target.TargetRefused):
            verify()
        lost.pop("proof")
        lost.update(outcome="blocked", diagnostic={"exception": "HarnessBlocked"})
        self.assertFalse(native_lunar.complete(verify()))
        report["fixture_index_sha256"] = "c" * 64
        with self.assertRaises(target.TargetRefused):
            verify()
