from datetime import datetime, timezone
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from dincharya.conflict_review_notice import send_next_review_notice


class ReviewNoticeTests(unittest.TestCase):
    def setUp(self):
        self.connection = Mock(autocommit=True, info=SimpleNamespace(transaction_status=0))
        self.transport = Mock()
        self.row = ("review", "ticket", "Morning walk", datetime(2027, 1, 1, 9, tzinfo=timezone.utc), 2)

    def test_reservation_precedes_positive_transport_and_exact_ack(self):
        events = []
        reservation = Mock()
        reservation.fetchone.return_value = self.row
        ack = Mock()
        ack.fetchone.return_value = (True,)

        def postgres(sql, parameters):
            events.append((sql, parameters))
            return reservation if "reserve_occurrence" in sql else ack

        def send(owner, label):
            events.append((owner, label))
            return {"message_id": 123}

        self.connection.execute.side_effect = postgres
        self.transport.send.side_effect = send
        self.assertTrue(send_next_review_notice(self.connection, self.transport, 9001, 9002))
        self.assertIn("reserve_occurrence_review_notice", events[0][0])
        self.assertEqual(events[0][1], (9001, 9002))
        self.assertEqual(events[1][0], 9001)
        self.assertIn("on hold. So is 1 more date.", events[1][1])
        self.assertIn("finish_occurrence_review_notice", events[2][0])
        self.assertEqual(events[2][1], (9001, 9002, "ticket", 123))

    def test_uncertain_send_does_not_ack_or_retry_without_fresh_ticket(self):
        self.connection.execute.return_value.fetchone.side_effect = [self.row, None]
        self.transport.send.side_effect = TimeoutError
        self.assertFalse(send_next_review_notice(self.connection, self.transport, 9001, 9002))
        self.assertFalse(send_next_review_notice(self.connection, self.transport, 9001, 9002))
        self.assertEqual(self.transport.send.call_count, 1)
        self.assertTrue(all("reserve_occurrence_review_notice" in call.args[0]
                            for call in self.connection.execute.call_args_list))

    def test_open_transaction_refused_before_reserve(self):
        self.connection.info.transaction_status = 2
        with self.assertRaises(ValueError):
            send_next_review_notice(self.connection, self.transport, 9001, 9002)
        self.connection.execute.assert_not_called()
        self.transport.send.assert_not_called()
