"""Dates, times, lengths, reminders and names of one sentence in three languages. Invented sentences."""
from datetime import date, datetime
import unittest
from zoneinfo import ZoneInfo

from dincharya.intents import understand
from dincharya.read_fields import read_dates, read_fields
from test_language_corpus import report

IST = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 12, 11, 11, 30, tzinfo=IST)                    # a Friday


def exact(text, now=NOW):
    return read_fields(text, now).request()


class Dates(unittest.TestCase):
    TODAY = date(2026, 12, 11)

    def test_one_date_in_every_form(self):
        for text in ("31st December 2028", "31 December 2028.", "December 31, 2028", "Dec 31st 2028", "31 Dec 2028,", "the 31st of December, 2028", "2028-12-31",
                     "2028/12/31", "31/12/2028", "31.12.2028", "31-12-28", "12/31/2028", "३१ दिसंबर २०२८", "31 दिसम्बर 2028"):
            with self.subTest(text=text):
                [found] = read_dates(f"finish by {text}", self.TODAY)
                self.assertEqual((found.days, found.year), ((date(2028, 12, 31),), 2028))

    def test_the_position_lets_the_caller_cut_the_date_out(self):
        text = "Finish algebra by 31st December 2028, 3 hours a week"
        [found] = read_dates(text, self.TODAY)
        self.assertEqual(text[found.start:found.end], "31st December 2028")

    def test_without_a_year_it_is_the_next_one_and_says_so(self):
        for text, day in (("5 March", date(2027, 3, 5)), ("11 Dec", self.TODAY), ("29 February", date(2028, 2, 29)), ("१५ जनवरी", date(2027, 1, 15))):
            [found] = read_dates(text, self.TODAY)
            self.assertEqual((found.days, found.year), ((day,), None), text)

    def test_an_ambiguous_date_has_two_days_and_a_wrong_one_none(self):
        self.assertEqual(read_dates("5/6/2027", self.TODAY)[0].days, (date(2027, 6, 5), date(2027, 5, 6)))
        self.assertEqual(read_dates("5/5/2027", self.TODAY)[0].days, (date(2027, 5, 5),))
        for text in ("31 February 2027", "2027-02-30", "45/45/2027"):
            self.assertEqual(read_dates(text, self.TODAY)[0].days, (), text)
        self.assertEqual(len(read_dates("from 1 March 2027 to 5 April 2027", self.TODAY)), 2)
        self.assertEqual(read_dates("I may march at 5 PM", self.TODAY), [])


class Fields(unittest.TestCase):
    def check(self, *cases):
        for text, wanted in cases:
            with self.subTest(text=text):
                self.assertEqual(exact(text), wanted)

    def test_any_order_in_three_languages(self):
        self.check(
            ("Tomorrow at 7 PM remind me to water the ferns", 'Schedule "water the ferns" on 2026-12-12 at 19:00; at start'),
            ("Pencil in lunch with Tara on Thursday at 1pm for an hour", 'Schedule "lunch with Tara" on 2026-12-17 at 13:00 for 60 minutes'),
            ("aaj shaam 7 baje yoga schedule karo", 'Schedule "yoga" on 2026-12-11 at 19:00'),       # was in local_intent.py
            ("Kal subah 7 baje yoga schedule karo", 'Schedule "yoga" on 2026-12-12 at 07:00'),
            ("har guruvar shaam 7 baje sangeet ki class hai", 'Schedule "sangeet ki class" every Thursday at 19:00'),
            ("शनिवार को सुबह ९ बजे बगीचा साफ करना है", 'Schedule "बगीचा साफ" on 2026-12-12 at 09:00'),
            ("Tara ko kal shaam 6 baje phone karna hai", 'Schedule "Tara ko phone" on 2026-12-12 at 18:00'),
            ("Schedule tea with Tara tomorrow at 4 PM at the club", 'Schedule on 2026-12-12 at 16:00'))

    def test_days(self):
        self.check(*((f"Schedule tea {words} at 4 PM", f'Schedule "tea" on {day} at 16:00') for words, day in (
            ("the day after tomorrow", "2026-12-13"), ("two days after tomorrow", "2026-12-14"), ("a week from today", "2026-12-18"), ("in 3 days", "2026-12-14"),
            ("on Friday 25 December", "2026-12-25"), ("on Monday the 21st", "2026-12-21"), ("on the 3rd of next month", "2027-01-03"),
            ("on Friday next week", "2026-12-18"))))
        for words in ("tomorrow or on Sunday", "on Friday, 26 December", "yesterday", "on 31 April"):
            self.assertIsNotNone(read_fields(f"Schedule tea {words} at 4 PM", NOW).problem, words)

    def test_repeats(self):
        self.check(*((f"Schedule tea {words} at 16:00", f'Schedule "tea" {wanted}') for words, wanted in (
            ("every other day", "every 2 days at 16:00"), ("every Mon, Wed and Fri", "every Monday, Wednesday and Friday at 16:00"),
            ("fortnightly on Tuesday", "every 2 weeks on Tuesday at 16:00"), ("on the 5th and 20th of every month", "every month on the 5th and 20th at 16:00"),
            ("on the last Friday of every month", "on the last Friday of every month at 16:00"), ("every year on 3 March", "every year on 03-03 at 16:00"),
            ("every day for 10 days", "every day at 16:00 for 10 occurrences"),
            ("every day from 1 January to 31 January 2027", "every day at 16:00 starting 2027-01-01 until 2027-01-31"))))
        self.assertEqual(exact("महीने के आखिरी दिन शाम 5 बजे बिल भरना है"), 'Schedule "बिल भरना" every month on the last day at 17:00')
        self.assertIn("every week", read_fields("Schedule tea Monday and Friday at 4 PM", NOW).problem)

    def test_times_and_lengths(self):
        self.check(*((f"Schedule tea tomorrow {words}", f'Schedule "tea" on 2026-12-12 at {wanted}') for words, wanted in (
            ("at noon", "12:00"), ("at half past four in the afternoon", "16:30"), ("at quarter to 5 PM", "16:45"), ("at 1730 hrs", "17:30"), ("at 17:30", "17:30"),
            ("from 11 PM to 1 AM", "23:00 for 120 minutes"), ("3-4 PM", "15:00 for 60 minutes"), ("at 5 PM until 6 PM", "17:00 for 60 minutes"),
            ("at 5 PM for an hour and a half", "17:00 for 90 minutes"), ("shaam saade paanch baje", "17:30"), ("dopahar dhai baje", "14:30"),
            ("raat paune nau baje", "20:45"), ("shaam sava 6 baje, dedh ghante ke liye", "18:15 for 90 minutes"))))
        for words in ("at 4", "at 4:30", "4 baje"):
            self.assertEqual(len(read_fields(f"Schedule tea tomorrow {words}", NOW).clocks), 2, words)
        for words in ("at midnight", "at 25:10", "at 13 PM", "at 5 PM for -5 minutes", "from 5 PM to 4 PM", "at 8 AM and 8 PM"):
            self.assertIsNotNone(read_fields(f"Schedule tea tomorrow {words}", NOW).problem, words)
        self.assertEqual(exact("Remind me in 30 minutes to turn off the stove"), 'Schedule "turn off the stove" on 2026-12-11 at 12:00; at start')
        self.assertEqual(exact("dedh ghante baad dawa yaad dilana"), 'Schedule "dawa" on 2026-12-11 at 13:00; at start')

    def test_to_do_is_not_two(self):
        self.assertEqual(exact("Remind me tomorrow at 5 PM to do laundry"), 'Schedule "do laundry" on 2026-12-12 at 17:00; at start')

    def test_reminders(self):
        self.check(*((f"Schedule tea tomorrow at 4 PM{words}", f'Schedule "tea" on 2026-12-12 at 16:00; {wanted}') for words, wanted in (
            (", remind me 10 minutes before and again at the start", "at start, 10 minutes before"), (" and don't remind me", "none"), (" without a reminder", "none"),
            (" and alert me half an hour early", "30 minutes before"), (", remind me an hour before and 15 minutes before", "15 minutes before, 60 minutes before"),
            (", 1 ghanta pehle bata dena", "60 minutes before"), (", yaad mat dilana", "none"))))
        self.assertEqual(exact("Remind me 30 minutes before my eye test on Monday at 4 PM"), 'Schedule "eye test" on 2026-12-14 at 16:00; 30 minutes before')
        self.assertTrue(read_fields("Remind me 30 minutes before my eye test", NOW).unread)
        self.assertIn("7 days", read_fields("Schedule tea tomorrow at 4 PM, remind me 8 days before", NOW).problem)

    def test_an_unread_word_is_never_dropped(self):
        for text, word in (("Schedule tea daily at 6 AM except Sunday", "except"), ("Schedule tea last Friday at 6 AM", "last"), ("Schedule tea every 5 at 6 AM", "every 5"),
                           ("Schedule tea before lunch tomorrow", "before lunch"), ("Schedule tea tomorrow at 6 PM and cake", "cake")):
            fields = read_fields(text, NOW)
            self.assertIn(word, fields.unread, text)
        self.assertEqual(exact("Schedule weekly review every Friday at 5 PM"), 'Schedule "weekly review" every Friday at 17:00')
        self.assertEqual(exact('Schedule "Tomorrow never ends" on Sunday at 8 PM'), 'Schedule "Tomorrow never ends" on 2026-12-13 at 20:00')


class KalAndParso(unittest.TestCase):
    def test_the_time_of_day_decides(self):
        for hour, minute, kal, parso in ((11, 30, [12], [13]), (0, 15, [11, 12], [12, 13]), (4, 0, [12], [13])):
            now = NOW.replace(hour=hour, minute=minute)
            for word, days in (("kal", kal), ("कल", kal), ("parso", parso), ("परसों", parso)):
                with self.subTest(at=(hour, minute), word=word):
                    fields = read_fields(f"{word} shaam 6 baje chai rakho", now)
                    self.assertEqual([d.day for d in fields.days], days)
                    self.assertEqual(bool(fields.notes), len(days) == 1)
        self.assertEqual([d.day for d in read_fields("aane wale kal shaam 6 baje chai rakho", NOW.replace(hour=0)).days], [12])

    def test_the_preview_says_it_and_after_midnight_there_are_buttons(self):
        self.assertIn("Kal = tomorrow", understand("kal shaam 6 baje chai rakho", NOW).note)
        asked = understand("kal shaam 6 baje chai rakho", NOW.replace(hour=0, minute=15))
        self.assertEqual([request for _, request in asked.options],
                         ['Schedule "chai" on 2026-12-11 at 18:00', 'Schedule "chai" on 2026-12-12 at 18:00'])


class Conversation(unittest.TestCase):
    def test_a_question_has_buttons_that_finish_the_request(self):
        for text, button, at in (("Schedule tea tomorrow at 4", "4 PM", "16:00"), ("har din subah chai", "7 AM", "07:00"), ("Schedule tea on 5/6/2027 at 4 PM", "Sat, 5 Jun 2027", "16:00")):
            with self.subTest(text=text):
                world = report.World()
                seen = world.say(text)
                self.assertEqual(seen["did"], [])
                [done] = world.press(*next((message, data) for message, label, data in seen["buttons"] if label == button))["did"]
                self.assertEqual((done["title"], done["time"]), ("chai" if "chai" in text else "tea", at))

    def test_what_is_no_request(self):
        for text in ("Did you schedule tea tomorrow at 6 AM?", "Tea with Tara was nice today at 4 PM", "Should I schedule tea tomorrow at 6 AM?",
                     "Move tea to 7 PM", "Schedule tea every Diwali at 6 PM"):
            self.assertEqual([d for d in report.World().say(text)["did"] if report.is_change(d)], [], text)

    def test_reads_in_ordinary_words(self):
        saved = {"tea": dict(title="Tea", repeat="once", day="2026-12-14", time="16:00", minutes=30), "walk": dict(title="Walk", repeat="once", day="2026-12-14", time="16:15")}
        for text, wanted in (("What do I have on Monday?", "4:00 PM to 4:30 PM · Tea"), ("somvar ko kya hai", "4:15 PM · Walk"), ("Am I free on Monday at 4 PM?", "You are busy"),
                             ("Am I free on Monday from 5 PM to 6 PM?", "You are free"), ("When am I free on Monday afternoon?", "12:00 PM to 4:00 PM"),
                             ("When is my next walk?", "Mon, 14 Dec 2026, 4:15 PM"), ("Any clashes this week?", "Tea and Walk"), ("mera agla hafta dikhao", "Tea")):
            with self.subTest(text=text):
                self.assertIn(wanted, report.World(saved).say(text)["reply"])

    def test_a_day_that_is_over_says_so(self):
        self.assertIn("That day is over", report.World().say("What did I have on 2026-12-01?")["reply"])
        self.assertIn("Yesterday · Thu, 10 Dec 2026", report.World().say("What did I have yesterday?")["reply"])

    def test_a_tithi_repeat_in_other_words(self):
        meant = understand("har purnima ko shaam 7 baje deepak jalana hai, 1 ghanta pehle yaad dilana", NOW)
        self.assertEqual(meant.text, "Schedule deepak jalana every purnima at 7:00 pm; 60 minutes before")
        self.assertIn("not supported", understand("Schedule tea 2 days before every Purnima at 7 PM", NOW).reply)


if __name__ == "__main__":
    unittest.main()
