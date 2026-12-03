from datetime import date,timedelta
from unittest import TestCase

from prototypes.panchang.ekadashi_policy import Dawn,evaluate
from prototypes.panchang.astronomy import Unsupported


FIRST=date(2025,5,7)


def days(sunrise, arunodaya):
    return [Dawn(FIRST+timedelta(days=offset),s,a) for offset,(s,a) in enumerate(zip(sunrise,arunodaya))]


class EkadashiPolicies(TestCase):
    def test_clear_ordinary_for_both_traditions(self):
        observations=days([10,11,12,13,14],[10,11,12,13,14])
        for tradition in ("smarta","iskcon"):
            self.assertEqual(evaluate(observations,11,tradition).day,FIRST+timedelta(days=1))

    def test_dashami_contamination_preserves_distinct_traditions(self):
        observations=days([25,26,27,28,29],[25,25,27,28,29])
        self.assertEqual(evaluate(observations,26,"smarta").day,FIRST+timedelta(days=1))
        self.assertEqual(evaluate(observations,26,"iskcon").day,FIRST+timedelta(days=2))

    def test_repeated_dvadasi_and_missing_dvadasi_are_withheld(self):
        for sunrise in ([10,11,12,12,13],[10,11,13,14,15]):
            with self.subTest(sunrise=sunrise):
                result=evaluate(days(sunrise,sunrise),11,"iskcon")
                self.assertIsNone(result.day)
                self.assertEqual(result.reason,"dvadasi_exception_requires_review")

    def test_repeated_skipped_and_uncertain_are_not_ordinary_fasts(self):
        cases=(([10,11,11,12,13],"repeated_ekadashi_requires_tradition_review"),
               ([10,12,13,14,15],"skipped_or_outside_window"),
               ([10,None,12,13,14],"sunrise_or_arunodaya_boundary_withheld"))
        for sunrise,reason in cases:
            with self.subTest(reason=reason):
                result=evaluate(days(sunrise,sunrise),11,"iskcon")
                self.assertIsNone(result.day)
                self.assertEqual(result.reason,reason)

    def test_unknown_tradition_and_incomplete_inputs_fail(self):
        observations=days([10,11,12,13,14],[10,11,12,13,14])
        with self.assertRaises(Unsupported):
            evaluate(observations,11,"inferred")
        with self.assertRaises(Unsupported):
            evaluate(observations[1:],11,"smarta")
