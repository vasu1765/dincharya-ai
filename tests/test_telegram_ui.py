"""Plain replies, answer buttons and filters. Offline, with in-memory fakes and invented data."""
from datetime import date, datetime, time, timedelta, timezone
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from dincharya import telegram_ui as ui
from dincharya.clarify_options import Options
from dincharya.daily_queries import LUNAR_HELP, agenda, read_command
from dincharya.telegram_ui import Choices
from test_m2_context_safe import NOW, make_review, say

IST = timezone(timedelta(hours=5, minutes=30))
SATURDAY = datetime(2026, 12, 26, 9, tzinfo=IST)


def press(review, data, now=NOW, sender=101, number=9):
    return review.callback_update(number, {"id": "cb", "data": data, "from": {"id": sender, "is_bot": False}, "message": {
        "message_id": 77, "chat": {"type": "private", "id": 101}, "from": {"id": 102, "is_bot": True}}}, now)


def live_review(rows=()):
    """The live review with an in-memory transport. `asked` holds every reply as (text, button rows)."""
    review = make_review()
    review.choices, review.asked, review.notices = Choices(), [], []
    review.gregorian_recurrence = True
    review.reply = lambda request, text, rows=None: review.asked.append((text, rows or [])) or text
    review.record = lambda method, body: review.notices.append(body["text"]) or {"ok": True, "result": True}

    def execute(sql, params=()):
        result = Mock()
        result.fetchall.return_value = [(*row, len(rows)) for row in rows] if "ui_rule_page_v2" in sql else []
        result.fetchone.return_value = (False,) if "ui_is_lunar" in sql else (uuid4(),)
        return result

    review.conn.execute.side_effect = execute
    return review


def button(review, name):
    return next(data for row in review.asked[-1][1] for text, data in row if text == name)


class Format(unittest.TestCase):
    def test_dates_times_lengths_and_reminders(self):
        self.assertEqual([ui.clock(time(h, m)) for h, m in ((0, 0), (7, 5), (12, 0), (19, 30))], ["12:00 AM", "7:05 AM", "12:00 PM", "7:30 PM"])
        self.assertEqual(ui.days([date(2026, 12, 28), date(2026, 12, 30), date(2027, 1, 1)]), "Mon, 28 Dec 2026 · Wed, 30 Dec · Fri, 1 Jan 2027")
        self.assertEqual(ui.timing(date(2026, 12, 28), time(17), 45), "Mon, 28 Dec 2026, 5:00 PM to 5:45 PM (IST)")
        self.assertEqual(ui.timing(date(2026, 12, 28), time(23, 30), 120), "Mon, 28 Dec 2026, 11:30 PM to 1:30 AM next day (IST)")
        self.assertEqual(ui.timing(date(9999, 12, 31), time(23, 30), 120), "Fri, 31 Dec 9999, 11:30 PM to 1:30 AM next day (IST)")
        self.assertEqual([ui.length(n) for n in (1, 45, 60, 90, 1440)], ["1 min", "45 min", "1 hour", "1 hour 30 min", "24 hours"])
        self.assertEqual([ui.reminders(v) for v in ((), (0,), (0, 15, 1440))], ["none", "at start", "1 day before, 15 min before, at start"])

    def test_messages_labels_and_callback_data_stay_within_telegram_limits(self):
        text = ui.fit("\n".join("🎉" * 40 for _ in range(200)))
        self.assertLessEqual(ui.units(text), 4096)
        self.assertTrue(text.endswith("… more not shown."))
        self.assertLessEqual(ui.units(ui.fit("🎉" * 9000)), 4096)
        rows = Choices().open([[("x " * 90, "a")]] * 100, 0)
        board = ui.keyboard(rows)["inline_keyboard"]
        self.assertTrue(all(len(b["callback_data"].encode()) <= 64 and 0 < len(b["text"]) <= 40 for row in board for b in row))
        self.assertTrue(all(b["text"] == b["text"].strip() for row in board for b in row))


class OneQuestion(unittest.TestCase):
    def test_an_option_works_once_and_only_until_it_expires(self):
        choices = Choices()
        first = choices.open([[("6 AM", "a"), ("6 PM", "b")]], 1000)[0]
        self.assertEqual(choices.press(first[1][1], 1001), ("b", None))
        self.assertEqual(choices.press(first[0][1], 1002), (None, ui.ANSWERED))
        second = choices.open([[("7 AM", "c")]], 1003)[0]
        self.assertEqual(choices.press(first[0][1], 1004), (None, ui.ANSWERED))
        self.assertEqual(choices.press(second[0][1], 1003 + 900), (None, ui.EXPIRED))
        third = choices.open([[("7 AM", "c")]], 2000)[0]
        self.assertEqual(choices.press(second[0][1], 2001), (None, ui.EXPIRED))          # replaced
        for data in ("ask/", "ask/x", third[0][1] + "9", third[0][1][:-1] + "-1", third[0][1][:-1] + "²", "ask/" + "0" * 50):
            self.assertEqual(choices.press(data, 2001), (None, ui.EXPIRED), data)
        choices.close()
        self.assertEqual(choices.press(third[0][1], 2002), (None, ui.EXPIRED))
        self.assertEqual(Choices().press(third[0][1], 2002), (None, "This question has expired. Please send the request again."))


class Clarified(unittest.TestCase):
    def options(self, text):
        found = Options(SATURDAY, True).find(text)
        return found and (found[0], dict(found[1]))

    def test_known_answers_are_complete_requests(self):
        question, options = self.options("Schedule yoga tomorrow at 6")
        self.assertEqual(question, "Is that 6 AM or 6 PM?")
        self.assertEqual(list(options), ["6 AM", "6 PM"])
        checker = Options(SATURDAY, True)
        for text in ("Schedule yoga tomorrow at 6", "Schedule yoga tomorrow", "Schedule yoga on 05/06/2027 at 7 PM",
                     "Schedule yoga tomorrow from 9 PM to 1 AM"):
            with self.subTest(text=text):
                _, options = self.options(text)
                self.assertTrue(1 <= len(options) <= 8)
                self.assertTrue(all(checker.usable(answer, 0) for answer in options.values()))
        self.assertEqual(self.options("Schedule yoga")[0].split("?")[0], "Which day")

    def test_complete_or_foreign_texts_get_no_question(self):
        for text in ("Schedule yoga tomorrow at 6 PM", "hello", "", "/today", "Don’t schedule yoga tomorrow at 6", "What is 6?",
                     "Schedule yoga on 2028-06-01 at 6 PM for 2 hours", "🎉" * 300):
            self.assertIsNone(self.options(text), text)


class Conversation(unittest.TestCase):
    def test_a_button_gives_the_same_preview_as_the_typed_answer(self):
        for answer in ("button", "typed", "label"):
            with self.subTest(answer=answer):
                review = live_review()
                say(review, "Schedule Yoga tomorrow at 6; none")
                review.reserve_preview.assert_not_called()
                data = button(review, "6 PM")
                result = press(review, data) if answer == "button" else say(review, "6 PM" if answer == "typed" else "6 pm", 2)
                self.assertEqual(result, "preview")
                _, title, frequency, day, clock, offsets = review.reserve_preview.call_args.args
                self.assertEqual((title, frequency, day, clock, list(offsets)), ("Yoga", "once", date(2026, 12, 4), time(18), []))
                self.assertIn(press(review, data), (ui.ANSWERED, ui.EXPIRED))
                self.assertEqual((review.reserve_preview.call_count, len(review.notices)), (1, 1))

    def test_day_then_time(self):
        review = live_review()
        say(review, "Schedule Yoga")
        say(review, "tomorrow", 2)
        self.assertIn("What time should it start?", review.asked[-1][0])
        self.assertEqual(say(review, "5:30 PM", 3), "preview")
        self.assertEqual(review.reserve_preview.call_args.args[3:5], (date(2026, 12, 4), time(17, 30)))

    def test_old_unknown_and_foreign_presses_do_nothing(self):
        review = live_review()
        say(review, "Schedule Yoga tomorrow at 6; none")
        old = button(review, "6 PM")
        self.assertEqual(press(review, old, sender=999), "denied")
        self.assertEqual(press(review, old, now=NOW + timedelta(minutes=16)), ui.EXPIRED)
        restarted = live_review()
        self.assertEqual(press(restarted, old), ui.EXPIRED)
        say(review, "Schedule Walk tomorrow at 7; none", 2)
        self.assertEqual(press(review, old), ui.EXPIRED)
        for fake in (review, restarted):
            fake.reserve_preview.assert_not_called()
        self.assertEqual(restarted.notices, [ui.EXPIRED])

    def test_reading_keeps_the_question_and_a_new_request_replaces_it(self):
        review = live_review()
        say(review, "Schedule Yoga tomorrow at 6; none")
        data = button(review, "6 AM")
        say(review, "/help", 2)
        self.assertEqual(press(review, data), "preview")

    def test_replacement_question_keeps_its_schedule(self):
        review, rule = live_review(), uuid4()
        review.rule_edit = (NOW.timestamp() + 300, rule, 4)
        say(review, "Replace with Schedule Yoga tomorrow at 6; none")
        self.assertEqual(press(review, button(review, "6 PM")), "preview")
        update = review.reserve_preview.call_args.args[0]
        self.assertEqual((update["change_target"], update["change_revision"]), (rule, 4))


class Schedules(unittest.TestCase):
    ROWS = [(uuid4(), 1, "Morning Yoga", "daily", date(2026, 12, 4), time(7), [15], NOW + timedelta(days=1), 45),
            (uuid4(), 2, "Yoga class", "weekly", date(2026, 12, 4), time(19), [], NOW + timedelta(days=1), None),
            (uuid4(), 3, "Ekadashi", "lunar monthly", date(2026, 12, 20), time(6), [], None, None)]

    def rules(self, text):
        review = live_review(self.ROWS)
        say(review, text)
        sent = [call.args[2]["text"] for call in review.emit.call_args_list] + [text for text, _ in review.asked]
        self.assertEqual(len(sent), 1)
        return sent[0]

    def test_filters_by_name_and_kind(self):
        everything = self.rules("/rules")
        self.assertTrue(everything.startswith("Your schedules · page 1 of 1 (IST)\n\n1. Morning Yoga\nEvery day at 7:00 AM"))
        for word in ("Rule ID", "revision", "unspecified", "Duration"):
            self.assertNotIn(word, everything)
        self.assertEqual(self.rules("/rules yoga").count("Yoga"), 2)
        self.assertNotIn("Morning", self.rules("/rules weekly"))
        self.assertIn("Ekadashi", self.rules("/rules lunar"))
        self.assertIn("No active schedule matches chess", self.rules("/rules chess"))

    def test_a_named_schedule_and_which_one(self):
        review = live_review(self.ROWS)
        review.rule_operation = Mock(return_value="preview")
        self.assertEqual(say(review, "Cancel morning yoga"), "preview")
        review.rule_operation.assert_called_once_with(1, "cancel", self.ROWS[0][0], 1)
        say(review, "Cancel yoga", 2)
        self.assertEqual(review.asked[-1][0], "Which one do you want to cancel?")
        self.assertEqual(press(review, review.asked[-1][1][1][0][1]), "preview")
        self.assertEqual(review.rule_operation.call_args.args[1:], ("cancel", self.ROWS[1][0], 2))
        for text in ("Change it to 4 PM", "Change my default duration to 45 minutes"):
            review.rule_operation.reset_mock()
            say(review, text, 3)
            review.rule_operation.assert_not_called()


class Reading(unittest.TestCase):
    def test_agenda_is_short_and_never_mentions_a_missing_length(self):
        start = SATURDAY.replace(hour=17)
        rows = [("Walk", SATURDAY - timedelta(hours=2), None, None), ("Study", start, start + timedelta(minutes=45), 45)]
        self.assertEqual(agenda(rows, SATURDAY, "/today"),
                         "Today, Sat, 26 Dec 2026 (IST)\n7:00 AM · Walk (over)\n5:00 PM to 5:45 PM · Study")
        for text in ("/week", "What’s on this week?", "this week"):
            self.assertEqual(read_command(text), "/upcoming")

    def test_lunar_words_are_explained_when_asked(self):
        for text in ("What is a tithi?", "what does Purnimanta mean", "Explain Amanta and Purnimanta"):
            self.assertEqual(read_command(text), "/help lunar")
        self.assertIsNone(read_command("What is the tithi tomorrow"))
        self.assertTrue(all(word in LUNAR_HELP for word in ("Tithi", "Paksha", "Purnimanta", "Amanta", "Adhika")))

    def test_sun_times_are_withheld_when_the_two_calculations_differ(self):
        from dincharya import delhi_sun
        at = datetime(2026, 12, 26, 1, 42, tzinfo=timezone.utc)
        near, far = [at, at + timedelta(seconds=40)], [at, at + timedelta(seconds=90)]
        with patch.object(delhi_sun, "_sunsets", return_value=near):
            self.assertEqual(delhi_sun.sun_times(None, None, near), {"sunrise_at": near[0], "sunset_at": near[1]})
            self.assertIsNone(delhi_sun.sun_times(None, None, far)["sunrise_at"])
        with patch.object(delhi_sun, "_sunsets", side_effect=ValueError("no sunset")):
            self.assertEqual(delhi_sun.sun_times(None, None, near), {"sunrise_at": near[0], "sunset_at": None})


class LeftoverDateWords(unittest.TestCase):
    """A date the parser reads only in part is refused, never saved as another date."""

    def test_refused(self):
        for text in ("two days after tomorrow", "a week from today", "last Friday", "by Friday", "before Friday"):
            with self.subTest(text=text):
                review = live_review()
                self.assertNotEqual(say(review, f"Schedule Yoga {text} at 6 PM"), "preview")
                review.emit.assert_not_called()

    def test_same_words_inside_a_title_or_a_rule(self):
        for text in ("Call from Mom tomorrow", "Read by the lake tomorrow", '"Stand by" tomorrow',
                     "Yoga day after tomorrow", "Yoga every month on the last Friday"):
            with self.subTest(text=text):
                self.assertEqual(say(live_review(), f"Schedule {text} at 6 PM"), "preview")


if __name__ == "__main__":
    unittest.main()
