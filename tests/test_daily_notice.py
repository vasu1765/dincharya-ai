"""The morning message, Later and Done: texts, buttons and delivery outcomes. Offline, with fakes and invented data."""
from datetime import date, datetime, timedelta, timezone
import unittest
from unittest.mock import Mock, patch
from uuid import UUID

import httpx

from dincharya import daily_notice as dn
from dincharya.daily_live import LiveReview
from dincharya.lunar_intent import Clarify
from dincharya.preference_review import change_value, settings_callback, settings_message
from dincharya.preferences import InvalidPreference, PreferenceSnapshot

TICKET = UUID("22222222-2222-4222-8222-222222222222")
STARTS = datetime(2026, 12, 27, 13, 30, tzinfo=timezone.utc)
AGAIN = datetime(2026, 12, 27, 13, 40, tzinfo=timezone.utc)
NOW = datetime(2026, 12, 27, 1, 30, tzinfo=timezone.utc)          # 7:00 AM in India
TEXT = "Yoga · 27 Dec 2026, 07:00 PM IST"
LATER = (TICKET, "later", None, "Yoga", STARTS, 41)
MORNING = (UUID("44444444-4444-4444-8444-444444444444"), "morning", date(2026, 12, 27), None, None, None)
OTHER = (UUID("33333333-3333-4333-8333-333333333333"), *LATER[1:])
SKY = {"text": "Sun, 27 Dec 2026 · New Delhi (IST)\nSunrise: 7:12 AM · Sunset: 5:32 PM\nTithi at sunrise: Krishna Chaturthi\nPausha"}


def at(moment):
    return patch.object(dn, "_now", return_value=moment.astimezone(dn.IST), create=True)


class Fake:
    """A review whose database hands out `rows` in turn and whose transport answers with `answer`."""
    owner, bot, daily_notices, daily_notice_after, can_start, study, arogya = 101, 102, True, 0, True, None, None
    daily_notice_retry, daily_notice_text = {}, None

    def __init__(self, *rows, answer=None, press=None, agenda=()):
        self.rows, self.answer, self.pressed, self.agenda = list(rows), answer, press, list(agenda)
        self.log, self.lookup, self.conn = [], Mock(return_value=SKY), Mock()
        self.conn.execute.side_effect = self.execute

    def execute(self, sql, args=()):
        result = Mock()
        if "reserve_daily_notice" in sql:
            row = next((row for row in self.rows if row[0] not in (args[2] if args[2:] else ())), None)      # as the database: it stays due until it starts
            result.fetchone.return_value = row
            self.reserved = row and row[0]
        elif "start_daily_notice" in sql:
            self.log.append("start")
            result.fetchone.return_value = (self.can_start,)
            if self.can_start:
                self.started = next(row for row in self.rows if row[0] == args[2])
                self.rows.remove(self.started)
        elif "finish_daily_notice" in sql:
            self.log.append(("finish", args[3]))
            if args[3] is None:
                self.rows.append(self.started)
            result.fetchone.return_value = (True,)
        elif "press_reminder" in sql:
            self.log.append(("press", *args[2:]))
            result.fetchone.return_value = self.pressed
        elif "ui_agenda_v2" in sql:
            result.fetchall.return_value = self.agenda
        elif "unconfirmed" in sql:
            result.fetchone.return_value = (2,)
        else:
            raise AssertionError(sql)
        return result

    def record(self, method, body):
        self.log.append((method, body))
        if isinstance(self.answer, Exception):
            raise self.answer
        return {"ok": True, "result": {"message_id": 7, "text": body["text"], "chat": {"id": 101, "type": "private"},
                                       "from": {"id": 102, "is_bot": True}}}

    def notice(self, query, text):
        self.log.append(("notice", text))

    def sent(self):
        return [entry[1] for entry in self.log if entry[0] == "sendMessage"]

    def finished(self):
        return [entry[1] for entry in self.log if entry[0] == "finish"]


class Delivery(unittest.TestCase):
    def test_the_start_is_stored_before_the_message_goes_out(self):
        review = Fake(LATER)
        self.assertTrue(dn.send_due(review, 100))
        self.assertEqual(review.log, ["start", ("sendMessage", {"chat_id": 101, "text": TEXT, "reply_markup": dn.BUTTONS}), ("finish", 7)])
        self.assertFalse(dn.send_due(review, 100 + dn.EVERY))
        refused = Fake(LATER)
        refused.can_start = False
        self.assertFalse(dn.send_due(refused, 100))
        self.assertEqual(refused.log, ["start"])

    def test_nothing_reached_telegram(self):
        """STOP, no connection and a refusal give the message back, and the next attempt waits."""
        refused = httpx.HTTPStatusError("x", request=Mock(), response=Mock(status_code=429))
        for error in (RuntimeError("Transport stopped"), httpx.ConnectError("x"), httpx.ConnectTimeout("x"), refused):
            with self.subTest(error=error):
                review = Fake(LATER, answer=error)
                self.assertFalse(dn.send_due(review, 100))
                self.assertEqual(review.finished(), [None])
                self.assertFalse(dn.send_due(review, 100 + dn.RETRY - 1))
                self.assertEqual(len(review.sent()), 1)
                review.answer = None
                self.assertTrue(dn.send_due(review, 100 + dn.RETRY + dn.EVERY))

    def test_a_refused_message_holds_up_no_other(self):
        """A refused morning message or Later waits a minute; another one goes at the next look."""
        for first, second in ((MORNING, LATER), (LATER, OTHER)):
            review = Fake(first, answer=httpx.ConnectError("x"))
            with at(NOW):
                for look in (100, 105):                     # a morning message is prepared at the first look
                    dn.send_due(review, look)
                self.assertEqual(review.finished(), [None])
                review.answer = None
                review.rows.insert(0, second)
                self.assertTrue(dn.send_due(review, 110))
                self.assertEqual(review.sent()[-1]["text"], TEXT)
                self.assertFalse(dn.send_due(review, 115))
                self.assertEqual([dn.send_due(review, look) for look in (165, 170)], [first is LATER, first is MORNING])     # prepared again
            self.assertEqual(review.rows, [])

    def test_an_unknown_outcome_is_never_given_back(self):
        broken = httpx.HTTPStatusError("x", request=Mock(), response=Mock(status_code=502))
        for error in (httpx.ReadTimeout("x"), httpx.RemoteProtocolError("x"), broken, ValueError("x")):
            with self.subTest(error=error):
                review = Fake(LATER, answer=error)
                self.assertFalse(dn.send_due(review, 100))
                self.assertEqual((len(review.sent()), review.finished()), (1, []))

    def test_an_error_never_leaves_this_module(self):
        review = Fake()
        review.conn.execute.side_effect = ValueError("x")
        self.assertFalse(dn.send_due(review, 100))
        self.assertFalse(dn.send_due(review, 101))
        self.assertEqual(review.conn.execute.call_count, 1)

    def test_without_the_database_file_nothing_is_asked(self):
        review = Fake(LATER)
        review.daily_notices = False
        self.assertFalse(dn.send_due(review, 100))
        self.assertEqual(dn.status_note(review), "")
        review.conn.execute.assert_not_called()

    def test_status_names_what_was_not_confirmed(self):
        self.assertEqual(dn.status_note(Fake()), "\nMorning messages and later reminders that may not have arrived (last 7 days): 2")

    def test_a_cancelled_schedule_edits_the_old_message_and_sends_nothing(self):
        for answer in (None, httpx.ReadTimeout("x")):
            review = Fake((TICKET, "cancelled", None, "Yoga", STARTS, 41), answer=answer)
            self.assertFalse(dn.send_due(review, 100))
            self.assertEqual(review.log, [("editMessageText", {"chat_id": 101, "message_id": 41, "reply_markup": {"inline_keyboard": []},
                                                               "text": TEXT + "\nThis schedule was cancelled or changed. No later reminder."})])


class Morning(unittest.TestCase):
    WALK = ("Walk", datetime(2026, 12, 27, 1, 45, tzinfo=timezone.utc), datetime(2026, 12, 27, 1, 45, tzinfo=timezone.utc), None)

    def test_full(self):
        review = Fake(agenda=[self.WALK])
        review.study = Mock()
        review.study.agenda_note.return_value = "\n\nStudy\nMaths: next topic Matrices\nRevision due: 2 · /review"
        self.assertEqual(dn.morning_text(review, NOW),
                         "Today, Sun, 27 Dec 2026 (IST)\n7:15 AM · Walk\n\nStudy\nMaths: next topic Matrices\nRevision due: 2 · /review\n\n"
                         "Sunrise: 7:12 AM · Sunset: 5:32 PM\nTithi at sunrise: Krishna Chaturthi")
        review.lookup.assert_called_once_with("2026-12-27 Delhi", False, seconds=10)

    def test_empty_and_without_learning(self):
        self.assertEqual(dn.morning_text(Fake(), NOW), "Today, Sun, 27 Dec 2026 (IST)\nNo appointments.\n\n"
                         "Sunrise: 7:12 AM · Sunset: 5:32 PM\nTithi at sunrise: Krishna Chaturthi")

    def test_the_calendar_fails(self):
        for lookup in (Mock(side_effect=TimeoutError("x")), Mock(return_value={"text": "I can’t name the Tithi for that request."})):
            review = Fake()
            review.lookup = lookup
            self.assertEqual(dn.morning_text(review, NOW), "Today, Sun, 27 Dec 2026 (IST)\nNo appointments.\n\n" + dn.NO_CALENDAR)

    def test_it_is_prepared_in_one_pass_and_sent_in_the_next(self):
        """Between the two, the loop delivers ordinary reminders. The database is asked again before the message goes out."""
        review = Fake(MORNING)
        review.lookup.side_effect = lambda *_, **__: review.log.append("lookup") or SKY
        with at(NOW):
            self.assertFalse(dn.send_due(review, 100))
            self.assertEqual(review.log, ["lookup"])
            waiting, review.rows = review.rows, []          # an ordinary reminder is due now
            self.assertFalse(dn.send_due(review, 100))
            review.rows, review.daily_notice_after = waiting, 0
            self.assertTrue(dn.send_due(review, 100))
        self.assertEqual([x if isinstance(x, str) else x[0] for x in review.log], ["lookup", "start", "sendMessage", "finish"])
        self.assertEqual(set(review.sent()[0]), {"chat_id", "text"})

    def test_an_old_text_is_prepared_again(self):
        """The laptop slept after or during the preparation."""
        review = Fake(MORNING)
        with at(NOW):
            dn.send_due(review, 100)
        with at(NOW + timedelta(hours=1)):
            self.assertFalse(dn.send_due(review, 100))
            self.assertEqual((review.lookup.call_count, review.log), (2, []))
            self.assertTrue(dn.send_due(review, 100))

    def test_never_for_a_day_that_is_over(self):
        review = Fake(MORNING)
        with at(NOW + timedelta(days=1)):
            self.assertFalse(dn.send_due(review, 100))
        review.lookup.assert_not_called()
        self.assertEqual(review.log, [])

    def test_a_sleep_during_the_calendar_step_ends_it(self):
        """The clock jumps while the calculation runs: it is stopped at once, not after its full time."""
        import sys, time
        from dincharya import personal_history as ph
        began, clock = time.monotonic(), Mock(side_effect=[1000.0] + [5000.0] * 20)
        with patch.object(ph, "time", Mock(time=clock)), self.assertRaises(TimeoutError):
            ph.child([sys.executable, "-c", "import time; time.sleep(8)"], input="x", text=True, capture_output=True, timeout=30, seconds=10)
        self.assertLess(time.monotonic() - began, 5)
        done = ph.child([sys.executable, "-c", "import time; time.sleep(1.2); print(input())"], input="x", text=True, capture_output=True, timeout=30, seconds=10)
        self.assertEqual((done.returncode, done.stdout), (0, "x\n"))


class Buttons(unittest.TestCase):
    def press(self, data, outcome=None, *, again=None, answer=None, sender=101, replaced=None):
        review = Fake(press=(outcome, again, "Yoga", STARTS, replaced) if outcome else None, answer=answer)
        query = {"id": "cb", "data": data, "from": {"id": sender, "is_bot": False}, "message": {
            "message_id": 77, "chat": {"type": "private", "id": 101}, "from": {"id": 102, "is_bot": True}}}
        return review, dn.callback(review, query)

    def test_each_answer(self):
        done = [[dn.DONE]]
        for outcome, again, notice, line, rows in (
                ("set", AGAIN, "Again at 7:10 PM.", "Again at 7:10 PM.", done),
                ("already", AGAIN, "Already set: again at 7:10 PM.", "Again at 7:10 PM.", done),
                ("next", AGAIN, "Your next reminder for this comes at 7:10 PM.", "Your next reminder for this comes at 7:10 PM.", done),
                ("set", None, "Again now.", "Again now.", done), ("already", None, "Already set: again now.", "Again now.", done),
                ("next", None, "Your next reminder for this comes now.", "Your next reminder for this comes now.", done),
                ("sent", AGAIN, "I already sent this reminder again.", None, []), ("unknown", None, dn.UNKNOWN, None, []),
                ("done", None, "Done.", "Done.", []), ("closed", None, "Already closed.", "Done.", []),
                ("gone", None, dn.GONE, dn.GONE, []), ("covered", None, "Already closed.", None, []),
                ("old", None, "This reminder is too old. Please schedule it again.", None, [])):
            with self.subTest(outcome=outcome):
                review, result = self.press("rem/10", outcome, again=again)
                self.assertEqual((result, review.log[:2]), (outcome, [("press", 77, "10"), ("notice", notice)]))
                edit = [("editMessageText", {"chat_id": 101, "message_id": 77, "text": f"{TEXT}\n{line}", "reply_markup": dn.ui.keyboard(rows)})]
                self.assertEqual(review.log[2:], edit if line else [])

    def test_the_other_message_of_the_event_says_what_became_of_it(self):
        for data, outcome, line in (("rem/done", "done", "Done."), ("rem/10", "set", dn.REPLACED)):
            review, _ = self.press(data, outcome, again=AGAIN, replaced=[70, 71])
            self.assertEqual([(body["message_id"], body["text"], body["reply_markup"]) for _, body in review.log[3:]],
                             [(n, f"{TEXT}\n{line}", dn.ui.keyboard([])) for n in (70, 71)])

    def test_a_later_pressed_on_the_phone_has_no_message_to_edit(self):
        review, outcome = self.press("rem/done", "done", replaced=[None, 70])
        self.assertEqual((outcome, [body["message_id"] for name, body in review.log[2:]]), ("done", [77, 70]))

    def test_a_failed_edit_or_database_never_stops_the_service(self):
        self.assertEqual(self.press("rem/done", "done", answer=httpx.ReadTimeout("x"))[1], "done")
        review, result = self.press("rem/60")               # the database gives nothing usable
        self.assertEqual((result, review.log[1:]), ("failed", [("notice", "That did not work. Please press again.")]))

    def test_foreign_or_malformed(self):
        for data, sender in (("rem/10", 5), ("rem/11", 101), ("rem/", 101)):
            review, result = self.press(data, "set", again=AGAIN, sender=sender)
            self.assertEqual((result, review.log), ("denied", []))

    def test_the_live_route_keeps_an_open_preview(self):
        review = object.__new__(LiveReview)
        review.draft = preview = object()
        with patch("dincharya.daily_notice.callback", return_value="set") as route:
            self.assertEqual(review.callback_update(9, {"data": "rem/10"}, NOW), "set")
        route.assert_called_once()
        self.assertIs(review.draft, preview)


class OrdinaryReminders(unittest.TestCase):
    def body(self, study=None, backup=False, **options):
        """What the journaled worker sends for one claim."""
        from dincharya import journal_runtime as jr
        sent, custody = [], object.__new__(jr.RuntimeCustody)
        for name in ("journal", "tip", "attestor", "operator"):
            object.__setattr__(custody, name, Mock())
        object.__setattr__(custody, "receipts", Mock())
        store = Mock()
        store.body.return_value, store.study.return_value, store.backup.return_value = (101, "Yoga"), study, backup

        def record(method, body):
            sent.append(body)
            raise RuntimeError("enough")

        with patch.object(jr, "PostgresJournalDelivery", return_value=store), patch.object(jr, "JournalDelivery") as delivery:
            custody.worker(Mock(), record, 101, 102, **options)
            with self.assertRaisesRegex(RuntimeError, "enough"):
                delivery.call_args.args[2](Mock(occurrence_start="2026-12-27T13:30:00Z"), "op")
        return sent[0]

    def test_without_the_database_file_the_message_is_as_before(self):
        self.assertEqual(self.body(), {"chat_id": 101, "text": TEXT})

    def test_the_backup_of_the_phone_names_itself(self):
        self.assertEqual(self.body(learning=True, buttons=True, backup=True),
                         {"chat_id": 101, "text": f"{TEXT}\n{dn.BACKUP}", "reply_markup": dn.BUTTONS})

    def test_ordinary_reminders_get_the_buttons_and_the_same_text(self):
        body = self.body(learning=True, buttons=True)
        self.assertEqual(body, {"chat_id": 101, "text": TEXT, "reply_markup": dn.BUTTONS})
        self.assertEqual([b["callback_data"] for b in body["reply_markup"]["inline_keyboard"][0]], ["rem/10", "rem/60", "rem/done"])

    def test_study_reminders_keep_their_report_buttons(self):
        body = self.body(study=("s", "Matrices"), learning=True, buttons=True)
        self.assertEqual((body["text"], [b["text"] for b in body["reply_markup"]["inline_keyboard"][0]]),
                         (TEXT + "\nTopic: Matrices", ["Done", "Partly", "Skip"]))


class Setting(unittest.TestCase):
    def review(self, settings=None, installed=True):
        review = Mock(owner=101, bot=102, daily_notices=installed, spec=["owner", "bot", "daily_notices", "conn", "reply", "answer", "emit"])
        review.reply.side_effect = review.answer.side_effect = lambda request, text, about=None: text
        review.conn.execute.side_effect = lambda sql, args=(): Mock(fetchone=Mock(
            return_value=(1, 3, settings or {}) if "ui_preferences" in sql else ("t", "k") if "draft" in sql else ("applied",)))
        return review

    def test_values(self):
        for value, saved in (("07:00", "07:00"), ("7:00 AM", "07:00"), ("7 am", "07:00"), ("12:05 am", "00:05"), ("6:30pm", "18:30")):
            self.assertEqual(change_value({}, "morning_message", value), {"morning_message": saved})
        for value in ("off", "Off", "unset"):
            self.assertEqual(change_value({"morning_message": "07:00"}, "morning_message", value), {})
        for value in ("25:00", "13 pm", "7", "7:60 am", "soon"):
            with self.subTest(value=value), self.assertRaisesRegex(Clarify, "7:00 AM"):
                change_value({}, "morning_message", value)

    def test_snapshots(self):
        def snapshot(**settings):
            return PreferenceSnapshot(owner_scope="o", revision=1, settings=settings)
        self.assertEqual(snapshot(language="en").wire_bytes(), b'{"revision":1,"schema_version":1,"settings":{"language":"en"}}')
        new = snapshot(morning_message="07:00")
        self.assertEqual((new.schema_version, PreferenceSnapshot.from_json(new.wire_bytes(), owner_scope="o").digest()), (2, new.digest()))
        for bad in ("25:00", "7:00", None, 7):
            with self.subTest(bad=bad), self.assertRaises(InvalidPreference):
                snapshot(morning_message=bad)

    def test_the_preview_says_when_it_comes(self):
        review = self.review()
        for value, late in (("12:00 AM", True), ("off", None)):
            review = self.review({"morning_message": "23:59"})
            settings_message(review, 7, f"/settings set morning_message {value}")
            text = review.emit.call_args.args[2]["text"]
            self.assertNotIn("new schedules", text)
            self.assertIn("11:59 PM → " + ("12:00 AM" if late else "off"), text)
            self.assertIn("it comes when you confirm" if late else "No morning message from now on.", text)

    def test_shown_only_when_installed(self):
        self.assertIn("Morning message (morning_message) · off", settings_message(self.review(), 7, "/settings"))
        self.assertIn("Morning message (morning_message) · 7:00 AM", settings_message(self.review({"morning_message": "07:00"}), 7, "/settings"))
        self.assertIn("Example: /settings set morning_message 7:00 AM", settings_message(self.review(), 7, "/settings morning_message"))
        old = self.review(installed=False)
        for text in ("/settings", "/settings help", "/settings morning_message"):
            self.assertNotIn("Morning message", settings_message(old, 7, text))
        self.assertIn("I don’t know that setting", settings_message(old, 7, "/settings set morning_message 07:00"))

    def test_the_saved_reply(self):
        token = "11111111-1111-4111-8111-111111111111"
        query = {"from": {"id": 101, "is_bot": False}, "data": f"pref/yes/{token}", "message": {
            "message_id": 5, "chat": {"id": 101, "type": "private"}, "from": {"id": 102, "is_bot": True},
            "text": "Settings\nMorning message (morning_message) · off → 7:00 AM"}}
        review = self.review({"morning_message": "07:00"})
        review.journal_application = None
        text = settings_callback(review, 1, query)
        self.assertNotIn("new schedules", text)
        self.assertIn("Morning message (morning_message) · 7:00 AM", text)


if __name__ == "__main__":
    unittest.main()
