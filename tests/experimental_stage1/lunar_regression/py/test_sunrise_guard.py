"""Stage 1 lunar regression: SUNRISE GUARD (offline, Python layer).

LAYER: calendar / application (Python). The guard is COMPUTED in prototypes/panchang/recurrence.py
(DATE_GUARD_SECONDS=300: a tithi boundary within 300 s of a Delhi sunrise makes the date uncertain, so it is never
selected) and RE-CHECKED on admission by dincharya/lunar_persistence.validate_bundle (a selected date needs a
whole-second margin 300 < m <= 172800). PostgreSQL only STORES the result (CHECK on beta.lunar_forecast, and the
guard_seconds=300 pin in beta.admit_synthetic_lunar); those storage checks are native SQL tests in
tests/experimental_stage1/lunar_regression/sql/20_sunrise_guard.sql. No artificial database test is written here
for the astronomy itself, because the sunrise value never exists inside PostgreSQL.

Run: cd <worktree> && PYTHONPATH=.:tests python -B -m unittest discover \
       -s tests/experimental_stage1/lunar_regression/py -t . -p 'test_*.py'
No PostgreSQL, Docker, network or astronomy kernel is used. A fake astronomy object supplies sunrise and tithi
boundaries; the real RecurrenceResearch.preview() runs on top of it.
"""
from datetime import date, datetime, time, timedelta
import importlib.util
from pathlib import Path
import re
import unittest
from unittest.mock import Mock, patch

from dincharya.lunar_persistence import canonical, digest, validate_bundle
from lunar_profile_fixture import ENGINE, SOURCE, artifact

ROOT = Path(__file__).resolve().parents[4]
ASTRONOMY = all(importlib.util.find_spec(name) is not None for name in ("numpy", "skyfield", "erfa"))
TODAY = date(2026, 12, 8)


def checked(bundle):
    raw = canonical(bundle).encode("ascii")
    return validate_bundle(raw, expected_digest=digest(raw), engine_root=ENGINE, source_manifest=SOURCE)


class AdmissionMarginTests(unittest.TestCase):
    """LABEL SG-PY-1x: validate_bundle enforces the sunrise margin the SQL CHECK later stores."""

    def bundle(self, margin, status="selected"):
        value = artifact(TODAY)
        row = value["forecasts"][0]
        row["status"], row["margin_seconds"] = status, margin
        if status != "selected":
            row["day"] = None
        return value

    def test_SG_PY_10_control_unmodified_bundle_is_accepted(self):
        self.assertEqual(checked(artifact(TODAY))["guard_seconds"], 300)

    def test_SG_PY_11_margin_equal_to_guard_is_rejected(self):
        with self.assertRaises(ValueError):
            checked(self.bundle(300))

    def test_SG_PY_12_margin_one_second_above_guard_is_accepted(self):
        self.assertEqual(checked(self.bundle(301))["forecasts"][0]["margin_seconds"], 301)

    def test_SG_PY_13_margin_upper_bound_inclusive_and_one_above_rejected(self):
        self.assertEqual(checked(self.bundle(172800))["forecasts"][0]["margin_seconds"], 172800)
        with self.assertRaises(ValueError):
            checked(self.bundle(172801))

    def test_SG_PY_14_non_integer_or_missing_margin_on_selected_date_is_rejected(self):
        for margin in (None, 500.0, "500", True):
            with self.subTest(margin=margin), self.assertRaises(ValueError):
                checked(self.bundle(margin))

    def test_SG_PY_15_withheld_disposition_cannot_carry_a_selected_date_or_margin(self):
        value = self.bundle(None, status="guarded")
        self.assertEqual(checked(value)["forecasts"][0]["day"], None)
        value["forecasts"][0]["margin_seconds"] = 900
        with self.assertRaises(ValueError):
            checked(value)
        value = self.bundle(None, status="guarded")
        value["forecasts"][0]["day"] = value["forecasts"][0]["anchor"]
        with self.assertRaises(ValueError):
            checked(value)

    def test_SG_PY_16_guard_seconds_pin_is_exactly_300_in_python_and_in_the_sql_admission_text(self):
        value = artifact(TODAY)
        value["guard_seconds"] = 299
        with self.assertRaises(ValueError):
            checked(value)
        sql = (ROOT / "database/personal/0012_generic_lunar.sql").read_text()
        self.assertRegex(sql, r"b->'guard_seconds' IS DISTINCT FROM '300'::jsonb")
        self.assertRegex(sql, r"margin_seconds' IS NOT NULL AND\s*\(jsonb_typeof")
        table = (ROOT / "database/personal/0012_generic_lunar.sql").read_text()
        self.assertIn("margin_seconds BETWEEN 301 AND 172800", re.sub(r"\s+", " ", table))


class FakeAstronomy:
    """Supplies one tithi interval [a, b) and a fixed 06:00 IST sunrise. No kernel, no network."""
    latitude, longitude, metadata = 28.6139, 77.2090, {"fake": "sunrise-guard-regression"}

    def __init__(self, begin, end):
        from prototypes.panchang.astronomy import DELHI, UTC, iso
        self.begin, self.end, self._sunrises = begin, end, {}
        self._delhi, self._utc, self._iso = DELHI, UTC, iso

    def _transitions(self, start, end):
        return [dict(ordinal=9, at=self._iso(self.begin)), dict(ordinal=10, at=self._iso(self.end))]

    @staticmethod
    def _complete_bounds(start, end):
        return None

    def sunrise(self, day, model="upper_limb_50"):
        return datetime.combine(day, time(6, 0), self._delhi).astimezone(self._utc)


@unittest.skipUnless(ASTRONOMY, "optional astronomy imports (numpy, skyfield, erfa)")
class PreviewGuardTests(unittest.TestCase):
    """LABEL SG-PY-2x: RecurrenceResearch.preview withholds a date whose tithi boundary is within the guard."""

    DAWN = datetime(2027, 4, 15, 6, 0)

    def row(self, before_dawn, after_dawn):
        """Real preview() over a fake tithi interval that starts before_dawn and ends after_dawn seconds."""
        from prototypes.panchang.astronomy import DELHI, UTC
        from prototypes.panchang.recurrence import LunarRule, RecurrenceResearch
        dawn = self.DAWN.replace(tzinfo=DELHI).astimezone(UTC)
        fake = FakeAstronomy(dawn - timedelta(seconds=before_dawn), dawn + timedelta(seconds=after_dawn))
        label = dict(month="chaitra", intercalation="ordinary", month_anchor="2027-04-08",
                     lunation_cycle=337, supported=True)
        with patch("prototypes.panchang.recurrence.LahiriHypothesis", Mock()), \
                patch.object(RecurrenceResearch, "_label", return_value=label):
            research = RecurrenceResearch(fake)
            result = research.preview(LunarRule("shukla", 9, "ordinary", month="chaitra"),
                                      date(2027, 4, 10), date(2027, 4, 20))
        self.assertEqual(len(result["occurrences"]), 1)
        self.assertFalse(result["usable_for_scheduling"])
        return result, result["occurrences"][0]

    def test_SG_PY_20_boundary_300_seconds_before_sunrise_withholds_the_date(self):
        result, row = self.row(before_dawn=300, after_dawn=20 * 3600)
        self.assertEqual((row["reason"], row["selected_date"]), ("boundary_uncertainty", None))
        self.assertEqual((row["status"], result["status"]), ("needs_review", "needs_review"))

    def test_SG_PY_21_boundary_301_seconds_before_sunrise_selects_the_sunrise_date(self):
        result, row = self.row(before_dawn=301, after_dawn=20 * 3600)
        self.assertEqual((row["reason"], row["selected_date"]), ("single_sunrise", "2027-04-15"))
        self.assertEqual(row["sunrise_dates"], ["2027-04-15"])

    def test_SG_PY_22_boundary_300_seconds_after_sunrise_withholds_the_date(self):
        _, row = self.row(before_dawn=20 * 3600, after_dawn=300)
        self.assertEqual((row["reason"], row["selected_date"]), ("boundary_uncertainty", None))

    def test_SG_PY_23_boundary_301_seconds_after_sunrise_selects_the_sunrise_date(self):
        _, row = self.row(before_dawn=20 * 3600, after_dawn=301)
        self.assertEqual((row["reason"], row["selected_date"]), ("single_sunrise", "2027-04-15"))

    def test_SG_PY_24_uncertain_boundary_never_substitutes_another_sunrise_date(self):
        for before, after in ((300, 20 * 3600), (20 * 3600, 300), (0, 20 * 3600)):
            with self.subTest(before=before, after=after):
                _, row = self.row(before, after)
                self.assertIsNone(row["selected_date"])
                self.assertNotEqual(row["reason"], "single_sunrise")

    def test_SG_PY_25_guard_constant_is_the_value_the_sql_layer_pins(self):
        from prototypes.panchang.recurrence import DATE_GUARD_SECONDS
        self.assertEqual(DATE_GUARD_SECONDS, 300)


if __name__ == "__main__":
    unittest.main()
