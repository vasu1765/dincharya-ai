"""Wire positions acknowledge a queue head. They never select a historical action."""
from contextlib import nullcontext
from unittest import TestCase
from unittest.mock import Mock, patch

from dincharya.telegram_cursor import Queue, event_key


def message(number, item, text="test"):
    return dict(update_id=number, message=dict(chat=dict(id=101), message_id=item, text=text))


class Cursor(TestCase):
    def setUp(self):
        self.gateway = Mock()
        self.gateway.transaction.return_value = nullcontext()
        self.api, self.guard = Mock(), Mock(return_value=9003)
        self.cursor = Queue(self.gateway, 101, 102, self.guard)

    def test_two_messages_can_have_one_transport_number(self):
        old, new = message(7, 51), message(7, 52)
        self.assertNotEqual(event_key(old), event_key(new))
        self.assertEqual(event_key(old), event_key(message(80, 51)))
        self.api.poll.return_value = [old, new]
        self.gateway.execute.return_value.fetchone.side_effect = [(9000, True, False), (9001, False, True)]
        self.assertEqual(self.cursor.poll(self.api, 9001), [message(9001, 52)])
        self.api.poll.assert_called_once_with(0, limit=100)
        self.assertTrue(self.cursor.reset)
        self.assertEqual(self.cursor.confirm, 0)
        self.cursor.ack(9001)
        self.guard.assert_called_once_with("ack", 9002)
        self.assertEqual(self.cursor.confirm, 8)

    def test_empty_polls_and_restarts_cannot_resend_a_high_cursor(self):
        self.gateway.execute.return_value.fetchone.return_value = (120, False, False)
        self.api.poll.side_effect = [[message(120, 3)], [], []]
        self.cursor.poll(self.api, 120)
        self.cursor.ack(120)
        self.cursor.poll(self.api, 121)
        self.cursor.poll(self.api, 121)
        self.assertEqual([x.args[0] for x in self.api.poll.call_args_list], [0, 121, 0])

    def test_stalled_between_reply_and_next_poll(self):
        for elapsed in (-120, 8 * 86400):
            with self.subTest(elapsed=elapsed), patch("dincharya.telegram_cursor.time.time") as clock:
                clock.return_value = 900
                self.gateway.execute.return_value.fetchone.return_value = (151, False, False)
                self.api.poll.side_effect = [[message(151, 6)], []]
                self.cursor.poll(self.api, 151)
                clock.return_value += elapsed
                self.cursor.ack(151)
                self.cursor.poll(self.api, 152)
                self.assertEqual(self.api.poll.call_args.args[0], 0)

    def test_gap_button_and_replay_identity(self):
        def query(serial, press):
            return dict(update_id=serial, callback_query=dict(id=press, message={"message_id": 9}))
        self.assertEqual(event_key(query(7, "a")), event_key(query(102, "a")))
        self.assertNotEqual(event_key(query(7, "a")), event_key(query(7, "b")))
        self.assertNotEqual(event_key(message(7, 9)), event_key(query(7, "a")))

    def test_no_confirmation_on_lost_gate_or_rollback(self):
        self.api.poll.return_value = [message(8, 1)]
        self.gateway.execute.return_value.fetchone.return_value = (120, False, False)
        self.cursor.poll(self.api, 120)
        self.guard.return_value = -1
        with self.assertRaises(RuntimeError):
            self.cursor.ack(120)
        self.assertEqual(self.cursor.confirm, 0)

    def test_reject_bad_tail_before_dispatch_or_acknowledgement(self):
        for raw in (None, False, -1, 0, 2**63, 1.5, "2"):
            with self.subTest(raw=raw):
                self.api.poll.return_value = [message(11, 51), message(raw, 52)]
                with self.assertRaises(ValueError):
                    self.cursor.poll(self.api, 8)
        self.gateway.execute.assert_not_called()
        self.guard.assert_not_called()
