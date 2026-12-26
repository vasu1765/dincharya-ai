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


def live_review(rows=(), paused=()):
    """The live review with an in-memory transport. `asked` holds every reply as (text, button rows)."""
    review = make_review()
    review.choices, review.asked, review.notices = Choices(), [], []
    review.gregorian_recurrence = True
    review.reply = lambda request, text, rows=None: review.asked.append((text, rows or [])) or text
    review.record = lambda method, body: review.notices.append(body["text"]) or {"ok": True, "result": True}

    def execute(sql, params=()):
        result = Mock()
        result.fetchall.return_value = [(*row, len(rows)) for row in rows] if "ui_rule_page_v2" in sql else []
        result.fetchone.return_value = (False,) if "ui_is_lunar" in sql else (None,) if "ui_gregorian_spec" in sql else (uuid4(),)
        if "ui_paused_conflict_rules" in sql:
            result.fetchall.return_value = list(paused)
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
        self.assertTrue(review.asked[-1][0].startswith("Which one do you want to cancel?\n\n1. Morning Yoga\nEvery day at 7:00 AM · 45 min · Next: "))
        self.assertEqual(press(review, review.asked[-1][1][1][0][1]), "preview")
        self.assertEqual(review.rule_operation.call_args.args[1:], ("cancel", self.ROWS[1][0], 2))
        for text in ("Change it to 4 PM", "Change my default duration to 45 minutes"):
            review.rule_operation.reset_mock()
            say(review, text, 3)
            review.rule_operation.assert_not_called()


class Clauses(unittest.TestCase):
    """A part after a semicolon is asked about and never left out."""

    def answers(self, text):
        return Options(SATURDAY, True).find(text)

    def test_a_limit_or_a_length_is_kept(self):
        for text, label, answer in (
                ("Schedule Yoga every 2 weeks on Friday at 7 PM; for 3 times", "Yes, for 3 times",
                 "Schedule Yoga every 2 weeks on Friday at 7 PM for 3 occurrences"),
                ("Schedule Yoga tomorrow at 7 PM; for 45 minutes", "Yes, for 45 minutes", "Schedule Yoga on 2026-12-27 at 7 PM for 45 minutes"),
                ("Schedule Yoga tomorrow at 7 PM; 1 hour before; for 45 minutes", "Yes, for 45 minutes",
                 "Schedule Yoga on 2026-12-27 at 7 PM for 45 minutes; 1 hour before")):
            with self.subTest(text=text):
                question, options, _ = self.answers(text)
                self.assertNotIn("remind", question)
                self.assertEqual(options, [(label, answer)])
                self.assertIsNone(Options(SATURDAY, True).problem(answer))
        self.assertEqual([label for label, _ in self.answers("Schedule Yoga tomorrow at 7 PM; 45")[1]], ["Lasts 45 min", "Reminder 45 min before"])

    def test_the_other_clauses_stay_in_every_option(self):
        for text, kept in (("Schedule Yoga tomorrow at 7; for 45 minutes", "for 45 minutes"),
                           ("Schedule Yoga tomorrow; 1 hour before", "1 hour before"),
                           ("Schedule Yoga every 2 weeks on Friday at 7 PM; for 5 occurrences; remind me early", "for 5 occurrences"),
                           ("Schedule Yoga every 2 weeks on Friday at 7 PM; for 5 times; remind me early", "for 5 occurrences")):
            with self.subTest(text=text):
                self.assertTrue(all(kept in answer for _, answer in self.answers(text)[1]))

        review = live_review()
        say(review, "Schedule Yoga tomorrow at 7 PM; remind me; point")
        self.assertEqual(press(review, button(review, "15 min before")), "preview")
        self.assertTrue(review.reserve_preview.call_args.args[0]["explicit_point"])

    def test_an_unreadable_clause_is_named(self):
        for text in ("Schedule Yoga tomorrow at 7 PM; bananas", "Schedule Yoga tomorrow; bananas"):
            question, options, *_ = self.answers(text)
            self.assertTrue(question.startswith("I couldn’t read “bananas”, so nothing was saved."))
            self.assertEqual(options, [])
        review = live_review()
        say(review, "Schedule Yoga every 2 weeks on Friday at 7 PM; for 3 times")
        self.assertEqual(press(review, button(review, "Yes, for 3 times")), "preview")
        self.assertEqual(review.reserve_preview.call_args.args[0]["gregorian"]["count"], 3)

    def test_reminder_buttons_for_a_reminder(self):
        question, options, _ = self.answers("Schedule Yoga today at 7 PM; remind me")
        self.assertEqual((question, options[0]), ("When should I remind you?", ("At start", "Schedule Yoga on 2026-12-26 at 7 PM; at start")))
        self.assertIsNone(self.answers("Schedule Yoga tomorrow at 7 PM for 45 minutes 30"))      # not shortened to 45 minutes


class MixedClause(unittest.TestCase):
    def test_a_limit_beside_a_reminder_is_never_dropped(self):
        for text in ("; 15 minutes before for 3 occurrences", "; remind me 15 minutes before until 2027-02-01", "; 10 min before for 3 times"):
            with self.subTest(text=text):
                review = live_review()
                self.assertNotEqual(say(review, "Schedule Yoga every day at 7 PM" + text), "preview")
                self.assertIn("I couldn’t read", review.asked[-1][0])
                self.assertFalse([name for row in review.asked[-1][1] for name, _ in row if "before" in name and not name.startswith("Yes")])


class AfterMidnight(unittest.TestCase):
    """A button means the day it showed, also when it is pressed after midnight. NOW is Thursday 3 December 2026."""
    LATE = NOW.astimezone(IST).replace(hour=23, minute=55)

    def ask(self, text):
        review = live_review()
        say(review, text, now=self.LATE)
        return review

    def test_the_day_button_and_its_time_question(self):
        review = self.ask("Schedule Yoga")
        after = self.LATE + timedelta(minutes=10)
        press(review, button(review, "Tomorrow, Fri, 4 Dec"), after)
        self.assertEqual(press(review, button(review, "7 PM"), after + timedelta(minutes=1)), "preview")
        self.assertEqual(review.reserve_preview.call_args.args[3], date(2026, 12, 4))

    def test_a_day_in_the_request(self):
        for words, expected in (("tomorrow at 7", date(2026, 12, 4)), ("tomorrow", date(2026, 12, 4)), ("next Friday", date(2026, 12, 11)),
                                ("day after tomorrow at 7", date(2026, 12, 5)), ("tomorrow at 7 PM; remind me early", date(2026, 12, 4))):
            with self.subTest(words=words):
                review = self.ask(f"Schedule Yoga {words}")
                name = "At start" if "remind" in words else "7 PM"
                self.assertEqual(press(review, button(review, name), self.LATE + timedelta(minutes=10)), "preview")
                self.assertEqual(review.reserve_preview.call_args.args[3], expected)

    def test_an_answer_that_would_move_to_another_day_has_expired(self):
        for text, name in (("Can you schedule Yoga tomorrow at 7 PM?", "Yes, show me the preview"),):
            review = self.ask(text)
            data = button(review, name)
            self.assertEqual(press(review, data, self.LATE + timedelta(minutes=10)), ui.EXPIRED)
            review.reserve_preview.assert_not_called()
            review = self.ask(text)
            self.assertEqual(press(review, button(review, name), self.LATE + timedelta(minutes=2)), "preview")
        review = self.ask('Schedule "Next Steps" on 2027-01-05')                              # a quoted title says nothing about the day
        self.assertEqual(press(review, button(review, "7 AM"), self.LATE + timedelta(minutes=10)), "preview")
        sunday = datetime(2026, 12, 6, 23, 55, tzinfo=IST)
        review = live_review()
        say(review, "Schedule Yoga next Mon at 7", now=sunday)
        press(review, button(review, "7 PM"), sunday + timedelta(minutes=2))
        self.assertEqual(press(review, button(review, "Yes, Monday"), sunday + timedelta(minutes=10)), ui.EXPIRED)
        review.reserve_preview.assert_not_called()

    def test_no_option_holds_a_relative_day(self):
        now = self.LATE
        for text in ("Schedule Yoga", "Schedule Yoga today at 7 AM", "kal shaam 6 baje yoga schedule karo", "Schedule Yoga tomorrow",
                     "Schedule Yoga this Saturday", "Schedule Yoga in 2 hours; remind me", "Schedule Yoga every 2 days starting tomorrow"):
            with self.subTest(text=text):
                _, options, *rest = Options(now, True).find(text)
                self.assertTrue(options)
                for answer in [a for _, a in options] + [first + last for first, last in (rest[0] if rest else [])]:
                    self.assertNotRegex(answer, r"(?i)\b(today|tomorrow|this|next|in \d)\b")

    def test_a_title_keeps_its_words(self):
        _, options, _ = Options(self.LATE, True).find('Schedule "See you tomorrow" tomorrow')
        self.assertEqual(options[0][1], 'Schedule "See you tomorrow" on 2026-12-04 at 7 AM')


class SameName(unittest.TestCase):
    def rows(self, *lengths, title="Yoga"):
        return [(uuid4(), n, title, "daily", date(2026, 12, 4), time(19), [], NOW + timedelta(days=1), length) for n, length in enumerate(lengths, 1)]

    def review(self, rows, paused=()):
        review = live_review(rows, paused)
        review.change_draft = Mock(return_value=(uuid4(), 5, "Yoga"))
        return review

    def test_equal_labels_are_numbered_and_a_typed_name_is_refused(self):
        rows = self.rows(30, 60)
        review = self.review(rows)
        say(review, "Cancel Yoga")
        text, buttons = review.asked[-1]
        self.assertIn("1. Yoga\nEvery day at 7:00 PM · 30 min · ", text)
        self.assertIn("2. Yoga\nEvery day at 7:00 PM · 1 hour · ", text)
        self.assertEqual([row[0][0][:3] for row in buttons], ["1. ", "2. "])
        for number, answer in enumerate(("yoga", "Yoga, Every day at 7:00 PM"), 2):
            self.assertEqual(say(review, answer, number), ui.UNCLEAR)
            review.change_draft.assert_not_called()
        self.assertEqual(say(review, "2", 4), "preview")
        self.assertEqual(review.change_draft.call_args.args[1], rows[1][0])
        shown = review.emit.call_args.args[2]["text"]
        self.assertTrue(shown.startswith("Cancel Yoga? Its future dates and reminders stop.\nEvery day at 7:00 PM · 1 hour · "), shown)

    def test_schedules_equal_in_everything_show_their_id(self):
        rows = self.rows(30, 30)
        review = self.review(rows)
        say(review, "Modify Yoga")
        for row in rows:
            self.assertIn(f"ID {str(row[0])[:8]}", review.asked[-1][0])
        press(review, review.asked[-1][1][1][0][1])
        self.assertIn("Changing: Yoga\nEvery day at 7:00 PM · 30 min", review.asked[-1][0])
        self.assertIn(f"ID {str(rows[1][0])[:8]}", review.asked[-1][0])
        self.assertEqual(review.rule_edit[1], rows[1][0])

    def test_pause_and_resume_name_the_schedule(self):
        rows, paused = self.rows(30, 60), [(uuid4(), 1, "Yoga"), (uuid4(), 2, "Yoga")]
        for operation in ("pause", "resume"):
            with self.subTest(operation=operation):
                review = self.review(rows, paused)
                review.conflict_router = Mock()
                say(review, f"{operation} yoga")
                press(review, review.asked[-1][1][1][0][1])
                title, details = review.conflict_router.present_transition.call_args.kwargs["about"]
                self.assertEqual(title, "Yoga")
                self.assertIn("1 hour" if operation == "pause" else f"ID {str(paused[1][0])[:8]}", details)

    def test_labels_and_messages_stay_within_limits(self):
        review = self.review(self.rows(*range(1, 14), title="🎉 " + "Long title " * 7))
        say(review, "Cancel long title")
        text, buttons = review.asked[-1]
        self.assertLessEqual(ui.units(text), 4096)
        self.assertEqual(len(buttons), 10)
        self.assertIn("Showing 10 of 13", text)


class RemindersOrSchedule(unittest.TestCase):
    def review(self, *titles):
        rows = [(uuid4(), n, title, "daily", date(2026, 12, 4), time(19), [15], NOW + timedelta(days=1), None) for n, title in enumerate(titles, 1)]
        review = live_review(rows)
        review.rule_operation = Mock(return_value="preview")
        return review, {row[2]: row[0] for row in rows}

    def test_the_full_title_comes_first(self):
        review, rules = self.review("Yoga", "Yoga Reminder", "Tea schedule", "Tea")
        for number, (text, title) in enumerate((("Cancel Yoga Reminder", "Yoga Reminder"), ('Cancel "Yoga Reminder"', "Yoga Reminder"),
                                                ("Cancel my yoga", "Yoga"), ("Cancel Tea schedule", "Tea schedule"), ("Cancel yoga schedule", "Yoga")), 1):
            with self.subTest(text=text):
                self.assertEqual(say(review, text, number), "preview")
                self.assertEqual(review.rule_operation.call_args.args[1:3], ("cancel", rules[title]))

    def test_a_partial_title_with_the_word_reminder_is_asked_about_too(self):
        review, _ = self.review("Morning Yoga Reminder")
        say(review, "Stop Yoga reminders")
        self.assertIn("only the reminders", review.asked[-1][0])
        review.rule_operation.assert_not_called()

    def test_words_that_may_mean_only_the_reminders_are_asked_about(self):
        for text in ("Stop Yoga reminders", "Cancel the reminders for Yoga", "Cancel Yoga reminder"):
            with self.subTest(text=text):
                review, rules = self.review("Yoga", "Walk")
                say(review, text)
                self.assertEqual(review.asked[-1][0], "Do you mean only the reminders of Yoga, or the whole schedule?")
                review.rule_operation.assert_not_called()
                press(review, button(review, "Only the reminders"))
                review.rule_operation.assert_not_called()
                self.assertEqual(review.rule_edit[1], rules["Yoga"])
                self.assertIn("; none", review.asked[-1][0])
                say(review, text, 2)
                self.assertEqual(press(review, button(review, "Cancel the whole schedule")), "preview")
                self.assertEqual(review.rule_operation.call_args.args[1:3], ("cancel", rules["Yoga"]))

    def test_no_schedule_named(self):
        review, _ = self.review("Yoga reminders")
        say(review, "Stop reminders")
        review.rule_operation.assert_not_called()


class NewRequests(unittest.TestCase):
    """A complete new request is never put into the open question."""

    def test_modify_by_id(self):
        rule = uuid4()
        for text in ("I want to learn Algebra", "Cancel Walk", "Algebra", "What is the date"):
            with self.subTest(text=text):
                review = live_review()
                say(review, f"/modify {rule} Schedule Yoga tomorrow")
                self.assertTrue(review.asked[-1][0].startswith("What time should it start?"))
                self.assertIsNone(review.typed_answer(text, NOW))
        review = live_review()
        say(review, f"/modify {rule} Schedule Yoga tomorrow")
        self.assertEqual(review.typed_answer("5:30 PM", NOW), f"/modify {rule} Schedule Yoga on 2026-12-04 at 5:30 PM")

    def test_a_learning_request_is_not_the_title_of_a_lunar_schedule(self):
        from dincharya.lunar_natural import LunarIntent
        review = live_review()
        review.pending_lunar_natural = (NOW.timestamp() + 900, LunarIntent(frequency="monthly", tithi=11, paksha="shukla", clock="06:00"))
        review.study = Mock()
        review.study._waiting.return_value = None
        review.study.message.side_effect = [None, "goal"]         # held back while the question is open, then recognised
        self.assertEqual(say(review, "I want to learn Algebra"), "goal")
        self.assertIsNone(review.pending_lunar_natural)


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


class TypedAnswers(unittest.TestCase):
    def test_short_answers_to_a_button_question(self):
        for request, answer, day, hour in (("Schedule Yoga tomorrow at 6", "6pm", 4, 18), ("Schedule Yoga tomorrow at 6", "PM", 4, 18),
                                           ("Can you schedule Yoga tomorrow at 7 PM?", "yes", 4, 19),
                                           ("kal subah 6 baje yoga schedule karo", "tomorrow", 4, 6)):
            with self.subTest(request=request, answer=answer):
                review = live_review()
                say(review, request)
                self.assertEqual(say(review, answer, 2), "preview")
                self.assertEqual(review.reserve_preview.call_args.args[3:5], (date(2026, 12, day), time(hour)))

    def test_a_typed_day_does_not_enter_the_title(self):
        review = live_review()
        for number, text in enumerate(("Schedule Yoga for 45 minutes", "tomorrow", "6 PM"), 1):
            say(review, text, number)
        self.assertEqual(review.reserve_preview.call_args.args[1:5], ("Yoga", "once", date(2026, 12, 4), time(18)))


class LunarWords(unittest.TestCase):
    def test_a_question_about_a_lunar_word_is_answered(self):
        for text in ("What is Purnimanta?", "What is a tithi?", "Explain Adhika", "/help lunar"):
            with self.subTest(text=text):
                review = live_review()
                say(review, text)
                self.assertIn("Lunar words, in short", review.asked[-1][0])

    def test_nothing_in_a_lunar_request_is_left_out_silently(self):
        from dincharya.lunar_natural import parse
        request = "Schedule Puja every Shukla Ekadashi at 6 AM"
        for tail in (" until 1 March 2027", " for 3 times", " starting 1 March", " except January", "; 1 day before; 15 minutes before", "; early", "; 1 hr 30 min before",
                     "; 1 hour and 30 minutes before", "; 15 and 5 minutes before", "; fifteen minutes before", "; at start and 15 min before",
                     " for three occurrences", " for the next 3 months", " for 6 months", " from 1 March", " for two years", "; 1 hour plus 30 minutes before", " for thirteen occurrences",
                     "; 15 minutes before and 5 minutes before and 1 hour", " for twenty five weeks", " on 2027-03-18",
                     "; remind me 15 minutes before and one day", " for thirteen lunar cycles", " for an hour or so"):
            with self.subTest(tail=tail), self.assertRaisesRegex(ValueError, "cannot have|couldn’t read|Give one answer"):
                parse(request + tail)
        for tail, offsets in (("; 30 mins before", (30,)), ("; 2 hrs before", (120,)), ("; 1 day before, 15 minutes before", (1440, 15)),
                              ("; 15 min before and at start", (15, 0)), (" for 1 hour, 15 minutes before", (15,)), (" for 1 hour; at start", (0,)),
                              ("; none", ()), ("", None)):
            with self.subTest(tail=tail):
                self.assertEqual(tuple(sorted(parse(request + tail).offsets or ())), tuple(sorted(offsets or ())))
        self.assertEqual(parse("Schedule Reading before bed every Ekadashi at 9 PM").title, "reading before bed")
        self.assertEqual(parse("Schedule Puja every Ekadashi starting at 6 AM").clock, "06:00")
        for tail in (" at 6", " at 18:00; 15 minutes before", ""):                    # the time question follows
            self.assertIsNone(parse("Schedule Puja every Shukla Ekadashi" + tail).clock)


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
