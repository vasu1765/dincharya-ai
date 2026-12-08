"""Phase B: the civil preview discloses overlaps and fails closed. In-memory fakes only; not SQL verification."""
from datetime import datetime, timezone, timedelta
import unittest
from unittest.mock import Mock

from test_m2_context_safe import make_review, say, NOW

IST = timezone(timedelta(hours=5, minutes=30))
REQUEST = "Schedule dentist on 2026-12-10 at 5 PM"


def start(hour, minute=0):
    return datetime(2026, 12, 10, hour, minute, tzinfo=IST)


def previewed(rows=None, error=None):
    review = make_review()
    review.conn = Mock()
    if error is not None:
        review.conn.execute.side_effect = error
    else:
        review.conn.execute.return_value.fetchall.return_value = rows or []
    result = say(review, REQUEST)
    sent = [c.args[2] for c in review.emit.call_args_list]
    return review, result, sent[0] if sent else None


def buttons(body):
    return [b["text"] for row in body["reply_markup"]["inline_keyboard"] for b in row]


class ConflictDisclosureTests(unittest.TestCase):
    def test_overlap_is_named_and_not_confirmable_as_drafted(self):
        rows = [("Physio", start(17), start(17, 45), 45), ("Call", start(17), None, None)]
        review, result, body = previewed(rows)
        self.assertEqual(result, "preview")
        self.assertIn("Conflict: overlaps 'Physio' at 17:00 (45 min).", body["text"])
        self.assertIn("Conflict: overlaps 'Call' at 17:00 (duration unspecified).", body["text"])
        self.assertIn("cannot be confirmed as drafted", body["text"])
        self.assertIn("advisory", body["text"])
        self.assertIn("confirmation is final", body["text"])
        self.assertIn("Confirm", buttons(body))

    def test_no_overlap_has_no_conflict_line(self):
        rows = [("Lunch", start(12), start(13), 60)]
        _, _, body = previewed(rows)
        self.assertNotIn("Conflict", body["text"])
        self.assertEqual(buttons(body), ["Confirm", "Cancel"])

    def test_point_appointment_is_zero_length(self):
        # The proposed 17:00 request is a point (zero length): it clashes only at an existing start
        # or strictly inside an existing interval, never at an existing end.
        rows = [("Inside", start(16, 30), start(17, 30), 60), ("Ends", start(16), start(17), 60),
                ("PointSame", start(17), None, None), ("PointLater", start(17, 1), None, None)]
        _, _, body = previewed(rows)
        self.assertIn("'Inside'", body["text"])
        self.assertIn("'PointSame'", body["text"])
        self.assertNotIn("'Ends'", body["text"])
        self.assertNotIn("'PointLater'", body["text"])

    def test_adjacent_intervals_are_not_clashes(self):
        review = make_review()
        review.conn = Mock()
        review.conn.execute.return_value.fetchall.return_value = [
            ("Before", start(16), start(17), 60), ("After", start(18), start(19), 60)]
        day, clock = start(17).date(), start(17).time()
        self.assertEqual(review.overlaps(day, clock, 60), [])

    def test_other_day_and_midnight_rows_are_not_reported(self):
        other = datetime(2026, 12, 11, 17, 0, tzinfo=IST)
        late = datetime(2026, 12, 9, 23, 30, tzinfo=IST)
        rows = [("Tomorrow", other, other + timedelta(hours=1), 60),
                ("Late", late, late + timedelta(minutes=45), 45)]
        _, _, body = previewed(rows)
        self.assertNotIn("Conflict", body["text"])

    def test_more_than_three_conflicts_are_counted(self):
        rows = [(f"A{i}", start(17), start(18), 60) for i in range(5)]
        _, _, body = previewed(rows)
        self.assertEqual(body["text"].count("Conflict: overlaps"), 3)
        self.assertIn("and 2 more overlapping appointments", body["text"])
        rows = [(f"A{i}", start(17), start(18), 60) for i in range(4)]
        _, _, body = previewed(rows)
        self.assertIn("and 1 more overlapping appointment.", body["text"])

    def test_exactly_three_conflicts_have_no_more_line(self):
        rows = [(f"A{i}", start(17), start(18), 60) for i in range(3)]
        _, _, body = previewed(rows)
        self.assertNotIn("more overlapping", body["text"])

    def test_lookup_failure_fails_closed(self):
        review, result, body = previewed(error=RuntimeError("db down"))
        self.assertIsNone(body)
        review.emit.assert_not_called()
        self.assertIn("could not check availability", result)
        self.assertNotIn("Confirm", result)


if __name__ == "__main__":
    unittest.main()
