"""Stage 1 lunar regression: FAIL-CLOSED WITHHOLDING (offline, Python layer).

LAYER: calendar / application (Python). The decision to withhold lives in dincharya/lunar_development.py
(DevelopmentLunar._selection/_verify/_fail) and dincharya/lunar_service.py (LunarService.handle). PostgreSQL never
sees a withheld request, so no database test is written for it (an artificial one would only exercise a mock).
The storage-side counterparts are native SQL: a withheld forecast (no selected day, no margin) is storable and a
selected one without a guarded margin is refused (sql/20_sunrise_guard.sql SG-08, SG-05), and a pair with an expired
member is refused with P2001 and writes nothing (sql/40_paired_atomicity.sql PA-16, PA-17).

Style: the existing mocked-adapter style of tests/test_lunar_development.py (ReviewTests.setUp). The assertions are
on the REAL LunarService.handle / DevelopmentLunar.handle outputs and on the absence of every storage call.
Run only when the optional astronomy imports exist (same guard as the existing tests); a skip is reported by unittest.
"""
from copy import deepcopy
import unittest

from prototypes.panchang.astronomy import Unsupported
import test_lunar_development as base

NO_STORAGE = "no storage call may happen on a withheld or unavailable calendar value"


@unittest.skipUnless(base.AVAILABLE, "optional pinned astronomy dependencies")
class FailClosedWithholdingTests(unittest.TestCase):
    def setUp(self):
        base.ReviewTests.setUp(self)

    def assert_nothing_stored_or_approved(self):
        self.assertEqual(self.owner.mock_calls, [], NO_STORAGE)
        self.assertEqual(self.calculator.mock_calls, [], NO_STORAGE)
        self.owner.decide.assert_not_called()
        self.owner.propose_series.assert_not_called()
        self.assertEqual(self.service.development.pending, {})

    def assert_withheld(self, result, reason=None):
        self.assertEqual(result["status"], "withheld")
        self.assertNotIn("review", result)
        self.assertNotIn(result["status"], ("rule_preview", "occurrence_preview", "approved"))
        if reason:
            self.assertIn(reason, result["reply"])

    def test_FC_01_positive_control_available_calendar_issues_a_preview(self):
        result = base.draft(self.service)
        self.assertEqual(result["status"], "rule_preview")
        self.assertIsInstance(result["review"], str)
        self.assertEqual(self.owner.mock_calls, [])

    def test_FC_02_unavailable_calendar_withholds_preview_and_nothing_can_be_approved(self):
        self.calendar.side_effect = Unsupported("calendar_unavailable")
        result = base.draft(self.service)
        self.assert_withheld(result, "calendar_unavailable")
        self.assert_nothing_stored_or_approved()
        forged = base.confirm(self.service, "A" * 24)
        self.assertEqual(forged["status"], "withheld")
        self.assertIn("preview_expired_or_unavailable", forged["reply"])
        self.assert_nothing_stored_or_approved()

    def test_FC_03_missing_sunrise_value_is_never_approved(self):
        # A calendar row with no selected date (sunrise value unavailable) cannot be previewed or approved.
        row = base.selection()
        row["selected_date"], row["sunrise_dates"] = None, []
        self.calendar.side_effect = lambda *args: deepcopy(row)
        result = base.draft(self.service)
        self.assertNotIn(result["status"], ("rule_preview", "occurrence_preview", "approved"))
        self.assertIn(result["status"], ("withheld", "unavailable"))
        self.assertNotIn("review", result)
        self.assert_nothing_stored_or_approved()

    def test_FC_04_unstable_sunrise_between_two_evaluations_is_withheld(self):
        rows = [base.selection(), base.selection()]
        rows[1]["sunrise_dates"] = ["2027-04-16"]
        self.calendar.side_effect = lambda *args: deepcopy(rows.pop(0) if rows else base.selection())
        result = base.draft(self.service)
        self.assert_withheld(result, "date_selection_changed")
        self.assert_nothing_stored_or_approved()

    def test_FC_05_calendar_lost_between_preview_and_approval_withholds_the_approval(self):
        preview = base.draft(self.service)
        self.assertEqual(preview["status"], "rule_preview")
        self.calendar.side_effect = Unsupported("calendar_unavailable")
        result = base.confirm(self.service, preview["review"])
        self.assert_withheld(result, "preview_stale")
        self.owner.decide.assert_not_called()
        self.owner.propose_series.assert_not_called()
        self.assertEqual(self.calculator.mock_calls, [])

    def test_FC_06_changed_sunrise_margin_between_preview_and_approval_withholds(self):
        preview = base.draft(self.service)
        changed = base.selection()
        changed["sunrise_dates"] = ["2027-04-14", "2027-04-15"]
        self.calendar.side_effect = lambda *args: deepcopy(changed)
        result = base.confirm(self.service, preview["review"])
        self.assert_withheld(result, "preview_stale")
        self.owner.decide.assert_not_called()

    def test_FC_07_selected_date_already_past_is_withheld(self):
        self.service.development.clock = lambda: self.now + 400 * 86400
        result = base.draft(self.service)
        self.assert_withheld(result, "appointment_is_in_the_past")
        self.assert_nothing_stored_or_approved()

    def test_FC_08_annual_rule_without_a_qualified_calendar_candidate_is_withheld(self):
        self.calendar.side_effect = Unsupported("sunrise_unavailable")
        result = base.call(self.service, {"operation": "draft_lunar", "text": base.ENGLISH + " annually"}, "fc8")
        self.assert_withheld(result, "sunrise_unavailable")
        self.owner.approve_annual_rule.assert_not_called()
        self.assert_nothing_stored_or_approved()

    def test_FC_09_disabled_service_never_reaches_storage_or_calendar(self):
        from unittest.mock import Mock
        from dincharya.lunar_service import LunarService
        blocked = Mock(side_effect=AssertionError("no storage access"))
        service = LunarService(blocked, blocked, blocked,
                               {"synthetic": True, "astronomy_enabled": False, "fixtures": {}},
                               "a" * 64, "b" * 64, "c" * 64)
        result = base.draft(service)
        self.assertEqual(result["status"], "disabled")
        self.assertNotIn("review", result)
        blocked.assert_not_called()

    def test_FC_10_withheld_request_stays_withheld_after_the_calendar_recovers(self):
        self.calendar.side_effect = Unsupported("calendar_unavailable")
        self.assert_withheld(base.draft(self.service, nonce="fc10a"), "calendar_unavailable")
        self.calendar.side_effect = lambda *args: base.selection()
        # No handle was ever issued, so a new, explicit request is needed; nothing is approved retroactively.
        self.assertEqual(base.confirm(self.service, "B" * 24)["status"], "withheld")
        self.assert_nothing_stored_or_approved()


if __name__ == "__main__":
    unittest.main()
