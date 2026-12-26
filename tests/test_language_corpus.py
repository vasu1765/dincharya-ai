"""The language corpus: nothing drafted against the owner's wish, and no case worse than the saved baseline."""
import importlib.util
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("corpus_report", ROOT / "scripts/corpus-report.py")
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)
FIELDS = {"id", "text", "language", "category", "context", "expect", "later", "must_not", "origin", "source", "uat", "milestone"}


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
                            ("मुझे सम्मति पत्र हर दिन को 6:00 बजे", "सम्मति पत्र"), ("Remind me not to eat sugar every 2 days at 7 AM", "not to eat sugar"),
                            ("mujhe yoga har din 6 am; yaad mat dilao", "yoga"),
                            ("Schedule No Spend Day every Monday at 9 am", "No Spend Day"), ("Book No Frills tomorrow at 8 am", "No Frills")):
            with self.subTest(text=text):
                self.assertEqual([d["title"] for d in self.verdict(text)["did"]], [title])

    def test_amavasya_is_not_read_as_the_hindi_word_for_or(self):
        self.assertIn("Approve the first occurrence", self.verdict("हर अमावस्या सुबह 6 बजे ध्यान करना है")["reply"])
        self.assertEqual(self.verdict("हर अमावस्या या पूर्णिमा सुबह 6 बजे ध्यान करना है")["did"], [])


if __name__ == "__main__":
    unittest.main()
