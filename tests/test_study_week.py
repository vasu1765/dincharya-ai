"""A15. Only invented titles and local clocks. No scheduler or provider."""
from datetime import date, datetime
from unittest import TestCase

from dincharya.adhyayan.intent import parse_learning
from dincharya.adhyayan.plan import preview_week
from dincharya.feedback_intent import IST
from dincharya.lunar_intent import Clarify

MONDAY = datetime(2027, 6, 7, 18, 55, tzinfo=IST)


def compare(*segments, now=MONDAY):
    request = parse_learning("/plan preview Algebra | " + " | ".join(segments), now.date())
    assert request.action == "plan_preview"
    return preview_week(request.fields["goal"], request.fields["slots"], now)


class StudyWeek(TestCase):
    def test_days_are_sorted_and_budget_includes_every_meeting(self):
        week = compare("Sat 10am 60 min", "Mon Wed 7pm 45 min")
        self.assertEqual(week.minutes, 150)
        self.assertEqual([s.clock for s in week.sessions], ["19:00", "19:00", "10:00"])
        self.assertEqual(week.sessions[0].day, date(2027, 6, 7))
        self.assertEqual(week.sessions[-1].day, date(2027, 6, 12))

    def test_one_clock_has_passed_another_is_still_ahead(self):
        week = compare("Mon 10am 45 min", "Mon 7pm 30 min")
        self.assertEqual([(s.day.day, s.clock) for s in week.sessions], [(7, "19:00"), (14, "10:00")])
        self.assertEqual(week.minutes, 75)

    def test_equal_current_minute_rolls_to_the_following_week_only_once(self):
        week = compare("daily 18:55 5 min", "Mon 8pm 20 min")
        self.assertEqual(len(week.sessions), 8)
        self.assertEqual(week.minutes, 55)
        self.assertEqual(week.sessions[-1].day, date(2027, 6, 14))
        self.assertEqual(week.sessions[0].clock, "20:00")

    def test_collision_across_sunday_midnight_and_duplicate_meridiem(self):
        for pair in [("Sun 11:45pm 45 min", "Mon 00:10 20 min"),
                     ("weekdays 18:00 60 min", "Tue 6pm 5 min"),
                     ("Wed 9am 45 min", "Wed 9:44am 10 min")]:
            with self.subTest(pair=pair), self.assertRaisesRegex(Clarify, "overlap"):
                compare(*pair)
        self.assertEqual(compare("Sun 11pm 60 min", "Mon 00:00 10 min").minutes, 70)

    def test_skip_one_week_preserves_both_times_and_never_regenerates_skip(self):
        week = compare("Mon 7pm 30 min", "Sat 10am 50 min")
        skipped = week.occurrences(date(2027, 6, 7), date(2027, 6, 27),
                                   excluded={date(2027, 6, 14), date(2027, 6, 19)})
        self.assertEqual([s.day.day for s in skipped], [7, 12, 21, 26])
        self.assertEqual([s.clock for s in skipped], ["19:00", "10:00"] * 2)

    def test_malformed_partial_or_mixed_limits_never_preview_a_subset(self):
        for part in ("Sat", "Sat 10am", "Sat 10am 15 min for 4 sessions", "", "Sat 10am 600 min"):
            with self.subTest(part=part), self.assertRaises(Clarify):
                compare("Mon 7pm 30 min", part)
