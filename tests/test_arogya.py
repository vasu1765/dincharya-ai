"""Routines (docs/engineering/M7-AROGYA.md): sentences, texts, order and settings. Offline, with a small invented store.
How days are counted is checked with the real database in tools/l2test/arogya.py."""
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from uuid import UUID, uuid4, uuid5

from dincharya import arogya, daily_notice
from dincharya.daily_queries import EXAMPLES
from dincharya.preferences import InvalidPreference, PreferenceSnapshot
from test_language_corpus import report

NOW = datetime(2026, 12, 18, 6, tzinfo=timezone.utc)                # Friday 18 December 2026, 11:30 in India
TODAY = date(2026, 12, 18)
OFF = "Routines are off. /settings arogya on turns them on."
YOGA = {"do yoga": {"title": "do yoga", "repeat": "daily", "time": "06:00", "offsets": [15]}}


class World(report.World):
    """The corpus world with a store of routines in place of the functions of e0042_00."""

    def __init__(self, saved=None, goals=None, now=NOW, on=True, routines=()):
        super().__init__(saved, goals, now)
        self.review.arogya = arogya.Arogya(self.review)
        self.settings["enabled_domains"] = (["adhyayan"] if goals is not None else []) + (["arogya"] if on else [])
        self.routines, self.days, self.records, self.outcome, self.edits = {}, [], {}, "saved", []
        self.did, self.replies, self.shown = [], [], []
        for name, goal, *created in routines:
            self.add(name, goal, *created)
        self.review.record = self.transport

    def transport(self, method, body):
        if method == "editMessageText":
            self.edits.append(body["text"])
        return {"ok": True, "result": True}

    def add(self, name, goal, created=date(2026, 11, 2), rules=()):
        key = uuid5(UUID(int=7), name.casefold())
        self.routines[key] = [name, goal, datetime(created.year, created.month, created.day, tzinfo=timezone.utc), list(rules)]
        return key

    def mark(self, name, *days, planned=True, marked=True, minutes=None):
        key = uuid5(UUID(int=7), name.casefold())
        self.days += [(key, d, planned, marked, minutes) for d in days]

    def sql(self, statement, args=()):
        row, rows = None, []
        if "beta.routines(" in statement:
            rows = [(key, *values) for key, values in self.routines.items()]
        elif "beta.save_routine(" in statement:
            row = (self.outcome,)
            if self.outcome == "saved":
                self.add(args[2], args[3], date(2026, 12, 18), [args[4]] if args[4] else [])
            self.did.append({"kind": "routine", "name": args[2], "goal": args[3], "rule": args[4]})
        elif "beta.stop_routine(" in statement:
            row = (self.routines.pop(args[2], None) is not None,)
        elif "beta.record_routine(" in statement:
            row = (self.records.setdefault(args[2], [uuid4(), args[3], args[4], args[5]])[0],)
            self.did.append({"kind": "record", "name": self.routines[args[3]][0], "day": args[4].isoformat(), "minutes": args[5]})
        elif "beta.undo_routine_record(" in statement:
            row = next(((self.routines[r][0], day, minutes) for key, r, day, minutes in self.records.values() if key == args[2]), None)
        elif "beta.routine_days(" in statement:
            rows = [d for d in self.days if args[2] <= d[1] <= args[3]]
        else:
            return super().sql(statement, args)
        return Mock(fetchone=lambda: row, fetchall=lambda: rows)

    def button(self, seen, name):
        return self.press(*next((message, data) for message, label, data in seen["buttons"] if label == name))


def saves(world, text):
    seen = world.say(text)
    return [d for d in seen["did"] if d["kind"] == "record"], seen


class Records(unittest.TestCase):
    def test_what_the_owner_says_is_saved_at_once(self):
        for text, minutes, day in (
                ("did yoga 40 minutes", 40, 0), ("yoga ho gaya 40 minute", 40, 0), ("योग हो गया 40 मिनट", 40, 0), ("Did yoga", None, 0), ("yoga done.", None, 0),
                ("yoga ho gaya", None, 0), ("योग हो गया", None, 0), ("I did my yoga for 1 hour today", 60, 0), ("did 40 minutes of yoga", 40, 0),
                ("I've done yoga, 45 min", 45, 0), ("yoga done, 90 min", 90, 0), ("aaj yoga kiya", None, 0), ("maine aaj 30 minute yoga kiya", 30, 0),
                ("did yoga yesterday", None, 1), ("did yoga 40 minutes yesterday", 40, 1), ("yesterday I did yoga for half an hour", 30, 1),
                ("kal yoga ho gaya", None, 1), ("maine kal yoga kiya tha", None, 1), ("कल योग हो गया ४० मिनट", 40, 1), ("finished yoga", None, 0),
                ("yoga kar liya", None, 0), ("योग कर लिया", None, 0), ("YOGA DONE", None, 0)):
            with self.subTest(text=text):
                found, seen = saves(World(YOGA, routines=[("Yoga", 5)]), text)
                self.assertEqual(found, [{"kind": "record", "name": "Yoga", "day": (TODAY - timedelta(days=day)).isoformat(), "minutes": minutes}])
                when = "yesterday" if day else "today"
                self.assertEqual(seen["reply"], f"Saved: Yoga · {when}" + (f" · {arogya.spoken(minutes)}." if minutes else "."))
                self.assertEqual([label for _, label, _ in seen["buttons"]], ["Undo"])

    def test_everything_else_is_answered_as_before(self):
        texts = ("yoga tomorrow at 6 AM", "yoga nahi hua", "yoga ho gaya kya", "yoga ho gaya?", "did I do yoga?", "Did yoga?", "Schedule yoga tomorrow at 6 AM", "Remind me to do yoga at 7 PM",
                 "yoga at 6", "did not do yoga", "I didn't do yoga", "did swimming 40 minutes", "swimming ho gaya", "yoga", "yoga 40 minutes", "did yoga on Monday",
                 "kal yoga karunga", "will do yoga today", "did yoga at 6 AM", "yoga done tomorrow", "move yoga to 7", "Skip yoga tomorrow", "Cancel yoga", "What is on today?",
                 "What’s the tithi today?", "is yoga good for back pain?", "How often did I swim this week?", "stop tracking swimming", "/today", "/help lunar", "yoga kal subah 7 baje")
        for text in texts:
            with self.subTest(text=text):
                self.assertEqual(self.answer(text, True, [("Yoga", 5)]), self.answer(text, None, ()))

    def answer(self, text, on, routines):
        """What is shown. `on` None: a review without the feature."""
        world = World(YOGA, on=bool(on), routines=routines)
        if on is None:
            world.review.arogya = None
        seen = world.say(text)
        return seen["did"], seen["shown"], [label for _, label, _ in seen["buttons"]], seen["error"]

    def test_switched_off_nothing_changes(self):
        for text in ("did yoga 40 minutes", "yoga ho gaya 40 minute", "Track yoga, 5 times a week", "Stop tracking yoga", "How often did I do yoga this week?",
                     "Is hafte kitni baar yoga kiya?", "/help", "/settings", "/today"):
            with self.subTest(text=text):
                self.assertEqual(self.answer(text, False, [("Yoga", 5)]), self.answer(text, None, ()))
        self.assertEqual(World(on=False).say("/arogya")["reply"], OFF)
        self.assertFalse(World(on=False, routines=[("Yoga", 5)]).review.arogya.claims("did yoga", NOW))

    def test_a_length_that_no_day_has(self):
        found, seen = saves(World(routines=[("Yoga", 5)]), "did yoga 25 hours")
        self.assertEqual((found, seen["reply"]), ([], arogya.TOO_LONG))

    def test_undo_says_what_was_removed_and_can_be_pressed_twice(self):
        world = World(routines=[("Yoga", 5)])
        seen = world.say("did yoga 40 minutes")
        world.button(seen, "Undo")
        world.button(seen, "Undo")
        self.assertEqual(world.edits, ["Removed: Yoga · today · 40 min."] * 2)

    def test_undo_of_someone_else_or_of_something_unknown_does_nothing(self):
        world = World(routines=[("Yoga", 5)])
        for data in ("ar/undo/x", f"ar/undo/{uuid4()}", "ar/other", "ar/undo/"):
            world.press(1200, data)
        self.assertEqual(world.edits, [])

    def test_the_day_is_the_day_of_the_message(self):
        world = World(routines=[("Yoga", 5)], now=datetime(2026, 12, 18, 18, 29, 50, tzinfo=timezone.utc))      # read 20 seconds later, after midnight
        m = {**world.sent_message("did yoga", world.now, {"id": 101, "is_bot": False}, {"type": "private", "id": 101})}
        world.did = []
        world.review.message({"update_id": 9, "message": m}, m, world.now + timedelta(seconds=20))
        self.assertEqual(world.did[0]["day"], "2026-12-18")


class Order(unittest.TestCase):
    ALGEBRA = {"Algebra": ["Matrices"]}
    HEALTH = {"Health": ["Yoga", "Diet"]}

    def test_learning_is_on_and_has_no_such_topic(self):
        self.assertEqual(len(saves(World(goals=self.ALGEBRA, routines=[("Yoga", 5)]), "yoga ho gaya 40 minute")[0]), 1)

    def test_a_topic_of_the_same_name_is_asked_about(self):
        for pressed, wanted in (("Routine", "record"), ("Study topic", "study_report")):
            with self.subTest(pressed=pressed):
                world = World(goals=self.HEALTH, routines=[("Yoga", 5)])
                seen = world.say("did yoga 40 minutes")
                self.assertEqual((seen["reply"], seen["did"]), ("Is Yoga here the routine or the study topic?", []))
                self.assertEqual([d["kind"] for d in world.button(seen, pressed)["did"]], [wanted])

    def test_a_topic_is_found_by_the_words_as_written_too(self):
        for topic, text in (("My Yoga", "I completed my yoga 30 min"), ("Yoga", "did my yoga 30 minutes"), ("Meri yoga", "meri yoga ho gayi"), ("Yoga", "mera yoga ho gaya"),
                            ("yoga", "मेरा योग हो गया ३० मिनट"), ("मेरा योग", "मेरा योग हो गया")):
            with self.subTest(topic=topic, text=text):
                world = World(goals={"Health": [topic]}, routines=[("Yoga", 5)])
                seen = world.say(text)
                self.assertEqual((seen["reply"], seen["did"]), ("Is Yoga here the routine or the study topic?", []))
                chosen = world.button(seen, "Study topic")
                self.assertRegex(chosen["reply"] + chosen["shown"], f"(?i){topic}")
                self.assertNotIn("find a topic", chosen["shown"])
        self.assertEqual(len(saves(World(goals={"Health": ["My Yoga"]}, routines=[("Yoga", 5)]), "yoga ho gaya")[0]), 1)       # only the routine fits

    def test_the_study_choice_keeps_the_day_of_the_message(self):
        late = datetime(2026, 12, 20, 18, 29, 30, tzinfo=timezone.utc)                  # Sunday, 23:59:30 in India; the press comes on Monday
        for text, day in (("did yoga 40 minutes", "2026-12-20"), ("did yoga yesterday 40 minutes", "2026-12-19"), ("yoga ho gaya", "2026-12-20")):
            with self.subTest(text=text):
                world = World(goals=self.HEALTH, routines=[("Yoga", 5)], now=late - timedelta(seconds=20))
                seen = world.say(text)
                world.now = late + timedelta(minutes=10)
                world.button(seen, "Study topic")
                if text == "yoga ho gaya":                                              # learning asks how long it was
                    self.assertGreater(world.review.study.pending[0], (world.now + timedelta(minutes=14)).timestamp())
                    world.say("40 min")
                self.assertEqual(world.saved_study[1]["day"], day)

    def test_learning_that_waits_for_an_answer_comes_first(self):
        world = World(goals=self.ALGEBRA, routines=[("Yoga", 5)])
        world.say("I want to learn Sanskrit")
        self.assertTrue(world.review.study.pending)
        self.assertEqual(saves(world, "did yoga 40 minutes")[0], [])

    def test_an_open_question_stays_open(self):
        for before, answer in (("Schedule tea tomorrow at 6", "6 PM"), ("Schedule tea at 7 PM", None), ("Schedule tea tomorrow", None)):
            for text in ("did yoga 40 minutes", "How often did I do yoga this week?", "/arogya"):
                with self.subTest(before=before, text=text):
                    world = World(YOGA, routines=[("Yoga", 5)])
                    asked = world.say(before)
                    seen = world.say(text)
                    self.assertNotIn("still waiting", seen["shown"])
                    drafted = world.button(asked, answer or next(label for _, label, _ in asked["buttons"]))
                    self.assertEqual([(d["kind"], d["title"]) for d in drafted["did"]], [("civil_once", "tea")])
        world = World(YOGA)                                                             # a question of its own takes its place
        asked = world.say("Schedule tea tomorrow at 6")
        world.say("Track yoga")
        self.assertEqual(world.button(asked, "6 PM")["did"], [])

    def test_a_button_after_routines_were_switched_off(self):
        for text, label in (("Track yoga daily", "Save"), ("Track yoga", "5"), ("yoga ho gaya", "Routine")):
            with self.subTest(text=text):
                world = World(goals=self.HEALTH, routines=[("Yoga", 5)] if "gaya" in text else [])
                seen = world.say(text)
                world.settings["enabled_domains"] = ["adhyayan"]
                pressed = world.button(seen, label)
                self.assertEqual((pressed["reply"], pressed["did"]), (OFF, []))

    def test_an_open_preview_stays_and_can_still_be_changed(self):
        for press in (False, True):
            with self.subTest(undo=press):
                world = World(routines=[("Yoga", 5)])
                world.review.draft = draft = report_draft(world)
                seen = world.say("did yoga 40 minutes")
                if press:
                    world.button(seen, "Undo")
                self.assertIs(world.review.draft, draft)

    def test_a_calendar_question_that_waits_comes_first(self):
        world = World(routines=[("Yoga", 5)])
        world.review.pending_intent = (NOW.timestamp() + 900, ("clock", "today"))
        self.assertFalse(world.review.arogya.claims("did yoga", NOW))
        self.assertEqual(world.review.arogya.message(1, "/arogya", {"date": int(NOW.timestamp())}, NOW) is None, False)

    def test_no_model_reads_a_record(self):
        world = World(routines=[("Yoga", 5)])
        update = lambda text: {"message": {"text": text, "date": int(NOW.timestamp())}}
        self.assertIsNone(world.review.candidate(update("did yoga 40 minutes"), NOW))
        self.assertIsNone(world.review.candidate(update("Track swimming 3 times a week"), NOW))


def report_draft(world):
    from dincharya import conversation
    return conversation.remembered('Schedule "tea" on 2026-12-19 at 07:00', "proposal", 7, world.now.astimezone(report.IST), (), None)


class Track(unittest.TestCase):
    def test_with_one_schedule(self):
        for text, name, goal in (("Track yoga, 5 times a week", "Yoga", 5), ("Yoga track karo, hafte mein 5 baar", "Yoga", 5), ("Track yoga 5 days a week", "Yoga", 5),
                                 ("track my yoga five times per week", "Yoga", 5), ("Track yoga daily", "Yoga", 7), ("Track yoga every day", "Yoga", 7), ("Track yoga twice a week", "Yoga", 2),
                                 ("Track yoga once a week.", "Yoga", 1), ("योग ट्रैक करो, हफ्ते में 5 बार", "योग", 5), ("hafte mein 5 baar yoga track karo", "Yoga", 5)):
            with self.subTest(text=text):
                world = World(YOGA)
                seen = world.say(text)
                days = "1 day" if goal == 1 else f"{goal} days"
                self.assertEqual(seen["reply"], f"Routine: {name} · goal {days} a week. Done on this reminder counts: do yoga · Every day at 6:00 AM.")
                self.assertEqual([label for _, label, _ in seen["buttons"]], ["Save", "Don’t save"])
                done = world.button(seen, "Save")
                self.assertEqual([(d["name"], d["goal"], d["rule"]) for d in done["did"]], [(name, goal, world.rules[0].id)])
                self.assertEqual(done["reply"], "Saved. /arogya shows your week.")

    def test_small_words_before_the_number(self):
        for text in ("Track yoga for five days a week", "Track yoga at least 5 times a week", "track yoga about 5 days every week", "Track yoga, for 5 days in a week", "Track yoga on five days of the week",
                     "Track yoga for up to 5 days per week", "Track 5 days of yoga a week", "yoga ko hafte mein kam se kam 5 din track karo", "yoga track karo har hafte 5 din ke liye",
                     "yoga hafte mein lagbhag paanch baar track karo", "योग ट्रैक करो, हफ्ते में कम से कम 5 बार", "योग ट्रैक करो हर हफ्ते पाँच दिन के लिए", "योग को सप्ताह में लगभग 5 दिन ट्रैक करो",
                     "mera yoga track karo hafte mein sirf 5 baar"):
            with self.subTest(text=text):
                self.assertRegex(World(YOGA).say(text)["reply"], r"^Routine: (Yoga|योग) · goal 5 days a week\. Done on this reminder counts: do yoga")

    def test_a_date_or_a_time_is_for_the_calendar(self):
        for text in ("Track practice Sunday noon", "Track practice in two hours", "Track swimming next Friday 7 pm", "Track the match tonight", "Track running at half past six",
                     "track meditation on 25 December", "Track the parcel Monday", "Track yoga daily noon", "शनिवार शाम को दौड़ ट्रैक करो", "रविवार दोपहर को अभ्यास ट्रैक करो", "कल सुबह योग ट्रैक करो",
                     "ravivar dopahar ko practice track karo", "somvar ko yoga track karo", "shanivar shaam ko daud track karo", "Track running weekends", "Track yoga every Monday", "Track walk in the morning", "shaam ko walk track karo", "Track walking at sunrise", "हर मंगलवार योग ट्रैक करो"):
            with self.subTest(text=text):
                self.assertEqual(Records.answer(self, text, True, ()), Records.answer(self, text, None, ()))

    def test_more_than_eight_schedules(self):
        world = World({f"y{n}": {"title": f"Yoga {word}", "repeat": "daily", "time": f"{n + 5:02}:00"} for n, word in enumerate("one two three four five six seven eight nine".split())})
        seen = world.say("Track yoga daily")
        self.assertEqual(seen["reply"], "Which schedule belongs to Yoga? More than eight fit. For another one, name the schedule more exactly.")
        self.assertEqual(len(seen["buttons"]), 9)

    def test_not_saved(self):
        world = World(YOGA)
        self.assertEqual(world.button(world.say("Track yoga, 5 times a week"), "Don’t save")["reply"], "Nothing was saved.")
        self.assertEqual(world.routines, {})

    def test_without_a_number_it_asks(self):
        for text in ("Track yoga", "Yoga track karo", "Track yoga 9 times a week", "Track yoga three to four times a week", "Track yoga 3-4 days a week", "yoga hafte mein 3 ya 4 baar track karo"):
            with self.subTest(text=text):
                world = World(YOGA)
                seen = world.say(text)
                self.assertEqual(seen["reply"], "On how many days a week?")
                self.assertEqual([label for _, label, _ in seen["buttons"]], list("1234567"))
                self.assertIn("goal 4 days a week", world.button(seen, "4")["reply"])
        world = World(YOGA)
        world.say("Track yoga")
        self.assertIn("goal 6 days a week", world.say("6")["reply"])

    def test_several_schedules(self):
        world = World({**YOGA, "evening": {"title": "Yoga class", "repeat": "weekly", "weekdays": ["monday"], "time": "18:00"}})
        seen = world.say("Track yoga, 5 times a week")
        self.assertEqual(seen["reply"], "Which schedule belongs to Yoga?")
        self.assertEqual([label for _, label, _ in seen["buttons"]], ["do yoga · Every day at 6:00 AM", "Yoga class · Every Monday at 6:00 PM", "None of these"])
        chosen = world.button(seen, "Yoga class · Every Monday at 6:00 PM")
        self.assertEqual(chosen["reply"], "Routine: Yoga · goal 5 days a week. This schedule has no reminder, so there is no Done button: Yoga class · Every Monday at 6:00 PM. Tell me: yoga done.")
        world.button(chosen, "Save")
        again = world.say("Track yoga, 4 times a week")                                       # the second one, or only the new goal
        self.assertEqual([label for _, label, _ in again["buttons"]], ["do yoga · Every day at 6:00 AM", "None of these"])
        self.assertEqual(world.button(again, "None of these")["reply"], "Routine: Yoga · goal 4 days a week. Its schedules stay.")

    def test_no_schedule(self):
        self.assertEqual(World().say("Track yoga, 5 times a week")["reply"], "Routine: Yoga · goal 5 days a week. No schedule is called yoga. Only what you tell me counts.")

    def test_what_the_database_refuses(self):
        for outcome, reply in (("study", "That is a study plan. /progress counts it."), ("full", "You already have 10 routines. Stop one first, for example: Stop tracking yoga."),
                               ("taken", "That schedule already counts for another routine."), ("gone", "That schedule changed in the meantime. Please send it again.")):
            world = World(YOGA)
            world.outcome = outcome
            with self.subTest(outcome=outcome):
                self.assertEqual(world.button(world.say("Track yoga, 5 times a week"), "Save")["reply"], reply)

    def test_stop(self):
        for text in ("Stop tracking yoga", "stop tracking my yoga.", "yoga track karna band karo"):
            world = World(YOGA, routines=[("Yoga", 5)])
            with self.subTest(text=text):
                self.assertEqual(world.say(text)["reply"], "Yoga is no longer tracked. Its records and schedule stay.")
                self.assertEqual(world.routines, {})

    def test_the_same_name_in_hindi(self):
        world = World(YOGA, routines=[("Yoga", 5)])
        self.assertEqual(saves(world, "व्यायाम हो गया")[0], [])
        self.assertIn("Routine: Yoga · goal 3 days", world.say("योग ट्रैक करो, हफ्ते में 3 बार")["reply"])


class Week(unittest.TestCase):
    def test_both_weeks(self):
        world = World(YOGA, routines=[("Yoga", 5)])
        world.mark("Yoga", *(date(2026, 12, n) for n in (14, 16, 18)))
        world.mark("Yoga", date(2026, 12, 16), planned=False, minutes=130)
        world.mark("Yoga", date(2026, 12, 15), date(2026, 12, 17), marked=False)
        world.mark("Yoga", *(date(2026, 12, n) for n in (7, 8, 9, 10, 11)))
        want = ("This week (Mon 14 to Sun 20 Dec)\nYoga: 3 of 5 days · 2 h 10 min reported\nNot marked: Tue, Thu\n\n"
                "Last week (7 to 13 Dec)\nYoga: 5 of 5 days")
        for text in ("/arogya", "How often did I do yoga this week?", "how many times did I do yoga this week", "Is hafte kitni baar yoga kiya?", "Is hafte yoga kitni baar kiya",
                     "इस हफ्ते कितनी बार योग किया?", "yoga kitni baar kiya is hafte?", "How often did I do yoga last week?"):
            with self.subTest(text=text):
                self.assertEqual(world.say(text)["reply"], want)

    def test_the_question_is_about_one_routine(self):
        world = World(routines=[("Yoga", 5), ("Walk", 4)])
        self.assertIn("Walk: 0 of 4 days", world.say("/arogya")["reply"])
        self.assertNotIn("Walk", world.say("How often did I do yoga this week?")["reply"])

    def test_today_is_never_not_marked(self):
        world = World(YOGA, routines=[("Yoga", 5)])
        world.mark("Yoga", TODAY, marked=False)
        self.assertNotIn("Not marked", world.say("/arogya")["reply"])

    def test_a_week_over_a_month_and_a_year(self):
        world = World(routines=[("Yoga", 1)], now=datetime(2026, 12, 31, 6, tzinfo=timezone.utc))
        self.assertIn("This week (Mon 28 Dec 2026 to Sun 3 Jan 2027)\nYoga: 0 of 1 day\n\nLast week (21 to 27 Dec)", world.say("/arogya")["reply"])
        world = World(routines=[("Yoga", 1)], now=datetime(2026, 12, 1, 6, tzinfo=timezone.utc))
        self.assertIn("This week (Mon 30 Nov to Sun 6 Dec)", world.say("/arogya")["reply"])

    def test_a_new_routine_has_no_last_week_unless_something_counts(self):
        world = World(routines=[("Yoga", 5, date(2026, 12, 16))])
        self.assertNotIn("Last week", world.say("/arogya")["reply"])
        world.mark("Yoga", date(2026, 12, 9))
        self.assertIn("Last week (7 to 13 Dec)\nYoga: 1 of 5 days", world.say("/arogya")["reply"])

    def test_no_routine(self):
        self.assertEqual(World().say("/arogya")["reply"], "You have no routines yet. For example: Track yoga, 5 times a week")


class Morning(unittest.TestCase):
    def line(self, now=NOW, **more):
        world = World(now=now, **more)
        world.mark("Yoga", date(2026, 12, 14), date(2026, 12, 15), date(2026, 12, 17))
        return world, world.review.arogya.morning_line(now)

    def test_the_line(self):
        both = [("Yoga", 5), ("Walk", 4)]
        self.assertEqual(self.line(routines=both)[1], "Routines this week: Yoga 3 of 5 · Walk 0 of 4.")
        self.assertEqual(self.line(datetime(2026, 12, 21, 2, tzinfo=timezone.utc), routines=both)[1], "Routines last week: Yoga 3 of 5 · Walk 0 of 4.")
        self.assertEqual(self.line()[1], "")
        self.assertEqual(self.line(on=False, routines=both)[1], "")
        self.assertLessEqual(len(self.line(routines=[("x" * 39 + str(n), 5) for n in range(10)])[1]), 250)

    def text(self, world):
        sky = {"text": "Sunrise: 7:12 AM\nTithi at sunrise: Krishna Chaturthi"}
        world.review.lookup = lambda *args, **kwargs: sky
        return daily_notice.morning_text(world.review, NOW)

    def test_in_the_morning_message(self):
        world, line = self.line(routines=[("Yoga", 5)])
        without = self.text(self.line()[0])
        self.assertEqual(self.text(world), without.replace("\n\nSunrise", f"\n\n{line}\n\nSunrise"))
        world.review.arogya.morning_line = Mock(side_effect=RuntimeError)
        with patch.object(daily_notice, "_log"):
            self.assertEqual(self.text(world), without)


class Settings(unittest.TestCase):
    def change(self, text, domains, goals=None):
        world = World(YOGA, goals=goals)
        world.settings["enabled_domains"] = domains
        seen = world.say(text)
        return [d["settings"].get("enabled_domains") for d in seen["did"]], seen["shown"]

    def test_on_and_off_leave_learning_alone(self):
        for text, before, after in (("/settings arogya on", [], ["arogya"]), ("/settings arogya on", ["adhyayan"], ["adhyayan", "arogya"]),
                                    ("/settings arogya off", ["adhyayan", "arogya"], ["adhyayan"]), ("/settings study off", ["adhyayan", "arogya"], ["arogya"]),
                                    ("/settings study on", ["arogya"], ["adhyayan", "arogya"])):
            with self.subTest(text=text, before=before):
                self.assertEqual(self.change(text, before, {"Algebra": []})[0], [after])
        self.assertIn("Routines: off → on. Existing schedules and reminders stay as they are.", self.change("/settings arogya on", [])[1])
        self.assertEqual(self.change("/settings arogya on", ["arogya"]), ([], "Routines are already on."))
        self.assertEqual(self.change("/settings arogya off", []), ([], "Routines are already off."))

    def test_help_only_when_on(self):
        self.assertEqual(World(on=False).say("/help")["reply"], EXAMPLES)
        self.assertEqual(World().say("/help")["reply"], EXAMPLES + arogya.HELP)

    def test_the_snapshot(self):
        make = lambda **settings: PreferenceSnapshot(owner_scope="x", revision=1, settings=settings)
        for domains in ([], ["arogya"], ["adhyayan", "arogya"]):
            self.assertEqual(list(make(enabled_domains=domains).settings["enabled_domains"]), domains)
        for domains in (["arogya", "adhyayan"], ["arogya", "arogya"], ["other"]):
            with self.assertRaises(InvalidPreference):
                make(enabled_domains=domains)

    def test_the_answer_after_confirming_names_routines_and_not_learning(self):
        from dincharya.preference_review import saved_policy
        world = World()
        self.assertTrue(saved_policy(world.review).endswith("\n\nRoutines: on"))
        self.assertNotIn("earning", saved_policy(world.review))


if __name__ == "__main__":
    unittest.main()
