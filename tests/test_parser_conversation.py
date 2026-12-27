"""What a sentence belongs to: the newest preview, the open list or question, or another saved schedule; and what is no request.
Friday 11 December 2026, 11:30 IST."""
from unittest.mock import patch
import re
import signal
import time
import unittest

from tests.test_find_schedule import SAVED, changes, report

DENTIST = "Schedule dentist tomorrow at 5 PM"
SATURDAY = "Sat, 12 Dec 2026"
MORE = {
    "mama": {"title": "Meeting with Asha", "repeat": "once", "day": "2026-12-15", "time": "15:00"},
    "swim": {"title": "Swimming", "repeat": "daily", "time": "06:30", "paused": True},
    "violin": {"title": "Violin class", "repeat": "weekly", "weekdays": ["saturday"], "time": "17:00", "minutes": 60},
    "check": {"title": "Dentist", "repeat": "once", "day": "2026-12-16", "time": "16:30"},
    "check2": {"title": "Dentist for Dadi", "repeat": "once", "day": "2026-12-18", "time": "11:00"},
    "sugar": {"title": "No sugar", "repeat": "daily", "time": "09:00"},
    "sheet": {"title": "Time sheet", "repeat": "daily", "time": "09:30"},
    "half": {"title": "Half marathon", "repeat": "daily", "time": "05:30"},
    "walk1": {"title": "Morning walk", "repeat": "daily", "time": "06:45"},
    "walk2": {"title": "Evening walk", "repeat": "daily", "time": "18:30"},
    "asha": {"title": "Meeting with Ravi", "repeat": "once", "day": "2026-12-14", "time": "17:00", "minutes": 30},
}


@patch.dict("os.environ", {"DINCHARYA_MODEL_MODE": "mock"})
class Conversation(unittest.TestCase):
    def say(self, names, *turns):
        self.world = report.World({n: {**SAVED, **MORE}[n] for n in names.split()})
        for turn in turns:
            answer = self.world.say(turn)
            self.assertIsNone(answer["error"], turn)
        return answer

    def does(self, names, *turns, **wanted):
        with self.subTest(turns=turns):
            answer = self.say(names, *turns)
            found = changes(answer)
            self.assertEqual(len(found), 1, answer["shown"])
            self.assertEqual({k: found[0].get(k) for k in wanted}, wanted)

    def asks(self, names, turns, reply, *buttons):
        with self.subTest(turns=turns):
            answer = self.say(names, *([turns] if isinstance(turns, str) else turns))
            self.assertEqual(changes(answer), [], answer["shown"])
            self.assertRegex(answer["shown"], reply)
            self.assertEqual([b[1] for b in answer["buttons"]][:len(buttons)], list(buttons))
            return answer

    def test_a_change_of_another_saved_schedule_is_not_for_the_preview(self):
        for text, wanted in (("shift the meeting to 7 pm", dict(target="Meeting", time="19:00")), ("make the meeting 45 minutes", dict(target="Meeting", duration=45)),
                             ("meeting ek ghanta aage badha do", dict(target="Meeting", time="17:00")), ("move yoga to 8 am", dict(target="Yoga", time="08:00")),
                             ("Skip yoga tomorrow", dict(target="Yoga", kind="cancel_occurrence"))):
            self.does("meeting yoga", DENTIST, text, **wanted)
            self.does("meeting yoga", "Schedule dentist tomorrow at 5", text, **wanted)
        self.does("yoga", DENTIST, "move the appointment to 6 pm", kind="civil_once", title="dentist", time="18:00")
        self.does("check", DENTIST, "move the dentist to 6 pm", kind="civil_once", time="18:00")
        self.does("yoga", DENTIST, "call it Yoga", kind="civil_once", title="Yoga")
        self.asks("mama", (DENTIST, "move the meeting to 6 pm"), "Which one", "dentist", "Meeting with Asha")

    def test_an_ordinary_word_does_not_name_another_schedule(self):
        for text, at in (("no, 6 PM", "18:00"), ("change the time to 6 PM", "18:00"), ("make it half past six in the evening", "18:30")):
            self.does("sugar sheet half", DENTIST, text, title="dentist", time=at)
        self.does("sugar", DENTIST, "move sugar to 10 AM", target="No sugar")

    def test_a_number_means_the_open_list_first(self):
        text = "Schedule tea tomorrow at 1 PM and soup tomorrow at 5 PM"
        self.does("", text, "1", "2", title="soup", time="17:00")
        self.does("", text, "2", "make it 6 PM", "1", title="tea", time="13:00")
        self.asks("", (text, "1", "2", "2"), "2 AM or 2 PM")

    def test_a_reminder_in_a_list_belongs_to_the_item_before_it(self):
        def listed(text, *labels):
            answer = self.say("", text)
            with self.subTest(text=text):
                self.assertEqual([b[1] for b in answer["buttons"]], [f"{n}. {label}" for n, label in enumerate(labels, 1)], answer["shown"])
        listed("Tea tomorrow at 8 AM, remind me 15 minutes before, and soup at 1 PM", f"Tea, {SATURDAY}, 8 AM, reminder 15 min before", f"soup, {SATURDAY}, 1 PM")
        listed("Tea tomorrow at 8 AM with a reminder 15 minutes before and soup at 1 PM for 30 minutes", f"Tea, {SATURDAY}, 8 AM, reminder 15 min before", f"soup, {SATURDAY}, 1 PM, 30 min")
        listed("Tea tomorrow at 8 AM and soup at 1 PM, remind me 15 minutes before", f"Tea, {SATURDAY}, 8 AM, reminder 15 min before", f"soup, {SATURDAY}, 1 PM, reminder 15 min before")

    def test_a_day_of_a_weekly_schedule_is_not_the_whole_schedule(self):
        for text in ("Cancel violin class this Saturday", "delete violin on Saturday", "No violin class on Saturday", "Saturday ki violin class radd kar do"):
            with self.subTest(text=text):
                answer = self.say("violin", text)
                self.assertNotIn("cancel", [d["kind"] for d in changes(answer)], answer["shown"])
        self.asks("violin", "delete violin on Saturday", "one date|whole", f"Skip {SATURDAY}", "Cancel the whole schedule")
        self.does("violin", "Cancel violin every Saturday", kind="cancel")

    def test_from_a_day_ends_the_series(self):
        for text in ("Stop yoga from Tuesday", "Cancel yoga from Tuesday onwards", "Tuesday se yoga band kar do", "मंगलवार से योग रद्द कर दो"):
            with self.subTest(text=text):
                answer = self.say("yoga", text)
                self.assertEqual([d["kind"] for d in changes(answer)], ["modify"], answer["shown"])
                self.assertRegex(answer["shown"], "until .*14 Dec")
        self.does("yoga", "Stop yoga from today", kind="cancel")

    def test_a_pause_with_a_day_is_offered_for_now(self):
        for text in ("Pause yoga from Tuesday", "Pause yoga tomorrow", "Tuesday se yoga pause kar do"):
            self.asks("yoga", text, "only .*now", "Pause it now")
        self.asks("swim", "Restart swimming on Tuesday", "only .*now", "Resume it now")
        self.does("yoga", "Pause yoga from today", kind="pause")

    def test_remarks_are_no_title(self):
        for text, wanted in (("6 pm is better, but on Tuesday", dict(title="dentist", date="2026-12-15", time="18:00")), ("Tuesday would be good", dict(title="dentist", date="2026-12-15")),
                             ("perfect! also yoga on Tuesday at 6 AM", dict(title="yoga", date="2026-12-15")), ("thank you, now lunch on Sunday at 1 PM", dict(title="lunch"))):
            self.does("", DENTIST, text, **wanted)
        self.does("", "Great Wall talk tomorrow at 5 PM", title="Great Wall talk")

    def test_thoughts_are_no_request(self):
        for text in ("I was considering yoga tomorrow at 6 AM", "Wondering about lunch on Sunday at 1 PM", "I could have seen the dentist tomorrow at 5 PM", "It would be nice to swim tomorrow at 6 AM",
                     "There might be a storm tomorrow at 5 PM", "mere khayal se kal 6 baje shaam dinner hai", "मेरे ख़याल से कल शाम 6 बजे डिनर है"):
            self.asks("", text, "Nothing was drafted")
        self.does("", "I should have lunch tomorrow at 1 PM", kind="civil_once")

    def test_news_about_a_saved_schedule_in_a_list(self):
        for text in ("Meeting moved to 6 pm on Monday, lunch on Sunday at 1 PM", "lunch on Sunday at 1 PM and the meeting got shifted to 6 pm on Monday"):
            with self.subTest(text=text):
                answer = self.say("meeting", text)
                found = [d for m, _, data in answer["buttons"] for d in changes(self.world.press(m, data))]
                self.assertEqual(sorted((d["kind"], d.get("target") or d["title"]) for d in found), [("civil_once", "lunch"), ("modify", "Meeting")], answer["shown"])

    def test_names_that_begin_with_a_verb(self):
        for text, title in (("Schedule book club tomorrow at 8 PM", "book club"), ("Book review tomorrow at 8 PM", "Book review"), ("Plan review tomorrow at 8 PM", "Plan review"), ("Book dentist tomorrow at 8 PM", "dentist"),
                            ("annual day on 22 December at 4 PM", "annual day")):
            self.does("", text, title=title)
        answer = self.say("", "Call Meera on Monday at 5 PM and Kabir at 6 PM")
        self.assertEqual([b[1] for b in answer["buttons"]], ["1. Call Meera, Mon, 14 Dec 2026, 5 PM", "2. Call Kabir, Mon, 14 Dec 2026, 6 PM"])

    def test_later_moves_a_saved_schedule(self):
        self.does("asha", "Meeting with Ravi an hour later", kind="modify", target="Meeting with Ravi", time="18:00")
        self.asks("check", "dentist aadhe ghante baad", "Dentist", "Move Dentist to 5:00 PM")
        self.does("", "Dentist an hour later", kind="civil_once", time="12:30")

    def test_the_exact_name_is_not_blocked_by_a_weaker_one(self):
        self.does("check2 check", "Move Dentist to 18 December", target="Dentist", date="2026-12-18")

    def test_short_answers(self):
        self.does("", "Schedule dentist tomorrow at 5", "6:30 pm actually", time="18:30")
        self.does("walk1 walk2", "Move the walk to 7 pm", "the evening one", target="Evening walk")
        self.does("mama asha", "Cancel the meeting", "Ravi", target="Meeting with Ravi", kind="cancel")
        self.does("", DENTIST, "nahi Monday ko", date="2026-12-14")
        self.does("", DENTIST, "aadha ghanta aage badha do", time="17:30")
        self.does("gym", "जिम 8 बजे सुबह कर दो", target="Gym", time="08:00")

    def test_a_long_message_is_not_parsed(self):
        self.does("", "Schedule tea   tomorrow " + " " * 900 + "at 5 PM", title="tea", time="17:00")
        with patch("dincharya.intents.understand", side_effect=AssertionError):
            self.assertIn("too long", self.say("", "tea and " * 80)["shown"])


@patch.dict("os.environ", {"DINCHARYA_MODEL_MODE": "mock"})
class LearningTitles(unittest.TestCase):
    def say(self, text):
        return report.World(goals={}).say(text)

    def test_a_deadline_is_no_title(self):
        for text in ("I want to learn Excel until tomorrow", "I want to learn driving next year", "I want to learn tabla before Holi", "I want to learn chess this month",
                     "I want to learn Hindi by 30 April 2027 and Tamil by 31 July 2027"):
            with self.subTest(text=text):
                answer = self.say(text)
                self.assertEqual([d for d in answer["did"] if d["kind"].startswith("study")], [])
                self.assertRegex(answer["shown"], "full date|one goal")
        [goal] = self.say("I want to learn chess for 20 minutes a day")["did"]
        self.assertEqual(goal["title"], "chess")


class ReadingTime(unittest.TestCase):
    maxDiff = None
    """No pattern may need long for a message of repeated words: reminders wait for it."""
    WORDS = ("and ", "a ", "gym at 5 and ", "at 5 PM ", "5 ", "1 day before ", "Monday and ", "cancel ", "no ", "not ", "please ", "kar do ", "yes ", "ok ", "remind me ", "for 1 hour ", "5 to 6 ", "the ", ", ", ". ",
             "every ", "before ", "is ", "from ", "hm ", "hmm", "1", "11 ", "aur ", "और ", "me ", "in 3 weeks ", "by 2 June 2027 ", "wait ", "now ", "• ")

    def test_every_pattern_is_fast(self):
        from dincharya import clarify_options, conversation, daily_choices, daily_live, daily_observance, daily_queries, find_schedule, intents, plain_text, questions, read_fields, several
        from dincharya.adhyayan import gateway, goal_text, intent
        with patch.dict("os.environ", {"DINCHARYA_MODEL_MODE": "mock"}):       # fills the store of patterns built on the way
            world = report.World({n: SAVED[n] for n in ("yoga", "meeting")}, {})
            for text in (DENTIST, "Move yoga to 7 AM", "make it 8", "Cancel yoga and the meeting", "I want to learn chess", "aaj kya hai?", "yes"):
                world.say(text)

        def patterns(value):
            if isinstance(value, re.Pattern):
                yield value
            elif isinstance(value, (tuple, list)):
                for one in value:
                    yield from patterns(one)
            elif isinstance(value, dict):
                yield from patterns(list(value.values()))
        modules = (clarify_options, conversation, daily_choices, daily_live, daily_observance, daily_queries, find_schedule, intents, plain_text, questions, read_fields, several, gateway, goal_text, intent)
        found = {p for module in modules for value in vars(module).values() for p in patterns(value) if isinstance(p.pattern, str)}

        def late(*_):
            raise TimeoutError
        before, slow = signal.signal(signal.SIGALRM, late), []
        try:
            for pattern in found:
                try:
                    for word in self.WORDS:
                        signal.setitimer(signal.ITIMER_REAL, 5)
                        text = (word * 1000)[:1000]
                        for said in (text, text[:-1] + "#"):
                            one = time.process_time()
                            pattern.search(said)
                            pattern.fullmatch(said)
                            if time.process_time() - one > 1:
                                raise TimeoutError
                except TimeoutError:
                    slow.append((word, pattern.pattern[:500]))
                finally:
                    signal.setitimer(signal.ITIMER_REAL, 0)
        finally:
            signal.signal(signal.SIGALRM, before)
        self.assertEqual(slow, [])
        self.assertGreater(len(found), 200)


if __name__ == "__main__":
    unittest.main()
