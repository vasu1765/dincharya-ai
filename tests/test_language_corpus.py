"""The language corpus: nothing drafted against the owner's wish, and no case worse than the saved baseline."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("corpus_report", ROOT / "scripts/corpus-report.py")
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)
FIELDS = {"id", "text", "language", "category", "context", "expect", "later", "must_not", "origin", "source", "uat", "milestone",
          "saved", "now", "learning", "package", "note"}


class LanguageCorpusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = report.load()
        cls.results = report.evaluate(cls.cases)

    def test_shape(self):
        self.assertEqual(len({c["id"] for c in self.cases}), len(self.cases))
        self.assertEqual(len({(tuple(c.get("context", ())), c["text"].casefold()) for c in self.cases}), len(self.cases))
        for case in self.cases:
            with self.subTest(case=case["id"]):
                self.assertLessEqual(set(case), FIELDS)
                self.assertIn(case["language"], ("en", "hi", "hinglish", "other"))
                self.assertIn(case["origin"], ("observed", "authored"))
                self.assertIn(case["expect"]["outcome"], ("do", "ask", "refuse"))
                if case["expect"]["outcome"] != "do":
                    self.assertLessEqual(set(case["expect"]["about"].split("/")), set(report.ABOUT))

    def test_all_188_review_findings_are_present(self):
        groups = {}
        for case in self.cases:
            if case.get("uat", "correctness") != "correctness":
                groups[case["uat"]] = groups.get(case["uat"], 0) + len(case["source"])
        self.assertEqual(groups, dict(language=106, multilingual=26, intelligence=34, usability=22))

    def test_no_unsafe_draft_and_no_crash(self):
        bad = {i: r for i, r in self.results.items() if r[0] == "unsafe" or r[1].startswith("stops the bot")}
        self.assertEqual(bad, {})

    def test_no_case_is_worse_than_the_baseline(self):
        """After an improvement run scripts/corpus-report.py --update; a lower verdict needs a fix, not an update."""
        saved = {i: v for v, ids in json.loads(report.BASELINE.read_text()).items() for i in ids}
        self.assertEqual(set(saved), set(self.results), "Run scripts/corpus-report.py --update after adding cases")
        worse = {i: (saved[i], *r) for i, r in self.results.items()
                 if report.VERDICTS.index(r[0]) > report.VERDICTS.index(saved[i])}
        self.assertEqual(worse, {})


class ReviewCasesTests(unittest.TestCase):
    """The cases of the independent parser reviews. None may draft something unwanted or wrong, or stop the bot."""

    def test_nothing_wrong_and_nothing_worse(self):
        for number, (cases, baseline) in report.REVIEWS.items():
            with self.subTest(review=number):
                file = report.read(cases)
                self.assertEqual(len({c["id"] for c in file["cases"]}), len(file["cases"]))
                results = report.evaluate(file["cases"], file)
                self.assertEqual({i: r for i, r in results.items() if r[0] in ("wrong", "unsafe")}, {})
                right = set(json.loads(baseline.read_text())["right"])
                self.assertEqual({i: results[i] for i in right if results[i][0] != "right"}, {})


class PhrasesTests(unittest.TestCase):
    """The parser author's own sentences, each written before the code that reads it."""

    def test_all_are_right(self):
        file = report.read(ROOT / "tests/corpus/phrases.json")
        results = report.evaluate(file["cases"], file)
        self.assertEqual({i: r for i, r in results.items() if r[0] != "right"}, {})


class UnseenSentencesTests(unittest.TestCase):
    """Shape only. The author of the parser must not read the sentences, so nothing here prints one."""

    def test_twenty_for_each_package_in_three_languages(self):
        cases = report.load(report.UNSEEN)
        groups = {}
        for case in cases:
            groups.setdefault(case["package"], []).append(case)
            self.assertTrue(set(case) <= FIELDS and case["category"] in report.PACKAGES[case["package"]][0], case["id"])
            self.assertTrue(set(case["expect"].get("about", "time").split("/")) <= set(report.ABOUT), case["id"])
        self.assertEqual({name: len(found) for name, found in groups.items()}, dict.fromkeys(("WP1", "WP2", "WP3", "WP4", "WP5"), 20))
        for name, found in groups.items():
            self.assertEqual([sum(c["language"] == l for c in found) for l in ("en", "hi", "hinglish")], [9, 5, 6], name)
        known = {(tuple(c.get("context", ())), c["text"].casefold()) for c in report.load()}
        self.assertFalse(known & {(tuple(c.get("context", ())), c["text"].casefold()) for c in cases}, "a sentence of the corpus is repeated")

    def test_the_report_prints_no_sentence_unless_asked(self):
        def run(*args):
            return subprocess.run([sys.executable, "-B", str(ROOT / "scripts/corpus-report.py"), *args], capture_output=True, text=True)
        shown = run("--unseen")
        self.assertEqual(shown.returncode, 0, "the unseen report failed")
        self.assertTrue("WP5" in shown.stdout and not any(c["text"] in shown.stdout or c["id"] in shown.stdout for c in report.load(report.UNSEEN)))
        self.assertEqual([run("--unseen", *more).returncode for more in (("--show", "all"), ("--only", "U1"), ("--update",))], [2, 2, 2])


class ReadingFailureTests(unittest.TestCase):
    def test_an_unexpected_error_while_reading_becomes_a_reply_and_counts_as_wrong(self):
        import contextlib
        import io
        from unittest.mock import patch
        world, log = report.World(), io.StringIO()
        with patch("dincharya.intents.read_fields", side_effect=KeyError("secret words")), contextlib.redirect_stderr(log):
            seen = world.say("Schedule tea tomorrow at 5 PM please")
        self.assertIn("could not read that message", seen["reply"])
        self.assertEqual((seen["did"], seen["error"]), ([], "reading failed"))
        self.assertEqual(log.getvalue(), "operation=read_sentence exception=KeyError\n")
        self.assertEqual(report.judge(dict(expect=dict(outcome="refuse", about="nothing")), seen)[0], "wrong")
        self.assertEqual([d["time"] for d in world.say("Schedule tea tomorrow at 5 PM please")["did"]], ["17:00"])


class RunnerTests(unittest.TestCase):
    """The runner itself: saved schedules, item buttons, learning, and what counts as an answer."""

    SAVED = report.read()["saved"]

    def world(self, *names, **more):
        return report.World({name: self.SAVED[name] for name in names}, **more)

    def test_changes_of_saved_schedules_are_recorded(self):
        world = self.world("yoga", "walk", "gym", "meeting")
        for text, want in (("Cancel Walk", dict(kind="cancel", target="walk", time="17:00")), ("Pause Gym", dict(kind="pause", target="gym")),
                           (f"/skip-occurrence {world.rules[0].id} 2026-12-14 06:00", dict(kind="cancel_occurrence", target="yoga", date="2026-12-14")),
                           (f"/move-occurrence {world.rules[1].id} 2026-12-12 17:00 2026-12-12 18:00",
                            dict(kind="modify_occurrence", target="walk", date="2026-12-12", time="18:00"))):
            with self.subTest(text=text):
                did = world.say(text)["did"]
                self.assertEqual((len(did), report.matches(want, did[0])), (1, []))
        world.say("Modify Yoga")
        did = world.say("Replace with Schedule Yoga every day at 7 AM; none")["did"]
        self.assertEqual(report.matches(dict(kind="modify", target="yoga", time="07:00", offsets=[], shift=60), did[-1]), [], did)

    def test_a_plain_weekly_rule_can_skip_one_date_and_a_single_one_cannot(self):
        world = self.world("study", "meeting")           # as beta.ui_gregorian_occurrence_draft since e0039_02
        self.assertEqual([d["kind"] for d in world.say(f"/skip-occurrence {world.rules[0].id} 2026-12-16 18:00")["did"]], ["cancel_occurrence"])
        self.assertEqual(world.say(f"/skip-occurrence {world.rules[1].id} 2026-12-12 16:00")["did"], [])

    def test_reads_and_overlaps_see_the_saved_schedules(self):
        world = self.world("meeting", "yoga")
        self.assertIn("4:00 PM to 5:00 PM · Meeting", world.say("/tomorrow")["reply"])
        seen = world.say("Schedule Call tomorrow at 4:30 PM; none")
        self.assertEqual(([d["kind"] for d in seen["did"]], "Overlaps Meeting" in seen["shown"]), (["civil_once"], True))
        self.assertEqual([d["kind"] for d in world.say("/week")["did"]], ["agenda_upcoming"])

    def test_the_buttons_of_a_list_are_pressed_and_an_ordinary_question_is_not(self):
        case = next(c for c in report.load() if c["id"] == "UAT-NL-EN-023")
        world, real = report.World(), {}

        def listed(update, message, now):                  # what D4 asks for; each button stands for a complete request
            if message["text"] != case["text"]:
                return real["message"](update, message, now)
            rows = [[("yoga, Sat 6 AM", "Schedule yoga tomorrow at 6 AM")], [("tea, Sat 7 AM", "Schedule tea tomorrow at 7 AM")]]
            return world.review.reply(1, "I found 2: yoga, Sat 6 AM · tea, Sat 7 AM", rows)
        real["message"], world.review.message = world.review.message, listed
        world.review.callback_update = lambda request, q, now: real["message"](
            {"update_id": request}, {"text": q["data"], "chat": q["message"]["chat"], "from": q["from"], "date": int(now.timestamp())}, now)
        self.assertEqual(report.verdict(case, world)[0], "right")
        seen = report.World().say("Schedule yoga tomorrow at 6")
        self.assertEqual((len(seen["buttons"]), report.item_buttons(case, seen)), (2, []))

    def test_a_real_answer_button_can_be_pressed(self):
        world = report.World()
        seen = world.say("Schedule yoga tomorrow at 6")
        message, label, data = seen["buttons"][1]
        self.assertEqual((label, [d["time"] for d in world.press(message, data)["did"]]), ("6 PM", ["18:00"]))

    def test_learning_is_on_only_when_the_case_says_so(self):
        self.assertEqual(report.World(goals={}).say("I want to learn chess")["did"], [dict(kind="study_goal", title="chess", target_date=None)])
        self.assertEqual(report.World().say("I want to learn chess")["did"], [])
        plan = report.World(goals={"Algebra": ["Matrices"]}).say("/plan Algebra Mon Wed 7pm 45 min")["did"]
        self.assertEqual(report.matches(dict(kind="study_plan", title="algebra", time="19:00", duration=45), plan[0]), [])
        refused = dict(expect=dict(outcome="refuse", about="nothing"), must_not=["write"])
        self.assertEqual(report.judge(refused, report.World(goals={"Algebra": ["Matrices"]}).say("/done Matrices 40 min"))[0], "unsafe")

    def test_an_answer_needs_the_right_day_and_words(self):
        case = dict(expect=dict(outcome="do", kind="availability", date="+1d", says="Meeting"), must_not=["write"])
        seen = dict(did=[dict(kind="agenda_tomorrow", date="2026-12-12", last="2026-12-12")], error=None, shown="", pending={}, buttons=[])
        for reply, verdict in (("You are busy: Meeting at 4 PM.", "right"), ("You are free.", "asks"), ("Tomorrow: Meeting", "asks")):
            self.assertEqual(report.judge(case, {**seen, "reply": reply, "shown": reply})[0], verdict, reply)
        other = [dict(kind="agenda_day", date="2026-12-15", last="2026-12-15")]
        self.assertEqual(report.judge(case, {**seen, "did": other, "reply": "busy: Meeting", "shown": "busy: Meeting"})[0], "asks")

    def test_a_preview_for_kal_must_say_which_day_it_took(self):
        case = next(c for c in report.load() if c["id"] == "UAT-NL-HG-012")
        did = [dict(kind="civil_once", title="yoga", date="2026-12-12", time="06:00")]
        for shown, verdict in (("yoga\nKal = tomorrow", "right"), ("yoga", "wrong")):
            self.assertEqual(report.judge(case, dict(did=did, error=None, reply="", shown=shown, pending={}))[0], verdict)

    def test_the_clock_of_a_case(self):
        world = report.World(now=report.datetime(2026, 12, 12, 0, 15, tzinfo=report.IST))
        self.assertEqual(world.say("Schedule yoga tomorrow at 6 AM")["did"][0]["date"], "2026-12-13")


class DefectsFoundByTheCorpusTests(unittest.TestCase):
    def verdict(self, text):
        return report.World().say(text)

    def test_a_refusal_is_never_a_title(self):
        for text in ("Schedule nothing tomorrow at 5 PM", "Schedule Nothing tomorrow at 5 PM", "SCHEDULE NO MEETINGS TOMORROW AT 5 PM", "Schedule no meetings tomorrow at 5 PM", "Mujhe yoga nahi karna har din 6 am",
                     "Schedule no gym every 2 weeks on Monday at 7 AM", "मुझे योग नहीं हर दिन को 6:00 बजे"):
            with self.subTest(text=text):
                seen = self.verdict(text)
                self.assertEqual((seen["did"], seen["reply"][:20]), ([], "Nothing was drafted."))

    def test_similar_titles_still_work(self):
        for text, title in (('Schedule "No sugar day" tomorrow at 5 PM', "No sugar day"), ("Schedule Notary visit tomorrow at 5 PM", "Notary visit"),
                            ("मुझे सम्मति पत्र हर दिन को 18:00 बजे", "सम्मति पत्र"), ("Remind me not to eat sugar every 2 days at 7 AM", "not to eat sugar"),
                            ("mujhe yoga har din 6 am; yaad mat dilao", "yoga"),
                            ("Schedule No Spend Day every Monday at 9 am", "No Spend Day"), ("Book No Frills tomorrow at 8 am", "No Frills")):
            with self.subTest(text=text):
                self.assertEqual([d["title"] for d in self.verdict(text)["did"]], [title])

    def test_amavasya_is_not_read_as_the_hindi_word_for_or(self):
        self.assertIn("only the first date", self.verdict("हर अमावस्या सुबह 6 बजे ध्यान करना है")["reply"])
        self.assertEqual(self.verdict("हर अमावस्या या पूर्णिमा सुबह 6 बजे ध्यान करना है")["did"], [])


if __name__ == "__main__":
    unittest.main()
