"""Offline checks for the PAN-15 window decision and the gated native manifest."""
from datetime import date, datetime
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from dincharya.daily_live import dispatch
from dincharya.lunar_service import sign
from dincharya.preference_review import PreferenceSnapshot
from tools.uat.isolated import environment, lunar_fixture, native_lunar, oracle, target

from test_m2_context_safe import make_review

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

    def test_successor_overlap_starting_on_clock_day_remains_ambiguous(self):
        # Successor overlap [2026-12-21, 2027-02-01) shares its only selected date (2027-01-19) with the
        # incident window, so both windows stay eligible and the two-row ambiguity is preserved.
        self.assertEqual(self.select([("a", "2026-12-04", "2027-03-16", "2027-01-19"),
                                      ("b", "2026-12-21", "2027-02-01", "2027-01-19"),
                                      ("c", "2027-03-16", "2028-01-01", "2027-03-18")]), ["a", "b"])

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
        at = datetime.fromisoformat
        self.assertEqual(lunar_fixture.FIXTURE_CLOCK, (date(2026, 12, 21), date(2027, 1, 3)))
        self.assertFalse(lunar_fixture.allow_clock(at("2026-12-20T23:59:59+05:30")))
        self.assertTrue(lunar_fixture.allow_clock(at("2026-12-21T00:00:00+05:30")))
        self.assertTrue(lunar_fixture.allow_clock(at("2027-01-02T23:59:59+05:30")))
        self.assertFalse(lunar_fixture.allow_clock(at("2027-01-03T00:00:00+05:30")))

    def test_published_and_future_materialization_expectations_are_separate(self):
        # Published artifact expectations keep the elapsed 20 December date; materialization excludes it.
        self.assertEqual(lunar_fixture.INCIDENT_SHUKLA, ("2026-12-20", "2027-01-19", "2027-02-17"))
        self.assertEqual(lunar_fixture.INCIDENT_KRISHNA, ("2027-01-03", "2027-02-02"))
        self.assertEqual(lunar_fixture.incident_expectations()["incident/purnimanta-11"][0], lunar_fixture.INCIDENT_SHUKLA)
        self.assertEqual(lunar_fixture.MATERIALIZED_SHUKLA, ("2027-01-19", "2027-02-17"))
        self.assertEqual(lunar_fixture.MATERIALIZED_KRISHNA, ("2027-01-03", "2027-02-02"))
        start, end = lunar_fixture.FIXTURE_CLOCK
        materialized = set(lunar_fixture.MATERIALIZED_SHUKLA + lunar_fixture.MATERIALIZED_KRISHNA)
        for text in lunar_fixture.INCIDENT_SHUKLA + lunar_fixture.INCIDENT_KRISHNA + (lunar_fixture.INCIDENT_REPEAT,):
            day = date.fromisoformat(text)
            self.assertFalse(start <= day < end, text)  # never ambiguous within the clock window
            if text != lunar_fixture.INCIDENT_REPEAT:
                self.assertEqual(text in materialized, day >= end, text)

    def test_successor_overlap_fixture_is_bound_to_the_first_clock_day(self):
        profile = json.loads((ROOT / "tools/uat/isolated/fixtures/lunar/negative/overlap.profile").read_bytes())
        incident = json.loads((ROOT / "tools/uat/isolated/fixtures/lunar/incident/purnimanta-11.profile").read_bytes())
        self.assertEqual((profile["first"], profile["end"]), lunar_fixture.OVERLAP)
        self.assertEqual(profile["first"], lunar_fixture.FIXTURE_CLOCK[0].isoformat())
        self.assertEqual([f["day"] for f in profile["forecasts"]], ["2027-01-19"])
        self.assertEqual(profile["forecasts"], [f for f in incident["forecasts"]
                                                if profile["first"] <= f["anchor"] < profile["end"]])
        # The overlap must keep lunar_fixture.load's exact-window refusal.
        raw, index, files = lunar_fixture.load(ROOT)
        self.assertEqual(index["files"]["negative/overlap.profile"], sha256(files["negative/overlap.profile"]).hexdigest())

    def test_conflict_partner_day_is_the_earliest_materialized_paired_start(self):
        day = min(map(date.fromisoformat, lunar_fixture.MATERIALIZED_SHUKLA + lunar_fixture.MATERIALIZED_KRISHNA))
        self.assertEqual(day, date(2027, 1, 3))
        self.assertGreaterEqual(day, lunar_fixture.FIXTURE_CLOCK[1])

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


class LunarRemediationTests(TestCase):
    def test_conflict_partner_reaches_civil_duration_preview(self):
        suite = object.__new__(native_lunar.LunarFunctional)
        at = datetime.fromisoformat("2026-12-13T12:00:00+05:30")
        review = make_review()
        review.key = "s" * 32
        tg = SimpleNamespace(approval=SimpleNamespace(owner=101, bot=102, start=0, profile="daily"))
        model = SimpleNamespace(offer=lambda *_: self.fail("unexpected model call"))

        def send(text):
            update = {"update_id": 41001, "message": {"text": text, "date": int(at.timestamp()),
                      "from": {"id": 101, "is_bot": False}, "chat": {"type": "private", "id": 101}}}
            signed = []
            dispatch(review, tg, update, at, lambda body, sig: signed.append((body, sig)), model)
            [(body, sig)] = signed
            self.assertEqual(body["command"]["update"], update)
            self.assertEqual(sig, sign(review.key, "command", body))

        # Retain the historical oracle diagnostic for the reply-only shape.
        before = {"proposal": {}, "ui_call": {}, "proposal_preference": {}}
        after = before | {"ui_call": {"reply": {"method": "sendMessage"}}}
        with self.assertRaises(oracle.SqlDeltaMismatch) as caught:
            oracle.smoke_delta(before, after, {table: 1 for table in before}, substep="create-preview")
        self.assertEqual(caught.exception.evidence, {
            "substep": "create-preview", "kind": "insert-count", "table": "proposal",
            "expected": {"insert": 1, "update": 0, "delete": 0},
            "observed": {"insert": 0, "update": 0, "delete": 0},
        })

        class PartnerPreviewVerified(Exception):
            pass

        def check_partner(text, spec, *, substep):
            self.assertEqual(substep, "lunar-override-partner-preview")
            self.assertIn("on 2027-01-03 at 14:30 for 15 minutes", text)
            self.assertEqual(spec.start.date(), date(2027, 1, 3))
            send(text)
            review.reply.assert_not_called()
            review.reserve_preview.assert_called_once()
            review.emit.assert_called_once()
            update, title, frequency, day, clock, offsets = review.reserve_preview.call_args.args
            self.assertEqual((title, frequency, day, clock, offsets, update["duration_minutes"]),
                             ("UAT Overlap Partner", "once", date(2027, 1, 3), spec.start.time(), [], 15))
            self.assertEqual(clock.isoformat(), "14:30:00")
            raise PartnerPreviewVerified()

        suite.draft = check_partner
        prefs = PreferenceSnapshot(owner_scope="101", revision=0, settings={})
        with patch("dincharya.preference_review.load_preferences", return_value=prefs):
            with self.assertRaises(PartnerPreviewVerified):
                suite.conflict_override()

    def test_lunar_runner_and_report_keep_count_only_delta_at_failed_case(self):
        args = SimpleNamespace(nonce="a" * 16, expect_system_identifier="123456789012",
                               fixture_index_sha256=sha256(b"index").hexdigest(), owner_id=101, bot_id=102,
                               expect_database=target.DB_NAME)
        manifest = {"mode": native_lunar.PROFILE, "cases": [
            {"id": case, "expect": "pass"} for case in native_lunar.CASES]}

        def mismatch(_):
            oracle.smoke_delta({"override_pair": {1: {"stamp": None}}},
                               {"override_pair": {1: {"stamp": "private-row-value"}}}, {},
                               substep="lunar-override-confirm", tables_to_read=native_lunar.LunarFunctional.tables)

        cases = {case: lambda _: {"tested": True} for case in native_lunar.CASES}
        cases["LUN-CONFLICT-OVERRIDE"] = mismatch
        with (patch.dict(native_lunar.CASES, cases),
              patch.object(lunar_fixture, "load_manifest", return_value=manifest),
              patch.object(lunar_fixture, "load", return_value=(b"index", {}, {})),
              patch.object(native_lunar, "version", return_value="3.2.13"),
              patch.object(native_lunar.pgharness, "PgHarness") as harness,
              patch.object(native_lunar, "LunarFunctional") as suite):
            suite.return_value.today = date(2026, 12, 13)
            suite.tables = native_lunar.TABLES | native_lunar.LUNAR_TABLES
            harness.return_value.epoch = "synthetic-epoch"
            report = native_lunar.run(args)
            harness.return_value.close.assert_called_once()

        def verify():
            return native_lunar.validate_report(json.dumps(report), args.nonce, args.expect_system_identifier,
                                                {"fixture_index_sha256": args.fixture_index_sha256})

        self.assertEqual(verify(), report)
        self.assertFalse(native_lunar.complete(report))
        self.assertNotIn("private-row-value", json.dumps(report))
        failed, *remaining = report["results"][9:]
        self.assertEqual(failed["outcome"], "fail")
        self.assertEqual([row["outcome"] for row in remaining], ["not-run"] * 3)
        evidence = failed["diagnostic"]["sql_delta"]
        self.assertEqual(evidence, {"case": "LUN-CONFLICT-OVERRIDE", "substep": "lunar-override-confirm",
                                   "kind": "existing-rows", "table": "override_pair",
                                   "expected": {"insert": 0, "update": 0, "delete": 0},
                                   "observed": {"insert": 0, "update": 1, "delete": 0}})
        for key, invalid in (("case", "LUN-LIFECYCLE"), ("substep", "unknown"), ("table", "private-table"),
                             ("kind", "unknown"), ("observed", {"insert": 0, "update": True, "delete": 0})):
            with self.subTest(key=key), patch.dict(evidence, {key: invalid}):
                with self.assertRaises(target.TargetRefused):
                    verify()


class ReviewReferenceEnforcementTests(TestCase):
    REPO = Path(__file__).resolve().parents[1]

    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        for name in ("independent-review.json", "independent-review-overlap-successor.json"):
            target_path = self.repo / "docs/evidence/lunar-functional" / name
            target_path.parent.mkdir(parents=True, exist_ok=True)
            target_path.write_bytes((self.REPO / "docs/evidence/lunar-functional" / name).read_bytes())
        self.pins = json.loads((self.REPO / lunar_fixture.REVIEW_PINS).read_bytes())

    def load(self, **changes):
        return lunar_fixture.review_pins(json.dumps(self.pins | changes).encode(), self.repo)

    def overlap(self):
        return self.pins["overlap_review"]

    def test_committed_pins_are_accepted(self):
        self.assertEqual(self.load()["overlap_review"], self.overlap())
        self.assertEqual(lunar_fixture.review_pins((self.REPO / lunar_fixture.REVIEW_PINS).read_bytes(), self.REPO),
                         self.pins)

    def test_placeholder_or_pending_reference_is_refused(self):
        for text in ("docs/evidence/l1l2/LUNAR-SUCCESSOR-01.md #independent-qualification PENDING review",
                     self.overlap() + " PENDING", "PLACEHOLDER", " "):
            with self.subTest(text=text), self.assertRaises(target.TargetRefused):
                self.load(overlap_review=text)

    def test_unqualified_verdict_is_refused(self):
        with self.assertRaises(target.TargetRefused):
            self.load(overlap_review=self.overlap().replace("#overlap QUALIFIED", "#overlap PASS"))
        with self.assertRaises(target.TargetRefused):
            self.load(guard_review=self.pins["guard_review"].replace("#guard PASS", "#guard QUALIFIED"))

    def test_record_verdict_must_match(self):
        path = self.repo / "docs/evidence/lunar-functional/independent-review-overlap-successor.json"
        record = json.loads(path.read_bytes())
        record["overlap"]["verdict"] = "REJECTED"
        raw = json.dumps(record).encode()
        path.write_bytes(raw)
        text = self.overlap().replace(self.overlap().split()[2], sha256(raw).hexdigest())
        with self.assertRaises(target.TargetRefused):
            self.load(overlap_review=text)

    def test_missing_referenced_file_is_refused(self):
        (self.repo / "docs/evidence/lunar-functional/independent-review-overlap-successor.json").unlink()
        with self.assertRaises(target.TargetRefused):
            self.load()

    def test_digest_mismatch_is_refused(self):
        path = self.repo / "docs/evidence/lunar-functional/independent-review-overlap-successor.json"
        path.write_bytes(path.read_bytes() + b" ")
        with self.assertRaises(target.TargetRefused):
            self.load()

    def test_absent_anchor_is_refused(self):
        with self.assertRaises(target.TargetRefused):
            self.load(overlap_review=self.overlap().replace("#overlap", "#nothere"))

    def test_overlap_record_must_bind_pinned_qualification(self):
        with self.assertRaises(target.TargetRefused):
            self.load(overlap_qualification_sha256="0" * 64)

    def test_substituted_references_are_refused(self):
        pins = self.pins
        inc, gd, ov = pins["incident_review"], pins["guard_review"], pins["overlap_review"]
        main_digest = inc.split()[2]
        main_path = inc.split()[0]
        substitutions = {
            "overlap_review": [
                inc,  # incident record and anchor
                gd,  # guard reference reused for overlap
                f"{main_path} sha256 {main_digest} #overlap PASS",  # wrong record, overlap anchor, different digest
                ov.replace("#overlap", "#overlap_extra"),
            ],
            "guard_review": [gd.replace("#guard PASS", "#overlap PASS"), ov],
            "incident_review": [gd, ov],
        }
        for name, texts in substitutions.items():
            for text in texts:
                with self.subTest(name=name, text=text[:90]), self.assertRaises(target.TargetRefused):
                    self.load(**{name: text})

    def test_each_review_must_bind_its_own_pinned_artifact_digest(self):
        for name in ("incident_inventory_sha256", "guard_expectation_sha256", "overlap_qualification_sha256"):
            for bad in ("0" * 64, "a" * 63, "g" * 64, "A" * 64, self.pins[name][:-1] + ("0" if self.pins[name][-1] != "0" else "1")):
                with self.subTest(name=name, bad=bad), self.assertRaises(target.TargetRefused):
                    self.load(**{name: bad})
        other = self.pins["guard_expectation_sha256"]
        with self.assertRaises(target.TargetRefused):
            self.load(incident_inventory_sha256=other)

    def test_load_and_fixture_preparation_use_the_enforcing_loader(self):
        with self.assertRaises(target.TargetRefused):
            lunar_fixture.load(self.repo, review_raw=json.dumps(self.pins | {"overlap_review": "PENDING"}).encode(),
                               manifest={"fixture_index": "x"})
