"""Short replies: to the open question and to the newest preview. Invented sentences."""
from datetime import datetime, timedelta
import unittest
from zoneinfo import ZoneInfo

from dincharya import conversation
from test_language_corpus import report

NOW = datetime(2026, 12, 11, 11, 30, tzinfo=ZoneInfo("Asia/Kolkata"))                    # a Friday
TEA = 'Schedule "tea" on 2026-12-12 at 07:00'


def draft(text=TEA, offsets=None):
    return conversation.remembered(text, "proposal", 7, NOW, (), offsets)


def talk(*texts, world=None):
    world = world or report.World()
    return [world.say(text) for text in texts][-1]


class Edits(unittest.TestCase):
    def check(self, before, *cases):
        for text, wanted in cases:
            with self.subTest(text=text):
                self.assertEqual(conversation.edited(text, before, NOW).fields.request(), wanted)

    def test_each_part_of_a_preview_can_change(self):
        self.check(draft(), *((text, f'Schedule "tea" {wanted}') for text, wanted in (
            ("make it 5 PM", "on 2026-12-12 at 17:00"), ("no, Tuesday", "on 2026-12-15 at 07:00"), ("मंगलवार को कर दो", "on 2026-12-15 at 07:00"),
            ("quarter of an hour later", "on 2026-12-12 at 07:15"), ("1 ghanta pehle kar do", "on 2026-12-12 at 06:00"), ("make it weekdays", "weekdays at 07:00 starting 2026-12-12"),
            ("for 20 minutes", "on 2026-12-12 at 07:00 for 20 minutes"), ("5 minute pehle yaad dilana", "on 2026-12-12 at 07:00; 5 minutes before"),
            ("without a reminder", "on 2026-12-12 at 07:00; none"), ("Sunday, no, Monday", "on 2026-12-14 at 07:00"), ("make it 9 PM, sorry, 8 PM", "on 2026-12-12 at 20:00"),
            ("Sunday not Monday", "on 2026-12-13 at 07:00"), ("I meant PM", "on 2026-12-12 at 19:00"), ("one week later", "on 2026-12-19 at 07:00"),
            ("until 8:30 AM", "on 2026-12-12 at 07:00 for 90 minutes"), ("make it weekly", "every Saturday at 07:00"), ("remove the reminder", "on 2026-12-12 at 07:00; none"),
            ("the day after", "on 2026-12-13 at 07:00"), ("move the tea to 6:30 PM", "on 2026-12-12 at 18:30"))), ("call it green tea", 'Schedule "green tea" on 2026-12-12 at 07:00'))

    def test_the_same_for_the_day_after_is_a_second_schedule(self):
        for text, another in (("and the same for the day after", True), ("the same on Sunday too", True), ("the day after", False), ("and make it the day after", False)):
            with self.subTest(text=text):
                edit = conversation.edited(text, draft(), NOW)
                self.assertEqual((edit.fields.request(), edit.another), ('Schedule "tea" on 2026-12-13 at 07:00', another))

    def test_a_weekly_preview(self):
        self.check(draft('Schedule "tea" every Monday at 07:00', [10]), ("aur shukravar bhi", 'Schedule "tea" every Monday and Friday at 07:00; 10 minutes before'),
                   ("Tuesday instead", 'Schedule "tea" every Tuesday at 07:00; 10 minutes before'), ("until 1 March 2027", 'Schedule "tea" every Monday at 07:00 until 2027-03-01; 10 minutes before'),
                   ("also 30 minutes before", 'Schedule "tea" every Monday at 07:00; 10 minutes before, 30 minutes before'))
        self.check(draft('Schedule "tea" every day at 07:00'), ("starting Monday", 'Schedule "tea" every day at 07:00 starting 2026-12-14'),
                   ("only on Mondays", 'Schedule "tea" every Monday at 07:00'), ("just once, on 20 December", 'Schedule "tea" on 2026-12-20 at 07:00'))
        self.assertIn("unchanged", conversation.edited("tomorrow", draft('Schedule "tea" every Monday at 07:00'), NOW).reply)

    def test_an_hour_without_am_or_pm_takes_the_nearer_one_within_two_hours(self):
        for before, text, minutes in (("07:00", "make it 8", (480,)), ("11:00", "make it 1", (780,)), ("17:00", "make it 11", (660, 1380)), ("07:00", "9 baje kar do", (540,)),
                                      ("07:00", "10 baje kar do", (600, 1320))):
            with self.subTest(before=before, text=text):
                self.assertEqual(conversation.edited(text, draft(TEA.replace("07:00", before)), NOW).fields.clocks, minutes)

    def test_something_else_is_no_change(self):
        for text in ("Schedule yoga tomorrow at 5 PM", "yoga tomorrow at 5 PM", "What about Sunday?", "Remind me at 5 PM", "Am I free tomorrow", "thanks", "/today", "Call Ravi on Sunday"):
            self.assertIsNone(conversation.edited(text, draft(), NOW), text)
        self.assertIn("“yoga”", conversation.edited("move yoga to 8", draft(), NOW).reply)

    def test_words_that_drop_it(self):
        for text in ("forget it", "No, cancel that", "never mind", "rehne do", "रहने दो", "chhodo", "nahi chahiye", "no", "don't save it"):
            self.assertTrue(conversation.drops(text), text)
        for text in ("cancel tea", "stop smoking at 5 PM", "yes"):
            self.assertFalse(conversation.drops(text), text)

    def test_a_rule_that_has_no_field_is_not_remembered(self):
        self.assertIsNone(draft("Schedule rent every month on the 31st at 09:00; clamp to month end"))


class Previews(unittest.TestCase):
    def start(self, *texts):
        world, pressed = report.World(), []
        world.review.callback = lambda q: pressed.append((q["data"], q["message"]["message_id"])) or "Already cancelled."
        return world, pressed, talk("Schedule tea tomorrow at 7 AM", *texts, world=world)

    def test_the_old_preview_is_withdrawn_before_the_new_one(self):
        world, pressed, seen = self.start("make it 8")
        self.assertEqual((seen["did"][0]["title"], seen["did"][0]["time"]), ("tea", "08:00"))
        self.assertEqual(len(pressed), 1)
        self.assertTrue(pressed[0][0].startswith("cancel/"))
        self.assertEqual(talk("Sunday", world=world)["did"][0]["date"], "2026-12-13")
        self.assertEqual(len(pressed), 2)

    def test_a_question_about_a_change_keeps_the_old_preview_until_the_answer(self):
        world, pressed, seen = self.start("make it 1")
        self.assertEqual((seen["did"], pressed), ([], []))
        message, data = next((message, data) for message, label, data in seen["buttons"] if label == "1 PM")
        self.assertEqual(world.press(message, data)["did"][0]["time"], "13:00")
        self.assertEqual(len(pressed), 1)

    def test_a_change_that_cannot_be_saved_leaves_the_preview(self):
        world, pressed, seen = self.start("make it 9 December 2026")
        self.assertEqual((seen["did"], pressed), ([], []))
        self.assertIn("unchanged", seen["reply"])

    def test_nothing_new_when_the_old_one_cannot_be_withdrawn(self):
        world, _, _ = self.start()
        world.review.callback = lambda q: "denied"
        seen = talk("make it 8", world=world)
        self.assertEqual(seen["did"], [])
        self.assertIn("can’t change that preview", seen["reply"])

    def test_forget_it(self):
        world, pressed, seen = self.start("forget it")
        self.assertEqual((seen["did"], len(pressed)), ([], 1))
        self.assertIn("withdrawn", seen["reply"])
        self.assertEqual(talk("make it 8", world=world)["did"], [])

    def test_a_second_schedule_keeps_the_first(self):
        _, pressed, seen = self.start("the same on Sunday")
        self.assertEqual((seen["did"][0]["date"], pressed), ("2026-12-13", []))

    def test_reads_keep_it_and_time_or_a_button_ends_it(self):
        world, _, seen = self.start("What do I have tomorrow?", "make it 8")
        self.assertEqual(seen["did"][0]["time"], "08:00")
        world.now += timedelta(minutes=16)
        self.assertEqual(talk("make it 9", world=world)["did"], [])
        world, _, _ = self.start()
        world.press(1101, "cancel/00000000-0000-4000-8000-000000000001")
        self.assertEqual(talk("make it 8", world=world)["did"], [])


class Answers(unittest.TestCase):
    def test_typed_answers_in_three_languages(self):
        for text, time in (("shaam 6 baje", "18:00"), ("सुबह ८ बजे", "08:00"), ("half past three in the afternoon", "15:30"), ("tomorrow at 4 PM", "16:00")):
            with self.subTest(text=text):
                self.assertEqual(talk("Schedule tea tomorrow", text)["did"][0]["time"], time)
        self.assertEqual(talk("Schedule tea", "Sunday shaam 6 baje")["did"][0]["date"], "2026-12-13")

    def test_a_doubtful_answer_is_asked_again(self):
        self.assertIn("6 AM or 6 PM", talk("Schedule tea tomorrow", "6 baje")["reply"])
        self.assertEqual(talk("Schedule tea tomorrow", "6 baje", "6 PM")["did"][0]["time"], "18:00")
        self.assertIn("in the evening", talk("Schedule tea tomorrow", "in the evening")["reply"])
        seen = talk("Schedule tea tomorrow", "green")
        self.assertEqual(seen["did"], [])
        self.assertIn("still waiting", seen["reply"])
        self.assertEqual(talk("Schedule tea tomorrow", "green", "5 PM")["did"][0]["time"], "17:00")

    def test_an_answer_can_point_to_a_button_or_name_the_activity(self):
        for texts, wanted in ((("Schedule tea tomorrow at 7", "evening"), "19:00"), (("Schedule tea tomorrow at 7", "the first one"), "07:00"),
                              (("har din subah chai", "8 baje"), "08:00"), (("Remind me on Sunday at 5 PM", "to water the ferns"), "17:00")):
            with self.subTest(texts=texts):
                self.assertEqual(talk(*texts)["did"][0]["time"], wanted)
        self.assertEqual(talk("Schedule tea on 5/6/2027 at 4 PM", "5 June")["did"][0]["date"], "2027-06-05")
        self.assertEqual(talk("Remind me on Sunday at 5 PM", "to water the ferns")["did"][0]["title"], "water the ferns")
        self.assertEqual(talk("Remind me on Sunday at 5 PM", "What is the weather?")["did"], [])
        self.assertEqual(talk("Schedule tea every Ekadashi", "subah 6 baje")["pending"]["time"], "06:00")

    def test_a_length_or_reminder_with_the_answer_is_kept(self):
        seen = talk("Schedule tea tomorrow", "5 PM for half an hour, remind me 10 minutes before")["did"][0]
        self.assertEqual((seen["time"], seen["duration"], seen["offsets"]), ("17:00", 30, [10]))

    def test_an_answer_can_correct_the_day_as_well(self):
        self.assertEqual(talk("Schedule tea tomorrow", "Tuesday at 4 PM instead")["did"][0]["date"], "2026-12-15")
        seen = talk("Schedule tea tomorrow", "actually Tuesday")
        self.assertIn("What time", seen["reply"])
        self.assertEqual(talk("Schedule tea tomorrow", "actually Tuesday", "4 PM")["did"][0]["date"], "2026-12-15")

    def test_a_full_date_alone_is_a_panchang_question(self):
        self.assertEqual([d["kind"] for d in talk("31st December 2028")["did"]], ["panchang"])
        self.assertEqual(talk("31 December")["did"], [])

    def test_never_mind_closes_the_question(self):
        self.assertIn("Cancelled the unfinished request", talk("Schedule tea tomorrow", "rehne do")["reply"])
        self.assertEqual(talk("Schedule tea tomorrow", "rehne do", "5 PM")["did"], [])

    def test_another_request_replaces_the_question(self):
        self.assertEqual(talk("Schedule tea tomorrow", "Schedule yoga tomorrow at 6 PM")["did"][0]["title"], "yoga")
        self.assertIn("can’t help", talk("Schedule tea tomorrow", "What is the capital of Peru?")["reply"])


if __name__ == "__main__":
    unittest.main()
