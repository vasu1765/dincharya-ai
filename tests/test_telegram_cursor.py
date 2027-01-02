"""The order of Telegram's queue (dincharya/telegram_cursor.py). The database's part runs in the L2 suite reliability, cases RL-IDLE-*."""
from contextlib import nullcontext
from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import httpx

from dincharya.daily_live import DailyTelegram
from dincharya.telegram_cursor import LIMIT, Queue, event_key


def message(number, item, sender=101):
    return dict(update_id=number, message=dict(chat=dict(id=101, type="private"), message_id=item, date=80, text="test",
                                               **{"from": {"id": sender, "is_bot": False}}))


def press(number, name, item=9):
    return dict(update_id=number, callback_query=dict(id=name, data="rem/done", message=message(number, item)["message"],
                                                      **{"from": {"id": 101, "is_bot": False}}))


class Ledger:
    """beta.poll_reserve and beta.poll_finish for numbers that the tests use."""

    def __init__(self):
        self.rows, self.transaction = {}, lambda: nullcontext()

    def execute(self, sql, args):
        if "finish" in sql:
            row = next(r for r in self.rows.values() if r[0] == args[2])
            row[1] = True
            return None
        _, _, floor, number, key = args
        row = self.rows.setdefault(key, [max([floor, number, *(r[0] + 1 for r in self.rows.values())]), False])
        return SimpleNamespace(fetchone=lambda: tuple(row))


class Cursor(TestCase):
    def setUp(self):
        self.gate, self.ledger = Mock(return_value=1), Ledger()
        self.queue = Queue(self.ledger, 101, 102, self.gate)
        self.telegram = Mock()

    def look(self, floor, *batch):
        self.telegram.poll.return_value = list(batch)
        return self.queue.poll(self.telegram, floor)

    def asked(self):
        return [call.args[0] for call in self.telegram.poll.call_args_list]

    def test_the_key_is_the_message_or_the_press_and_not_the_number(self):
        self.assertEqual(event_key(message(7, 51)), event_key(message(80, 51)))
        self.assertNotEqual(event_key(message(7, 51)), event_key(message(7, 52)))
        self.assertEqual(event_key(press(7, "a")), event_key(press(102, "a")))
        self.assertNotEqual(event_key(press(7, "a")), event_key(press(7, "b")))
        self.assertNotEqual(event_key(message(7, 51)), event_key(message(7, 51, sender=999)))
        for odd in ({"update_id": 7}, {"update_id": 7, "message": None}, {"update_id": 7, "callback_query": {"id": "a"}}):
            self.assertNotIn(event_key(odd), (event_key(message(7, 51)), event_key(press(7, "a"))))

    def test_rising_numbers_keep_their_number_and_only_a_finished_one_is_confirmed(self):
        self.assertEqual(self.look(120, message(120, 3), message(121, 4)), [message(120, 3)])
        self.queue.ack(120)
        self.gate.assert_called_once_with("ack", 121)
        self.assertEqual(self.look(121, message(121, 4)), [message(121, 4)])
        self.queue.ack(121)
        self.assertEqual([self.look(122), self.look(122)], [[], []])
        self.assertEqual(self.asked(), [0, 121, 122, 0])            # an empty queue never repeats the high number
        self.telegram.poll.assert_called_with(0, limit=LIMIT)

    def test_a_lower_number_gets_a_higher_request(self):
        self.look(120, message(120, 3))
        self.queue.ack(120)
        self.look(121)
        self.assertEqual(self.look(121, message(8, 4)), [message(121, 4)])
        self.queue.ack(121)
        self.look(122)
        self.assertEqual(self.asked()[-1], 9)

    def test_what_comes_again_is_only_confirmed(self):
        self.look(120, message(120, 3))
        self.queue.ack(120)
        self.queue = Queue(self.ledger, 101, 102, self.gate)        # a restart before the confirmation
        self.assertIsNone(self.look(121, message(120, 3)))
        self.look(121)
        self.assertEqual(self.asked()[-2:], [0, 121])

    def test_a_lower_number_behind_the_first_is_not_confirmed_away(self):
        self.look(120, message(120, 3), message(8, 4))
        self.queue.ack(120)
        self.look(121, message(120, 3), message(8, 4))
        self.assertEqual(self.asked(), [0, 0])

    def test_a_message_that_was_not_finished_comes_again_under_its_request(self):
        first = self.look(120, message(8, 3))
        self.gate.side_effect = RuntimeError("the release ended")
        with self.assertRaises(RuntimeError):
            self.queue.ack(first[0]["update_id"])
        self.assertEqual(self.queue.confirm, 0)

    def test_after_a_sleep_or_a_clock_step_nothing_is_confirmed(self):
        for step in (-120, 90, 8 * 86400):
            with self.subTest(step=step), patch("dincharya.telegram_cursor.time.time") as clock:
                clock.return_value = 900
                request = self.look(1, message(500, step))[0]["update_id"]
                clock.return_value += step
                self.queue.ack(request)
                self.look(request + 1)
                self.assertEqual(self.asked()[-1], 0)

    def test_a_malformed_batch_stops_before_anything_is_read(self):
        for raw in (None, False, -1, 0, 2**63, 1.5, "2"):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                self.look(8, message(11, 51), message(raw, 52))
        self.assertFalse(self.ledger.rows)

    def test_a_repeated_look_after_a_lost_connection_confirms_nothing(self):
        self.repeated_look(None)

    def test_it_confirms_nothing_while_the_app_is_served(self):
        served = []
        self.repeated_look(lambda: served.append(1))
        self.assertTrue(served)

    def repeated_look(self, meanwhile):
        telegram, offsets = Mock(approval=SimpleNamespace(profile="daily"), meanwhile=meanwhile, reading=None), []
        telegram.stopped.return_value = False
        telegram._beside = lambda *look: DailyTelegram._beside(telegram, *look)
        self.addCleanup(lambda: telegram.reading and telegram.reading.shutdown())

        def request(method, body):
            offsets.append(body["offset"])
            if len(offsets) % 2:
                raise httpx.ReadTimeout("interrupted")
            return dict(result=[])

        telegram._request.side_effect = request
        DailyTelegram._call(telegram, "getUpdates", dict(offset=4000, limit=LIMIT))
        DailyTelegram._call(telegram, "getUpdates", dict(offset=4000, limit=1))     # a bounded session as before
        self.assertEqual(offsets, [4000, 0, 4000, 4000])
