"""M2-CONTEXT-01: invented owner updates through the real dispatcher.

The database is an in-memory fake and the transport an in-memory transcript. No
test calls a model: a Mock interpreter is offered and must stay unused.
"""
from datetime import date, datetime, time, timezone
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, Mock
from uuid import UUID, uuid4

from dincharya.daily_live import LiveReview, dispatch
from dincharya.lunar_natural import LunarIntent, parse as parse_lunar
from dincharya.personal_recorded import Recorder

NOW = datetime(2026, 11, 28, 21, 15, tzinfo=timezone.utc)  # 29 Nov, 02:45 IST
OWNER, BOT = 901, 902
LUNAR_REQUEST = "Schedule yoga every Krishna Dashami at 7 AM"
CIVIL_REQUEST = "Schedule Dentist tomorrow at 5 PM"
BASIS = {"amanta": {"month": "kartika", "intercalation": "ordinary", "convention": "amanta",
                    "paksha": "krishna", "tithi": 10, "birth_basis": "instant"}}


class ClosingClockParserTest(TestCase):
    """The title-answer clock field is split into fields, not one nested pattern."""

    PRIOR = LunarIntent(clock="07:00", tithi=10, paksha="krishna", frequency="monthly")
    TAIL = " on krishna dashami every month; automatic"

    def parse(self, suffix):
        return parse_lunar(f"Schedule Yoga at 8 AM{suffix}{self.TAIL}", self.PRIOR)

    def test_accepted_suffix_fields_keep_the_clock(self):
        for suffix, offsets in ((", at start", (0,)), (", no reminder", ()),
                                (", 10 minutes before", (10,)),
                                (", 10 minutes before, at start", (0, 10)),
                                (", at start, please", (0,))):
            with self.subTest(suffix=suffix):
                intent = self.parse(suffix)
                self.assertEqual(intent.clock, "08:00")
                self.assertEqual(tuple(sorted(intent.offsets)), offsets)

    def test_rejected_reminder_value_raises_the_existing_error(self):
        for suffix in (", 99 days before", ", 10 minutes before, 10 minutes before"):
            with self.subTest(suffix=suffix), self.assertRaises(ValueError):
                self.parse(suffix)

    def test_unsupported_suffix_leaves_the_clock_inside_the_title(self):
        intent = self.parse(", whenever")
        self.assertEqual(intent.clock, "07:00")
        self.assertIn("whenever", intent.title)


class ContextTest(TestCase):
    def setUp(self):
        self.approval = SimpleNamespace(owner=OWNER, bot=BOT, profile="daily", start=0)
        self.conn = Mock(autocommit=True, transaction=MagicMock())
        self.conn.execute.side_effect = self.query
        self.record = Recorder(OWNER, BOT)
        self.lookup = Mock()
        self.recurrence = Mock(return_value={"status": "qualified", "candidate": {
            "day": "2026-12-03", "rule": "fixture-key", "month_kind": "ordinary"}})
        self.interpret = Mock()
        self.saved = [("Existing walk",)]  # a rule approved before the conversation
        self.proposals = {}
        self.tickets = {}
        self.calls = []
        self.next = 0
        self.review = LiveReview(self.conn, "fixture-" * 5, self.approval, self.record,
                                 self.lookup, self.recurrence)

    def propose(self, title, day, clock):
        proposal, ticket = uuid4(), uuid4()
        self.proposals[proposal] = dict(title=title, day=day, clock=clock, status="pending", message=None)
        self.tickets[ticket] = proposal
        return proposal, ticket

    def query(self, sql, params=None):
        self.calls.append((sql, params))
        result = Mock()
        if "current_database" in sql:
            result.fetchone.return_value = LiveReview.database_identity
        elif "beta.acquire" in sql:
            result.fetchone.return_value = (True,)
        elif "ui_preferences" in sql:
            result.fetchone.return_value = (uuid4(), 0, {"lunar_convention": "amanta", "intercalation": "ordinary"})
        elif "ui_bind_preferences" in sql:
            pass
        elif "ui_reply" in sql:
            result.fetchone.return_value = (uuid4(),)
        elif "ui_finish" in sql:
            if params[2] in self.tickets and params[-1] is not None:
                self.proposals[self.tickets[params[2]]]["message"] = params[-1]
            result.fetchone.return_value = (True,)
        elif "beta.ui_draft(" in sql or "beta.ui_draft_v2(" in sql:
            result.fetchone.return_value = self.propose(params[3], params[5], params[6])
        elif "ui_matching_lunar_profiles" in sql:
            result.fetchall.return_value = [("a" * 64,)]
        elif "ui_draft_generic_lunar" in sql:
            proposal, ticket = self.propose(params[3], date(2026, 12, 3), params[6])
            result.fetchone.return_value = (proposal, ticket, date(2026, 12, 3), date(2027, 1, 3),
                                            "monthly fixture", 0)
        elif "ui_draft_lunar(" in sql:
            result.fetchone.return_value = self.propose(params[3], params[4], params[5])
        elif "ui_change_revision" in sql:
            proposal, ticket = self.propose(params[6], params[8], params[9])
            result.fetchone.return_value = (proposal, ticket, "Existing walk")
        elif "ui_decide_v2" in sql:
            result.fetchone.return_value = self.decide(*params[2:])
        else:
            raise AssertionError("Unexpected SQL operation: " + sql)
        return result

    def decide(self, token, message, confirm):
        item = self.proposals.get(token)
        if item is None or item["message"] != message:
            return None
        method = "answerCallbackQuery"
        if item["status"] == "pending":
            method = "editMessageText"
            item["status"] = "active" if confirm else "cancelled"
            if confirm:
                self.saved.append((item["title"],))
        return (item["status"], method, uuid4(), item["title"], item["day"], item["clock"], None)

    def send(self, text, *, sender=OWNER, interpret=True):
        self.next += 1
        before = len(self.record.messages)
        update = dict(update_id=self.next, message={
            "date": int(NOW.timestamp()), "from": {"id": sender, "is_bot": False},
            "chat": {"id": sender, "type": "private"}, "text": text})
        dispatch(self.review, SimpleNamespace(approval=self.approval), update, NOW, Mock(),
                 self.interpret if interpret else None)
        self.interpret.offer.assert_not_called()
        if len(self.record.messages) == before:
            return None
        return self.record.messages[max(self.record.messages)]

    def press(self, preview, action="confirm"):
        self.next += 1
        data = next(button["callback_data"] for button in preview["reply_markup"]["inline_keyboard"][0]
                    if button["callback_data"].startswith(action + "/"))
        tg = SimpleNamespace(approval=self.approval, callback_id=None)
        dispatch(self.review, tg, {"update_id": self.next, "callback_query": {
            "id": "fixture", "from": {"id": OWNER, "is_bot": False}, "message": preview, "data": data}},
            NOW, Mock())
        return UUID(data.split("/")[1])

    def statements(self, fragment):
        return [params for sql, params in self.calls if fragment in sql]

    def assert_unapproved(self):
        self.assertEqual(self.statements("ui_decide"), [])
        self.assertEqual(self.saved, [("Existing walk",)])

    def assert_civil_preview(self, answer, title="Dentist"):
        self.assertIn(title, answer["text"])
        self.assertNotIn("lunar", answer["text"].casefold())
        self.assertTrue(answer["reply_markup"]["inline_keyboard"])

    def ask_time(self):
        self.review.context = (NOW.timestamp() + 900, {"day": "2023-12-06", "basis": BASIS})
        self.assertIn("What time", self.send("Remind me when this occurs this year")["text"])

    def test_fresh_civil_request_during_lunar_question_reaches_its_own_preview(self):
        self.assertIn("first occurrence", self.send(LUNAR_REQUEST)["text"])
        answer = self.send(CIVIL_REQUEST)
        self.assert_civil_preview(answer)
        self.assertEqual(self.statements("beta.ui_draft(")[0][3:7],
                         ("Dentist", "once", date(2026, 11, 30), time(17)))
        self.assert_unapproved()

    def test_other_supported_civil_forms_are_fresh_requests(self):
        for text in ("Schedule Dentist on 2026-12-05 at 17:00; none",
                     "Schedule Dentist every year on 07-15 at 7 AM; at start",
                     "Schedule Dentist in 10 minutes; at start",
                     "Please book Dentist every Friday at 4:30 PM",
                     "Schedule Dentist tomorrow from 5 PM to 6 PM",
                     "Add Dentist daily at 6 AM"):
            with self.subTest(text=text):
                self.send(LUNAR_REQUEST)
                self.assert_civil_preview(self.send(text))
        self.assert_unapproved()

    def test_civil_alias_uses_its_own_values_and_ends_the_lunar_question(self):
        self.send(LUNAR_REQUEST)
        answer = self.send("Schedule Dentist each Friday at 17:00; at start")
        self.assert_civil_preview(answer)
        self.assertEqual(self.statements("beta.ui_draft(")[0][3:7],
                         ("Dentist", "weekly", date(2026, 12, 4), time(17)))
        self.send("automatic", interpret=False)
        self.assertEqual(self.statements("ui_draft_generic_lunar"), [])
        self.assert_unapproved()

    def test_civil_date_word_inside_lunar_title_is_a_continuation(self):
        self.assertIn("What activity", self.send("Remind me every Krishna Dashami at 7 AM")["text"])
        self.assertIn("first occurrence",
                      self.send("Schedule Record the Today Show on Krishna Dashami")["text"])
        intent = self.review.pending_lunar_natural[1]
        self.assertEqual((intent.title, intent.frequency, intent.clock),
                         ("record the today show", "monthly", "07:00"))
        answer = self.send("automatic")
        self.assertIn("record the today show · lunar recurrence", answer["text"])
        self.assertIn("07:00 AM", answer["text"])
        self.assert_unapproved()

    def test_civil_request_with_unusable_values_is_not_merged(self):
        for text in ("Schedule Dentist on 2026-02-30 at 17:00",
                     "Schedule Dentist tomorrow at 5 PM please"):
            with self.subTest(text=text):
                self.send(LUNAR_REQUEST)
                self.send(text, interpret=False)
                self.assertIsNone(self.review.pending_lunar_natural)
        self.assertEqual(self.statements("ui_draft"), [])
        self.assert_unapproved()

    def test_invalid_civil_range_gets_its_own_clarification(self):
        for text in ("Schedule Dentist tomorrow from 5 PM to 4 PM; automatic",
                     "Add Dentist each Friday from 17:00 to 25:00; automatic",
                     "Schedule Dentist each Friday at 17:00 for 25 hours; automatic"):
            with self.subTest(text=text):
                self.send(LUNAR_REQUEST)
                answer = self.send(text, interpret=False)["text"]
                self.assertRegex(answer, "overnight appointment|valid time|duration from one minute")
                self.assertIsNone(self.review.pending_lunar_natural)
                self.send("automatic", interpret=False)
                self.assertEqual(self.statements("ui_draft"), [])
        self.assert_unapproved()

    def assert_superseded(self, text, reply=None):
        self.send(LUNAR_REQUEST)
        answer = self.send(text, interpret=False)["text"]
        if reply:
            self.assertEqual(answer, reply)
        self.assertNotIn("lunar recurrence", answer)
        self.assertIsNone(self.review.pending_lunar_natural)
        self.send("automatic", interpret=False)
        self.assertEqual(self.statements("ui_draft"), [])

    def test_civil_range_with_trailing_words_gets_civil_clarification(self):
        self.assert_superseded("Schedule Dentist tomorrow from 5 PM to 6 PM please; automatic",
                               "Use a daily or weekly rule, every year on MM-DD, on YYYY-MM-DD, "
                               "or an explicit annual lunar rule.")
        self.assert_unapproved()

    def test_adjacent_trailing_word_forms_are_not_merged(self):
        for text in ("Please book Dentist today from 5 PM to 6 PM please; automatic",
                     "Add Dentist each Friday from 17:00 to 18:00 please; automatic",
                     "Schedule Dentist on 2026-12-05 from 5 PM to 4 PM thanks; automatic",
                     "Schedule Dentist each Friday at 17:00 please; automatic",
                     "Schedule Dentist each Friday at 17:00 for 1 hour please; automatic",
                     "Schedule Dentist in 200 hours please; automatic"):
            with self.subTest(text=text):
                self.assert_superseded(text)
        self.assert_unapproved()

    def test_misplaced_word_before_range_gets_civil_clarification(self):
        self.assert_superseded("Schedule Dentist tomorrow please from 5 PM to 6 PM; automatic",
                               "Use a daily or weekly rule, every year on MM-DD, on YYYY-MM-DD, "
                               "or an explicit annual lunar rule.")
        self.assert_unapproved()

    def test_adjacent_malformed_ranges_are_not_merged(self):
        for text in ("Please book Dentist today please from 5 PM to 6 PM; automatic",
                     "Add Dentist each Friday from 17:00 until 18:00; automatic",
                     "Schedule Dentist tomorrow from 5 PM please to 6 PM; automatic",
                     "Schedule Dentist tomorrow from 5 to 6 PM; automatic",
                     "Schedule Dentist tomorrow 5 PM - 6 PM; automatic",
                     "Schedule Dentist tomorrow between 5 PM and 6 PM; automatic"):
            with self.subTest(text=text):
                self.assert_superseded(text)
        self.assert_unapproved()

    def test_relative_time_words_inside_lunar_title_are_a_continuation(self):
        self.assertIn("What activity", self.send("Remind me every Krishna Dashami at 7 AM")["text"])
        answer = self.send("Schedule Sign in 10 minutes early on that day; automatic")["text"]
        self.assertIn("sign in 10 minutes early · lunar recurrence", answer)
        self.assertIn("07:00 AM", answer)
        self.assert_unapproved()

    def assert_titled_continuation(self, text, title, clock="07:00 AM"):
        self.review.pending_lunar_natural = None
        self.calls.clear()
        self.assertIn("What activity", self.send("Remind me every Krishna Dashami at 7 AM")["text"])
        answer = self.send(text, interpret=False)["text"]
        self.assertIn(title + " · lunar recurrence", answer)
        self.assertIn(clock, answer)
        self.assertEqual(self.statements("ui_draft(") + self.statements("ui_draft_v2"), [])

    def test_range_inside_lunar_title_is_a_continuation(self):
        self.assert_titled_continuation(
            "Schedule Watch the replay from 17:00 to 18:00 on that day; automatic",
            "watch the replay from 17:00 to 18:00")
        self.assert_unapproved()

    def test_adjacent_time_words_inside_dated_lunar_title_are_a_continuation(self):
        for title, reference in (("Watch the replay from 5 PM to 6 PM", "on that day"),
                                 ("Review the 5 PM - 6 PM log", "on this date"),
                                 ("Watch the 9 PM news", "on the same day"),
                                 ("Replay today at about 5 PM", "on that day"),
                                 ("Recap tomorrow for 2 people", "on that date"),
                                 ("Sort daily from 25:00 to 26:00", "on that day"),
                                 ("Watch the replay from 17:00 to 18:00", "on that tithi"),
                                 ("Watch the replay", "on the same tithi")):
            with self.subTest(title=title, reference=reference):
                self.assert_titled_continuation(f"Schedule {title} {reference}; automatic", title.casefold())
        self.assert_unapproved()

    def test_time_after_the_date_reference_still_changes_the_clock(self):
        self.assert_titled_continuation("Schedule Watch the 9 PM news on that day at 8 AM; automatic",
                                        "watch the 9 pm news", "08:00 AM")
        self.assert_unapproved()

    def assert_complete_civil_wins(self, text, title, frequency, day):
        self.calls.clear()
        self.send(LUNAR_REQUEST)
        self.assert_civil_preview(self.send(text, interpret=False), title)
        self.assertEqual(self.statements("beta.ui_draft(")[0][3:7], (title, frequency, day, time(17)))
        self.assertIsNone(self.review.pending_lunar_natural)
        self.send("automatic", interpret=False)
        self.assertEqual(self.statements("ui_draft_generic_lunar"), [])

    def test_date_reference_inside_complete_civil_title_is_a_fresh_request(self):
        self.assert_complete_civil_wins("Schedule Report on that day tomorrow at 5 PM; at start",
                                        "Report on that day", "once", date(2026, 11, 30))
        self.assert_unapproved()

    def test_adjacent_complete_civil_titles_with_date_reference_are_fresh(self):
        for text, title, frequency, day in (
                ("Schedule Notes on this date each Friday at 17:00; none", "Notes on this date",
                 "weekly", date(2026, 12, 4)),
                ("Add Recap on the same day on 2026-12-05 at 5 PM", "Recap on the same day",
                 "once", date(2026, 12, 5))):
            with self.subTest(text=text):
                self.assert_complete_civil_wins(text, title, frequency, day)
        self.assert_unapproved()

    def assert_civil_time_question(self, text):
        self.send(LUNAR_REQUEST)
        self.assertIn("What time should it start", self.send(text, interpret=False)["text"])
        self.assertIsNone(self.review.pending_lunar_natural)
        self.send("automatic", interpret=False)
        self.assertEqual(self.statements("ui_draft"), [])

    def test_date_reference_inside_untimed_civil_title_asks_for_its_time(self):
        self.assert_civil_time_question("Schedule Report on that day tomorrow")
        self.assert_unapproved()

    def test_adjacent_untimed_civil_titles_with_date_reference_ask_for_time(self):
        for text in ("Please book Notes on this date daily",
                     "Add Recap on the same day on 2026-12-05",
                     "Create Notes on that tithi every Friday.",
                     "Schedule Report on Krishna paksha today"):
            with self.subTest(text=text):
                self.assert_civil_time_question(text)
        self.assert_unapproved()

    def test_range_inside_title_with_named_paksha_is_a_continuation(self):
        self.assert_titled_continuation(
            "Schedule Watch the replay from 17:00 to 18:00 on Krishna paksha; automatic",
            "watch the replay from 17:00 to 18:00")
        self.assert_unapproved()

    def test_adjacent_time_words_inside_paksha_title_are_a_continuation(self):
        for title, reference in (("Watch the replay from 5 PM to 6 PM", "on Krishna paksha"),
                                 ("Review the 5 PM - 6 PM log", "on the Krishna paksha"),
                                 ("Replay today at about 5 PM", "on कृष्ण paksha")):
            with self.subTest(title=title, reference=reference):
                self.assert_titled_continuation(f"Schedule {title} {reference}; automatic", title.casefold())
        self.assert_unapproved()

    def assert_title_answers_question(self, text, title):
        self.review.pending_lunar_natural = None
        self.assertIn("What activity", self.send("Remind me every Krishna Dashami at 7 AM")["text"])
        original = self.review.pending_lunar_natural[1]
        self.assertIn("first occurrence", self.send(text, interpret=False)["text"])
        intent = self.review.pending_lunar_natural[1]
        self.assertEqual((intent.title, intent.tithi, intent.paksha, intent.clock),
                         (title, original.tithi, original.paksha, "07:00"))
        answer = self.send("automatic")["text"]
        self.assertIn(title + " · lunar recurrence", answer)
        self.assertIn("07:00 AM", answer)
        self.assertEqual(self.statements("beta.ui_draft(") + self.statements("ui_draft_v2"), [])

    def test_civil_looking_words_inside_recurring_title_reply_are_a_continuation(self):
        # Existing parser behavior: an untimed reply is kept whole as the activity.
        text = "Schedule the Today Show recap for Mum every month"
        self.assert_title_answers_question(text, text.casefold())
        self.assert_unapproved()

    def test_adjacent_civil_looking_recurring_title_replies_are_continuations(self):
        for text, title in (("Schedule Today at 5 PM recap every month", "today at 5 pm recap"),
                            ("Schedule the 5 PM - 6 PM log every month", "the 5 pm - 6 pm log")):
            with self.subTest(text=text):
                self.assert_title_answers_question(text, title)
        self.assert_unapproved()

    def test_civil_date_after_title_reference_with_malformed_time_is_civil(self):
        text = "Schedule Report on that day tomorrow at about 5 PM; automatic"
        civil = self.send(text, interpret=False)["text"]  # with nothing pending
        self.assert_superseded(text, civil)
        self.assert_unapproved()

    def test_distinct_civil_selector_wins_over_title_words(self):
        for title in ("Report on that day", "Notes on Krishna", "Recap on Krishna paksha",
                      "Log from 5 PM to 6 PM"):
            for field in ("tomorrow at about 5 PM", "daily at 25:99", "each Friday from noon",
                          "on 2026-12-05 at half past five", "today 5 to 6 PM",
                          "tomorrow morning at five"):
                with self.subTest(title=title, field=field):
                    self.assert_superseded(f"Schedule {title} {field}; automatic")
        self.assert_superseded("Schedule Report on that day in 200 hours; automatic",
                               "Use a relative time from one minute to seven days.")
        self.assert_unapproved()

    def test_distinct_civil_selector_without_cadence_wins_while_title_is_open(self):
        self.send("Remind me every Krishna Dashami at 7 AM")
        self.send("Schedule Dentist tomorrow at about 5 PM", interpret=False)
        self.assertIsNone(self.review.pending_lunar_natural)
        self.send("automatic", interpret=False)
        self.assertEqual(self.statements("ui_draft"), [])
        self.assert_unapproved()

    def test_date_after_time_civil_request_does_not_consume_lunar_question(self):
        text = "Schedule Dentist at 5 PM tomorrow; automatic"
        civil = self.send(text, interpret=False)["text"]  # with nothing pending
        self.assert_superseded(text, civil)
        self.assert_unapproved()

    def test_adjacent_date_after_time_forms_are_not_merged(self):
        for text in ("Please book Dentist at 17:00 tomorrow; automatic",
                     "Add Dentist at about 5 PM today; automatic",
                     "Create Dentist at 5 each Friday; automatic",
                     "Schedule Dentist at noon on Friday; automatic",
                     "Schedule Dentist 5 PM on 2026-12-05.; automatic",
                     "Schedule Dentist at 5 PM daily please; automatic",
                     "Schedule Report on that day at 5 PM tomorrow; automatic"):
            with self.subTest(text=text):
                self.assert_superseded(text)
        self.assert_unapproved()

    def test_unsupported_civil_wording_does_not_borrow_lunar_state(self):
        text = "Schedule Dentist at 5:00 PM sometime tomorrow"
        civil = self.send(text, interpret=False)["text"]  # with nothing pending
        self.assert_superseded(text, civil)
        self.assert_unapproved()

    def test_adjacent_separated_date_and_time_wording_is_not_merged(self):
        for text in ("Please book Dentist at 17:00 maybe tomorrow",
                     "Add Dentist 5:00 PM ideally each Friday",
                     "Schedule Dentist at 5:00 PM sometime tomorrow; automatic",
                     "Schedule Dentist at five sometime tomorrow; automatic",
                     "Schedule Dentist tomorrow sharp at 5; automatic",
                     "Schedule Dentist daily, ideally 17:00; automatic",
                     "Schedule Report on that day at 5:00 PM sometime tomorrow; automatic"):
            with self.subTest(text=text):
                self.assert_superseded(text)
        self.assert_unapproved()

    def test_politeness_after_paksha_keeps_title_continuation(self):
        self.assert_title_answers_question(
            "Schedule Watch the replay from 17:00 to 18:00 on Krishna please",
            "watch the replay from 17:00 to 18:00")
        self.assert_unapproved()

    def test_adjacent_politeness_after_lunar_reference_is_a_continuation(self):
        for reference in ("on Krishna pls", "on the Krishna kindly", "on Krishna thanks.",
                          "on Krishna thank you", "on Krishna, please", "on Krishna please thanks",
                          "on Krishna paksha please", "on that day please"):
            with self.subTest(reference=reference):
                self.assert_titled_continuation(
                    f"Schedule Watch the replay from 17:00 to 18:00 {reference}; automatic",
                    "watch the replay from 17:00 to 18:00")
        self.assert_unapproved()

    def test_friday_news_recurring_title_reply_is_a_continuation(self):
        self.assert_title_answers_question("Schedule the Friday at 7 AM news every month",
                                           "the friday at 7 am news")
        self.assert_unapproved()

    def test_adjacent_selector_words_inside_recurring_title_replies_are_continuations(self):
        for text, title in (("Schedule the 5 PM today recap every month", "the 5 pm today recap"),
                            ("Schedule my daily at 6 AM log every month", "my daily at 6 am log"),
                            ("Schedule the tomorrow 5 PM preview every month", "the tomorrow 5 pm preview")):
            with self.subTest(text=text):
                self.assert_title_answers_question(text, title)
        self.assert_unapproved()

    def test_range_inside_title_with_bare_paksha_is_a_continuation(self):
        title = "watch the replay from 17:00 to 18:00"
        text = "Schedule Watch the replay from 17:00 to 18:00 on Krishna"
        self.assert_title_answers_question(text, title)
        self.assert_titled_continuation(text + "; automatic", title)
        self.assert_unapproved()

    def test_bare_paksha_continuation_keeps_recurrence_and_clock(self):
        self.send("Remind me every Krishna Dashami at 7 AM")
        self.send("Schedule Watch the 9 PM news on Krishna", interpret=False)
        intent = self.review.pending_lunar_natural[1]
        self.assertEqual((intent.title, intent.frequency, intent.tithi, intent.paksha, intent.clock),
                         ("watch the 9 pm news", "monthly", 10, "krishna", "07:00"))
        self.assert_unapproved()

    def test_title_words_before_lunar_reference_are_not_civil_fields(self):
        for title in ("Watch the 9 PM news", "Replay today at about 5 PM",
                      "Sort daily from 25:00 to 26:00", "Recap tomorrow for 2 people",
                      "Sign in 10 minutes early", "Watch the replay from 17:00 to 18:00"):
            for reference in ("on Krishna", "on the Krishna", "on कृष्ण", "on कृष्ण पक्ष",
                              "on Krishna paksh", "on that day"):
                with self.subTest(title=title, reference=reference):
                    self.assert_titled_continuation(f"Schedule {title} {reference}; automatic",
                                                    title.casefold())
        self.assert_unapproved()

    def test_time_after_bare_paksha_still_changes_the_clock(self):
        self.assert_titled_continuation("Schedule Watch the 9 PM news on Krishna at 8 AM; automatic",
                                        "watch the 9 pm news", "08:00 AM")
        self.assert_unapproved()

    def test_paksha_word_that_is_only_part_of_a_name_is_not_a_reference(self):
        self.assert_superseded("Schedule Visit on Krishna Road from 5 PM to 6 PM; automatic")
        self.assert_unapproved()

    def test_invalid_civil_clock_expression_gets_civil_validation(self):
        text = "Schedule Dentist tomorrow at about 5 PM; automatic"
        civil = self.send(text, interpret=False)["text"]  # with nothing pending
        self.assert_superseded(text, civil)
        self.assert_unapproved()

    def test_civil_selector_with_any_field_content_is_not_merged(self):
        for text in ("Schedule Dentist today at around 5 PM; automatic",
                     "Please book Dentist tomorrow at five; automatic",
                     "Add Dentist each Friday at noon; automatic",
                     "Create Dentist every day at 5ish; automatic",
                     "Schedule Dentist daily at 25:99; automatic",
                     "Schedule Dentist friday about 5 PM; automatic",
                     "Schedule Dentist on 2026-12-05 at half past five; automatic",
                     "Schedule Dentist every year on 07-15 at about 7 AM; automatic",
                     "Schedule Dentist tomorrow for a while; automatic",
                     "Schedule Dentist each Friday lasting two hours; automatic",
                     "Schedule Dentist tomorrow from noon; automatic",
                     "Schedule Dentist each Friday please at 17:00; automatic",
                     "Schedule Dentist tomorrow at about 5 PM every month; automatic"):  # approval open
            with self.subTest(text=text):
                self.assert_superseded(text)
        self.assert_unapproved()

    def test_explicit_clock_in_title_reply_changes_the_start(self):
        self.assert_titled_continuation("Schedule Yoga at 8 AM on Krishna Dashami every month; automatic",
                                        "yoga at 8 am", "08:00 AM")
        self.assert_unapproved()

    def test_reminder_wording_after_title_clock_keeps_start_and_offset(self):
        self.send("Remind me every Krishna Dashami at 7 AM")
        answer = self.send("Schedule Yoga at 8 AM, remind me 10 minutes before on Krishna Dashami "
                           "every month; automatic", interpret=False)["text"]
        self.assertIn("lunar recurrence", answer)
        self.assertIn("08:00 AM", answer)
        self.assertNotIn("07:00", answer)
        draft = self.statements("ui_draft_generic_lunar")
        self.assertEqual(len(draft), 1)
        self.assertEqual(draft[0][6], time(8))
        self.assertIn([10], [part for part in draft[0] if isinstance(part, (list, tuple))])
        self.assert_unapproved()

    def test_relative_civil_time_before_lunar_reference_revives_nothing(self):
        self.send("Remind me every Krishna Dashami at 7 AM")
        answer = self.send("Schedule Dentist in 10 minutes on that tithi; automatic", interpret=False)["text"]
        self.assertIn("Nothing was drafted", answer)
        self.assertIsNone(self.review.pending_lunar_natural)
        self.send("automatic", interpret=False)
        self.assertEqual(self.statements("ui_draft"), [])
        self.assert_unapproved()

    def test_adjacent_clock_fields_closing_the_title_change_the_start(self):
        for title, anchor in (("Yoga 8 AM", "on Krishna Dashami every month"),
                              ("Yoga at 8:00 AM", "on that day"),
                              ("Yoga at 8 AM please", "on Krishna"),
                              ("Yoga at 8 AM sharp,", "on that day"),
                              ("Yoga at 8 AM", "every month"),
                              ("Watch the 9 PM news at 8 AM", "on that day")):
            with self.subTest(title=title, anchor=anchor):
                self.review.pending_lunar_natural = None
                self.send("Remind me every Krishna Dashami at 7 AM")
                answer = self.send(f"Schedule {title} {anchor}; automatic", interpret=False)["text"]
                self.assertIn("lunar recurrence", answer)
                self.assertIn("08:00 AM", answer)
        self.assert_unapproved()

    def test_invalid_clock_closing_the_title_is_rejected(self):
        for text in ("Schedule Yoga at 25 PM on Krishna Dashami every month; automatic",
                     "Schedule Yoga 25 PM on that day; automatic",
                     "Schedule Yoga at 25 PM every month; automatic"):
            with self.subTest(text=text):
                self.send("Remind me every Krishna Dashami at 7 AM")
                self.assertEqual(self.send(text, interpret=False)["text"], "Give a valid AM/PM time.")
                self.assertIsNone(self.review.pending_lunar_natural)
                self.send("automatic", interpret=False)
                self.assertEqual(self.statements("ui_draft"), [])
        self.assert_unapproved()

    def assert_conflict(self, text):
        self.send("Remind me every Krishna Dashami at 7 AM")
        answer = self.send(text, interpret=False)["text"]
        self.assertIn("Nothing was drafted", answer)
        self.assertIsNone(self.review.pending_lunar_natural)
        self.send("automatic", interpret=False)
        self.assertEqual(self.statements("ui_draft"), [])

    def test_civil_date_with_lunar_cadence_asks_for_restatement(self):
        self.assert_conflict("Schedule Dentist tomorrow at about 5 PM every month; automatic")
        self.assert_unapproved()

    def test_adjacent_conflicting_civil_and_lunar_cues_ask_for_restatement(self):
        for text in ("Schedule Dentist tomorrow at 5 PM every month; automatic",
                     "Please book Dentist at 5 PM tomorrow monthly",
                     "Add Dentist each Friday at noon every year",
                     "Create Dentist daily at 25:99 every month please",
                     "Schedule Dentist tomorrow every month",
                     "Schedule Dentist tomorrow morning at five every month",
                     "Schedule Dentist on 2026-12-05 from 5 PM to 6 PM annually",
                     "Schedule Dentist in 10 minutes every month",
                     "Schedule Dentist every month tomorrow at 5 PM",
                     "Schedule Dentist tomorrow at 5 PM on Krishna Dashami every month",
                     "Schedule Dentist tomorrow at 5 PM on Krishna Dashami",
                     "Dentist tomorrow at 5 PM every month"):
            with self.subTest(text=text):
                self.assert_conflict(text)
        self.assert_unapproved()

    def assert_same_civil_request(self, text, title, frequency, day):
        drafts = []
        for question_open in (False, True):
            self.calls.clear()
            self.review.pending_lunar_natural = None
            if question_open:
                self.assertIn("What activity", self.send("Remind me every Krishna Dashami at 7 AM")["text"])
            self.assert_civil_preview(self.send(text, interpret=False), title)
            drafts.append(self.statements("beta.ui_draft(")[0][3:7])
            self.assertIsNone(self.review.pending_lunar_natural)
        self.assertEqual(drafts, [(title, frequency, day, time(17))] * 2)
        self.send("automatic", interpret=False)
        self.assertEqual(self.statements("ui_draft_generic_lunar"), [])

    def test_civil_title_with_cadence_word_before_date_is_unaffected_by_question(self):
        self.assert_same_civil_request("Schedule Read The Monthly tomorrow at 5 PM",
                                       "Read The Monthly", "once", date(2026, 11, 30))
        self.assert_unapproved()

    def test_adjacent_civil_titles_with_cadence_words_are_unaffected_by_question(self):
        for text, title, frequency, day in (
                ("Schedule Read The Monthly today at 5 PM; none", "Read The Monthly",
                 "once", date(2026, 11, 29)),
                ("Schedule Read The Monthly each Friday at 17:00; none", "Read The Monthly",
                 "weekly", date(2026, 12, 4)),
                ("Schedule Read The Monthly on 2026-12-05 at 5 PM", "Read The Monthly",
                 "once", date(2026, 12, 5))):
            with self.subTest(text=text):
                self.assert_same_civil_request(text, title, frequency, day)
        self.assert_unapproved()

    def test_explicit_clock_before_duration_changes_the_start(self):
        self.send("Remind me every Krishna Dashami at 7 AM")
        answer = self.send("Schedule Yoga at 8 AM for 1 hour on Krishna Dashami every month; automatic",
                           interpret=False)["text"]
        self.assertIn("yoga at 8 am for 1 hour · lunar recurrence", answer)
        self.assertIn("08:00 AM", answer)
        self.assertNotIn("07:00 AM", answer)
        draft = self.statements("ui_draft_generic_lunar")[0]
        self.assertEqual((draft[6], draft[8]), (time(8), 60))
        self.assert_unapproved()

    def test_adjacent_clock_and_duration_forms_change_the_start(self):
        for title, anchor in (("Yoga 8 AM for 1 hour", "on Krishna Dashami every month"),
                              ("Yoga at 8 AM, for 30 minutes please", "on that day"),
                              ("Yoga at 8 AM for one hour", "every month"),
                              ("Yoga at 8:00 AM lasting 90 mins", "on Krishna"),
                              ("Yoga at 8 AM for 1000 minutes", "on that day")):
            with self.subTest(title=title, anchor=anchor):
                self.review.pending_lunar_natural = None
                self.send("Remind me every Krishna Dashami at 7 AM")
                answer = self.send(f"Schedule {title} {anchor}; automatic", interpret=False)["text"]
                self.assertIn("lunar recurrence", answer)
                self.assertIn("08:00 AM", answer)
                self.assertNotIn("07:00 AM", answer)
        self.assert_unapproved()

    def test_invalid_clock_before_duration_is_rejected(self):
        for anchor in ("on Krishna Dashami every month", "on that day", "every month"):
            with self.subTest(anchor=anchor):
                self.send("Remind me every Krishna Dashami at 7 AM")
                answer = self.send(f"Schedule Yoga at 25 PM for 1 hour {anchor}; automatic", interpret=False)
                self.assertEqual(answer["text"], "Give a valid AM/PM time.")
                self.assertIsNone(self.review.pending_lunar_natural)
                self.send("automatic", interpret=False)
                self.assertEqual(self.statements("ui_draft"), [])
        self.assert_unapproved()

    def test_conflicting_question_leaves_title_question_open(self):
        self.send("Remind me every Krishna Dashami at 7 AM")
        pending = self.review.pending_lunar_natural
        self.send("Schedule Dentist tomorrow at 5 PM every month?", interpret=False)
        self.assertEqual(self.review.pending_lunar_natural, pending)
        self.assert_unapproved()

    def test_unsupported_phrasing_keeps_its_previous_route(self):
        for text in ("Remind me to call tomorrow at about 5 PM",
                     "Set up Dentist tomorrow at about 5 PM",
                     "Schedule Dentist next week at about 5 PM"):
            with self.subTest(text=text):
                self.send(LUNAR_REQUEST)
                self.send(text, interpret=False)
                self.assertEqual(self.review.pending_lunar_natural[1].title, "yoga")
                self.assertIn("yoga · lunar recurrence", self.send("automatic")["text"])
        self.assert_unapproved()

    def test_out_of_range_relative_time_gets_civil_validation_reply(self):
        self.assert_superseded("Schedule Dentist in 200 hours; automatic",
                               "Use a relative time from one minute to seven days.")
        self.assert_unapproved()

    def test_adjacent_relative_time_forms_are_not_merged(self):
        invalid = "Use a relative time from one minute to seven days."
        for text, reply in (("Schedule Dentist in 0 minutes; automatic", invalid),
                            ("Schedule Dentist in 169 hours", invalid),
                            ("Schedule Dentist for 1 hour in 200 hours; automatic", invalid),
                            ("Please book Dentist in 200 hours; automatic", None),
                            ("Add Dentist in 200 hours; automatic", None),
                            ("Schedule Dentist in 200 hours for 1 hour; automatic", None),
                            ("Schedule Dentist in 10 minutes for 1 hour; automatic", None),
                            ("Schedule Dentist in 200 hours.; automatic", None)):
            with self.subTest(text=text):
                self.assert_superseded(text, reply)
        self.assert_unapproved()

    def test_out_of_range_relative_time_ends_the_clock_question(self):
        self.ask_time()
        self.assertIn("relative time", self.send("Schedule Dentist in 200 hours", interpret=False)["text"])
        self.send("5AM", interpret=False)
        self.assertEqual(self.statements("ui_draft"), [])
        self.assert_unapproved()

    def test_scheduling_question_leaves_lunar_question_unchanged(self):
        for text in ("Schedule Dentist tomorrow at 5 PM?",
                     "Schedule Dentist in 200 hours; automatic?",
                     "Schedule Dentist tomorrow at 5 PM; automatic?",
                     "Schedule Dentist each Friday at 17:00?",
                     "Can you schedule Dentist tomorrow at 5 PM"):
            with self.subTest(text=text):
                self.send(LUNAR_REQUEST)
                pending = self.review.pending_lunar_natural
                self.assertIn("state explicitly", self.send(text, interpret=False)["text"])
                self.assertEqual(self.review.pending_lunar_natural, pending)
                self.assertEqual(self.statements("ui_draft"), [])
                answer = self.send("automatic")["text"]
                self.assertIn("yoga · lunar recurrence", answer)
                self.assertIn("07:00 AM", answer)
                self.calls.clear()
        self.assert_unapproved()

    def test_scheduling_question_leaves_clock_question_open(self):
        self.ask_time()
        self.assertIn("state explicitly", self.send(CIVIL_REQUEST + "?", interpret=False)["text"])
        self.assertEqual(self.statements("ui_draft"), [])
        self.assertIn("2026 only", self.send("5AM")["text"])
        self.assert_unapproved()

    def test_hinglish_civil_request_is_a_fresh_request(self):
        self.send(LUNAR_REQUEST)
        self.assert_civil_preview(self.send("aaj shaam 6 baje Dentist schedule karo"))

    def test_incomplete_civil_request_gets_its_own_question(self):
        self.send(LUNAR_REQUEST)
        self.assertIn("What time should it start", self.send("Schedule Dentist tomorrow")["text"])
        self.assert_unapproved()

    def test_stale_lunar_answer_cannot_resume_after_fresh_request(self):
        self.send(LUNAR_REQUEST)
        self.send(CIVIL_REQUEST)
        self.send("automatic", interpret=False)
        self.assertEqual(self.statements("ui_draft_generic_lunar"), [])
        self.assert_unapproved()

    def test_stale_clock_question_cannot_resume_after_fresh_request(self):
        self.ask_time()
        self.assert_civil_preview(self.send(CIVIL_REQUEST))
        self.send("5AM", interpret=False)
        self.assertEqual(self.statements("ui_draft_lunar("), [])
        self.assert_unapproved()

    def test_looked_up_panchang_basis_survives_a_fresh_request(self):
        self.ask_time()
        self.send(CIVIL_REQUEST)
        self.assertIn("2026 only", self.send("Remind me on this tithi this year at 5 AM")["text"])
        self.assert_unapproved()

    def test_fresh_replacement_is_not_merged_into_lunar_question(self):
        self.send(LUNAR_REQUEST)
        self.review.rule_edit = (NOW.timestamp() + 300, uuid4(), 1)
        self.assertIn("Replace Existing walk",
                      self.send("Replace with Schedule Dentist tomorrow at 7 AM; none")["text"])
        self.assertEqual(self.statements("ui_draft_generic_lunar"), [])
        self.assert_unapproved()

    def test_genuine_lunar_continuation_keeps_original_values(self):
        self.send(LUNAR_REQUEST)
        answer = self.send("automatic")
        self.assertIn("yoga · lunar recurrence", answer["text"])
        self.assertIn("07:00 AM", answer["text"])
        self.assert_unapproved()

    def test_multi_turn_continuation_may_start_with_schedule(self):
        self.assertIn("Which Paksha", self.send("Schedule yoga on Dashami at 7 AM yearly")["text"])
        self.assertIn("Which lunar month", self.send("Schedule it for krishna paksha")["text"])
        self.assertIn("first occurrence", self.send("Margashirsha")["text"])
        self.assertIn("yoga · lunar recurrence", self.send("first")["text"])
        self.assert_unapproved()

    def test_genuine_clock_continuation(self):
        self.ask_time()
        self.assertIn("2026 only", self.send("5AM")["text"])
        self.assert_unapproved()

    def test_abort_clears_lunar_question_and_keeps_saved_rules(self):
        self.send(LUNAR_REQUEST)
        self.assertIn("Cleared the unfinished question", self.send("/abort")["text"])
        self.send("automatic", interpret=False)
        self.assertEqual(self.statements("ui_draft"), [])
        self.assertEqual(self.statements("ui_change"), [])
        self.assert_unapproved()

    def test_abort_clears_clock_question(self):
        self.ask_time()
        self.assertIn("Cleared the unfinished question", self.send("/abort")["text"])
        self.send("5AM", interpret=False)
        self.assertEqual(self.statements("ui_draft"), [])
        self.assert_unapproved()

    def test_repeated_abort_is_harmless(self):
        self.send(LUNAR_REQUEST)
        self.send("/abort")
        for _ in range(2):
            self.assertIn("No unfinished question", self.send("/abort")["text"])
        self.assertEqual(self.statements("ui_draft"), [])
        self.assertEqual(self.statements("ui_change"), [])
        self.assert_unapproved()

    def test_abort_does_not_decide_a_shown_preview(self):
        preview = self.send(CIVIL_REQUEST)
        self.send("/abort")
        self.assertEqual([item["status"] for item in self.proposals.values()], ["pending"])
        self.assert_unapproved()
        self.press(preview)
        self.assertEqual(self.saved, [("Existing walk",), ("Dentist",)])

    def test_help_names_the_abort_command(self):
        self.assertIn("/abort", self.send("/help")["text"])

    def test_unrelated_user_cannot_touch_owner_context(self):
        self.send(LUNAR_REQUEST)
        pending = self.review.pending_lunar_natural
        for text in ("/abort", CIVIL_REQUEST, "automatic"):
            self.assertIsNone(self.send(text, sender=OWNER + 10))
        self.assertEqual(self.review.pending_lunar_natural, pending)
        self.assertEqual(self.statements("ui_draft"), [])
        self.assertIn("yoga · lunar recurrence", self.send("automatic")["text"])

    def test_stale_confirmation_writes_nothing(self):
        preview = self.send(CIVIL_REQUEST)
        proposal = next(iter(self.proposals))
        self.proposals[proposal]["status"] = "expired"  # as the database would report it
        self.press(preview)
        self.assertEqual(self.saved, [("Existing walk",)])
        self.assertEqual(len(self.statements("ui_decide_v2")), 1)

    def test_confirmation_from_another_message_is_denied(self):
        preview = self.send(CIVIL_REQUEST)
        self.press({**preview, "message_id": preview["message_id"] + 50})
        self.assertEqual(self.saved, [("Existing walk",)])

    def test_approved_creation_after_lunar_question_mutates_once(self):
        self.send(LUNAR_REQUEST)
        preview = self.send(CIVIL_REQUEST)
        self.assert_civil_preview(preview)
        self.assert_unapproved()
        self.press(preview)
        self.press(preview)  # redelivered click
        self.assertEqual(self.saved, [("Existing walk",), ("Dentist",)])

    def test_reminder_wording_after_title_clock_keeps_the_clock_and_reminder(self):
        for suffix, offsets in (("10 minutes before", [10]), ("10 minutes before, 1 hour before", [10, 60]),
                                ("10 minutes before, at start", [0, 10])):
            with self.subTest(suffix=suffix):
                self.send("Remind me every Krishna Dashami at 7 AM")
                answer = self.send(f"Schedule Yoga at 8 AM, {suffix} on Krishna Dashami every month; automatic",
                                   interpret=False)["text"]
                self.assertIn("lunar recurrence", answer)
                self.assertIn("08:00 AM", answer)
                self.assertNotIn("07:00 AM", answer)
                draft = self.statements("ui_draft_generic_lunar")[-1]
                self.assertEqual(draft[6], time(8))
                self.assertIn(offsets, [part for part in draft if isinstance(part, (list, tuple))])
        self.assert_unapproved()

    def test_silent_reminder_wording_after_title_clock_keeps_the_clock_and_no_offsets(self):
        for suffix in ("no reminder", "no reminders"):
            with self.subTest(suffix=suffix):
                self.send("Remind me every Krishna Dashami at 7 AM")
                answer = self.send(f"Schedule Yoga at 8 AM, {suffix} on Krishna Dashami every month; automatic",
                                   interpret=False)["text"]
                self.assertIn("lunar recurrence", answer)
                self.assertIn("08:00 AM", answer)
                self.assertNotIn("07:00 AM", answer)
                draft = self.statements("ui_draft_generic_lunar")[-1]
                self.assertEqual(draft[6], time(8))
                self.assertIn([], [part for part in draft if isinstance(part, (list, tuple))])
        self.assert_unapproved()

    def test_civil_date_with_that_tithi_at_the_occurrence_question_is_rejected(self):
        for text in ("Schedule Dentist tomorrow at 5 PM on that tithi; automatic",
                     "Schedule Dentist tomorrow at 5 PM on that tithi"):
            with self.subTest(text=text):
                self.send(LUNAR_REQUEST)
                self.assertIn("first occurrence", self.send("Schedule yoga every Krishna Dashami at 7 AM")["text"])
                answer = self.send(text, interpret=False)["text"]
                self.assertIn("Nothing was drafted", answer)
                self.assertIsNone(self.review.pending_lunar_natural)
                self.send("automatic", interpret=False)
                self.assertEqual(self.statements("ui_draft"), [])
        self.assert_unapproved()

    def test_iso_date_and_other_civil_forms_with_that_tithi_are_rejected(self):
        for text in ("Schedule Dentist on 2026-12-05 at 5 PM on that tithi; automatic",
                     "Schedule Dentist on 2026-12-05 at 17:00 on that tithi; automatic",
                     "Schedule Dentist on 2026-12-05 5:30 PM on that day; automatic",
                     "Schedule Dentist each Friday at 5 PM on that tithi; automatic",
                     "Schedule Dentist daily at 5 PM, please on that tithi; automatic",
                     "Schedule Dentist at 5 PM on 2026-12-05 on that tithi; automatic",
                     "Schedule Dentist on 2026-12-05 at 5 PM on that tithi"):
            with self.subTest(text=text):
                self.send(LUNAR_REQUEST)
                self.assertIn("first occurrence", self.send("Schedule yoga every Krishna Dashami at 7 AM")["text"])
                answer = self.send(text, interpret=False)["text"]
                self.assertIn("Nothing was drafted", answer)
                self.assertIsNone(self.review.pending_lunar_natural)
                self.send("automatic", interpret=False)  # a later answer cannot revive it
                self.assertEqual(self.statements("ui_draft"), [])
                self.assertEqual(self.statements("ui_draft_generic_lunar"), [])
        self.assert_unapproved()

    def test_dated_lunar_continuations_still_work(self):
        for text in ("Schedule Yoga at 8 AM on that tithi; automatic",
                     "Schedule Friday Prayers at 8 AM on that tithi; automatic",
                     "Schedule Report 2026 at 8 AM on that day; automatic"):
            with self.subTest(text=text):
                self.send("Remind me every Krishna Dashami at 7 AM")
                answer = self.send(text, interpret=False)["text"]
                self.assertIn("lunar recurrence", answer)
                self.assertIn("08:00 AM", answer)
        self.assert_unapproved()

    def test_at_start_after_title_clock_keeps_the_clock_and_zero_offset(self):
        for suffix in ("at start", "at start, please", "10 minutes before, at start"):
            with self.subTest(suffix=suffix):
                self.send("Remind me every Krishna Dashami at 7 AM")
                answer = self.send(f"Schedule Yoga at 8 AM, {suffix} on Krishna Dashami every month; automatic",
                                   interpret=False)["text"]
                self.assertIn("lunar recurrence", answer)
                self.assertIn("08:00 AM", answer)
                self.assertNotIn("07:00 AM", answer)
                draft = self.statements("ui_draft_generic_lunar")[-1]
                self.assertEqual(draft[6], time(8))
                offsets = [part for part in draft if isinstance(part, (list, tuple))]
                self.assertTrue([0] in offsets or [0, 10] in offsets, offsets)
        self.assert_unapproved()

    def test_dated_lunar_continuation_without_civil_date_still_works(self):
        self.send("Remind me every Krishna Dashami at 7 AM")
        answer = self.send("Schedule Yoga at 8 AM on that tithi; automatic", interpret=False)["text"]
        self.assertIn("lunar recurrence", answer)
        self.assertIn("08:00 AM", answer)
        self.assert_unapproved()

    def test_invalid_clock_before_reminder_wording_is_rejected(self):
        self.send("Remind me every Krishna Dashami at 7 AM")
        answer = self.send("Schedule Yoga at 25 PM, 10 minutes before on Krishna Dashami every month; automatic",
                           interpret=False)
        self.assertEqual(answer["text"], "Give a valid AM/PM time.")
        self.assertIsNone(self.review.pending_lunar_natural)
        self.send("automatic", interpret=False)
        self.assertEqual(self.statements("ui_draft"), [])
        self.assert_unapproved()

    def test_quoted_title_with_lunar_words_is_the_same_civil_request_with_or_without_a_question(self):
        text = 'Schedule "Review Friday 5 PM on that day" each Monday at 6 PM'
        alone = self.send(text, interpret=False)
        self.assertTrue(alone["reply_markup"]["inline_keyboard"])
        self.assertNotIn("lunar", alone["text"].casefold())
        alone_draft = self.statements("ui_draft")[-1][3:7]
        self.calls.clear()
        self.send(LUNAR_REQUEST)
        self.assertIsNotNone(self.review.pending_lunar_natural)
        pending = self.send(text, interpret=False)
        self.assertEqual(pending["text"], alone["text"])
        self.assertEqual(self.statements("ui_draft")[-1][3:7], alone_draft)
        self.assertIsNone(self.review.pending_lunar_natural)
        self.assert_unapproved()

    def test_civil_date_and_range_with_that_tithi_at_the_occurrence_question_is_rejected(self):
        for text in ("Schedule Dentist tomorrow from 5 PM to 6 PM on that tithi; automatic",
                     "Schedule Dentist tomorrow from 5 PM to 6 PM on that tithi",
                     "Schedule Dentist tomorrow 5 PM - 6 PM on that day; automatic"):
            with self.subTest(text=text):
                self.send(LUNAR_REQUEST)
                self.assertIn("first occurrence", self.send("Schedule yoga every Krishna Dashami at 7 AM")["text"])
                answer = self.send(text, interpret=False)["text"]
                self.assertNotIn("lunar recurrence", answer)
                self.assertIsNone(self.review.pending_lunar_natural)
                self.send("automatic", interpret=False)
                self.assertEqual(self.statements("ui_draft"), [])
                self.assertEqual(self.statements("ui_draft_generic_lunar"), [])
        self.assert_unapproved()

    def test_silent_reminder_hindi_wording_after_title_clock_keeps_the_clock(self):
        for suffix in ("बिना याद",):
            with self.subTest(suffix=suffix):
                self.send("Remind me every Krishna Dashami at 7 AM")
                answer = self.send(f"Schedule Yoga at 8 AM, {suffix} on Krishna Dashami every month; automatic",
                                   interpret=False)["text"]
                self.assertIn("08:00 AM", answer)
                self.assertNotIn("07:00 AM", answer)
                draft = self.statements("ui_draft_generic_lunar")[-1]
                self.assertEqual(draft[6], time(8))
                self.assertIn([], [part for part in draft if isinstance(part, (list, tuple))])
        self.assert_unapproved()

    def test_invalid_clock_before_hindi_silent_wording_is_rejected(self):
        self.send("Remind me every Krishna Dashami at 7 AM")
        answer = self.send("Schedule Yoga at 25 PM, बिना याद on Krishna Dashami every month; automatic",
                           interpret=False)
        self.assertEqual(answer["text"], "Give a valid AM/PM time.")
        self.assertIsNone(self.review.pending_lunar_natural)
        self.send("automatic", interpret=False)
        self.assertEqual(self.statements("ui_draft"), [])
        self.assert_unapproved()

    def test_mixed_cues_at_the_occurrence_question_do_not_inherit_recurrence(self):
        for text in ("Schedule Dentist tomorrow at 5 PM on Krishna Dashami; automatic",
                     "Schedule Dentist tomorrow at 5 PM on Krishna Dashami every month"):
            with self.subTest(text=text):
                self.send(LUNAR_REQUEST)
                self.assertIn("first occurrence", self.review.pending_lunar_natural and
                              self.send("Schedule yoga every Krishna Dashami at 7 AM")["text"])
                answer = self.send(text, interpret=False)["text"]
                self.assertIn("Nothing was drafted", answer)
                self.assertIsNone(self.review.pending_lunar_natural)
                self.send("automatic", interpret=False)
                self.assertEqual(self.statements("ui_draft"), [])
        self.assert_unapproved()
