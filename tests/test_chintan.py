"""Private reflection. Real routing and delivery, with invented messages and a small store."""
from datetime import time
from unittest import TestCase
from unittest.mock import Mock, patch
from uuid import uuid4

import httpx

from dincharya import chintan, daily_notice
from test_language_corpus import report

QUESTION = "What went well today?"


class World(report.World):
    def __init__(self):
        super().__init__()
        self.review.chintan = chintan.Chintan(self.review)
        self.writes = []
        self.review.acknowledge_replay = Mock()
        self.review.record = Mock()
        self.saved = None

    def sql(self, statement, args=()):
        if "beta.reflection_status" in statement:
            return Mock(fetchone=lambda: (time(21, 30), [QUESTION], 3, 1))
        if "beta.change_reflection" in statement:
            self.writes.append(args[2:])
            return Mock(fetchone=lambda: ("saved",))
        if "beta.answer_reflection" in statement:
            self.writes.append(args[2:])
            self.saved = self.saved or args[-1]
            return Mock(fetchone=lambda: (self.saved,))
        return super().sql(statement, args)


class Reflection(TestCase):
    def test_long_prompts_leave_the_last_number_and_privacy_notice_visible(self):
        world = World()
        world.review.chintan.sql = lambda call: (None, ["🌱" * 200] * 10, 0, 0)
        status = world.say("/chintan")["reply"]
        self.assertIn("10. ", status)
        self.assertIn(chintan.PRIVACY, status)
        self.assertLessEqual(len(status.encode("utf-16-le")) // 2, 4096)

    def test_week_and_explicit_questions_only(self):
        world = World()
        summary = world.say("/chintan")["reply"]
        for text in ("9:30 PM IST", "3 of 7", "Not today: 1", "Telegram", "notebook", QUESTION):
            self.assertIn(text, summary)
        for message in ("/chintan My private note about yesterday", "/chintan add", "/chintan add " + "a" * 201,
                        "/chintan time 29:00", "/chintan time 7", "/chintan remove 0", "/chintan remove 2"):
            seen = world.say(message)
            self.assertFalse(seen["buttons"])
            self.assertNotIn("private note about yesterday", seen["reply"])
        self.assertEqual(world.writes, [])

    def test_preview_before_change_and_repeated_press(self):
        for message, action, argument in (
                ("/chintan add What made me smile?", "add", "What made me smile?"),
                ("/chintan add आज क्या अच्छा हुआ?", "add", "आज क्या अच्छा हुआ?"),
                ("/chintan remove 1", "remove", QUESTION),
                ("/chintan time 10:35 pm", "time", "22:35"),
                ("/chintan time 00:00", "time", "00:00"),
                ("/chintan off", "off", None)):
            world = World()
            seen = world.say(message)
            self.assertEqual([b[1] for b in seen["buttons"]], ["Confirm", "Reject"], seen)
            self.assertEqual(world.writes, [])
            button = seen["buttons"][0]
            self.assertIsNone(world.press(button[0], button[2])["error"])
            world.press(button[0], button[2])
            self.assertEqual(world.writes, [(action, argument)])

    def test_never_save_an_answer_as_text(self):
        world = World()
        seen = world.say("/chintan add My next question?")
        _, _, button = seen["buttons"][1]
        world.press(seen["buttons"][1][0], button)
        for message in ("Written", "Not today", "I wrote something yesterday", "/chintan answer diary entry"):
            world.say(message)
        self.assertEqual(world.writes, [])

    def test_presses_use_the_saved_delivery_and_preserve_the_first_choice(self):
        world = World()
        world.press(512, "ch/written")
        world.press(512, "ch/skip")
        self.assertEqual(world.writes, [(512, "written"), (512, "skip")])
        self.assertEqual(world.saved, "written")
        self.assertEqual(world.review.record.call_args.args[1]["reply_markup"], {"inline_keyboard": []})
        self.assertIn("Written", world.review.record.call_args.args[1]["text"])
        for message, data in ((512, "ch/no"), (0, "ch/written"), (512, "ch/written/more")):
            world.press(message, data)
        self.assertEqual(len(world.writes), 2)

    def test_prompt_press_must_be_in_the_owner_chat_and_sent_by_the_bot(self):
        world = World()
        review = world.review
        query = {"data": "ch/written", "from": {"id": review.owner, "is_bot": False}}
        message = {"message_id": 512, "from": {"id": review.bot, "is_bot": True}, "chat": {"id": review.owner, "type": "private"}}
        for change in ({"chat": {"type": "group", "id": review.owner}}, {"from": {"id": 888, "is_bot": True}}, {"message_id": True}):
            self.assertEqual(review.chintan.callback(dict(query, message={**message, **change})), "denied")
        self.assertEqual(review.chintan.callback({**query, "from": {"id": 888, "is_bot": False}, "message": message}), "denied")
        self.assertFalse(world.writes)

    def test_a_stale_button_gives_a_notice_and_no_edit(self):
        world = World()
        world.review.chintan.sql = Mock(return_value=(None,))
        self.assertIsNone(world.press(77, "ch/written")["error"])
        world.review.record.assert_not_called()
        self.assertEqual(world.review.acknowledge_replay.call_args.args[0]["text"], "This prompt is closed.")

    def test_a_question_may_contain_hindi_joiners(self):
        question = "आज क्\u200dया सीखा?"
        self.assertEqual(World().say("/chintan add " + question)["buttons"][0][1], "Confirm")

    def test_the_status_text_and_help_require_the_release(self):
        world = World()
        self.assertIn("/chintan", world.say("/help")["reply"])
        world.review.chintan = None
        self.assertNotIn("/chintan", world.say("/help")["reply"])
        self.assertFalse(world.writes)


class Delivery(TestCase):
    def review(self):
        review = Mock(owner=101, bot=102, daily_notices=True, daily_notice_after=0, daily_notice_retry={})
        review.chintan = chintan.Chintan(review)
        review.conn.execute.side_effect = [
            Mock(fetchone=lambda: None),
            Mock(fetchone=lambda: (uuid4(), "reflection", report.NOW.date(), QUESTION, None, None)),
            Mock(fetchone=lambda: (True,)), Mock(fetchone=lambda: (True,))]
        return review

    def test_delivery_uses_the_existing_notice_receipt(self):
        review = self.review()
        review.record.side_effect = lambda method, body: {"ok": True, "result": {
            "text": body["text"], "message_id": 5, "chat": {"id": 101, "type": "private"}, "from": {"id": 102, "is_bot": True}}}
        self.assertTrue(daily_notice.send_due(review, 100))
        method, body = review.record.call_args.args
        self.assertEqual(method, "sendMessage")
        self.assertIn(QUESTION, body["text"])
        self.assertIn("notebook", body["text"])
        self.assertEqual([b["text"] for b in body["reply_markup"]["inline_keyboard"][0]], ["Written", "Not today"])
        self.assertEqual(review.conn.execute.call_args.args[1][-1], 5)

    def test_an_unknown_outcome_stays_started(self):
        review = self.review()
        review.record.side_effect = httpx.ReadTimeout("x")
        with patch.object(daily_notice, "_log"):
            self.assertFalse(daily_notice.send_due(review, 100))
        self.assertEqual(review.conn.execute.call_count, 3)
        self.assertIn("start_daily_notice", review.conn.execute.call_args.args[0])
