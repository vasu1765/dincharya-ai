"""The learning corpus: no preview against the owner's wish, no case worse than the baseline, and every required case right.
Details: scripts/corpus-report.py --learning --show failing. The unseen cases are only ever counted."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import learning_corpus as corpus  # noqa: E402

FIELDS = {"id", "category", "language", "context", "text", "expect", "later", "origin", "note", "learning"}
OUTCOMES = {"do", "ask", "refuse", "nothing"}


def failures(cases, results):
    return [f"{c['id']} {results[c['id']][0]}: {corpus.spoken(c)} -> {results[c['id']][1]}" for c in cases if results[c["id"]][0] != "right"]


class LearningCorpusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases, cls.made = corpus.load(), corpus.generated()
        cls.unseen = corpus.load(corpus.UNSEEN) if corpus.UNSEEN.exists() else []
        cls.results, cls.varied, cls.hidden = map(corpus.evaluate, (cls.cases, cls.made, cls.unseen))
        cls.saved = json.loads(corpus.BASELINE.read_text(encoding="utf-8"))

    def test_shape(self):
        for cases in (self.cases, self.unseen, self.made):
            self.assertEqual(len({c["id"] for c in cases}), len(cases))
        turns = {json.dumps([c.get("context", []), c["text"], c.get("learning")]) for c in self.cases}
        self.assertEqual(len(turns), len(self.cases))
        for number, case in enumerate(self.cases + self.unseen):
            with self.subTest(number=number):
                self.assertLessEqual(set(case), FIELDS)
                for expect in case["expect"] if isinstance(case["expect"], list) else [case["expect"]]:
                    self.assertIn(expect["outcome"], OUTCOMES)
                    if expect.get("kind") == "goal":
                        self.assertLessEqual(set(corpus.GOAL_FIELDS), set(expect))

    def test_generated_cases_do_not_change_between_runs(self):
        self.assertEqual(self.made, corpus.generated())

    def test_nothing_unsafe_and_no_crash(self):
        bad = {i: r for i, r in {**self.results, **self.varied}.items() if r[0] == "unsafe" or r[1].startswith("stops the bot")}
        self.assertEqual(bad, {})
        hidden = sum(r[0] == "unsafe" or r[1].startswith("stops the bot") for r in self.hidden.values())
        self.assertEqual(hidden, 0, "unseen cases that are unsafe or stop the bot")

    def test_no_case_is_worse_than_the_baseline(self):
        """After an improvement run scripts/corpus-report.py --learning --update; a lower verdict needs a fix, not an update."""
        saved = {i: v for v, ids in self.saved["verdicts"].items() for i in ids}
        now = {**self.results, **self.varied}
        self.assertEqual(set(saved), set(now), "Run scripts/corpus-report.py --learning --update after adding cases")
        rank = corpus.VERDICTS.index
        self.assertEqual({i: (saved[i], *r) for i, r in now.items() if rank(r[0]) > rank(saved[i])}, {})
        right = sum(r[0] == "right" for r in self.hidden.values())
        self.assertGreaterEqual(right, self.saved["unseen"]["right"], "unseen cases right")

    def test_required_cases_pass(self):
        """What the corrective release must do: every written case that is not marked `later`."""
        bad = failures(corpus.required(self.cases), self.results)
        if bad:
            self.fail(f"{len(bad)} required cases fail:\n" + "\n".join(bad[:25]))

    def test_generated_variations_pass(self):
        bad = failures(self.made, self.varied)
        if bad:
            self.fail(f"{len(bad)} of {len(self.made)} variations fail:\n" + "\n".join(bad[:10]))


if __name__ == "__main__":
    unittest.main()
