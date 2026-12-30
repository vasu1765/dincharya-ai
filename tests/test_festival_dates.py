"""Festival dates from the table, and the read-only lunar look-ups. The expected dates come from the published sources, not from the code."""
from datetime import date, datetime, timezone
import importlib.util
import json
from pathlib import Path
import unittest

from dincharya.daily_observance import SPELLINGS, TABLE, observance_reply
from dincharya.lunar_dates import lunar_dates

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("corpus_report_festival", ROOT / "scripts/corpus-report.py")
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)


class FestivalTests(unittest.TestCase):
    def setUp(self):
        self.world = report.World()                     # 11 December 2026

    def say(self, text, *expect, drafts=0):
        seen = self.world.say(text)
        self.assertIsNone(seen["error"], text)
        for part in expect:
            self.assertIn(part, seen["shown"], text)
        found = [d for d in seen["did"] if report.is_change(d)]
        self.assertEqual(len(found), drafts, (text, seen["shown"]))
        return found[0] if found else seen

    def test_the_table_agrees_with_the_evidence_in_the_repository(self):
        folder = ROOT / "prototypes/panchang"
        table = {(name, day) for name, _, day, _ in TABLE}
        raw = (folder / "festival-reference-evidence.json").read_text()
        for name, day in (("ram navami", "2026-03-26"), ("ganesh chaturthi", "2026-09-14"), ("janmashtami", "2026-09-04"), ("raksha bandhan", "2026-08-28"),
                          ("dussehra", "2026-10-20"), ("diwali", "2026-11-08"), ("maha shivaratri", "2027-03-06")):
            self.assertIn((name, day), table)
            self.assertIn(day, raw)
        raw = (folder / "observance-validation.json").read_text()
        for name, day in (("ram navami", "2027-04-15"), ("maha shivaratri", "2027-03-06"), ("ganesh chaturthi", "2027-09-04"), ("janmashtami", "2027-08-25")):
            self.assertIn((name, day), table)
            self.assertIn(day, raw)
        self.assertEqual({name for name, *_ in TABLE}, set(SPELLINGS))
        self.assertTrue(all(tradition and source and date.fromisoformat(day) for _, tradition, day, source in TABLE))

    def test_every_date_of_2028_has_two_sources(self):
        rows = {name: (day, source) for name, _, day, source in TABLE if day.startswith("2028")}
        self.assertEqual({name: day for name, (day, _) in rows.items()}, {
            "maha shivaratri": "2028-02-23", "raksha bandhan": "2028-08-05", "janmashtami": "2028-08-13", "ganesh chaturthi": "2028-08-23",
            "dussehra": "2028-09-27", "diwali": "2028-10-17"})
        self.assertTrue(all(source.count(",") == 1 for _, source in rows.values()))
        self.say("When is Diwali in 2028?", "17 October 2028, Tuesday", "Drik Panchang, timeanddate.com")

    def test_a_question_is_answered_from_the_table(self):
        for text, *expect in (
                ("When is Diwali in 2027?", "29 October 2027, Friday", "Drik Panchang", "in 322 days"), ("When is Diwali?", "29 October 2027"),
                ("Dussehra kab hai", "09 October 2027"), ("When is Janmashtami?", "Smarta and Vaishnava", "25 August 2027"),
                ("When is Ram Navami this year?", "Smarta", "26 March 2026", "ISKCON", "27 March 2026"), ("महाशिवरात्रि कब है?", "06 March 2027"),
                ("What date is Ganesh Chaturthi next year?", "04 September 2027"), ("When is Rakhi?", "17 August 2027")):
            self.say(text, *expect)

    def test_upcoming_dates_are_checked_sourced_and_in_order(self):
        for text in ("Which festivals are coming?", "Show upcoming festivals", "Show me the upcoming festivals", "List festivals", "/observance upcoming",
                     "आने वाले त्योहार कौन से हैं?", "आगामी त्यौहार दिखाओ", "आने वाले त्योहारों की सूची दिखाओ", "Aane wale tyohar dikhao",
                      "Kaun se tyohar aane wale hain?", "कौन से त्योहार आने वाले हैं?", "Agle festivals kaun se hain?"):
            with self.subTest(text=text):
                result = self.say(text, "Delhi", "Drik Panchang", "Government of India", "checked dates")
                self.assertEqual((result["did"], result["buttons"]), ([], []))
                shown = result["shown"]
                dates = ["06 March 2027", "15 April 2027", "17 August 2027", "25 August 2027", "04 September 2027",
                         "09 October 2027", "29 October 2027", "23 February 2028", "05 August 2028", "13 August 2028",
                         "23 August 2028", "27 September 2028", "17 October 2028"]
                self.assertEqual([shown.index(day) for day in dates], sorted(shown.index(day) for day in dates))
                self.assertNotIn("08 November 2026", shown)
                self.assertNotIn("03 April 2028", shown)
                self.assertNotIn("04 April 2028", shown)

    def test_year_limits_and_disagreements_keep_all_available_traditions(self):
        self.world = report.World(now=datetime(2026, 2, 17, tzinfo=timezone.utc))
        for text in ("Which festivals are coming this year?", "Is saal ke tyohar batao", "इस साल के त्योहार बताओ"):
            seen = self.say(text, "Smarta", "26 March 2026", "ISKCON", "27 March 2026", "traditions differ", "08 November 2026")
            self.assertNotIn("2027", seen["shown"])
            self.assertNotIn("15 February 2026", seen["shown"])
        self.say("Festivals in 2028", "Ram Navami", "no checked date", "timeanddate.com")
        for text in ("Next festival?", "Agla tyohar kab hai?", "अगला त्योहार कब है?"):
            next_one = self.say(text, "26 March 2026", "27 March 2026", "traditions differ")
            self.assertNotIn("Diwali", next_one["shown"])
        self.say("Upcoming festivals in 2027", "06 March 2027", "29 October 2027")
        self.world = report.World(now=datetime(2026, 3, 26, 18, 31, tzinfo=timezone.utc))
        seen = self.say("When is the next festival?", "27 March 2026", "ISKCON", "traditions differ")
        self.assertNotIn("26 March 2026", seen["shown"])
        self.say("अगले साल के त्योहार", "06 March 2027", "29 October 2027")
        self.say("२०२७ के त्योहार", "06 March 2027", "29 October 2027")
        self.say("Which festivals are coming in 2029?", "no checked dates", "2029")
        self.say("When is Holi?", "calendars differ")

    def test_upcoming_includes_today_by_ist_and_never_wraps_after_the_table(self):
        self.world = report.World(now=datetime(2028, 10, 16, 18, 31, tzinfo=timezone.utc))
        self.say("Upcoming festivals", "Today", "17 October 2028", "Diwali")
        self.world = report.World(now=datetime(2028, 10, 17, 18, 31, tzinfo=timezone.utc))
        for text in ("Upcoming festivals", "/observance upcoming", "आने वाले त्योहार"):
            seen = self.say(text, "no checked dates", "17 October 2028")
            self.assertNotIn("Diwali", seen["shown"])

    def test_glossary_leaves_lookups_and_reminders_alone(self):
        for text in ("What is Ekadashi?", "Ekadashi ka matlab kya hai?", "एकादशी क्या है?", "एकादशी का मतलब क्या है?", "/help lunar"):
            seen = self.say(text, "Ekadashi", "11th Tithi", "Shukla", "Krishna", "fast")
            self.assertEqual((seen["did"], seen["buttons"]), ([], []), text)
        self.assertEqual(self.say("Is tomorrow Ekadashi?")["did"][0]["kind"], "panchang")
        self.assertEqual(self.say("When is the next Ekadashi?")["did"][0]["kind"], "lunar_search")
        self.say("Remind me 2 days before Diwali at 9 AM", drafts=1)
        self.say("Schedule Puja every Shukla Ekadashi at 6 AM", "Should I schedule only")

    def test_a_read_leaves_the_clock_question_open(self):
        for phrase in ("/observance upcoming", "Which festivals are coming?", "Ekadashi kya hai?"):
            with self.subTest(phrase=phrase):
                self.world = report.World()
                self.say("Remind me two days before Diwali", "What time")
                self.say(phrase)
                got = self.say("9 AM", drafts=1)
                self.assertEqual((got["date"], got["time"]), ("2027-10-27", "09:00"))

    def test_only_the_complete_question_is_claimed(self):
        from dincharya.daily_observance import festival_question
        for text in ("What are my upcoming appointments?", "Show festivals in Mumbai", "2027 festivals in 2028", "Are there festivals next week?",
                     "Upcoming festivals at 7 PM", "List festivals and schedule tea tomorrow at 5 PM", "What is Ekadashi fasting time?",
                     "What is Ekadashi in 2027?", "Remind me to check upcoming festivals", "Do not list festivals"):
            self.assertIsNone(festival_question(text, self.world.now), text)
        self.assertEqual(self.say("What are my upcoming appointments?")["did"][0]["kind"], "agenda_upcoming")

    def test_a_date_outside_the_table_is_refused_and_never_calculated(self):
        self.say("When is Diwali in 2029?", "no checked date for Diwali in 2029", "2026, 2027 and 2028")
        self.say("When is Ram Navami in 2028?", "no checked date for Ram Navami in 2028")     # one source only for ISKCON
        self.say("When is Holi?", "no checked date for Holi", "calendars differ")
        self.say("When is Dhanteras?", "no checked date for Dhanteras")
        self.say("Remind me 2 days before Diwali 2029 at 9 AM", "no checked date")
        self.say("Remind me one week before Diwali 2026 at 9 AM", "already passed")
        self.say("Remind me one day before Ram Navami 2026 at 9 AM", "traditions differ")
        self.assertIn("no checked date", observance_reply("/observance ram navami 2040"))
        self.assertIn("/observance diwali 2027", observance_reply("/observance"))

    def test_days_beside_a_festival_are_one_dated_preview(self):
        for text, title, day, at in (
                ("Remind me 2 days before Diwali at 9 AM", "Get ready for Diwali", "2027-10-27", "09:00"),
                ("Remind me the day before Janmashtami at 9 AM", "Get ready for Janmashtami", "2027-08-24", "09:00"),
                ("Schedule cleaning a week after Diwali 2027 at 5 PM", "cleaning", "2027-11-05", "17:00"),
                ("Schedule puja on Diwali at 6 PM", "puja", "2027-10-29", "18:00"),
                ("Remind me to buy fruit 3 days before Ram Navami at 5 PM", "buy fruit", "2027-04-12", "17:00"),
                ("दिवाली से एक दिन पहले शाम 6 बजे सफाई याद दिलाना", "सफाई", "2027-10-28", "18:00")):
            got = self.say(text, " is on ", drafts=1)
            self.assertEqual((got["kind"], got["title"], got["date"], got["time"]), ("civil_once", title, day, at), text)

    def test_a_missing_or_doubtful_time_is_asked(self):
        seen = self.say("Remind me 2 days before Diwali", "Diwali is on Fri, 29 Oct 2027", "What time on Wed, 27 Oct 2027?")
        message, _, data = next(b for b in seen["buttons"] if b[1] == "9 AM")
        self.assertEqual([(d["date"], d["time"]) for d in self.world.press(message, data)["did"]], [("2027-10-27", "09:00")])
        self.say("Remind me 2 days before Janmashtami", "What time")
        got = self.say("5:30 PM", drafts=1)
        self.assertEqual((got["title"], got["date"], got["time"]), ("Get ready for Janmashtami", "2027-08-23", "17:30"))
        seen = self.say("Remind me a day before Ram Navami at 9", "9 AM or 9 PM")
        message, _, data = seen["buttons"][1]
        self.assertEqual([(d["date"], d["time"]) for d in self.world.press(message, data)["did"]], [("2027-04-14", "21:00")])

    def test_a_dated_preview_can_be_changed(self):
        self.say("Remind me 2 days before Janmashtami at 9 AM", drafts=1)
        self.assertEqual(self.world.say("make it 10 AM")["did"][-1]["time"], "10:00")

    def test_what_stays_refused(self):
        for text in ("Remind me 2 days before Diwali every year at 9 AM", "Remind me every Diwali at 9 AM", "Schedule cleaning the day after Holi at 10 AM",
                     "Don't remind me 2 days before Diwali at 9 AM", "Remind me 2 days before Diwali lunch at 9 AM", "Skip yoga on Diwali",
                     "Schedule Smarta Ekadashi on 2026-12-20 at 06:00"):
            self.say(text)
        self.assertEqual(self.say('Schedule "2 days before Diwali" tomorrow at 9 AM', drafts=1)["date"], "2026-12-12")
        self.assertEqual(self.say("Schedule Janmashtami lunch on 2027-08-25 at 1 PM", drafts=1)["title"], "Janmashtami lunch")

    def test_lunar_dates_match_the_reviewed_files(self):
        profile = json.loads((ROOT / "tools/uat/isolated/fixtures/lunar/forecast/purnimanta-11.profile").read_text())
        seen = self.say("Shukla Ekadashi dates in 2027")
        self.assertEqual([f"{date.fromisoformat(f['day']):%d %b %Y}".lstrip("0") in seen["shown"] for f in profile["forecasts"]], [True] * 10)
        self.say("When is the next Ekadashi?", "Shukla Ekadashi: Sun, 20 Dec 2026, in 9 days")
        self.say("Krishna Ekadashi kab hai", "3 Jan 2027")
        self.say("How many days until Amavasya?", "7 Jan 2027, in 27 days")
        self.say("When is Purnima in March 2027?", "only a part", "15 Mar 2027")
        self.say("When is Ekadashi in 2030?", "no checked dates", "31 Dec 2027")

    def test_other_sentences_are_left_alone(self):
        self.assertEqual(self.say("Is tomorrow Ekadashi?")["did"][0]["kind"], "panchang")
        for text in ("Schedule yoga every Ekadashi at 6 AM", "Shukla Ekadashi 6 AM", "next Ekadashi at 6 AM", "When is my next Ekadashi puja?"):
            self.assertFalse([d for d in self.world.say(text)["did"] if d["kind"] == "lunar_search"], text)


class LunarAnswerTests(unittest.TestCase):
    """The rows of the database, turned into an answer."""

    def ask(self, text, *rows, today=date(2027, 1, 1)):
        from datetime import datetime
        from unittest.mock import Mock
        conn = Mock()
        conn.execute.return_value.fetchall.return_value = [tuple(date.fromisoformat(v) if isinstance(v, str) and v[:2] == "20" else v for v in row) for row in rows]
        return lunar_dates(conn, 101, 102, text, datetime(today.year, today.month, today.day, 9))

    def test_no_rows_and_a_gap_are_never_filled(self):
        self.assertIn("no checked dates", self.ask("/tithi purnima"))
        rows = ((15, "2026-12-01", "2027-01-10", "2026-12-23", "2026-12-23", "selected"), (15, "2027-02-01", "2027-03-01", "2027-02-20", "2027-02-20", "selected"))
        self.assertNotIn("20 Feb", self.ask("/tithi purnima", *rows))
        self.assertIn("20 Feb", self.ask("/tithi purnima 2027-02", *rows))
        self.assertIn("no Purnima falls in it", self.ask("/tithi purnima 2027-01", *rows))

    def test_a_withheld_date_wins_over_a_selected_one(self):
        rows = ((15, "2027-01-01", "2027-03-01", "2027-01-22", "2027-01-22", "selected"), (15, "2027-01-01", "2027-03-01", "2027-01-22", None, "guarded"))
        self.assertIn("too close to sunrise", self.ask("/tithi purnima", *rows))

    def test_the_days_are_named(self):
        rows = ((15, "2027-01-01", "2027-03-01", "2027-01-22", "2027-01-22", "selected"),)
        self.assertIn(", today", self.ask("/tithi purnima", *rows, today=date(2027, 1, 22)))
        self.assertIn(", tomorrow", self.ask("/tithi purnima", *rows, today=date(2027, 1, 21)))

    def test_a_wrong_command_shows_an_example(self):
        for text in ("/tithi", "/tithi monday", "/tithi purnima 2027-13", "/tithi krishna purnima", "/tithi ekadashi 0", "/tithi ekadashi 0000"):
            self.assertIn("/tithi ekadashi", self.ask(text), text)


if __name__ == "__main__":
    unittest.main()
