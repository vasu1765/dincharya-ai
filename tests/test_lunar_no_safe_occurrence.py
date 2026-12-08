"""Fail-closed: a lunar recurring rule with no eligible occurrence is never approvable."""
import unittest

from dincharya.recurring import Recurring
from prototypes.panchang.astronomy import Unsupported
from test_lunar_development import AVAILABLE, ENGLISH, call, confirm
import test_lunar_development

TEXT = ENGLISH + " every year"


@unittest.skipUnless(AVAILABLE, "optional pinned astronomy dependencies")
class NoSafeOccurrenceTests(unittest.TestCase):
    def setUp(self):
        test_lunar_development.ReviewTests.setUp(self)
        self.service.development.recurring = Recurring(self.service.development)

    def draft(self):
        return call(self.service, {"operation": "draft_recurring", "text": TEXT}, "r1")

    def assert_withheld(self, result):
        self.assertNotEqual(result["status"], "rule_preview")
        self.assertNotIn("review", result)
        self.assertIn("No safe occurrence in the rolling window.", result["reply"])
        self.assertEqual(self.service.development.pending, {})

    def test_unsupported_year_is_withheld_without_review_handle(self):
        self.calendar.side_effect = Unsupported("no_qualified_candidate")
        result = self.draft()
        self.assert_withheld(result)
        self.assertIn("no_qualified_candidate", result["reply"])
        self.assertEqual(confirm(self.service, "anything")["status"], "withheld")
        self.owner.approve_recurring.assert_not_called()
        self.assertEqual(self.owner.mock_calls, [])

    def test_year_beyond_rolling_window_is_withheld(self):
        self.calendar.side_effect = None
        result = call(self.service, {"operation": "draft_recurring",
                                     "text": TEXT.replace("2027", "2028")}, "r2")
        self.assert_withheld(result)
        self.calendar.assert_not_called()
        self.assertEqual(self.owner.mock_calls, [])

    def test_positive_control_still_issues_rule_preview(self):
        result = self.draft()
        self.assertEqual(result["status"], "rule_preview")
        self.assertIsInstance(result["review"], str)
        self.assertIn("2027-04-15 at 18:00", result["reply"])
        self.assertEqual(self.owner.mock_calls, [])


@unittest.skipUnless(AVAILABLE, "optional pinned astronomy dependencies")
class AnnualNoSafeOccurrenceTests(unittest.TestCase):
    def setUp(self):
        test_lunar_development.ReviewTests.setUp(self)
        self.owner.approve_annual_rule.return_value = {"status": "approved"}

    def test_annual_rule_without_eligible_occurrence_is_withheld(self):
        self.calendar.side_effect = Unsupported("no_qualified_candidate")
        result = call(self.service, {"operation": "draft_lunar", "text": ENGLISH + " annually"}, "a1")
        self.assertNotEqual(result["status"], "rule_preview")
        self.assertEqual(result["status"], "withheld")
        self.assertNotIn("review", result)
        self.assertIn("no_qualified_candidate", result["reply"])
        self.assertEqual(self.service.development.pending, {})
        self.assertEqual(confirm(self.service, "anything")["status"], "withheld")
        self.owner.approve_annual_rule.assert_not_called()
        self.assertEqual(self.owner.mock_calls, [])

    def test_annual_positive_control_still_issues_rule_preview(self):
        result = call(self.service, {"operation": "draft_lunar", "text": ENGLISH + " annually"}, "a2")
        self.assertEqual(result["status"], "rule_preview")
        self.assertIsInstance(result["review"], str)
        self.assertEqual(self.owner.mock_calls, [])
        self.assertEqual(confirm(self.service, result["review"])["status"], "annual_rule_approved")
        self.owner.approve_annual_rule.assert_called_once()


if __name__ == "__main__":
    unittest.main()
