"""Finding and changing saved schedules in ordinary words. The corpus runner plays the calendar; Friday 11 December 2026, 11:30 IST."""
from pathlib import Path
from unittest.mock import patch
import importlib.util
import unittest

ROOT = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location("corpus_report_find", ROOT / "scripts" / "corpus-report.py")
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)

SAVED = {
    "yoga": {"title": "Yoga", "repeat": "daily", "time": "06:00", "offsets": [10], "gregorian": True},
    "walk": {"title": "Walk", "repeat": "daily", "time": "17:00"},
    "class": {"title": "Class", "repeat": "weekly", "weekdays": ["monday"], "time": "19:00"},
    "gym": {"title": "Gym", "repeat": "weekly", "weekdays": ["tuesday", "friday"], "time": "07:00"},
    "meeting": {"title": "Meeting", "repeat": "once", "day": "2026-12-12", "time": "16:00", "minutes": 60},
    "standup": {"title": "Team standup", "repeat": "weekly", "weekdays": ["monday", "wednesday"], "time": "10:00", "minutes": 15},
    "teammeet": {"title": "Team meeting", "repeat": "weekly", "weekdays": ["monday"], "time": "15:00", "minutes": 30},
}


def changes(answer):
    return [d for d in answer["did"] if report.is_change(d)]


@patch.dict("os.environ", {"DINCHARYA_MODEL_MODE": "mock"})
class FindSchedule(unittest.TestCase):
    def say(self, names, text):
        self.world = report.World({n: SAVED[n] for n in names.split()})
        answer = self.world.say(text)
        self.assertIsNone(answer["error"], text)
        return answer

    def does(self, names, text, **wanted):
        with self.subTest(text=text):
            found = changes(self.say(names, text))
            self.assertEqual(len(found), 1, found)
            self.assertEqual({k: found[0].get(k) for k in wanted}, wanted)

    def asks(self, names, text, reply, *buttons):
        with self.subTest(text=text):
            answer = self.say(names, text)
            self.assertEqual(changes(answer), [])
            self.assertRegex(answer["shown"], reply)
            for label in buttons:
                self.assertTrue(any(b[1].startswith(label) for b in answer["buttons"]), answer["buttons"])
            return answer

    def test_the_whole_schedule(self):
        self.does("yoga walk", "Move yoga to 7 AM", kind="modify", target="Yoga", time="07:00", offsets=[10])
        self.does("yoga", "Yoga ko ek ghanta pehle kar do", kind="modify", time="05:00", offsets=[10])
        self.does("yoga", "Make yoga 45 minutes long", kind="modify", time="06:00", duration=45)
        self.does("yoga", "Add a reminder 20 minutes before to my yoga", kind="modify", offsets=[10, 20])
        self.does("yoga", "Change the yoga reminder to 30 minutes before", kind="modify", offsets=[30])
        self.does("yoga", "Rename yoga to Hatha yoga", kind="modify", title="Hatha yoga")
        self.does("gym", "Move gym to 8 AM", kind="modify", time="08:00", weekdays=["tuesday", "friday"])
        self.does("class", "Move the class to Thursdays", kind="modify", weekdays=["thursday"], time="19:00")
        self.does("meeting", "Postpone the meeting to Monday", kind="modify", date="2026-12-14", time="16:00", duration=60)
        self.does("meeting", "Extend tomorrow's meeting by 15 minutes", kind="modify", duration=75)

    def test_one_date(self):
        self.does("yoga", "Cancel yoga tomorrow", kind="cancel_occurrence", date="2026-12-12")
        self.does("class", "Skip Monday's class", kind="cancel_occurrence", date="2026-12-14")
        self.does("yoga", "Move tomorrow's yoga to 8 AM", kind="modify_occurrence", date="2026-12-12", to="2026-12-12", time="08:00")
        self.does("class", "Move next Monday's class to Tuesday at 6 PM", kind="modify_occurrence", date="2026-12-14", to="2026-12-15", time="18:00")

    def test_one_date_or_every_date_is_asked(self):
        self.asks("class", "Move Monday's class to 8 PM", "repeats", "Every date", "Only Mon, 14 Dec")
        answer = self.asks("class", "Move the class to Thursday", "repeats", "Every Thursday", "Only Mon, 14 Dec")
        message, _, data = answer["buttons"][1]
        moved = changes(self.world.press(message, data))
        self.assertEqual([(d["kind"], d["date"], d["to"]) for d in moved], [("modify_occurrence", "2026-12-14", "2026-12-17")])
        self.asks("yoga", "Skip yoga", "Which date")

    def test_two_matches_ask(self):
        answer = self.asks("teammeet standup", "Cancel the team one", "Which one do you want to cancel", "1. Team meeting", "2. Team standup")
        message, _, data = answer["buttons"][1]
        self.assertEqual([(d["kind"], d["target"]) for d in changes(self.world.press(message, data))], [("cancel", "Team standup")])

    def test_nothing_is_guessed(self):
        self.asks("yoga walk", "Cancel it", "Which one do you want to cancel", "1. Yoga", "2. Walk")
        self.asks("yoga walk", "Cancel all my schedules", "/rules")
        self.asks("yoga walk", "Move piano to 9", "can’t find an active schedule.*Yoga, Walk")
        self.asks("yoga walk", "Cancel yoga with Ravi", "couldn’t read .ravi.*nothing was changed")
        self.asks("yoga walk", "Cancel yoga and walk", "2 requests", "1. Cancel yoga", "2. Cancel walk")
        self.asks("meeting", "Move the 3 PM meeting to 6 PM", "fits that day and time")
        self.asks("yoga", "Don't cancel my yoga", "Nothing was drafted")
        self.asks("yoga", "What happens if I cancel yoga?", "stop")

    def test_said_in_passing(self):
        """The wish is not a command word, so a saved schedule must fit."""
        self.does("yoga", "I don't want to do yoga tomorrow", kind="cancel_occurrence", target="Yoga", date="2026-12-12")
        self.does("yoga", "No yoga tomorrow because I have a flight", kind="cancel_occurrence", date="2026-12-12")
        self.does("yoga", "yoga ab nahi chahiye", kind="cancel", target="Yoga")
        self.does("yoga", "yoga ka time change ho gaya hai, ab 7 baje hai", kind="modify", time="07:00")
        self.does("yoga", "Yoga tomorrow at 7 instead of 6", kind="modify_occurrence", date="2026-12-12", time="07:00")
        self.does("gym", "gym only on Fridays from now on", kind="modify", weekdays=["friday"])
        self.does("yoga", "Turn off yoga reminders", kind="modify", time="06:00", offsets=[])
        self.assertIn("until 31 December 2026", self.say("yoga", "Cancel yoga from 1 January")["shown"])
        self.does("class", "No class next week", kind="cancel_occurrence", date="2026-12-14")
        self.asks("gym", "Skip gym next week", "one date of Gym at a time")
        self.asks("yoga", "Maybe no yoga tomorrow", "Nothing was drafted")
        self.asks("yoga", "Ravi said no yoga tomorrow", "Nothing was drafted")
        self.asks("yoga", "I don't need yoga on Monday anymore", "one date of Yoga, or the whole", "Skip Mon, 14 Dec", "Cancel the whole schedule")

    def test_the_same_name_in_the_other_script(self):
        self.does("meeting", "मीटिंग रद्द कर दो", kind="cancel", target="Meeting")
        self.does("yoga", "योग सुबह 7 बजे कर दो", kind="modify", target="Yoga", time="07:00")
        self.asks("walk", "मीटिंग रद्द कर दो", "can’t find an active schedule")

    def test_a_question_about_a_schedule_changes_nothing(self):
        self.asks("yoga", "Do I have yoga tomorrow?", "6:00 AM · Yoga")
        self.asks("yoga", "Should I cancel yoga tomorrow?", "state explicitly")
        self.asks("yoga", "Why didn't you remind me yesterday?", "/rules")
        self.asks("yoga", "What happens when I press Reject?", "Nothing is saved or changed before you press Confirm")

    def test_a_calendar_error_stays_a_calendar_error(self):
        import psycopg
        self.world = report.World({"yoga": SAVED["yoga"]})
        with patch("dincharya.find_schedule.read", side_effect=psycopg.OperationalError("gone")):
            self.assertNotIn("could not read that message", self.world.say("Cancel yoga tomorrow")["shown"])

    def test_questions(self):
        self.asks("yoga", "Why did you remind me at 6 AM?", "Yoga")
        self.asks("walk", "Why did you remind me at 6 AM?", "None of the active ones")
        self.asks("yoga", "How do I cancel something?", "Schedule")


@patch.dict("os.environ", {"DINCHARYA_MODEL_MODE": "mock"})
class NewSentences(unittest.TestCase):
    """What the review found, in other words than its cases."""

    def drafts(self, *turns):
        world = report.World()
        for turn in turns:
            answer = world.say(turn)
            self.assertIsNone(answer["error"], turns)
        return changes(answer), answer["shown"]

    def test_a_partly_quoted_title_keeps_both_marks(self):
        for text, title in (('Schedule "Deep work" block tomorrow at 5 PM', '"Deep work" block'), ('Schedule “Slow” walk with Asha every Monday at 5 PM', "“Slow” walk with Asha"),
                            ('Schedule "Ekadashi" shopping tomorrow at 5 PM', '"Ekadashi" shopping'), ('Schedule "Deep work" tomorrow at 5 PM', "Deep work")):
            with self.subTest(text=text):
                self.assertEqual([d["title"] for d in self.drafts(text)[0]], [title])

    def test_ordinary_requests_are_still_read(self):
        for text, title in (("Tomorrow at 5 PM, schedule painting", "painting"), ("Hey Dincharya, schedule painting tomorrow at 5 PM", "painting"),
                            ("I need to schedule a painting tomorrow at 5 PM", "painting"), ('Schedule "Might as well" tomorrow at 5 PM', "Might as well"),
                            ("Schedule painting tomorrow at 1700", "painting"), ("Schedule painting tomorrow at 4 PM, sorry, 5 PM", "painting"),
                            ("kal shaam 5 baje Krishna mandir jana hai", "Krishna mandir jana")):
            with self.subTest(text=text):
                self.assertEqual([(d["title"], d["time"]) for d in self.drafts(text)[0]], [(title, "17:00")])

    def test_limits_and_the_drafted_day_survive_a_new_repeat(self):
        for turns, wanted in ((("Schedule painting on 22 December at 5 PM", "make it daily"), dict(date="2026-12-22")),
                              (("Schedule painting every day at 5 PM until 20 January", "make it weekdays"), dict(until="2027-01-20")),
                              (("Schedule class from 14 December to 20 December daily at 5 PM",), dict(title="class", date="2026-12-14", until="2026-12-20"))):
            with self.subTest(turns=turns):
                [found] = self.drafts(*turns)[0]
                self.assertEqual({k: found.get(k) for k in wanted}, wanted)

    def test_two_dates_or_no_activity_are_asked_and_the_answer_is_read(self):
        either = "Schedule a call tomorrow or next Friday at 5 PM"
        for turns, shown in (((either,), "Which date"), ((either, "Neither date"), "Which date"), (("Do it tomorrow",), "Which activity")):
            with self.subTest(turns=turns):
                found, text = self.drafts(*turns)
                self.assertEqual(found, [])
                self.assertIn(shown, text)
        self.assertEqual([(d["title"], d["date"], d["time"]) for d in self.drafts(either, "the 20th")[0]], [("call", "2026-12-20", "17:00")])
        self.assertEqual([(d["title"], d["time"]) for d in self.drafts("Do it tomorrow at 5 PM", "painting")[0]], [("painting", "17:00")])

    def test_nothing_is_drafted(self):
        for turns in (("When the paint is dry, schedule painting tomorrow at 5 PM",), ("Asha will book painting tomorrow at 5 PM",), ("We may paint tomorrow at 5 PM",),
                      ("kal subah 5 baje mat jagana",), ("Schedule painting on 21 and 23 December at 5 PM",), ("kal 5 baje shaam ke baad painting",),
                      ("Schedule tomorrow at 6 PM", "hold on"), ("Schedule tomorrow at 6 PM", "cancel painting"),
                      ("Schedule painting tomorrow at 5 PM", "make it weekly until Tuesday"), ("Schedule painting tomorrow at 5 PM", "yesterday")):
            with self.subTest(turns=turns):
                found, shown = self.drafts(*turns)
                self.assertEqual(found, [], shown)


if __name__ == "__main__":
    unittest.main()
