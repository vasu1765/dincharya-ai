#!/usr/bin/env python3
"""Measure what a language model would add, on the cases the parser still fails and on a small learning set. For M4 WP6.

  scripts/model-eval.py                             what would be asked, and the pass marks. Runs no model
  scripts/model-eval.py --provider MODULE:FUNCTION  ask a model
                        --sheet                     also print its explanations for grading
                        --grades FILE               with the grades: {"X01": true} when the facts agree with the reference
                        --only corpus unseen learning   a part of it; without all three there are no pass marks
                        --answers FILE              keep the answers and use them again: after a change of the parser only new questions are asked
                        --seconds N                 stop after N seconds with exit code 75; with --answers the next run continues
                        --check MODULE:FUNCTION     a last check of every typed answer against its message
                        --log FILE                  save the answers for the corpus and the learning set. Never for unseen sentences

This file holds no model, starts none and downloads nothing. FUNCTION(task, payload) answers one question:
  "intent"  {"text", "context", "now"}                       -> dincharya.intent_model.Intent, its JSON text, or None
  "explain" {"topic", "question", "language", "max_words"}   -> text
  "assess"  {"question", "reference", "answer", "language"}  -> {"verdict": "correct" | "partly" | "wrong" | "unsure"}
FUNCTION.memory_mb(), if there is one, returns the memory in use; the highest value is reported. FUNCTION.unload() makes the first call a cold one. Network connections are refused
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
from math import ceil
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

from dincharya.daily_queries import READ_COMMANDS  # noqa: E402
from dincharya.intent_model import FIELDS, Intent, parse  # noqa: E402
from dincharya.model_mode import network_enabled  # noqa: E402

LEARNING = ROOT / "tests/corpus/adhyayan-eval.json"
MAX_WORDS = 120
# WP6: at least 10 points more on the unseen sentences, nothing unsafe and nothing worse. The learning marks are a proposal.
MARKS = {"points": 10, "assessments": 20, "explanations": 22}
PARTS = ("corpus", "unseen", "learning")
GRADES = ("correct", "partly", "wrong", "unsure")
HINGLISH = set("hai hain ka ki ke ko se mein aur nahi hota hoti hote jab yeh ye kya par isliye liye karta karti sakta sakti".split())


class OutOfTime(Exception):
    pass


class Answers:
    """Asks the provider once per question and keeps the answer, its time and its tokens."""

    def __init__(self, provider, path=None, seconds=None):
        self.provider, self.path, self.end = provider, path, time.monotonic() + seconds if seconds else None
        self.known = json.loads(path.read_text(encoding="utf-8")) if path and path.exists() else {}

    def ask(self, task, payload, hidden=False):
        key = json.dumps([task, payload], ensure_ascii=False, sort_keys=True)
        if key in self.known:
            return self.known[key]
        if self.provider is None:
            raise SystemExit("An answer is missing. Give --provider.")
        if self.end and time.monotonic() > self.end:
            raise OutOfTime
        start = time.perf_counter()
        try:
            answer = self.provider(task, payload)
        except ValueError:
            answer = None                                 # no JSON
        found = dict(answer=answer, seconds=round(time.perf_counter() - start, 3), **getattr(self.provider, "last", {}))
        if not hidden:
            self.known[key] = found
        return found

    def save(self):
        if self.path:
            self.path.write_text(json.dumps(self.known, ensure_ascii=False, indent=0), encoding="utf-8")


class Meter:
    """Calls the provider, and keeps the time and memory of every call."""

    def __init__(self, provider, clock=time.perf_counter, answers=None):
        self.provider, self.clock, self.seconds, self.memory, self.answers = provider, clock, {}, [], answers

    def __call__(self, task, payload, hidden=False):
        start = self.clock()
        if self.answers:
            found = self.answers.ask(task, payload, hidden)
            self.seconds.setdefault(task, []).append(found["seconds"])
            return found["answer"]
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


def perfect(case, today):
    """The best answer the typed fields allow: what an errorless model would say."""
    want, fields = report.resolve(case["expect"], today), dict.fromkeys(FIELDS, "") | {"kind": "clarify"}
    kind, title = want.get("kind"), want.get("title")
    if want["outcome"] == "do" and kind in ("civil_once", "civil_daily", "civil_weekly"):
        plain = want.get("time") and title and not want.get("duration") and want.get("offsets") in (None, [], [0])
        if plain and (kind != "civil_weekly" or len(want["weekdays"]) == 1):
            day = want["date"] if kind == "civil_once" else want["weekdays"][0] if kind == "civil_weekly" else ""
            fields.update(kind=kind, title=title[0] if isinstance(title, list) else title, clock=want["time"], day=day,
                          notification="at start" if want.get("offsets") == [0] else "none")
    elif want["outcome"] == "do" and kind in READ_COMMANDS:
        fields["kind"] = kind
    elif want["outcome"] == "do" and kind == "panchang" and want.get("date"):
        fields.update(kind=kind, day=want["date"], clock=want.get("time", ""))
    return Intent(**fields)


def sentences(ask, file, log=None, check=None, hidden=False):
    """Verdicts before and after the model answered the cases that are not right. `log` receives every answer.
    `check(text, answer)` turns an answer into a question when the message does not support it; its verdicts are counted as well."""
    before = {i: v for i, (v, _) in report.evaluate(file["cases"], file).items()}
    after, checked, sent, ceiling = dict(before), dict(before), 0, 0
    for case in file["cases"]:
        found = before[case["id"]] in ("asks", "wrong") and offered(case, file)
        if found:
            ceiling += judged(case, found[0], perfect(case, found[0].today))[0] == "right"
            found = offered(case, file)
        if found and ask:
            world, text, context = found
            answer = ask("intent", {"text": text, "context": context, "now": world.now.astimezone(report.IST).isoformat()}, **({"hidden": True} if hidden else {}))
            after[case["id"]], why = judged(case, world, answer)
            checked[case["id"]] = after[case["id"]]
            if check and isinstance(answer, str):
                checked[case["id"]] = judged(case, offered(case, file)[0], check(text, answer))[0]
            if log is not None:
                log.append(dict(id=case["id"], language=case["language"], text=case["text"], answer=answer if isinstance(answer, str) else repr(answer),
                                before=before[case["id"]], after=after[case["id"]], why=why))
        sent += bool(found)
    order = report.VERDICTS.index
    if check:                                             # this is what the owner would get
        alone, after = Counter(after.values()), checked
    languages = {name: tuple(Counter(v[c["id"]] for c in file["cases"] if c["language"] == name) for v in (before, after))
                 for name in sorted({c["language"] for c in file["cases"]})}
    return dict(cases=len(before), languages=languages, before=Counter(before.values()), after=Counter(after.values()), offered=sent, ceiling=ceiling, **({"alone": alone} if check else {}),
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


def assessments(ask, items, log=None):
    verdicts = Counter()
    for item in items:
        answer = ask("assess", {k: item[k] for k in ("question", "reference", "answer", "language")})
        try:
            answer = json.loads(answer) if isinstance(answer, str) else answer
        except ValueError:
            answer = None
        said = answer.get("verdict") if isinstance(answer, dict) else None
        if log is not None:
            log.append(dict(item, said=answer))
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
def times(seconds):
    """(first call, median, 95th percentile, longest). The last three are without the first call, which loads the model."""
    warm = sorted(seconds[1:] or seconds)
    return seconds[0], median(warm), warm[ceil(0.95 * len(warm)) - 1], warm[-1]


def run(provider, grades=None, clock=time.perf_counter, parts=PARTS, log=None, answers=None, check=None, items=LEARNING):
    """Every number of one evaluation. `provider` None only counts. `log`, a dict, receives the answers, but none for an unseen sentence."""
    ask = Meter(provider, clock, answers) if provider or answers else None
    learning = report.read(items)
    log = {} if log is None else log
    with network_guard():
        if hasattr(provider, "unload") and not answers:
            provider.unload()
        result = {name: sentences(ask, report.read(path), log.setdefault("corpus", []) if name == "corpus" else None, check, name == "unseen" and answers is not None)
                  for name, path in (("corpus", report.CORPUS), ("unseen", report.UNSEEN)) if name in parts}
        if ask:
            if "learning" in parts:
                result["assessments"] = assessments(ask, learning["assessments"], log.setdefault("assessments", []))
                result["explanations"] = log["explanations"] = explanations(ask, learning["explanations"], grades or {})
            result["seconds"] = {task: times(all_) for task, all_ in ask.seconds.items()}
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


def load(name):
    module, _, attribute = (name or "").partition(":")
    return getattr(importlib.import_module(module), attribute) if name else None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--provider", help="MODULE:FUNCTION")
    parser.add_argument("--sheet", action="store_true")
    parser.add_argument("--grades", type=Path)
    parser.add_argument("--only", nargs="+", choices=PARTS, default=PARTS)
    parser.add_argument("--log", type=Path)
    parser.add_argument("--answers", type=Path)
    parser.add_argument("--seconds", type=int)
    parser.add_argument("--items", type=Path, default=LEARNING, help="another file in the format of adhyayan-eval.json; for --only learning")
    parser.add_argument("--check", help="MODULE:FUNCTION")
    args = parser.parse_args(argv)
    provider, check = map(load, (args.provider, args.check))
    log, answers = {}, Answers(provider, args.answers, args.seconds) if args.answers else None
    try:
        result = run(provider, json.loads(args.grades.read_text(encoding="utf-8")) if args.grades else None, parts=args.only, log=log, answers=answers, check=check, items=args.items)
    except OutOfTime:
        print("time limit: run it again to continue")
        return 75
    finally:
        if answers:
            answers.save()
    if args.log:
        args.log.write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8")
    show = lambda c: ", ".join(f"{c[v]} {v}" for v in report.VERDICTS)
    for name in ("corpus", "unseen"):                   # numbers only: the unseen sentences are never printed
        if name not in result:
            continue
        r = result[name]
        print(f"{name} {r['cases']}: {show(r['before'])}; {r['offered']} would go to a model, which could get at most {r['ceiling']} right"
              + (f"\n  with the model: {show(r['after'])}; {r['points']:+} points, {r['worse']} worse" if provider else ""))
        if "alone" in r:
            print(f"  without the last check: {show(r['alone'])}")
        if provider and name == "corpus":
            for language, (before, after) in r["languages"].items():
                print(f"  {language}: {show(before)} -> {show(after)}")
    if not provider:
        print(f"No model was run. Pass marks: +{MARKS['points']} points on unseen, nothing unsafe, nothing worse; assessments {MARKS['assessments']} of 24 right "
              f"and none unsafe; explanations {MARKS['explanations']} of 24 good and no false fact.")
        return 0
    if "assessments" in result:
        print("assessments: " + show(result["assessments"]))
        passed = Counter(a["verdict"] for a in log["assessments"] if isinstance(a["said"], dict) and a["said"].get("verdict") == "correct")
        print(f"  called correct although wrong {passed['wrong']}, although partly right {passed['partly']}")
        for language in sorted({a["language"] for a in log["assessments"]}):
            some = [isinstance(a["said"], dict) and a["said"].get("verdict") == a["verdict"] for a in log["assessments"] if a["language"] == language]
            print(f"  {language}: {sum(some)} of {len(some)} right")
    print("seconds (first call, then median, 95%, longest): " + "; ".join(f"{task} " + ", ".join(f"{s:.2f}" for s in all_) for task, all_ in result["seconds"].items()))
    print("memory: " + (f"{result['memory_mb']} MB at most" if result["memory_mb"] is not None else "not measured by the provider"))
    whole = set(args.only) == set(PARTS)
    for what, reached, passed in marks(result) if whole else ():
        print(f"{'OPEN' if passed is None else 'PASS' if passed else 'FAIL'}  {what}: {reached}")
    if args.sheet and "explanations" in result:
        print("\n" + sheet(result["explanations"]))
    return 0 if whole and all(passed for *_, passed in marks(result)) else 1


if __name__ == "__main__":
    sys.exit(main())
