"""One unconfirmed message no longer stops the bot; missed reminders and messages from a gap are named once. Offline, invented data."""
import contextlib
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch
from uuid import UUID, uuid4

import httpx
import psycopg

from dincharya import daily_live, reliability as rl, telegram_ui as ui
from dincharya.authority_journal import InvalidTransition
from dincharya.daily_live import DailyTelegram, dispatch
from dincharya.daily_review import Review, Unconfirmed
from dincharya.journal_delivery import Claim, DeliveryEvidence, NotSent
from dincharya.journal_runtime import RuntimeCustody
from dincharya.segmented_journal import SegmentedJournal

TICKET = UUID("33333333-3333-4333-8333-333333333333")
NOW = datetime(2026, 12, 28, 4, 30, tzinfo=timezone.utc)              # 10:00 AM in India
SIX = datetime(2026, 12, 28, 0, 30, tzinfo=timezone.utc)              # 6:00 AM in India
REFUSED = httpx.HTTPStatusError("refused", request=Mock(), response=Mock(status_code=400))
BUSY = httpx.HTTPStatusError("busy", request=Mock(), response=Mock(status_code=502))


class Texts(unittest.TestCase):
    def test_one_held_reminder(self):
        self.assertEqual(rl.trouble_text([("held", "Yoga", SIX)], NOW), "This may not have arrived: Yoga, 6:00 AM\nI don’t send it again.")

    def test_everything_at_once(self):
        text = rl.trouble_text([("late", "Call Ravi", NOW + timedelta(minutes=30)), ("late", "Medicine", SIX), ("late", "Medicine", SIX),
                                ("reply", None, SIX), ("held", "Yoga", SIX), ("held", "Tabla", SIX - timedelta(days=1))], NOW)
        self.assertEqual(text, "These may not have arrived:\nTabla, 27 Dec, 6:00 AM\nYoga, 6:00 AM\nI don’t send them again.\n\n"
                               "My answer from 6:00 AM may not have arrived. Check /rules, or send your message again.\n\n"
                               "You missed these reminders. They were too late to send:\nMedicine, 6:00 AM\nCall Ravi, 10:30 AM (still to come)")

    def test_a_long_list_says_how_many_are_left_out(self):
        text = rl.trouble_text([("late", f"Event {n}", SIX + timedelta(minutes=n)) for n in range(50)], NOW)
        self.assertTrue(text.endswith("\nand 20 more"))
        self.assertEqual(text.count("Event"), 30)


class FakeReview:
    owner, bot, reliable, trouble_after = 101, 102, True, 0

    def __init__(self, rows=(), answer=None, gap=(), lost=0):
        self.rows, self.answer, self.gap, self.log = list(rows), answer, list(gap), []
        self.tg = SimpleNamespace(lost=lost, lost_at=time.monotonic())
        self.conn = Mock()
        self.conn.execute.side_effect = self.execute

    def execute(self, sql, args=()):
        name = sql.split("beta.")[1].split("(")[0]
        self.log.append((name, *args[2:]))
        rows, self.rows = (self.rows, []) if name == "take_trouble" else ([], self.rows)
        result = Mock()
        result.fetchall.return_value = [(TICKET, *row) for row in rows]
        result.fetchone.return_value = (TICKET,) if name == "off_answer" else (self.gap.pop(0),) if name == "looked" else (True,)
        return result

    def record(self, method, body):
        self.log.append((method, body["text"]))
        if self.answer:
            raise self.answer
        return {"ok": True}

    def emit(self, ticket, method, body):
        self.log.append((method, body["text"], ticket))


class Telling(unittest.TestCase):
    def test_it_is_recorded_before_it_is_sent_and_never_repeated_after_an_unknown_outcome(self):
        for answer in (None, httpx.ReadTimeout("invented"), BUSY):
            review = FakeReview([("held", "Yoga", SIX)], answer)
            rl.send_trouble(review, 1000)
            self.assertEqual([entry[0] for entry in review.log], ["take_trouble", "sendMessage"])
            rl.send_trouble(review, 2000)
            self.assertEqual([entry[0] for entry in review.log].count("sendMessage"), 1)

    def test_certainly_not_sent_is_taken_back(self):
        for answer in (httpx.ConnectError("invented"), RuntimeError("Transport stopped"), REFUSED):
            review = FakeReview([("held", "Yoga", SIX)], answer)
            rl.send_trouble(review, 1000)
            self.assertEqual(review.log[-1], ("untake_trouble", TICKET))
            self.assertGreaterEqual(review.trouble_after, 1060)

    def test_nothing_to_tell_and_a_broken_database_stay_silent(self):
        review = FakeReview()
        rl.send_trouble(review, 1000)
        self.assertEqual(review.log, [("take_trouble",)])
        review.conn.execute.side_effect = ValueError("invented")
        with patch("dincharya.daily_live.model_failure") as logged:
            rl.send_trouble(review, 2000)
        logged.assert_called_once()

    def test_it_waits_until_telegram_answers_again(self):
        review = FakeReview([("held", "Yoga", SIX)], lost=1)
        rl.send_trouble(review, time.monotonic())
        self.assertEqual(review.log, [])
        rl.send_trouble(review, time.monotonic() + rl.QUIET + 1)
        self.assertEqual(len(review.log), 2)


def update(stamp, press=False):
    who, chat = {"id": 101, "is_bot": False}, {"id": 101, "type": "private"}
    if press:
        return {"update_id": 9, "callback_query": {"id": "q", "from": who, "data": "rem/done", "message": {
            "message_id": 5, "date": stamp, "chat": chat, "from": {"id": 102, "is_bot": True}}}}
    return {"update_id": 9, "message": {"message_id": 5, "date": stamp, "chat": chat, "from": who, "text": "Schedule yoga"}}


class Gap(unittest.TestCase):
    def run_dispatch(self, item, gap):
        review = FakeReview(gap=[False])
        review.key, review.handle = "a" * 64, Mock()
        tg = SimpleNamespace(approval=SimpleNamespace(owner=101, bot=102, start=1000, profile="daily", commands=()), callback_id=None)
        dispatch(review, tg, item, NOW, Mock(), None, gap)
        return review

    def test_an_old_message_or_press_is_answered_and_not_acted_upon(self):
        old = int(NOW.timestamp()) - 300
        for item, text in ((update(old), rl.OFF_MESSAGE), (update(old, True), rl.OFF_PRESS)):
            review = self.run_dispatch(item, True)
            review.handle.assert_not_called()
            self.assertEqual(review.log, [("off_answer", 9), ("sendMessage", text, TICKET)])

    def test_a_message_from_before_the_approval_is_answered_too(self):
        self.assertEqual(self.run_dispatch(update(900), True).log[-1][1], rl.OFF_MESSAGE)

    def test_a_fresh_message_ends_the_gap_and_is_handled(self):
        review = self.run_dispatch(update(int(NOW.timestamp()) - 5), True)
        review.handle.assert_called_once()
        self.assertEqual(review.log, [("looked", True)])

    def test_without_a_gap_everything_is_as_before(self):
        old = int(NOW.timestamp()) - 300
        self.assertEqual(self.run_dispatch(update(old), False).log[-1][1], rl.LATE_MESSAGE)
        press = self.run_dispatch(update(old, True), False)
        press.handle.assert_called_once()

    def test_a_slow_clock_loses_no_message(self):
        """The laptop's clock falls behind and is set right again, so a message can carry a later time than the clock shows
        (31 December 2026: 11 of 26 messages and presses had no reply)."""
        for ahead in (1, 2, 30, rl.AHEAD):
            with self.subTest(ahead=ahead):
                review = self.run_dispatch(update(int(NOW.timestamp()) + ahead), False)
                review.handle.assert_called_once()
                self.assertEqual(review.handle.call_args.args[2].timestamp(), int(NOW.timestamp()) + ahead)     # Telegram's time counts
                self.assertEqual(review.log, [])
        review = self.run_dispatch(update(int(NOW.timestamp()) + rl.AHEAD + 1), False)
        review.handle.assert_not_called()
        self.assertEqual(review.log[-1][1], rl.CLOCK_MESSAGE)

    def test_every_message_of_the_owner_gets_an_answer_or_a_log_line(self):
        late = self.run_dispatch(update(int(NOW.timestamp()) - 61), False)
        late.handle.assert_not_called()
        self.assertEqual(late.log[-1][1], rl.LATE_MESSAGE)
        for item, reason in ((update(int(NOW.timestamp()) - 61), "late"), (update(int(NOW.timestamp()) + 500), "clock"),
                             ({"update_id": 9, "message": {}, "other": 1}, "shape")):
            with self.subTest(reason=reason), contextlib.redirect_stderr(io.StringIO()) as log:
                self.run_dispatch(item, False)
            self.assertEqual(log.getvalue(), f"update=not_read reason={reason}\n")

    def test_a_press_that_nothing_knows_is_answered_once(self):
        for answered in (False, True):
            review = FakeReview(gap=[False])
            review.key, review.notice = "a" * 64, Mock()
            tg = SimpleNamespace(approval=SimpleNamespace(owner=101, bot=102, start=1000, profile="daily", commands=()), callback_id=None)

            def handle(*_):
                tg.pressed = answered
                return "denied"
            review.handle = handle
            item = update(int(NOW.timestamp()), True)
            with contextlib.redirect_stderr(io.StringIO()) as log:
                dispatch(review, tg, item, NOW, Mock(), None, False)
            self.assertEqual(log.getvalue(), "update=not_read reason=denied\n")
            self.assertEqual(review.notice.call_args_list, [] if answered else [call(item["callback_query"], ui.EXPIRED)])

    def test_a_stranger_gets_no_answer(self):
        item = update(int(NOW.timestamp()) - 300)
        item["message"]["from"]["id"] = 7
        self.assertEqual(self.run_dispatch(item, True).log, [])

    def test_an_answer_that_was_certainly_not_sent_is_released_and_the_message_stays_in_the_queue(self):
        for cause, again in ((httpx.ConnectError("t"), True), (NotSent("Transport stopped"), True), (httpx.ReadTimeout("t"), False), (REFUSED, False)):
            review = FakeReview()
            unconfirmed = Unconfirmed("x")
            unconfirmed.__cause__ = cause
            review.emit = Mock(side_effect=unconfirmed)
            with self.assertRaises(rl.AskAgain if again else Unconfirmed):
                rl.was_off(review, 9, False)
            self.assertEqual(review.log, [("off_answer", 9)] + [("off_release", TICKET)] * again)

    def test_an_answer_the_database_refused_is_released_and_the_runtime_ends(self):
        review, refused = FakeReview(), NotSent("gate")
        refused.__cause__ = psycopg.OperationalError("t")
        review.emit = Mock(side_effect=refused)
        with self.assertRaises(NotSent):
            rl.was_off(review, 9, False)
        self.assertEqual(review.log, [("off_answer", 9), ("off_release", TICKET)])

    def test_the_second_one_of_a_gap_gets_no_answer(self):
        review = FakeReview()
        review.conn.execute.side_effect = lambda sql, args: Mock(fetchone=Mock(return_value=(None,)))
        rl.was_off(review, 9, False)
        self.assertEqual(review.log, [])


class Transport(unittest.TestCase):
    def telegram(self, *answers):
        tg = DailyTelegram.__new__(DailyTelegram)
        tg.approval, tg.gate, tg.stopped, tg.verified, tg.lost, tg.lost_at = SimpleNamespace(owner=101), Mock(), lambda: False, True, 0, 0
        tg._call = Mock(side_effect=answers)
        return tg

    def test_unknown_outcomes_in_a_row_are_counted(self):
        ok, body = {"result": {}}, dict(chat_id=101, text="x")
        tg = self.telegram(httpx.ReadTimeout("t"), BUSY, httpx.ReadTimeout("t"), REFUSED, ok)
        counts = []
        for _ in range(5):
            try:
                tg("sendMessage", body)
            except httpx.HTTPError:
                pass
            counts.append(tg.lost)
        self.assertEqual(counts, [1, 2, 3, 3, 0])

    def test_reminders_wait_after_three_and_then_go_on(self):
        self.assertTrue(rl.may_send(SimpleNamespace(lost=2, lost_at=100), 101))
        self.assertFalse(rl.may_send(SimpleNamespace(lost=3, lost_at=100), 101))
        self.assertTrue(rl.may_send(SimpleNamespace(lost=3, lost_at=100), 100 + rl.HOLD))

    def test_the_pause_survives_a_restart(self):
        for stored, waits in (((3, 15), True), ((3, rl.HOLD + 1), False), ((2, 1), False), ((0, None), False)):
            review = SimpleNamespace(owner=101, bot=102, reliable=True, tg=SimpleNamespace(lost=0, lost_at=0), conn=Mock())
            review.conn.execute.return_value.fetchone.return_value = stored
            rl.resume_pause(review, 5000)
            self.assertEqual(rl.may_send(review.tg, 5000), not waits)
            self.assertEqual(review.tg.lost, stored[0])
            self.assertEqual(5000 - review.tg.lost_at < rl.QUIET, waits)      # the message about trouble waits only in a pause

    def test_a_reply_that_the_database_refused_ends_the_runtime(self):
        failure = NotSent("gate")
        failure.__cause__ = psycopg.OperationalError("t")
        review = Reply.review(self, failure)
        with self.assertRaises(NotSent):
            review.emit(TICKET, "sendMessage", dict(chat_id=101, text="x"))

    def test_the_runtime_says_when_only_telegram_failed(self):
        for error, code in ((httpx.ConnectError("x"), 75), (httpx.ReadTimeout("x"), 75), (BUSY, 75), (REFUSED, "Daily release stopped: "),
                            (InvalidTransition("x"), "Daily release stopped: ")):
            with patch.object(daily_live, "run", side_effect=error), self.assertRaises(SystemExit) as stop:
                daily_live.main(["--authorized-root", "/invented", "--revision", "a", "--host", "h"])
            self.assertEqual(stop.exception.code if code == 75 else stop.exception.code[:len(code)], code)


class Reply(unittest.TestCase):
    def review(self, answer, settled=(False,)):
        review = Review.__new__(Review)
        review.owner, review.bot, review.record = 101, 102, Mock(side_effect=answer)
        review.conn = Mock()
        review.conn.execute.return_value.fetchone.return_value = settled
        return review

    def test_an_unconfirmed_reply_is_marked_and_named(self):
        review = self.review(httpx.ReadTimeout("t"))
        with self.assertRaises(Unconfirmed):
            review.emit(TICKET, "sendMessage", dict(chat_id=101, text="x"))
        self.assertEqual(review.conn.execute.call_args.args[1], (101, 102, TICKET, False, None))

    def test_a_database_that_cannot_mark_it_still_stops(self):
        review = self.review(httpx.ReadTimeout("t"))
        review.conn.execute.side_effect = OSError("invented")
        with self.assertRaises(OSError):
            review.emit(TICKET, "sendMessage", dict(chat_id=101, text="x"))

    def test_the_update_is_finished_and_a_reply_without_a_row_gets_one(self):
        review = FakeReview()
        rl.unconfirmed(review, 9, Unconfirmed("sendMessage"))
        self.assertEqual(review.log, [])
        rl.unconfirmed(review, 9, httpx.ReadTimeout("t"))
        self.assertEqual(review.log, [("ui_reply", 9), ("ui_finish", True, False, None)])


class Tip:
    def __init__(self, head): self.head = head
    def read(self): return self.head.copy()

    def advance(self, previous, current):
        if self.head != previous:
            return False
        self.head = current.copy()
        return True


class Journal(unittest.TestCase):
    def setUp(self):
        stack = self.enterContext(ExitStack())
        self.path = Path(stack.enter_context(TemporaryDirectory())) / "journal"
        self.journal = self.create(stack)

    def create(self, stack):
        with SegmentedJournal.create(self.path, b"x" * 32) as first:
            head = first.head
        journal = stack.enter_context(SegmentedJournal.open(self.path, b"x" * 32, trusted_head=head))
        journal.bind_tip_custodian(Tip(head))
        return journal

    def reminder(self, number=1, rule=None):
        rule = rule or str(uuid4())
        operation = str(uuid4())
        self.journal.begin("reminder", dict(rule_id=rule, occurrence_start="2026-12-28T00:30:00Z", offset_minutes=0,
                                            attempt_lease=str(uuid4()), attempt_number=number), {}, operation_id=operation)
        return rule, operation

    def close(self):
        record = self.journal.interrupted_reminder()
        self.journal.close_interrupted(record["operation_id"])

    def test_an_interrupted_reminder_is_closed_as_uncertain_and_can_never_be_sent_again(self):
        rule, operation = self.reminder()
        with self.assertRaises(InvalidTransition):
            self.journal.require_settled_operations()
        self.close()
        self.journal.require_settled_operations()
        self.assertEqual(self.journal.operation(operation)[1]["evidence"]["outcome"], "uncertain")
        with self.assertRaises(InvalidTransition):
            self.reminder(2, rule)
        self.reminder()
        self.close()
        self.assertIsNone(self.journal.interrupted_reminder())
        self.journal.verify_recovery_history()

    def test_any_other_open_entry_still_stops(self):
        self.assertIsNone(self.journal.interrupted_reminder())
        self.journal.begin("profile_withdrawal", dict(profile_sha256="1" * 64), dict(reason_sha256="2" * 64))
        with self.assertRaises(InvalidTransition):
            self.journal.interrupted_reminder()


def claimed(**changed):
    return Claim(**{**dict(epoch="", rule_id=str(uuid4()), occurrence_start="2026-12-28T00:30:00Z", offset_minutes=0, lease=str(uuid4()),
                           number=1), **changed})


class Row:
    """The worker connection: the reminder that is `sending`, or the one a former attempt with this lease belonged to."""
    def __init__(self, sending=None, former=None):
        self.sending, self.former, self.settled = sending, former, []

    def execute(self, sql, args=()):
        found = None
        if "interrupted_reminder" in sql:
            claim, active = (self.sending, True) if self.sending else (self.former if self.former and args[0] == self.former.lease else None, False)
            if claim:
                found = (UUID(claim.epoch), UUID(claim.rule_id), datetime.fromisoformat(claim.occurrence_start), claim.offset_minutes,
                         UUID(claim.lease), claim.number, active)
        elif "settle_interrupted(" in sql and "to_regprocedure" not in sql:
            self.settled.append(args)
            found = (True,)
        else:
            found = (True,)
        return Mock(fetchone=Mock(return_value=found))


class Interrupted(Journal):
    """Every crash point between claim and finish. The entry in the journal and the row in the database must be the same attempt."""
    test_an_interrupted_reminder_is_closed_as_uncertain_and_can_never_be_sent_again = test_any_other_open_entry_still_stops = None

    def claim(self, **changed):
        return claimed(epoch=self.journal.head["authority_epoch"], **changed)

    def begin(self, claim):
        operation = str(uuid4())
        self.journal.begin("reminder", claim.journal_object(), {}, operation_id=operation)
        return operation

    def settle(self, row):
        with patch("dincharya.journal_replacement.assert_replacement_stream"):
            rl.settle_interrupted(Mock(), row, self.journal)
        return row.settled

    def test_nothing_was_interrupted(self):
        self.assertEqual(self.settle(Row()), [(None, None)])

    def test_claimed_but_not_in_the_journal_was_never_sent(self):
        claim = self.claim()
        self.assertEqual(self.settle(Row(claim)), [(claim.lease, "unclaimed")])

    def test_an_open_entry_of_this_row_is_unknown(self):
        claim = self.claim()
        operation = self.begin(claim)
        self.assertEqual(self.settle(Row(claim)), [(claim.lease, "uncertain")])
        self.assertEqual(self.journal.operation(operation)[1]["evidence"]["outcome"], "uncertain")

    def test_an_open_entry_whose_row_is_already_held(self):
        claim = self.claim()
        self.begin(claim)
        self.assertEqual(self.settle(Row(former=claim)), [(None, None)])
        self.journal.require_settled_operations()

    def test_the_journal_knows_the_outcome_already(self):
        for outcome, verdict in (("sent", "uncertain"), ("uncertain", "uncertain"), ("rejected", "rejected")):
            claim = self.claim()
            self.journal.reminder_outcome(self.begin(claim), outcome, "1" * 64)
            self.assertEqual(self.settle(Row(claim)), [(claim.lease, verdict)])

    def test_a_mismatch_stops_before_anything_is_closed(self):
        claim = self.claim()
        self.begin(claim)
        sequence = self.journal.head["sequence"]
        same = dict(rule_id=claim.rule_id, lease=claim.lease)
        for row in (Row(), Row(self.claim()), Row(self.claim(**{**same, "rule_id": str(uuid4())})), Row(self.claim(**same, offset_minutes=5)),
                    Row(self.claim(**same, number=2)), Row(self.claim(**same, occurrence_start="2026-12-29T00:30:00Z")),
                    Row(claimed(**same, epoch=str(uuid4()))), Row(former=self.claim())):
            with self.assertRaises(InvalidTransition):
                self.settle(row)
            self.assertEqual((row.settled, self.journal.head["sequence"]), ([], sequence))

    def test_a_settled_entry_with_another_attempt_number_stops(self):
        claim = self.claim()
        self.journal.reminder_outcome(self.begin(claim), "rejected", "1" * 64)
        row = Row(self.claim(rule_id=claim.rule_id, lease=claim.lease, number=3))
        with self.assertRaises(InvalidTransition):
            self.settle(row)


class Sending(Journal):
    """What may be passed over, and what ends the runtime. The journal is real, the database and Telegram are stand-ins."""
    test_an_interrupted_reminder_is_closed_as_uncertain_and_can_never_be_sent_again = test_any_other_open_entry_still_stops = None

    def run_once(self, record, body=None, receipts=None):
        claim, finished = claimed(epoch=self.journal.head["authority_epoch"]), []
        store = Mock()
        store.claim.return_value, store.reserve_transport.return_value = claim, True
        store.body.side_effect = body or (lambda _: (101, "Yoga"))
        store.finish.side_effect = lambda c, operation, outcome, *_: finished.append(outcome)
        receipts = receipts or Mock(record=Mock(side_effect=lambda c, o, payload: DeliveryEvidence("sent", payload, "a" * 64)))
        receipts.authenticate = lambda c, o, evidence: isinstance(evidence, DeliveryEvidence)
        with patch("dincharya.journal_runtime.PostgresJournalDelivery", return_value=store):
            run = RuntimeCustody(self.journal, Mock(), Mock(), Mock(), receipts).worker(Mock(), record, 101, 102, hold=True)
        try:
            run()
        except Exception as error:
            finished.append(type(error))
        self.journal.require_settled_operations()
        return finished

    def good(self, method, body):
        return {"ok": True, "result": {"message_id": 5, "text": body["text"], "chat": {"id": 101, "type": "private"},
                                       "from": {"id": 102, "is_bot": True}}}

    def test_a_database_error_before_the_send_ends_the_runtime_and_the_reminder_is_not_lost(self):
        record = Mock()
        self.assertEqual(self.run_once(record, body=psycopg.OperationalError("t")), ["rejected", psycopg.OperationalError])
        record.assert_not_called()

    def test_an_error_of_the_gate_ends_the_runtime_and_the_reminder_is_not_lost(self):
        tg = DailyTelegram.__new__(DailyTelegram)
        tg.approval, tg.stopped, tg.verified, tg.lost, tg.lost_at = SimpleNamespace(owner=101, profile="daily"), lambda: False, True, 0, 0
        tg.gate, tg.client = Mock(side_effect=psycopg.OperationalError("t")), Mock()
        self.assertEqual(self.run_once(tg.reminder), ["rejected", psycopg.OperationalError])
        tg.client.post.assert_not_called()

    def test_stop_or_no_connection_before_the_send_is_tried_again(self):
        for error in (NotSent("Transport stopped"), httpx.ConnectError("t"), httpx.ConnectTimeout("t")):
            self.assertEqual(self.run_once(Mock(side_effect=error)), ["rejected"])

    def test_an_answer_of_telegram_that_does_not_confirm_is_held_and_passed_over(self):
        wrong = {"ok": True, "result": {"message_id": 5, "text": "other"}}
        for record in (Mock(side_effect=httpx.ReadTimeout("t")), Mock(side_effect=REFUSED), Mock(side_effect=ValueError("no ack")),
                       Mock(return_value=wrong), Mock(return_value={})):
            self.assertEqual(self.run_once(record), ["uncertain"])

    def test_a_receipt_that_cannot_be_stored_ends_the_runtime(self):
        self.assertEqual(self.run_once(self.good, receipts=Mock(record=Mock(side_effect=OSError("disk")))), ["uncertain", OSError])

    def test_sent(self):
        self.assertEqual(self.run_once(self.good), ["sent"])


class Worker(unittest.TestCase):
    def test_a_held_delivery_ends_the_runtime_only_without_the_new_schema(self):
        with patch("dincharya.journal_runtime.JournalDelivery") as delivery:
            delivery.return_value.run_once.return_value = "uncertain"
            delivery.return_value.failure = None
            custody = RuntimeCustody(Mock(), Mock(), Mock(), Mock(), Mock())
            custody.worker(Mock(), Mock(), 101, 102, hold=True)()
            with self.assertRaises(InvalidTransition):
                custody.worker(Mock(), Mock(), 101, 102)()


if __name__ == "__main__":
    unittest.main()
