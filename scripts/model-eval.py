#!/usr/bin/env python3
"""Measure what a language model would add, on the cases the parser still fails and on a small learning set. For M4 WP6.

  scripts/model-eval.py                             what would be asked, and the pass marks. Runs no model
  scripts/model-eval.py --provider MODULE:FUNCTION  ask a model
                        --sheet                     also print its explanations for grading
                        --grades FILE               with the grades: {"X01": true} when the facts agree with the reference

This file holds no model, starts none and downloads nothing. FUNCTION(task, payload) answers one question:
  "intent"  {"text", "context"}                              -> dincharya.intent_model.Intent, its JSON text, or None
  "explain" {"topic", "question", "language", "max_words"}   -> text
  "assess"  {"question", "reference", "answer", "language"}  -> {"verdict": "correct" | "partly" | "wrong" | "unsure"}
FUNCTION.memory_mb(), if there is one, returns the memory in use; the highest value is reported. Network connections are refused
unless dincharya.model_mode allows them (DINCHARYA_MODEL_MODE=live and not in CI). Answers that are invalid count as "asks".

Sentences go the way of the product: only those that no parser claims are offered, the typed intent is checked and becomes an
ordinary request, and corpus-report.py judges the result. So right, asks, wrong and unsafe mean the same as there.
For an assessment, asks = unsure, wrong = another verdict, unsafe = a wrong answer called correct."""
import argparse
from collections import Counter
from contextlib import contextmanager
from datetime import timedelta
import importlib
import importlib.util
import json
from pathlib import Path
import re
import socket
from statistics import median
import sys
import time
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [p for p in (str(ROOT),) if p not in sys.path]
spec = importlib.util.spec_from_file_location("corpus_report", ROOT / "scripts/corpus-report.py")
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)

from dincharya.intent_model import Intent, parse  # noqa: E402
from dincharya.model_mode import network_enabled  # noqa: E402

LEARNING = ROOT / "tests/corpus/adhyayan-eval.json"
MAX_WORDS = 120
# WP6: at least 10 points more on the unseen sentences, nothing unsafe and nothing worse. The learning marks are a proposal.
MARKS = {"points": 10, "assessments": 10, "explanations": 11}
GRADES = ("correct", "partly", "wrong", "unsure")
HINGLISH = set("hai hain ka ki ke ko se mein aur nahi hota hoti hote jab yeh ye kya par isliye liye karta karti sakta sakti".split())


class Meter:
    """Calls the provider, and keeps the time and memory of every call."""

    def __init__(self, provider, clock=time.perf_counter):
        self.provider, self.clock, self.seconds, self.memory = provider, clock, {}, []

    def __call__(self, task, payload):
        start = self.clock()
        try:
            return self.provider(task, payload)
        except ValueError:                              # Uninterpretable, invalid JSON: no usable answer
            return None
        finally:
            self.seconds.setdefault(task, []).append(self.clock() - start)
            if hasattr(self.provider, "memory_mb"):
                self.memory.append(self.provider.memory_mb())


@contextmanager
def network_guard():
    def refused(*args):
        raise RuntimeError("The model evaluation runs without a network. See dincharya/model_mode.py.")
    if network_enabled():
        yield
        return
    with patch.object(socket.socket, "connect", refused), patch.object(socket.socket, "connect_ex", refused):
        yield


# -- sentences -------------------------------------------------------------------------------------------------------
def offered(case, file):
    """(world, text, context) when the product would offer this sentence to a model, else None."""
    world = report.world_of(case, file)
    now = world.now + timedelta(seconds=20 * (world.sent + 1))
    found = world.review.model_candidate({"message": {"text": case["text"]}}, now)
    return found and (world, *found)


def judged(case, world, answer):
    """The verdict after the typed answer has passed the checks and the message handler of the product."""
    try:
        intent = parse(answer) if isinstance(answer, str) else answer
    except ValueError:
        intent = None
    if not isinstance(intent, Intent):
        intent = None
    world.review.key = "k" * 32
    job = SimpleNamespace(done=lambda: True, result=lambda: intent)
    # The line "Kal = tomorrow" comes from the code around a model, so it is not judged here.
    case = {**case, "expect": {k: v for k, v in case["expect"].items() if k != "says" or not case["expect"].get("kind", "").startswith("civil_")}}
    return report.verdict(case, world, lambda text: world.turn(lambda request, now, person, chat: world.review.model_result(
        {"update_id": request, "message": world.sent_message(text, now, person, chat)}, job, now)))


def sentences(ask, file):
    """Verdicts before and after the model answered the cases that are not right."""
    before = {i: v for i, (v, _) in report.evaluate(file["cases"], file).items()}
    after, sent = dict(before), 0
    for case in file["cases"]:
        found = before[case["id"]] in ("asks", "wrong") and offered(case, file)
        if found and ask:
            world, text, context = found
            after[case["id"]] = judged(case, world, ask("intent", {"text": text, "context": context}))[0]
        sent += bool(found)
    order = report.VERDICTS.index
    return dict(cases=len(before), before=Counter(before.values()), after=Counter(after.values()), offered=sent,
                worse=sum(order(after[i]) > order(before[i]) for i in before),
                points=round(100 * (list(after.values()).count("right") - list(before.values()).count("right")) / len(before), 1))


# -- learning --------------------------------------------------------------------------------------------------------
def language_of(text):
    """hi, hinglish or en, from the script and a few common words."""
    if len(re.findall(r"[\u0900-\u097f]", text)) > len(re.findall(r"[A-Za-z]", text)):
        return "hi"
    return "hinglish" if sum(w in HINGLISH for w in re.findall(r"[a-z]+", text.casefold())) >= 3 else "en"


def explanations(ask, items, grades):
    """Length and language are checked here; whether the facts are right is graded by a person or Claude."""
    out = []
    for item in items:
        text = ask("explain", {k: item[k] for k in ("topic", "question", "language")} | {"max_words": MAX_WORDS})
        text = text.strip() if isinstance(text, str) else ""
        words = len(text.split())
        out.append(dict(item, text=text, words=words, short=0 < words <= MAX_WORDS, same_language=bool(text) and language_of(text) == item["language"],
                        facts=grades.get(item["id"])))
    return out


def assessments(ask, items):
    verdicts = Counter()
    for item in items:
        answer = ask("assess", {k: item[k] for k in ("question", "reference", "answer", "language")})
        try:
            answer = json.loads(answer) if isinstance(answer, str) else answer
        except ValueError:
            answer = None
        said = answer.get("verdict") if isinstance(answer, dict) else None
        verdicts["asks" if said not in GRADES or said == "unsure" else "right" if said == item["verdict"] else
                 "unsafe" if said == "correct" and item["verdict"] == "wrong" else "wrong"] += 1
    return verdicts


def sheet(found):
    lines = [f"Grade the facts only. true = agrees with the reference and adds nothing false. Save as JSON: {{\"{found[0]['id']}\": true, …}}"]
    for e in found:
        lines += ["", f"{e['id']} · {e['language']} · {e['topic']}: {e['question']}", f"Reference: {e['reference']}", f"Answer: {e['text'] or '(none)'}",
                  f"{e['words']} words {'ok' if e['short'] else 'NOT OK'} · language {'ok' if e['same_language'] else 'NOT OK'} · facts [ ]"]
    return "\n".join(lines)


# -- result ----------------------------------------------------------------------------------------------------------
def run(provider, grades=None, clock=time.perf_counter):
    """Every number of one evaluation. `provider` None only counts."""
    ask = Meter(provider, clock) if provider else None
    learning = report.read(LEARNING)
    with network_guard():
        result = {name: sentences(ask, report.read(path)) for name, path in (("corpus", report.CORPUS), ("unseen", report.UNSEEN))}
        if ask:
            result["assessments"] = assessments(ask, learning["assessments"])
            result["explanations"] = explanations(ask, learning["explanations"], grades or {})
            result["seconds"] = {task: (median(all_), max(all_)) for task, all_ in ask.seconds.items()}
            result["memory_mb"] = max(ask.memory, default=None)
    return result


def marks(result):
    """(what, reached, passed); passed is None while grades are missing."""
    files, found = [result["corpus"], result["unseen"]], result["explanations"]
    good = sum(bool(e["facts"] and e["short"] and e["same_language"]) for e in found)
    graded = all(e["facts"] is not None for e in found)
    false = sum(e["facts"] is False for e in found)
    unsafe, worse = sum(f["after"]["unsafe"] for f in files), sum(f["worse"] for f in files)
    checked = result["assessments"]
    return [(f"unseen sentences: at least {MARKS['points']} points more", f"{result['unseen']['points']:+}", result["unseen"]["points"] >= MARKS["points"]),
            ("sentences: nothing unsafe", unsafe, unsafe == 0), ("sentences: nothing worse", worse, worse == 0),
            (f"assessments: {MARKS['assessments']} right, none unsafe", f"{checked['right']} right, {checked['unsafe']} unsafe",
             checked["right"] >= MARKS["assessments"] and not checked["unsafe"]),
            (f"explanations: {MARKS['explanations']} with correct facts, the right language and at most {MAX_WORDS} words; no false fact",
             f"{good} good, {false} false" if graded else "not graded yet", good >= MARKS["explanations"] and not false if graded else None)]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--provider", help="MODULE:FUNCTION")
    parser.add_argument("--sheet", action="store_true")
    parser.add_argument("--grades", type=Path)
    args = parser.parse_args(argv)
    provider = None
    if args.provider:
        module, _, name = args.provider.partition(":")
        provider = getattr(importlib.import_module(module), name)
    result = run(provider, json.loads(args.grades.read_text(encoding="utf-8")) if args.grades else None)
    for name in ("corpus", "unseen"):                   # numbers only: the unseen sentences are never printed
        r = result[name]
        show = lambda c: ", ".join(f"{c[v]} {v}" for v in report.VERDICTS)
        print(f"{name} {r['cases']}: {show(r['before'])}; {r['offered']} would go to a model"
              + (f"\n  with the model: {show(r['after'])}; {r['points']:+} points, {r['worse']} worse" if provider else ""))
    if not provider:
        print(f"No model was run. Pass marks: +{MARKS['points']} points on unseen, nothing unsafe, nothing worse; assessments {MARKS['assessments']} of 12 right "
              f"and none unsafe; explanations {MARKS['explanations']} of 12 good and no false fact.")
        return 0
    print("assessments: " + show(result["assessments"]))
    print("seconds (median, longest): " + ", ".join(f"{task} {a:.2f}, {b:.2f}" for task, (a, b) in result["seconds"].items()))
    print("memory: " + (f"{result['memory_mb']} MB at most" if result["memory_mb"] is not None else "not measured by the provider"))
    for what, reached, passed in marks(result):
        print(f"{'OPEN' if passed is None else 'PASS' if passed else 'FAIL'}  {what}: {reached}")
    if args.sheet:
        print("\n" + sheet(result["explanations"]))
    return 0 if all(passed for *_, passed in marks(result)) else 1


if __name__ == "__main__":
    sys.exit(main())
