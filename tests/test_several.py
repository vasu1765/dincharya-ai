"""Several requests in one sentence. The corpus runner plays the calendar; Friday 11 December 2026, 11:30 IST."""
from datetime import date
from unittest.mock import patch
import unittest

from dincharya import telegram_ui as ui
from tests.test_find_schedule import SAVED, changes, report


@patch.dict("os.environ", {"DINCHARYA_MODEL_MODE": "mock"})
class Several(unittest.TestCase):
    def say(self, names, *turns):
        self.world = report.World({n: SAVED[n] for n in names.split()})
        for turn in turns:
            answer = self.world.say(turn)
            self.assertIsNone(answer["error"], turn)
        return answer

    def listed(self, names, text, *labels):
        with self.subTest(text=text):
            answer = self.say(names, text)
            self.assertEqual(changes(answer), [])
            self.assertEqual([b[1] for b in answer["buttons"]], [f"{n}. {label}" for n, label in enumerate(labels, 1)], answer["shown"])
            return answer

    def test_new_schedules_share_what_is_said_once(self):
        saturday = "Sat, 12 Dec 2026"
        self.listed("", "Schedule yoga at 6 AM and tea at 7 AM tomorrow", f"yoga, {saturday}, 6 AM", f"tea, {saturday}, 7 AM")
        self.listed("", "Schedule yoga tomorrow at 6 AM, tea at 7 AM and soup at 8 AM", f"yoga, {saturday}, 6 AM", f"tea, {saturday}, 7 AM", f"soup, {saturday}, 8 AM")
        self.listed("", "कल सुबह 6 बजे योग और 8 बजे चाय रखो", f"योग, {saturday}, 6 AM", f"चाय, {saturday}, 8 AM")
        self.listed("", "Schedule yoga at 6 AM and tea at 7 tomorrow", f"yoga, {saturday}, 6 AM", f"tea, {saturday}, 7 AM or 7 PM")
        self.listed("", "Medicine every day at 9 AM and 9 PM", "Medicine, every day, 9 AM", "Medicine, every day, 9 PM")
        self.listed("", "Lunch with Asha and Ravi tomorrow at 1 PM and with Mom at 8 PM", f"Lunch with Asha and Ravi, {saturday}, 1 PM", f"Lunch with Mom, {saturday}, 8 PM")

    def test_saved_schedules_share_verb_and_date(self):
        self.listed("yoga walk", "Cancel yoga and walk", "Cancel yoga", "Cancel walk")
        self.listed("yoga walk", "Cancel yoga and walk tomorrow", "Cancel yoga on Sat, 12 Dec 2026", "Cancel walk tomorrow")
        self.listed("yoga walk", "Cancel yoga tomorrow and walk", "Cancel yoga tomorrow", "Cancel walk on Sat, 12 Dec 2026")
        answer = self.listed("yoga walk", "Move yoga to 7 AM and cancel the walk", "Move yoga to 7 AM", "Cancel the walk")
        first, second = [self.world.press(m, data) for m, _, data in answer["buttons"]]
        self.assertEqual([(d["kind"], d["target"]) for a in (first, second) for d in changes(a)], [("modify", "Yoga"), ("cancel", "Walk")])
        message, _, data = answer["buttons"][0]
        self.assertEqual(changes(self.world.press(message, data)), [], "a used button does nothing")

    def test_a_typed_number_and_the_limit(self):
        [found] = changes(self.say("", "Schedule yoga at 6 AM and tea at 7 AM tomorrow", "2"))
        self.assertEqual((found["title"], found["time"]), ("tea", "07:00"))
        self.assertIn("up to 3", self.say("", "Schedule a at 5 PM, b at 6 PM, c at 7 PM and d at 8 PM tomorrow")["shown"])

    def test_questions_are_answered_together(self):
        shown = self.say("yoga", "What's on today and tomorrow?")["shown"]
        self.assertTrue("Today, Fri, 11 Dec" in shown and "Tomorrow, Sat, 12 Dec" in shown, shown)

    def test_one_request_stays_one(self):
        for text, title in (("Schedule tea with Ram and Shyam tomorrow at 5 PM", "tea with Ram and Shyam"), ('Schedule "tea at 5 PM and milk" tomorrow at 6 PM', "tea at 5 PM and milk"),
                            ("Schedule gym tomorrow at 7 AM, I mean 8 AM", "gym"), ("Schedule yoga at 6 AM tomorrow and remind me 10 minutes before", "yoga"),
                            ("Schedule yoga tomorrow at 6 AM and every day after that", "yoga")):
            with self.subTest(text=text):
                self.assertEqual([d["title"] for d in changes(self.say("", text))], [title])
        bread = {"title": "Bread and butter", "repeat": "daily", "time": "17:00"}
        world = report.World({"walk": SAVED["walk"], "bread": bread})
        self.assertEqual([d["target"] for d in changes(world.say("Cancel bread and butter"))], ["Bread and butter"])

    def test_nothing_is_divided_by_guess(self):
        for text in ("Don't cancel yoga and walk", "Do not cancel yoga and walk tomorrow", "If it rains, cancel yoga and schedule tea at 5 PM tomorrow", "Cancel yoga and the dentist",
                     "Schedule yoga tomorrow at 6 AM and tell Asha", "Schedule tea at 5 PM and coffee tomorrow"):
            with self.subTest(text=text):
                answer = self.say("yoga walk", text)
                self.assertEqual((changes(answer), answer["buttons"]), ([], []))

    def test_a_list_leaves_the_open_question_alone_and_ends(self):
        choices = ui.Choices()
        [[(_, item)]] = choices.list_items([[("1. Tea", "tea")]], 0)
        [[(_, answer)]] = choices.open([[("5 PM", "at 5")]], 0)
        self.assertEqual((choices.press(answer, 1), choices.press(item, 1)), (("at 5", None), ("tea", None)))
        self.assertEqual(choices.press(item, 1), (None, ui.ANSWERED))
        [[(_, late)]] = choices.list_items([[("1. Tea", "tea")]], 0)
        self.assertEqual(choices.press(late, choices.LIFETIME), (None, ui.EXPIRED))


@patch.dict("os.environ", {"DINCHARYA_MODEL_MODE": "mock"})
class LearningSentences(unittest.TestCase):
    def say(self, *turns):
        world = report.World(goals=report.read(report.ROOT / "tests/corpus/phrases.json")["goals"])
        for turn in turns:
            answer = world.say(turn)
            self.assertIsNone(answer["error"], turn)
        return answer

    def test_a_counted_deadline_ends_on_the_last_day_of_a_shorter_month(self):
        from dincharya.adhyayan.goal_text import read_details
        for today, text, until in ((date(2026, 8, 31), "in six months", date(2027, 2, 28)), (date(2026, 11, 30), "in 3 months", date(2027, 2, 28)),
                                   (date(2028, 2, 29), "in one year", date(2029, 2, 28)), (date(2027, 8, 31), "6 mahine mein", date(2028, 2, 29)),
                                   (date(2026, 12, 11), "in 2 weeks", date(2026, 12, 25)), (date(2026, 12, 11), "end of next month", date(2027, 1, 31)),
                                   (date(2026, 12, 11), "end of next year", date(2027, 12, 31)), (date(2026, 12, 11), "within 10 days", date(2026, 12, 21))):
            with self.subTest(today=today, text=text):
                self.assertEqual(read_details(text, today, "target_date"), ({"target_date": until}, None))

    def test_a_counted_deadline_is_shown_in_the_next_question_and_in_the_preview(self):
        self.assertRegex(self.say("/learn Guitar", "in 3 months")["shown"], r"Guitar · by 11 Mar 2027\nWhat is your level")
        self.assertIn("by 11 Mar 2027", self.say("Learn guitar in 3 months, beginner, 30 minutes a day")["shown"])

    def test_reports_need_a_known_topic(self):
        for text, minutes, shown in (("I studied vectors for an hour and a half", 90, "Partly done"), ("vectors khatam, 1 ghanta laga", 60, "Done"), ("I finished Vectors in 40 minutes", 40, "Done"),
                                     ("I spent half an hour on vectors", 30, "Partly done")):
            with self.subTest(text=text):
                answer = self.say(text)
                self.assertEqual([(d["kind"], d["minutes"]) for d in answer["did"]], [("study_report", minutes)])
                self.assertIn(shown, answer["shown"])
        for text in ("Done with the dishes", "I read a book for 20 minutes", "I haven't finished vectors"):
            with self.subTest(text=text):
                self.assertEqual([d for d in self.say(text)["did"] if d["kind"].startswith("study")], [])

    def test_a_plan_needs_a_goal_and_a_repeat(self):
        for text, kinds in (("Study algebra every Tuesday at 6 PM for 1 hour", ["study_plan"]), ("Plan algebra Monday and Wednesday at 7 PM for 45 minutes", ["study_plan"]),
                            ("Study algebra tomorrow at 6 PM", ["civil_once"]), ("Study history every Tuesday at 6 PM", ["civil_weekly"]), ("Learn to swim tomorrow at 6 AM", ["civil_once"])):
            with self.subTest(text=text):
                self.assertEqual([d["kind"] for d in self.say(text)["did"] if d["kind"].startswith(("study", "civil"))], kinds)
        for text in ("How is my algebra going?", "What should I study today?"):
            self.assertIn("Next topic", self.say(text)["shown"])


if __name__ == "__main__":
    unittest.main()
