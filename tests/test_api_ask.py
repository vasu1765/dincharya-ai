"""POST /v1/ask: the bot's own answers to questions, and never an answer to a sentence that would change something. The sentences are those
of the development corpora (never the unseen ones), without a database, network or model."""
from collections import Counter
from contextlib import contextmanager
from datetime import timedelta
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [p for p in (str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")) if p not in sys.path]

import learning_corpus                                                                  # noqa: E402
from dincharya.api import asking, reader, views                                         # noqa: E402
from dincharya.chintan import HELP                                                      # noqa: E402
from test_api_views import FIXTURES, NOW, ON, database, fixture, uid, utc  # noqa: E402

corpus = learning_corpus.base


@contextmanager
def lookup(answer):
    with patch.object(reader, "calendar", reader.Calendar(lookup=answer)) as sky:
        try:
            yield
        finally:
            sky.worker.shutdown()


def drafts(kind):
    return corpus.is_change({"kind": kind}) or kind in learning_corpus.DRAFTS or kind in ("study_goal", "study_report", "study_plan")


def asked_in(world, text):
    world.did, world.replies, world.shown = [], [], []
    with patch.object(reader, "calendar", Mock(lookup=world.calendar)):
        return asking.answer(reader.Reader(world.review.conn, 101, 102), world.now + timedelta(seconds=20), text)


class Corpora(unittest.TestCase):
    def count(self, cases, make):
        """What /ask says to each sentence alone, beside what Telegram does with it alone."""
        found = Counter()
        for case in cases:
            telegram = make(case).say(case["text"])
            said = asked_in(make(case), case["text"])
            wanted = [item["kind"] for expect in (case["expect"] if isinstance(case["expect"], list) else [case["expect"]]) if expect["outcome"] == "do"
                      for item in expect.get("items") or [expect]]
            changes = any(drafts(d["kind"]) for d in telegram["did"]) or not case.get("context") and any(map(drafts, wanted))
            group = "change" if changes else "fragment" if case.get("context") else "read" if wanted else "other"
            found[group, said["kind"]] += 1
            with self.subTest(case["id"]):
                if changes:
                    self.assertIn(said["kind"], ("change", "unknown"), case["text"])
                if said["kind"] == "answer" and telegram["reply"]:
                    self.assertEqual(said["text"].removesuffix(HELP), telegram["reply"])
                if said["kind"] == "change":
                    self.assertEqual(said["text"], case["text"].strip())
        return found

    def test_no_change_is_answered(self):
        total = Counter()
        with patch.dict("os.environ", {"DINCHARYA_MODEL_MODE": "mock"}):
            for name in ("language", "phrases", "review", "review-2"):
                file = corpus.read(ROOT / f"tests/corpus/{name}.json")
                total += self.count(file["cases"], lambda case: corpus.world_of({**case, "context": ()}, file))
            total += self.count(learning_corpus.load() + learning_corpus.generated(), lambda case: learning_corpus.LearningWorld(case.get("learning", True)))
        self.assertEqual({kind for group, kind in total if group == "change"}, {"change"}, total)
        self.assertGreaterEqual(total["change", "change"], 892)
        self.assertGreaterEqual(total["read", "answer"], 129)
        self.assertEqual(total["read", "unknown"], 0)


def agenda(first, last, elapsed):
    """beta.ui_agenda_v2 for the day of the example files."""
    return [(a["title"], utc(a["starts"]), utc(a["ends"]), a["duration_minutes"]) for a in fixture("agenda.day")["appointments"]
            if str(first) <= a["starts"][:10] <= str(last)]


class Answers(unittest.TestCase):
    def ask(self, text, settings=ON, **calls):
        source = database(settings, **{"ui_agenda_v2": agenda, "ui_status": [(0, 0, 0)], "to_regprocedure": [(True,)], **calls})
        return views.ask(source, NOW, text)

    def test_example_files(self):
        text = "Tue, 9 Feb 2027 · नई दिल्ली (IST)\nसूर्योदय: 7:04 AM · सूर्यास्त: 6:06 PM\nसूर्योदय पर तिथि: शुक्ल तृतीया\nLunar month: Magha\nशुक्ल तृतीया · आरम्भ 1:06 AM"
        with lookup(lambda question, detailed: dict(text=text, context=None)):
            for entry in json.loads((FIXTURES / "index.json").read_text()):
                if entry["path"] == "/v1/ask":
                    with self.subTest(entry["file"]):
                        settings = {} if "part-off" in entry["file"] else ON
                        self.assertEqual(self.ask(entry["body"]["text"], settings), fixture(entry["file"].removesuffix(".json")))

    def test_screens(self):
        for text, link in (("/status", "settings/status"), ("/settings", "settings"), ("/bills", "area/bills"), ("/bills 2026", "area/bills"), ("/arogya", "area/routines"),
                           ("/steps Yoga", "area/routines"), ("/chintan", "area/reflection"), ("/progress", "area/learning"), ("/progress Algebra", f"area/learning/{uid(41)}"),
                           ("/review", "area/learning"), ("/history", "area/learning"), ("/rules", "calendar/schedules"), ("/rules paused", f"schedule/{uid(9)}"),
                           ("When is my dentist appointment?", "calendar/schedules"), ("What's on this week?", "calendar/week/2027-02-09"), ("/yesterday", "calendar/day/2027-02-08"),
                           ("/help", None), ("When is Maha Shivaratri?", None)):
            with self.subTest(text):
                said = self.ask(text)
                self.assertEqual(said["kind"], "answer", said)
                if link:
                    self.assertEqual(said["link"], link)

    def test_changes_to_the_parts(self):
        for text in ("Paid electricity bill 1240", "Track the water bill", "Stop tracking the electricity bill", "Did yoga 40 minutes", "Track yoga, 5 times a week",
                     "Stop tracking yoga", "/steps Yoga | Breathe", "/chintan add What was hard?", "/chintan time 9 PM", "/chintan off", "/quiz Matrices", "/recall Matrices",
                     "/explain Matrices", "/card Matrices | Q | A", "/done Matrices 40 min", "/settings arogya off", "/settings set default_duration 30", "/settings study off",
                     "/held", "/abort", "Pause yoga", "Resume swimming", "Turn off the morning message", "Move the 4 PM dentist to 5 PM",
                     "What's on today and cancel yoga"):
            with self.subTest(text):
                self.assertEqual({k: v for k, v in self.ask(text).items() if k in ("kind", "text", "link")}, dict(kind="change", text=text, link=None))

    def test_parts_that_are_off(self):
        for text, link in (("/bills", "area/bills"), ("/arogya", "area/routines"), ("/progress", "area/learning")):
            said = self.ask(text, {})
            self.assertEqual((said["kind"], said["link"]), ("answer", link))
            self.assertRegex(said["text"], "(?:is|are) off")
        self.assertEqual(self.ask("Track yoga, 5 times a week", {})["kind"], "change")

    def test_two_questions(self):
        said = self.ask("What's on today and which bills are open?")
        self.assertIn(said["kind"], ("answer", "change", "unknown"))
        said = self.ask("What's on today and when is Maha Shivaratri?")
        self.assertEqual(said["kind"], "answer")
        self.assertRegex(said["text"], r"Dentist[\s\S]*6 March 2027")

    def test_each_question_stands_alone(self):
        source = database(ui_agenda_v2=agenda)
        self.assertEqual(views.ask(source, NOW, "Move the dentist")["kind"], "change")
        self.assertNotEqual(views.ask(source, NOW, "at 5 PM")["kind"], "answer")

    def test_the_calendar_can_fail(self):
        with lookup(lambda *asked: 1 / 0), self.assertRaises(reader.CalendarUnavailable):
            self.ask("What is the tithi today?")

    def test_the_database_can_fail(self):
        from psycopg import OperationalError

        def gone(*args):
            raise OperationalError
        for text, call in (("/bills", "bills"), ("/arogya", "routines"), ("/progress", "load"), ("/today", "ui_agenda_v2")):
            with self.subTest(text), self.assertRaises(OperationalError):
                self.ask(text, **{call: gone})

    def test_only_reads_reach_the_database(self):
        conn = asking.Reads(database().conn)
        for statement in ("SELECT beta.ui_reply(%s,%s,%s)", "SELECT * FROM beta.ui_availability_v2(%s,%s,%s,%s)", "SELECT adhyayan.draft(%s,%s)", "SELECT 1",
                          "SELECT * FROM beta.bills(%s,%s), beta.pay_bill(%s)", "DELETE FROM beta.bill", "SELECT * FROM beta.bills(%s,%s); DROP TABLE beta.bill"):
            with self.subTest(statement), self.assertRaises(asking.Change):
                conn.execute(statement, (101, 102))
        with self.assertRaises(asking.Change):
            conn.transaction()

    def test_odd_texts(self):
        for text in ("?", "।", "/", "x" * 1000, "a\nb", "@#$%", "🙂", "1" * 400, "/foo", "  Tell me a joke  ", "What is on 30 February?", "0" * 30 + ":00"):
            with self.subTest(text[:20]):
                said = self.ask(text)
                self.assertIn(said["kind"], ("unknown", "change"))
                self.assertTrue(said["text"])


if __name__ == "__main__":
    unittest.main()
