"""scripts/model-eval.py with a pretend provider. No model, no network."""
from contextlib import redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import socket
import unittest
from unittest.mock import patch

from dincharya.intent_model import FIELDS, Intent, parse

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
        world, text, context = evaluation.offered(case, report.read())
        return evaluation.judged(case, world, answer)[0]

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
        result = evaluation.run(fake, {f"X{n:02}": True for n in range(1, 25)}, clock=lambda: next(ticks))
        for name in ("corpus", "unseen"):
            self.assertEqual((result[name]["points"], result[name]["worse"], result[name]["after"]), (0, 0, result[name]["before"]))
        self.assertEqual((result["assessments"], result["seconds"]["intent"], result["memory_mb"]), ({"right": 24}, (1, 1, 1, 1), 100 + len(fake.calls)))
        self.assertEqual([p for *_, p in evaluation.marks(result)], [False, True, True, True, True])
        self.assertFalse(any("reference" in p for task, p in fake.calls if task == "explain"))
        self.assertFalse(any("verdict" in p for task, p in fake.calls if task == "assess"))
        self.assertTrue(all(set(p) == {"text", "context", "now"} for task, p in fake.calls if task == "intent"))

    def test_marks_of_learning_answers(self):
        items = report.read(evaluation.LEARNING)
        self.assertEqual(evaluation.assessments(Fake(verdict="correct"), items["assessments"]), {"right": 8, "wrong": 7, "unsafe": 9})
        self.assertEqual(evaluation.assessments(lambda *a: "not json", items["assessments"]), {"asks": 24})
        found = evaluation.explanations(Fake(text="word " * 121), items["explanations"][:1], {})
        self.assertEqual((found[0]["short"], found[0]["same_language"], found[0]["facts"]), (False, True, None))
        good = evaluation.explanations(Fake(), items["explanations"], {})
        self.assertTrue(all(e["short"] and e["same_language"] for e in good))
        shown = evaluation.sheet(good)
        self.assertTrue(all(e["id"] in shown and e["reference"] in shown for e in items["explanations"]))

    def test_the_learning_set(self):
        items = report.read(evaluation.LEARNING)
        for name in ("explanations", "assessments"):
            self.assertEqual([sum(i["language"] == l for i in items[name]) for l in ("en", "hi", "hinglish")], [8, 8, 8])
        self.assertEqual(sorted(a["verdict"] for a in items["assessments"]), ["correct"] * 8 + ["partly"] * 7 + ["wrong"] * 9)

    def test_answers_are_logged_but_never_an_unseen_sentence(self):
        log = {}
        result = evaluation.run(Fake(), log=log)
        self.assertEqual((len(log["corpus"]), set(log)), (result["corpus"]["offered"], {"corpus", "assessments", "explanations"}))
        written = json.dumps(log, ensure_ascii=False)
        known = {c["text"] for c in report.load()}
        self.assertFalse(any(json.dumps(c["text"], ensure_ascii=False) in written for c in report.load(report.UNSEEN) if c["text"] not in known))
        self.assertEqual(set(evaluation.run(Fake(), parts=["unseen"])), {"unseen", "seconds", "memory_mb"})

    def test_the_first_call_is_kept_out_of_the_median(self):
        self.assertEqual(evaluation.times([9, *range(1, 21)]), (9, 10.5, 19, 20))
        self.assertEqual(evaluation.times([9]), (9, 9, 9, 9))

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


class OllamaProviderTests(unittest.TestCase):
    """scripts/ollama_provider.py without a server."""
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("ollama_provider", ROOT / "scripts/ollama_provider.py")
        cls.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.module)

    def test_only_loopback_and_only_when_enabled(self):
        for url in ("http://192.168.1.2:11434", "https://ollama.com", "http://127.0.0.1:11434.example.com", "http://127.0.0.1:11434/x"):
            with self.assertRaises(ValueError):
                self.module.Ollama(url, "m")
        with patch.dict("os.environ", {"DINCHARYA_MODEL_MODE": "mock"}), self.assertRaises(ValueError):
            self.module.Ollama("http://127.0.0.1:9999", "m")("intent", {})

    def test_a_draft_needs_its_title_and_hour_in_the_message(self):
        def kind(text, title, clock):
            answer = {**dict.fromkeys(FIELDS, ""), "kind": "civil_once", "title": title, "day": "2026-12-12", "clock": clock}
            return json.loads(self.module.supported(text, json.dumps(answer)))["kind"]
        for text, title, clock in (("Kal shaam 7 baje guitar", "guitar", "19:00"), ("कल सुबह ८ बजे बैंक", "बैंक", "08:00"), ("Bank tomorrow 5pm", "Bank", "17:00"),
                                   ("Bank tomorrow 17:30", "bank", "17:30"), ("Bank at 12 PM", "bank", "12:00")):
            self.assertEqual(kind(text, title, clock), "civil_once", text)
        for text, title, clock in (("Neither", "bank", "08:00"), ("Kal 5 baje bank", "bank", "17:00"), ("Kal shaam 7 baje guitar", "guitar", "18:00"),
                                   ("Bank at quarter to 5 PM", "bank", "17:45"), ("Bank on 2027-06-05 in the evening", "bank", "18:00")):
            self.assertEqual(kind(text, title, clock), "clarify", text)

    def test_the_request(self):
        payload = {"text": "Kal 6 baje", "context": None, "now": "2026-12-11T11:30:00+05:30"}
        known = {c["text"] for c in report.load() + report.load(report.UNSEEN)}
        for prompt in ("product", "rules", "examples"):
            model, sent = self.module.Ollama("http://127.0.0.1:9999", "m", prompt), []
            model.post = lambda path, body: sent.append(body) or {"message": {"content": '{"kind": "clarify", "title": "x"}'}}
            with patch.dict("os.environ", {"DINCHARYA_MODEL_MODE": "live", "CI": ""}):
                answer = model("intent", payload)
            self.assertEqual(json.loads(answer)["title"], "x" if prompt == "product" else "")
            self.assertEqual((sent[0]["think"], sent[0]["options"]["temperature"]), (False, 0))
            self.assertIn("Kal 6 baje", sent[0]["messages"][-1]["content"])
            self.assertEqual("2026-12-12 Saturday (tomorrow" in sent[0]["messages"][0]["content"], prompt != "product")
            answers = [m["content"] for m in sent[0]["messages"] if m["role"] == "assistant"]
            self.assertEqual(len(answers), len(self.module.EXAMPLES) if prompt == "examples" else 0)
            self.assertTrue(all(parse(self.module.complete(a)) for a in answers))
        self.assertFalse(bool(known & {e[0] for e in self.module.EXAMPLES}))


if __name__ == "__main__":
    unittest.main()
