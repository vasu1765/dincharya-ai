from datetime import datetime, timezone
import unittest
from unittest.mock import Mock

from dincharya.daily_live import LiveReview
from dincharya.lunar_natural import parse
from dincharya.personal_recorded import PersonalReview


class ObservanceBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,3,6,tzinfo=timezone.utc)
        self.review=object.__new__(LiveReview)
        self.review.daily=True
        self.review.owner=101
        self.review.bot=102
        self.review.context=None
        self.review.pending_intent=None
        self.review.pending_lunar_natural=None
        self.review.reply=Mock()
        self.review.conn=Mock()
        self.review.natural_lunar_preview=Mock()

    def test_named_rituals_never_draft_or_offer_a_model(self):
        for title in ("Mahadvadashi","Hari Vasara","Parana","अरुणोदय"):
            with self.subTest(title=title):
                text=f"Please book {title} tomorrow at 6 AM"
                message={"text":text}
                self.review.message({"update_id":4},message,self.now)
                self.assertIn("reviewed tradition",self.review.reply.call_args.args[1])
                self.assertIsNone(self.review.model_candidate({"message":message},self.now))
        self.review.conn.execute.assert_not_called()
        self.review.natural_lunar_preview.assert_not_called()

    def test_occurrence_terms_do_not_hide_an_unsupported_parana_request(self):
        with self.assertRaisesRegex(ValueError,"reviewed tradition"):
            parse("Schedule Parana every Ekadashi at 6 AM")
        ordinary=parse("Schedule yoga every Ekadashi at 6 AM")
        self.assertEqual((ordinary.title,ordinary.paksha,ordinary.tithi),("yoga","both",11))

    def test_recorded_gateway_applies_the_same_window_boundary(self):
        recorded=object.__new__(PersonalReview)
        recorded.reply=Mock()
        recorded.conn=Mock()
        recorded.message({"update_id":3},{"text":"Schedule Mahadvadashi tomorrow at 8 AM"},self.now)
        self.assertIn("reviewed tradition",recorded.reply.call_args.args[1])
        recorded.conn.execute.assert_not_called()
