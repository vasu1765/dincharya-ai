"""Everyday sentences of the M6 fixes (docs/engineering/PERSONAL-REQUIREMENTS-A.md). For each item: sentences with the result the owner
means, written before the change, and sentences that must stay as they are. Today is Friday 11 December 2026, 11:30 in Delhi."""
import importlib.util
from datetime import date, time
from pathlib import Path
import re
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("corpus_report", ROOT / "scripts/corpus-report.py")
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)
SAVED = report.read(report.REVIEWS[2][0])["saved"]
GOALS = {"Algebra": ["Matrices", "Vectors", "Yesterday"], "Sanskrit grammar": ["Sandhi", "Samasa"]}


class Sentences(unittest.TestCase):
    def setUp(self):
        started = patch.dict("os.environ", {"DINCHARYA_MODEL_MODE": "mock"})
        started.start()
        self.addCleanup(started.stop)

    def world(self, saved=(), goals=None):
        return report.World({name: SAVED[name] for name in saved}, goals)

    def said(self, text, saved=(), goals=None, world=None):
        world = world or self.world(saved, goals)
        for turn in text.split(" >> "):
            seen = world.say(turn)
        self.assertIsNone(seen["error"], text)
        return world, seen

    def drafts(self, *cases):
        """(text, saved names, the fields of the one draft). Titles are compared as written."""
        for text, saved, want in cases:
            with self.subTest(text=text):
                _, seen = self.said(text, saved)
                self.assertEqual(len(seen["did"]), 1, (seen["did"], seen["reply"]))
                got = seen["did"][0]
                self.assertEqual({k: got.get(k) for k in want}, want)

    def asks(self, *cases):
        """(text, saved names, what the question or the refusal is about). Nothing is drafted."""
        for text, saved, about in cases:
            with self.subTest(text=text):
                _, seen = self.said(text, saved, GOALS)
                self.assertFalse([d for d in seen["did"] if report.is_change(d) or d["kind"].startswith("study_")], seen["did"])
                self.assertRegex(seen["reply"], about)


class PeriodInTheSentenceTests(Sentences):
    """Item 6: a number of days or a month belongs to the repeat, not to the title."""

    def test_the_end_is_understood(self):
        tuesday, daily = dict(kind="civil_weekly", weekdays=["tuesday"], date="2027-01-05", until="2027-01-31", time="17:00"), dict(kind="civil_daily", until=None)
        self.drafts(
            ("Schedule yoga for 10 days every day at 6 AM", (), dict(daily, title="yoga", count=10, time="06:00")),
            ("Remind me every Tuesday in January to call Ravi at 5 PM", (), dict(tuesday, title="call Ravi", offsets=[0])),
            ("Schedule physiotherapy every Monday for 6 weeks at 10 AM", (), dict(kind="civil_weekly", title="physiotherapy", count=6, date="2026-12-14")),
            ("Schedule swimming for 3 months every Saturday at 8 AM", (), dict(kind="civil_weekly", title="swimming", until="2027-03-11", date="2026-12-12")),
            ("agle do hafte roz shaam 7 baje walk", (), dict(daily, title="walk", count=14, time="19:00")),
            ("जनवरी में हर मंगलवार शाम 5 बजे रवि को फोन", (), dict(tuesday, title="रवि को फोन")),
            ("Book a strength class for 4 weeks every Monday and Thursday at 7 AM", (), dict(title="strength class", count=8, weekdays=["monday", "thursday"])),
            ("Schedule evening walk daily this month at 6 PM", (), dict(kind="civil_daily", title="evening walk", until="2026-12-31", date="2026-12-11")),
            ("Schedule yoga for 10 days with Ravi every day at 6 AM", (), dict(daily, title="yoga with Ravi", count=10)),
            ("Schedule rent reminder every month on the 1st for 6 months at 9 AM", (), dict(kind="civil_monthly", count=6, date="2027-01-01")))

    def test_a_doubt_is_asked_and_never_an_endless_title(self):
        self.asks(("every Tuesday in January to call Ravi", (), "(?i)time"), ("Schedule gym 5 times every Monday at 6 AM", (), "5 times"),
                  ("Schedule yoga for 10 days challenge every day at 6 AM", (), "challenge"), ("Schedule yoga every month in January at 6 AM", (), "January"),
                  ("Schedule yoga for 10 days every day at 6 AM until 31 January", (), "(?i)last date|not both"),
                  ("Schedule yoga daily from January to March at 6 AM", (), "last date"), ("Schedule yoga for 10 days from tomorrow at 6 AM", (), "every day for 10 days"),
                  ("Schedule plan next month every Sunday at 6 PM", (), "next month"))

    def test_names_with_numbers_and_months_stay(self):
        self.drafts(
            ('Schedule "yoga for 10 days" every day at 6 AM', (), dict(title="yoga for 10 days", count=None)),
            ("Schedule Class for 10 year olds every Monday at 6 AM", (), dict(title="Class for 10 year olds")),
            ("Schedule March for Peace every Sunday at 7 PM", (), dict(title="March for Peace")),
            ("Schedule dinner for 10 every Sunday at 8 PM", (), dict(title="dinner for 10")),
            ("Schedule Spanish course for 3 months tomorrow at 6 PM", (), dict(kind="civil_once", title="Spanish course for 3 months")),
            ("Schedule 100 Days of Code every day at 9 PM", (), dict(title="100 Days of Code", count=None)),
            ("Schedule yoga every day at 6 AM for 10 days", (), dict(title="yoga", count=10)))


class StartInWordsTests(Sentences):
    """A repeat that starts on a day said in words."""

    def test_the_first_day_is_understood(self):
        daily = dict(kind="civil_daily", time="06:00")
        self.drafts(
            ("Yoga every day at 6 AM starting Monday", (), dict(daily, title="Yoga", date="2026-12-14")),
            ("Schedule yoga every day from tomorrow at 6 AM", (), dict(daily, title="yoga", date="2026-12-12")),
            ("Schedule swimming every Tuesday at 7 AM starting next week", (), dict(kind="civil_weekly", title="swimming", date="2026-12-15")),
            ("somvar se roz subah 6 baje yoga", (), dict(daily, title="yoga", date="2026-12-14")),
            ("सोमवार से रोज़ सुबह 6 बजे योग", (), dict(daily, title="योग", date="2026-12-14")),
            ("Schedule walk daily from Monday for 10 days at 6 PM", (), dict(title="walk", date="2026-12-14", time="18:00", count=10)),
            ("Schedule walk daily at 6 PM from Monday until 31 January", (), dict(title="walk", date="2026-12-14", until="2027-01-31")),
            ("Schedule yoga every day for 10 days starting tomorrow at 6 AM", (), dict(daily, title="yoga", date="2026-12-12", count=10)),
            ("कल से 5 दिन तक रोज रात 9 बजे दवाई", (), dict(title="दवाई", date="2026-12-12", time="21:00", count=5)),
            ("Starting Wednesday, remind me every day at 8 AM to take vitamins", (), dict(kind="civil_daily", title="take vitamins", date="2026-12-16")),
            ("Schedule call Ravi every Friday from tomorrow at 5 PM", (), dict(kind="civil_weekly", title="call Ravi", date="2026-12-18")),
            ("Schedule yoga every 2 days starting Monday at 6 AM", (), dict(kind="civil_daily", title="yoga", date="2026-12-14", interval=2)))

    def test_an_unclear_start_is_asked(self):
        self.asks(("Schedule swimming every day at 7 AM starting next week", (), "(?i)which day next week"),
                  ("Schedule yoga every day at 6 AM starting Friday", (), "(?i)today"),
                  ("Schedule yoga daily from Monday to Friday at 6 AM", (), "every week"))

    def test_other_sentences_stay(self):
        self.drafts(('Schedule "Starting Monday" every day at 6 AM', (), dict(kind="civil_daily", title="Starting Monday", date="2026-12-12")),
                    ("Schedule walk from Monday at 6 PM", (), dict(kind="civil_once", title="walk", date="2026-12-14")),
                    ("Schedule yoga every day from Monday to 31 January at 6 AM", (), dict(kind="civil_daily", title="yoga", date="2026-12-14", until="2027-01-31")),
                    ("Schedule work from home every Monday at 9 AM", (), dict(kind="civil_weekly", title="work from home", date="2026-12-14")),
                    ("Schedule yoga every day from 14 December at 6 AM", (), dict(kind="civil_daily", title="yoga", date="2026-12-14")))
        self.asks(("Schedule Fresh start Monday every Monday at 6 AM", (), "."))
        for text, says in (("Stop gym from Monday", "no date before Mon, 14 Dec 2026"), ("Pause gym from Monday", "only now, not on a later date"), ("gym somvar se band karo", "no date before Mon, 14 Dec 2026")):
            with self.subTest(text=text):
                _, seen = self.said(text, ("gym", "ravi"))
                self.assertIn(says, seen["reply"])


class ImpossibleCountTests(Sentences):
    """A count, interval or period that is zero, negative or absurdly large is asked about: never read as 1, never an error."""

    def test_it_is_asked_in_a_plain_sentence(self):
        for text in ("Remind me every 0 weeks on Monday for 2 weeks at 8 AM", "Schedule yoga every 0 days at 6 AM", "Schedule rent every 0 months for 6 months at 10 AM",
                     "har 0 din subah 6 baje yoga", "हर 0 दिन सुबह 6 बजे योग", "Schedule yoga every -2 days for 10 days at 6 AM", "Schedule yoga for -5 days every day at 6 AM",
                     "Schedule yoga for 0 weeks every Monday at 6 AM", "Schedule yoga for 9999 years every Monday at 6 AM", "Schedule yoga for 9999 months every Monday at 6 AM",
                     "Schedule yoga for 999999999999 days every day at 6 AM", "Schedule yoga every 99999 days at 6 AM", "Schedule walk in 9999 weeks at 6 PM", "Schedule walk in 0 days at 6 PM",
                     "Schedule walk 9999 weeks from tomorrow at 6 PM", "Schedule yoga every 0 days from Monday at 6 AM", "Shopping 0 days before Diwali at 9 AM", "Shopping 9999 weeks after Diwali at 9 AM",
                     "Schedule dentist tomorrow at 5 PM >> push it by 9999 weeks", "Schedule dentist tomorrow at 5 PM >> every 0 days", "Schedule dentist tomorrow at 5 PM >> 0 days later",
                     "Make gym every 0 days", "Pause gym for 0 days",
                     "Schedule yoga every 2 days for 0 weeks at 6 AM", "Schedule yoga every 2 days for 9999 years at 6 AM", "Schedule yoga for 10 days every 0 days at 6 AM",
                     "Schedule yoga every 2 weeks on Monday for -3 months at 6 AM", "har 2 din 0 hafte tak subah 6 baje yoga", "har 2 din 9999 saal tak subah 6 baje yoga",
                     "0 hafte tak har 2 din subah 6 baje yoga", "हर 2 दिन 0 हफ्ते तक सुबह 6 बजे योग", "हर 2 दिन 9999 साल के लिए सुबह 6 बजे योग",
                     "Schedule dentist tomorrow at 5 PM >> every 2 days for 0 weeks", "Make gym every 2 days for 9999 years"):
            with self.subTest(text=text):
                _, seen = self.said(text, ("gym",))
                self.assertFalse([d for d in seen["did"] if not d["kind"].startswith("agenda")], seen["did"])
                self.assertIsNone(seen["error"])
                self.assertRegex(seen["reply"], "(?i)is not possible|between 1 and")

    def test_a_report_long_ago_is_asked(self):
        for text in ("I studied Vectors 9999 weeks ago for 40 minutes", "/done Vectors 40 min 9999 weeks ago", "/done Vectors 40 min 0 days ago"):
            with self.subTest(text=text):
                world, seen = self.said(text, world=self.world(goals=GOALS))
                self.assertIsNone(world.saved_study)
                self.assertRegex(seen["reply"], "(?i)which day did you study")

    def test_possible_counts_and_names_stay(self):
        self.drafts(("Schedule yoga every 2 days for 10 days at 6 AM", (), dict(kind="civil_daily", title="yoga", interval=2, count=5)),
                    ("Schedule walk in 10 weeks at 6 PM", (), dict(kind="civil_once", title="walk", date="2027-02-19")),
                    ('Schedule "0 day review" every Monday at 6 PM', (), dict(kind="civil_weekly", title="0 day review")),
                    ("Schedule 100 Days of Code every day at 9 PM", (), dict(kind="civil_daily", title="100 Days of Code")),
                    ("Schedule review in 2027 every Monday at 6 PM", (), dict(kind="civil_weekly", title="review", until="2027-12-31")))


class EverydaySentencesTests(Sentences):
    """Item 7: more ways to say an ordinary thing."""

    def test_they_are_understood(self):
        self.drafts(
            ("Asha ke saath wali meeting cancel", ("asha", "ravi", "standup"), dict(kind="cancel", target="Meeting with Asha")),
            ("रवि वाली मीटिंग रद्द करो", ("asha", "ravi"), dict(kind="cancel", target="Meeting with Ravi")),
            ("subah wali walk 7 baje kar dijiye", ("mwalk", "ewalk", "yoga"), dict(kind="modify", target="Morning walk", time="07:00")),
            ("Gym 45 minutes instead of 60", ("gym", "yoga"), dict(kind="modify", target="Gym", duration=45, time="07:00")),
            ("Gym at 8 am instead", ("gym", "yoga"), dict(kind="modify", target="Gym", time="08:00")),
            ("डेंटिस्ट का अपॉइंटमेंट शनिवार को कर दो", ("dentist", "gym"), dict(kind="modify", target="Dentist", date="2026-12-12", time="16:30")),
            ("दिवाली से दो दिन पहले सुबह 9 बजे सफाई", (), dict(kind="civil_once", title="सफाई", date="2027-10-27", time="09:00")),
            ("Schedule call tomorrow at 5 PM >> 6 tomorrow, 5 is too early", (), dict(kind="civil_once", title="call", date="2026-12-12", time="18:00")))

    def test_questions_and_lists_are_answered(self):
        for text, says in (("What do I have on Monday and when is Diwali?", r"14 Dec[\s\S]*29 October 2027|29 Oct 2027"), ("Is Dussehra in September or October next year?", "October 2027"),
                           ("दिवाली कितने दिन बाद है?", "29 October 2027"), ("How many days until Diwali?", "29 October 2027")):
            with self.subTest(text=text):
                _, seen = self.said(text)
                self.assertRegex(seen["reply"], says)
        world, seen = self.said("Wake up at 6 and gym at 7 on Sunday morning")
        found = [world.press(message, data)["did"][0] for message, _, data in seen["buttons"]]
        self.assertEqual([(d["title"], d["date"], d["time"]) for d in found], [("Wake up", "2026-12-13", "06:00"), ("gym", "2026-12-13", "07:00")])

    def test_what_is_no_wish_still_asks(self):
        self.asks(("I finished Sandhi and Samasa", (), "(?i)one"), ("Ravi said cancel the meeting", ("asha", "ravi"), "."), ("I finished the laundry", (), "."),
                  ("If I am free tomorrow, gym at 7 AM and yoga at 8 AM", (), "."), ("Ravi ko tabla seekhna hai", (), "."))
        self.drafts(("Lunch with Asha tomorrow at 1 PM", ("asha", "ravi"), dict(kind="civil_once", title="Lunch with Asha")),
                    ("Meeting with Neha at 5 PM tomorrow", ("asha", "ravi"), dict(kind="civil_once", title="Meeting with Neha")))


class SunTests(Sentences):
    """Item 9: sunrise and sunset are the answer, not an apology."""

    def test_only_the_sun_is_answered(self):
        for text, day in (("When is sunrise tomorrow?", "12 Dec"), ("What time is sunset today?", "11 Dec"), ("kal suryoday kab hai?", "12 Dec"), ("कल सूर्योदय कब है?", "12 Dec"),
                          ("Sunrise and sunset on Sunday", "13 Dec"), ("Sunrise time on 25 December", "25 Dec"), ("aaj suryast kitne baje hai", "11 Dec"),
                          ("When does the sun rise tomorrow?", "12 Dec"), ("What time will the sun set on Sunday?", "13 Dec"), ("आज सूर्यास्त कितने बजे है?", "11 Dec"), ("sunset", "11 Dec")):
            with self.subTest(text=text):
                _, seen = self.said(text)
                self.assertRegex(seen["reply"], rf"^\w+, {day} 2026 · New Delhi \(IST\)\nSunrise: 7:04 AM · Sunset: 5:25 PM$")

    def test_other_questions_stay(self):
        for text, begins in (("What is the tithi tomorrow?", "Sat, 12 Dec"), ("What is the sunrise and tithi tomorrow?", "Sat, 12 Dec"), ("/panchang 2026-12-12", "Sat, 12 Dec"),
                             ("What is the nakshatra tomorrow?", "I don’t have the Nakshatra yet"), ("Sunrise and nakshatra tomorrow?", "I don’t have the Nakshatra yet")):
            with self.subTest(text=text):
                _, seen = self.said(text)
                self.assertTrue(seen["reply"].startswith(begins) and "Tithi at sunrise" in seen["reply"], seen["reply"])
        self.asks(("Remind me at sunrise tomorrow to do yoga", (), "."))
        self.drafts(("Schedule sunset walk tomorrow at 5 PM", (), dict(kind="civil_once", title="sunset walk")))


class ReportOfAnEarlierDayTests(Sentences):
    """Item 11: a report counts for the day that it names, and the revision date follows."""

    def reported(self, text, world=None):
        world, seen = self.said(text, world=world or self.world(goals=GOALS))
        return world.saved_study, seen

    def test_the_day_counts(self):
        for text, kind, minutes, day, due in (
                ("I studied Vectors yesterday, 40 min", "partial", 40, "2026-12-10", "2026-12-11"),
                ("Yesterday I finished Vectors in 1 hour", "done", 60, "2026-12-10", "2026-12-11"),
                ("kal maine Vectors 40 minute padha", "partial", 40, "2026-12-10", "2026-12-11"),
                ("Vectors kal khatam ho gaya, 30 min", "done", 30, "2026-12-10", "2026-12-11"),
                ("I practised Vectors on Wednesday for 30 minutes", "partial", 30, "2026-12-09", "2026-12-10"),
                ("/done Vectors 40 min yesterday", "done", 40, "2026-12-10", "2026-12-11"),
                ("/partial Vectors 20 min on 8 December", "partial", 20, "2026-12-08", "2026-12-09"),
                ("I studied Vectors two days ago for 25 min", "partial", 25, "2026-12-09", "2026-12-10"),
                ("कल मैंने Vectors 40 मिनट पढ़ा", "partial", 40, "2026-12-10", "2026-12-11"),
                ("I revised Vectors for 30 min last Monday", "partial", 30, "2026-12-07", "2026-12-08"),
                ("Day before yesterday I read Vectors for 45 minutes", "partial", 45, "2026-12-09", "2026-12-10"),
                ("I finished Vectors yesterday >> 40 min", "done", 40, "2026-12-10", "2026-12-11")):
            with self.subTest(text=text):
                saved, seen = self.reported(text)
                self.assertIsNotNone(saved, seen["reply"])
                body = saved[1]
                self.assertEqual((body["kind"], body["minutes"], body["day"], body["revision"]["due"]), (kind, minutes, day, due))
                self.assertIn(f"{date.fromisoformat(day):%d %b %Y}", seen["shown"])

    def test_a_newer_report_keeps_its_revision_date(self):
        world = self.world(goals=GOALS)
        world.reports = [dict(id=2, day="2026-12-11", kind="done", minutes=30, score=None, out_of=None, topic="Vectors", goal="Algebra")]
        saved, seen = self.reported("I studied Vectors yesterday, 40 min", world)
        self.assertEqual((saved[1]["day"], saved[1]["revision"]), ("2026-12-10", None))
        self.assertIn("newer report", seen["shown"])

    def test_a_full_history_leaves_the_revision_date(self):
        """100 rows are the most that can be read, newest report first. If the oldest is after the reported day, a later report can be
        missing; if it is not, the list reaches back far enough and a daily learner keeps getting revision dates."""
        def world(rows, day):
            world = self.world(goals=GOALS)
            world.reports = [dict(id=n, day=day, kind="done", minutes=30, score=None, out_of=None, topic="Matrices", goal="Algebra") for n in range(rows, 0, -1)]
            return world

        for rows, day, kept in ((100, "2026-12-11", True), (100, "2026-12-10", False), (100, "2026-12-01", False), (99, "2026-12-11", False)):
            with self.subTest(rows=rows, day=day):
                full = world(rows, day)
                full.revisions = {"Vectors": (1, "2026-12-14")}
                saved, seen = self.reported("I studied Vectors yesterday, 40 min", full)
                self.assertEqual((saved[1]["day"], saved[1]["minutes"], saved[1]["revision"] is None), ("2026-12-10", 40, kept))
                self.assertEqual("stays as it is: 14 Dec 2026" in seen["shown"], kept, seen["shown"])
        saved, _ = self.reported("I studied Vectors yesterday, 40 min", world(100, "2026-12-11"))      # its first date: there is none to keep
        self.assertEqual(saved[1]["revision"]["due"], "2026-12-11")

    def test_today_and_the_future_stay(self):
        for text in ("I studied Vectors, 40 min", "/done Vectors 40 min", "I studied Vectors today for 40 minutes"):
            with self.subTest(text=text):
                saved, _ = self.reported(text)
                self.assertEqual((saved[1]["day"], saved[1]["revision"]["due"]), ("2026-12-11", "2026-12-12"))
        saved, _ = self.reported("/done Yesterday 20 min")
        self.assertEqual((saved[1]["day"], saved[1]["minutes"]), ("2026-12-11", 20))
        for text in ("/done Vectors 40 min tomorrow", "kal Vectors padhna hai", "I finished the laundry yesterday", "Study Vectors tomorrow at 7 PM", "I will study Vectors on Monday for 40 min"):
            with self.subTest(text=text):
                self.assertIsNone(self.reported(text)[0])


class ReferencesTests(Sentences):
    """Item 12: what /resource saved can be read back."""

    def asked(self, text):
        world = self.world(goals=GOALS)
        world.references = {"Vectors": [("book", "Chapter 2", None), ("link", "https://example.org/x", "https://example.org/x"), ("video", "Lecture 3", "https://example.org/v")]}
        _, seen = self.said(text, world=world)
        return world, seen

    def test_they_are_listed(self):
        for text in ("/resource Vectors", "/resource Algebra / Vectors", "Show my references for Vectors", "What references do I have for Vectors?", "Vectors ke references dikhao",
                     "What did I save for Vectors?", "Which books did I save for Vectors?", "/resource Algebra", "/resource", "/resources", "List the links for Vectors", "Vectors के रेफरेंस दिखाओ"):
            with self.subTest(text=text):
                world, seen = self.asked(text)
                self.assertIsNone(world.saved_study)
                self.assertRegex(seen["reply"], r"Algebra / Vectors\nbook · Chapter 2\nlink · https://example.org/x\nvideo · Lecture 3 · https://example.org/v$")
        self.assertRegex(self.asked("/resource Matrices")[1]["reply"], "^No references are saved for Algebra / Matrices")

    def test_saving_and_other_sentences_stay(self):
        for text, title in (("/resource Vectors book Chapter 5", "Chapter 5"), ("/resource Vectors https://example.org/y", "https://example.org/y")):
            with self.subTest(text=text):
                self.assertEqual(self.asked(text)[0].saved_study[1]["title"], title)
        for text in ("/resource Vectors book", "What did I save for dinner?", "/resource Botany"):
            with self.subTest(text=text):
                world, seen = self.asked(text)
                self.assertIsNone(world.saved_study)
                self.assertNotIn("Chapter 2", seen["reply"].replace("book Chapter 2.", ""))
        _, seen = self.asked("Read Vectors notes tomorrow at 5 PM")
        self.assertEqual(seen["did"][0]["kind"], "civil_once")


class LunarTitleTests(Sentences):
    """Item 20: a lunar title is written as the owner wrote it."""

    def pending(self, text):
        _, seen = self.said(text)
        return seen["pending"].get("title"), seen["pending"].get("tithi"), seen

    def test_titles_as_written(self):
        for text, title, tithi in (
                ("Schedule Yoga every Ekadashi at 6 AM", "Yoga", 11), ("Remind me to Call Ravi every Purnima at 7 PM", "Call Ravi", 15),
                ("Schedule Truth or Dare every Purnima at 8 PM", "Truth or Dare", 15), ('Schedule "Truth or Dare" every Purnima at 8 PM', "Truth or Dare", 15),
                ("हर पूर्णिमा को सुबह 6 बजे Satyanarayan Puja", "Satyanarayan Puja", 15), ("Har Ekadashi subah 6 baje Vishnu Puja", "Vishnu Puja", 11),
                ("Schedule Ganga Snan yearly on Kartika Purnima at 5 AM", "Ganga Snan", 15), ('Schedule "Puja in Kitchen" every Purnima at 6 AM', "Puja in Kitchen", 15),
                ('Schedule “Do not disturb” every Amavasya at 9 PM for 30 mins', "Do not disturb", 15), ('Schedule "Ekadashi katha" every Purnima at 6 AM; 30 mins before', "Ekadashi katha", 15),
                ("Schedule every Purnima at 6 AM >> Meet Asha", "Meet Asha", 15), ("schedule मंदिर Visit every Purnima at 6 AM", "मंदिर Visit", 15)):
            with self.subTest(text=text):
                got, number, seen = self.pending(text)
                self.assertEqual((got, number), (title, tithi), seen["reply"])

    def test_alternatives_and_refusals_stay(self):
        self.asks(("Schedule Puja every Purnima or Amavasya at 6 AM", (), "."), ("Schedule puja or yoga every Purnima at 6 AM", (), "one answer"),
                  ("Schedule Puja in Mumbai every Purnima at 6 AM", (), "Delhi"), ("Schedule Puja every Purnima at 6 or 7 AM", (), "."),
                  ("Schedule Puja every Purnima at 6 AM until 31 January", (), "end date"), ("Don't schedule Yoga every Ekadashi at 6 AM", (), "."))
        self.assertEqual(self.pending("schedule yoga every Ekadashi at 6 AM")[0], "yoga")


class MorningMessageTests(Sentences):
    """Item 21: the morning message in ordinary words leads to the preview of the setting."""

    def test_the_setting_is_previewed(self):
        for text, at in (("Send me the morning message at 7", "07:00"), ("Morning message at 6:30 AM please", "06:30"), ("Subah ka message 7 baje bhejo", "07:00"),
                         ("सुबह का संदेश 7 बजे भेजना", "07:00"), ("Change the morning message to 8 AM", "08:00"), ("Turn on the morning message at 7:15", "07:15"),
                         ("I want the morning message at 6 every day", "06:00"), ("Can you send me the morning summary at 7 AM?", "07:00"), ("Set my morning message to 07:45", "07:45"),
                         ("morning message saade saat baje bhejo", "07:30")):
            with self.subTest(text=text):
                _, seen = self.said(text, ("mwalk", "yoga"))
                self.assertEqual([(d["kind"], d["settings"].get("morning_message")) for d in seen["did"]], [("settings_change", at)], seen["reply"])

    def test_it_can_be_turned_off(self):
        for text in ("Turn off the morning message", "Stop the morning message", "morning message band karo"):
            with self.subTest(text=text):
                world = self.world(("mwalk",))
                world.settings["morning_message"] = "07:00"
                _, seen = self.said(text, world=world)
                self.assertEqual([(d["kind"], "morning_message" in d["settings"]) for d in seen["did"]], [("settings_change", False)], seen["reply"])

    def test_without_a_time_or_the_function(self):
        self.asks(("Send me a morning message", (), "(?i)time"))
        world = self.world()
        world.review.daily_notices = False
        _, seen = self.said("Send me the morning message at 7", world=world)
        self.assertEqual(seen["did"], [])

    def test_other_messages_stay(self):
        self.drafts(("Schedule morning message to team at 7 AM tomorrow", (), dict(kind="civil_once", title="morning message to team")),
                    ("Remind me to send the morning message to Ravi tomorrow at 7 AM", (), dict(kind="civil_once", time="07:00")),
                    ("Move the morning walk to 7 AM", ("mwalk",), dict(kind="modify", target="Morning walk", time="07:00")))
        self.asks(("Send Ravi a good morning message at 7", (), "."), ("Did you send the morning message to Asha at 7?", (), "."), ("My morning message to Ravi was at 7", (), "."))


class ConfirmedRepeatTests(Sentences):
    """Item 8: Confirm replaces the preview, so it repeats the reminders."""

    def confirmed(self, text, status="active"):
        world, seen = self.said(text)
        draft = seen["did"][0]
        world.review.journal_application.decide.return_value = (status, "editMessageText", "ticket", draft["title"], date.fromisoformat(draft["date"]),
                                                                time.fromisoformat(draft["time"]), draft["duration"])
        world.review.callback = type(world.review).callback.__get__(world.review)
        with patch("dincharya.daily_live.UUID", side_effect=str), patch("dincharya.daily_review.UUID", side_effect=str):
            return world.press(seen["buttons"][0][0], "confirm/proposal")["shown"]

    def test_repeats_show_their_reminders(self):
        for text, want in (("Schedule yoga every day at 6 AM; 10 minutes before", "10 min before"), ("Schedule gym every Monday and Friday at 7 AM; 1 day before, 1 hour before", "1 day before, 1 hour before"),
                           ("Remind me every Sunday at 11 AM to call Mom", "at start"), ("Schedule rent every month on the 1st at 9 AM; at start", "at start"),
                           ("Schedule medicine every day at 9 PM; none", "none"), ("Schedule standup weekdays at 10 AM; 5 minutes before", "5 min before"),
                           ("Schedule insurance every year on 07-15 at 10 AM; 7 days before", "7 days before"), ("roz subah 6 baje yoga, 15 minute pehle yaad dilana", "15 min before"),
                           ("Schedule class every 2 weeks on Monday at 7 PM; 30 minutes before", "30 min before"), ("हर सोमवार शाम 7 बजे क्लास, 1 घंटा पहले याद दिलाना", "1 hour before")):
            with self.subTest(text=text):
                self.assertRegex(self.confirmed(text), rf"^Confirmed · .+\n.+\nFirst: .+\nReminders: {re.escape(want)}$")
        self.assertRegex(self.confirmed("Schedule yoga every day at 6 AM; 10 minutes before", "replaced"), r"\nReminders: 10 min before$")

    def test_other_outcomes_stay(self):
        for status in ("cancelled", "expired", "kept", "conflict"):
            with self.subTest(status=status):
                self.assertNotIn("Reminders", self.confirmed("Schedule yoga every day at 6 AM; 10 minutes before", status))
        self.assertNotIn("Reminders", self.confirmed("Schedule dentist tomorrow at 5 PM; 1 hour before"))      # read from the database (decision_reminders)


if __name__ == "__main__":
    unittest.main()
