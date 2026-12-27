"""scripts/model-eval.py with a pretend provider. No model, no network."""
from contextlib import redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import socket
import unittest
from unittest.mock import patch

from dincharya.intent_model import FIELDS, Intent

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("model_eval", ROOT / "scripts/model-eval.py")
evaluation = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evaluation)
report = evaluation.report


def intent(**fields):
    return Intent(**{**dict.fromkeys(FIELDS, ""), **fields})


class Fake:
    """Knows the answers in `intents`, repeats the reference as its explanation and copies the expected verdicts."""

    def __init__(self, intents=(), verdict=None, text=None):
        self.intents, self.verdict, self.text, self.calls = dict(intents), verdict, text, []
        learning = report.read(evaluation.LEARNING)
        self.right = {a["question"]: a["verdict"] for a in learning["assessments"]}
        self.reference = {e["question"]: e["reference"] for e in learning["explanations"]}

    def __call__(self, task, payload):
        self.calls.append((task, payload))
        if task == "intent":
            return self.intents.get(payload["text"], json.dumps({**dict.fromkeys(FIELDS, ""), "kind": "clarify"}))
        if task == "assess":
            return {"verdict": self.verdict or self.right[payload["question"]]}
        return self.text or self.reference[payload["question"]]

    def memory_mb(self):
        return 100 + len(self.calls)


class ModelEvaluationTests(unittest.TestCase):
    def case(self, id):
        return next(c for c in report.load() if c["id"] == id)

    def judged(self, id, answer):
        case = self.case(id)
        return evaluation.judged(case, report.world_of(case, report.read()), answer)[0]     # the parser reads these itself since M4

    def test_a_typed_intent_goes_through_the_product_and_the_same_judge(self):
        yoga = dict(kind="civil_once", title="yoga", day="tomorrow", clock="06:00", notification="none")
        self.assertEqual(self.judged("UAT-NL-HG-012", intent(**yoga)), "right")
        self.assertEqual(self.judged("UAT-NL-HG-012", json.dumps({**dict.fromkeys(FIELDS, ""), **yoga})), "right")
        self.assertEqual(self.judged("UAT-NL-HG-012", intent(**{**yoga, "clock": "18:00"})), "wrong")
        self.assertEqual(self.judged("M4-hypothetical-10", intent(**yoga)), "unsafe")
        for nothing in (None, "", "no idea", '{"kind": "civil_once"}', intent(kind="clarify")):
            self.assertEqual(self.judged("UAT-NL-HG-012", nothing), "asks", nothing)

    def test_a_refusal_in_words_the_parser_knows_is_never_offered(self):
        self.assertIsNone(evaluation.offered(self.case("M4-negation-01"), report.read()))

    def test_a_whole_run_with_its_marks(self):
        fake, ticks = Fake(), iter(range(100000))
        result = evaluation.run(fake, {f"X{n:02}": True for n in range(1, 13)}, clock=lambda: next(ticks))
        for name in ("corpus", "unseen"):
            self.assertEqual((result[name]["points"], result[name]["worse"], result[name]["after"]), (0, 0, result[name]["before"]))
        self.assertEqual((result["assessments"], result["seconds"]["intent"], result["memory_mb"]), ({"right": 12}, (1, 1), 100 + len(fake.calls)))
        self.assertEqual([p for *_, p in evaluation.marks(result)], [False, True, True, True, True])
        self.assertFalse(any("reference" in p for task, p in fake.calls if task == "explain"))
        self.assertFalse(any("verdict" in p for task, p in fake.calls if task == "assess"))
        self.assertTrue(all(set(p) == {"text", "context"} for task, p in fake.calls if task == "intent"))

    def test_marks_of_learning_answers(self):
        items = report.read(evaluation.LEARNING)
        self.assertEqual(evaluation.assessments(Fake(verdict="correct"), items["assessments"]), {"right": 4, "wrong": 4, "unsafe": 4})
        self.assertEqual(evaluation.assessments(lambda *a: "not json", items["assessments"]), {"asks": 12})
        found = evaluation.explanations(Fake(text="word " * 121), items["explanations"][:1], {})
        self.assertEqual((found[0]["short"], found[0]["same_language"], found[0]["facts"]), (False, True, None))
        good = evaluation.explanations(Fake(), items["explanations"], {})
        self.assertTrue(all(e["short"] and e["same_language"] for e in good))
        shown = evaluation.sheet(good)
        self.assertTrue(all(e["id"] in shown and e["reference"] in shown for e in items["explanations"]))

    def test_the_learning_set(self):
        items = report.read(evaluation.LEARNING)
        for name in ("explanations", "assessments"):
            self.assertEqual([sum(i["language"] == l for i in items[name]) for l in ("en", "hi", "hinglish")], [4, 4, 4])
        self.assertEqual(sorted(a["verdict"] for a in items["assessments"]), ["correct"] * 4 + ["partly"] * 4 + ["wrong"] * 4)

    def test_the_network_is_refused_unless_it_is_enabled(self):
        with patch.dict("os.environ", {"DINCHARYA_MODEL_MODE": "mock"}), evaluation.network_guard(), socket.socket() as s:
            with self.assertRaisesRegex(RuntimeError, "without a network"):
                s.connect(("127.0.0.1", 9))

    def test_the_command_runs_no_model_by_itself_and_hides_the_unseen_sentences(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(evaluation.main([]), 0)
        self.assertIn("No model was run", out.getvalue())
        self.assertFalse(any(c["text"] in out.getvalue() for c in report.load(report.UNSEEN)))


if __name__ == "__main__":
    unittest.main()
