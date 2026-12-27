"""Lunar warning and continuation: messages, buttons and delivery outcomes. Offline, with fakes and invented data."""
from datetime import date, datetime, time, timezone
import unittest
from unittest.mock import Mock
from uuid import UUID

import httpx

from dincharya import lunar_continuity as lc

NOW = datetime(2027, 3, 1, 4, tzinfo=timezone.utc)
RULE = UUID("11111111-1111-4111-8111-111111111111")
TICKET = UUID("22222222-2222-4222-8222-222222222222")
ENDING = (TICKET, "ending", RULE, "Puja", time(6), "monthly", 11, None, False, date(2027, 3, 16), date(2028, 1, 1), False, 0, 0, None, None)


def notice(**changes):
    names = ("ticket", "kind", "rule", "title", "at_time", "frequency", "ordinal", "month", "paired", "end_day", "next_end", "continues",
             "added", "held", "first_added", "last_added")
    return tuple({**dict(zip(names, ENDING)), **changes}[name] for name in names)


class Fake:
    """A review whose database hands out `rows` in turn and whose transport answers with `answer`."""
    owner, bot, lunar_continuity, lunar_notice_after, can_start = 101, 102, True, 0, True

    def __init__(self, *rows, answer=None):
        self.rows, self.answer, self.sent, self.finished = list(rows), answer, [], []
        self.conn = Mock()
        self.conn.execute.side_effect = self.execute

    def execute(self, sql, args=()):
        result = Mock()
        if "reserve_lunar_notice" in sql:
            result.fetchone.return_value = self.rows.pop(0) if self.rows else None
        elif "start_lunar_notice" in sql:
            result.fetchone.return_value = (self.can_start,)
        elif "finish_lunar_notice" in sql:
            self.finished.append(args[2:])
            result.fetchone.return_value = (True,)
        return result

    def record(self, method, body):
        self.sent.append(body)
        if isinstance(self.answer, Exception):
            raise self.answer
        return {"ok": True, "result": {"message_id": 7, "text": body["text"], "chat": {"id": 101, "type": "private"},
                                       "from": {"id": 102, "is_bot": True}}}


class Messages(unittest.TestCase):
    def test_a_rule_that_needs_a_tap_offers_the_next_period(self):
        text, rows = lc.message(ENDING)
        self.assertEqual(text, "The checked dates of Puja end on 15 March 2027.\nEvery month on Shukla Ekadashi at 6:00 AM\n"
                               "After that it has no more dates or reminders. Later dates are ready: continue until 31 December 2027?")
        self.assertEqual(rows, [[("Continue until 31 Dec 2027", f"lunar/next/{RULE}")]])

    def test_nothing_published_yet(self):
        text, rows = lc.message(notice(next_end=None))
        self.assertIn("Later dates are not ready yet. Send the request again after 15 March 2027.", text)
        self.assertEqual(rows, [])
        text, rows = lc.message(notice(next_end=None, continues=True))
        self.assertIn("It continues by itself when later dates are added.", text)
        self.assertEqual(rows, [])

    def test_continued_says_what_was_added_and_how_to_cancel(self):
        done = notice(kind="continued", paired=True, end_day=date(2028, 1, 1), next_end=None, added=9, first_added=date(2027, 3, 18),
                      last_added=date(2027, 12, 9))
        text, rows = lc.message(done)
        self.assertEqual(text, "Puja now continues until 31 December 2027.\nEvery month on Ekadashi in both Pakshas at 6:00 AM\n"
                               "9 dates added, Thu, 18 Mar 2027 to Thu, 9 Dec 2027.")
        self.assertEqual(rows, [[("Cancel this schedule", f"lunar/cancel/{RULE}")]])
        self.assertIn("1 date added, Thu, 18 Mar 2027.\n2 dates are on hold because of an overlap. I ask about that separately.",
                      lc.message(notice(kind="continued", added=1, held=2, first_added=date(2027, 3, 18), last_added=date(2027, 3, 18)))[0])
        self.assertIn("No date falls in the added time.", lc.message(notice(kind="continued"))[0])

    def test_callback_data_fits(self):
        self.assertTrue(all(len(data) <= 64 for row in lc.message(ENDING)[1] for _, data in row))


class Delivery(unittest.TestCase):
    def test_one_message_is_reserved_sent_and_stored(self):
        review = Fake(ENDING)
        self.assertTrue(lc.send_notice(review, 100))
        self.assertFalse(lc.send_notice(review, 101))
        self.assertEqual((len(review.sent), review.finished), (1, [(TICKET, 7)]))

    def test_the_start_is_stored_before_the_message_goes_out(self):
        review = Fake(ENDING)
        review.can_start = False
        self.assertFalse(lc.send_notice(review, 100))
        self.assertEqual((review.sent, review.finished), ([], []))

    def test_nothing_reached_telegram(self):
        """STOP, no connection and a refusal give the reservation back, and the next attempt waits."""
        refused = httpx.HTTPStatusError("x", request=Mock(), response=Mock(status_code=429))
        for error in (RuntimeError("Transport stopped"), httpx.ConnectError("x"), httpx.ConnectTimeout("x"), refused):
            with self.subTest(error=error):
                review = Fake(ENDING, ENDING, answer=error)
                self.assertFalse(lc.send_notice(review, 100))
                self.assertEqual(review.finished, [(TICKET, None)])
                self.assertFalse(lc.send_notice(review, 200))
                self.assertEqual(len(review.sent), 1)
                review.answer = None
                self.assertTrue(lc.send_notice(review, 401))

    def test_an_unknown_outcome_keeps_the_reservation(self):
        broken = httpx.HTTPStatusError("x", request=Mock(), response=Mock(status_code=502))
        for error in (httpx.ReadTimeout("x"), httpx.RemoteProtocolError("x"), broken, ValueError("x")):
            with self.subTest(error=error):
                review = Fake(ENDING, answer=error)
                self.assertFalse(lc.send_notice(review, 100))
                self.assertEqual(review.finished, [])

    def test_a_database_error_never_stops_the_assistant(self):
        review = Fake()
        review.conn.execute.side_effect = ValueError("x")
        self.assertFalse(lc.send_notice(review, 100))
        self.assertFalse(lc.send_notice(review, 101))
        self.assertEqual(review.conn.execute.call_count, 1)

    def test_without_the_database_file_nothing_is_asked(self):
        review = Fake(ENDING)
        review.lunar_continuity = False
        self.assertFalse(lc.send_notice(review, 100))
        review.conn.execute.assert_not_called()


class Buttons(unittest.TestCase):
    def press(self, data, *, sender=101, active=()):
        review = Fake()
        review.reply = Mock(return_value="reply")
        review.rule_choice = Mock(return_value="cancel preview")
        review.active_rules = lambda: active
        review.draft_lunar_next = Mock(return_value="preview")
        query = {"id": "cb", "data": data, "from": {"id": sender, "is_bot": False}, "message": {
            "message_id": 77, "chat": {"type": "private", "id": 101}, "from": {"id": 102, "is_bot": True}}}
        return review, lc.callback(review, 9, query, NOW)

    def test_continue_and_cancel(self):
        review, result = self.press(f"lunar/next/{RULE}")
        review.draft_lunar_next.assert_called_once_with(9, RULE, NOW)
        self.assertEqual(result, "preview")
        review, result = self.press(f"lunar/cancel/{RULE}", active=[(RULE, 3, "Puja")])
        review.rule_choice.assert_called_once_with(9, "cancel", RULE, 3, NOW)
        review, result = self.press(f"lunar/cancel/{RULE}")
        self.assertEqual(review.reply.call_args.args[1], "That schedule is no longer active. See /rules.")

    def test_foreign_or_malformed(self):
        for data, sender in ((f"lunar/next/{RULE}", 5), ("lunar/next/x", 101), (f"lunar/other/{RULE}", 101), ("lunar/next", 101)):
            self.assertEqual(self.press(data, sender=sender)[1], "denied")


if __name__ == "__main__":
    unittest.main()
